from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

from synlynk.hud import CYCLES
from synlynk.migrations.runner import run_pending_migrations
from synlynk.taxonomy_standards import _taxonomy_label
from synlynk.merge_class import is_docs_only_change


def detect_remote_owner_repo() -> tuple:
    from synlynk import detect_remote_owner_repo as _detect_remote_owner_repo

    return _detect_remote_owner_repo()


def qa_gate_verdict(owner: str, repo: str, **kwargs) -> dict:
    from synlynk.qa_gate import qa_gate_verdict as _qa_gate_verdict

    return _qa_gate_verdict(owner, repo, **kwargs)


def _qa_gate_mode() -> str:
    from synlynk.qa_gate import _qa_gate_mode as mode

    return mode()


def _gh_pr_changed_files(pr_number) -> list:
    from synlynk.qa_gate import _gh_pr_changed_files as changed_files

    return changed_files(pr_number)


def check_pr_roadmap_gate(*args, **kwargs) -> dict:
    from synlynk.pr_check import check_pr_roadmap_gate as check_gate

    return check_gate(*args, **kwargs)


def _is_github_remote() -> bool:
    from synlynk.pr_multiplier import _is_github_remote as is_github_remote

    return is_github_remote()


def _current_pr_number(pr_number=None):
    from synlynk.pr_multiplier import _current_pr_number as current_pr_number

    return current_pr_number(pr_number=pr_number)


def _current_branch_name() -> str | None:
    """Best-effort current branch name, or None when it cannot be determined."""
    for args in (
        ["git", "branch", "--show-current"],
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
    ):
        try:
            proc = subprocess.run(args, capture_output=True, text=True, check=False)
        except Exception:
            continue
        if proc.returncode == 0:
            name = (proc.stdout or "").strip()
            if name and name != "HEAD":
                return name
    return None


def _extract_pr_review_cycles(pr_number):
    from synlynk.sentinel import _extract_pr_review_cycles as extract_pr_review_cycles

    return extract_pr_review_cycles(pr_number=pr_number)


def _apply_review_cycle_multiplier(conn, pr_number, changes_requested_count):
    from synlynk.pr_multiplier import _apply_review_cycle_multiplier as apply_multiplier

    return apply_multiplier(conn, pr_number, changes_requested_count)


def _cross_harness_review_required() -> bool:
    """Return the repository merge-policy setting for cross-harness review."""
    try:
        with open(os.path.join(os.getcwd(), ".synlynk", "policy.json"), encoding="utf-8") as fh:
            policy = json.load(fh)
        return bool(policy.get("overrides", {}).get("merge_authority", {}).get(
            "cross_harness_review_required", False
        ))
    except (OSError, TypeError, ValueError):
        return False


def _job_execution_identity(conn, job_id: str) -> tuple[str | None, str | None]:
    """Read the effective harness/model, preferring the cost ledger evidence."""
    row = conn.execute(
        """SELECT COALESCE(NULLIF(ce.harness, ''), NULLIF(dj.harness, ''), NULLIF(ce.agent, ''), NULLIF(dj.agent, '')),
                  COALESCE(NULLIF(ce.model, ''), NULLIF(dj.resolved_model, ''), NULLIF(dj.requested_model, ''))
             FROM cost_entries_effective ce
             LEFT JOIN daemon_jobs dj ON dj.job_id = ce.job_id
            WHERE ce.job_id=?
            ORDER BY ce.id DESC LIMIT 1""",
        (job_id,),
    ).fetchone()
    if row:
        return row[0], row[1]

    # A job can have completed successfully while its cost ledger row was lost
    # (for example, when terminal status was a false negative).  daemon_jobs is
    # still authoritative for the execution identity in that case.
    row = conn.execute(
        """SELECT COALESCE(NULLIF(harness, ''), NULLIF(agent, '')),
                         COALESCE(NULLIF(resolved_model, ''), NULLIF(requested_model, ''))
             FROM daemon_jobs WHERE job_id=?""",
        (job_id,),
    ).fetchone()
    return (row[0], row[1]) if row else (None, None)


def _job_has_implementation_purpose(conn, job_id: str | None) -> bool:
    """Accept typed dispatch purpose or one compatible legacy attestation."""
    if not job_id:
        return False
    row = conn.execute(
        "SELECT purpose FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    if not row:
        return False
    from synlynk.provenance import get_valid_job_provenance_attestation
    attestation = get_valid_job_provenance_attestation(conn, job_id)
    if attestation:
        return attestation["purpose"] == "implementation"
    attestation_exists = conn.execute(
        "SELECT 1 FROM job_provenance_attestations WHERE job_id=? LIMIT 1", (job_id,)
    ).fetchone() is not None
    if attestation_exists:
        return False
    return row[0] == "implementation"


def _job_provenance_source(conn, job_id: str) -> str:
    from synlynk.provenance import get_valid_job_provenance_attestation
    return "human attestation" if get_valid_job_provenance_attestation(conn, job_id) else "dispatch metadata"


def _pr_head_branch(pr_number: int) -> str | None:
    """Read a PR head branch without making the gate depend on GitHub success."""
    try:
        result = subprocess.run(
            ["gh", "pr", "view", str(int(pr_number)), "--json", "headRefName", "--jq", ".headRefName"],
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, ValueError):
        return None
    if result.returncode != 0:
        return None
    branch = (result.stdout or "").strip()
    return branch or None


def _implementation_job_from_branch(conn, pr_number: int) -> str | None:
    """Resolve dispatch provenance encoded by a PR head branch.

    Dispatch worktrees use ``dispatch/<harness>/job-<id>`` branches.  Require
    both the encoded harness and an existing daemon_jobs row so this fallback
    cannot turn an arbitrary branch name into implementation provenance.
    """
    branch = _pr_head_branch(pr_number)
    if not branch:
        return None
    match = re.fullmatch(r"dispatch/([^/]+)/((?:job-)[^/]+)", branch)
    if not match:
        return None
    harness, job_id = match.groups()
    row = conn.execute(
        """SELECT job_id, lower(COALESCE(NULLIF(harness, ''), agent, ''))
             FROM daemon_jobs WHERE job_id=? LIMIT 1""",
        (job_id,),
    ).fetchone()
    if row and row[1] == harness.lower() and _job_has_implementation_purpose(conn, row[0]):
        return row[0]
    return None


# Native reviewer cost_entries must be tagged with a review role so a
# reviewer stub cannot be mistaken for implementer identity (gh:#2095).
_NATIVE_REVIEW_ROLES = frozenset({"qa"})


def _native_cost_entry_identity(
    conn, pr_number: int, *, reviewer: bool
) -> tuple[str | None, str | None]:
    """Resolve native-session harness/model from role-tagged cost_entries.

    Reviewer rows require ``agent_role`` in ``_NATIVE_REVIEW_ROLES``. Implementer
    rows are every other native PR cost entry, including untagged historical
    implementer records. Ambiguous (2+) matches fail closed.
    """
    roles = tuple(sorted(_NATIVE_REVIEW_ROLES))
    placeholders = ",".join("?" for _ in roles)
    if reviewer:
        role_sql = f"AND lower(COALESCE(agent_role, '')) IN ({placeholders})"
    else:
        role_sql = f"AND lower(COALESCE(agent_role, '')) NOT IN ({placeholders})"
    rows = conn.execute(
        f"""SELECT COALESCE(NULLIF(harness, ''), NULLIF(agent, '')),
                         NULLIF(model, '')
             FROM cost_entries_effective
            WHERE pr_number=?
              AND job_id IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM daemon_jobs dj
                   WHERE dj.session_id=cost_entries_effective.session_id
                     AND (dj.purpose='shadow_review' OR dj.task_type='shadow-review')
              )
              {role_sql}
            ORDER BY id DESC LIMIT 2""",
        (pr_number, *roles),
    ).fetchall()
    return (rows[0][0], rows[0][1]) if len(rows) == 1 else (None, None)


def _implementation_identity_from_native_cost_entry(
    conn, pr_number: int
) -> tuple[str | None, str | None]:
    """Resolve implementation identity recorded by a native session."""
    ident = _native_cost_entry_identity(conn, pr_number, reviewer=False)
    if ident != (None, None):
        return ident
    try:
        from synlynk.native_capture import linked_session_identity
        linked = linked_session_identity(conn, pr_number, "implementer")
        if linked:
            return linked
    except Exception:
        pass
    return (None, None)


def _review_identity_from_native_cost_entry(
    conn, pr_number: int
) -> tuple[str | None, str | None]:
    """Resolve reviewer identity recorded by a native session."""
    ident = _native_cost_entry_identity(conn, pr_number, reviewer=True)
    if ident != (None, None):
        return ident
    try:
        from synlynk.native_capture import linked_session_identity
        linked = linked_session_identity(conn, pr_number, "reviewer")
        if linked:
            return linked
    except Exception:
        pass
    return (None, None)


def _review_job_for_pr(conn, pr_number: int):
    """Return the unique typed review job whose exact effect target is this PR."""
    target = f"pr:{int(pr_number)}"
    rows = conn.execute(
        """SELECT job_id, gh_write_author, started_at, completed_at
             FROM daemon_jobs
            WHERE purpose='review' AND gh_write_target=?
              AND COALESCE(task_type, '') != 'shadow-review'
              AND gh_write_expect='review_posted'
            ORDER BY job_id""", (target,)
    ).fetchall()
    if not rows:
        return None
    try:
        result = subprocess.run(
            ["gh", "pr", "view", str(int(pr_number)), "--json", "reviews"],
            capture_output=True, text=True, check=False,
        )
        reviews = json.loads(result.stdout).get("reviews", []) if result.returncode == 0 else []
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None
    from synlynk.gh_verify import _gh_logins_match, _parse_iso8601
    matching_jobs = []
    for job_id, expected_actor, started_at, completed_at in rows:
        if not expected_actor or not started_at:
            continue
        started = _parse_iso8601(started_at, naive_as="local")
        completed = _parse_iso8601(completed_at, naive_as="local") if completed_at else None
        if not started:
            continue
        for review in reviews:
            if not isinstance(review, dict):
                continue
            submitted_at = review.get("submittedAt")
            submitted = _parse_iso8601(submitted_at) if submitted_at else None
            if (
                _gh_logins_match((review.get("author") or {}).get("login"), expected_actor)
                and submitted
                and submitted >= started
                and (completed is None or submitted <= completed)
            ):
                matching_jobs.append((job_id, expected_actor))
                break
    return matching_jobs[0] if len(matching_jobs) == 1 else None


def _emit_missing_provenance_hint(pr_number: int) -> None:
    """Nudge interactive callers to record the cost/job link before retrying."""
    print(
        "Hint: interactive/native sessions should record provenance with "
        "synlynk cost log --pr <pr-number> --harness <harness> before re-running "
        f"pr check for PR #{pr_number}.",
        file=sys.stderr,
    )


def _emit_missing_review_provenance_hint(pr_number: int) -> None:
    """Nudge native reviewers to record a role-tagged cost row before retrying."""
    print(
        "Hint: native/interactive reviewers should record provenance with "
        "synlynk cost log --pr <pr-number> --harness <harness> --role qa "
        "--model <model> before re-running "
        f"pr check for PR #{pr_number}.",
        file=sys.stderr,
    )


def _pr_closing_issue_numbers(pr_number: int) -> list[int]:
    """Read GitHub's closing-issue references for a PR, or return none on failure."""
    try:
        result = subprocess.run(
            [
                "gh", "pr", "view", str(int(pr_number)),
                "--json", "closingIssuesReferences",
                "--jq", "[.closingIssuesReferences[].number]",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, ValueError):
        return []
    if result.returncode != 0:
        return []
    try:
        numbers = json.loads(result.stdout or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(numbers, list):
        return []
    return sorted({int(number) for number in numbers if str(number).isdigit()})


def _implementation_job_from_linked_issues(conn, pr_number: int) -> tuple[str | None, str | None]:
    """Find implementation provenance through a PR's linked story issue.

    Jobs created from a story can predate the PR number, leaving the optional
    capability-rating PR association unset. GitHub's closing-issue relation is
    the durable link between that PR and its story. Ambiguous stories fail
    closed; harness/model identity still comes from the job cost ledger.
    """
    issue_numbers = _pr_closing_issue_numbers(pr_number)
    if not issue_numbers:
        return None, None

    clauses = []
    params = []
    for number in issue_numbers:
        clauses.append("gh_issue IN (?, ?) OR story_id=?")
        params.extend((str(number), f"#{number}", f"story-issue-{number}"))
    stories = conn.execute(
        "SELECT DISTINCT story_id FROM stories WHERE " + " OR ".join(f"({c})" for c in clauses),
        params,
    ).fetchall()
    story_ids = [row[0] for row in stories]
    if len(story_ids) != 1:
        return None, None

    rows = conn.execute(
        """SELECT DISTINCT ce.job_id, ce.story_id
            FROM cost_entries_effective ce
             JOIN daemon_jobs dj ON dj.job_id=ce.job_id
            WHERE ce.story_id=?
            ORDER BY ce.id DESC""",
        (story_ids[0],),
    ).fetchall()
    rows = [row for row in rows if _job_has_implementation_purpose(conn, row[0])]
    return (rows[0][0], rows[0][1]) if len(rows) == 1 else (None, None)


def _shadow_harnesses() -> frozenset:
    """Shadow-only harnesses from capability_policy.shadow_only_harnesses (default muse)."""
    try:
        from synlynk.capability_probe import _shadow_only_harnesses

        return frozenset(_shadow_only_harnesses())
    except Exception:
        return frozenset({"muse"})


_TRUSTED_POLICY_REF = "origin/main"


def _trusted_policy() -> dict:
    """Policy as committed on ``origin/main``; ``{}`` (fail closed) on any error.

    The shadow-review upgrade is a promotion decision, so it must not be
    readable from the caller's own worktree: a shadow harness can edit
    ``.synlynk/policy.json`` in its checkout, and that edit must never lift the
    gate. Only a change that has been reviewed and merged into the trusted ref
    counts. A missing ref, missing file, git failure or malformed JSON all read
    as "not upgraded".
    """
    try:
        raw = subprocess.check_output(
            ["git", "-C", os.getcwd(), "show", f"{_TRUSTED_POLICY_REF}:.synlynk/policy.json"],
            stderr=subprocess.DEVNULL, timeout=10, text=True,
        )
        policy = json.loads(raw)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    return policy if isinstance(policy, dict) else {}


def _shadow_review_upgraded(harness: str | None = None) -> bool:
    """Return whether a shadow harness review now counts as binding (P5.4).

    Reads ``overrides.merge_authority.shadow_review.upgraded`` from the policy
    committed on ``origin/main`` (see ``_trusted_policy``), never from the
    working tree; default ``False``. Shadow jobs are dispatched with
    ``purpose='shadow_review'``, so they never match ``_review_job_for_pr``
    (``purpose='review'`` only) regardless of this flag.
    """
    try:
        node = (
            _trusted_policy()
            .get("overrides", {})
            .get("merge_authority", {})
            .get("shadow_review", {})
            .get("upgraded", False)
        )
    except (TypeError, AttributeError):
        return False
    if isinstance(node, dict):
        key = (harness or "").lower()
        return node.get(key, node.get("muse", False)) is True
    return node is True


def _shadow_only_review_block(conn, pr_number: int) -> str | None:
    """Return a block message when the PR's review was authored by a shadow-only harness.

    Independent of ``cross_harness_review_required`` and of its observe/enforce
    mode: a shadow harness's review (not upgraded by policy) never satisfies the
    non-authoring review gate, so callers treat a non-None result as a hard block.
    """
    review = _review_job_for_pr(conn, pr_number)
    reviewing_identity = (
        _job_execution_identity(conn, review[0])
        if review
        else _review_identity_from_native_cost_entry(conn, pr_number)
    )
    harness = (reviewing_identity[0] or "").lower()
    if harness in _shadow_harnesses() and not _shadow_review_upgraded(reviewing_identity[0]):
        return (
            f"review by {reviewing_identity[0]} is shadow-only and cannot satisfy "
            "the non-authoring review gate"
        )
    return None


def _cross_harness_review_verdict(conn, pr_number: int) -> tuple[bool, str]:
    """Verify that the implementation and review jobs use different harness+models."""
    shadow_block = _shadow_only_review_block(conn, pr_number)
    if shadow_block:
        return False, shadow_block
    if not _cross_harness_review_required():
        return True, "cross-harness review policy disabled"

    implementation = conn.execute(
        """SELECT DISTINCT ce.job_id
             FROM capability_ratings cr
             JOIN cost_entries_effective ce ON ce.story_id=cr.story_id
            LEFT JOIN daemon_jobs dj ON dj.job_id=ce.job_id
            WHERE cr.pr_number=?
            ORDER BY ce.id DESC""",
        (pr_number,),
    ).fetchall()
    implementation = [row for row in implementation if _job_has_implementation_purpose(conn, row[0])]
    implementation_job_id = implementation[0][0] if len(implementation) == 1 else None
    if len(implementation) > 1:
        return False, f"ambiguous implementation job provenance for PR #{pr_number}"
    if not implementation_job_id:
        exact = conn.execute(
            """SELECT DISTINCT ce.job_id FROM cost_entries_effective ce JOIN daemon_jobs dj ON dj.job_id=ce.job_id
                WHERE ce.pr_number=? ORDER BY ce.id""",
            (pr_number,),
        ).fetchall()
        exact = [row for row in exact if _job_has_implementation_purpose(conn, row[0])]
        if len(exact) == 1:
            implementation_job_id = exact[0][0]
        elif len(exact) > 1:
            return False, f"ambiguous implementation job provenance for PR #{pr_number}"
    if not implementation_job_id:
        implementation_job_id, _ = _implementation_job_from_linked_issues(conn, pr_number)
    if not implementation_job_id:
        implementation_job_id = _implementation_job_from_branch(conn, pr_number)

    implementing_identity = (
        _job_execution_identity(conn, implementation_job_id)
        if implementation_job_id
        else _implementation_identity_from_native_cost_entry(conn, pr_number)
    )

    review = _review_job_for_pr(conn, pr_number)
    reviewing_identity = (
        _job_execution_identity(conn, review[0])
        if review
        else _review_identity_from_native_cost_entry(conn, pr_number)
    )

    if not implementation_job_id and not any(implementing_identity):
        _emit_missing_provenance_hint(pr_number)
        return False, f"no implementing job provenance found for PR #{pr_number}"
    if not review and not any(reviewing_identity):
        _emit_missing_review_provenance_hint(pr_number)
        return False, f"no reviewing job provenance found for PR #{pr_number}"

    reviewing_label = review[0] if review else "native cost record"
    if not all(implementing_identity + reviewing_identity):
        return False, (
            f"incomplete harness/model provenance (implementing={implementation_job_id}, "
            f"reviewing={reviewing_label})"
        )
    if implementing_identity == reviewing_identity:
        return False, (
            f"implementing and reviewing jobs use the same harness+model "
            f"({implementing_identity[0]} / {implementing_identity[1]})"
        )
    if implementing_identity[0] == reviewing_identity[0]:
        return False, (
            f"implementing and reviewing jobs use the same harness "
            f"({implementing_identity[0]}); cross-harness review requires "
            "a different harness even when the model differs"
        )
    source = (
        _job_provenance_source(conn, implementation_job_id)
        if implementation_job_id else "native cost record"
    )
    review_source = "dispatch metadata" if review else "native cost record"
    return True, (
        f"implementation {implementing_identity[0]} / {implementing_identity[1]} ({source}) "
        f"reviewed by {reviewing_identity[0]} / {reviewing_identity[1]} ({review_source})"
    )

_ORG_DOMAINS = (
    "personalization",
    "monetization",
    "adtech",
    "workflow",
    "analytics",
    "growth",
    "content",
    "platform",
    "identity",
)

_DISCIPLINES = (
    "architecture",
    "frontend",
    "backend",
    "data",
    "ml",
    "testing",
    "security",
    "devops",
    "docs",
)

_ROLES = ("architect", "dev", "pm", "tpm", "qa", "designer", "marketing")
_STAGES = tuple(CYCLES)
_ORG_DOMAIN_DRIFT_MAP = {
    "developer_experience": "platform",
    "marketing": "growth",
}

# gh:#1995 root cause: at 50, _PROJECT_DOC_KEEP_N was far smaller than the
# rate cost_entries grows, so nearly every regen truncated the git-tracked
# costs.md to its last 50 rows -- the live window slid on almost every PR
# touching cost logging, indistinguishable in a PR diff from data loss.
# state.db never actually loses rows; _rotate_project_doc()'s archive file
# (written to the shared, persistent .synlynk/project-docs/archive/ -- NOT
# worktree-scoped, since _synlynk_project_docs_dir() resolves through
# _project_root()'s `git rev-parse --git-common-dir`, identical across every
# linked worktree) is gitignored by this repo's own .gitignore, by design,
# not by accident. Raised from 50 to 500 to make window-slide churn rare in
# practice (see _rotate_project_doc below, which also best-effort `git add`s
# freshly created archive and cursor files -- a no-op here since the paths are
# gitignored, but it closes the real worktree-loss case for a non-migrated
# synlynk-managed repo where the archive path is the tracked, worktree-local
# one). The archive high-water mark below also prevents repeated regens from
# appending the full overflow slice again.
_PROJECT_DOC_KEEP_N = 500

# Bump when a new schema migration is added.  This is deliberately kept in
# SQLite's small built-in metadata slot so checking it does not touch the DB
# file or create a backup on already-migrated connections.
# Version 13 adds the append-only job truth ledger and immutable effect contracts.
# Version 14 adds structured lifecycle telemetry ingestion; version 15 adds
# the legacy-vs-oracle shadow projection used by the status-truth pilot.
# Versions 1-15 are frozen in _run_legacy_migration_and_repairs (synlynk/db.py);
# versions 16+ live in synlynk/migrations/runner.py:MIGRATIONS. user_version
# on the live DB advances via the runner, not this constant — see
# synlynk/migrations/__init__.py for the split.
_DB_MIGRATION_VERSION = 15

_GENERATORS_BY_FILENAME = {
    "todo.md": "_generate_todo_md",
    "roadmap.md": "_generate_roadmap_md",
    "memory.md": "_write_memory_md",
    "costs.md": "_generate_costs_md",
}


def _validate_enum_value(field_name: str, value: str, allowed: tuple[str, ...]) -> str:
    normalized = str(value).strip()
    if normalized not in allowed:
        allowed_list = ", ".join(allowed)
        raise ValueError(f"Invalid {field_name} {value!r}. Allowed values: {allowed_list}")
    return normalized


def _normalize_capability_tags(
    engg_domain: str | None,
    org_domain: str | None,
    *,
    discipline: str | None = None,
    role: str | None = None,
    stage: str | None = None,
) -> tuple[str, str, str, str, str]:
    if discipline is not None and engg_domain is not None and discipline != engg_domain:
        raise ValueError(
            "engg_domain and discipline must match while engg_domain remains the legacy alias"
        )

    discipline_value = discipline if discipline is not None else engg_domain
    if discipline_value is None:
        discipline_value = "backend"
    org_value = org_domain if org_domain is not None else "platform"
    role_value = role if role is not None else "dev"
    stage_value = stage if stage is not None else "open"

    discipline_value = _validate_enum_value("discipline", discipline_value, _DISCIPLINES)
    org_value = _validate_enum_value("org_domain", org_value, _ORG_DOMAINS)
    role_value = _validate_enum_value("role", role_value, _ROLES)
    stage_value = _validate_enum_value("stage", stage_value, _STAGES)
    return discipline_value, org_value, role_value, stage_value


def _resolve_workspace_root() -> str:
    """Return the git workspace root, falling back to the current directory."""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
        ).decode().strip()
    except Exception:
        return os.getcwd()


def _normalize_stack_tags(stack_tags: list) -> list:
    """Return a deduplicated list of stack tags with surrounding whitespace trimmed."""
    normalized = []
    seen = set()
    for tag in stack_tags or []:
        value = str(tag).strip()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized


def _detect_stack_tags(workspace_root: str = None) -> list:
    """Detect stack tags via the existing repository fingerprint helper."""
    from synlynk import fingerprint_stack

    root = workspace_root or _resolve_workspace_root()
    return _normalize_stack_tags(fingerprint_stack(root))

class MigrationImportError(RuntimeError):
    pass

def _parse_memory_md(content: str) -> list:
    sections = []
    current_section = None
    current_body = []
    for line in content.splitlines(keepends=True):
        m = re.match(r'^## (.+)', line)
        if m:
            if current_section is not None:
                body = ''.join(current_body).strip()
                author_m = re.search(r'\[@(\w+)\]', body)
                sections.append({'section': current_section, 'body': body,
                                 'author': author_m.group(1) if author_m else None})
            current_section = m.group(1).strip()
            current_body = []
        elif current_section is not None:
            current_body.append(line)
    if current_section is not None and current_body:
        body = ''.join(current_body).strip()
        author_m = re.search(r'\[@(\w+)\]', body)
        sections.append({'section': current_section, 'body': body,
                         'author': author_m.group(1) if author_m else None})
    return sections

def _parse_roadmap_md(content: str) -> tuple:
    arcs, phases, current_arc = [], [], None
    for line in content.splitlines():
        arc_m = re.match(r'^## (v[\d.]+[\w.-]*)\s*[-—]?\s*(.*)', line)
        if arc_m:
            version = arc_m.group(1).strip()
            title = arc_m.group(2).strip() or None
            goal_m = re.search(r'<!--\s*goal:(\S+)\s*-->', line)
            goal_id = goal_m.group(1) if goal_m else None
            if title:
                title = re.sub(r'<!--\s*goal:\S+\s*-->', '', title).strip() or None
            status = ('shipped' if ('✅' in line or 'shipped' in line.lower()) else
                      'in_progress' if ('🚧' in line or 'in progress' in line.lower()) else 'planned')
            current_arc = {'version': version, 'title': title, 'status': status, 'goal_id': goal_id}
            arcs.append(current_arc)
            continue
        if current_arc is None:
            continue
        phase_m = re.match(r'^[-*]\s+(.+)', line)
        if phase_m:
            text = phase_m.group(1).strip()
            priority = next((p for p in ('P0', 'P1', 'daily-driver')
                             if f'({p})' in text or f'[{p}]' in text), None)
            status = ('shipped' if '✅' in text else
                      'in_progress' if '🚧' in text else 'planned')
            phases.append({'arc_version': current_arc['version'], 'phase_title': text,
                           'status': status, 'priority': priority, 'story_id': None, 'notes': None})
    return arcs, phases


def detect_roadmap_doc_drift(old_content: str, new_content: str) -> dict:
    """Compare two roadmap.md versions and report structural drift."""
    old_arcs, old_phases = _parse_roadmap_md(old_content)
    new_arcs, new_phases = _parse_roadmap_md(new_content)

    def _norm_phase_title(title: str) -> str:
        text = re.sub(r"^\[[ xX]\]\s*", "", title.strip())
        text = text.replace("✅", "").replace("🚧", "")
        text = re.sub(r"\s*\((P0|P1|daily-driver)\)\s*", " ", text)
        text = re.sub(r"\s*\[(P0|P1|daily-driver)\]\s*", " ", text)
        return re.sub(r"\s+", " ", text).strip().lower()

    old_arc_map = {arc["version"]: arc for arc in old_arcs}
    new_arc_map = {arc["version"]: arc for arc in new_arcs}
    old_versions = set(old_arc_map)
    new_versions = set(new_arc_map)
    added_arcs = sorted(new_versions - old_versions)
    removed_arcs = sorted(old_versions - new_versions)
    changed_arcs = []
    for version in sorted(old_versions & new_versions):
        old_arc, new_arc = old_arc_map[version], new_arc_map[version]
        for field in ("title", "status", "goal_id"):
            if old_arc.get(field) != new_arc.get(field):
                changed_arcs.append({
                    "version": version, "field": field,
                    "old": old_arc.get(field), "new": new_arc.get(field),
                })

    def _phase_key(phase: dict) -> tuple:
        return (phase["arc_version"], _norm_phase_title(phase["phase_title"]))

    old_phase_map = {_phase_key(phase): phase for phase in old_phases}
    new_phase_map = {_phase_key(phase): phase for phase in new_phases}
    old_keys = set(old_phase_map)
    new_keys = set(new_phase_map)
    added_phases = [new_phase_map[key]["phase_title"] for key in sorted(new_keys - old_keys)]
    removed_phases = [old_phase_map[key]["phase_title"] for key in sorted(old_keys - new_keys)]
    changed_phases = []
    for key in sorted(old_keys & new_keys):
        old_phase, new_phase = old_phase_map[key], new_phase_map[key]
        if (old_phase.get("status") != new_phase.get("status")
                or old_phase.get("priority") != new_phase.get("priority")):
            changed_phases.append(new_phase["phase_title"])

    return {
        "has_drift": bool(added_arcs or removed_arcs or changed_arcs
                           or added_phases or removed_phases or changed_phases),
        "added_arcs": added_arcs, "removed_arcs": removed_arcs,
        "changed_arcs": changed_arcs, "added_phases": added_phases,
        "removed_phases": removed_phases, "changed_phases": changed_phases,
    }


def _parse_costs_md(content: str) -> list:
    rows = []
    for line in content.splitlines():
        if not line.startswith('|') or '---' in line:
            continue
        cells = [c.strip().lstrip('~') for c in line.split('|')[1:-1]]
        if len(cells) < 2:
            continue
        date = cells[0]
        if not date or not re.match(r'\d{4}', date) or date.lower() in ('date', 'session', 'timestamp'):
            continue
        def _int(v):
            try: return int(v.replace(',', ''))
            except: return None
        def _float(v):
            for prefix in ("[est] ", "[est?] ", "[legacy] "):
                if v.startswith(prefix):
                    v = v[len(prefix):]
                    break
            try: return float(v.replace('$', '').replace(',', ''))
            except: return None
        rows.append({'session_date': date,
                     'agent': cells[1] if len(cells) > 1 else None,
                     'model': cells[2] if len(cells) > 2 else None,
                     'input_tokens': _int(cells[3]) if len(cells) > 3 else None,
                     'output_tokens': _int(cells[4]) if len(cells) > 4 else None,
                     'cache_read_tokens': _int(cells[5]) if len(cells) > 5 else None,
                     'total_cost_usd': _float(cells[6]) if len(cells) > 6 else None,
                     'notes': cells[7] if len(cells) > 7 else None})
    return rows

def _parse_devlog_file(content: str, author: str) -> list:
    entries, current_date, current_title, current_body = [], None, None, []
    for line in content.splitlines(keepends=True):
        m = re.match(r'^## (\d{4}-\d{2}-\d{2})(?:\s*[—-]\s*(?:Session:\s*)?(.+))?', line)
        if m:
            if current_date and current_body:
                entries.append({'author': author, 'entry_date': current_date,
                                 'session_title': current_title, 'body': ''.join(current_body).strip()})
            current_date = m.group(1)
            raw = m.group(2)
            current_title = raw.strip() if raw else None
            current_body = []
        elif current_date is not None:
            current_body.append(line)
    if current_date and current_body:
        entries.append({'author': author, 'entry_date': current_date,
                         'session_title': current_title, 'body': ''.join(current_body).strip()})
    return entries

def _parse_todo_metadata(content: str) -> list:
    results = []
    for line in content.splitlines():
        id_m = re.search(r'<!--\s*id:(story-[\w-]+)\s*-->', line)
        if not id_m:
            continue
        gh_m = re.search(r'<!--\s*gh:(#\d+)\s*-->', line)
        pri_m = re.search(r'<!--\s*priority:([\w-]+)\s*-->', line)
        if gh_m or pri_m:
            results.append({'story_id': id_m.group(1),
                             'gh_issue': gh_m.group(1) if gh_m else None,
                             'priority': pri_m.group(1) if pri_m else None})
    return results

def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def upsert_model_family(conn: sqlite3.Connection, family) -> None:
    """Insert or refresh a canonical ModelFamily."""
    from synlynk.models import family_to_dict

    value = family_to_dict(family)
    conn.execute(
        """INSERT INTO model_families
           (family_id, provider, context_geometry, native_features, prompt_adapter)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(family_id) DO UPDATE SET provider=excluded.provider,
             context_geometry=excluded.context_geometry,
             native_features=excluded.native_features,
             prompt_adapter=excluded.prompt_adapter,
             updated_at=CURRENT_TIMESTAMP""",
        (value["family_id"], value["provider"], json.dumps(value["context_geometry"]),
         json.dumps(value["native_features"]), json.dumps(value["prompt_adapter"])),
    )


def upsert_model(conn: sqlite3.Connection, model) -> None:
    """Insert or refresh a model, creating a minimal family for discoveries."""
    from synlynk.models import ModelFamily

    if not _table_exists(conn, "models"):
        _migrate_db(conn)
    family_id = model.family_id
    if not conn.execute("SELECT 1 FROM model_families WHERE family_id=?", (family_id,)).fetchone():
        upsert_model_family(conn, ModelFamily(family_id, "unknown"))
    value = model
    geometry = value.context_geometry
    payload = {
        "input_per_1k": value.rates.input_per_1k,
        "output_per_1k": value.rates.output_per_1k,
        "cache_read_per_1k": value.rates.cache_read_per_1k,
        "reasoning_per_1k": value.rates.reasoning_per_1k,
    }
    conn.execute(
        """INSERT INTO models
           (model_id, family_id, harness_binding, locality, quantization, rates,
            entitlement_tier, context_geometry, native_features, discovered, discovery_source)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(model_id) DO UPDATE SET family_id=excluded.family_id,
             harness_binding=excluded.harness_binding, locality=excluded.locality,
             quantization=excluded.quantization, rates=excluded.rates,
             entitlement_tier=excluded.entitlement_tier, context_geometry=excluded.context_geometry,
             native_features=excluded.native_features, discovered=excluded.discovered,
             discovery_source=excluded.discovery_source, updated_at=CURRENT_TIMESTAMP""",
        (value.model_id, value.family_id, value.harness_binding, value.locality,
         value.quantization, json.dumps(payload), value.entitlement_tier.value,
         json.dumps(geometry.__dict__) if geometry else None,
         json.dumps(list(value.native_features)), int(value.discovered), value.discovery_source),
    )


def list_models(conn: sqlite3.Connection, harness: str | None = None) -> list[dict]:
    query = "SELECT * FROM models"
    params = ()
    if harness:
        query += " WHERE harness_binding=?"
        params = (harness,)
    query += " ORDER BY model_id"
    cursor = conn.execute(query, params)
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def get_model(conn: sqlite3.Connection, model_id: str) -> dict | None:
    cursor = conn.execute("SELECT * FROM models WHERE model_id=?", (model_id,))
    row = cursor.fetchone()
    return dict(zip([item[0] for item in cursor.description], row)) if row else None


def query_models(conn: sqlite3.Connection, harness: str | None = None) -> list[dict]:
    """Named query helper for integrations that prefer query terminology."""
    return list_models(conn, harness=harness)


def query_model(conn: sqlite3.Connection, model_id: str) -> dict | None:
    return get_model(conn, model_id)


_HARNESS_MODEL_CATALOG_FIELDS = (
    "rate_input_per_mtok", "rate_output_per_mtok", "rate_cache_read_per_mtok",
    "rate_cache_write_per_mtok", "rate_tool_use_per_mtok", "rate_currency",
    "rate_source", "complexity_tier", "max_effort_level", "context_window_tokens",
    "max_output_tokens", "discovered_at",
)


def upsert_harness_model(
    conn: sqlite3.Connection,
    harness_name: str,
    model_id: str,
    *,
    provider: str = "native",
    first_seen_at: str | None = None,
    last_seen_at: str | None = None,
    status: str = "active",
    superseded_by: str | None = None,
    discovery_source: str = "curated",
    rate_input_per_mtok: float | None = None,
    rate_output_per_mtok: float | None = None,
    rate_cache_read_per_mtok: float | None = None,
    rate_cache_write_per_mtok: float | None = None,
    rate_tool_use_per_mtok: float | None = None,
    rate_currency: str = "usd",
    rate_source: str | None = None,
    complexity_tier: str | None = None,
    max_effort_level: str | None = None,
    context_window_tokens: int | None = None,
    max_output_tokens: int | None = None,
    discovered_at: str | None = None,
) -> None:
    """Insert or refresh a provider-specific discovered harness model."""
    from synlynk.models import is_plausible_model_id

    if not is_plausible_model_id(model_id):
        return
    now = datetime.now(timezone.utc).isoformat()
    first_seen_at = first_seen_at or now
    last_seen_at = last_seen_at or now
    discovered_at = discovered_at or last_seen_at
    values = {
        "rate_input_per_mtok": rate_input_per_mtok,
        "rate_output_per_mtok": rate_output_per_mtok,
        "rate_cache_read_per_mtok": rate_cache_read_per_mtok,
        "rate_cache_write_per_mtok": rate_cache_write_per_mtok,
        "rate_tool_use_per_mtok": rate_tool_use_per_mtok,
        "rate_currency": rate_currency,
        "rate_source": rate_source,
        "complexity_tier": complexity_tier,
        "max_effort_level": max_effort_level,
        "context_window_tokens": context_window_tokens,
        "max_output_tokens": max_output_tokens,
        "discovered_at": discovered_at,
    }
    columns = ["harness_name", "model_id", "first_seen_at", "last_seen_at", "status",
               "superseded_by", "discovery_source", "provider", *_HARNESS_MODEL_CATALOG_FIELDS]
    params = [harness_name, model_id, first_seen_at, last_seen_at, status, superseded_by,
              discovery_source, provider, *(values[name] for name in _HARNESS_MODEL_CATALOG_FIELDS)]
    updates = ["last_seen_at=excluded.last_seen_at", "status=excluded.status",
               "superseded_by=excluded.superseded_by", "discovery_source=excluded.discovery_source"]
    updates.extend(f"{name}=excluded.{name}" for name in _HARNESS_MODEL_CATALOG_FIELDS)
    conn.execute(
        f"INSERT INTO harness_models ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)}) "
        f"ON CONFLICT(harness_name, model_id, provider) DO UPDATE SET {', '.join(updates)}",
        params,
    )


def get_active_harness_models(
    conn: sqlite3.Connection | None, harness: str | None = None, tier: str | None = None,
) -> list[dict]:
    """Return active catalog models, newest discoveries first.

    An unavailable connection or an unmigrated database has no active models.
    """
    if conn is None:
        return []
    clauses = ["status='active'"]
    params: list[object] = []
    if harness is not None:
        clauses.append("harness_name=?")
        params.append(harness)
    if tier is not None:
        clauses.append("complexity_tier=?")
        params.append(tier)
    try:
        cursor = conn.execute(
            f"SELECT * FROM harness_models WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE "
            "WHEN discovery_source IN ('curated', 'curated_fallback') THEN 0 "
            "WHEN discovery_source = 'config_file' THEN 1 "
            "WHEN discovery_source LIKE 'cli:%' THEN 2 "
            "WHEN discovery_source = 'self_report' THEN 3 "
            "WHEN discovery_source = 'execution_log' THEN 4 "
            "ELSE 5 END ASC, discovered_at DESC",
            params,
        )
    except sqlite3.ProgrammingError:
        # Dispatch callers may retain a connection that another owner closed.
        return []
    except sqlite3.OperationalError as exc:
        if "no such table: harness_models" in str(exc):
            return []
        raise
    return [dict(zip((item[0] for item in cursor.description), row)) for row in cursor.fetchall()]


def _get_db():
    """Lazy compatibility access to the package DB connection."""
    from synlynk import _get_db as get_db

    return get_db()


def _migrate_onboarding_sessions(conn: sqlite3.Connection) -> None:
    """Create the onboarding session ledger when it is missing."""
    from synlynk.db_schema import ONBOARDING_SESSIONS_SCHEMA

    conn.executescript(ONBOARDING_SESSIONS_SCHEMA)


def _migrate_greenfield_sessions(conn: sqlite3.Connection) -> None:
    """Create the greenfield session ledger when it is missing (v0.28.5)."""
    from synlynk.db_schema import GREENFIELD_SESSIONS_SCHEMA

    conn.executescript(GREENFIELD_SESSIONS_SCHEMA)


def _run_harness_rename_migration(conn) -> None:
    """Rename agent-named harness schema objects from Plan A of #786."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_records)")}
    if "agent_name" in cols and "harness_name" in cols:
        conn.executescript("""
            CREATE TABLE harness_records_new (
                harness_name TEXT PRIMARY KEY,
                installed_version TEXT NOT NULL DEFAULT 'unknown',
                compliance_status TEXT NOT NULL DEFAULT 'unknown',
                active_contract TEXT NOT NULL DEFAULT '{}',
                active_flags TEXT NOT NULL DEFAULT '{}',
                last_probe_at TEXT,
                capability_hash TEXT NOT NULL DEFAULT ''
            );
            INSERT INTO harness_records_new
                SELECT harness_name, installed_version, compliance_status, active_contract,
                       active_flags, last_probe_at, capability_hash FROM harness_records;
            DROP TABLE harness_records;
            ALTER TABLE harness_records_new RENAME TO harness_records;
        """)
    for tbl, old_col, new_col in [
        ("harness_verb_map", "agent_name", "harness_name"),
        ("harness_verb_map", "agent_command", "harness_command"),
        ("harness_version_history", "agent_name", "harness_name"),
        ("cycle_capability", "agent_name", "harness_name"),
        ("harness_status", "agent_name", "harness_name"),
        ("subscriptions", "agent_name", "harness_name"),
    ]:
        tcols = {row[1] for row in conn.execute(f"PRAGMA table_info({tbl})")}
        if old_col in tcols and new_col not in tcols:
            conn.execute(f"ALTER TABLE {tbl} RENAME COLUMN {old_col} TO {new_col}")
    qcols = (
        {row[1] for row in conn.execute("PRAGMA table_info(agent_quotas)")}
        if _table_exists(conn, "agent_quotas") else set()
    )
    if qcols and "agent" in qcols and not _table_exists(conn, "harness_quotas"):
        conn.execute("ALTER TABLE agent_quotas RENAME COLUMN agent TO harness")
        conn.execute("ALTER TABLE agent_quotas RENAME TO harness_quotas")
        conn.execute("DROP INDEX IF EXISTS idx_agent_quotas_agent")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_harness_quotas_harness ON harness_quotas(harness)")
    if (
        _table_exists(conn, "agent_reservations")
        and not _table_exists(conn, "harness_reservations")
    ):
        conn.execute("ALTER TABLE agent_reservations RENAME TO harness_reservations")
        conn.execute("DROP INDEX IF EXISTS idx_agent_reservations_harness")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_harness_reservations_harness ON harness_reservations(harness, status)"
        )


def _snapshot_before_migration(conn: sqlite3.Connection) -> str | None:
    """Copy a non-trivial on-disk DB before migration can alter its schema."""
    row = conn.execute("PRAGMA database_list").fetchone()
    db_path = row[2] if row and len(row) > 2 else ""
    if not db_path or not os.path.isfile(db_path) or os.path.getsize(db_path) <= 4096:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    backup_path = f"{db_path}.pre-migration-{stamp}.bak"
    shutil.copy2(db_path, backup_path)
    return backup_path


def _normalize_org_domain_drift(conn: sqlite3.Connection) -> None:
    for table in ("stories", "capability_ratings"):
        valid_org_values = set(_ORG_DOMAINS) | set(_ORG_DOMAIN_DRIFT_MAP) | {"unknown"}
        placeholders = ", ".join("?" for _ in valid_org_values)
        unknown_rows = [
            row[0]
            for row in conn.execute(
                f"SELECT DISTINCT org_domain FROM {table} "
                f"WHERE org_domain IS NOT NULL AND org_domain NOT IN ({placeholders})",
                tuple(valid_org_values),
            ).fetchall()
            if row[0]
        ]
        for old_value, new_value in _ORG_DOMAIN_DRIFT_MAP.items():
            if conn.execute(f"SELECT 1 FROM {table} WHERE org_domain=? LIMIT 1", (old_value,)).fetchone():
                conn.execute(
                    f"UPDATE {table} SET org_domain=? WHERE org_domain=?",
                    (new_value, old_value),
                )
        if conn.execute(
            f"SELECT 1 FROM {table} WHERE org_domain IS NULL OR org_domain = '' OR org_domain NOT IN ({placeholders}) LIMIT 1",
            tuple(valid_org_values),
        ).fetchone():
            conn.execute(
                f"UPDATE {table} SET org_domain='unknown' "
                f"WHERE org_domain IS NULL OR org_domain = '' OR org_domain NOT IN ({placeholders})",
                tuple(valid_org_values),
            )
        if unknown_rows:
            print(
                f"  ⚠ {table} org_domain values remapped to unknown: "
                + ", ".join(sorted(set(unknown_rows)))
            )


def _migrate_governs_tenancy(conn: sqlite3.Connection) -> None:
    """Add workspace-scoped goal metadata and quarantine phantom goals.

    This migration is deliberately idempotent because state databases can be
    upgraded from several historical schema versions.  Existing goals are
    assigned to the product recorded by ``state_identity`` when available.
    """
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
    if "product_id" not in goal_cols:
        conn.execute("ALTER TABLE goals ADD COLUMN product_id TEXT")

    gc_cols = {row[1] for row in conn.execute("PRAGMA table_info(goal_contributions)")}
    if "resolution_reason" not in gc_cols:
        conn.execute("ALTER TABLE goal_contributions ADD COLUMN resolution_reason TEXT")
    if "resolved_at" not in gc_cols:
        conn.execute("ALTER TABLE goal_contributions ADD COLUMN resolved_at TIMESTAMP")

    conn.execute(
        """CREATE TABLE IF NOT EXISTS goal_aliases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            goal_id TEXT NOT NULL REFERENCES goals(goal_id),
            pattern TEXT NOT NULL,
            product_id TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(goal_id, pattern)
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_goal_aliases_product ON goal_aliases(product_id)")

    target_pid = None
    identity_cols = {row[1] for row in conn.execute("PRAGMA table_info(state_identity)")}
    if "product_id" in identity_cols:
        identity = conn.execute(
            "SELECT product_id FROM state_identity WHERE product_id IS NOT NULL "
            "ORDER BY rowid LIMIT 1"
        ).fetchone()
        if identity and identity[0]:
            target_pid = identity[0]
            conn.execute(
                "UPDATE goals SET product_id=? WHERE product_id IS NULL",
                (target_pid,),
            )
    if not target_pid:
        target_pid = "synlynk"

    _HISTORICAL_GOAL_ALIASES = [
        ("goal-e3840370", r"(?i)\b(?:viz|vizor|canvas|hud|graphify|board|gantt|tube|logical|architect_map|lod|opportunity_radar|world_view)\b"),
        ("goal-0c4e96ff", r"(?i)\b(?:docs[/-]book|manuscript|readership|book[_-]|book)\b"),
        ("goal-9011307c", r"(?i)\b(?:testbed|acceptance|soak|isolated_vm|docker_runner)\b"),
        ("goal-c75ff209", r"(?i)\b(?:models?\.json|quota|calibration|model_catalog|burn_rate)\b"),
        ("goal-c7113f58", r"(?i)\b(?:jev|deepseek|typesafe|dsh|cordis|strategic_expansion)\b"),
        ("goal-3b45a961", r"(?i)\b(?:heal|parity|migration_engine|adoption_parity)\b"),
        ("goal-d3333441", r"(?i)\b(?:unattended_merge|merge_oracle|trust_closure|job_truth)\b"),
        ("goal-8f64eff5", r"(?i)\b(?:sentinel|doctor|platform_health|zombie|reap|stall)\b"),
    ]
    for gid, pat in _HISTORICAL_GOAL_ALIASES:
        row = conn.execute("SELECT product_id FROM goals WHERE goal_id=?", (gid,)).fetchone()
        if row:
            goal_pid = row[0] or target_pid
            conn.execute(
                "INSERT OR IGNORE INTO goal_aliases (goal_id, pattern, product_id) VALUES (?, ?, ?)",
                (gid, pat, goal_pid),
            )

    conn.execute(
        """UPDATE goals
           SET status='quarantined'
         WHERE status='active'
           AND (criterion LIKE 'Auto-reconciled%' OR outcome LIKE 'Auto-reconciled%')
           AND NOT EXISTS (
               SELECT 1 FROM goal_contributions gc
                WHERE gc.goal_id = goals.goal_id
           )"""
    )


def _run_legacy_migration_and_repairs(conn: sqlite3.Connection) -> None:
    """Idempotent schema migrations for versions 1-15. Adds tables/views if
    absent. Frozen in place — see synlynk/migrations/ for version 16+."""
    migration_version = conn.execute("PRAGMA user_version").fetchone()[0]
    if migration_version < _DB_MIGRATION_VERSION:
        _snapshot_before_migration(conn)
        _run_harness_rename_migration(conn)
        from synlynk import HARNESS_CAPABILITY_BASELINES, _seed_verb_map
        from synlynk.db_schema import _DB_SCHEMA, _DB_SCORES_VIEW
        conn.executescript(_DB_SCHEMA)
        # Existing daemon rows deliberately receive an explicit unknown contract.
        # Migration must never infer a successful effect from legacy status text.
        daemon_job_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)").fetchall()
        }
        legacy_started_at = "started_at" if "started_at" in daemon_job_columns else "NULL"
        conn.execute(f"""INSERT OR IGNORE INTO job_effect_contract
            (contract_id, job_id, kind, target, expect, local_change_policy,
             receipt_policy, verification_deadline_at, contract_version, started_at,
             expected_actor, required_predicates_json)
            SELECT 'legacy-' || job_id, job_id, 'unknown_contract', NULL, 'unknown',
                   'optional', 'optional', NULL, 1, {legacy_started_at}, NULL, '{{}}'
            FROM daemon_jobs""")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS relay_events (
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                sender_json TEXT NOT NULL,
                recipient_json TEXT,
                payload_json TEXT NOT NULL,
                envelope_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_relay_events_created
                ON relay_events(created_at);
            CREATE TABLE IF NOT EXISTS relay_mailbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL REFERENCES relay_events(event_id),
                recipient_key TEXT NOT NULL,
                envelope_json TEXT NOT NULL,
                delivered_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(event_id, recipient_key)
            );
            CREATE INDEX IF NOT EXISTS idx_relay_mailbox_recipient
                ON relay_mailbox(recipient_key, delivered_at);
            CREATE TABLE IF NOT EXISTS relay_hub_devices (
                device_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revoked_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_relay_hub_devices_workspace
                ON relay_hub_devices(workspace_id);
            CREATE TABLE IF NOT EXISTS backlog_items (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id             TEXT UNIQUE,
                title               TEXT NOT NULL,
                body                TEXT,
                issue_number        INTEGER,
                gh_issue            TEXT,
                author              TEXT,
                labels              TEXT DEFAULT '[]',
                fingerprint         TEXT UNIQUE,
                role                TEXT NOT NULL DEFAULT 'dev',
                stage               TEXT NOT NULL DEFAULT 'open',
                governs_stage       TEXT NOT NULL DEFAULT 'open',
                complexity_tier     INTEGER DEFAULT 2,
                priority            INTEGER DEFAULT 5,
                goal_id             TEXT,
                acceptance_criteria TEXT DEFAULT '[]',
                status              TEXT NOT NULL DEFAULT 'staged',
                story_id            TEXT,
                created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS swarm_runners (
                runner_id TEXT PRIMARY KEY,
                driver TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'provisioning',
                job_spec TEXT NOT NULL DEFAULT '{}',
                provisioned_at TEXT NOT NULL,
                last_telemetry_at TEXT,
                exit_code INTEGER,
                commit_sha TEXT,
                results_json TEXT,
                error TEXT,
                destroyed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_swarm_runners_status
                ON swarm_runners(status, provisioned_at);
            CREATE INDEX IF NOT EXISTS idx_backlog_items_status ON backlog_items(status);
            CREATE INDEX IF NOT EXISTS idx_backlog_items_issue_number ON backlog_items(issue_number);
            CREATE INDEX IF NOT EXISTS idx_backlog_items_fingerprint ON backlog_items(fingerprint);
        """)
        backlog_cols = set()
        for _row in conn.execute("PRAGMA table_info(backlog_items)"):
            backlog_cols.add(_row[1])
        if backlog_cols and "priority" not in backlog_cols:
            try:
                conn.execute(
                    "ALTER TABLE backlog_items ADD COLUMN priority INTEGER DEFAULT 5"
                )
            except sqlite3.OperationalError:
                pass
        story_cols = {row[1] for row in conn.execute("PRAGMA table_info(stories)")}
        if "discipline" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN discipline TEXT NOT NULL DEFAULT 'backend'")
            except sqlite3.OperationalError:
                pass
        if "role" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN role TEXT NOT NULL DEFAULT 'dev'")
            except sqlite3.OperationalError:
                pass
        if "stage" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN stage TEXT NOT NULL DEFAULT 'open'")
            except sqlite3.OperationalError:
                pass
        if "estimated_tokens" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN estimated_tokens INTEGER")
            except sqlite3.OperationalError:
                pass
        if "actual_tokens" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN actual_tokens INTEGER")
            except sqlite3.OperationalError:
                pass
        if "stack_tags" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN stack_tags TEXT DEFAULT '[]'")
            except sqlite3.OperationalError:
                pass
        task_lease_cols = {row[1] for row in conn.execute("PRAGMA table_info(task_leases)")}
        if task_lease_cols and "pid" not in task_lease_cols:
            try:
                conn.execute("ALTER TABLE task_leases ADD COLUMN pid INTEGER")
            except sqlite3.OperationalError:
                pass
        if task_lease_cols and "harness" not in task_lease_cols:
            try:
                conn.execute("ALTER TABLE task_leases ADD COLUMN harness TEXT")
            except sqlite3.OperationalError:
                pass
        if "status" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN status TEXT NOT NULL DEFAULT 'open'")
            except sqlite3.OperationalError:
                pass
        if "archived_at" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN archived_at TIMESTAMP")
            except sqlite3.OperationalError:
                pass
        if "goal_id" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN goal_id TEXT REFERENCES goals(goal_id)")
            except sqlite3.OperationalError:
                pass
        if "fingerprint" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN fingerprint TEXT")
            except sqlite3.OperationalError:
                pass
        if "source_type" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN source_type TEXT")
            except sqlite3.OperationalError:
                pass
        if "source_ref" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN source_ref TEXT")
            except sqlite3.OperationalError:
                pass
        if "governs_stage" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN governs_stage TEXT NOT NULL DEFAULT 'open'")
            except sqlite3.OperationalError:
                pass
        if "superseded_by" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN superseded_by TEXT DEFAULT NULL")
            except sqlite3.OperationalError:
                pass
        if "repo_id" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN repo_id TEXT")
            except sqlite3.OperationalError:
                pass
        if "type_id" not in story_cols:
            try:
                conn.execute("ALTER TABLE stories ADD COLUMN type_id TEXT")
            except sqlite3.OperationalError:
                pass
        try:
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_stories_fingerprint ON stories(fingerprint) WHERE fingerprint IS NOT NULL")
        except sqlite3.OperationalError:
            pass
        conn.execute(
            "UPDATE stories SET discipline = COALESCE(NULLIF(discipline, ''), NULLIF(engg_domain, ''), 'backend') "
            "WHERE discipline IS NULL OR discipline = ''"
        )
        conn.execute(
            "UPDATE stories SET role = COALESCE(NULLIF(role, ''), 'dev') "
            "WHERE role IS NULL OR role = ''"
        )
        conn.execute(
            "UPDATE stories SET stage = COALESCE(NULLIF(stage, ''), 'open') "
            "WHERE stage IS NULL OR stage = ''"
        )
        conn.execute(
            "UPDATE stories SET engg_domain = COALESCE(NULLIF(engg_domain, ''), discipline, 'backend') "
            "WHERE engg_domain IS NULL OR engg_domain = ''"
        )
        gc_cols = {row[1] for row in conn.execute("PRAGMA table_info(goal_contributions)")}
        if "link_status" not in gc_cols:
            try:
                conn.execute(
                    "ALTER TABLE goal_contributions ADD COLUMN link_status TEXT NOT NULL DEFAULT 'linked'"
                )
            except sqlite3.OperationalError:
                pass
        if "skip_reason" not in gc_cols:
            try:
                conn.execute("ALTER TABLE goal_contributions ADD COLUMN skip_reason TEXT")
            except sqlite3.OperationalError:
                pass
        _migrate_governs_tenancy(conn)
        goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
        if "kind" not in goal_cols:
            try:
                conn.execute("ALTER TABLE goals ADD COLUMN kind TEXT NOT NULL DEFAULT 'feature'")
            except sqlite3.OperationalError:
                pass
        dec_cols = {row[1] for row in conn.execute("PRAGMA table_info(decisions)")}
        if "goal_id" not in dec_cols:
            try:
                conn.execute("ALTER TABLE decisions ADD COLUMN goal_id TEXT REFERENCES goals(goal_id)")
            except sqlite3.OperationalError:
                pass
        if "story_id" not in dec_cols:
            try:
                conn.execute("ALTER TABLE decisions ADD COLUMN story_id TEXT REFERENCES stories(story_id)")
            except sqlite3.OperationalError:
                pass
        daemon_job_cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
        terminal_decision_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(job_terminal_decision)")
        }
        if "effect_state" not in terminal_decision_cols:
            try:
                conn.execute(
                    "ALTER TABLE job_terminal_decision "
                    "ADD COLUMN effect_state TEXT NOT NULL DEFAULT 'unknown'"
                )
            except sqlite3.OperationalError as exc:
                logging.getLogger("synlynk").warning(
                    "Failed to add job_terminal_decision.effect_state: %s", exc
                )
                raise
        if "type_id" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN type_id TEXT")
            except sqlite3.OperationalError:
                pass
        for lifecycle_column, lifecycle_definition in (
            ("termination_domain_json", "TEXT"),
            ("parent_job_id", "TEXT"),
            ("cleanup_deadline_at", "TEXT"),
            (
                "process_state",
                "TEXT NOT NULL DEFAULT 'unknown' CHECK (process_state IN "
                "('unknown', 'running', 'stop_requested', 'stopped_verified', "
                "'cleanup_unverified', 'cleanup_overridden'))",
            ),
        ):
            if lifecycle_column not in daemon_job_cols:
                try:
                    conn.execute(
                        f"ALTER TABLE daemon_jobs ADD COLUMN "
                        f"{lifecycle_column} {lifecycle_definition}"
                    )
                except sqlite3.OperationalError:
                    pass
        if "handoff_count" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN handoff_count INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                pass
        if "previous_agents" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN previous_agents TEXT")
            except sqlite3.OperationalError:
                pass
        if "dispatch_context" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN dispatch_context TEXT")
            except sqlite3.OperationalError:
                pass
        if "blocked_reason" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN blocked_reason TEXT")
            except sqlite3.OperationalError:
                pass
        if "context_mode" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN context_mode TEXT")
            except sqlite3.OperationalError:
                pass
        if "context_bytes" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN context_bytes INTEGER")
            except sqlite3.OperationalError:
                pass
        if "session_id" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN session_id TEXT")
            except sqlite3.OperationalError:
                pass
        if "agent_id" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN agent_id TEXT")
            except sqlite3.OperationalError:
                pass
        if "requires_gh_write" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN requires_gh_write INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                pass
        if "gh_write_target" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN gh_write_target TEXT")
            except sqlite3.OperationalError:
                pass
        if "cross_branch_pr" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN cross_branch_pr TEXT")
            except sqlite3.OperationalError:
                pass
        if "gh_write_verified" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN gh_write_verified TEXT")
            except sqlite3.OperationalError:
                pass
        if "gh_write_author" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN gh_write_author TEXT")
            except sqlite3.OperationalError:
                pass
        if "gh_write_expect" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN gh_write_expect TEXT DEFAULT 'closed'")
            except sqlite3.OperationalError:
                pass
        if "gh_write_evidence" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN gh_write_evidence TEXT")
            except sqlite3.OperationalError:
                pass
        if "gh_write_verification_attempts" not in daemon_job_cols:
            try:
                conn.execute(
                    "ALTER TABLE daemon_jobs ADD COLUMN "
                    "gh_write_verification_attempts INTEGER NOT NULL DEFAULT 0"
                )
            except sqlite3.OperationalError:
                pass
        if "terminal_evidence_strength" not in daemon_job_cols:
            try:
                conn.execute(
                    "ALTER TABLE daemon_jobs ADD COLUMN "
                    "terminal_evidence_strength TEXT NOT NULL DEFAULT 'unknown'"
                )
            except sqlite3.OperationalError:
                pass
        if "reconcile_terminal_skipped" not in daemon_job_cols:
            try:
                conn.execute(
                    "ALTER TABLE daemon_jobs ADD COLUMN "
                    "reconcile_terminal_skipped INTEGER NOT NULL DEFAULT 0"
                )
            except sqlite3.OperationalError:
                pass
        if "unpushed_branch_check_attempts" not in daemon_job_cols:
            try:
                conn.execute(
                    "ALTER TABLE daemon_jobs ADD COLUMN "
                    "unpushed_branch_check_attempts INTEGER NOT NULL DEFAULT 0"
                )
            except sqlite3.OperationalError:
                pass
        if "harness" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN harness TEXT")
            except sqlite3.OperationalError:
                pass
        if "role" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN role TEXT")
            except sqlite3.OperationalError:
                pass
        if "worktree_path" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN worktree_path TEXT")
            except sqlite3.OperationalError:
                pass
        if "worktree_branch" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN worktree_branch TEXT")
            except sqlite3.OperationalError:
                pass
        if "pid_identity" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN pid_identity TEXT")
            except sqlite3.OperationalError:
                pass
        if "terminal_claim_token" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN terminal_claim_token TEXT")
            except sqlite3.OperationalError:
                pass
        if "superseded_by" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN superseded_by TEXT DEFAULT NULL")
            except sqlite3.OperationalError:
                pass
        if "lineage_root" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN lineage_root TEXT DEFAULT NULL")
            except sqlite3.OperationalError:
                pass
        if "cost_missing_reason" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN cost_missing_reason TEXT")
            except sqlite3.OperationalError:
                pass
        if "log_file_durable" not in daemon_job_cols:
            try:
                conn.execute("ALTER TABLE daemon_jobs ADD COLUMN log_file_durable TEXT")
            except sqlite3.OperationalError:
                pass
        for _routing_col in ("requested_harness", "actual_harness", "fallback_reason"):
            if _routing_col not in daemon_job_cols:
                try:
                    conn.execute(f"ALTER TABLE daemon_jobs ADD COLUMN {_routing_col} TEXT")
                except sqlite3.OperationalError:
                    pass
        try:
            conn.execute("UPDATE daemon_jobs SET harness = agent WHERE (harness IS NULL OR harness = '') AND agent IS NOT NULL")
        except sqlite3.OperationalError:
            pass
        cost_cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries)")}
        if "type_id" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN type_id TEXT")
            except sqlite3.OperationalError:
                pass
        if "session_id" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN session_id TEXT")
            except sqlite3.OperationalError:
                pass
        conn.execute("DROP VIEW IF EXISTS capability_scores")
        conn.executescript(_DB_SCORES_VIEW)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS harness_baselines (
                harness_name TEXT NOT NULL,
                cli_version TEXT NOT NULL DEFAULT 'any',
                headless_contract TEXT NOT NULL DEFAULT '{}',
                dispatch_flags TEXT NOT NULL DEFAULT '{}',
                network_deps TEXT NOT NULL DEFAULT '{}',
                baseline_source TEXT NOT NULL DEFAULT 'curated',
                PRIMARY KEY (harness_name, cli_version)
            );

            CREATE TABLE IF NOT EXISTS harness_records (
                harness_name TEXT PRIMARY KEY,
                installed_version TEXT NOT NULL DEFAULT 'unknown',
                compliance_status TEXT NOT NULL DEFAULT 'unknown',
                active_contract TEXT NOT NULL DEFAULT '{}',
                active_flags TEXT NOT NULL DEFAULT '{}',
                last_probe_at TEXT,
                capability_hash TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS harness_verb_map (
                synlynk_verb TEXT,
                verb_category TEXT,
                harness_name TEXT NOT NULL,
                harness_command TEXT,
                supported TEXT NOT NULL DEFAULT 'none',
                partial_notes TEXT,
                min_cli_version TEXT,
                PRIMARY KEY (synlynk_verb, harness_name)
            );

            CREATE TABLE IF NOT EXISTS harness_command_palette (
                harness_name TEXT NOT NULL,
                cli_version TEXT NOT NULL,
                command TEXT NOT NULL,
                command_type TEXT NOT NULL,
                synlynk_verb TEXT,
                help_text TEXT,
                first_seen_version TEXT NOT NULL,
                last_seen_version TEXT,
                PRIMARY KEY (harness_name, cli_version, command)
            );

            CREATE TABLE IF NOT EXISTS harness_version_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                harness_name TEXT NOT NULL,
                cli_version TEXT NOT NULL,
                event_type TEXT NOT NULL,
                prev_hash TEXT,
                new_hash TEXT,
                recorded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS harness_models (
                harness_name TEXT NOT NULL,
                model_id TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                superseded_by TEXT,
                discovery_source TEXT NOT NULL DEFAULT 'curated',
                provider TEXT NOT NULL DEFAULT 'native',
                rate_input_per_mtok REAL,
                rate_output_per_mtok REAL,
                rate_cache_read_per_mtok REAL,
                rate_cache_write_per_mtok REAL,
                rate_tool_use_per_mtok REAL,
                rate_currency TEXT NOT NULL DEFAULT 'usd',
                rate_source TEXT,
                complexity_tier TEXT,
                max_effort_level TEXT,
                context_window_tokens INTEGER,
                max_output_tokens INTEGER,
                discovered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (harness_name, model_id, provider)
            );

            CREATE TABLE IF NOT EXISTS harness_modes (
                harness_name TEXT NOT NULL,
                cli_version_range TEXT NOT NULL,
                mode_type TEXT NOT NULL,
                mode_name TEXT NOT NULL,
                shape TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY (harness_name, cli_version_range, mode_type, mode_name)
            );

            CREATE TABLE IF NOT EXISTS capability_calibration_tasks (
                task_id TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                skill TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                prompt_template TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS capability_calibration_results (
                result_id TEXT PRIMARY KEY,
                harness_name TEXT NOT NULL,
                model_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                score REAL NOT NULL,
                cost_usd REAL NOT NULL,
                verified_by TEXT NOT NULL,
                run_at TEXT NOT NULL,
            FOREIGN KEY (task_id) REFERENCES capability_calibration_tasks(task_id)
            );
        """)
        calib_result_cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_calibration_results)")}
        if "quality_verified" not in calib_result_cols:
            try:
                conn.execute("ALTER TABLE capability_calibration_results ADD COLUMN quality_verified INTEGER")
            except sqlite3.OperationalError:
                pass
        from synlynk.capability_tasks import seed_calibration_tasks
        seed_calibration_tasks(conn)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS capability_ledger (
                model_id TEXT NOT NULL,
                harness TEXT NOT NULL,
                task_domain TEXT NOT NULL,
                alpha REAL NOT NULL DEFAULT 1.0,
                beta REAL NOT NULL DEFAULT 1.0,
                prior_alpha REAL NOT NULL DEFAULT 1.0,
                prior_beta REAL NOT NULL DEFAULT 1.0,
                recency_half_life REAL NOT NULL DEFAULT 30.0,
                token_productivity_ratio REAL,
                output_tokens_accepted INTEGER NOT NULL DEFAULT 0,
                total_tokens_spent INTEGER NOT NULL DEFAULT 0,
                p95_latency REAL,
                observations INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (model_id, harness, task_domain)
            );
            CREATE INDEX IF NOT EXISTS idx_capability_ledger_domain
                ON capability_ledger(task_domain, harness);

            CREATE TABLE IF NOT EXISTS capability_watch (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_probe_at TEXT,
                last_green_probe_at TEXT,
                last_smoke_test_at TEXT,
                last_green_smoke_at TEXT,
                last_sweep_at TEXT,
                sweep_job_count INTEGER NOT NULL DEFAULT 0,
                last_quota_calibration_at TEXT
            );

            CREATE TABLE IF NOT EXISTS gh_write_capability (
                harness TEXT NOT NULL,
                mode TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'unknown',
                checked_at TEXT,
                PRIMARY KEY (harness, mode, action)
            );

            CREATE TABLE IF NOT EXISTS capability_incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                harness TEXT NOT NULL,
                failing_path TEXT NOT NULL,
                classification TEXT NOT NULL,
                evidence TEXT NOT NULL DEFAULT '',
                detected_at TEXT NOT NULL
            );
        """)
        capability_watch_cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_watch)")}
        if "last_sweep_at" not in capability_watch_cols:
            conn.execute("ALTER TABLE capability_watch ADD COLUMN last_sweep_at TEXT")
        if "sweep_job_count" not in capability_watch_cols:
            conn.execute("ALTER TABLE capability_watch ADD COLUMN sweep_job_count INTEGER NOT NULL DEFAULT 0")
        if "last_quota_calibration_at" not in capability_watch_cols:
            conn.execute("ALTER TABLE capability_watch ADD COLUMN last_quota_calibration_at TEXT")
        conn.execute(
            "INSERT OR IGNORE INTO capability_watch (id, last_probe_at, last_green_probe_at, "
            "last_smoke_test_at, last_green_smoke_at, last_sweep_at, sweep_job_count) "
            "VALUES (1, NULL, NULL, NULL, NULL, NULL, 0)"
        )
        harness_verb_cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_verb_map)")}
        if "verb" not in harness_verb_cols:
            try:
                conn.execute("ALTER TABLE harness_verb_map ADD COLUMN verb TEXT")
            except sqlite3.OperationalError:
                pass
        if "cycle_hint" not in harness_verb_cols:
            try:
                conn.execute("ALTER TABLE harness_verb_map ADD COLUMN cycle_hint TEXT")
            except sqlite3.OperationalError:
                pass
        if "support" not in harness_verb_cols:
            try:
                conn.execute("ALTER TABLE harness_verb_map ADD COLUMN support TEXT")
            except sqlite3.OperationalError:
                pass
        if "notes" not in harness_verb_cols:
            try:
                conn.execute("ALTER TABLE harness_verb_map ADD COLUMN notes TEXT")
            except sqlite3.OperationalError:
                pass
        if "updated_at" not in harness_verb_cols:
            try:
                conn.execute("ALTER TABLE harness_verb_map ADD COLUMN updated_at TEXT")
            except sqlite3.OperationalError:
                pass
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cycle_capability (
                harness_name  TEXT NOT NULL,
                cycle         TEXT NOT NULL,
                support       TEXT NOT NULL DEFAULT 'none',
                notes         TEXT,
                verb_count    INTEGER DEFAULT 0,
                full_count    INTEGER DEFAULT 0,
                partial_count INTEGER DEFAULT 0,
                updated_at    TEXT NOT NULL,
                PRIMARY KEY (harness_name, cycle)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS harness_status (
                harness_name           TEXT PRIMARY KEY,
                attach_rate_24h        REAL DEFAULT 0.0,
                attach_point_in_time   INTEGER DEFAULT 0,
                adherence_score        REAL DEFAULT NULL,
                completion_rate_24h    REAL DEFAULT NULL,
                rescue_count_24h       INTEGER DEFAULT 0,
                output_velocity_p50    REAL DEFAULT NULL,
                installed_version      TEXT DEFAULT '',
                latest_version         TEXT DEFAULT NULL,
                plan_tier              TEXT DEFAULT 'unknown',
                plan_type              TEXT DEFAULT 'd2c',
                ctx_window_tokens      INTEGER DEFAULT NULL,
                read_budget_tokens     INTEGER DEFAULT NULL,
                write_budget_tokens    INTEGER DEFAULT NULL,
                tool_budget_count      INTEGER DEFAULT NULL,
                tc1_status             TEXT DEFAULT 'unknown',
                tc2_status             TEXT DEFAULT 'unknown',
                tc3_status             TEXT DEFAULT 'unknown',
                tc4_status             TEXT DEFAULT 'unknown',
                harness_compat_score   REAL DEFAULT NULL,
                last_probe_at          TEXT DEFAULT NULL,
                last_telemetry_at      TEXT DEFAULT NULL
            )
        """)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS memory_entries (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                section     TEXT NOT NULL,
                body        TEXT NOT NULL,
                author      TEXT,
                created_at  TEXT DEFAULT (datetime('now')),
                updated_at  TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS roadmap_arcs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                version     TEXT NOT NULL UNIQUE,
                title       TEXT,
                status      TEXT DEFAULT 'planned',
                target_date TEXT,
                notes       TEXT
            );
            CREATE TABLE IF NOT EXISTS roadmap_phases (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                arc_version TEXT NOT NULL REFERENCES roadmap_arcs(version),
                phase_title TEXT NOT NULL,
                status      TEXT DEFAULT 'planned',
                priority    TEXT,
                story_id    TEXT REFERENCES stories(story_id),
                notes       TEXT
            );
            CREATE TABLE IF NOT EXISTS cost_entries (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                session_date      TEXT NOT NULL,
                agent             TEXT,
                harness           TEXT,
                agent_role        TEXT,
                model             TEXT,
                input_tokens      INTEGER,
                output_tokens     INTEGER,
                cache_read_tokens INTEGER,
                story_id          TEXT REFERENCES stories(story_id),
                type_id           TEXT,
                epic_id           INTEGER,
                phase_id          INTEGER,
                total_cost_usd    REAL,
                api_equivalent_usd REAL,
                actual_usd        REAL,
                payment_mode      TEXT,
                notes             TEXT,
                cost_source       TEXT NOT NULL,
                estimate_basis    TEXT,
                job_id            TEXT,
                decision_revision INTEGER,
                recorded_at       TEXT DEFAULT (datetime('now')),
                dispatch_context  TEXT,
                context_mode      TEXT,
                turn_usage_json   TEXT,
                session_id        TEXT REFERENCES sessions(session_id),
                pr_number         INTEGER,
                requested_harness TEXT,
                gateway           TEXT NOT NULL DEFAULT 'native'
            );
            CREATE TABLE IF NOT EXISTS remediation_actions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT NOT NULL,
                agent       TEXT NOT NULL,
                target_file TEXT NOT NULL,
                exact_diff  TEXT NOT NULL,
                operator    TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_remediation_actions_timestamp
                ON remediation_actions(timestamp);
            CREATE TABLE IF NOT EXISTS devlog_entries (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                author        TEXT NOT NULL,
                entry_date    TEXT NOT NULL,
                session_title TEXT,
                session_id    TEXT,
                goal_id       TEXT REFERENCES goals(goal_id),
                member_id     TEXT,
                body          TEXT NOT NULL,
                recorded_at   TEXT DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_devlog_author ON devlog_entries(author);
            CREATE INDEX IF NOT EXISTS idx_devlog_date   ON devlog_entries(entry_date);
            CREATE TABLE IF NOT EXISTS decisions (
                decision_id   TEXT PRIMARY KEY,
                topic         TEXT NOT NULL,
                date          TEXT NOT NULL,
                panel         TEXT NOT NULL,
                status        TEXT NOT NULL,
                inputs        TEXT NOT NULL,
                synthesis     TEXT NOT NULL,
                decision_text TEXT NOT NULL,
                signature     TEXT,
                goal_id       TEXT REFERENCES goals(goal_id),
                story_id      TEXT REFERENCES stories(story_id),
                created_at    TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS members (
                member_id      TEXT PRIMARY KEY,
                canonical_name TEXT NOT NULL,
                created_at     TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS member_aliases (
                alias      TEXT PRIMARY KEY,
                member_id  TEXT NOT NULL REFERENCES members(member_id),
                alias_type TEXT NOT NULL DEFAULT 'manual',
                added_at   TEXT DEFAULT (datetime('now'))
            );
        """)
        devlog_cols = {row[1] for row in conn.execute("PRAGMA table_info(devlog_entries)")}
        if "session_id" not in devlog_cols:
            try:
                conn.execute("ALTER TABLE devlog_entries ADD COLUMN session_id TEXT")
            except sqlite3.OperationalError:
                pass
        if "member_id" not in devlog_cols:
            conn.execute("ALTER TABLE devlog_entries ADD COLUMN member_id TEXT")

        if "goal_id" not in devlog_cols:
            try:
                conn.execute("ALTER TABLE devlog_entries ADD COLUMN goal_id TEXT REFERENCES goals(goal_id)")
            except sqlite3.OperationalError:
                pass

        conn.execute(
            "INSERT OR IGNORE INTO members (member_id, canonical_name) VALUES (?, ?)",
            ("nikhilsoman", "Nikhil Soman"),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO member_aliases (alias, member_id, alias_type) VALUES (?, ?, 'seed')",
            [("nikhil", "nikhilsoman"), ("nikhilsoman", "nikhilsoman")],
        )
        arc_cols = {row[1] for row in conn.execute("PRAGMA table_info(roadmap_arcs)")}
        if "goal_id" not in arc_cols:
            try:
                conn.execute("ALTER TABLE roadmap_arcs ADD COLUMN goal_id TEXT REFERENCES goals(goal_id)")
            except sqlite3.OperationalError:
                pass
        rating_cols = {row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)")}
        for col, default in [("discipline", "backend"), ("role", "dev"), ("stage", "open")]:
            if col not in rating_cols:
                try:
                    conn.execute(f"ALTER TABLE capability_ratings ADD COLUMN {col} TEXT NOT NULL DEFAULT '{default}'")
                except sqlite3.OperationalError:
                    pass
        if "stack_tags" not in rating_cols:
            try:
                conn.execute("ALTER TABLE capability_ratings ADD COLUMN stack_tags TEXT DEFAULT '[]'")
            except sqlite3.OperationalError:
                pass
        if "pr_number" not in rating_cols:
            try:
                conn.execute("ALTER TABLE capability_ratings ADD COLUMN pr_number INTEGER")
            except sqlite3.OperationalError:
                pass
        cost_cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries)")}
        for col, typedef in [
            ("story_id", "TEXT REFERENCES stories(story_id)"),
            ("epic_id", "INTEGER"),
            ("phase_id", "INTEGER"),
        ]:
            if col not in cost_cols:
                try:
                    conn.execute(f"ALTER TABLE cost_entries ADD COLUMN {col} {typedef}")
                except sqlite3.OperationalError:
                    pass
        cost_cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries)")}
        for col in ("api_equivalent_usd", "actual_usd", "payment_mode"):
            if col not in cost_cols:
                typedef = "TEXT" if col == "payment_mode" else "REAL"
                try:
                    conn.execute(f"ALTER TABLE cost_entries ADD COLUMN {col} {typedef}")
                except sqlite3.OperationalError:
                    pass
        if "cost_source" not in cost_cols:
            conn.execute("ALTER TABLE cost_entries RENAME TO cost_entries_pre_provenance")
            conn.execute("""
                CREATE TABLE cost_entries (
                    id                INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_date      TEXT NOT NULL,
                    agent             TEXT,
                    model             TEXT,
                    input_tokens      INTEGER,
                    output_tokens     INTEGER,
                    cache_read_tokens INTEGER,
                    story_id          TEXT REFERENCES stories(story_id),
                    type_id           TEXT,
                    epic_id           INTEGER,
                    phase_id          INTEGER,
                    total_cost_usd    REAL,
                    api_equivalent_usd REAL,
                    actual_usd        REAL,
                    payment_mode      TEXT,
                    notes             TEXT,
                    cost_source       TEXT NOT NULL,
                    estimate_basis    TEXT,
                    job_id            TEXT,
                    recorded_at       TEXT DEFAULT (datetime('now')),
                    dispatch_context  TEXT
                )
            """)
            old_cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries_pre_provenance)")}
            def _old_col(name):
                return name if name in old_cols else "NULL"

            select_cols = ", ".join([
                _old_col("session_date"), _old_col("agent"), _old_col("model"),
                _old_col("input_tokens"), _old_col("output_tokens"), _old_col("cache_read_tokens"),
                _old_col("story_id"), "NULL", _old_col("epic_id"), _old_col("phase_id"),
                _old_col("total_cost_usd"), "NULL", "NULL", "NULL", _old_col("notes"),
                "'legacy_unknown'", "NULL", "NULL", _old_col("recorded_at"),
            ])
            conn.execute(f"""
                INSERT INTO cost_entries
                    (session_date, agent, model, input_tokens, output_tokens, cache_read_tokens,
                     story_id, type_id, epic_id, phase_id, total_cost_usd, api_equivalent_usd, actual_usd,
                     payment_mode, notes, cost_source, estimate_basis, job_id, recorded_at)
                SELECT {select_cols}
                FROM cost_entries_pre_provenance
            """)
            conn.execute("DROP TABLE cost_entries_pre_provenance")
            cost_cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries)")}
        if "job_id" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN job_id TEXT")
            except sqlite3.OperationalError:
                pass
        if "decision_revision" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN decision_revision INTEGER")
            except sqlite3.OperationalError:
                pass
        if "dispatch_context" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN dispatch_context TEXT")
            except sqlite3.OperationalError:
                pass
        if "pr_number" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN pr_number INTEGER")
            except sqlite3.OperationalError:
                pass
        if "context_mode" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN context_mode TEXT")
            except sqlite3.OperationalError:
                pass
        if "harness" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN harness TEXT")
            except sqlite3.OperationalError:
                pass
        if "agent_role" not in cost_cols:
            try:
                conn.execute("ALTER TABLE cost_entries ADD COLUMN agent_role TEXT")
            except sqlite3.OperationalError:
                pass
        try:
            conn.execute(
                "UPDATE cost_entries SET harness = agent "
                "WHERE (harness IS NULL OR harness = '') AND agent IS NOT NULL"
            )
        except sqlite3.OperationalError:
            pass
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_cost_entries_job_id "
            "ON cost_entries(job_id) WHERE job_id IS NOT NULL"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_daemon_jobs_harness ON daemon_jobs(harness)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cost_entries_harness ON cost_entries(harness)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cost_entries_agent_role ON cost_entries(agent_role)"
        )
        conn.execute(
            "UPDATE capability_ratings SET discipline = COALESCE(NULLIF(discipline, ''), NULLIF(engg_domain, ''), 'backend') "
            "WHERE discipline IS NULL OR discipline = ''"
        )
        conn.execute(
            "UPDATE capability_ratings SET role = COALESCE(NULLIF(role, ''), 'dev') "
            "WHERE role IS NULL OR role = ''"
        )
        conn.execute(
            "UPDATE capability_ratings SET stage = COALESCE(NULLIF(stage, ''), 'open') "
            "WHERE stage IS NULL OR stage = ''"
        )
        # BS-22 introduced erroneous cycle renames; delete any rows with the wrong names
        # so they don't block migration on databases that ran the bad migration.
        for sql in [
            "DELETE FROM cycle_capability WHERE cycle IN ('design','build','sustain')",
        ]:
            try:
                conn.execute(sql)
            except (sqlite3.OperationalError, sqlite3.IntegrityError):
                pass
        cycle_remap = {
            "dream": "goal", "design": "visualize", "plan": "open",
            "work": "execute", "build": "execute", "ship": "release",
            "maintain": "sustain", "engage": "execute",
        }
        for old, new in cycle_remap.items():
            try:
                conn.execute(
                    "UPDATE cycle_capability SET cycle=? WHERE cycle=?",
                    (new, old)
                )
            except sqlite3.IntegrityError:
                # A row for (agent_name, new) already exists — the old-named row
                # is a stale duplicate now that both map to the same cycle.
                conn.execute("DELETE FROM cycle_capability WHERE cycle=?", (old,))
        import json as _json
        _HARNESS_MAP = {"claude": "claude-cli", "agy": "agy", "grok": "grok", "codex": "codex"}
        for _agent_name, _baseline in HARNESS_CAPABILITY_BASELINES.items():
            _harness_name = _HARNESS_MAP.get(_agent_name, _agent_name)
            conn.execute("""
                INSERT OR IGNORE INTO harness_baselines
                    (harness_name, cli_version, headless_contract, dispatch_flags, network_deps, baseline_source)
                VALUES (?, 'any', ?, ?, ?, 'curated')
            """, (
                _harness_name,
                _json.dumps(_baseline.get("headless_contract", {})),
                _json.dumps(_baseline.get("dispatch_flags", {})),
                _json.dumps(_baseline.get("network_deps", {})),
            ))
        try:
            conn.execute("ALTER TABLE stories ADD COLUMN gh_issue TEXT")
        except Exception:
            pass
        try:
            conn.execute("ALTER TABLE stories ADD COLUMN summary TEXT")
        except Exception:
            pass
        from synlynk.story_summary import derive_story_summary
        for story_id, title, summary in conn.execute(
            "SELECT story_id, title, summary FROM stories "
            "WHERE summary IS NULL OR trim(summary) = ''"
        ):
            conn.execute(
                "UPDATE stories SET summary=? WHERE story_id=?",
                (derive_story_summary(title or ""), story_id),
            )
        conn.commit()
        # v0.9.2: token budget columns on stories
        for _col, _typedef in [("estimated_tokens", "INTEGER"), ("actual_tokens", "INTEGER")]:
            try:
                conn.execute(f"ALTER TABLE stories ADD COLUMN {_col} {_typedef}")
            except Exception:
                pass  # column already exists
        # #141: harness_quotas base table (also in _DB_SCHEMA; re-assert for older DBs)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS harness_quotas (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                harness      TEXT NOT NULL,
                gateway      TEXT NOT NULL DEFAULT 'native',
                track        TEXT NOT NULL DEFAULT 'default',
                model        TEXT NOT NULL DEFAULT 'unknown',
                quota_type   TEXT NOT NULL,
                unit         TEXT NOT NULL DEFAULT 'tokens',
                limit_tokens INTEGER NOT NULL,
                used_tokens  INTEGER NOT NULL DEFAULT 0,
                reset_at     TIMESTAMP,
                updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(harness, track, model, quota_type, unit)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pr_multiplier_applied (
                pr_number  INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_harness_quotas_harness ON harness_quotas(harness)"
        )
        # Quota-aware dispatch reservation: harness_reservations base table
        # (also in _DB_SCHEMA; re-assert for older DBs)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS harness_reservations (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                harness        TEXT NOT NULL,
                tokens         INTEGER NOT NULL,
                scope          TEXT NOT NULL,
                scope_id       TEXT,
                job_id         TEXT,
                status         TEXT NOT NULL DEFAULT 'open',
                created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                released_at    TIMESTAMP
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_harness_reservations_harness "
            "ON harness_reservations(harness, status)"
        )
        reservation_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(harness_reservations)")
        }
        if reservation_cols and "track" not in reservation_cols:
            try:
                conn.execute("ALTER TABLE harness_reservations ADD COLUMN track TEXT")
            except sqlite3.OperationalError:
                pass
        quota_cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_quotas)")}
        if quota_cols and "unit" not in quota_cols:
            try:
                conn.execute(
                    "ALTER TABLE harness_quotas ADD COLUMN unit TEXT NOT NULL DEFAULT 'tokens'"
                )
            except sqlite3.OperationalError:
                pass
        if quota_cols and "model" not in quota_cols:
            try:
                conn.execute(
                    "ALTER TABLE harness_quotas ADD COLUMN model TEXT NOT NULL DEFAULT 'unknown'"
                )
            except sqlite3.OperationalError:
                pass
        if quota_cols and "track" not in quota_cols:
            try:
                conn.execute(
                    "ALTER TABLE harness_quotas ADD COLUMN track TEXT NOT NULL DEFAULT 'default'"
                )
            except sqlite3.OperationalError:
                pass
        # #141 follow-up: fleet scheduler columns on stories
        for _col, _typedef in [
            ("priority", "INTEGER NOT NULL DEFAULT 5"),
            ("readiness", "TEXT NOT NULL DEFAULT 'draft'"),
        ]:
            try:
                conn.execute(f"ALTER TABLE stories ADD COLUMN {_col} {_typedef}")
            except Exception:
                pass  # column already exists
        conn.execute("""
            CREATE TABLE IF NOT EXISTS credit_grants (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                agent           TEXT NOT NULL,
                face_value_usd  REAL NOT NULL,
                remaining_usd   REAL NOT NULL,
                granted_at      TEXT NOT NULL,
                expires_at      TEXT,
                note            TEXT
            )
        """)
        # Fleet operability matrix (Supported / Proven tracking)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS fleet_matrix_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                tier INTEGER NOT NULL,
                home TEXT NOT NULL,
                cell TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT,
                cost_usd REAL NOT NULL DEFAULT 0,
                ts TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_fleet_matrix_runs_lookup
                ON fleet_matrix_runs(home, cell, tier, ts);
        """)
        _normalize_org_domain_drift(conn)
        # capability-sweep-taxonomy: crosswalk legacy free-text values to NAICS/APQC/SFIA codes
        from synlynk.taxonomy_standards import (
            LEGACY_DISCIPLINE_CROSSWALK,
            LEGACY_ORG_DOMAIN_CROSSWALK,
            LEGACY_INDUSTRY_CROSSWALK,
        )
        # capability-sweep-taxonomy: one-time gate so the crosswalk only ever
        # rewrites pre-migration legacy data, not fresh rows written afterward
        conn.execute(
            "CREATE TABLE IF NOT EXISTS _taxonomy_crosswalk_state ("
            "id INTEGER PRIMARY KEY CHECK (id = 1), completed INTEGER NOT NULL DEFAULT 0)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO _taxonomy_crosswalk_state (id, completed) VALUES (1, 0)"
        )
        already_done = conn.execute(
            "SELECT completed FROM _taxonomy_crosswalk_state WHERE id = 1"
        ).fetchone()[0]
        for table in ("stories", "capability_ratings"):
            cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if "legacy_unmapped" not in cols:
                try:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN legacy_unmapped INTEGER NOT NULL DEFAULT 0")
                except sqlite3.OperationalError:
                    pass

        if not already_done:
            for table, col, crosswalk in (
                ("stories", "discipline", LEGACY_DISCIPLINE_CROSSWALK),
                ("stories", "org_domain", LEGACY_ORG_DOMAIN_CROSSWALK),
                ("stories", "industry", LEGACY_INDUSTRY_CROSSWALK),
                ("capability_ratings", "discipline", LEGACY_DISCIPLINE_CROSSWALK),
                ("capability_ratings", "org_domain", LEGACY_ORG_DOMAIN_CROSSWALK),
                ("capability_ratings", "industry", LEGACY_INDUSTRY_CROSSWALK),
            ):
                for legacy_value, code in crosswalk.items():
                    conn.execute(
                        f"UPDATE {table} SET {col}=?, legacy_unmapped=0 WHERE {col}=?",
                        (code, legacy_value),
                    )
                known_codes = set(crosswalk.values())
                rows = conn.execute(f"SELECT DISTINCT {col} FROM {table}").fetchall()
                for (value,) in rows:
                    if value is not None and value not in known_codes and value not in crosswalk:
                        conn.execute(
                            f"UPDATE {table} SET legacy_unmapped=1 WHERE {col}=? AND legacy_unmapped=0",
                            (value,),
                        )
            conn.execute(
                "UPDATE _taxonomy_crosswalk_state SET completed = 1 WHERE id = 1"
            )
        conn.commit()
        _seed_verb_map(conn)
        conn.execute(f"PRAGMA user_version = {_DB_MIGRATION_VERSION}")
        conn.commit()

    else:
        _migrate_governs_tenancy(conn)
        _normalize_org_domain_drift(conn)
        conn.commit()

    # Keep this repair outside the schema-version gate.  A database can have
    # already reached the current version while a prior migration stopped
    # before adding this column (or while the schema was bootstrapped by an
    # older build).  In that state, the version-gated migration above is a
    # no-op and _get_db() must still repair the missing column.
    cost_cols = {row[1] for row in conn.execute("PRAGMA table_info(cost_entries)")}
    if "turn_usage_json" not in cost_cols:
        conn.execute("ALTER TABLE cost_entries ADD COLUMN turn_usage_json TEXT")
        conn.commit()

    # Pre-dispatch estimate persistence for estimate-vs-actual drift tracking
    # (v0.26.9). NULL (not 0) on existing rows: a bare 0 would read as a
    # "perfect estimate" false positive in the drift comparison below.
    _add_column_if_missing(conn, table="cost_entries", column="estimated_input_tokens", definition="INTEGER")
    _add_column_if_missing(conn, table="cost_entries", column="estimated_output_tokens", definition="INTEGER")
    _add_column_if_missing(conn, table="cost_entries", column="estimated_cost_usd", definition="REAL")

    # Harness Context Compaction Protocol: tags a cost_entries row with the
    # compaction event (e.g. "checkpoint", "pack") that produced it, if any.
    _add_column_if_missing(conn, table="cost_entries", column="compaction_event_type", definition="TEXT")

    # This repair must remain outside the legacy schema-version gate: live
    # databases can be marked current despite missing this additive column.
    _add_column_if_missing(
        conn,
        table="job_terminal_decision",
        column="effect_state",
        definition="TEXT NOT NULL DEFAULT 'unknown'",
    )

    # Keep this repair outside the schema-version gate.  A database can have
    # already reached the current version while a prior migration stopped
    # before adding this column (or while the schema was bootstrapped by an
    # older build).  In that state, the version-gated migration above is a
    # no-op and _get_db() must still repair the missing column.
    _add_column_if_missing(
        conn,
        table="capability_ratings",
        column="quality_verified",
        definition="INTEGER",
    )

    # Same gap as capability_ratings above, for the sibling column on
    # capability_calibration_results (gh:#2569): it was only ever added
    # inside the version-gated legacy block (see the dead ALTER near the
    # CREATE TABLE above), so it never reaches an already-migrated database.
    _add_column_if_missing(
        conn,
        table="capability_calibration_results",
        column="quality_verified",
        definition="INTEGER",
    )

    # GOVERNS goal placement is explicit.  Existing goals are intentionally
    # preserved as unplaced legacy records until a human-led reconciliation
    # assigns them to a roadmap phase.
    _add_column_if_missing(
        conn,
        table="goals",
        column="phase_id",
        definition="INTEGER",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="placement_status",
        definition="TEXT NOT NULL DEFAULT 'unplaced'",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="placement_reason",
        definition="TEXT",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="arc_version",
        definition="TEXT",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="phase_title",
        definition="TEXT",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="roadmap_priority",
        definition="TEXT",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="story_id",
        definition="TEXT",
    )
    _add_column_if_missing(
        conn,
        table="goals",
        column="notes",
        definition="TEXT",
    )

    _migrate_onboarding_sessions(conn)
    _migrate_greenfield_sessions(conn)
    conn.commit()


def _add_column_if_missing(
    conn: sqlite3.Connection,
    *,
    table: str,
    column: str,
    definition: str,
) -> None:
    """Add an additive schema column, tolerating a concurrent migrator.

    Startup can open the same state database from two CLI processes.  Both
    processes can observe a missing column before one wins the ``ALTER TABLE``.
    SQLite reports the losing operation as ``duplicate column name``; that
    specific result means the requested repair is already complete.
    """
    try:
        res = conn.execute(f"PRAGMA table_info({table})")
        columns = {row[1] for row in res}
    except Exception:
        return
    if column in columns:
        return
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc).lower():
            raise
    else:
        conn.commit()


def _rebuild_table_strip_roadmap_fks(conn: sqlite3.Connection, table_name: str) -> bool:
    """Safely rebuild a table using SQLite's 12-step procedure to remove FKs to roadmap_phases or roadmap_arcs."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    if not row or not row[0]:
        return False

    orig_sql = row[0]
    if "roadmap_phases" not in orig_sql and "roadmap_arcs" not in orig_sql:
        return False

    # Check if table has explicit foreign key references to roadmap_phases or roadmap_arcs
    fk_list = conn.execute(f"PRAGMA foreign_key_list({table_name})").fetchall()
    has_fk = any(fk[2] in ("roadmap_phases", "roadmap_arcs") for fk in fk_list)
    if not has_fk and "REFERENCES roadmap_phases" not in orig_sql and "REFERENCES roadmap_arcs" not in orig_sql:
        return False

    index_sqls = [
        r[0]
        for r in conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL",
            (table_name,),
        )
    ]

    tmp_table = f"_{table_name}_rebuild_tmp"
    conn.execute(f'DROP TABLE IF EXISTS "{tmp_table}"')

    # Replace table name in CREATE TABLE statement
    new_sql = re.sub(
        rf'\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?["`\']?{re.escape(table_name)}["`\']?',
        f'CREATE TABLE "{tmp_table}"',
        orig_sql,
        count=1,
        flags=re.IGNORECASE,
    )

    # Strip column-level REFERENCES to roadmap_phases or roadmap_arcs
    new_sql = re.sub(
        r'\bREFERENCES\s+(?:roadmap_phases|roadmap_arcs)(?:\s*\([^)]*\))?(?:\s+ON\s+(?:DELETE|UPDATE)\s+[A-Za-z]+)*(?:\s+(?:NOT\s+)?DEFERRABLE(?:\s+INITIALLY\s+[A-Za-z]+)?)?',
        '',
        new_sql,
        flags=re.IGNORECASE,
    )

    # Strip table-level FOREIGN KEY constraints targeting roadmap_phases or roadmap_arcs
    new_sql = re.sub(
        r'(?:CONSTRAINT\s+\w+\s+)?FOREIGN\s+KEY\s*\([^)]*\)\s+REFERENCES\s+(?:roadmap_phases|roadmap_arcs)[^,)]*',
        '',
        new_sql,
        flags=re.IGNORECASE,
    )

    # Clean up double commas or commas before closing parenthesis
    new_sql = re.sub(r',\s*,', ',', new_sql)
    new_sql = re.sub(r',\s*\)', ')', new_sql)

    conn.execute(new_sql)

    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table_name})")]
    quoted_cols = ", ".join(f'"{c}"' for c in cols)
    conn.execute(f'INSERT INTO "{tmp_table}" ({quoted_cols}) SELECT {quoted_cols} FROM "{table_name}"')
    conn.execute(f'DROP TABLE "{table_name}"')
    conn.execute(f'ALTER TABLE "{tmp_table}" RENAME TO "{table_name}"')

    for idx_sql in index_sqls:
        conn.execute(idx_sql)

    return True


def _migrate_remove_roadmap_foreign_keys(conn: sqlite3.Connection) -> None:
    """Safely drop legacy FK references to roadmap_arcs and roadmap_phases without losing data.

    Uses SQLite's 12-step table-rebuild procedure to avoid ALTER TABLE DROP COLUMN
    trigger validation errors (gh:#5274 / LIVE-32).
    """
    conn.commit()
    fk_res = conn.execute("PRAGMA foreign_keys").fetchone()
    fk_on = bool(fk_res and fk_res[0])
    if fk_on:
        conn.execute("PRAGMA foreign_keys = OFF")

    try:
        view_triggers = [
            "trg_roadmap_phases_update",
            "trg_roadmap_phases_insert",
            "trg_roadmap_phases_delete",
            "trg_roadmap_arcs_insert",
            "trg_roadmap_arcs_update",
            "trg_roadmap_arcs_delete",
        ]
        for trg in view_triggers:
            conn.execute(f"DROP TRIGGER IF EXISTS {trg}")

        _rebuild_table_strip_roadmap_fks(conn, "goals")
        _rebuild_table_strip_roadmap_fks(conn, "cost_entries")

        row_phases = conn.execute("SELECT type FROM sqlite_master WHERE name = 'roadmap_phases'").fetchone()
        row_arcs = conn.execute("SELECT type FROM sqlite_master WHERE name = 'roadmap_arcs'").fetchone()
        if (row_phases and row_phases[0] == "view") and (row_arcs and row_arcs[0] == "view"):
            from synlynk.db_schema import _ROADMAP_TRIGGERS
            conn.executescript(_ROADMAP_TRIGGERS)

        conn.commit()
    finally:
        if fk_on:
            conn.execute("PRAGMA foreign_keys = ON")


def _migrate_db(conn: sqlite3.Connection) -> None:
    """Thin entry point: legacy versions 1-15, then the versioned runner
    for version 16+. See synlynk/migrations/runner.py."""
    _run_legacy_migration_and_repairs(conn)
    run_pending_migrations(conn)
    # Repair ledgers marked current that missed the gateway dimension.
    _add_column_if_missing(
        conn,
        table="cost_entries",
        column="gateway",
        definition="TEXT NOT NULL DEFAULT 'native'",
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_cost_entries_gateway ON cost_entries(gateway)")
    _migrate_archetype_schema(conn)
    from synlynk.db_schema import ensure_cost_entries_effective_view, ensure_derived_roadmap_views
    ensure_derived_roadmap_views(conn)
    ensure_cost_entries_effective_view(conn)


def _migrate_archetype_schema(conn: sqlite3.Connection) -> None:
    """Install the additive archetype substrate on old and fresh databases."""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS workspace_agents (
            agent_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL
        )"""
    )

    from synlynk.archetypes import ensure_archetype_schema

    ensure_archetype_schema(conn)
    for column, definition in (
        ("role", "TEXT"),
        ("archetype_id", "TEXT REFERENCES agent_archetypes(archetype_id)"),
        ("secondary_hat", "TEXT REFERENCES agent_archetypes(archetype_id)"),
        ("sfia_disciplines", "TEXT"),
        ("autonomy_level", "TEXT NOT NULL DEFAULT 'L1_ADVISORY'"),
        ("domain_autonomy_caps", "TEXT"),
    ):
        _add_column_if_missing(
            conn,
            table="workspace_agents",
            column=column,
            definition=definition,
        )


_VALID_COST_SOURCES = {
    "actual",
    "estimated_token_rate",
    "estimated_tshirt",
    "estimated_manual",
    "legacy_unknown",
    "true_up_reconciliation",
}


def repoint_cost_entries_epic_id(
    conn: sqlite3.Connection, old_epic_id: int, new_epic_id: int
) -> None:
    """Repoint cost rows from a duplicate roadmap arc to its canonical arc."""
    conn.execute(
        "UPDATE cost_entries SET epic_id = ? WHERE epic_id = ?",
        (new_epic_id, old_epic_id),
    )


_COST_ESTIMATE_DRIFT_THRESHOLD = 0.5  # 50% overage triggers the alert


def _maybe_alert_cost_estimate_drift(conn, *, job_id, harness, actual_usd, estimated_cost_usd) -> None:
    """Writes a COST_ESTIMATE_DRIFT sentinel alert when actual cost exceeds
    the pre-dispatch estimate by more than _COST_ESTIMATE_DRIFT_THRESHOLD.
    No-op when there was no reservation estimate to compare against.
    """
    if estimated_cost_usd is None or estimated_cost_usd <= 0.0 or actual_usd is None:
        return
    overage = (actual_usd - estimated_cost_usd) / estimated_cost_usd
    if overage <= _COST_ESTIMATE_DRIFT_THRESHOLD:
        return
    from synlynk.sentinel import _write_sentinel_alert
    _write_sentinel_alert(
        "WARNING",
        "COST_ESTIMATE_DRIFT",
        f"Job {job_id} ({harness}): actual cost ${actual_usd:.4f} exceeded "
        f"pre-dispatch estimate ${estimated_cost_usd:.4f} by {overage * 100:.0f}% "
        f"(threshold {_COST_ESTIMATE_DRIFT_THRESHOLD * 100:.0f}%).",
    )


def _insert_cost_row(
    session_date: str,
    agent: str = None,
    model: str = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_tokens: int = 0,
    cost_source: str = "actual",
    total_cost_usd: float = 0.0,
    notes: str = None,
    story_id: str = None,
    type_id: str = None,
    epic_id: int = None,
    phase_id: int = None,
    estimate_basis: str = None,
    job_id: str = None,
    api_equivalent_usd: float = None,
    actual_usd: float = None,
    payment_mode: str = None,
    dispatch_context: str = None,
    context_mode: str = None,
    session_id: str = None,
    pr_number: int = None,
    harness: str = None,
    agent_role: str = None,
    decision_revision: int = None,
    turn_breakdown=None,
    compaction_event_type: str = None,
    requested_harness: str = None,
    db_path: str = None,
    gateway: str = None,
) -> None:
    """Insert or update a cost_entries row through the single sanctioned path."""
    from synlynk import _get_db

    if cost_source not in _VALID_COST_SOURCES:
        raise ValueError(
            f"Invalid cost_source: {cost_source!r}, must be one of {_VALID_COST_SOURCES}"
        )

    # Distinguish home vs headless dispatch context; detection logic itself is future work (issue #740).
    if dispatch_context is None:
        dispatch_context = "unknown"

    conn = _get_db(db_path) if db_path is not None else _get_db()
    try:
        harness_val = harness or agent
        agent_val = agent or harness
        if requested_harness is None:
            requested_harness = harness_val

        # Estimate-vs-actual drift tracking (v0.26.9): pull the pre-dispatch
        # token estimate from the harness_reservations row this job opened
        # (closing a reservation sets status='released' but keeps the row,
        # so this lookup works whether or not the reservation was released).
        estimated_input_tokens = None
        estimated_output_tokens = None
        estimated_cost_usd = None
        if job_id:
            try:
                res_row = conn.execute(
                    "SELECT tokens FROM harness_reservations WHERE job_id=? ORDER BY id DESC LIMIT 1",
                    (job_id,),
                ).fetchone()
            except sqlite3.Error:
                res_row = None
            if res_row and res_row[0] is not None:
                _reserved_tokens = int(res_row[0])
                # Assume ~70% input / 30% output, matching the same ranking-time
                # assumption used in quota.py::_estimate_story_cost_usd — a pre-dispatch
                # reservation is a single blended token count with no input/output split.
                estimated_input_tokens = int(_reserved_tokens * 0.7)
                estimated_output_tokens = _reserved_tokens - estimated_input_tokens
                _param_api_equivalent_usd = api_equivalent_usd
                from synlynk.costs import api_equivalent_usd
                estimated_cost_usd = api_equivalent_usd(
                    harness_val or "claude",
                    estimated_input_tokens,
                    estimated_output_tokens,
                    model=model,
                )
                api_equivalent_usd = _param_api_equivalent_usd
        if decision_revision is None and job_id:
            try:
                row = conn.execute(
                    "SELECT MAX(revision) FROM job_terminal_decision WHERE job_id=?",
                    (job_id,),
                ).fetchone()
                decision_revision = row[0] if row else None
            except sqlite3.Error:
                pass
        role_val = agent_role
        if role_val is None and job_id:
            try:
                j_row = conn.execute("SELECT role FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone()
                if j_row and j_row[0]:
                    role_val = j_row[0]
            except Exception:
                pass
        if role_val is None and story_id:
            try:
                r_row = conn.execute("SELECT role FROM stories WHERE story_id=?", (story_id,)).fetchone()
                if r_row and r_row[0]:
                    role_val = r_row[0]
            except Exception:
                pass

        if type_id is None and job_id:
            try:
                type_row = conn.execute(
                    "SELECT type_id FROM daemon_jobs WHERE job_id=?",
                    (job_id,),
                ).fetchone()
                if type_row and type_row[0]:
                    type_id = type_row[0]
            except Exception:
                pass
        if type_id is None and story_id:
            try:
                type_row = conn.execute(
                    "SELECT type_id FROM stories WHERE story_id=?",
                    (story_id,),
                ).fetchone()
                if type_row and type_row[0]:
                    type_id = type_row[0]
            except Exception:
                pass

        if epic_id is None and phase_id is None and story_id:
            try:
                p_row = conn.execute(
                    "SELECT id, arc_version FROM roadmap_phases WHERE story_id=?",
                    (story_id,),
                ).fetchone()
                if p_row:
                    phase_id = p_row[0]
                    arc_row = conn.execute(
                        "SELECT id FROM roadmap_arcs WHERE version=?",
                        (p_row[1],),
                    ).fetchone()
                    if arc_row:
                        epic_id = arc_row[0]
                elif estimate_basis is None:
                    estimate_basis = "epic_unresolved"
            except sqlite3.Error:
                pass

        # Inherit context_mode from the job row when the caller did not pass one
        # so cost rollups can segment by task/full/none without plumbing every path.
        if context_mode is None and job_id is not None:
            try:
                row = conn.execute(
                    "SELECT context_mode FROM daemon_jobs WHERE job_id=?",
                    (job_id,),
                ).fetchone()
                if row and row[0]:
                    context_mode = row[0]
            except sqlite3.Error:
                pass
        if session_id is None and job_id is not None:
            try:
                row = conn.execute(
                    "SELECT session_id FROM daemon_jobs WHERE job_id=?",
                    (job_id,),
                ).fetchone()
                if row and row[0]:
                    session_id = row[0]
            except sqlite3.Error:
                pass
        if job_id is not None:
            existing = conn.execute(
                "SELECT id FROM cost_entries_effective WHERE job_id=?",
                (job_id,),
            ).fetchone()
            if existing:
                update_sql = """UPDATE cost_entries SET
                        session_date=?,
                        agent=?,
                        harness=COALESCE(?, harness),
                        agent_role=COALESCE(?, agent_role),
                        model=?,
                        input_tokens=?,
                        output_tokens=?,
                        cache_read_tokens=?,
                        cost_source=?,
                        estimate_basis=?,
                        total_cost_usd=?,
                        api_equivalent_usd=?,
                        actual_usd=?,
                        payment_mode=?,
                        notes=?,
                        story_id=?,
                        type_id=COALESCE(?, type_id),
                        epic_id=?,
                        phase_id=?,
                        dispatch_context=COALESCE(?, dispatch_context),
                        context_mode=COALESCE(?, context_mode),
                        session_id=COALESCE(?, session_id),
                        pr_number=COALESCE(?, pr_number)
                        ,decision_revision=COALESCE(?, decision_revision)
                        ,turn_usage_json=COALESCE(?, turn_usage_json)
                        ,estimated_input_tokens=COALESCE(estimated_input_tokens, ?)
                        ,estimated_output_tokens=COALESCE(estimated_output_tokens, ?)
                        ,estimated_cost_usd=COALESCE(estimated_cost_usd, ?)
                        ,compaction_event_type=COALESCE(?, compaction_event_type)
                        ,requested_harness=COALESCE(?, requested_harness)
                        ,gateway=COALESCE(?, gateway)
                    WHERE job_id=?"""
                update_params = (
                        session_date,
                        agent_val,
                        harness_val,
                        role_val,
                        model,
                        input_tokens,
                        output_tokens,
                        cache_read_tokens,
                        cost_source,
                        estimate_basis,
                        total_cost_usd,
                        api_equivalent_usd,
                        actual_usd,
                        payment_mode,
                        notes,
                        story_id,
                        type_id,
                        epic_id,
                        phase_id,
                        dispatch_context,
                        context_mode,
                        session_id,
                        pr_number,
                        decision_revision,
                        json.dumps(turn_breakdown, separators=(",", ":")) if turn_breakdown else None,
                        estimated_input_tokens,
                        estimated_output_tokens,
                        estimated_cost_usd,
                        compaction_event_type,
                        requested_harness,
                        gateway,
                        job_id,
                )
                try:
                    conn.execute(update_sql, update_params)
                except sqlite3.OperationalError as exc:
                    if "has no column named requested_harness" in str(exc).lower():
                        _add_column_if_missing(conn, table="cost_entries", column="requested_harness", definition="TEXT")
                        conn.execute(update_sql, update_params)
                    else:
                        raise
                conn.commit()
                _maybe_alert_cost_estimate_drift(
                    conn, job_id=job_id, harness=harness_val,
                    actual_usd=actual_usd if actual_usd is not None else total_cost_usd,
                    estimated_cost_usd=estimated_cost_usd,
                )
                return
        insert_sql = """INSERT INTO cost_entries
                (session_date, agent, harness, agent_role, model, input_tokens, output_tokens, cache_read_tokens,
                 cost_source, estimate_basis, total_cost_usd, api_equivalent_usd, actual_usd, payment_mode, notes, story_id, type_id, epic_id, phase_id, job_id, dispatch_context, context_mode, session_id, pr_number, decision_revision, turn_usage_json,
                 estimated_input_tokens, estimated_output_tokens, estimated_cost_usd, compaction_event_type, requested_harness, gateway)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
        insert_params = (
                session_date,
                agent_val,
                harness_val,
                role_val,
                model,
                input_tokens,
                output_tokens,
                cache_read_tokens,
                cost_source,
                estimate_basis,
                total_cost_usd,
                api_equivalent_usd,
                actual_usd,
                payment_mode,
                notes,
                story_id,
                type_id,
                epic_id,
                phase_id,
                job_id,
                dispatch_context,
                context_mode,
                session_id,
                pr_number,
                decision_revision,
                json.dumps(turn_breakdown, separators=(",", ":")) if turn_breakdown else None,
                estimated_input_tokens,
                estimated_output_tokens,
                estimated_cost_usd,
                compaction_event_type,
                requested_harness,
                gateway or "native",
        )
        try:
            conn.execute(insert_sql, insert_params)
        except sqlite3.OperationalError as exc:
            if "has no column named requested_harness" in str(exc).lower():
                _add_column_if_missing(conn, table="cost_entries", column="requested_harness", definition="TEXT")
                conn.execute(insert_sql, insert_params)
            else:
                raise
        conn.commit()
        _maybe_alert_cost_estimate_drift(
            conn, job_id=job_id, harness=harness_val,
            actual_usd=actual_usd if actual_usd is not None else total_cost_usd,
            estimated_cost_usd=estimated_cost_usd,
        )
    finally:
        conn.close()


def _update_cost_entry_models(conn, replacements) -> int:
    """Apply guarded model corrections through the cost ledger chokepoint."""
    before = conn.total_changes
    conn.executemany(
        "UPDATE cost_entries SET model=? WHERE id=? AND model=?",
        replacements,
    )
    return conn.total_changes - before


def _update_cost_entry_estimates(conn, replacements) -> int:
    """Apply guarded estimated-cost corrections through the ledger chokepoint."""
    before = conn.total_changes
    conn.executemany(
        "UPDATE cost_entries SET total_cost_usd=? WHERE id=? AND model=? "
        "AND total_cost_usd IS ? AND cost_source='estimated_token_rate'",
        replacements,
    )
    return conn.total_changes - before


def repoint_cost_entries_phase_id(conn: sqlite3.Connection, old_phase_id: int, new_goal_id: int) -> int:
    """Repoint cost_entries.phase_id from a legacy phase id to a goal id."""
    res = conn.execute("UPDATE cost_entries SET phase_id = ? WHERE phase_id = ?", (new_goal_id, old_phase_id))
    return res.rowcount


def get_costs_by_harness(conn: sqlite3.Connection = None) -> dict[str, float]:
    """Return total cost USD grouped by compute harness."""
    from synlynk import _get_db

    close_conn = False
    if conn is None:
        conn = _get_db()
        close_conn = True
    try:
        rows = conn.execute(
            "SELECT COALESCE(NULLIF(harness, ''), NULLIF(agent, ''), 'unknown'), "
            "SUM(COALESCE(total_cost_usd, 0.0)) "
            "FROM cost_entries_effective "
            "GROUP BY COALESCE(NULLIF(harness, ''), NULLIF(agent, ''), 'unknown')"
        ).fetchall()
        return {r[0]: round(float(r[1] or 0.0), 4) for r in rows}
    finally:
        if close_conn:
            conn.close()


def get_costs_by_agent_role(conn: sqlite3.Connection = None) -> dict[str, float]:
    """Return total cost USD grouped by workspace agent role."""
    from synlynk import _get_db

    close_conn = False
    if conn is None:
        conn = _get_db()
        close_conn = True
    try:
        rows = conn.execute(
            "SELECT COALESCE(NULLIF(agent_role, ''), 'unattributed'), "
            "SUM(COALESCE(total_cost_usd, 0.0)) "
            "FROM cost_entries_effective "
            "GROUP BY COALESCE(NULLIF(agent_role, ''), 'unattributed')"
        ).fetchall()
        return {r[0]: round(float(r[1] or 0.0), 4) for r in rows}
    finally:
        if close_conn:
            conn.close()

def _migrate_import(docs_dir: str, dry_run: bool = False) -> None:
    """Parse flat files in docs_dir -> state.db. Prints import summary.

    Loud-fail (MigrationImportError) when a non-empty source lands zero new rows
    *and* none of the attempted rows already exist under their natural keys.
    Idempotent re-runs (INSERT OR IGNORE no-ops on already-present keys) are
    treated as success — see #276.
    """
    from synlynk import _get_db, _parse_costs_md, _parse_devlog_file, _parse_memory_md, _parse_roadmap_md, _parse_todo_metadata
    conn = _get_db()
    counts = {}
    inserted_counts = {}
    attempted_counts = {}
    # Rows whose natural key already exists — not a failure on re-run (#276).
    already_present_counts = {}

    memory_path = os.path.join(docs_dir, "memory.md")
    if os.path.exists(memory_path):
        with open(memory_path) as f:
            sections = _parse_memory_md(f.read())
        counts["memory_entries"] = len(sections)
        attempted_counts["memory_entries"] = len(sections)
        inserted_counts["memory_entries"] = 0
        already_present_counts["memory_entries"] = 0
        if not dry_run:
            for s in sections:
                try:
                    # Natural key: section title (cmd_memory_add treats it as unique).
                    existing = conn.execute(
                        "SELECT 1 FROM memory_entries WHERE section=? LIMIT 1",
                        (s["section"],),
                    ).fetchone()
                    if existing:
                        already_present_counts["memory_entries"] += 1
                        continue
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO memory_entries (section, body, author) VALUES (?,?,?)",
                        (s["section"], s["body"], s["author"]),
                    )
                    if getattr(cursor, "rowcount", 0) > 0:
                        inserted_counts["memory_entries"] += 1
                except Exception as e:
                    print(f"  ⚠ memory.md section skipped: {e}")

    roadmap_path = os.path.join(docs_dir, "roadmap.md")
    if os.path.exists(roadmap_path):
        with open(roadmap_path) as f:
            arcs, phases = _parse_roadmap_md(f.read())
        counts["roadmap_arcs"] = len(arcs)
        counts["roadmap_phases"] = len(phases)
        attempted_counts["roadmap_arcs"] = len(arcs)
        attempted_counts["roadmap_phases"] = len(phases)
        inserted_counts["roadmap_arcs"] = 0
        inserted_counts["roadmap_phases"] = 0
        already_present_counts["roadmap_arcs"] = 0
        already_present_counts["roadmap_phases"] = 0
        if not dry_run:
            for a in arcs:
                try:
                    # Natural key: version (UNIQUE on roadmap_arcs).
                    existing = conn.execute(
                        "SELECT 1 FROM roadmap_arcs WHERE version=? LIMIT 1",
                        (a["version"],),
                    ).fetchone()
                    if existing:
                        already_present_counts["roadmap_arcs"] += 1
                        continue
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO roadmap_arcs (version, title, status, goal_id) VALUES (?,?,?,?)",
                        (a["version"], a["title"], a["status"], a.get("goal_id")),
                    )
                    if getattr(cursor, "rowcount", 0) > 0 or conn.execute("SELECT 1 FROM roadmap_arcs WHERE version=?", (a["version"],)).fetchone():
                        inserted_counts["roadmap_arcs"] += 1
                except Exception as e:
                    print(f"  ⚠ roadmap arc skipped: {e}")
            for p in phases:
                try:
                    # Natural key: (arc_version, phase_title).
                    existing = conn.execute(
                        "SELECT 1 FROM roadmap_phases "
                        "WHERE arc_version=? AND phase_title=? LIMIT 1",
                        (p["arc_version"], p["phase_title"]),
                    ).fetchone()
                    if existing:
                        already_present_counts["roadmap_phases"] += 1
                        continue
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO roadmap_phases "
                        "(arc_version, phase_title, status, priority) VALUES (?,?,?,?)",
                        (p["arc_version"], p["phase_title"], p["status"], p["priority"]),
                    )
                    if getattr(cursor, "rowcount", 0) > 0 or conn.execute("SELECT 1 FROM roadmap_phases WHERE arc_version=? AND phase_title=?", (p["arc_version"], p["phase_title"])).fetchone():
                        inserted_counts["roadmap_phases"] += 1
                except Exception as e:
                    print(f"  ⚠ roadmap phase skipped: {e}")

    costs_path = os.path.join(docs_dir, "costs.md")
    if os.path.exists(costs_path):
        with open(costs_path) as f:
            rows = _parse_costs_md(f.read())
        counts["cost_entries"] = len(rows)
        attempted_counts["cost_entries"] = len(rows)
        inserted_counts["cost_entries"] = 0
        already_present_counts["cost_entries"] = 0
        if not dry_run:
            for r in rows:
                try:
                    # Legacy cost rows have no stable unique key (job_id is null).
                    # Match a prior import by the flat-file fingerprint fields.
                    existing = conn.execute(
                        "SELECT 1 FROM cost_entries_effective "
                        "WHERE session_date=? AND IFNULL(agent,'')=IFNULL(?, '') "
                        "AND IFNULL(model,'')=IFNULL(?, '') "
                        "AND IFNULL(input_tokens, -1)=IFNULL(?, -1) "
                        "AND IFNULL(output_tokens, -1)=IFNULL(?, -1) "
                        "AND IFNULL(notes,'')=IFNULL(?, '') "
                        "LIMIT 1",
                        (
                            r["session_date"],
                            r["agent"],
                            r["model"],
                            r["input_tokens"],
                            r["output_tokens"],
                            r["notes"],
                        ),
                    ).fetchone()
                    if existing:
                        already_present_counts["cost_entries"] += 1
                        continue
                    cursor = conn.execute(
                        """INSERT INTO cost_entries
                           (session_date, agent, model, input_tokens, output_tokens,
                            cache_read_tokens, story_id, epic_id, phase_id,
                            total_cost_usd, notes, cost_source, estimate_basis, job_id)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            r["session_date"],
                            r["agent"],
                            r["model"],
                            r["input_tokens"],
                            r["output_tokens"],
                            r["cache_read_tokens"],
                            r.get("story_id"),
                            r.get("epic_id"),
                            r.get("phase_id"),
                            r["total_cost_usd"],
                            r["notes"],
                            "legacy_unknown",
                            None,
                            None,
                        ),
                    )
                    if getattr(cursor, "rowcount", 0) > 0:
                        inserted_counts["cost_entries"] += 1
                except Exception as e:
                    print(f"  ⚠ cost row skipped: {e}")

    devlogs_dir = os.path.join(docs_dir, "devlogs")
    devlog_count = 0
    inserted_counts["devlog_entries"] = 0
    attempted_counts["devlog_entries"] = 0
    already_present_counts["devlog_entries"] = 0
    if os.path.isdir(devlogs_dir):
        for fname in sorted(os.listdir(devlogs_dir)):
            if not fname.endswith(".md") or fname == "README.md":
                continue
            author = fname[:-3]
            with open(os.path.join(devlogs_dir, fname)) as f:
                entries = _parse_devlog_file(f.read(), author)
            devlog_count += len(entries)
            attempted_counts["devlog_entries"] += len(entries)
            if not dry_run:
                for e in entries:
                    try:
                        # Natural key: author + date + session title.
                        existing = conn.execute(
                            "SELECT 1 FROM devlog_entries "
                            "WHERE author=? AND entry_date=? "
                            "AND IFNULL(session_title,'')=IFNULL(?, '') "
                            "LIMIT 1",
                            (e["author"], e["entry_date"], e["session_title"]),
                        ).fetchone()
                        if existing:
                            already_present_counts["devlog_entries"] += 1
                            continue
                        cursor = conn.execute(
                            "INSERT OR IGNORE INTO devlog_entries "
                            "(author, entry_date, session_title, body) VALUES (?,?,?,?)",
                            (e["author"], e["entry_date"], e["session_title"], e["body"]),
                        )
                        if getattr(cursor, "rowcount", 0) > 0:
                            inserted_counts["devlog_entries"] += 1
                    except Exception as ex:
                        print(f"  ⚠ devlog entry skipped ({fname}): {ex}")
    counts["devlog_entries"] = devlog_count

    if not dry_run:
        _import_todo_to_stories(docs_dir, conn=conn)

    todo_path = os.path.join(docs_dir, "todo.md")
    todo_sync_count = 0
    inserted_counts["todo_metadata"] = 0
    attempted_counts["todo_metadata"] = 0
    already_present_counts["todo_metadata"] = 0
    if os.path.exists(todo_path):
        with open(todo_path) as f:
            meta_rows = _parse_todo_metadata(f.read())
        todo_sync_count = len(meta_rows)
        if not dry_run:
            for m in meta_rows:
                if not m["gh_issue"]:
                    continue
                attempted_counts["todo_metadata"] += 1
                try:
                    existing = conn.execute(
                        "SELECT gh_issue FROM stories WHERE story_id=?",
                        (m["story_id"],),
                    ).fetchone()
                    if existing is not None and existing[0] == m["gh_issue"]:
                        already_present_counts["todo_metadata"] += 1
                        continue
                    cursor = conn.execute(
                        "UPDATE stories SET gh_issue=? WHERE story_id=?",
                        (m["gh_issue"], m["story_id"]),
                    )
                    if getattr(cursor, "rowcount", 0) > 0:
                        inserted_counts["todo_metadata"] += 1
                except Exception as e:
                    print(f"  ⚠ todo.md story sync skipped ({m['story_id']}): {e}")
    counts["todo_metadata"] = todo_sync_count

    conn.commit()
    conn.close()

    prefix = "Would import" if dry_run else "Imported"
    if "memory_entries" in counts:
        print(f"  {prefix}: memory.md     → {counts['memory_entries']} sections → memory_entries")
    if "roadmap_arcs" in counts:
        print(
            f"  {prefix}: roadmap.md    → {counts['roadmap_arcs']} arcs, "
            f"{counts['roadmap_phases']} phases → roadmap_arcs + roadmap_phases"
        )
    if "cost_entries" in counts:
        print(f"  {prefix}: costs.md      → {counts['cost_entries']} rows → cost_entries")
    if "devlog_entries" in counts:
        print(f"  {prefix}: devlogs/      → {counts['devlog_entries']} entries → devlog_entries")
    if counts.get("todo_metadata", 0):
        print(f"  {prefix}: todo.md       → {counts['todo_metadata']} stories with metadata synced")
    if dry_run:
        print("\n  No files moved. No git changes.")

    if dry_run:
        return

    failures = []
    for key, parsed_total in counts.items():
        attempted_total = attempted_counts.get(key, parsed_total)
        inserted_total = inserted_counts.get(key, 0)
        already_total = already_present_counts.get(key, 0)
        # Genuine 0-of-N failure: rows were attempted, none inserted, and not every
        # attempted row was already present (idempotent no-op). #276
        if attempted_total > 0 and inserted_total == 0 and already_total < attempted_total:
            if key == "todo_metadata":
                failures.append(
                    f"{key} ({parsed_total} parsed, {attempted_total} attempted, 0 inserted)"
                )
            else:
                failures.append(f"{key} ({parsed_total} parsed/attempted, 0 inserted)")
    if failures:
        raise MigrationImportError(
            "0 rows inserted for non-empty source file(s): " + "; ".join(failures)
        )

def _migrate_dr_mirror(backup_dir: str) -> None:
    """Mirror backup_dir -> dr_sync_path/project-docs/ if configured."""
    import shutil as _shutil

    try:
        workspace_path = os.path.join(".synlynk", "workspace.json")
        legacy_path = os.path.join(".synlynk", "config.json")
        cfg_path = workspace_path if os.path.exists(workspace_path) else legacy_path
        if not os.path.exists(cfg_path):
            return
        with open(cfg_path) as f:
            cfg = json.load(f)
        dr_path = cfg.get("dr_sync_path")
        if not dr_path:
            return
        dr_path = os.path.expanduser(str(dr_path))
        if not os.path.isdir(dr_path):
            return
        dst = os.path.join(dr_path, "project-docs")
        if os.path.exists(dst):
            _shutil.rmtree(dst)
        _shutil.copytree(backup_dir, dst)
        print(f"  ✓ DR mirror written to {dst}")
    except Exception as e:
        print(f"  ⚠ DR mirror failed (continuing): {e}")

def cmd_migrate(dry_run: bool = False, recover: bool = False, setup_dr: bool = False) -> None:
    """Migrate project-docs/ -> .synlynk/project-docs/ and state.db."""
    from synlynk import DB_PATH, _docs_dir, _get_project_root, _migrate_import, _synlynk_project_docs_dir
    import shutil as _shutil

    print(f"  DB path: {DB_PATH}")
    project_root = _get_project_root()

    if setup_dr:
        path = input(
            "DR sync folder path "
            "(e.g. ~/Library/Mobile Documents/com~apple~CloudDocs/synlynk): "
        ).strip()
        path = os.path.expanduser(path)
        if not os.path.isdir(path):
            print(f"  ✗ Path not found: {path}")
            return
        workspace_path = os.path.join(project_root, ".synlynk", "workspace.json")
        legacy_path = os.path.join(project_root, ".synlynk", "config.json")
        cfg_path = workspace_path if os.path.exists(workspace_path) else legacy_path
        cfg = {}
        if os.path.exists(cfg_path):
            with open(cfg_path) as f:
                cfg = json.load(f)
        cfg["dr_sync_path"] = path
        with open(cfg_path, "w") as f:
            json.dump(cfg, f, indent=2)
        print(f"  ✓ DR sync path set: {path}")
        return

    sentinel = os.path.join(project_root, ".synlynk", ".synlynk_migrated")

    if recover:
        backup_dir = _synlynk_project_docs_dir()
        if not os.path.isdir(backup_dir):
            print("  ✗ No backup at .synlynk/project-docs/ — cannot recover")
            return
        print("  ▶ Re-importing from .synlynk/project-docs/ ...")
        try:
            _migrate_import(backup_dir)
        except MigrationImportError as exc:
            print(f"  ✗ {exc}")
            raise SystemExit(1)
        print("  ✓ Recovery complete")
        return

    if os.path.exists(sentinel):
        print("  Already migrated. Use --recover to re-import from backup.")
        return

    raw_docs_dir = _docs_dir()
    docs_dir = os.path.join(project_root, raw_docs_dir) if not os.path.isabs(raw_docs_dir) else raw_docs_dir
    if not os.path.isdir(docs_dir):
        print(f"  ✗ {raw_docs_dir}/ not found — nothing to migrate")
        return

    if dry_run:
        print("  DRY RUN — no files written, no git changes\n")
        _migrate_import(docs_dir, dry_run=True)
        return

    backup_dir = _synlynk_project_docs_dir()
    from synlynk.rollback import rollback_checkpoint
    abs_db_path = os.path.abspath(DB_PATH)
    cwd = os.path.abspath(os.getcwd())
    db_path_for_rollback = DB_PATH
    if os.path.commonpath([abs_db_path, cwd]) == cwd:
        db_path_for_rollback = os.path.relpath(abs_db_path, cwd)
    docs_dir_for_rollback = docs_dir
    abs_docs_dir = os.path.abspath(docs_dir)
    if os.path.commonpath([abs_docs_dir, cwd]) == cwd:
        docs_dir_for_rollback = os.path.relpath(abs_docs_dir, cwd)
    untracked_paths = [
        db_path_for_rollback,
        f"{db_path_for_rollback}-wal",
        f"{db_path_for_rollback}-shm",
        f"{db_path_for_rollback}-journal",
        backup_dir,
        sentinel,
        docs_dir_for_rollback,
    ]

    try:
        with rollback_checkpoint(
            "migrate",
            untracked_paths=untracked_paths,
        ):
            print("  ▶ Importing flat files → state.db ...")
            try:
                _migrate_import(docs_dir)
            except MigrationImportError as exc:
                print(f"  ✗ {exc}")
                raise

            print(f"  ▶ Copying {raw_docs_dir}/ → {backup_dir}/ ...")
            if os.path.exists(backup_dir):
                _shutil.rmtree(backup_dir)
            _shutil.copytree(docs_dir, backup_dir)

            _migrate_dr_mirror(backup_dir)

            subprocess.run(
                ["git", "rm", "--cached", "-r", "--quiet", "--ignore-unmatch", raw_docs_dir],
                cwd=project_root,
                check=False,
                stderr=subprocess.DEVNULL,
            )
            print(f"  ✓ git rm --cached {raw_docs_dir}/")

            gitignore = os.path.join(project_root, ".gitignore")
            docs_rule = f"{raw_docs_dir.rstrip('/')}/"
            already = False
            if os.path.exists(gitignore):
                with open(gitignore) as f:
                    already = any(
                        line.strip() in {docs_rule, docs_rule.rstrip("/")}
                        for line in f
                    )
            if not already:
                with open(gitignore, "a") as f:
                    f.write(docs_rule + "\n")
                print(f"  ✓ Added {docs_rule} to .gitignore")

            with open(sentinel, "w") as f:
                f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ"))
            print("  ✓ Sentinel written")

            if os.path.exists(gitignore):
                subprocess.run(["git", "add", ".gitignore"], check=True)
            subprocess.run(["git", "add", "-f", sentinel], check=True)
            subprocess.run(
                [
                    "git",
                    "commit",
                    "--no-verify",
                    "-m",
                    "chore: synlynk migrate — project-docs moved to .synlynk, "
                    "state.db is now source of truth",
                ],
                check=True,
            )
            print("  ✓ Committed")
            # Lock generated 4-docs in workspace docs dir to prevent manual drift
            for fname in ("todo.md", "roadmap.md", "memory.md", "costs.md"):
                doc_path = os.path.join(docs_dir, fname)
                if os.path.exists(doc_path):
                    try:
                        os.chmod(doc_path, 0o444)
                    except Exception:
                        pass
            print("  ✓ Locked generated 4-docs (read-only projections)")
    except MigrationImportError:
        raise SystemExit(1)

def _resolved_docs_dir() -> str:
    """Absolute project-docs directory for the current Git checkout.

    ``_docs_dir()`` returns the workspace.json value as configured, normally
    the relative string ``project-docs``. Generated docs are tracked per
    checkout, so resolve relative paths against the current worktree root;
    shared state DB resolution remains on ``_project_root()``.
    """
    from synlynk import _docs_dir, _working_tree_root

    root = os.path.realpath(_working_tree_root())
    docs_dir = _docs_dir()
    if not docs_dir or os.path.isabs(docs_dir):
        return docs_dir

    # Nested invocations cannot discover the workspace configuration by
    # looking in cwd. Load its relative setting from the checkout root instead.
    for config_name in ("workspace.json", "config.json"):
        config_path = os.path.join(root, ".synlynk", config_name)
        if not os.path.exists(config_path):
            continue
        try:
            with open(config_path) as fh:
                configured = json.load(fh).get("project_docs_dir")
            if configured:
                docs_dir = str(configured)
            break
        except (OSError, json.JSONDecodeError):
            break

    if os.path.isabs(docs_dir):
        return docs_dir
    resolved = os.path.abspath(os.path.join(root, docs_dir))
    real_resolved = os.path.realpath(resolved)
    try:
        inside_root = os.path.commonpath([root, real_resolved]) == root
    except ValueError:
        inside_root = False
    if not inside_root:
        raise RuntimeError(
            f"relative project_docs_dir escapes the current checkout: {docs_dir!r}"
        )
    return resolved


def _write_generated_project_doc(filename: str, content: str) -> None:
    """Write a generated 4-doc to the migrated cache and the git-tracked docs dir."""
    from synlynk import (
        DB_PATH,
        _dr_sync,
        _generated_doc_side_effects_allowed,
        _is_migrated,
        _synlynk_project_docs_dir,
        _working_tree_root,
    )

    if not _generated_doc_side_effects_allowed():
        return

    # Resolve and validate the caller's checkout before writing even the
    # migrated cache, so an unknown root never produces a partial side effect.
    docs_dir = _resolved_docs_dir()

    def _is_tracked(path: str) -> bool:
        try:
            root = _working_tree_root()
            relative = os.path.relpath(path, root)
            result = subprocess.run(
                ["git", "ls-files", "--error-unmatch", "--", relative],
                cwd=root,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            return bool(result and getattr(result, "returncode", None) == 0)
        except Exception:
            # Tracking is advisory; mocked or unavailable subprocess runners
            # must not prevent generated docs from being written.
            return False

    def _split_table_row(line: str) -> list:
        cells = []
        current = []
        escaped = False
        for char in line.strip().strip("|"):
            if char == "|" and not escaped:
                cells.append("".join(current).strip())
                current = []
            else:
                current.append(char)
            escaped = char == "\\" and not escaped
            if char != "\\":
                escaped = False
        cells.append("".join(current).strip())
        return cells

    def _reconcile_costs(existing: str, generated: str) -> str:
        if "| Date | Agent |" not in generated:
            return generated

        def rows(text: str) -> list:
            return [
                line
                for line in text.splitlines(keepends=True)
                if line.lstrip().startswith("|")
                and len(_split_table_row(line)) >= 9
                and not set(_split_table_row(line)[0]) <= {"-", ":"}
                and not line.lstrip().startswith("| Date | Agent |")
            ]

        def key(line: str):
            cells = _split_table_row(line)
            # Cost entries are immutable ledger rows.  Date + agent is not a
            # unique identity: concurrent jobs can emit several rows for the
            # same agent in the same minute.  Union the complete rendered row
            # so none of those rows can overwrite another during regeneration.
            return tuple(cells) if len(cells) >= 9 else None

        local_rows = rows(generated)
        disk_rows = rows(existing)
        merged = {}
        order = []
        for line in disk_rows + local_rows:
            row_key = key(line)
            if row_key is None:
                continue
            if row_key not in merged:
                order.append(row_key)
            merged[row_key] = line
        merged_rows = [merged[row_key] for row_key in order]

        generated_lines = generated.splitlines(keepends=True)
        header_index = next(
            (index for index, line in enumerate(generated_lines)
             if line.lstrip().startswith("| Date | Agent |")),
            None,
        )
        if header_index is None:
            return generated
        start = header_index + 2
        end = start
        while end < len(generated_lines) and generated_lines[end].lstrip().startswith("|"):
            end += 1
        return "".join(generated_lines[:start] + merged_rows + generated_lines[end:])

    def _reconcile_memory(existing: str, generated: str) -> str:
        disk_sections = _parse_memory_md(existing)
        local_sections = _parse_memory_md(generated)
        merged = {}
        order = []
        for row in disk_sections + local_sections:
            section = row["section"]
            if section not in merged:
                order.append(section)
            merged[section] = row
        header = generated.split("## ", 1)[0]
        if not header and existing:
            header = existing.split("## ", 1)[0]
        body = "".join(
            f"## {merged[section]['section']}\n\n{merged[section]['body']}\n\n"
            for section in order
        )
        return header + body

    def _reconcile(path: str, generated: str) -> str:
        if filename not in {"costs.md", "memory.md"}:
            return generated
        if not os.path.exists(path):
            return generated
        try:
            with open(path) as fh:
                existing = fh.read()
        except OSError:
            return generated
        if filename == "costs.md":
            return _reconcile_costs(existing, generated)
        return _reconcile_memory(existing, generated)

    paths = []
    if _is_migrated():
        syn_dir = _synlynk_project_docs_dir()
        os.makedirs(syn_dir, exist_ok=True)
        paths.append(os.path.join(syn_dir, filename))
    if docs_dir:
        if _is_migrated() or os.path.exists(docs_dir):
            os.makedirs(docs_dir, exist_ok=True)
            paths.append(os.path.join(docs_dir, filename))
        elif not _is_migrated():
            return

    seen = set()
    for path in paths:
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        try:
            reconciled_content = _reconcile(path, content)
            from synlynk.regen_guard import check_regen_write_guard
            check_regen_write_guard(path, reconciled_content, source_path=DB_PATH)

            # Dual-lock support: if the file is locked read-only, temporarily unlock to write
            was_locked = False
            if os.path.exists(path):
                mode = os.stat(path).st_mode
                if not (mode & 0o200):  # owner write bit not set
                    was_locked = True
                    try:
                        os.chmod(path, mode | 0o200 | 0o020)
                    except Exception:
                        pass

            with open(path, "w") as fh:
                fh.write(reconciled_content)

            # Re-lock if the file was previously locked, or if this is the workspace docs_dir in a migrated repo
            is_workspace_doc = False
            if docs_dir:
                try:
                    is_workspace_doc = os.path.realpath(path) == os.path.realpath(os.path.join(docs_dir, filename))
                except Exception:
                    pass
            if was_locked or (_is_migrated() and is_workspace_doc):
                try:
                    os.chmod(path, 0o444)
                except Exception:
                    pass
        except (OSError, PermissionError):
            continue
    if _is_migrated():
        _dr_sync(filename)


def _generate_todo_md() -> None:
    """Writes todo.md as a generated view of stories.
    Post-migration: writes to .synlynk/project-docs/todo.md and project-docs/todo.md.
    Pre-migration: writes to project-docs/todo.md."""
    from synlynk import _get_db, _is_migrated

    # Tests use an isolated DB by default, but many legacy tests intentionally
    # keep the repository-root cwd. Refuse to project that temporary DB into
    # the real checkout unless the test explicitly opts into project_dir.
    if (
        os.environ.get("SYNLYNK_TEST_ISOLATED_DB") == "1"
        and os.environ.get("SYNLYNK_TEST_PROJECT_DIR") != "1"
        and os.path.exists(os.path.join(os.getcwd(), ".git"))
    ):
        return
    if not _is_migrated():
        docs_dir = _resolved_docs_dir()
        if not docs_dir or not os.path.exists(docs_dir):
            return

    conn = _get_db()
    # Evaluate the roadmap views once for the whole queue.
    rows = conn.execute(
        """
        WITH live_story AS MATERIALIZED (
            SELECT DISTINCT rp.story_id
            FROM roadmap_phases rp
            JOIN roadmap_arcs ra ON ra.version = rp.arc_version
            WHERE rp.story_id IS NOT NULL
              AND ra.status IN ('in_progress', 'active', 'ready')
        )
        SELECT s.story_id, s.title, s.engg_domain, s.status, s.created_at,
               CASE
                 WHEN s.story_id IN (SELECT story_id FROM live_story)
                   AND s.status IN ('in_progress', 'claimed', 'ready') THEN 0
                 WHEN EXISTS (
                   SELECT 1 FROM goals g
                   WHERE (g.goal_id = s.goal_id
                          OR EXISTS (
                            SELECT 1 FROM goal_contributions gc
                            WHERE gc.story_id=s.story_id AND gc.goal_id = g.goal_id
                          ))
                     AND g.status IN ('active', 'in_progress')
                     AND (g.placement_status = 'placed' OR g.kind = 'feature')
                 ) THEN 1
                 ELSE 2
               END AS priority_group
        FROM stories s
        WHERE s.archived_at IS NULL
        ORDER BY priority_group ASC, s.created_at DESC, s.story_id ASC
        """
    ).fetchall()
    conn.close()

    cutoff = time.time() - (90 * 24 * 60 * 60)
    active_rows = []
    legacy_omitted = 0
    for story_id, title, engg_domain, status, created_at, priority_group in rows:
        try:
            created_epoch = time.mktime(time.strptime(str(created_at)[:19], "%Y-%m-%d %H:%M:%S"))
        except (TypeError, ValueError):
            created_epoch = cutoff
        if priority_group == 2 and created_epoch < cutoff:
            legacy_omitted += 1
            continue
        active_rows.append((story_id, title, engg_domain, status))

    lines = [
        "# Tasks (generated - source of truth is state.db)\n",
        "# Edit via: synlynk story create/update | Do NOT hand-edit this file\n\n",
    ]
    for story_id, title, engg_domain, status in active_rows:
        if status == "done":
            check = "x"
        elif status == "deferred":
            check = "-"
        else:
            check = " "
        domain = f" [{engg_domain}]" if engg_domain and engg_domain != "unknown" else ""
        lines.append(f"- [{check}] {title or story_id}{domain} <!-- id:{story_id} -->\n")
    if legacy_omitted:
        lines.append(f"\n> {legacy_omitted} legacy story omitted from the active queue (older than 90 days).\n")

    _write_generated_project_doc("todo.md", "".join(lines))


def _rotate_project_doc(file_stem: str, all_rows: list, keep_n: int = None) -> list:
    """Rotate older generated project-doc rows into archive files.

    Interactive rotation stores the archive beside the current checkout's
    configured docs and best-effort stages the resulting artifacts. Dispatcher
    jobs skip rotation artifacts because they are incidental project-wide
    snapshots, not part of the job's requested change.
    """
    from synlynk import _generated_doc_side_effects_allowed

    if not _generated_doc_side_effects_allowed():
        return all_rows

    n = keep_n if keep_n is not None else _PROJECT_DOC_KEEP_N
    if len(all_rows) <= n:
        return all_rows

    archived_rows = all_rows[:-n]
    live_rows = all_rows[-n:]

    base_dir = _resolved_docs_dir()
    archive_dir = os.path.join(base_dir, "archive")
    os.makedirs(archive_dir, exist_ok=True)

    period = time.strftime("%Y-H%m")
    archive_filename = f"{file_stem}-{period}.md"
    archive_path = os.path.join(archive_dir, archive_filename)
    cursor_path = os.path.join(archive_dir, f".{file_stem}-archive.cursor")

    def row_key(row) -> str:
        return json.dumps(row, ensure_ascii=True, default=str, separators=(",", ":"))

    last_archived = None
    if os.path.exists(cursor_path):
        try:
            with open(cursor_path) as f:
                last_archived = json.load(f).get("last_archived")
        except (OSError, ValueError, AttributeError):
            last_archived = None

    append_from = 0
    if last_archived is not None:
        for index, row in enumerate(archived_rows):
            if row_key(row) == last_archived:
                append_from = index + 1
                break
    rows_to_append = archived_rows[append_from:]
    if rows_to_append:
        with open(archive_path, "a") as f:
            for row in rows_to_append:
                f.write(str(row) + "\n")
        with open(cursor_path, "w") as f:
            json.dump({"last_archived": row_key(rows_to_append[-1])}, f)

    index_path = os.path.join(archive_dir, "INDEX.md")
    existing_index = ""
    if os.path.exists(index_path):
        with open(index_path) as f:
            existing_index = f.read()
    if archive_filename not in existing_index:
        with open(index_path, "a") as f:
            if not existing_index:
                f.write("# Archive Index\n\n")
            f.write(
                f"- [{archive_filename}]({archive_filename}) \u2014 {file_stem} entries older than the live window\n"
            )

    try:
        subprocess.run(
            ["git", "add", "--", archive_path, index_path, cursor_path],
            cwd=base_dir,
            check=False,
            capture_output=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        pass

    return live_rows


def _detect_hand_edit(filename: str) -> str | None:
    """Detect a genuine uncommitted hand-edit for a generated project doc."""
    from synlynk import _docs_dir, _is_migrated, _synlynk_project_docs_dir

    if _is_migrated():
        file_path = os.path.join(_synlynk_project_docs_dir(), filename)
    else:
        file_path = os.path.join(_docs_dir(), filename)
    if not os.path.exists(file_path):
        return None

    workspace_root = os.path.abspath(os.getcwd())
    docs_dir = _resolved_docs_dir() if "_resolved_docs_dir" in globals() else _docs_dir()

    # Per gh:#2653 / #4705, if a generated doc is ignored in git, state.db is the sole authority
    if docs_dir:
        docs_file = os.path.join(docs_dir, filename)
        try:
            ig = subprocess.run(
                ["git", "check-ignore", "-q", "--", docs_file],
                cwd=workspace_root,
                capture_output=True,
                check=False,
            )
            if ig.returncode == 0:
                return None
        except Exception:
            pass

    with open(file_path) as f:
        working_tree_content = f.read()

    committed_blob = None
    while True:
        if os.path.exists(os.path.join(workspace_root, ".git")):
            rel_path = os.path.relpath(file_path, workspace_root).replace(os.sep, "/")
            try:
                proc = subprocess.run(
                    ["git", "show", f"HEAD:{rel_path}"],
                    cwd=workspace_root,
                    capture_output=True,
                    text=True,
                )
                if proc.returncode == 0:
                    committed_blob = proc.stdout
            except Exception:
                committed_blob = None
            break
        parent = os.path.dirname(workspace_root)
        if parent == workspace_root:
            break
        workspace_root = parent

    if committed_blob is not None and working_tree_content == committed_blob:
        return None

    # If the migrated copy differs or is not in git HEAD, check if the workspace
    # docs_dir copy (e.g. project-docs/filename) matches git HEAD.
    if docs_dir:
        docs_file = os.path.join(docs_dir, filename)
        if os.path.exists(docs_file):
            try:
                rel_docs = os.path.relpath(docs_file, workspace_root).replace(os.sep, "/")
                p = subprocess.run(
                    ["git", "show", f"HEAD:{rel_docs}"],
                    cwd=workspace_root,
                    capture_output=True,
                    text=True,
                )
                if p.returncode == 0:
                    with open(docs_file) as f:
                        if f.read() == p.stdout:
                            return None
            except Exception:
                pass

    generator_name = _GENERATORS_BY_FILENAME.get(filename)
    generator = globals().get(generator_name)
    if not callable(generator):
        return None

    # Render into a temp dir so review sandboxes (writable_roots=[]) never
    # need write access to the live shared project-docs path (#1446).
    import tempfile
    import synlynk as sl

    tmp = tempfile.mkdtemp(prefix="synlynk-hand-edit-")
    orig_syn = sl._synlynk_project_docs_dir
    orig_docs = sl._docs_dir
    orig_sync = getattr(sl, "_dr_sync", None)
    try:
        sl._synlynk_project_docs_dir = lambda: tmp
        sl._docs_dir = lambda: tmp
        if orig_sync is not None:
            sl._dr_sync = lambda *_a, **_k: None
        generator()
        tmp_path = os.path.join(tmp, filename)
        if os.path.exists(tmp_path):
            with open(tmp_path) as f:
                regenerated_content = f.read()
        else:
            regenerated_content = ""
    except Exception:
        regenerated_content = None
    finally:
        sl._synlynk_project_docs_dir = orig_syn
        sl._docs_dir = orig_docs
        if orig_sync is not None:
            sl._dr_sync = orig_sync
        shutil.rmtree(tmp, ignore_errors=True)

    if regenerated_content is None:
        return None
    if working_tree_content == regenerated_content:
        return None
    return (
        f"⚠ hand-edit detected in {filename}: working-tree content differs from "
        "git HEAD and fresh regeneration output"
    )

def _generate_roadmap_md() -> None:
    """Writes roadmap.md as a generated view of roadmap_arcs/roadmap_phases.
    Post-migration: writes to .synlynk/project-docs/roadmap.md and project-docs/roadmap.md.
    Pre-migration: writes to project-docs/roadmap.md."""
    from synlynk import _get_db, _is_migrated
    if not _is_migrated():
        docs_dir = _resolved_docs_dir()
        if not docs_dir or not os.path.exists(docs_dir):
            return

    conn = _get_db()
    arcs = conn.execute(
        "SELECT version, title, status, target_date, release_anchor, arc_uid, notes "
        "FROM roadmap_arcs ORDER BY id ASC"
    ).fetchall()
    phases_by_arc = {}
    for arc_version, phase_title, status, priority, story_id, notes in conn.execute(
        "SELECT arc_version, phase_title, status, priority, story_id, notes "
        "FROM roadmap_phases ORDER BY id ASC"
    ).fetchall():
        phases_by_arc.setdefault(arc_version, []).append((phase_title, status, priority, story_id, notes))
    conn.close()
    arcs = _rotate_project_doc("roadmap", arcs)

    lines = [
        "# Roadmap (generated - source of truth is state.db)\n",
        "# Edit via: synlynk roadmap add | Do NOT hand-edit this file\n\n",
    ]
    for version, title, status, target_date, release_anchor, arc_uid, notes in arcs:
        date_str = f" (target: {target_date})" if target_date else ""
        identity = []
        if release_anchor:
            identity.append(f"release: {release_anchor}")
        if arc_uid:
            identity.append(f"uid: {arc_uid}")
        identity_str = f" ({'; '.join(identity)})" if identity else ""
        lines.append(
            f"## {version} — {title or version} [{status}]{date_str}{identity_str}\n\n"
        )
        if notes:
            lines.append(f"{notes}\n\n")
        for phase_title, p_status, priority, story_id, p_notes in phases_by_arc.get(version, []):
            check = "x" if p_status == "done" else ("-" if p_status == "deferred" else " ")
            prio = f" ({priority})" if priority else ""
            story = f" <!-- story:{story_id} -->" if story_id else ""
            lines.append(f"- [{check}] {phase_title}{prio}{story}\n")
            if p_notes:
                lines.append(f"  {p_notes}\n")
        lines.append("\n")

    _write_generated_project_doc("roadmap.md", "".join(lines))


def _try_sync_arc_by_version(version: str) -> None:
    """Best-effort GitHub Milestone sync. Never raises."""
    from synlynk import _get_db
    from synlynk.gh_sync import sync_arc
    from synlynk.github_repo import resolve_owner_repo

    conn = None
    try:
        owner, repo = resolve_owner_repo()
        conn = _get_db()
        row = conn.execute(
            "SELECT arc_uid FROM roadmap_arcs WHERE version=?", (version,)
        ).fetchone()
        if row:
            sync_arc(conn, arc_uid=row[0], owner=owner, repo=repo)
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()


def _try_sync_story(story_id: str) -> None:
    """Best-effort GitHub Issue sync for a single story. Never raises."""
    from synlynk import _get_db
    from synlynk.gh_sync import sync_story
    from synlynk.github_repo import resolve_owner_repo

    conn = None
    try:
        owner, repo = resolve_owner_repo()
        conn = _get_db()
        from synlynk.gh_sync import story_arc_version
        arc_ver = story_arc_version(conn, story_id)
        milestone_number = None
        if arc_ver:
            mapped = conn.execute(
                "SELECT gm.github_number FROM github_sync_map gm "
                "JOIN roadmap_arcs ra ON ra.arc_uid = gm.entity_id "
                "WHERE gm.entity_type='roadmap_arc' AND ra.version=?",
                (arc_ver,),
            ).fetchone()
            milestone_number = mapped[0] if mapped else None
        sync_story(
            conn,
            story_id=story_id,
            owner=owner,
            repo=repo,
            milestone_number=milestone_number,
        )
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()

def _generate_costs_md() -> None:
    """Writes costs.md as a generated view of cost_entries.
    Post-migration: writes to .synlynk/project-docs/costs.md.
    Pre-migration: writes to project-docs/costs.md."""
    from synlynk import _get_db, _is_migrated, load_config
    if not _is_migrated():
        docs_dir = _resolved_docs_dir()
        if not docs_dir or not os.path.exists(docs_dir):
            return

    conn = _get_db()
    cursor = conn.execute(
        "SELECT session_date, agent, model, input_tokens, output_tokens, "
        "total_cost_usd, cost_source, story_id, notes, api_equivalent_usd, actual_usd, payment_mode FROM cost_entries_effective ORDER BY id ASC"
    )
    rows = cursor.fetchall() if hasattr(cursor, "fetchall") else []
    conn.close()
    rows = _rotate_project_doc("costs", rows)

    lines = [
        "# Costs (generated - source of truth is state.db)\n",
        "# Edit via: synlynk cost log | Do NOT hand-edit this file\n\n",
        "| Date | Agent | Model | Tokens In | Tokens Out | Cost | Source | Story | Notes |\n",
        "|---|---|---|---|---|---|---|---|---|\n",
    ]

    def _markdown_cell(value) -> str:
        """Keep free-text values from changing the generated table shape."""
        if value is None:
            return ""
        return str(value).replace("\r", " ").replace("\n", " ").replace("|", r"\|")

    for session_date, agent, model, input_tokens, output_tokens, total_cost_usd, cost_source, story_id, notes, api_equivalent_usd, actual_usd, payment_mode in rows:
        if payment_mode == 'subscription' and actual_usd is not None:
            api_eq = api_equivalent_usd if api_equivalent_usd is not None else 0.0
            cost_str = f"${actual_usd:.4f} [sub] (API: ${api_eq:.4f})"
        else:
            cost_str = f"${total_cost_usd:.4f}" if total_cost_usd is not None else "-"
        lines.append(
            f"| {_markdown_cell(session_date)} | {_markdown_cell(agent)} | "
            f"{_markdown_cell(model) or '-'} | {input_tokens} | {output_tokens} | "
            f"{cost_str} | {_markdown_cell(cost_source)} | {_markdown_cell(story_id) or '-'} | "
            f"{_markdown_cell(notes)} |\n"
        )
        
    config = load_config()
    billing = config.get("harness_billing", {})
    conn2 = _get_db()
    c2 = conn2.execute("SELECT agent, SUM(actual_usd), SUM(api_equivalent_usd) FROM cost_entries_effective WHERE payment_mode='subscription' GROUP BY agent")
    sub_data = {r[0]: {"actual": r[1] or 0.0, "api": r[2] or 0.0} for r in c2.fetchall()} if hasattr(c2, "fetchall") else {}
    conn2.close()

    sub_agents = [
        (agent, settings)
        for agent, settings in billing.items()
        if isinstance(settings, dict) and settings.get("payment_mode") == "subscription"
    ]
    if sub_agents or sub_data:
        lines.append("\n## Subscription Amortization & Dual-Ledger Summary\n\n")
        total_fee = 0.0
        total_api = 0.0
        total_actual = 0.0
        
        lines.append("| Harness | Base Fee | Actual Amortized Spend | API Equivalent Value | Net Savings |\n")
        lines.append("|---|---|---|---|---|\n")
        
        for agent, settings in billing.items():
            if isinstance(settings, dict) and settings.get("payment_mode") == "subscription":
                fee = settings.get("monthly_base_fee_usd", settings.get("subscription_fee_usd", 0.0))
                actual = sub_data.get(agent, {}).get("actual", 0.0)
                api = sub_data.get(agent, {}).get("api", 0.0)
                savings = api - actual
                total_fee += fee
                total_actual += actual
                total_api += api
                lines.append(f"| {agent} | ${fee:.2f} | ${actual:.4f} | ${api:.4f} | ${savings:.4f} |\n")
                
        total_savings = total_api - total_actual
        lines.append(f"| **Total** | **${total_fee:.2f}** | **${total_actual:.4f}** | **${total_api:.4f}** | **${total_savings:.4f}** |\n")

    _write_generated_project_doc("costs.md", "".join(lines))

def _write_memory_md() -> None:
    """Regenerate memory.md from memory_entries table.
    Post-migration: writes to .synlynk/project-docs/memory.md and project-docs/memory.md.
    Pre-migration: writes to project-docs/memory.md."""
    from synlynk import _get_db, _is_migrated

    if not _is_migrated():
        docs_dir = _resolved_docs_dir()
        if not docs_dir or not os.path.exists(docs_dir):
            return

    conn = _get_db()
    rows = conn.execute("SELECT section, body FROM memory_entries ORDER BY id").fetchall()
    conn.close()
    rows = _rotate_project_doc("memory", rows)
    lines = [
        "# synlynk Memory (generated - source of truth is state.db)\n",
        "# Edit via: synlynk memory add | Do NOT hand-edit this file\n\n",
    ]
    for section, body in rows:
        lines.append(f"## {section}\n\n{body}\n\n")
    _write_generated_project_doc("memory.md", "".join(lines))

def cmd_memory_add(section: str, body: str, author: str = None) -> None:
    """Add or update a memory entry. Always writes through to the flat file;
    DR sync only fires once this repo is migrated."""
    from synlynk import _dr_sync, _get_db, _is_migrated
    conn = _get_db()
    existing = conn.execute(
        "SELECT id FROM memory_entries WHERE section=?", (section,)
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE memory_entries SET body=?, author=?, updated_at=datetime('now') WHERE section=?",
            (body, author, section)
        )
    else:
        conn.execute(
            "INSERT INTO memory_entries (section, body, author) VALUES (?,?,?)",
            (section, body, author)
        )
    conn.commit()
    conn.close()
    _write_memory_md()
    if _is_migrated():
        _dr_sync("memory.md")

def _write_devlog_file(author: str) -> None:
    """Regenerate devlogs/<author>.md from devlog_entries.
    Post-migration: writes to .synlynk/project-docs/devlogs/.
    Pre-migration: writes to project-docs/devlogs/."""
    from synlynk import _docs_dir, _get_db, _is_migrated, _synlynk_project_docs_dir
    conn = _get_db()
    rows = conn.execute(
        "SELECT entry_date, session_title, body FROM devlog_entries "
        "WHERE author=? ORDER BY entry_date ASC",
        (author,)
    ).fetchall()
    conn.close()
    lines = [f"# {author} Devlog\n\n"]
    for entry_date, session_title, body in rows:
        header = f"## {entry_date}"
        if session_title:
            header += f" — {session_title}"
        lines.append(f"{header}\n\n{body}\n\n")
    if _is_migrated():
        devlog_dir = os.path.join(_synlynk_project_docs_dir(), "devlogs")
    else:
        docs_dir = _docs_dir()
        if not os.path.exists(docs_dir):
            return
        devlog_dir = os.path.join(docs_dir, "devlogs")
    os.makedirs(devlog_dir, exist_ok=True)
    with open(os.path.join(devlog_dir, f"{author}.md"), "w") as f:
        f.writelines(lines)

def cmd_devlog_append(author: str, entry_date: str, body: str,
                      session_title: str = None, session_id: str = None,
                      goal_id: str = None) -> None:
    """Append a devlog entry to DB. Always writes through to the flat file;
    DR sync only fires once this repo is migrated."""
    from synlynk import _dr_sync, _get_db, _is_migrated
    from synlynk.session import _read_active_session
    if session_id is None:
        session_id = _read_active_session()
    conn = _get_db()
    conn.execute(
        "INSERT INTO devlog_entries (author, entry_date, session_title, session_id, goal_id, body) "
        "VALUES (?,?,?,?,?,?)",
        (author, entry_date, session_title, session_id, goal_id, body)
    )
    conn.commit()
    conn.close()
    _write_devlog_file(author)
    if _is_migrated():
        _dr_sync(f"devlogs/{author}.md")


def _write_decision_record_md(decision_id: str) -> str:
    """Regenerate the .md + .json sidecar for a decision from the decisions table.
    Writes to project-docs/decisions/ (git-tracked)."""
    from synlynk import DB_PATH, _docs_dir, _get_db
    from synlynk.decision_paths import normalize_decision_text

    conn = _get_db()
    row = conn.execute(
        "SELECT decision_id, topic, date, panel, status, inputs, synthesis, "
        "decision_text, signature FROM decisions WHERE decision_id=?",
        (decision_id,)
    ).fetchone()
    conn.close()
    decision_id, topic, date, panel_json, status, inputs_json, synthesis, decision_text, signature = row
    panel = json.loads(panel_json)
    inputs = json.loads(inputs_json)

    docs_dir = _docs_dir()
    decisions_dir = os.path.join(docs_dir, "decisions")
    os.makedirs(decisions_dir, exist_ok=True)

    slug = re.sub(r'[^a-z0-9]+', '-', topic.lower())[:40].strip('-')
    candidate = None
    for filename in os.listdir(decisions_dir):
        if not filename.endswith(".json"):
            continue
        path = os.path.join(decisions_dir, filename)
        try:
            with open(path) as f:
                existing_record = json.load(f)
        except (OSError, ValueError):
            continue
        if existing_record.get("decision_id") == decision_id:
            stem = filename[:-len(".json")]
            prefix = f"{date}-"
            if stem.startswith(prefix):
                candidate = stem[len(prefix):]
                break

    if candidate is None:
        candidate = slug
        suffix = 1
        while any(
            os.path.exists(os.path.join(decisions_dir, f"{date}-{candidate}{extension}"))
            for extension in (".md", ".json")
        ):
            suffix += 1
            candidate = f"{slug}-{suffix}"
    base = os.path.join(decisions_dir, f"{date}-{candidate}")

    record = {
        "decision_id": decision_id,
        "topic": topic,
        "date": date,
        "panel": panel,
        "status": status,
        "inputs": {member: normalize_decision_text(text) for member, text in inputs.items()},
        "synthesis": normalize_decision_text(synthesis),
        "decision": normalize_decision_text(decision_text),
    }
    if signature:
        record["signature"] = signature

    with open(f"{base}.json", "w") as f:
        json.dump(record, f, indent=2)

    panel_inputs_md = ""
    for member, text in record["inputs"].items():
        panel_inputs_md += f"\n### {member}\n{text}\n"

    md_content = (
        f"<!-- generated - source of truth is state.db -->\n"
        f"---\n"
        f"decision_id: {decision_id}\n"
        f"topic: \"{topic}\"\n"
        f"date: {date}\n"
        f"panel: [{', '.join(panel)}]\n"
        f"status: {status}\n"
        f"---\n\n"
        f"## Topic\n{topic}\n\n"
        f"## Panel Inputs\n{panel_inputs_md}\n"
        f"## Synthesis\n{record['synthesis']}\n\n"
        f"## Decision\n{record['decision']}\n\n"
        f"> Signatures: see {date}-{candidate}.json\n"
    )
    from synlynk.regen_guard import check_regen_write_guard
    check_regen_write_guard(f"{base}.md", md_content, source_path=DB_PATH)
    with open(f"{base}.md", "w") as f:
        f.write(md_content)
    return candidate


def cmd_decision_record(decision_id: str, topic: str, date: str, panel: list,
                         inputs: dict, synthesis: str, decision_text: str,
                         goal_id: str = None, story_id: str = None,
                         arc: str = None, phase: str = None, priority: int = None) -> str:
    """Insert a decision row into state.db, then write through to the flat file pair."""
    from synlynk import _dr_sync, _get_db, _is_migrated
    from synlynk.team import _sign_capability_rating
    from synlynk.governs_resolver import resolve_parent_goal
    from synlynk.events import emit_event

    if not goal_id:
        goal_id, _ = resolve_parent_goal(
            text_content=f"{topic}\n{synthesis}\n{decision_text}",
            story_id=story_id
        )

    record_for_signing = {
        "decision_id": decision_id, "topic": topic, "date": date, "panel": panel,
        "status": "approved", "inputs": inputs, "synthesis": synthesis,
        "decision": decision_text, "goal_id": goal_id, "story_id": story_id,
    }
    signature = _sign_capability_rating(record_for_signing)
    if not signature:
        print("  ⚠ No identity key — decision written unsigned. "
              "Run `synlynk identity init` first.")

    conn = _get_db()
    if goal_id:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO goals (goal_id, outcome, criterion, kind) VALUES (?, ?, ?, ?)",
                (goal_id, f"GOVERNS Goal: {goal_id}", "Auto-created parent goal for decisions/governs tracking", "loop")
            )
        except Exception:
            pass
    if story_id:
        try:
            s_row = conn.execute("SELECT 1 FROM stories WHERE story_id = ?", (story_id,)).fetchone()
            if not s_row:
                story_id = None
        except Exception:
            pass
    dec_cols = {row[1] for row in conn.execute("PRAGMA table_info(decisions)")}
    if "goal_id" in dec_cols and "story_id" in dec_cols:
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, "
            "synthesis, decision_text, signature, goal_id, story_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (decision_id, topic, date, json.dumps(panel), "approved", json.dumps(inputs),
             synthesis, decision_text, signature, goal_id, story_id)
        )
    elif "goal_id" in dec_cols:
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, "
            "synthesis, decision_text, signature, goal_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (decision_id, topic, date, json.dumps(panel), "approved", json.dumps(inputs),
             synthesis, decision_text, signature, goal_id)
        )
    else:
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, "
            "synthesis, decision_text, signature) VALUES (?,?,?,?,?,?,?,?,?)",
            (decision_id, topic, date, json.dumps(panel), "approved", json.dumps(inputs),
             synthesis, decision_text, signature)
        )
    if goal_id and (arc or phase):
        try:
            conn.execute(
                "UPDATE goals SET "
                "arc_version = COALESCE(?, arc_version), "
                "phase_title = COALESCE(?, phase_title), "
                "roadmap_priority = COALESCE(?, roadmap_priority), "
                "placement_status = 'placed' "
                "WHERE goal_id = ? OR id = CAST(? AS INTEGER)",
                (arc, phase, priority, goal_id, goal_id)
            )
        except Exception:
            pass
    conn.commit()
    conn.close()

    try:
        emit_event(
            "decide_recorded",
            {"decision_id": decision_id, "topic": topic, "goal_id": goal_id, "story_id": story_id},
            emitted_by="synlynk_decide",
        )
    except Exception:
        pass

    record_slug = _write_decision_record_md(decision_id)
    if _is_migrated():
        _dr_sync(f"decisions/{date}-{record_slug}.md")
        _dr_sync(f"decisions/{date}-{record_slug}.json")
    return record_slug


def cmd_decision_link_goal(decision_id: str, goal_id: str) -> None:
    """Links a decision to a goal, recording the change in the flow-control event log."""
    from contextlib import closing

    from synlynk import _get_db, flow_control

    with closing(_get_db()) as conn:
        with conn:
            # State DB connections run in autocommit mode. Validate and read the
            # previous goal inside the write lock so the audit event reflects the
            # state this update actually replaced.
            conn.execute("BEGIN IMMEDIATE")
            decision = conn.execute(
                "SELECT decision_id, goal_id FROM decisions WHERE decision_id=?", (decision_id,)
            ).fetchone()
            if not decision:
                raise ValueError(f"Decision {decision_id!r} not found.")
            goal = conn.execute("SELECT goal_id FROM goals WHERE goal_id=?", (goal_id,)).fetchone()
            if not goal:
                raise ValueError(f"Goal {goal_id!r} not found.")
            previous_goal_id = decision[1]
            conn.execute(
                "UPDATE decisions SET goal_id=? WHERE decision_id=?",
                (goal_id, decision_id),
            )
            flow_control.record_event_in(
                conn, "decision", "link_goal",
                {"decision_id": decision_id, "goal_id": goal_id, "previous_goal_id": previous_goal_id},
            )


def _import_todo_to_stories(docs_dir: str = None, conn=None) -> int:
    """Reads checkbox lines from todo.md and inserts missing story rows."""
    from synlynk import _docs_dir, _get_db
    import hashlib as _hashlib

    if docs_dir is None:
        docs_dir = _docs_dir()
    todo_path = os.path.join(docs_dir, "todo.md")
    if not os.path.exists(todo_path):
        return 0

    owns_conn = conn is None
    if conn is None:
        conn = _get_db()

    def _fetchall(cursor):
        fetchall = getattr(cursor, "fetchall", None)
        if callable(fetchall):
            return fetchall()
        return []

    def _fetchone(cursor):
        fetchone = getattr(cursor, "fetchone", None)
        if callable(fetchone):
            return fetchone()
        return None

    existing_ids = {row[0] for row in _fetchall(conn.execute("SELECT story_id FROM stories"))}
    checkbox_status = {
        " ": "open",
        "x": "done",
        "-": "deferred",
        "~": "superseded",
        ">": "absorbed",
    }

    imported = 0
    with open(todo_path) as f:
        for line in f:
            checkbox_match = re.match(r"\s*-\s*\[(?P<mark>[ x\-~>])\]\s*(?P<body>.+?)\s*$", line)
            if not checkbox_match:
                continue
            mark = checkbox_match.group("mark")
            status = checkbox_status.get(mark)
            if status is None:
                continue
            body_text = checkbox_match.group("body")
            tag_values = []
            for tag_match in re.findall(r"\[([^\]]+)\]", body_text):
                tag_values.extend(
                    tag.strip() for tag in tag_match.split(",") if tag.strip()
                )
            tag_values = _normalize_stack_tags(tag_values)
            id_match = re.search(r'<!--\s*id:\s*([^>\s]+)\s*-->', line)
            if id_match and id_match.group(1) in existing_ids:
                if tag_values:
                    conn.execute(
                        "UPDATE stories SET org_domain_tags=? WHERE story_id=?",
                        (json.dumps(tag_values), id_match.group(1)),
                    )
                continue

            title_match = re.match(
                r"(?P<title>.+?)(?:\s*\[.*?\])?(?:\s*<!--.*-->)?\s*$",
                checkbox_match.group("body"),
            )
            if not title_match:
                continue
            title = title_match.group("title").strip()
            story_id = (
                id_match.group(1)
                if id_match is not None
                else "story-" + _hashlib.md5(title.encode()).hexdigest()[:8]
            )
            if story_id in existing_ids:
                continue
            try:
                if _fetchone(conn.execute("SELECT 1 FROM stories WHERE title=?", (title,))):
                    continue
                conn.execute(
                    "INSERT INTO stories (story_id, title, status, org_domain_tags) "
                    "VALUES (?, ?, ?, ?)",
                    (story_id, title, status, json.dumps(tag_values)),
                )
                try:
                    from synlynk.governs_engine import associate_story
                    associate_story(conn, story_id, title=title, emit=False)
                except sqlite3.OperationalError:
                    pass
                imported += 1
                existing_ids.add(story_id)
            except sqlite3.IntegrityError:
                pass
            except Exception as e:
                print(f"  ⚠ todo.md story import skipped ({story_id}): {e}")

    if owns_conn:
        conn.commit()
        conn.close()
    return imported

def cmd_story_create(title: str, engg_domain: str = None,
                     org_domain: str = None, phase: str = "build",
                     org_domain_tags: list = None,
                     estimated_tokens: int = None,
                     stack_tags: list = None,
                     discipline: str = None,
                     role: str = None,
                     stage: str = None,
                     story_id: str = None,
                     db_path: str = None,
                     allow_terminal: bool = False) -> str:
    """Creates a story record in state.db. Returns the generated story_id."""
    from synlynk import _GREEN, _RESET, _generate_todo_md, _get_db, load_config
    import hashlib as _hashlib
    import json as _json
    if story_id is None:
        story_id = "story-" + _hashlib.md5(
            f"{title}{time.time()}".encode()
        ).hexdigest()[:8]
    config = load_config()
    industry = config.get("industry", "unknown")
    tags_json = _json.dumps(org_domain_tags or [])
    stack_tags_json = _json.dumps(_detect_stack_tags() if stack_tags is None else _normalize_stack_tags(stack_tags))
    discipline, org_domain, role, stage = _normalize_capability_tags(
        engg_domain,
        org_domain,
        discipline=discipline,
        role=role,
        stage=stage,
    )[0:4]
    if engg_domain is None:
        engg_domain = discipline
    conn = _get_db(db_path=db_path) if db_path else _get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, discipline, org_domain, role, stage, "
        "org_domain_tags, stack_tags, industry, phase, estimated_tokens) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (story_id, title, engg_domain, discipline, org_domain, role, stage,
         tags_json, stack_tags_json, industry, phase, estimated_tokens)
    )
    from synlynk.governs_engine import associate_story
    associate_story(conn, story_id, title=title, emit=False, allow_terminal=allow_terminal)
    conn.commit()
    conn.close()
    # Batch the generated projection on demand with `synlynk story sync`.
    if os.environ.get("SYNLYNK_DEFER_TODO_MD") == "0":
        _generate_todo_md()
    print(
        f"  {_GREEN}✓{_RESET} Story created: {story_id}  "
        f"[{_taxonomy_label('sfia', engg_domain)} · {_taxonomy_label('apqc', org_domain)} · {_taxonomy_label('naics', industry)}]"
    )
    return story_id

def _validate_release_anchor(anchor):
    if anchor is not None:
        import re
        if not re.fullmatch(r"v?(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", anchor):
            raise ValueError("release anchor must be a stable semantic version such as v1.2.3")


def cmd_roadmap_add(
    version: str,
    title: str = None,
    status: str = None,
    target_date: str = None,
    notes: str = None,
    phase_title: str = None,
    priority: str = None,
    story_id: str = None,
    goal_id: str = None,
    release_anchor: str = None,
    role: str = "pm",
) -> None:
    """Add or update a roadmap arc, or a phase within an existing arc.

    If phase_title is None: create/update the arc row identified by `version`.
    If phase_title is set: add a phase to the arc `version` (which must already exist).

    goal_id: link the arc to an existing (or to-be-created) goal_id instead of letting
    the roadmap_arcs view's INSTEAD OF INSERT trigger fabricate a synthetic
    'arc-goal-<hex>' shadow goal. On an existing arc, places goal_id without
    unplacing peer goals already sharing the same arc_version. See gh:#5373.
    """
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.policy import check_authority

    authority = check_authority("roadmap_edit", role=role, repo_path=os.getcwd())
    if not authority.allowed:
        raise RuntimeError(f"Roadmap edit refused: role {role!r} is not authorized per policy.json.")

    _validate_release_anchor(release_anchor)
    if release_anchor is not None and phase_title is not None:
        raise ValueError("release anchor applies to an arc, not a phase")

    conn = _get_db()
    try:
        arc_row = conn.execute(
            "SELECT version FROM roadmap_arcs WHERE version=?", (version,)
        ).fetchone()

        if phase_title is None:
            if arc_row:
                if status is not None:
                    conn.execute("UPDATE roadmap_arcs SET status=? WHERE version=?", (status, version))
                if goal_id:
                    current_goal = conn.execute(
                        "SELECT goal_id FROM roadmap_arcs WHERE version=?", (version,)
                    ).fetchone()
                    if current_goal and current_goal[0] != goal_id:
                        conn.execute(
                            "INSERT OR IGNORE INTO goals (goal_id, outcome, criterion, kind) VALUES (?, ?, ?, ?)",
                            (goal_id, title or version, "Outcome for " + version, "feature"),
                        )
                        conn.execute(
                            "UPDATE goals SET arc_version=?, placement_status='placed' WHERE goal_id=?",
                            (version, goal_id),
                        )
                if release_anchor is not None:
                    conn.execute("UPDATE goals SET arc_release_anchor=? WHERE arc_version=? AND placement_status='placed'", (release_anchor, version))
            else:
                conn.execute(
                    "INSERT INTO roadmap_arcs "
                    "(version, title, status, target_date, release_anchor, notes, goal_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (version, title, status or "planned", target_date, release_anchor, notes, goal_id),
                )
        else:
            if not arc_row:
                raise ValueError(f"no roadmap arc with version={version!r}; create it first")
            if goal_id:
                goal_row = conn.execute(
                    "SELECT 1 FROM goals WHERE goal_id=?", (goal_id,)
                ).fetchone()
                if not goal_row:
                    raise ValueError(f"No goal found with goal_id={goal_id!r}")
            conn.execute(
                "INSERT INTO roadmap_phases (arc_version, phase_title, status, priority, story_id, notes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (version, phase_title, status or "planned", priority, story_id, notes),
            )
            if goal_id:
                conn.execute(
                    "UPDATE goals SET arc_version=?, phase_title=?, placement_status='placed' "
                    "WHERE goal_id=?",
                    (version, phase_title, goal_id),
                )
        conn.commit()
    finally:
        conn.close()

    _generate_roadmap_md()
    try:
        _try_sync_arc_by_version(version)
    except Exception:
        pass
    label = phase_title if phase_title else (title or version)
    print(f"  {_GREEN}✓{_RESET} Roadmap updated — {version}: {label}")

def cmd_roadmap_update(
    phase_id: int | None = None,
    arc: str | None = None,
    phase_title: str | None = None,
    target_arc: str | None = None,
    title: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    story_id: str | None = None,
    notes: str | None = None,
    release_anchor: str | None = None,
    role: str = "pm",
) -> None:
    """Update or reassign an existing roadmap phase.

    Identifies phase by phase_id (if provided) or (arc, phase_title).
    Validates authority, validates foreign keys, updates fields transactionally,
    and regenerates roadmap projections.
    """
    import os
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.policy import check_authority

    authority = check_authority("roadmap_edit", role=role, repo_path=os.getcwd())
    if not authority.allowed:
        raise RuntimeError(f"Roadmap edit refused: role {role!r} is not authorized per policy.json.")

    _validate_release_anchor(release_anchor)
    if release_anchor is not None and (phase_id is not None or phase_title is not None or any(value is not None for value in (target_arc, title, status, priority, story_id, notes))):
        raise ValueError("release anchor update cannot be combined with phase or other updates")

    updating_arc_anchor = (
        phase_id is None
        and bool(arc)
        and phase_title is None
        and release_anchor is not None
    )
    if not updating_arc_anchor and phase_id is None and (not arc or not phase_title):
        raise ValueError("Must specify either --phase-id or both --arc and --phase-title")

    allowed_statuses = {"planned", "in_progress", "done", "deferred", "superseded"}
    if status is not None and status not in allowed_statuses:
        raise ValueError(f"Invalid phase status: {status!r}. Allowed: {sorted(allowed_statuses)}")

    conn = _get_db()
    if updating_arc_anchor:
        try:
            arc_row = conn.execute(
                "SELECT version FROM roadmap_arcs WHERE version=?", (arc,)
            ).fetchone()
            if not arc_row:
                raise ValueError(f"No roadmap arc found matching arc={arc!r}")
            conn.execute(
                "UPDATE goals SET arc_release_anchor=? WHERE arc_version=? AND placement_status='placed'",
                (release_anchor, arc),
            )
            conn.commit()
        finally:
            conn.close()

        _generate_roadmap_md()
        try:
            _try_sync_arc_by_version(arc)
        except Exception:
            pass
        print(
            f"  {_GREEN}✓{_RESET} Roadmap arc updated — {arc}: "
            f"release anchor {release_anchor}"
        )
        return

    try:
        if phase_id is not None:
            row = conn.execute(
                "SELECT id, arc_version, phase_title, status, priority, story_id, notes FROM roadmap_phases WHERE id=?",
                (phase_id,),
            ).fetchone()
        else:
            rows = conn.execute(
                "SELECT id, arc_version, phase_title, status, priority, story_id, notes FROM roadmap_phases WHERE arc_version=? AND phase_title=?",
                (arc, phase_title),
            ).fetchall()
            if len(rows) > 1:
                raise ValueError(f"Multiple phases match arc={arc!r} and phase_title={phase_title!r}; specify --phase-id instead")
            row = rows[0] if rows else None

        if not row:
            raise ValueError(f"No roadmap phase found matching identifier (phase_id={phase_id}, arc={arc}, phase_title={phase_title})")

        new_arc = row[1]
        if target_arc is not None:
            arc_check = conn.execute(
                "SELECT 1 FROM roadmap_arcs WHERE version=?", (target_arc,)
            ).fetchone()
            if not arc_check:
                raise ValueError(f"Target arc version {target_arc!r} does not exist in roadmap_arcs")
            new_arc = target_arc

        new_story_id = row[5]
        if story_id is not None:
            story_check = conn.execute(
                "SELECT 1 FROM stories WHERE story_id=?", (story_id,)
            ).fetchone()
            if not story_check:
                raise ValueError(f"Story id {story_id!r} does not exist in stories table")
            new_story_id = story_id

        new_title = title if title is not None else row[2]
        new_status = status if status is not None else row[3]
        new_priority = priority if priority is not None else row[4]
        new_notes = notes if notes is not None else row[6]

        conn.execute(
            "UPDATE roadmap_phases SET arc_version=?, phase_title=?, status=?, priority=?, story_id=?, notes=? WHERE id=?",
            (new_arc, new_title, new_status, new_priority, new_story_id, new_notes, row[0]),
        )
        conn.commit()
    finally:
        conn.close()

    _generate_roadmap_md()
    try:
        _try_sync_arc_by_version(new_arc)
    except Exception:
        pass
    print(f"  {_GREEN}✓{_RESET} Roadmap phase updated — ID {row[0]} ({new_arc}): {new_title}")


def cmd_roadmap_drop(
    arc: str, reason: str, dry_run: bool = False, role: str = "pm"
) -> int:
    """Unplace an arc's goals and record the drop atomically."""
    from contextlib import closing

    from synlynk import _get_db, flow_control
    from synlynk.companion import is_companion_enabled
    from synlynk.policy import check_authority

    if is_companion_enabled():
        raise RuntimeError("Roadmap drop refused in Companion mode.")
    authority = check_authority("roadmap_edit", role=role, repo_path=os.getcwd())
    if not authority.allowed:
        raise RuntimeError(f"Roadmap edit refused: role {role!r} is not authorized per policy.json.")
    if not reason.strip():
        raise ValueError("Roadmap drop requires a reason.")

    with closing(_get_db()) as conn:
        goals = conn.execute(
            "SELECT goal_id, outcome, status FROM goals "
            "WHERE arc_version=? AND placement_status='placed' ORDER BY goal_id",
            (arc,),
        ).fetchall()
        if not goals:
            raise ValueError(f"No placed goals for roadmap arc {arc!r} (unknown or already dropped).")

        goal_ids = [goal[0] for goal in goals]
        placeholders = ", ".join("?" for _ in goal_ids)
        live_stories = conn.execute(
            "SELECT s.story_id FROM stories s JOIN goals g ON g.goal_id=s.goal_id "
            f"WHERE g.goal_id IN ({placeholders}) AND g.status='active' "
            "AND s.status='in_progress' ORDER BY s.story_id",
            goal_ids,
        ).fetchall()
        if live_stories:
            story_ids = ", ".join(story[0] for story in live_stories)
            raise ValueError(f"Cannot drop roadmap arc {arc!r}: in-progress stories: {story_ids}")

        for goal_id, outcome, status in goals:
            print(f"  {goal_id}: {outcome} ({status})")
        if dry_run:
            return 0

        with conn:
            # State DB connections run in autocommit mode.
            conn.execute("BEGIN IMMEDIATE")
            updated = conn.execute(
                "UPDATE goals SET placement_status='unplaced', placement_reason=? "
                f"WHERE goal_id IN ({placeholders}) AND arc_version=? AND placement_status='placed'",
                (reason, *goal_ids, arc),
            )
            if updated.rowcount != len(goal_ids):
                raise ValueError(f"Roadmap arc {arc!r} changed during drop.")
            flow_control.record_event_in(
                conn, "roadmap", "drop",
                {"arc": arc, "goals": goal_ids, "reason": reason, "role": role},
            )

    _generate_roadmap_md()
    try:
        _try_sync_arc_by_version(arc)
    except Exception:
        pass
    return 0


def cmd_roadmap_check() -> int:
    """Report decision, goal, and roadmap-arc drift without changing state."""
    from synlynk import _get_db
    from synlynk.roadmap_drift import classify_roadmap_drift, find_roadmap_drift

    conn = _get_db()
    try:
        findings = find_roadmap_drift(conn)
    finally:
        conn.close()

    status, detail = classify_roadmap_drift(findings)
    if status == "pass":
        print(f"  ✓ {detail}")
        return 0

    print(f"  ⚠ roadmap drift detected ({len(findings)} finding(s)):")
    for finding in findings:
        print(f"    - [{finding['kind']}] {finding['detail']}")
    return 1


def cmd_story_list() -> None:
    """Prints all stories in state.db."""
    from synlynk import _get_db
    conn = _get_db()
    rows = conn.execute(
        "SELECT story_id, title, engg_domain, org_domain, industry, phase, "
        "estimated_tokens, actual_tokens, created_at "
        "FROM stories ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    if not rows:
        print("  No stories yet. Use: synlynk story create --title '...'")
        return
    print(f"\n  {'ID':<14} {'Title':<28} {'Engg':<12} {'EST TOK':>9} {'ACTUAL':>9}")
    print("  " + "-" * 80)
    for r in rows:
        est = f"{r[6]:,}" if r[6] is not None else "—"
        actual = f"{r[7]:,}" if r[7] is not None else "—"
        print(f"  {r[0]:<14} {(r[1] or '')[:27]:<28} {r[2]:<12} {est:>9} {actual:>9}")

def cmd_story_ready(story_id, all_stories: bool = False) -> None:
    """Marks one story (or every draft story, with all_stories=True) as ready
    for scheduling. Only 'ready' stories are candidates for synlynk schedule.

    Also records the story's current GOVERNS goal-link status at the plan
    approval checkpoint.
    """
    from synlynk import _GREEN, _RESET, _get_db
    conn = _get_db()
    if all_stories:
        ready_ids = [
            row[0]
            for row in conn.execute(
                "SELECT story_id FROM stories WHERE readiness='draft'"
            ).fetchall()
        ]
        cur = conn.execute("UPDATE stories SET readiness='ready' WHERE readiness='draft'")
        phase_cur = conn.execute(
            "UPDATE roadmap_phases SET status='in_progress' "
            "WHERE story_id IN (SELECT story_id FROM stories WHERE readiness='ready') "
            "AND status='planned'"
        )
        conn.commit()
        for sid in ready_ids:
            _record_goal_link_status(conn, sid)
        conn.close()
        if phase_cur.rowcount:
            _generate_roadmap_md()
        print(f"  {_GREEN}✓{_RESET} Marked {cur.rowcount} draft stories ready")
        return
    if not story_id:
        conn.close()
        print("  Error: story_id required unless --all is given")
        return
    conn.execute("UPDATE stories SET readiness='ready' WHERE story_id=?", (story_id,))
    phase_cur = conn.execute(
        "UPDATE roadmap_phases SET status='in_progress' WHERE story_id=? AND status='planned'",
        (story_id,),
    )
    has_phase = phase_cur.rowcount > 0 or bool(
        conn.execute("SELECT 1 FROM goals WHERE story_id=?", (story_id,)).fetchone()
    )
    conn.commit()
    _record_goal_link_status(conn, story_id)
    conn.close()
    if has_phase:
        _generate_roadmap_md()
    print(f"  {_GREEN}✓{_RESET} Story {story_id} marked ready")


def _record_goal_link_status(conn, story_id: str) -> None:
    """Records the story's current primary goal-link status."""
    story = conn.execute(
        "SELECT goal_id FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()
    if not story:
        return

    primary_goal_id = story[0]
    secondary = conn.execute(
        "SELECT goal_id FROM goal_contributions WHERE story_id=? AND goal_id != 'none'", (story_id,)
    ).fetchall()
    if primary_goal_id:
        conn.execute(
            "INSERT OR IGNORE INTO goal_contributions "
            "(goal_id, story_id, link_status) VALUES (?, ?, 'linked')",
            (primary_goal_id, story_id),
        )
        conn.commit()
        return
    if secondary:
        return

    # The historical schema has a foreign-key reference, while the GOVERNS
    # checkpoint intentionally uses the literal 'none' sentinel.  Connections
    # opened by current synlynk enable FK enforcement, so briefly disable it
    # for this deliberate audit row and restore the connection setting after.
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute(
            "INSERT INTO goal_contributions "
            "(goal_id, story_id, link_status, skip_reason) "
            "VALUES ('none', ?, 'skipped', ?) "
            "ON CONFLICT(goal_id, story_id) DO UPDATE SET "
            "link_status='skipped', skip_reason=excluded.skip_reason",
            (story_id, "no active goal specified at plan-approval time"),
        )
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def cmd_story_draft(story_id: str) -> None:
    """Reverts a story to draft, excluding it from scheduling until re-readied."""
    from synlynk import _GREEN, _RESET, _get_db
    conn = _get_db()
    conn.execute("UPDATE stories SET readiness='draft' WHERE story_id=?", (story_id,))
    conn.commit()
    conn.close()
    print(f"  {_GREEN}✓{_RESET} Story {story_id} reverted to draft")

def cmd_story_done(story_id: str, conn=None) -> None:
    """Marks a story done, releases any active task_lease, and emits a story_done event."""
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.events import emit_event
    from synlynk.session import _remove_active_claim
    owns_conn = False
    if conn is None:
        conn = _get_db()
        owns_conn = True
    story = conn.execute(
        "SELECT story_id, goal_id FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()
    if not story:
        if owns_conn:
            conn.close()
        print(f"  Story '{story_id}' not found.")
        return
    conn.execute(
        "UPDATE stories SET status='done', readiness='done' WHERE story_id=?",
        (story_id,),
    )
    conn.execute(
        "UPDATE task_leases SET status='released' WHERE story_id=? AND status='active'",
        (story_id,),
    )
    phase_result = conn.execute(
        "UPDATE roadmap_phases SET status='done' WHERE story_id=? AND status != 'done'",
        (story_id,),
    )
    has_phase = phase_result.rowcount > 0 or bool(
        conn.execute("SELECT 1 FROM goals WHERE story_id=?", (story_id,)).fetchone()
    )
    conn.commit()
    try:
        _remove_active_claim(story_id)
    except OSError:
        pass
    goal_ids = []
    if story[1]:
        goal_ids.append(story[1])
    secondary = conn.execute(
        "SELECT goal_id FROM goal_contributions WHERE story_id=?", (story_id,)
    ).fetchall()
    if owns_conn:
        conn.close()
    goal_ids.extend(g[0] for g in secondary if g[0] not in goal_ids)
    if has_phase:
        _generate_roadmap_md()
    try:
        _try_sync_story(story_id)
    except Exception:
        pass
    emit_event(
        "story_done",
        {"story_id": story_id, "goal_ids": goal_ids},
        emitted_by="cmd_story_done",
    )
    print(f"  {_GREEN}✓{_RESET} Story {story_id} marked done")


def ensure_reconcile_transitions_schema(conn) -> None:
    """Ensure the durable story reconciliation transition receipt table exists."""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS story_reconcile_transitions (
            transition_key   TEXT PRIMARY KEY,
            story_id         TEXT NOT NULL,
            previous_status  TEXT NOT NULL,
            proposed_status  TEXT NOT NULL,
            classification   TEXT NOT NULL,
            reason           TEXT NOT NULL,
            job_ids_json     TEXT NOT NULL DEFAULT '[]',
            branch_refs_json TEXT NOT NULL DEFAULT '[]',
            pr_numbers_json  TEXT NOT NULL DEFAULT '[]',
            pr_ids_json      TEXT NOT NULL DEFAULT '[]',
            audit_status     TEXT NOT NULL DEFAULT 'pending',
            cycle_id         TEXT,
            created_at       TEXT NOT NULL,
            applied_at       TEXT,
            audited_at       TEXT
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_story_reconcile_transitions_audit "
        "ON story_reconcile_transitions(audit_status, story_id)"
    )


def _db_table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _is_claim_unexpired(expires_at, now_utc) -> bool:
    from synlynk.gh_verify import _parse_iso8601

    if not expires_at:
        return True
    parsed = _parse_iso8601(expires_at, naive_as="utc")
    if parsed is None:
        return True
    return parsed > now_utc


def _apply_guarded_story_transition(
    story_id: str,
    status: str,
    *,
    conn=None,
    expected_status: Optional[str] = None,
    reject_active_claim: bool = False,
    known_job_ids=None,
    known_claim_ids=None,
    transition_key: Optional[str] = None,
    transition_reason: Optional[str] = None,
    transition_evidence: Optional[dict] = None,
    sync_github: bool = False,
    outcome_out: Optional[dict] = None,
) -> int:
    """Atomically transition a story when conditional and claim guards hold."""
    from datetime import datetime, timezone
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.session import _remove_active_claim

    def _finish(code: int, outcome: str, reason: str) -> int:
        if outcome_out is not None:
            outcome_out.clear()
            outcome_out["outcome"] = outcome
            outcome_out["reason"] = reason
        return code

    owns_conn = False
    if conn is None:
        try:
            conn = _get_db()
            owns_conn = True
        except Exception as exc:
            return _finish(1, "failed", f"db_unavailable:{type(exc).__name__}")

    evidence = dict(transition_evidence or {})
    job_ids = [str(item) for item in (evidence.get("job_ids") or ())]
    branch_refs = [str(item) for item in (evidence.get("branch_refs") or ())]
    pr_numbers = [int(item) for item in (evidence.get("pr_numbers") or ())]
    pr_identifiers = [str(item) for item in (evidence.get("pr_identifiers") or ())]
    classification = str(evidence.get("classification") or "")
    cycle_id = evidence.get("cycle_id")
    reason_text = str(transition_reason or status)

    try:
        ensure_reconcile_transitions_schema(conn)
        if not conn.in_transaction:
            conn.commit()
    except Exception as exc:
        if owns_conn:
            conn.close()
        return _finish(1, "failed", f"audit_unavailable:{type(exc).__name__}")

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    known_job_set = {str(j) for j in known_job_ids} if known_job_ids is not None else None
    known_claim_set = {str(c) for c in known_claim_ids} if known_claim_ids is not None else None

    use_savepoint = bool(conn.in_transaction)
    has_phase = False
    events_written = False
    done_payload = None

    try:
        if use_savepoint:
            conn.execute("SAVEPOINT _guarded_story_tx")
        else:
            conn.execute("BEGIN IMMEDIATE")

        if transition_key:
            existing = conn.execute(
                "SELECT audit_status FROM story_reconcile_transitions WHERE transition_key=?",
                (transition_key,),
            ).fetchone()
            if existing is not None:
                if use_savepoint:
                    conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                    conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
                else:
                    conn.rollback()
                return _finish(1, "skipped", "duplicate_transition")

        story_cols = {r[1] for r in conn.execute("PRAGMA table_info(stories)").fetchall()}
        select_cols = "status, readiness, goal_id" if "goal_id" in story_cols else "status, readiness, NULL"
        story_row = conn.execute(
            f"SELECT {select_cols} FROM stories WHERE story_id=?",
            (story_id,),
        ).fetchone()
        if story_row is None:
            if use_savepoint:
                conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
            else:
                conn.rollback()
            return _finish(1, "failed", "story_not_found")

        current_status, _, primary_goal_id = story_row
        if expected_status is not None and current_status != expected_status:
            if use_savepoint:
                conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
            else:
                conn.rollback()
            return _finish(1, "skipped", "stale_snapshot")

        if reject_active_claim or known_claim_set is not None:
            if _db_table_exists(conn, "task_leases"):
                lease_rows = conn.execute(
                    "SELECT lease_id, expires_at FROM task_leases WHERE story_id=? AND status='active'",
                    (story_id,),
                ).fetchall()
                for lease_id, expires_at in lease_rows:
                    if _is_claim_unexpired(expires_at, now_utc) and (
                        reject_active_claim or (known_claim_set is not None and str(lease_id) not in known_claim_set)
                    ):
                        if use_savepoint:
                            conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                            conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
                        else:
                            conn.rollback()
                        return _finish(1, "skipped", "competing_claim")

            if _db_table_exists(conn, "attempts") and _db_table_exists(conn, "work_item_aliases"):
                attempt_rows = conn.execute(
                    "SELECT DISTINCT a.attempt_id, a.expires_at "
                    "FROM attempts a "
                    "JOIN work_item_aliases w ON w.work_item_id = a.work_item_id "
                    "WHERE w.kind='story' AND w.alias=? "
                    "AND LOWER(a.status) IN ('active', 'launching', 'running', 'parked', 'yielding', 'revoking')",
                    (story_id,),
                ).fetchall()
                for attempt_id, expires_at in attempt_rows:
                    if _is_claim_unexpired(expires_at, now_utc) and (
                        reject_active_claim or (known_claim_set is not None and str(attempt_id) not in known_claim_set)
                    ):
                        if use_savepoint:
                            conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                            conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
                        else:
                            conn.rollback()
                        return _finish(1, "skipped", "competing_claim")

        if (known_job_set is not None or reject_active_claim) and _db_table_exists(conn, "daemon_jobs"):
            from synlynk.jobs import _pid_is_alive

            job_rows = conn.execute(
                "SELECT job_id, status, pid FROM daemon_jobs WHERE story_id=?",
                (story_id,),
            ).fetchall()
            for jid, jstatus, jpid in job_rows:
                if known_job_set is not None and str(jid) not in known_job_set:
                    if use_savepoint:
                        conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                        conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
                    else:
                        conn.rollback()
                    return _finish(1, "skipped", "newer_work")
                jstat_lower = str(jstatus or "").strip().lower()
                if jstat_lower in ("queued", "pending_verification", "verifying"):
                    live_job = True
                elif jstat_lower == "running":
                    live_job = jpid is None or bool(_pid_is_alive(int(jpid)))
                else:
                    live_job = False
                if live_job:
                    if use_savepoint:
                        conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                        conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
                    else:
                        conn.rollback()
                    return _finish(1, "skipped", "newer_work")

        match_status = expected_status if expected_status is not None else current_status
        cur = conn.execute(
            "UPDATE stories SET status=?, readiness=? WHERE story_id=? AND status=?",
            (status, status, story_id, match_status),
        )
        if cur.rowcount != 1:
            if use_savepoint:
                conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
            else:
                conn.rollback()
            return _finish(1, "skipped", "stale_snapshot")

        if _db_table_exists(conn, "task_leases"):
            conn.execute(
                "UPDATE task_leases SET status='released' WHERE story_id=? AND status='active'",
                (story_id,),
            )

        if _db_table_exists(conn, "attempts") and _db_table_exists(conn, "work_item_aliases"):
            conn.execute(
                "UPDATE attempts SET status='abandoned' "
                "WHERE LOWER(status) IN ('active', 'launching') "
                "AND work_item_id IN (SELECT work_item_id FROM work_item_aliases WHERE kind='story' AND alias=?)",
                (story_id,),
            )

        goal_ids = []
        if status == "done":
            if _db_table_exists(conn, "roadmap_phases"):
                phase_result = conn.execute(
                    "UPDATE roadmap_phases SET status='done' WHERE story_id=? AND status != 'done'",
                    (story_id,),
                )
                has_phase = phase_result.rowcount > 0
            if not has_phase and _db_table_exists(conn, "goals"):
                has_phase = bool(
                    conn.execute("SELECT 1 FROM goals WHERE story_id=?", (story_id,)).fetchone()
                )
            if primary_goal_id:
                goal_ids.append(primary_goal_id)
            if _db_table_exists(conn, "goal_contributions"):
                secondary = conn.execute(
                    "SELECT goal_id FROM goal_contributions WHERE story_id=?",
                    (story_id,),
                ).fetchall()
                goal_ids.extend(g[0] for g in secondary if g[0] not in goal_ids)

        if transition_key:
            conn.execute(
                """INSERT INTO story_reconcile_transitions (
                    transition_key, story_id, previous_status, proposed_status,
                    classification, reason, job_ids_json, branch_refs_json,
                    pr_numbers_json, pr_ids_json, audit_status, cycle_id,
                    created_at, applied_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'applied_pending_audit', ?, ?, ?)""",
                (
                    transition_key,
                    story_id,
                    current_status,
                    status,
                    classification,
                    reason_text,
                    json.dumps(job_ids),
                    json.dumps(branch_refs),
                    json.dumps(pr_numbers),
                    json.dumps(pr_identifiers),
                    cycle_id,
                    now_iso,
                    now_iso,
                ),
            )

        if _db_table_exists(conn, "events"):
            event_ts = time.strftime("%Y-%m-%dT%H:%M:%S")
            if status == "done":
                done_payload = {"story_id": story_id, "goal_ids": goal_ids}
                if pr_numbers:
                    done_payload["pr_numbers"] = pr_numbers
                    done_payload["pr_number"] = pr_numbers[0]
                if transition_key:
                    done_payload["transition_key"] = transition_key
                conn.execute(
                    "INSERT INTO events (event_type, payload_json, created_at, emitted_by, parent_event_id) "
                    "VALUES (?, ?, ?, ?, NULL)",
                    ("story_done", json.dumps(done_payload), event_ts, "story_reconcile"),
                )
            reconcile_payload = {
                "story_id": story_id,
                "previous_status": current_status,
                "proposed_status": status,
                "classification": classification,
                "reason": reason_text,
                "job_ids": job_ids,
                "branch_refs": branch_refs,
                "pr_numbers": pr_numbers,
                "pr_identifiers": pr_identifiers,
                "transition_key": transition_key,
                "outcome": "applied",
            }
            conn.execute(
                "INSERT INTO events (event_type, payload_json, created_at, emitted_by, parent_event_id) "
                "VALUES (?, ?, ?, ?, NULL)",
                ("story_reconciled", json.dumps(reconcile_payload), event_ts, "story_reconcile"),
            )
            events_written = True

        if use_savepoint:
            conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
        else:
            conn.commit()
    except Exception as exc:
        try:
            if use_savepoint:
                conn.execute("ROLLBACK TO SAVEPOINT _guarded_story_tx")
                conn.execute("RELEASE SAVEPOINT _guarded_story_tx")
            else:
                conn.rollback()
        except Exception:
            pass
        return _finish(1, "failed", f"transition_error:{type(exc).__name__}")
    finally:
        if owns_conn:
            conn.close()

    try:
        _remove_active_claim(story_id)
    except OSError:
        pass
    if status == "done":
        if has_phase:
            try:
                _generate_roadmap_md()
            except Exception:
                pass
        if events_written and done_payload is not None:
            try:
                from synlynk.governs_fsm import handle_event_stage_transition

                handle_event_stage_transition("story_done", done_payload)
            except Exception:
                pass
        if sync_github:
            try:
                _try_sync_story(story_id)
            except Exception:
                pass

    print(f"  {_GREEN}✓{_RESET} Story {story_id} updated successfully")
    return _finish(0, "applied", reason_text)


def cmd_story_update(
    story_id: str,
    status: Optional[str] = None,
    stage: Optional[str] = None,
    title: Optional[str] = None,
    role: Optional[str] = None,
    phase: Optional[str] = None,
    umbrella: Optional[bool] = None,
    override: bool = False,
    harness: Optional[str] = None,
    duration_seconds: int = 2700,
    conn=None,
    *,
    expected_status: Optional[str] = None,
    reject_active_claim: bool = False,
    known_job_ids=None,
    known_claim_ids=None,
    transition_key: Optional[str] = None,
    transition_reason: Optional[str] = None,
    transition_evidence: Optional[dict] = None,
    sync_github: bool = True,
    outcome_out: Optional[dict] = None,
) -> int:
    """Updates story fields in state.db.

    When transitioning to status='in_progress', automatically acquires a task_lease
    and registers an active claim. If a conflicting active lease exists and override=False,
    refuses transition with exit code 1.
    """
    if (
        expected_status is not None
        or reject_active_claim
        or known_job_ids is not None
        or known_claim_ids is not None
        or transition_key is not None
    ) and status is not None and status != "in_progress":
        return _apply_guarded_story_transition(
            story_id,
            status,
            conn=conn,
            expected_status=expected_status,
            reject_active_claim=reject_active_claim,
            known_job_ids=known_job_ids,
            known_claim_ids=known_claim_ids,
            transition_key=transition_key,
            transition_reason=transition_reason,
            transition_evidence=transition_evidence,
            sync_github=sync_github,
            outcome_out=outcome_out,
        )

    import os
    import socket
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.jobs import acquire_task_lease
    from synlynk.context import detect_active_home_harness
    from synlynk.session import _add_active_claim, _remove_active_claim

    owns_conn = False
    if conn is None:
        try:
            conn = _get_db()
            owns_conn = True
        except Exception as e:
            import logging
            logging.getLogger("synlynk").warning(
                "Advisory warning: database unavailable for story update: %s", e
            )
            return 0

    try:
        story = conn.execute(
            "SELECT story_id, title, status, readiness FROM stories WHERE story_id=?",
            (story_id,),
        ).fetchone()
        if not story:
            print(f"  Error: Story '{story_id}' not found.")
            return 1

        if status == "in_progress":
            effective_harness = harness or detect_active_home_harness()
            session_id = f"{effective_harness}:{socket.gethostname()}:{os.getpid()}"
            result = acquire_task_lease(
                story_id,
                session_id,
                duration_seconds=duration_seconds,
                pid=os.getpid(),
                harness=effective_harness,
                override=override,
                conn=conn,
            )
            if not result.get("acquired"):
                if result["reason"] != "already_leased":
                    print(f"  Story {story_id} claim refused: {result.get('detail', result['reason'])}")
                    return 1
                print(f"\n  synlynk story update REFUSED — story={story_id} already claimed")
                print(f"  Held by harness={result.get('harness')}  leased_by={result.get('leased_by')}  expires_at={result.get('expires_at')}")
                print("  Pass --override to force-take this claim.\n")
                return 1
            try:
                _add_active_claim(result["story_id"], result["lease_id"])
            except OSError:
                pass
        elif status == "done":
            cmd_story_done(story_id, conn=conn)
        elif status in ("ready", "draft"):
            conn.execute(
                "UPDATE stories SET status=?, readiness=? WHERE story_id=?",
                (status, status, story_id),
            )
            conn.execute(
                "UPDATE task_leases SET status='released' WHERE story_id=? AND status='active'",
                (story_id,),
            )
            conn.commit()
            try:
                _remove_active_claim(story_id)
            except OSError:
                pass
        elif status is not None:
            conn.execute(
                "UPDATE stories SET status=? WHERE story_id=?",
                (status, story_id),
            )
            conn.commit()

        # Update other fields if supplied
        updates = []
        params = []
        if title is not None:
            updates.append("title=?")
            params.append(title)
        if stage is not None:
            updates.append("stage=?")
            params.append(stage)
        if role is not None:
            updates.append("role=?")
            params.append(role)
        if phase is not None:
            updates.append("phase=?")
            params.append(phase)
        if umbrella is not None:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(stories)").fetchall()}
            if "umbrella" in cols:
                updates.append("umbrella=?")
                params.append(1 if umbrella else 0)
        if updates:
            params.append(story_id)
            conn.execute(f"UPDATE stories SET {', '.join(updates)} WHERE story_id=?", params)
            conn.commit()

        print(f"  {_GREEN}✓{_RESET} Story {story_id} updated successfully")
        return 0
    finally:
        if owns_conn:
            conn.close()


def cmd_story_depend(story_id: str, depends_on_story_id: str, conn=None) -> int:
    """Record that story_id depends on depends_on_story_id."""
    from synlynk import _GREEN, _RED, _RESET, _get_db

    if story_id == depends_on_story_id:
        print(f"  {_RED}✗{_RESET} Self-dependency rejected: {story_id} cannot depend on itself.")
        return 1

    owns_conn = False
    if conn is None:
        conn = _get_db()
        owns_conn = True

    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS story_dependencies (
                story_id            TEXT NOT NULL,
                depends_on_story_id TEXT NOT NULL,
                PRIMARY KEY (story_id, depends_on_story_id)
            )"""
        )
        conn.execute(
            "INSERT OR REPLACE INTO story_dependencies (story_id, depends_on_story_id) VALUES (?, ?)",
            (story_id, depends_on_story_id),
        )
        conn.commit()
        print(f"  {_GREEN}✓{_RESET} Dependency recorded: {story_id} depends on {depends_on_story_id}")
        return 0
    finally:
        if owns_conn:
            conn.close()


def cmd_release_split_approve(goal_id: str, phase: str, role: str = "pm", repo_path: str = ".", conn=None) -> int:
    """Approve mid-phase release split for an oversized phase (pm role only)."""
    from synlynk import _GREEN, _RED, _RESET, _get_db
    from synlynk.policy import check_authority

    auth = check_authority("release_split_approve", role=role, repo_path=repo_path)
    if not auth.allowed:
        print(f"  {_RED}✗{_RESET} Authority denied: role {role!r} is not authorized to approve release splits per policy.json.")
        return 1

    owns_conn = False
    if conn is None:
        conn = _get_db()
        owns_conn = True

    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS release_split_approvals (
                goal_id     TEXT NOT NULL,
                phase       TEXT NOT NULL,
                approved_by TEXT,
                approved_at TEXT DEFAULT (datetime('now')),
                PRIMARY KEY (goal_id, phase)
            )"""
        )
        conn.execute(
            "INSERT OR REPLACE INTO release_split_approvals (goal_id, phase, approved_by, approved_at) VALUES (?, ?, ?, datetime('now'))",
            (goal_id, phase, role),
        )
        conn.commit()
        print(f"  {_GREEN}✓{_RESET} Approved release split for goal {goal_id} phase {phase} (by {role})")
        return 0
    finally:
        if owns_conn:
            conn.close()


def cmd_goal_packaging(goal_id: str, independent_phases: bool, conn=None) -> int:
    """Configure goal packaging flags (e.g. independent_phases)."""
    from synlynk import _GREEN, _RESET, _get_db

    owns_conn = False
    if conn is None:
        conn = _get_db()
        owns_conn = True

    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS goal_packaging_flags (
                goal_id            TEXT PRIMARY KEY,
                independent_phases INTEGER NOT NULL DEFAULT 0
            )"""
        )
        val = 1 if independent_phases else 0
        conn.execute(
            "INSERT INTO goal_packaging_flags (goal_id, independent_phases) VALUES (?, ?) "
            "ON CONFLICT(goal_id) DO UPDATE SET independent_phases=excluded.independent_phases",
            (goal_id, val),
        )
        conn.commit()
        status_label = "enabled" if independent_phases else "disabled"
        print(f"  {_GREEN}✓{_RESET} Independent phases {status_label} for goal {goal_id}")
        return 0
    finally:
        if owns_conn:
            conn.close()



def mark_story_done_after_merge(story_id: str, pr_number=None) -> bool:
    """Mark the story linked to a successfully merged PR as done.

    Merge callers invoke this only after GitHub confirms the merge.  Keeping
    the state transition here reuses the canonical ``cmd_story_done`` path,
    including its lifecycle event and goal linkage behavior.
    """
    if not story_id:
        return False
    from synlynk import _get_db

    conn = _get_db()
    exists = conn.execute(
        "SELECT 1 FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()
    conn.close()
    if not exists:
        return False
    cmd_story_done(story_id)
    return True


def _find_ticket(story_id: str, action: str, status: str) -> dict | None:
    """Returns the approval_tickets row matching (story_id, action, status), or None."""
    from synlynk import _get_db

    conn = _get_db()
    row = conn.execute(
        "SELECT id, story_id, action, issue_url, status, opened_at, resolved_at, consumed_at "
        "FROM approval_tickets WHERE story_id=? AND action=? AND status=? "
        "ORDER BY id DESC LIMIT 1",
        (story_id, action, status),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "story_id": row[1],
        "action": row[2],
        "issue_url": row[3],
        "status": row[4],
        "opened_at": row[5],
        "resolved_at": row[6],
        "consumed_at": row[7],
    }


def _insert_ticket(story_id: str, action: str, issue_url: str) -> None:
    """Records a newly filed approval ticket as 'open'."""
    from synlynk import _get_db

    conn = _get_db()
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, issue_url, status) "
        "VALUES (?, ?, ?, 'open')",
        (story_id, action, issue_url),
    )
    conn.commit()
    conn.close()


def _mark_ticket_consumed(ticket_id: int) -> None:
    """Marks a resolved ticket as consumed so it cannot unblock a story twice."""
    from synlynk import _get_db

    conn = _get_db()
    conn.execute(
        "UPDATE approval_tickets SET status='consumed', consumed_at=CURRENT_TIMESTAMP WHERE id=?",
        (ticket_id,),
    )
    conn.commit()
    conn.close()


def cmd_goal_create(outcome: str, criterion: str, deadline: str = None, role: str = "pm", kind: str = "feature") -> str:
    """Creates a Business Goal record in state.db. Returns the generated goal_id."""
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.policy import check_authority
    import hashlib as _hashlib

    outcome = (outcome or "").strip()
    criterion = (criterion or "").strip()
    if not criterion:
        raise ValueError("goal criterion is required")
    if criterion.casefold() == outcome.casefold():
        raise ValueError("goal criterion must differ from outcome")

    if kind not in ("feature", "loop"):
        kind = "feature"

    authority = check_authority("goal_create", role=role, repo_path=os.getcwd())
    if not authority.allowed:
        raise RuntimeError(f"Goal creation refused: role {role!r} is not authorized per policy.json.")

    goal_id = "goal-" + _hashlib.md5(
        f"{outcome}{time.time()}".encode()
    ).hexdigest()[:8]
    conn = _get_db()
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
    if "kind" in goal_cols:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, deadline, kind) VALUES (?, ?, ?, ?, ?)",
            (goal_id, outcome, criterion, deadline, kind)
        )
    else:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, deadline) VALUES (?, ?, ?, ?)",
            (goal_id, outcome, criterion, deadline)
        )
    conn.commit()
    conn.close()
    print(f"  {_GREEN}✓{_RESET} Goal created: {goal_id}  [{outcome}] (kind: {kind})")
    return goal_id

def cmd_goal_list(kind: str = None) -> None:
    """Prints all active goals in state.db."""
    from synlynk import _get_db
    conn = _get_db()
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)")}
    has_kind = "kind" in goal_cols
    query = (
        "SELECT goal_id, outcome, criterion, deadline, status, kind "
        "FROM goals WHERE status='active' ORDER BY created_at DESC"
        if has_kind
        else "SELECT goal_id, outcome, criterion, deadline, status, 'feature' as kind "
        "FROM goals WHERE status='active' ORDER BY created_at DESC"
    )
    rows = conn.execute(query).fetchall()
    conn.close()
    if kind:
        rows = [r for r in rows if (r[5] or "feature") == kind]
    if not rows:
        print("  No active goals. Use: synlynk goal create --outcome '...' --criterion '...'")
        return
    print(f"\n  {'ID':<12} {'Kind':<10} {'Outcome':<36} {'Deadline':<12}")
    print("  " + "-" * 80)
    for r in rows:
        deadline = r[3] or "ongoing"
        g_kind = r[5] or "feature"
        print(f"  {r[0]:<12} {g_kind:<10} {(r[1] or '')[:35]:<36} {deadline:<12}")


def cmd_goal_place_post_launch(goal_id, reason, role="pm") -> int:
    """Place a goal post-launch and audit the change atomically."""
    from contextlib import closing

    from synlynk import _get_db, flow_control
    from synlynk.companion import is_companion_enabled
    from synlynk.policy import check_authority

    if is_companion_enabled():
        raise RuntimeError("Goal placement refused in Companion mode.")
    authority = check_authority("roadmap_edit", role=role, repo_path=os.getcwd())
    if not authority.allowed:
        raise RuntimeError(f"Roadmap edit refused: role {role!r} is not authorized per policy.json.")
    if not reason.strip():
        raise ValueError("Goal placement requires a reason.")

    with closing(_get_db()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            goal = conn.execute(
                "SELECT placement_status FROM goals WHERE goal_id=?", (goal_id,)
            ).fetchone()
            if goal is None:
                raise ValueError(f"Unknown goal {goal_id!r}.")
            conn.execute(
                "UPDATE goals SET placement_status='post_launch', placement_reason=? WHERE goal_id=?",
                (reason, goal_id),
            )
            flow_control.record_event_in(
                conn, "roadmap", "place_post_launch",
                {"goal_id": goal_id, "reason": reason, "role": role,
                 "previous_placement_status": goal[0]},
            )
    return 0


def cmd_goal_move(goal_id: str, arc: str, reason: str, role: str = "pm") -> int:
    """Move a phase-less goal to another arc and audit the change atomically.

    Supported path for re-arcing goals that carry no phase (gh:#6303): updates
    ``arc_version`` directly instead of requiring a hand-written DB edit, and
    records a ``goal_move`` event. Goals with a phase must keep using
    ``roadmap reassign`` so phase tooling stays consistent.
    """
    import os
    from contextlib import closing

    from synlynk import _GREEN, _RESET, _get_db, flow_control
    from synlynk.companion import is_companion_enabled
    from synlynk.policy import check_authority

    if is_companion_enabled():
        raise RuntimeError("Goal move refused in Companion mode.")
    authority = check_authority("roadmap_edit", role=role, repo_path=os.getcwd())
    if not authority.allowed:
        raise RuntimeError(f"Roadmap edit refused: role {role!r} is not authorized per policy.json.")
    if not reason.strip():
        raise ValueError("Goal move requires a reason.")
    if not arc.strip():
        raise ValueError("Goal move requires a target arc.")

    with closing(_get_db()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            goal = conn.execute(
                "SELECT arc_version, phase_title, phase_id, phase_uid, placement_status "
                "FROM goals WHERE goal_id=?",
                (goal_id,),
            ).fetchone()
            if goal is None:
                raise ValueError(f"Unknown goal {goal_id!r}.")
            from_arc, phase_title, phase_id, phase_uid, placement_status = goal
            if phase_title is not None or phase_id is not None or phase_uid is not None:
                raise ValueError(
                    f"Goal {goal_id!r} has a phase; use roadmap reassign instead of goal move."
                )
            target = conn.execute(
                "SELECT 1 FROM roadmap_arcs WHERE version=?", (arc,)
            ).fetchone()
            if not target:
                raise ValueError(f"Target arc version {arc!r} does not exist in roadmap_arcs")
            conn.execute(
                "UPDATE goals SET arc_version=? WHERE goal_id=?",
                (arc, goal_id),
            )
            flow_control.record_event_in(
                conn, "roadmap", "goal_move",
                {"goal_id": goal_id, "from_arc": from_arc, "to_arc": arc,
                 "reason": reason, "role": role,
                 "previous_placement_status": placement_status},
            )
    _generate_roadmap_md()
    try:
        _try_sync_arc_by_version(arc)
    except Exception:
        pass
    print(f"  {_GREEN}✓{_RESET} Goal moved — {goal_id}: {from_arc} -> {arc}")
    return 0


def cmd_goal_update(goal_id: str, status: str = None, deadline: str = None,
                    supersede_with: str = None) -> None:
    """Update a goal and optionally move its open stories to another goal."""
    from synlynk import _GREEN, _RESET, _get_db

    valid_statuses = {"active", "done", "superseded"}
    if status is not None and status not in valid_statuses:
        raise ValueError(
            f"Invalid goal status: {status!r}; must be one of active, done, superseded"
        )
    if deadline is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline):
            raise ValueError(f"Invalid deadline {deadline!r}; expected YYYY-MM-DD")
        try:
            datetime.strptime(deadline, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError(f"Invalid deadline {deadline!r}; expected YYYY-MM-DD") from exc
    if status is None and deadline is None and supersede_with is None:
        raise ValueError("goal update requires --status, --deadline, or --supersede-with")

    conn = _get_db()
    try:
        if not conn.execute("SELECT 1 FROM goals WHERE goal_id=?", (goal_id,)).fetchone():
            raise ValueError(f"Goal '{goal_id}' not found.")
        if supersede_with is not None and not conn.execute(
            "SELECT 1 FROM goals WHERE goal_id=?", (supersede_with,)
        ).fetchone():
            raise ValueError(f"Goal '{supersede_with}' not found.")
        if supersede_with == goal_id:
            raise ValueError("--supersede-with must name a different goal")

        updates = []
        values = []
        if status is not None:
            updates.append("status=?")
            values.append(status)
        if deadline is not None:
            updates.append("deadline=?")
            values.append(deadline)
        if supersede_with is not None:
            updates.append("status=?")
            values.append("superseded")
        conn.execute(
            f"UPDATE goals SET {', '.join(updates)} WHERE goal_id=?",
            (*values, goal_id),
        )

        relinked = 0
        if supersede_with is not None:
            story_ids = {
                row[0] for row in conn.execute(
                    "SELECT story_id FROM stories WHERE goal_id=? "
                    "AND (status IS NULL OR status != 'done')",
                    (goal_id,),
                )
            }
            story_ids.update(
                row[0] for row in conn.execute(
                    "SELECT gc.story_id FROM goal_contributions gc "
                    "JOIN stories s ON s.story_id=gc.story_id "
                    "WHERE gc.goal_id=? AND gc.link_status='linked' "
                    "AND (s.status IS NULL OR s.status != 'done')",
                    (goal_id,),
                )
            )
            for story_id in story_ids:
                conn.execute(
                    "UPDATE stories SET goal_id=? WHERE story_id=? "
                    "AND goal_id=? AND (status IS NULL OR status != 'done')",
                    (supersede_with, story_id, goal_id),
                )
                if conn.execute(
                    "SELECT 1 FROM goal_contributions WHERE goal_id=? AND story_id=?",
                    (goal_id, story_id),
                ).fetchone():
                    if conn.execute(
                        "SELECT 1 FROM goal_contributions WHERE goal_id=? AND story_id=?",
                        (supersede_with, story_id),
                    ).fetchone():
                        conn.execute(
                            "DELETE FROM goal_contributions WHERE goal_id=? AND story_id=?",
                            (goal_id, story_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE goal_contributions SET goal_id=? "
                            "WHERE goal_id=? AND story_id=?",
                            (supersede_with, goal_id, story_id),
                        )
                relinked += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    changes = []
    if status is not None or supersede_with is not None:
        changes.append(f"status={'superseded' if supersede_with is not None else status}")
    if deadline is not None:
        changes.append(f"deadline={deadline}")
    if supersede_with is not None:
        changes.append(f"relinked={relinked}")
    print(f"  {_GREEN}✓{_RESET} Goal updated: {goal_id} ({', '.join(changes)})")


_VALID_SESSION_DISPOSITIONS = {
    "goal_progress", "maintenance", "exploration", "parked", "needs_attribution"
}


def cmd_session_open(title: str, goal_id: str = None) -> str:
    """Opens a new session, writes the active-session marker. Returns session_id."""
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.session import _write_active_session
    import hashlib as _hashlib
    session_id = "session-" + _hashlib.md5(
        f"{title}{time.time()}".encode()
    ).hexdigest()[:8]
    opened_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    conn = _get_db()
    conn.execute(
        "INSERT INTO sessions (session_id, title, goal_id, status, opened_at) "
        "VALUES (?, ?, ?, 'open', ?)",
        (session_id, title, goal_id, opened_at),
    )
    conn.commit()
    conn.close()
    _write_active_session(session_id)
    print(f"  {_GREEN}✓{_RESET} Session opened: {session_id}  [{title}]")
    return session_id


def cmd_session_status() -> None:
    """Prints the active session (if any), its goal, and evidence counts."""
    from synlynk import _get_db
    from synlynk.session import _read_active_session
    session_id = _read_active_session()
    if not session_id:
        print("  No active session. Run: synlynk session open --title \"...\"")
        return
    conn = _get_db()
    row = conn.execute(
        "SELECT title, goal_id, opened_at, last_checkpoint_at FROM sessions WHERE session_id=?",
        (session_id,),
    ).fetchone()
    if not row:
        conn.close()
        print(f"  Active session marker points to {session_id}, but no matching row exists.")
        return
    title, goal_id, opened_at, last_checkpoint_at = row
    job_count = conn.execute(
        "SELECT COUNT(*) FROM daemon_jobs WHERE session_id=?", (session_id,)
    ).fetchone()[0]
    devlog_count = conn.execute(
        "SELECT COUNT(*) FROM devlog_entries WHERE session_id=?", (session_id,)
    ).fetchone()[0]
    unattributed_jobs = conn.execute(
        "SELECT COUNT(*) FROM daemon_jobs WHERE session_id IS NULL"
    ).fetchone()[0]
    conn.close()
    print(f"  Session: {session_id}  [{title}]")
    print(f"  Goal: {goal_id or '(none linked)'}")
    print(f"  Opened: {opened_at}   Last checkpoint: {last_checkpoint_at or '(never)'}")
    print(f"  Jobs attributed: {job_count}   Devlog entries: {devlog_count}")
    if unattributed_jobs:
        print(f"  NUDGE: {unattributed_jobs} job(s) in daemon_jobs have no session_id — "
              f"dispatched with no session open. Run 'synlynk session open' before dispatching, "
              f"or pass --session explicitly.")


def cmd_session_checkpoint() -> None:
    """Reports jobs/costs/devlog entries since the last checkpoint. Read-only."""
    from synlynk import _get_db
    from synlynk.session import _read_active_session
    session_id = _read_active_session()
    if not session_id:
        print("  No active session to checkpoint.")
        return
    conn = _get_db()
    row = conn.execute(
        "SELECT last_checkpoint_at, opened_at FROM sessions WHERE session_id=?", (session_id,)
    ).fetchone()
    if not row:
        conn.close()
        print(f"  Active session marker points to {session_id}, but no matching row exists.")
        return
    since = row[0] or row[1]
    jobs = conn.execute(
        "SELECT job_id, agent, status FROM daemon_jobs "
        "WHERE session_id=? AND enqueued_at>?",
        (session_id, since),
    ).fetchall()
    devlogs = conn.execute(
        "SELECT id, author, entry_date FROM devlog_entries "
        "WHERE session_id=? AND recorded_at>?",
        (session_id, since),
    ).fetchall()
    orphaned_jobs = conn.execute(
        "SELECT COUNT(*) FROM daemon_jobs WHERE session_id IS NULL AND enqueued_at>?",
        (since,),
    ).fetchone()[0]
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute(
        "UPDATE sessions SET last_checkpoint_at=? WHERE session_id=?", (now, session_id)
    )
    conn.commit()
    conn.close()
    print(f"  Checkpoint for {session_id} since {since}:")
    print(f"  Jobs attributed to this session: {len(jobs)}")
    for job_id, agent, status in jobs:
        print(f"    - {job_id}  {agent}  {status}")
    print(f"  Devlog entries linked: {len(devlogs)}")
    if orphaned_jobs:
        print(f"  NUDGE: {orphaned_jobs} job(s) dispatched since {since} have no session_id — "
              f"likely dispatched with no session open.")


def cmd_session_close(disposition: str, summary: str = None) -> None:
    """Closes the active session with a disposition. Clears the active-session marker."""
    from synlynk import _GREEN, _RESET, _get_db
    from synlynk.session import _read_active_session, _clear_active_session
    if disposition not in _VALID_SESSION_DISPOSITIONS:
        raise ValueError(
            f"Invalid disposition: {disposition!r}, must be one of {sorted(_VALID_SESSION_DISPOSITIONS)}"
        )
    session_id = _read_active_session()
    if not session_id:
        print("  No active session to close.")
        return
    closed_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    conn = _get_db()
    conn.execute(
        "UPDATE sessions SET status='closed', disposition=?, closed_at=?, closing_summary=? "
        "WHERE session_id=?",
        (disposition, closed_at, summary, session_id),
    )
    conn.commit()
    conn.close()
    _clear_active_session()
    print(f"  {_GREEN}✓{_RESET} Session closed: {session_id}  [{disposition}]")

def cmd_goal_link(story_id: str, goal_id: str, secondary: bool = False) -> None:
    """Links a story to a goal. Primary (default) sets stories.goal_id;
    secondary inserts a goal_contributions row for cross-cutting traceability."""
    from synlynk import _GREEN, _RESET, _get_db
    conn = _get_db()
    story = conn.execute("SELECT story_id FROM stories WHERE story_id=?", (story_id,)).fetchone()
    goal = conn.execute("SELECT goal_id FROM goals WHERE goal_id=?", (goal_id,)).fetchone()
    if not story:
        conn.close()
        print(f"  Story '{story_id}' not found.")
        return
    if not goal:
        conn.close()
        print(f"  Goal '{goal_id}' not found.")
        return
    if secondary:
        conn.execute(
            "DELETE FROM goal_contributions WHERE story_id=? AND goal_id='none'",
            (story_id,),
        )
        conn.execute(
            "INSERT OR IGNORE INTO goal_contributions (goal_id, story_id) VALUES (?, ?)",
            (goal_id, story_id)
        )
        print(f"  {_GREEN}✓{_RESET} {story_id} linked to {goal_id} (secondary)")
    else:
        conn.execute(
            "DELETE FROM goal_contributions WHERE story_id=? AND goal_id='none'",
            (story_id,),
        )
        conn.execute("UPDATE stories SET goal_id=? WHERE story_id=?", (goal_id, story_id))
        print(f"  {_GREEN}✓{_RESET} {story_id} linked to {goal_id} (primary)")
    conn.commit()
    conn.close()

def cmd_goal_status() -> None:
    """Prints a rollup of each active goal: story completion, linked arcs, deadline."""
    from synlynk import _get_db
    conn = _get_db()
    goals = conn.execute(
        "SELECT goal_id, outcome, deadline FROM goals WHERE status='active' ORDER BY created_at DESC"
    ).fetchall()
    if not goals:
        conn.close()
        print("  No active goals.")
        return
    print()
    for goal_id, outcome, deadline in goals:
        total = conn.execute(
            "SELECT COUNT(*) FROM stories WHERE goal_id=?", (goal_id,)
        ).fetchone()[0]
        done = conn.execute(
            "SELECT COUNT(*) FROM stories WHERE goal_id=? AND status='done'", (goal_id,)
        ).fetchone()[0]
        arcs = conn.execute(
            "SELECT version FROM roadmap_arcs WHERE goal_id=?", (goal_id,)
        ).fetchall()
        deadline_s = deadline or "ongoing"
        arc_s = ", ".join(a[0] for a in arcs) if arcs else "—"
        print(f"  {goal_id}  {outcome}")
        print(f"    Stories: {done}/{total} done   Deadline: {deadline_s}   Arcs: {arc_s}\n")
    conn.close()

def cmd_score_add(story_id: str, rating: float, note: str = None,
                  rework: bool = False) -> None:
    """Add a human quality rating for a story. Inserts a new 'human' row."""
    from synlynk import _GREEN, _RESET, _get_db
    if not 0.0 <= rating <= 10.0:
        raise ValueError(f"Rating must be 0–10, got {rating}")
    conn = _get_db()
    story = conn.execute(
        "SELECT engg_domain, discipline, org_domain, role, stage, industry, phase FROM stories WHERE story_id=?",
        (story_id,)
    ).fetchone()
    if not story:
        conn.close()
        print(f"  Story '{story_id}' not found. Create it first with: synlynk story create")
        return
    engg, discipline, org, role, stage, industry, phase = story
    prev = conn.execute(
        "SELECT agent, model_version FROM capability_ratings "
        "WHERE story_id=? ORDER BY ts DESC LIMIT 1", (story_id,)
    ).fetchone()
    agent = prev[0] if prev else "unknown"
    model_version = prev[1] if prev else "unknown"
    dispatch_rework = 1 if rework else 0
    conn.execute(
        "INSERT INTO capability_ratings "
        "(story_id, agent, model_version, engg_domain, discipline, org_domain, role, stage, industry, phase, "
        " signal_source, quality, quality_auto, dispatch_rework, note) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (story_id, agent, model_version, engg, discipline, org, role, stage, industry, phase,
         "human", rating, None, dispatch_rework, note)
    )
    conn.commit()
    conn.close()
    flag = " [rework]" if rework else ""
    print(f"  {_GREEN}✓{_RESET} Score recorded: {rating}/10{flag} for {story_id}")
    if note:
        print(f"    Note: {note}")

def cmd_score_list(engg: str = None, org: str = None, industry: str = None) -> None:
    """Display capability_scores for a discipline coordinate."""
    from synlynk import _get_db
    conn = _get_db()
    where_parts, params = [], []
    if engg:
        where_parts.append("discipline=?"); params.append(engg)
    if org:
        where_parts.append("org_domain=?"); params.append(org)
    if industry:
        where_parts.append("industry=?"); params.append(industry)
    where = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
    rows = conn.execute(
        f"SELECT agent, model_version, engg_domain, org_domain, industry, phase, "
        f"weighted_score, sample_count FROM capability_scores {where} "
        f"ORDER BY weighted_score DESC",
        params
    ).fetchall()
    conn.close()
    if not rows:
        print("  No capability data yet for this coordinate.")
        return
    print(f"\n  {'Agent':<10} {'Model':<22} {'Engg':<12} {'Org':<14} "
          f"{'Industry':<12} {'Phase':<10} {'Score':>6} {'N':>4}")
    print("  " + "-" * 96)
    for r in rows:
        score_str = f"{r[6]:.2f}" if r[6] is not None else "  n/a"
        print(
            f"  {r[0]:<10} {r[1]:<22} {_taxonomy_label('sfia', r[2]):<12} "
            f"{_taxonomy_label('apqc', r[3]):<14} {_taxonomy_label('naics', r[4]):<12} "
            f"{r[5]:<10} {score_str:>6} {r[7]:>4}"
        )

def cmd_cost_log(
    agent: str,
    tokens_in: int,
    tokens_out: int,
    story_id: str = None,
    task_type: str = None,
    job_id: str = None,
    pr: int = None,
    note: str = None,
    model: str = None,
    role: str = None,
) -> None:
    """Log a manually reported cost row for native/unwrapped sessions."""
    from synlynk import (
        _GREEN,
        _RESET,
        _dr_sync,
        _get_db,
        _is_migrated,
        _insert_cost_row,
        extract_model_version,
        _generate_costs_md,
    )
    from synlynk.costs import resolve_payment_value

    if tokens_in < 0 or tokens_out < 0:
        raise ValueError("tokens-in and tokens-out must be non-negative")

    conn = _get_db()
    phase = None
    try:
        if job_id:
            row = conn.execute(
                "SELECT actual_harness, resolved_model FROM daemon_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()
            if row and row[0] and agent and row[0] != agent:
                from synlynk.jobs import CostAttributionMismatch
                raise CostAttributionMismatch(
                    f"cost_entries write for {job_id} requested agent={agent!r} but "
                    f"daemon_jobs.actual_harness={row[0]!r} -- refusing silent write"
                )
        if story_id:
            row = conn.execute(
                "SELECT discipline, phase FROM stories WHERE story_id=?",
                (story_id,),
            ).fetchone()
            if row:
                _, phase = row
    finally:
        conn.close()

    model_version = model or extract_model_version("", agent=agent)
    payment_value = resolve_payment_value(agent, tokens_in, tokens_out, model=model_version)
    est_cost = payment_value.api_equivalent_usd
    ts = time.strftime("%Y-%m-%d %H:%M")
    role_val = str(role).strip() if role else None
    if role_val:
        role_val = _validate_enum_value("role", role_val, _ROLES)

    _insert_cost_row(
        session_date=ts,
        agent=agent,
        model=model_version,
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cache_read_tokens=0,
        cost_source="estimated_manual",
        estimate_basis="cli_manual_entry",
        total_cost_usd=est_cost,
        notes=note,
        story_id=story_id,
        type_id=task_type,
        api_equivalent_usd=payment_value.api_equivalent_usd,
        actual_usd=payment_value.actual_usd,
        payment_mode=payment_value.mode,
        job_id=job_id,
        pr_number=pr,
        agent_role=role_val,
    )
    _generate_costs_md()
    if _is_migrated():
        _dr_sync("costs.md")
    label = f"story {story_id}" if story_id else f"phase={phase or 'dream/plan'} (no story)"
    print(
        f"  {_GREEN}✓{_RESET} Manual cost entry logged for {agent} — {label}: "
        f"{tokens_in:,} in / {tokens_out:,} out, est ${est_cost:.4f}"
    )

def cmd_remediation_log(
    agent: str,
    target_file: str,
    exact_diff: str,
    operator: str = "non-interactive --yes",
    timestamp: str = None,
) -> None:
    """Append a remediation audit row to the canonical DB log."""
    from synlynk import _get_db

    logged_at = timestamp or time.strftime("%Y-%m-%d %H:%M")
    conn = _get_db()
    conn.execute(
        """INSERT INTO remediation_actions
            (timestamp, agent, target_file, exact_diff, operator)
           VALUES (?, ?, ?, ?, ?)""",
        (logged_at, agent, target_file, exact_diff, operator),
    )
    conn.commit()
    conn.close()

def cmd_credit_grant(
    agent: str,
    amount: float,
    expires: str = None,
    note: str = None,
) -> None:
    """Record a new credit grant for a harness."""
    from synlynk import _GREEN, _RESET, _get_db

    if amount < 0:
        raise ValueError("amount must be non-negative")

    granted_at = time.strftime("%Y-%m-%d %H:%M")
    conn = _get_db()
    conn.execute(
        "INSERT INTO credit_grants (agent, face_value_usd, remaining_usd, granted_at, expires_at, note) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (agent, amount, amount, granted_at, expires, note),
    )
    conn.commit()
    conn.close()
    suffix = f" (expires {expires})" if expires else ""
    print(f"  {_GREEN}✓{_RESET} Credit grant recorded for {agent}: ${amount:.2f}{suffix}")


def _fix_devlog_fork(conn, member_id: str, aliases: list) -> None:
    """Merges non-canonical alias devlog .md files into the canonical one and
    backfills devlog_entries.member_id for every row under any of the aliases.

    Canonical alias = the alias equal to member_id (the seed always registers
    member_id itself as one of its own aliases - see Task 1's seed insert).
    Non-canonical files are archived (not deleted from history) under
    project-docs/devlogs/archive/.
    """
    import datetime

    from synlynk import _docs_dir

    devlogs_dir = os.path.join(_docs_dir(), "devlogs")
    canonical_alias = member_id if member_id in aliases else sorted(aliases)[0]
    canonical_path = os.path.join(devlogs_dir, f"{canonical_alias}.md")
    today = datetime.date.today().isoformat()

    for alias in sorted(aliases):
        if alias == canonical_alias:
            continue
        alias_path = os.path.join(devlogs_dir, f"{alias}.md")
        if not os.path.exists(alias_path):
            continue
        with open(alias_path) as f:
            content = f.read()

        archive_dir = os.path.join(devlogs_dir, "archive")
        os.makedirs(archive_dir, exist_ok=True)
        archive_path = os.path.join(archive_dir, f"{alias}-merged-{today}.md")
        with open(archive_path, "w") as f:
            f.write(content)

        with open(canonical_path, "a") as f:
            f.write(f"\n<!-- migrated from project-docs/devlogs/{alias}.md on {today} -->\n")
            f.write(content)

        os.remove(alias_path)

    placeholders = ",".join("?" * len(aliases))
    conn.execute(
        f"UPDATE devlog_entries SET member_id = ? WHERE author IN ({placeholders})",
        (member_id, *aliases),
    )
    conn.commit()


def cmd_audit_docs(json_output: bool = False, fix: bool = False) -> list:
    """Reports (and optionally fixes) devlog author-identity drift.

    Cross-references distinct devlog_entries.author values and
    project-docs/devlogs/*.md filenames against the members/member_aliases
    registry (see Task 1). Two finding kinds:
      - "fork": two or more registered aliases resolve to the same member_id
        (e.g. nikhil + nikhilsoman both -> nikhilsoman).
      - "unregistered": an author/filename has no member_alias row at all
        (e.g. agy - a harness identity, never auto-fixed).

    --fix only merges "fork" findings; "unregistered" findings are report-only
    by design (auto-registering an unknown identity is a policy decision, not
    a mechanical fix).
    """
    import glob

    from synlynk import _docs_dir, _get_db

    conn = _get_db()
    # A backfilled member_id marks historical rows as reconciled while the
    # original author remains intact for provenance.  Only rows without that
    # identity linkage still represent active drift; otherwise a successful
    # --fix would continue to report the same fork forever.
    db_authors = {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT author FROM devlog_entries WHERE member_id IS NULL"
        )
    }
    aliases = dict(conn.execute("SELECT alias, member_id FROM member_aliases").fetchall())

    file_authors = set()
    for path in glob.glob(os.path.join(_docs_dir(), "devlogs", "*.md")):
        file_authors.add(os.path.splitext(os.path.basename(path))[0])

    all_authors = db_authors | file_authors

    by_member: dict = {}
    unregistered = []
    for author in sorted(all_authors):
        member_id = aliases.get(author)
        if member_id is None:
            unregistered.append(author)
        else:
            by_member.setdefault(member_id, set()).add(author)

    findings = []
    for member_id, alias_set in by_member.items():
        if len(alias_set) > 1:
            findings.append({
                "kind": "fork",
                "member_id": member_id,
                "aliases": sorted(alias_set),
            })
    for author in unregistered:
        findings.append({"kind": "unregistered", "alias": author})

    if fix:
        for finding in findings:
            if finding["kind"] == "fork":
                _fix_devlog_fork(conn, finding["member_id"], finding["aliases"])

    conn.close()

    if json_output:
        print(json.dumps(findings, indent=2))
    else:
        if not findings:
            print("  ✓ No devlog identity drift found.")
        for finding in findings:
            if finding["kind"] == "fork":
                print(f"  FORK: aliases {finding['aliases']} all resolve to member_id={finding['member_id']!r}")
            else:
                print(f"  UNREGISTERED: {finding['alias']!r} has no member_aliases entry (not auto-fixable)")

    return findings

def _pr_check_degraded(pr_number, exc: BaseException) -> None:
    """Run the GitHub CI gate when the canonical ledger cannot be opened.

    gh:#2573. A review sandbox may be denied the host ledger. That must not
    open a fallback database. A red qa gate still blocks. Ledger-backed
    gates are skipped and named, because they cannot be evaluated.
    """
    from synlynk import _GREEN, _RESET

    print(
        "\n  ⚠ [PR CHECK DEGRADED] canonical state DB unavailable; "
        "ledger-backed gates were not evaluated. "
        "No fallback ledger was opened."
    )
    print(f"  {exc}\n")
    if not _is_github_remote():
        print(
            "  🚫 [PR CHECK BLOCKED] GitHub remote is not available, "
            "so CI cannot be checked without the ledger.\n"
        )
        raise SystemExit(1)
    resolved = _current_pr_number(pr_number=pr_number)
    if resolved is None:
        print(
            "\n  🚫 [PR CHECK BLOCKED] no PR number, cannot verify CI "
            "without the ledger.\n"
            "  synlynk pr check --pr <number>\n"
        )
        raise SystemExit(1)
    owner, repo = detect_remote_owner_repo()
    if not owner or not repo:
        print("  🚫 [PR CHECK BLOCKED] could not resolve the GitHub repo.\n")
        raise SystemExit(1)
    gate = qa_gate_verdict(owner, repo, pr_number=resolved)
    if gate.get("verdict") == "red":
        print(f"\n  🚫 [PR CHECK BLOCKED] qa gate is red: {gate.get('reason')}")
        print("  This is qa's block-only merge gate (CI matrix + sentinel health)\n")
        raise SystemExit(1)
    print(f"  {_GREEN}✓{_RESET} qa gate green — {gate.get('reason')}")
    print(
        "  Ledger gates skipped: GOVERNS linkage, cross-harness review, "
        "unknown model versions.\n"
    )


def _check_pr_reservations(conn, pr_number):
    from synlynk import coordination_config, coordinator
    from synlynk.effects_journal import Refused, pr_target, read_pr, report_drift, report_paths

    attempt = os.environ.get("SYNLYNK_ATTEMPT_ID")
    owner, repo = detect_remote_owner_repo()
    if not owner or not repo:
        return not attempt or coordination_config.get("reservations.mode") != "enforce"
    slug = f"{owner}/{repo}"
    tracked = conn.execute(
        """SELECT attempt_id FROM managed_effects WHERE observed_target=? AND status='confirmed'
           ORDER BY rowid DESC LIMIT 1""",
        (pr_target(slug, pr_number),),
    ).fetchone()
    if not (attempt or tracked):
        return True

    def gh(args, *, capture_output):
        return subprocess.run(["gh", *args], capture_output=capture_output, text=True, check=False)

    try:
        observed = read_pr(gh, slug, pr_number)
    except (Refused, ValueError, OSError) as exc:
        print(f"PR reservation evidence unavailable: {exc}")
        return not attempt or coordination_config.get("reservations.mode") != "enforce"
    report_drift(conn, observed)
    if tracked and observed["state"] == "CLOSED":
        coordinator.release_reservations(conn, tracked[0], "verified_withdrawal")
        return True
    if attempt:
        try:
            report_paths(conn, attempt, observed["paths"], accept_expansion=False)
        except Refused:
            token = os.environ.get("SYNLYNK_ATTEMPT_TOKEN")
            if coordinator.check_protected_write(conn, attempt, token):
                # Accept the expanded scope for the next attempt while this
                # check remains blocked on its earlier owners.
                coordinator.reserve(conn, attempt, observed["paths"], mode="enforce")
            return False
    return True


def shadow_job_context(env=None) -> bool:
    """Look up the attributed job type in the coordinator ledger."""
    from contextlib import closing
    from synlynk import _get_db

    job_id = (os.environ if env is None else env).get("SYNLYNK_JOB_ID")
    if not job_id:
        return False
    try:
        with closing(_get_db(read_only=True)) as conn:
            return conn.execute(
                "SELECT 1 FROM daemon_jobs WHERE job_id=? "
                "AND (purpose='shadow_review' OR task_type='shadow-review')",
                (job_id,),
            ).fetchone() is not None
    except (OSError, sqlite3.Error, RuntimeError):
        return False


def cmd_pr_check(pr_number=None, impact_attested: bool = False) -> None:
    """Hard-blocks merge if any capability_ratings row has model_version='unknown'
    or if --impact-attested fails.

    Exit code 1 if blocked. Exit code 0 if clean.
    """
    from synlynk import _GREEN, _RESET, _get_db

    if shadow_job_context():
        print("BLOCKED: shadow review jobs cannot authorize a PR merge")
        raise SystemExit(1)

    if impact_attested:
        from synlynk.pr_check import check_pr_impact_attestation
        res = check_pr_impact_attestation()
        if not res.get("passed"):
            print(f"\n  🚫 [PR CHECK BLOCKED] Impact attestation failed: {res.get('error')}\n")
            raise SystemExit(1)
        print(f"  {_GREEN}✓{_RESET} Impact attestation passed — {res.get('message')}")

    from synlynk.pr_check import check_pr_spec_gate
    spec_gate_res = check_pr_spec_gate(repo_root=".", pr_number=pr_number)
    if not spec_gate_res.get("passed"):
        print(f"\n  🚫 [PR CHECK BLOCKED] Spec lint gate failed: {spec_gate_res.get('error')}\n")
        for finding in spec_gate_res.get("findings", []):
            sev = finding.get("severity", "ERROR")
            fpath = finding.get("file", "")
            fline = finding.get("line", 1)
            fmsg = finding.get("message", "")
            frule = finding.get("rule", "")
            print(f"    - [{sev}] [{frule}] {fpath}:{fline} — {fmsg}")
        print("\n  Specs modified in PR must conform to the constitutional contract (dec-9b41a7c3).")
        print("  Run: synlynk spec lint [spec_file] to diagnose and fix.\n")
        raise SystemExit(1)
    if spec_gate_res.get("specs_checked"):
        print(f"  {_GREEN}✓{_RESET} Spec gate passed — {spec_gate_res.get('message')}")

    detect_hand_edit = globals().get("_detect_hand_edit")
    if callable(detect_hand_edit):
        for fname in ("todo.md", "roadmap.md", "memory.md", "costs.md"):
            warning = detect_hand_edit(fname)
            if warning is not None:
                print(warning)

    try:
        conn = _get_db()
    except RuntimeError as exc:
        if "canonical state DB unavailable" not in str(exc):
            raise
        _pr_check_degraded(pr_number, exc)
        return
    if _is_github_remote():
        pr_number = _current_pr_number(pr_number=pr_number)
        if pr_number is None:
            branch = _current_branch_name()
            conn.close()
            if branch:
                print(
                    f"\n  🚫 [PR CHECK BLOCKED] no PR found for branch {branch!r}, cannot verify\n"
                    "  This branch has no associated GitHub PR — rerun with an explicit PR number:\n"
                    "  synlynk pr check --pr <number>\n"
                )
            else:
                print(
                    "\n  🚫 [PR CHECK BLOCKED] no PR found for the current branch, cannot verify\n"
                    "  Could not resolve an associated GitHub PR — rerun with an explicit PR number:\n"
                    "  synlynk pr check --pr <number>\n"
                )
            raise SystemExit(1)
        changes_requested_count = _extract_pr_review_cycles(pr_number)
        _apply_review_cycle_multiplier(conn, pr_number, changes_requested_count)
        if not _check_pr_reservations(conn, pr_number):
            conn.close()
            raise SystemExit(1)

    from synlynk.governs_gate import pr_governs_linkage_violations
    from synlynk.policy_gates import _evaluate_gate, classify_governs_violations
    governs_violations = pr_governs_linkage_violations(conn, pr_number)
    governs_eval = _evaluate_gate(
        conn, pr_number=pr_number, gate="governs_authority",
        mode_key="require_linked_goal_mode",
        verdict=classify_governs_violations(governs_violations),
    )
    if governs_eval.verdict != "pass":
        label = "🚫 [PR CHECK BLOCKED]" if governs_eval.should_block else "⚠ [PR CHECK]"
        print(f"\n  {label} dispatched jobs missing linked GOVERNS story/goal: {governs_eval.message}")
        print("  Link with: synlynk goal link <story-id> --goal <goal-id>\n")
        if governs_eval.should_block:
            conn.close()
            raise SystemExit(1)
    else:
        print(f"  {_GREEN}✓{_RESET} GOVERNS linkage passed — {governs_eval.message}")

    roadmap_gate_res = check_pr_roadmap_gate(
        conn,
        repo_root=".",
        pr_number=pr_number,
    )
    if roadmap_gate_res.get("triggered"):
        roadmap_eval = _evaluate_gate(
            conn,
            pr_number=pr_number,
            gate="roadmap_drift",
            mode_key="require_linked_goal_mode",
            verdict=(
                ("pass", roadmap_gate_res["message"])
                if roadmap_gate_res.get("passed")
                else ("warn", roadmap_gate_res["message"])
            ),
            policy_section="governs_authority",
        )
        if roadmap_eval.verdict != "pass":
            label = (
                "🚫 [PR CHECK BLOCKED]"
                if roadmap_eval.should_block
                else "⚠ [PR CHECK]"
            )
            print(f"\n  {label} roadmap drift detected: {roadmap_eval.message}")
            print("  Review with: synlynk roadmap check\n")
            if roadmap_eval.should_block:
                conn.close()
                raise SystemExit(1)
        else:
            print(
                f"  {_GREEN}✓{_RESET} Roadmap drift check passed — "
                f"{roadmap_eval.message}"
            )
    else:
        print(
            f"  {_GREEN}✓{_RESET} Roadmap drift check skipped — "
            f"{roadmap_gate_res.get('message')}"
        )

    if pr_number is not None:
        shadow_block = _shadow_only_review_block(conn, pr_number)
        if shadow_block:
            # Not mode-governed, and checked before any merge action below: a shadow
            # harness review never counts, even when the cross-harness gate is
            # disabled or in observe mode.
            print(f"\n  🚫 [PR CHECK BLOCKED] Shadow-only review: {shadow_block}\n")
            conn.close()
            raise SystemExit(1)

    if _is_github_remote():
        owner, repo = detect_remote_owner_repo()
        if owner and repo:
            gate = qa_gate_verdict(owner, repo, pr_number=pr_number)
            if gate["verdict"] == "red":
                conn.close()
                print(f"\n  🚫 [PR CHECK BLOCKED] qa gate is red: {gate['reason']}")
                print("  This is qa's block-only merge gate (CI matrix + sentinel health)\n")
                print("  See docs/superpowers/specs/2026-08-20-qa-merge-gate-authority-design.md\n")
                raise SystemExit(1)
            print(f"  {_GREEN}✓{_RESET} qa gate green — {gate['reason']}")

            if pr_number is not None and _qa_gate_mode() == "merge-restricted-classes":
                changed_files = _gh_pr_changed_files(pr_number)
                if is_docs_only_change(changed_files):
                    from synlynk.merge_oracle import require_merge_oracle
                    oracle = require_merge_oracle(
                        pr_number=pr_number,
                        role="qa",
                        pr_check=lambda _: (True, "synlynk pr check passed"),
                        qa_gate=lambda _: gate,
                    )
                    if not oracle["merge_allowed"]:
                        conn.close()
                        raise SystemExit(1)
                    print(
                        f"  {_GREEN}✓{_RESET} docs-only PR, qa gate green — qa merging directly "
                        "(merge-restricted-classes)"
                    )
                    from synlynk.policy_cli import cmd_policy_check_merge
                    if cmd_policy_check_merge(role="qa") != 0:
                        conn.close()
                        raise SystemExit(1)
                    merge_args = ["pr", "merge", str(pr_number), "--squash"]
                    if os.environ.get("SYNLYNK_COORDINATION_DB"):
                        from synlynk.gh_shim import _managed_pr_command, _real_gh_path

                        binary = _real_gh_path(os.environ, os.path.expanduser("~/.synlynk/gh-shim"))
                        merge_status = _managed_pr_command(merge_args, os.environ, binary) if binary else 127
                    else:
                        merge_status = subprocess.run(["gh", *merge_args], check=False).returncode
                    if merge_status:
                        conn.close()
                        raise SystemExit(merge_status)

    if pr_number is not None:
        from synlynk.policy_gates import classify_cross_harness_verdict
        cross_harness_ok, cross_harness_message = _cross_harness_review_verdict(conn, pr_number)
        cross_harness_eval = _evaluate_gate(
            conn, pr_number=pr_number, gate="cross_harness_review",
            mode_key="cross_harness_review_required_mode",
            policy_section="merge_authority",
            verdict=classify_cross_harness_verdict(cross_harness_ok, cross_harness_message),
        )
        if cross_harness_eval.verdict != "pass":
            label = "🚫 [PR CHECK BLOCKED]" if cross_harness_eval.should_block else "⚠ [PR CHECK]"
            print(f"\n  {label} Cross-harness review required: {cross_harness_eval.message}\n")
            if cross_harness_eval.should_block:
                conn.close()
                raise SystemExit(1)
        else:
            print(f"  {_GREEN}✓{_RESET} Cross-harness review passed — {cross_harness_eval.message}")

    rows = conn.execute(
        "SELECT DISTINCT story_id, agent FROM capability_ratings WHERE model_version='unknown'"
    ).fetchall()
    conn.close()
    if rows:
        print("\n  🚫 [PR CHECK BLOCKED] Unattested model versions found:")
        for story_id, agent in rows:
            print(f"    story: {story_id}  agent: {agent}")
        print("\n  Fix with: synlynk score attest <story-id> --model <version>")
        raise SystemExit(1)
    conn2 = _get_db()
    unlinked_story_ids = conn2.execute(
        "SELECT DISTINCT cr.story_id FROM capability_ratings cr "
        "LEFT JOIN stories s ON s.story_id = cr.story_id "
        "WHERE s.goal_id IS NULL "
        "AND cr.story_id NOT IN ("
        "  SELECT story_id FROM goal_contributions WHERE link_status='linked'"
        ")"
    ).fetchall()
    unlinked_prs = conn2.execute(
        "SELECT DISTINCT cr.pr_number, cr.story_id FROM capability_ratings cr "
        "LEFT JOIN stories s ON s.story_id = cr.story_id "
        "WHERE cr.pr_number IS NOT NULL AND s.goal_id IS NULL "
        "AND cr.story_id NOT IN ("
        "  SELECT story_id FROM goal_contributions WHERE link_status='linked'"
        ") ORDER BY cr.pr_number"
    ).fetchall()
    unlinked_jobs = conn2.execute(
        "SELECT DISTINCT dj.job_id, dj.story_id FROM daemon_jobs dj "
        "LEFT JOIN stories s ON s.story_id = dj.story_id "
        "WHERE dj.story_id IS NOT NULL AND s.goal_id IS NULL "
        "AND dj.story_id NOT IN ("
        "  SELECT story_id FROM goal_contributions WHERE link_status='linked'"
        ") ORDER BY dj.job_id"
    ).fetchall()
    conn2.close()
    if unlinked_story_ids or unlinked_prs or unlinked_jobs:
        print("\n  ⚠ [PR CHECK] Work with no linked GOVERNS goal (soft-warn, not blocking):")
    if unlinked_prs:
        print("    PRs:")
        for pr_number_value, story_id in unlinked_prs:
            print(f"      PR #{pr_number_value} ({story_id})")
    if unlinked_jobs:
        print("    Jobs:")
        for job_id, story_id in unlinked_jobs:
            print(f"      {job_id} ({story_id})")
    if unlinked_story_ids:
        print("    Stories:")
        for (story_id,) in unlinked_story_ids:
            print(f"      {story_id}")
        print("  Link with: synlynk goal link <story-id> --goal <goal-id>\n")
    devlog_findings = cmd_audit_docs(json_output=False)
    if devlog_findings:
        fork_count = sum(1 for f in devlog_findings if f["kind"] == "fork")
        unreg_count = sum(1 for f in devlog_findings if f["kind"] == "unregistered")
        print(
            f"\n  ⚠ [PR CHECK] devlog identity drift found: {fork_count} fork(s), "
            f"{unreg_count} unregistered (soft-warn, not blocking)"
        )
        print("  Fix with: synlynk audit-docs --fix\n")
    try:
        from synlynk.marketing import update_blog_index, validate_all_blog_posts
        has_website = os.path.exists("website")
        touched_blog = False
        try:
            diff_proc = subprocess.run(["git", "diff", "--name-only", "HEAD~1"], capture_output=True, text=True, check=False)
            touched_blog = any(line.startswith("docs/blog/") for line in diff_proc.stdout.splitlines())
        except Exception:
            pass

        if (has_website or touched_blog) and "PYTEST_CURRENT_TEST" not in os.environ:
            if touched_blog or os.environ.get("SYNLYNK_SYNC_BLOG") == "1":
                update_blog_index()
            blog_findings = validate_all_blog_posts()
            if not has_website and touched_blog:
                touched_set = set(diff_proc.stdout.splitlines())
                blog_findings = [f for f in blog_findings if f["file"] in touched_set]

            if blog_findings:
                print(f"\n  🚫 [PR CHECK BLOCKED] Blog post frontmatter validation failed ({len(blog_findings)} invalid post(s)):")
                for f in blog_findings[:5]:
                    print(f"    {f['file']}: {', '.join(f['errors'])}")
                if len(blog_findings) > 5:
                    print(f"    ... and {len(blog_findings) - 5} more")
                raise SystemExit(1)
    except SystemExit:
        raise
    except Exception:
        pass
    print(f"  {_GREEN}✓{_RESET} PR check passed — all model versions attested.")

def cmd_score_attest(story_id: str, model_version: str) -> None:
    """Retroactively sets model_version on all 'unknown' rows for a story.

    Also recalculates split_model — if model_at_dispatch differs from the attested
    completion model, the row is a split-model run and must be excluded from scoring.
    """
    from synlynk import _GREEN, _RESET, _get_db
    conn = _get_db()
    updated = conn.execute(
        """UPDATE capability_ratings
           SET model_version = ?,
               model_at_completion = ?,
               split_model = CASE
                   WHEN model_at_dispatch != ? AND model_at_dispatch != 'unknown' THEN 1
                   ELSE 0
               END
           WHERE story_id = ? AND model_version = 'unknown'""",
        (model_version, model_version, model_version, story_id)
    ).rowcount
    conn.commit()
    conn.close()
    if updated:
        print(f"  {_GREEN}✓{_RESET} Attested {updated} row(s) for {story_id} → {model_version}")
    else:
        print(f"  No 'unknown' rows found for {story_id}")
