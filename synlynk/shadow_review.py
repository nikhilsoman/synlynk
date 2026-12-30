"""Shadow-mode review bookkeeping for harnesses not yet trusted as binding reviewers.

A shadow review records what an untrusted harness (today: muse) *would* have
decided on a PR, alongside the binding reviewer's verdict. Shadow signals
never feed routing; they only inform the upgrade decision once enough
evidence accumulates.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import statistics
import subprocess
from urllib.error import URLError
from urllib.request import Request, urlopen
from datetime import datetime, timedelta, timezone
from typing import Optional

SHADOW_PREFIX = "SHADOW (muse):"
VERDICTS = ("WOULD-APPROVE", "WOULD-REQUEST-CHANGES", "WOULD-MERGE", "WOULD-NOT-MERGE")
_VERDICT_RE = re.compile(r"^VERDICT:\s*(WOULD-APPROVE|WOULD-REQUEST-CHANGES|WOULD-MERGE|WOULD-NOT-MERGE)\s*$")
# Anything that looks like a verdict line, in any case, quoted, bulleted or fenced.
_VERDICT_LIKE_RE = re.compile(r"^[\s>*+\-|#]*verdict\s*:", re.IGNORECASE)
_FENCE_RE = re.compile(r"^\s{0,3}(```|~~~)")

MIN_REVIEWS = 10
MIN_DISTINCT_PRS = 5
MIN_AGREEMENT = 0.90
MAX_MEDIAN_COST = 3.0
PER_JOB_CAP = 3.0
WEEKLY_CAP = 25.0
MAX_CONSECUTIVE_FAILURES = 2


def parse_shadow_verdict(body: str) -> Optional[str]:
    """Return the verdict token, or None unless the body has exactly one verdict line.

    The single verdict line must be unquoted, unfenced, upper-case and exact.
    Any other verdict-like line (lower-case, quoted, bulleted, inside a code
    fence, or a second line) makes the body ambiguous, and recording either
    would let the body pick its own agreement outcome.
    """
    in_fence = False
    like = 0
    accepted = []
    for line in (body or "").splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not _VERDICT_LIKE_RE.match(line):
            continue
        like += 1
        match = _VERDICT_RE.match(line)
        if match and not in_fence:
            accepted.append(match.group(1))
    if like != 1 or len(accepted) != 1:
        return None
    return accepted[0]


def agrees(muse: str, binding: str) -> bool:
    return (muse, binding) in {
        ("WOULD-APPROVE", "APPROVE"),
        ("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES"),
    }


def is_false_approval(muse: str, binding: str) -> bool:
    return muse == "WOULD-APPROVE" and binding == "REQUEST_CHANGES"


def upgrade_decision(rows: list, cap_hit: bool = False) -> dict:
    """rows: resolved shadow reviews (dicts with pr_number, agreement, false_approval, cost_usd, resolved_at).

    A false approval anywhere in the evidence blocks eligibility: there is no
    reset policy, so an old false approval cannot be diluted by later agreement.
    """
    window = list(rows)
    false_approvals = sum(1 for r in window if r["false_approval"])
    distinct = len({r["pr_number"] for r in window})
    agreement = (sum(r["agreement"] for r in window) / len(window)) if window else 0.0
    median_cost = statistics.median(r["cost_usd"] for r in window) if window else 0.0
    eligible = (len(window) >= MIN_REVIEWS and distinct >= MIN_DISTINCT_PRS
                and agreement >= MIN_AGREEMENT and median_cost <= MAX_MEDIAN_COST
                and false_approvals == 0)
    status = "eligible" if eligible else ("insufficient evidence" if cap_hit else "not yet")
    return {"eligible": eligible, "status": status, "reviews": len(window), "distinct_prs": distinct,
            "agreement": agreement, "median_cost": median_cost, "false_approvals": false_approvals}


def _valid_cost(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(value) and value > 0


def shadow_budget_ok(week_spend: float, job_estimate: float, consecutive_failures: int) -> bool:
    if not _valid_cost(job_estimate):
        return False
    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
        return False
    if job_estimate > PER_JOB_CAP:
        return False
    return week_spend + job_estimate <= WEEKLY_CAP


def _job_costs(conn) -> dict:
    """Authoritative per-job spend; empty only when no cost table exists.

    Prefers ``cost_entries_effective`` (superseded and duplicate ledger rows
    already resolved) and falls back to raw ``cost_entries`` only when the view
    is absent, e.g. a minimal test database. Once a source exists, a failing
    query propagates: swallowing it would undercount spend and let the weekly
    cap and the qualification median pass on missing data.
    """
    present = {name for (name,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
    for table in ("cost_entries_effective", "cost_entries"):
        if table in present:
            return {job: float(total or 0.0) for job, total in conn.execute(
                f"SELECT job_id, SUM(total_cost_usd) FROM {table}"
                " WHERE job_id IS NOT NULL GROUP BY job_id")}
    return {}


def _shadow_charges(conn):
    """Yield originating UTC timestamps, sweep IDs, and charged costs."""
    ledger = _job_costs(conn)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")}
    run_columns = ("sweep_id, reserved_usd, actual_cost_usd, known_cost_usd"
                   if "reserved_usd" in columns else "NULL, 0, NULL, 0")
    for created, job, legacy, sweep, reserved, actual, known in conn.execute(
            f"SELECT created_at, job_id, cost_usd, {run_columns} FROM shadow_reviews"):
        try:
            when = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        observed = ledger.get(job, 0.0)
        if actual is None:
            charge = max(float(legacy or 0), reserved or 0, known, observed)
        else:
            charge = max(actual, observed)
        yield when.astimezone(timezone.utc), sweep, charge


def shadow_week_spend(conn, now: Optional[datetime] = None) -> float:
    """Sum legacy spend and current run charges in the trailing seven days."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=7)
    return sum(charge for when, _, charge in _shadow_charges(conn) if when >= cutoff)


def assert_reviewable(implementer_harness: str) -> None:
    """Shadow review must never cover Muse-authored PRs (self-review)."""
    if (implementer_harness or "").strip().lower() == "muse":
        raise ValueError("refusing muse-authored PR: shadow review cannot cover muse's own work")


def build_brief(pr_number: int, head_sha: str, diff: str, binding_review_text: str = "") -> str:
    """Build the Muse shadow-review prompt.

    Never includes the binding reviewer's text: the shadow verdict must be
    independent of the binding decision it will later be compared against.
    """
    del binding_review_text  # accepted for call-site symmetry, never rendered
    return (
        f"{SHADOW_PREFIX} review PR #{pr_number} at {head_sha} as a non-binding exercise.\n"
        "\n"
        "Checklist:\n"
        "- Does the diff implement what the PR description claims?\n"
        "- Are there correctness risks (wrong behavior, data loss, broken callers)?\n"
        "- Are there missing or inadequate tests for the changed behavior?\n"
        "\n"
        "Diff under review:\n"
        f"{diff}\n"
        "\n"
        f"Start your review with exactly: {SHADOW_PREFIX}\n"
        "End your review with exactly one line of the form: VERDICT: WOULD-APPROVE\n"
        "where the token is one of WOULD-APPROVE or WOULD-REQUEST-CHANGES\n"
        "(use WOULD-MERGE or WOULD-NOT-MERGE only when the PR is explicitly about merging)."
    )


def record_shadow_review(conn, pr_number: int, head_sha: str, implementer: tuple,
                         muse_verdict: str, review_url: str, cost_usd: float,
                         job_id: str) -> int:
    """Insert a shadow review row at dispatch time; returns the row id."""
    harness, model = implementer
    assert_reviewable(harness)
    if not _valid_cost(cost_usd):
        raise ValueError(f"shadow review cost estimate must be a positive finite number, got {cost_usd!r}")
    cur = conn.execute(
        "INSERT INTO shadow_reviews (pr_number, head_sha, implementer_harness, implementer_model,"
        " muse_verdict, muse_review_url, cost_usd, job_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (pr_number, head_sha, harness, model, muse_verdict, review_url, cost_usd, job_id,
         datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    return cur.lastrowid


def resolve_shadow_review(conn, row_id: int, binding_verdict: str, binding_reviewer: str) -> None:
    """Fill in the binding verdict and derived agreement/false-approval flags."""
    row = conn.execute(
        "SELECT muse_verdict FROM shadow_reviews WHERE id = ?", (row_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"no shadow review with id {row_id}")
    muse_verdict = row[0]
    conn.execute(
        "UPDATE shadow_reviews SET binding_verdict = ?, binding_reviewer = ?, agreement = ?,"
        " false_approval = ?, resolved_at = ? WHERE id = ?",
        (binding_verdict, binding_reviewer, int(agrees(muse_verdict, binding_verdict)),
         int(is_false_approval(muse_verdict, binding_verdict)),
         datetime.now(timezone.utc).isoformat(), row_id),
    )
    conn.commit()


def _resolved_rows(conn) -> list:
    """Resolved reviews for the qualification decision.

    ``cost_usd`` is the larger of the dispatch estimate and the captured job
    cost (same rule as the weekly cap), so an understated estimate cannot make
    the median cost look cheaper than the ledger says. With no captured cost the
    estimate stands.
    """
    actual = _job_costs(conn)
    cols = ["pr_number", "agreement", "false_approval", "cost_usd", "resolved_at"]
    rows = []
    for pr, agreement, false_approval, estimate, resolved_at, job_id in conn.execute(
            "SELECT pr_number, agreement, false_approval, cost_usd, resolved_at, job_id"
            " FROM shadow_reviews WHERE resolved_at IS NOT NULL").fetchall():
        cost = max(float(estimate or 0.0), actual.get(job_id, 0.0))
        rows.append(dict(zip(cols, (pr, agreement, false_approval, cost, resolved_at))))
    return rows


#: Maximum pinned diff size, shared by the live fetch and the fixture reader.
MAX_PINNED_DIFF_BYTES = 128 * 1024


def binding_reviews_on_head(reviews, *, repository: str, pr_number: int,
                            head_sha: str) -> list:
    """Binding reviews that provably decided this exact revision of this PR.

    One definition, shared by the settle path and the pinned fixture reader, so
    a revision can never be called eligible by one and unresolvable by the
    other. A review qualifies only when it names this repository, this PR and
    this head, carries a binding verdict, and is attributable (an id, a URL and
    a reviewer) — a ``COMMENTED`` or unattributable review decides nothing.
    """
    return [
        review for review in (reviews or [])
        if str(review.get("repository") or "").lower() == repository.lower()
        and review.get("pr_number") == pr_number
        and review.get("head_sha") == head_sha
        and review.get("verdict") in {"APPROVE", "REQUEST_CHANGES"}
        and review.get("id") and review.get("url") and review.get("reviewer")
    ]


def sole_binding_review_on_head(reviews, *, repository: str, pr_number: int,
                                head_sha: str) -> Optional[dict]:
    """The one binding review of this revision, or ``None`` if there isn't exactly one.

    Settlement can only score a comparison against a single binding verdict: two
    eligible reviews of the same head give no unambiguous answer, and a
    disagreeing pair would score the candidate differently depending on which
    was picked. Both the settle path and the pinned fixture reader route their
    cardinality check through here, so a revision can never be reported eligible
    by one and left unresolvable by the other (gh:#5821).
    """
    matches = binding_reviews_on_head(reviews, repository=repository,
                                      pr_number=pr_number, head_sha=head_sha)
    return matches[0] if len(matches) == 1 else None


def _read_pinned_fixture(path: str, pr_number: int) -> tuple[str, str, str, str]:
    """Load a pre-fetched pinned revision from disk, without touching the network.

    A ``dry_run`` only has to report whether a revision *would* be eligible, so
    it does not need to reach GitHub: it needs a revision to judge. Reading one
    the coordinator already fetched keeps the dry run runnable with no read App
    token and no egress, while leaving the eligibility verdict unchanged —
    ``_assert_implementer_provenance`` still proves the pinned head is the
    implementer worktree's verified revision, so a fixture naming some other
    revision is refused rather than qualified.

    The fixture supplies ``repository``, ``pr_number``, ``state``, ``head_sha``,
    ``branch``, ``reviews`` and either an inline ``diff`` or a ``diff_path``. It
    carries every fact the live fetch would have established, and is held to the
    same gates: no short or non-hex SHA, no unqualified repository, no oversized
    diff, no PR other than the one under review, no closed or merged PR, and no
    revision without an eligible binding review of that exact head to compare
    against. Without those, ``eligibility=eligible`` would rest on provenance
    and budget alone and claim more than the fixture proves.
    """
    if "SYNLYNK_JOB_ID" in os.environ:
        raise ValueError("Pinned diff fetch requires a coordinator outside job context")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"Pinned input is not readable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Pinned input must be a JSON object")

    repository = str(data.get("repository") or "")
    head = str(data.get("head_sha") or "")
    branch = str(data.get("branch") or "")
    diff = data.get("diff")
    if diff is None and data.get("diff_path"):
        with open(str(data["diff_path"]), encoding="utf-8") as handle:
            diff = handle.read(MAX_PINNED_DIFF_BYTES + 1)

    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository, re.ASCII):
        raise ValueError("Pinned input requires an owner/name repository")
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("Pinned input requires a full 40-character head SHA")
    if not branch or not isinstance(diff, str):
        raise ValueError("Pinned input requires a branch and a diff")
    if len(diff.encode("utf-8")) > MAX_PINNED_DIFF_BYTES:
        raise ValueError("Shadow review input exceeds its size limit")
    claimed = data.get("pr_number")
    # ``True == 1`` in Python, so a JSON boolean must not pass for PR #1.
    if isinstance(claimed, bool) or not isinstance(claimed, int) or claimed != pr_number:
        raise ValueError(f"Pinned input must name PR #{pr_number}")
    if str(data.get("state") or "").lower() != "open":
        raise ValueError("PR must be open")
    # Exactly one, as settlement requires: a fixture carrying two eligible
    # binding reviews of this head describes a comparison that settlement would
    # refuse to resolve, so it must not be reported eligible here (gh:#5821).
    if sole_binding_review_on_head(data.get("reviews"), repository=repository,
                                   pr_number=pr_number, head_sha=head) is None:
        raise ValueError(
            f"Pinned input requires exactly one eligible binding review on {head}")
    return repository.lower(), head, diff, branch


def _read_pinned_diff(pr_number: int) -> tuple[str, str, str, str]:
    """Fetch a size-bounded diff using the coordinator's dedicated read token."""
    if "SYNLYNK_JOB_ID" in os.environ:
        raise ValueError("Pinned diff fetch requires a coordinator outside job context")
    token = os.environ.get("SYNLYNK_SHADOW_READ_APP_TOKEN")
    repository = os.environ.get("SYNLYNK_SHADOW_REPOSITORY", "")
    if not token or not re.fullmatch(r"[\w.-]+/[\w.-]+", repository, re.ASCII):
        raise ValueError("Coordinator read App token and repository are required")

    def read(endpoint, accept, limit):
        request = Request(f"https://api.github.com/repos/{repository}/{endpoint}", headers={
            "Authorization": f"Bearer {token}",
            "Accept": accept,
        })
        with urlopen(request, timeout=15) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Shadow review input exceeds its size limit")
        return data.decode("utf-8")

    pr = json.loads(read(f"pulls/{pr_number}", "application/vnd.github+json", 1024 * 1024))
    if pr["state"] != "open":
        raise ValueError("PR must be open")
    base, head = pr["base"]["sha"], pr["head"]["sha"]
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (base, head)):
        raise ValueError("PR must have full base and head SHAs")
    head_repo = pr["head"].get("repo") or {}
    if head_repo.get("full_name", "").lower() != repository.lower():
        raise ValueError("Missing implementer provenance for the PR head repository")
    diff = read(f"compare/{base}...{head}", "application/vnd.github.diff",
                MAX_PINNED_DIFF_BYTES)
    return repository.lower(), head, diff, pr["head"]["ref"]


def _assert_implementer_provenance(conn, repository, head, branch):
    """Require a completed implementation job with a matching local revision."""
    from synlynk.db import _job_has_implementation_purpose

    jobs = conn.execute("""
        SELECT job_id, worktree_path, COALESCE(NULLIF(actual_harness, ''),
                                               NULLIF(harness, ''), agent)
        FROM daemon_jobs WHERE worktree_branch = ? AND status = 'done'
    """, (branch,)).fetchall()
    implementers = [row for row in jobs if _job_has_implementation_purpose(conn, row[0])]
    if len(implementers) != 1 or not all(implementers[0]):
        raise ValueError("missing or ambiguous implementer provenance")
    _, worktree, harness = implementers[0]
    assert_reviewable(harness)

    def git_read(*args):
        return subprocess.run(
            ["git", "-C", worktree, *args], check=True,
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()

    try:
        origin = git_read("config", "--get", "remote.origin.url")
        local_head = git_read("rev-parse", "--verify", "HEAD")
    except (OSError, subprocess.SubprocessError):
        raise ValueError("missing implementer worktree provenance") from None
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)(.+)",
                         origin, re.IGNORECASE)
    if not match or match[1].removesuffix(".git").lower() != repository or local_head != head:
        raise ValueError("stale implementer provenance for the pinned revision")


def deliver_pause_tickets(conn, send) -> int:
    """Retry pending deliveries. The sender must use the key for remote deduplication."""
    from synlynk.wal_ledger import write_transaction

    keys = conn.execute(
        """SELECT dedup_key FROM shadow_review_pause_outbox
           WHERE delivery_state = 'pending' AND updated_at <= datetime('now')"""
    ).fetchall()
    delivered = 0
    for (key,) in keys:
        with write_transaction(conn):
            # A future updated_at leases the pending row without a schema change.
            # The lease exceeds both subprocess timeouts and permits crash recovery.
            row = conn.execute("""
                UPDATE shadow_review_pause_outbox SET updated_at = datetime('now', '+5 minutes')
                WHERE dedup_key = ? AND delivery_state = 'pending' AND updated_at <= datetime('now')
                RETURNING reason, updated_at
            """, (key,)).fetchone()
            if row is None:
                continue
        reason, lease = row
        try:
            send(key, reason)
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
            with write_transaction(conn):
                conn.execute("""
                    UPDATE shadow_review_pause_outbox
                    SET attempt_count = attempt_count + 1, updated_at = datetime('now')
                    WHERE dedup_key = ? AND updated_at = ? AND delivery_state = 'pending'
                """, (key, lease))
            continue
        with write_transaction(conn):
            result = conn.execute("""
                UPDATE shadow_review_pause_outbox
                SET delivery_state = 'delivered', delivered_at = datetime('now'),
                    updated_at = datetime('now')
                WHERE dedup_key = ? AND updated_at = ? AND delivery_state = 'pending'
            """, (key, lease))
            delivered += result.rowcount
    return delivered


def _send_pause_ticket(key, reason):
    """Publish under a dedicated role App, recovering an already published marker."""
    from synlynk.dispatch import _isolated_gh_config_dir, _resolve_dispatch_gh_token

    repository = os.environ.get("SYNLYNK_SHADOW_REPOSITORY", "")
    role = os.environ.get("SYNLYNK_SHADOW_TICKET_ROLE")
    if "SYNLYNK_JOB_ID" in os.environ or not role or not re.fullmatch(
            r"[\w.-]+/[\w.-]+", repository, re.ASCII):
        raise RuntimeError("Pause ticket requires an external coordinator and ticket role")
    token = _resolve_dispatch_gh_token(role)
    if not token or token == os.environ.get("SYNLYNK_SHADOW_READ_APP_TOKEN"):
        raise RuntimeError("A separate ticket role App token is required")
    env = dict(os.environ, GH_TOKEN=token, GH_CONFIG_DIR=_isolated_gh_config_dir())
    marker = f"<!-- {key} -->"
    listed = subprocess.run(
        ["gh", "issue", "list", "--repo", repository, "--search", f'"{key}" in:body',
         "--state", "all", "--limit", "5", "--json", "number,body"],
        env=env, check=True, capture_output=True, text=True, timeout=10,
    )
    if not any(marker in (issue.get("body") or "").splitlines()
               for issue in json.loads(listed.stdout)):
        subprocess.run(
            ["gh", "issue", "create", "--repo", repository, "--title", "Shadow review paused",
             "--body", f"{reason}\n\n{marker}"],
            env=env, check=True, capture_output=True, timeout=30,
        )


def settle_exact_head(conn, job_id, *, repository, pr_number, current_head, reviews):
    """Compare a settled sample with coordinator-verified binding review evidence."""
    from synlynk.wal_ledger import write_transaction

    if not re.fullmatch(r"[0-9a-f]{40}", current_head):
        return False
    with write_transaction(conn):
        row = conn.execute("""
            SELECT head_sha, muse_verdict FROM shadow_reviews
            WHERE job_id = ? AND repository = ? AND pr_number = ?
              AND status = 'verdict_recorded' AND verdict_artifact_ref <> ''
              AND settled_at IS NOT NULL AND actual_cost_usd IS NOT NULL
              AND needs_reconciliation = 0
        """, (job_id, repository.lower(), pr_number)).fetchone()
        if row is None or row[1] not in VERDICTS:
            return False
        head, muse = row
        if head != current_head:
            conn.execute("UPDATE shadow_reviews SET status = 'stale' WHERE job_id = ?", (job_id,))
            return False
        binding = sole_binding_review_on_head(
            reviews, repository=repository, pr_number=pr_number, head_sha=head)
        if binding is None:
            return False
        verdict = binding["verdict"]
        conn.execute("""
            UPDATE shadow_reviews
            SET status = 'resolved', binding_review_id = ?, binding_review_url = ?,
                binding_reviewer = ?, binding_verdict = ?, binding_job_id = ?,
                agreement = ?, false_approval = ?, resolved_at = datetime('now')
            WHERE job_id = ?
        """, (binding["id"], binding["url"], binding["reviewer"], verdict, binding.get("job_id"),
              int(agrees(muse, verdict)), int(is_false_approval(muse, verdict)), job_id))
        return True


def cmd_shadow_review_run(pr_number: int, job_estimate: float = 1.0,
                          *, force_harness: Optional[str] = None) -> int:
    """Preview a pinned revision or refuse an unisolated live launch.

    In ``dry_run``, ``SYNLYNK_SHADOW_PINNED_INPUT`` must point at a pre-fetched
    revision on disk: the preview is offline by contract, needing no read App
    token and no network, and refuses rather than falling back to a live fetch.
    ``observe`` always fetches the live revision.
    """
    mode = os.environ.get("SYNLYNK_SHADOW_REVIEW_MODE")
    if mode is None and force_harness is None:
        return _legacy_shadow_review_run(job_estimate)
    if mode == "enforce":
        print("Shadow review enforce mode is unsupported")
        return 1
    if mode not in {"dry_run", "observe"}:
        print("Shadow review is off")
        return 1
    if force_harness != "muse" or pr_number <= 0:
        print("Shadow review requires a positive PR number and --force-harness muse")
        return 1
    from synlynk import _get_db

    if (mode == "observe" and os.environ.get("SYNLYNK_SHADOW_TICKET_ROLE")
            and "SYNLYNK_JOB_ID" not in os.environ):
        deliver_pause_tickets(_get_db(), _send_pause_ticket)

    # A dry run only reports eligibility, so it judges a revision the
    # coordinator already fetched instead of reaching GitHub itself. The fixture
    # carries the PR number, the open state and the binding review on that head,
    # and same-head provenance is still proved below, so this changes where the
    # revision comes from, never whether it qualifies.
    pinned_input = os.environ.get("SYNLYNK_SHADOW_PINNED_INPUT")
    try:
        if mode == "dry_run":
            # Fail closed: without a fixture a dry run has nothing offline to
            # judge, and falling back to the live fetch would quietly make it
            # network- and read-token-dependent again.
            if not pinned_input:
                raise ValueError(
                    "dry run requires an offline pinned revision in"
                    " SYNLYNK_SHADOW_PINNED_INPUT")
            repository, head, diff, branch = _read_pinned_fixture(pinned_input, pr_number)
        else:
            repository, head, diff, branch = _read_pinned_diff(pr_number)
        conn = _get_db()
        spend = shadow_week_spend(conn)
        budget_ok = shadow_budget_ok(spend, job_estimate, consecutive_failures=0)
        if not budget_ok:
            raise ValueError("budget_ok=False: shadow review budget exceeded")
        _assert_implementer_provenance(conn, repository, head, branch)
    except ValueError as exc:
        print(f"Shadow review refused: {exc}")
        return 1
    except (KeyError, URLError, OSError, sqlite3.Error) as exc:
        print(f"Shadow review preview refused ({type(exc).__name__})")
        return 1
    if mode == "observe":
        from synlynk.dispatch_pipeline import refuse_unisolated_shadow_worker

        try:
            refuse_unisolated_shadow_worker()
        except RuntimeError as exc:
            print(exc)
        return 1
    print(f"candidate=muse repository={repository} pr={pr_number} head={head}"
          f" diff_bytes={len(diff.encode('utf-8'))} week_spend={spend}"
          f" budget_ok={budget_ok} proposed_reservation_usd={PER_JOB_CAP}"
          " eligibility=eligible")
    return 0


def _legacy_shadow_review_run(job_estimate: float) -> int:
    """Muse shadow-review dispatch. Intentionally not wired yet.

    Wiring needs (a) a diff fetch through a role token (never raw ``gh``/the
    personal token), (b) a Muse role token, and (c) the P5-A shim refusal merged.
    Until then this only validates the budget and refuses, so no Muse review
    job can be dispatched by accident.
    """
    if os.environ.get("SYNLYNK_SHADOW_REVIEW_ENABLED") != "1":
        print("shadow review is disabled until the shim refusal ships"
              " (set SYNLYNK_SHADOW_REVIEW_ENABLED=1 to run)")
        return 1
    from synlynk import _get_db

    print(f"estimated_cost={job_estimate}")
    week_spend = shadow_week_spend(_get_db())
    if not shadow_budget_ok(week_spend=week_spend, job_estimate=job_estimate, consecutive_failures=0):
        print("shadow review budget exceeded")
        return 1
    print("shadow review dispatch is not wired yet: needs a role-token diff fetch and a Muse role token")
    return 1


def cmd_shadow_review_resolve(pr_number: int, verdict: Optional[str] = None,
                              reviewer: Optional[str] = None,
                              head_sha: Optional[str] = None) -> int:
    """Fill shadow rows for one PR revision with the binding verdict (supplied explicitly).

    A binding verdict belongs to the revision it reviewed, so only rows whose
    stored ``head_sha`` starts with ``--head-sha`` (and all share one identical
    stored value) are resolved; a
    shadow review of an earlier or later revision stays unresolved instead of
    being scored against a verdict that was never about it.

    The verdict is not read from GitHub here: that would need ``gh`` and this
    code must never use the personal token. Pass ``--verdict`` and ``--reviewer``
    (read them via ``synlynk gh --role qa -- pr view``).
    """
    from synlynk import _get_db

    if verdict not in ("APPROVE", "REQUEST_CHANGES"):
        print("--verdict APPROVE|REQUEST_CHANGES and --reviewer are required")
        return 1
    if not reviewer:
        print("--verdict APPROVE|REQUEST_CHANGES and --reviewer are required")
        return 1
    head_sha = (head_sha or "").strip().lower()
    if len(head_sha) < 7:
        print("--head-sha (the reviewed commit, at least 7 characters) is required")
        return 1
    conn = _get_db()
    matched = []
    columns = {row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")}
    legacy_filter = " AND status IS NULL" if "status" in columns else ""
    for rid, sha in conn.execute(
        "SELECT id, head_sha FROM shadow_reviews WHERE pr_number = ? AND resolved_at IS NULL"
        + legacy_filter,
        (pr_number,),
    ).fetchall():
        stored = (sha or "").strip().lower()
        # The supplied SHA must be a prefix of (or equal to) the stored one. A stored
        # abbreviation never matches a longer supplied SHA: it cannot prove it names
        # the same commit, so that row stays unresolved rather than risk mis-scoring.
        if stored.startswith(head_sha):
            matched.append((rid, stored))
    distinct = sorted({stored for _, stored in matched})
    # One --head-sha may select exactly one stored revision identity. Any two
    # different stored values (even when one prefixes the other) might be two
    # commits, so refuse before updating any row.
    if len(distinct) > 1:
        print(f"--head-sha {head_sha} is ambiguous for PR #{pr_number}: "
              f"matches {', '.join(distinct)}; pass a longer SHA")
        return 1
    rows = [rid for rid, _ in matched]
    for rid in rows:
        resolve_shadow_review(conn, rid, binding_verdict=verdict, binding_reviewer=reviewer)
    print(f"resolved {len(rows)} shadow review(s) for PR #{pr_number} at {head_sha} with {verdict}")
    return 0


def cmd_shadow_review_report() -> int:
    """Print the upgrade decision over resolved shadow reviews."""
    from synlynk import _get_db

    conn = _get_db()
    decision = upgrade_decision(_resolved_rows(conn))
    print(json.dumps(decision, indent=2))
    return 0
