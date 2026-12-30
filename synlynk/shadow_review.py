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


def cmd_shadow_review_run(pr_number: int, job_estimate: float = 1.0) -> int:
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
    for rid, sha in conn.execute(
        "SELECT id, head_sha FROM shadow_reviews WHERE pr_number = ? AND resolved_at IS NULL",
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
