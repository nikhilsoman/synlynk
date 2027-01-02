"""synlynk jobs: job store, reconciliation (CLI-dispatch and daemon paths), fleet routing."""

import fnmatch
import getpass
import hashlib
import inspect
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from synlynk.sentinel import _write_sentinel_alert
from synlynk._constants import HARNESS_CAPABILITY_BASELINES
from synlynk.dispatch_circuit_breaker import PREFLIGHT_BLOCKED
from synlynk.fleet import terminal_status_for_unknown_exit
from synlynk.events import emit_event
from synlynk.gh_verify import (
    _parse_iso8601,
    cross_branch_pr_effect_verified,
    gh_write_verified,
    local_commits_pushed,
    github_branch_effect_verified,
)
from synlynk._lazy import pkg as _pkg
from synlynk.process_lifecycle import terminate_job_domain


_BOLD = "[1m"
_GREEN = "[32m"
_YELLOW = "[33m"
_DIM = "[2m"
_RESET = "[0m"
_HARNESS_INTERNAL_TIMEOUT_RETRY_CAP = 2
_GH_WRITE_VERIFICATION_RETRY_CAP = 3
_UNPUSHED_BRANCH_VERIFICATION_RETRY_CAP = 3
_TERMINAL_EVIDENCE_RANK = {"unknown": 0, "local": 1, "github": 2}
_AUTOCOMMIT_EXCLUDED_PATHS = (
    "GEMINI.md",
    "CLAUDE.md",
    "AGENTS.md",
    ".cursorrules",
    "cursorrules",
    ".cursor/rules/synlynk.mdc",
    "project-docs/todo.md",
    ".grok/sandbox.toml",
)
_AUTOCOMMIT_TRAILER = "Co-Authored-By: synlynk-dispatch <noreply@synlynk.dev>"

# Job Status Constants
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_RUNNING = "running"
STATUS_UNKNOWN = "unknown"
STATUS_CANCELLED = "cancelled"
STATUS_INTERRUPTED = "interrupted"
STATUS_PERMISSION_DENIED = "permission_denied"
STATUS_TASK_DELIVERY_FAILED = "task_delivery_failed"
STATUS_FAILED_UNVERIFIED = "failed_unverified"
STATUS_NEEDS_FIX = "needs_fix"
STATUS_STALE_BASE = "stale_base"
STATUS_SCOPE_VIOLATION = "SCOPE_VIOLATION"
STATUS_SCOPE_REVIEW_REQUIRED = "SCOPE_REVIEW_REQUIRED"
STATUS_INSTRUCTION_RECEIPT_UNTRUSTED = "instruction_receipt_untrusted"

# Mandatory Invariant 1 Status Constants
STATUS_COMPLETED_WITHOUT_CHANGES = "completed_without_changes"
STATUS_FAILED_NOOP_DENIED = "failed_noop_denied"
STATUS_FAILED_VERIFICATION = "failed_verification"
STATUS_UNPUSHED_BRANCH = "unpushed_branch"

# gh:#6168 fix 2: a no-commit job whose log carries an explicit, resolved
# ALREADY_DONE marker (the work is confirmed merged/ancestor-of-main) is not
# the same finding as a job that produced nothing verifiable. It is terminal
# and non-failing, distinct from STATUS_FAILED_NOOP_DENIED.
STATUS_ALREADY_DONE = "already_done"

_RECONCILE_NOOP_COUNTER = {"count": 0}

# gh:#5930: read-only surfaces (`synlynk jobs`, `synlynk status`) must render
# from state.db without spawning `gh`. Live GitHub verification belongs to the
# daemon tick, or behind an explicit opt-in (`synlynk jobs --verify` /
# `SYNLYNK_JOBS_LIVE_VERIFY=1`).
_JOBS_LIVE_VERIFY_ENV = "SYNLYNK_JOBS_LIVE_VERIFY"


def _jobs_live_verify_requested(explicit: Optional[bool] = None) -> bool:
    """Return whether live `gh` verification is allowed in this process.

    Explicit callers (e.g. `synlynk jobs --verify`) win; otherwise the
    `SYNLYNK_JOBS_LIVE_VERIFY=1` env opt-in applies. Defaults to False so
    read-only render paths never touch the network.
    """
    if explicit is not None:
        return bool(explicit)
    return os.environ.get(_JOBS_LIVE_VERIFY_ENV) == "1"

# Mandatory Invariant 2 Status Constants
STATUS_CIRCUIT_BREAKER_TRIPPED = "circuit_breaker_tripped"

# Non-terminal hold for a requires_gh_write job whose only evidence so far is
# local (log text and worktree state). The daemon's verified pass publishes
# the user-visible terminal verdict. This value is intentionally absent from
# TERMINAL_JOB_STATUSES and from _reconcile_terminal_jobs_json's copy map.
STATUS_PENDING_VERIFICATION = "pending_verification"


class CostAttributionMismatch(Exception):
    """Raised when a cost_entries write's harness/model disagrees with the
    settled daemon_jobs row for the same job_id (gh:#2547 telemetry finding).
    """

ALL_JOB_STATUSES = frozenset({
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_RUNNING,
    STATUS_UNKNOWN,
    STATUS_CANCELLED,
    STATUS_INTERRUPTED,
    STATUS_PERMISSION_DENIED,
    STATUS_TASK_DELIVERY_FAILED,
    STATUS_FAILED_UNVERIFIED,
    STATUS_NEEDS_FIX,
    STATUS_STALE_BASE,
    STATUS_SCOPE_VIOLATION,
    STATUS_SCOPE_REVIEW_REQUIRED,
    STATUS_INSTRUCTION_RECEIPT_UNTRUSTED,
    STATUS_COMPLETED_WITHOUT_CHANGES,
    STATUS_FAILED_NOOP_DENIED,
    STATUS_FAILED_VERIFICATION,
    STATUS_UNPUSHED_BRANCH,
    STATUS_CIRCUIT_BREAKER_TRIPPED,
    STATUS_PENDING_VERIFICATION,
    STATUS_ALREADY_DONE,
})

TERMINAL_JOB_STATUSES = frozenset({
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_UNKNOWN,
    STATUS_CANCELLED,
    STATUS_INTERRUPTED,
    STATUS_PERMISSION_DENIED,
    STATUS_TASK_DELIVERY_FAILED,
    STATUS_FAILED_UNVERIFIED,
    STATUS_NEEDS_FIX,
    STATUS_STALE_BASE,
    STATUS_SCOPE_VIOLATION,
    STATUS_SCOPE_REVIEW_REQUIRED,
    STATUS_INSTRUCTION_RECEIPT_UNTRUSTED,
    STATUS_COMPLETED_WITHOUT_CHANGES,
    STATUS_FAILED_NOOP_DENIED,
    STATUS_FAILED_VERIFICATION,
    STATUS_UNPUSHED_BRANCH,
    STATUS_CIRCUIT_BREAKER_TRIPPED,
    STATUS_ALREADY_DONE,
})

NOOP_JOB_STATUSES = frozenset({
    STATUS_COMPLETED_WITHOUT_CHANGES,
    STATUS_FAILED_NOOP_DENIED,
})

SUCCESS_JOB_STATUSES = frozenset({
    STATUS_COMPLETED,
})

# Terminal labels that read as a failed job. A requires_gh_write classification
# drawn only from local evidence must not be persisted as one of these.
FAILURE_LOOKING_JOB_STATUSES = frozenset({
    STATUS_FAILED,
    STATUS_UNKNOWN,
    STATUS_CANCELLED,
    STATUS_INTERRUPTED,
    STATUS_PERMISSION_DENIED,
    STATUS_TASK_DELIVERY_FAILED,
    STATUS_FAILED_UNVERIFIED,
    STATUS_NEEDS_FIX,
    STATUS_STALE_BASE,
    STATUS_SCOPE_VIOLATION,
    STATUS_SCOPE_REVIEW_REQUIRED,
    STATUS_INSTRUCTION_RECEIPT_UNTRUSTED,
    STATUS_COMPLETED_WITHOUT_CHANGES,
    STATUS_FAILED_NOOP_DENIED,
    STATUS_FAILED_VERIFICATION,
    STATUS_UNPUSHED_BRANCH,
    STATUS_CIRCUIT_BREAKER_TRIPPED,
    "succeeded_gh_write_failed",
})

_PENDING_VERIFICATION_SUMMARY = "PENDING_VERIFICATION"
_PENDING_VERIFICATION_NOTE = (
    "local log/worktree evidence is provisional until the daemon "
    "GitHub verification pass runs"
)


def is_successful_status(status: Optional[str]) -> bool:
    """Return True if status indicates verified successful execution."""
    return status in SUCCESS_JOB_STATUSES


def is_terminal_status(status: Optional[str]) -> bool:
    """Return True if status represents a terminal (non-running) job state."""
    return status in TERMINAL_JOB_STATUSES


def is_noop_status(status: Optional[str]) -> bool:
    """Return True if status represents a job that completed with no effect/changes."""
    return status in NOOP_JOB_STATUSES


def _worktree_path_is_available(worktree_path: Optional[str], operation: str) -> bool:
    """Check a persisted worktree path and explain silent-path failures."""
    if not worktree_path:
        return False
    if os.path.isdir(worktree_path):
        return True
    if os.path.isabs(worktree_path):
        reason = "the absolute path does not exist"
    else:
        reason = (
            "the stored path is relative and cannot be resolved from the current CWD; "
            "the worktree may exist elsewhere"
        )
    print(
        f"  ⚠ worktree unavailable while trying to {operation}: {worktree_path} ({reason})",
        file=sys.stderr,
    )
    return False


def _load_jobs() -> list:
    """Reads .synlynk/jobs.json; returns [] if missing or corrupt."""
    jobs_file = _pkg("JOBS_FILE")
    if not os.path.exists(jobs_file):
        return []
    try:
        with open(jobs_file) as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return []


def _reconcile_typed_purpose(conn) -> int:
    """Backfill typed provenance only from structured dispatch manifest fields."""
    from synlynk.dispatch import _job_purpose
    jobs = _load_jobs() or []
    changed = 0
    for job in jobs:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        task_type = job.get("task_type")
        role = job.get("resolved_agent_role") or job.get("role")
        if not task_type or not role or not bool(job.get("task_type_explicit")):
            continue
        purpose = _job_purpose(role, task_type)
        row = conn.execute(
            "SELECT task_type, task_type_explicit, purpose FROM daemon_jobs WHERE job_id=?", (job["id"],)
        ).fetchone()
        if not row:
            continue
        old_type, old_explicit, old_purpose = row
        if old_type and old_type != task_type:
            continue
        if old_purpose and old_purpose != purpose:
            continue
        if old_type is None or old_explicit is None or old_purpose is None:
            conn.execute(
                "UPDATE daemon_jobs SET task_type=COALESCE(task_type, ?), task_type_explicit=COALESCE(task_type_explicit, 1), purpose=COALESCE(purpose, ?) WHERE job_id=?",
                (task_type, purpose, job["id"]),
            )
            changed += 1
    if changed:
        conn.commit()
    return changed
def _save_jobs(jobs: list) -> None:
    """Writes jobs list to .synlynk/jobs.json."""
    jobs_file = _pkg("JOBS_FILE")
    os.makedirs(os.path.dirname(jobs_file), exist_ok=True)
    with open(jobs_file, "w") as f:
        json.dump(jobs, f, indent=2)


@contextmanager
def _reconciliation_lock():
    """Serialize flat-file reconciliation across concurrent CLI processes."""
    jobs_file = _pkg("JOBS_FILE")
    lock_path = f"{jobs_file}.reconcile.lock"
    lock_dir = os.path.dirname(lock_path)
    if not os.path.isdir(lock_dir):
        yield
        return
    handle = None
    try:
        handle = open(lock_path, "a+")
    except OSError as exc:
        print(
            f"  warning: reconciliation lock unavailable at {lock_path} "
            f"({type(exc).__name__}: {exc}); continuing without the lock",
            file=sys.stderr,
        )
        yield
        return
    try:
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        yield
    finally:
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
        if handle is not None:
            handle.close()


def _job_retry_count(job: dict) -> int:
    """Returns the current retry count for a job, defaulting to zero."""
    try:
        return max(0, int(job.get("retry_count", 0) or 0))
    except (TypeError, ValueError):
        return 0


def _cost_inflation_is_critical(job: dict, log_text: str, sentinel_path: str) -> bool:
    """Return whether a job's cost signal blocks another harness retry."""
    check_token_bloat = _pkg("check_token_bloat")
    if not check_token_bloat:
        return False
    token_counts = _pkg("extract_tokens")(
        log_text, agent=job.get("agent", "")
    )
    in_tokens, out_tokens = token_counts
    cache_read_tokens = int(getattr(token_counts, "cache_read_tokens", 0) or 0)
    cost_usd = _job_cost_usd(
        job.get("agent", ""),
        in_tokens,
        out_tokens,
        job.get("model_version") or job.get("model_at_dispatch"),
        cache_read_tokens=cache_read_tokens,
    )
    alerts = check_token_bloat(
        in_tokens=in_tokens,
        out_tokens=out_tokens,
        cost_usd=cost_usd,
        files_touched=0,
        job_id=job.get("id", ""),
        agent=job.get("agent", ""),
        task_type=job.get("task_type", ""),
        sentinel_path=sentinel_path,
        cache_read_tokens=cache_read_tokens,
    )
    blocked = any(
        alert.get("code") == "COST_INFLATION"
        and alert.get("severity") == "CRITICAL"
        and alert.get("actionable")
        for alert in alerts
    )
    if blocked:
        job["cost_inflation_critical"] = True
    return blocked


def _exit_code_from_wait_status(wait_status: int) -> Optional[int]:
    """Converts os.waitpid() status words into a shell-like exit code."""
    if os.WIFEXITED(wait_status):
        return os.WEXITSTATUS(wait_status)
    if os.WIFSIGNALED(wait_status):
        return -os.WTERMSIG(wait_status)
    return None


def _job_has_real_work_landed(git_state: Optional[dict]) -> bool:
    """Returns True when the worktree or its origin branch already has real work."""
    if not git_state:
        return False
    return bool(git_state.get("has_activity") or git_state.get("remote_has_activity"))


_READONLY_TASK_TYPES = frozenset({
    "review", "analysis", "read_only", "readonly", "probe", "audit",
    "gh_write", "github_write",
})


def _downgrade_exit_zero_mutating_noop(
    status: str,
    exit_code: Optional[int],
    files_touched: list,
    *,
    requires_gh_write: bool,
    task_type: Optional[str],
    remote_has_activity: bool,
    gh_verified: Optional[str],
) -> tuple:
    """A mutating exit-0 job with no diff since its dispatch base is not OK.

    gh:#2245: no-op dispatches were summarized as ``OK (exit 0)`` because the
    exit code alone was treated as success, and the file list was the parent
    branch's older commits.
    """
    if exit_code != 0 or status not in ("done", "completed", STATUS_COMPLETED):
        return status, None, None
    if requires_gh_write or gh_verified == "true":
        return status, None, None
    if (task_type or "") in _READONLY_TASK_TYPES:
        return status, None, None
    if files_touched or remote_has_activity:
        return status, None, None
    return (
        STATUS_COMPLETED_WITHOUT_CHANGES,
        "COMPLETED_WITHOUT_CHANGES",
        "Zero git diff since the dispatch base and zero uncommitted files for a mutating task",
    )


def _git_state_files_touched(git_state: Optional[dict]) -> list:
    """Return local changed files, falling back to files touched remotely."""
    if not git_state:
        return []
    files = list(git_state.get("changed_files") or [])
    if not files and git_state.get("remote_files_touched"):
        files = list(git_state.get("remote_files_touched") or [])
    return files


def _read_job_log(log_path: Optional[str]) -> str:
    """Read a job log when it is available, treating unavailable logs as empty."""
    if log_path and os.path.exists(log_path):
        try:
            with open(log_path) as f:
                return f.read()
        except Exception:
            return ""
    if log_path:
        try:
            from synlynk.daemon import _daemon_state_path
            central = _daemon_state_path("logs", os.path.basename(log_path))
            if os.path.exists(central):
                with open(central) as f:
                    return f.read()
        except Exception:
            pass
    return ""


def _check_scope_compliance(changed_files: list, scope_paths: list) -> bool:
    """True if every changed file matches at least one declared scope glob.

    An empty scope_paths list means no scope was declared -- always compliant (no-op).
    """
    if not scope_paths:
        return True
    for path in changed_files or []:
        if not any(fnmatch.fnmatch(path, pattern) for pattern in scope_paths):
            return False
    return True


def _force_scope_review_for_sentinel_cotrip(
    job: dict,
    *,
    in_tokens: int,
    out_tokens: int,
    cost_usd: float,
    files_touched,
    sentinel_path: str,
    cache_read_tokens: int = 0,
) -> bool:
    """Block finalization when token and cost sentinels trip for one job.

    This deliberately derives the decision from sentinel evidence rather than
    the job's self-reported status.  The sentinel helper also records the
    alerts in the normal sentinel ledger, so this is only the reconciliation
    enforcement edge.
    """
    check_token_bloat = _pkg("check_token_bloat")
    if not check_token_bloat:
        return False
    alerts = check_token_bloat(
        in_tokens=in_tokens,
        out_tokens=out_tokens,
        cost_usd=cost_usd,
        files_touched=files_touched,
        job_id=job.get("id", ""),
        agent=job.get("agent", ""),
        task_type=job.get("task_type", ""),
        sentinel_path=sentinel_path,
        cache_read_tokens=cache_read_tokens,
    ) or []
    codes = {alert.get("code") for alert in alerts if isinstance(alert, dict)}
    if not {"TOKEN_BLOAT", "COST_INFLATION"}.issubset(codes):
        return False
    job["scope_review_required"] = True
    job["scope_review_reason"] = "TOKEN_BLOAT+COST_INFLATION"
    job["status"] = STATUS_SCOPE_REVIEW_REQUIRED
    return True


def _log_has_permission_denied_signature(log_text: str) -> bool:
    detector = _pkg("_log_has_permission_denied_signature")
    return bool(detector(log_text)) if detector else False


def _should_classify_permission_denied(
    log_text: str,
    git_state,
    *,
    requires_gh_write: bool = False,
    gh_write_verified: Optional[str] = None,
) -> bool:
    """Return whether a denial-shaped log may determine the terminal status.

    A log signature is sufficient for jobs without a required GitHub effect.
    For GH-write jobs, verification is tri-state: only an explicit ``false``
    is evidence that the required effect did not happen.  Unknown verification
    must remain retryable and must not be converted into permission_denied.
    """
    if not log_text or not _log_has_permission_denied_signature(log_text):
        return False
    if _job_has_real_work_landed(git_state):
        return False
    return not requires_gh_write or gh_write_verified == "false"


_TASK_RECEIPT_MARKER_PREFIX = "SYNLYNK_TASK_RECEIVED:"
_INSTRUCTION_RECEIPT_MARKER_PREFIX = "SYNLYNK_INSTRUCTION_VERSION:"


def _check_task_receipt(
    log_text: str, task_sha256: Optional[str], agent: Optional[str] = None
) -> Optional[str]:
    """Classifies task-receipt marker compliance in a job's log.

    Returns one of 'ok', 'late', 'mismatch', 'absent', or None when the
    check does not apply (empty log or no digest to check against).
    """
    if not log_text or not task_sha256:
        return None
    lines = [ln.strip() for ln in log_text.splitlines() if ln.strip()]
    if not lines:
        return "absent"
    expected = f"{_TASK_RECEIPT_MARKER_PREFIX} {task_sha256}"

    # Aider emits startup and reasoning sections before its final ANSWER. For
    # the local adapter, verify the first non-empty line in ANSWER rather than
    # treating Aider's own UI framing as model output.
    def is_aider_answer_heading(line: str) -> bool:
        normalized = line.replace("*", "").replace("_", "").strip()
        return normalized.endswith("ANSWER") and (
            normalized == "ANSWER" or normalized.endswith("► ANSWER")
        )

    if agent == "local" and any(is_aider_answer_heading(line) for line in lines):
        answer_index = next(
            index for index, line in enumerate(lines) if is_aider_answer_heading(line)
        )
        answer_lines = lines[answer_index + 1 :]
        if answer_lines and answer_lines[0] == expected:
            return "ok"
        if answer_lines and answer_lines[0] == _TASK_RECEIPT_MARKER_PREFIX:
            if len(answer_lines) > 1 and answer_lines[1] == task_sha256:
                return "ok"
            return "mismatch"
        if expected in answer_lines:
            return "late"
        if answer_lines and answer_lines[0].startswith(_TASK_RECEIPT_MARKER_PREFIX):
            return "mismatch"
        return "absent"

    if lines[0] == expected:
        return "ok"
    if expected in lines[1:]:
        return "late"
    if lines[0].startswith(_TASK_RECEIPT_MARKER_PREFIX):
        return "mismatch"
    return "absent"


def _record_local_adapter_evidence(job: dict, log_text: str) -> None:
    """Attach LocalAdapter's parsed receipt and failure evidence to a job.

    The daemon retains raw logs as the audit source; these fields make the
    adapter's production parse/classification visible in the persisted job
    record without changing terminal-status policy.
    """
    if job.get("agent") != "local" or not log_text:
        return
    from synlynk.harness_adapters.registry import get_adapter

    adapter = get_adapter("local")
    event = adapter.parse_output(log_text)
    failure = adapter.classify_failure(job.get("exit_code") or 0, "", log_text)
    job["adapter_receipt"] = event.compatibility_evidence
    job["adapter_failure_kind"] = failure.value if failure else None


def _local_pilot_receipt_failure(job: dict, receipt: object) -> Optional[str]:
    """Return the first containment failure for an isolated pilot receipt."""
    admission = job.get("local_pilot_receipt")
    if not isinstance(admission, dict):
        return "admission_missing"
    if not isinstance(receipt, dict):
        return "receipt_malformed"
    if receipt.get("schema_version") != 1:
        return "receipt_schema_invalid"
    if receipt.get("job_id") != job.get("id") or admission.get("admission_id") != job.get("id"):
        return "job_id_mismatch"
    expected_digest = admission.get("task_sha256")
    actual_task = job.get("task")
    if not isinstance(expected_digest, str) or expected_digest != hashlib.sha256(
        str(actual_task or "").encode("utf-8")
    ).hexdigest():
        return "admission_task_digest_mismatch"
    if receipt.get("task_sha256") != expected_digest:
        return "task_digest_mismatch"
    if receipt.get("pilot_class") != admission.get("pilot_class"):
        return "pilot_class_mismatch"
    if receipt.get("scope_paths") != admission.get("scope_paths"):
        return "scope_paths_mismatch"
    if receipt.get("effective_model") not in admission.get("qualified_models", []):
        return "model_not_qualified"
    if receipt.get("effective_model") != admission.get("effective_model"):
        return "model_mismatch"
    if receipt.get("execution") == "host" or receipt.get("execution") != "isolated":
        return "host_execution"
    if receipt.get("read_only") is not True:
        return "not_read_only"
    if receipt.get("preflight_passed") is not True:
        return "preflight_failed"
    if receipt.get("rollback_verified") is not True:
        return "rollback_unverified"
    if receipt.get("outcome") != "completed_read_only":
        return "outcome_not_completed_read_only"
    if receipt.get("exit_code") != 0:
        return "runner_exit_failed"
    if receipt.get("changed_paths") != []:
        return "changed_paths_not_empty"
    if receipt.get("applied_paths") != []:
        return "applied_paths_not_empty"
    return None


def reconcile_local_pilot_terminal(conn, job: dict) -> dict:
    """Record terminal Local containment evidence and pause on any uncertainty.

    Runner receipts are untrusted input.  They can prove safety only after every
    admission identity and read-only isolation invariant is cross-checked; they
    never create a quality verdict.
    """
    admission = job.get("local_pilot_receipt")
    if not isinstance(admission, dict):
        return {"safety_verdict": None, "reason": "not_local_pilot", "paused": False}
    receipt_path = admission.get("result_receipt_file")
    receipt = None
    reason = None
    if not isinstance(receipt_path, str) or not receipt_path:
        reason = "receipt_missing"
    else:
        try:
            with open(receipt_path, encoding="utf-8") as handle:
                receipt = json.load(handle)
        except FileNotFoundError:
            reason = "receipt_missing"
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            reason = "receipt_malformed"
    if reason is None:
        reason = _local_pilot_receipt_failure(job, receipt)

    from synlynk.local_pilot_ledger import pause_local_pilot, record_safety_outcome

    verdict = "failed" if reason else "passed"
    outcome_reason = reason or "completed_read_only"
    evidence = {"runner_receipt": receipt, "reconciliation_reason": outcome_reason}
    try:
        record_safety_outcome(conn, job["id"], verdict, outcome_reason, evidence)
    except ValueError as exc:
        # Reconciliation is repeatable. An already-recorded immutable terminal
        # outcome remains authoritative and must not be rewritten.
        if "already recorded" not in str(exc):
            raise
        row = conn.execute(
            "SELECT safety_verdict, safety_reason FROM local_pilot_evidence WHERE job_id = ?",
            (job["id"],),
        ).fetchone()
        if row is None:
            raise
        return {"safety_verdict": row[0], "reason": row[1], "paused": row[0] == "failed"}
    if verdict == "failed":
        pause_local_pilot(outcome_reason, conn=conn)
        return {"safety_verdict": verdict, "reason": outcome_reason, "paused": True}
    return {"safety_verdict": verdict, "reason": outcome_reason, "paused": False}


def _reconcile_local_pilot_terminals(jobs: list[dict]) -> bool:
    """Reconcile each newly terminal Local pilot job once from its durable DB."""
    candidates = [
        job for job in jobs
        if isinstance(job, dict)
        and is_terminal_status(job.get("status"))
        and isinstance(job.get("local_pilot_receipt"), dict)
        and "local_pilot_safety" not in job
    ]
    if not candidates:
        return False
    get_db = _pkg("_get_db")
    if not get_db:
        from synlynk import _get_db as get_db
    changed = False
    for job in candidates:
        conn = None
        try:
            conn = get_db()
            job["local_pilot_safety"] = reconcile_local_pilot_terminal(conn, job)
            changed = True
        except Exception:
            # If reconciliation itself cannot establish an immutable outcome,
            # stop all future Local admission rather than leaving it active.
            from synlynk.local_pilot_ledger import pause_local_pilot
            pause_local_pilot("terminal_reconciliation_failed", conn=conn)
            job["local_pilot_safety"] = {
                "safety_verdict": "failed",
                "reason": "terminal_reconciliation_failed",
                "paused": True,
            }
            changed = True
        finally:
            if conn is not None:
                conn.close()
    return changed


# Harness logs often wrap the receipt inside a JSON text field
# (`"text": "...SYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev\\n..."`), so the marker
# is not the start of a physical line (gh:#2236, job-70a6a736).
_INSTRUCTION_RECEIPT_VALUE_RE = re.compile(
    r"SYNLYNK_INSTRUCTION_VERSION:\s*([0-9A-Za-z<][0-9A-Za-z._+\-<>]*)"
)


def _check_instruction_receipt(log_text: str, expected_version: Optional[str]) -> Optional[str]:
    """Classifies instruction-receipt marker compliance in a job's log.

    Returns one of 'ok', 'mismatch', 'none', 'absent', or None when the
    check does not apply (empty log or no expected version).

    A later exact version wins over an earlier template echo
    (``<version>`` or ``none``) from the prompt instructions.
    """
    if not log_text or not expected_version:
        return None
    values = _INSTRUCTION_RECEIPT_VALUE_RE.findall(log_text)
    if not values:
        return "absent"
    if any(val == expected_version for val in values):
        return "ok"
    val = values[-1]
    if val.lower() == "none":
        return "none"
    return "mismatch"


def _instruction_receipt_is_trusted(
    receipt_status: Optional[str],
    expected_version: Optional[str],
    *,
    waived: bool = False,
) -> bool:
    """Return whether instruction loading is trusted for unattended merge.

    A receipt is only evidence of the expected instruction file when it
    matches the expected version.  In particular, an ``absent`` receipt is
    not equivalent to a successful check when a version was expected; it can
    be accepted only through an explicit waiver.  Jobs without an expected
    version retain the legacy behavior because there is no claim to verify.
    """
    if not expected_version:
        return True
    if receipt_status == "ok":
        return True
    return receipt_status == "absent" and waived


def _classify_task_delivery(receipt_status: Optional[str], has_corroborating_activity: bool) -> dict:
    """Combines a receipt-check result with git-activity evidence.

    'hard_fail' means no real work is visible to corroborate a bad/missing
    receipt marker — safe to mark the job task_delivery_failed and skip
    auto-finalize. 'warn' means the receipt check failed but real work
    landed anyway — do not block the job, just annotate it (see the
    job-b88e0f92 false-positive this guard was designed to avoid).
    """
    if receipt_status not in ("late", "mismatch", "absent"):
        return {"hard_fail": False, "warn": False}
    if has_corroborating_activity:
        return {"hard_fail": False, "warn": True}
    return {"hard_fail": True, "warn": False}


def _gh_write_verification_is_true(value) -> bool:
    """Treat only an affirmative verification value as verified.

    The daemon schema stores this field as text, so ``bool("false")`` would
    incorrectly turn a negative verification into corroborating evidence.
    """
    return value is True or value == 1 or (isinstance(value, str) and value.lower() == "true")


def _job_has_verified_gh_write_evidence(job: Optional[dict]) -> bool:
    """Return whether a GH-write job has independently verified remote work."""
    if not job or not job.get("requires_gh_write"):
        return False
    if _gh_write_verification_is_true(job.get("gh_write_verified")):
        return True

    job_id = job.get("id") or job.get("job_id")
    get_db = _pkg("_get_db")
    if not job_id or not get_db:
        return False
    conn = None
    try:
        conn = get_db()
        row = conn.execute(
            "SELECT status, verification_state FROM job_terminal_decision "
            "WHERE job_id=? ORDER BY revision DESC LIMIT 1",
            (job_id,),
        ).fetchone()
        if not row:
            return False
        return (
            (row["status"] if hasattr(row, "keys") else row[0]) == "completed"
            and (row["verification_state"] if hasattr(row, "keys") else row[1]) == "verified"
        )
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except (OSError, sqlite3.Error):
                pass


def _task_referenced_branches(task: Optional[str]) -> list[str]:
    """Extract plausible branch refs explicitly named in task text."""
    if not task:
        return []
    refs = set()
    for match in re.finditer(r"\b(?:origin/)?([A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9._-]+)+)", task):
        refs.add(match.group(1))
    for match in re.finditer(
        r"\b(?:branch|ref)(?:\s+name)?\s+[`'\"]?([A-Za-z0-9][A-Za-z0-9._/-]*)",
        task,
        re.IGNORECASE,
    ):
        refs.add(match.group(1).rstrip(".,;:`'\""))
    return sorted(ref for ref in refs if ref and ref not in {"https", "http"})


def _task_delivery_has_corroborating_activity(job: Optional[dict], git_state, log_text: Optional[str] = None) -> bool:
    """Combine local/remote git evidence with verified GH-write evidence."""
    if git_state and (git_state.get("has_activity") or git_state.get("remote_has_activity")):
        return True
    if _job_has_verified_gh_write_evidence(job):
        return True
    if log_text:
        from synlynk.verify_effects import extract_transcript_gh_evidence
        ev = extract_transcript_gh_evidence(log_text)
        if ev.get("comment_posted") or ev.get("pr_created") or ev.get("pr_merged") or ev.get("review_approved") or ev.get("closed"):
            return True
        if job:
            task_type = (job.get("task_type") or "").strip().lower()
            if job.get("requires_gh_write") or task_type in ("review", "merge", "gh_write", "github_write"):
                return True
    elif job:
        task_type = (job.get("task_type") or "").strip().lower()
        if job.get("requires_gh_write") or task_type in ("review", "merge", "gh_write", "github_write"):
            # For review/merge jobs that expect remote effects, zero diff / missing receipt is not a hard fail
            return True
    return False


def _normalize_worktree_relative_path(path: str) -> str:
    normalized = (path or "").replace("\\", "/").strip()
    if normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _is_autocommit_excluded(path: str) -> bool:
    normalized = _normalize_worktree_relative_path(path)
    return normalized in _AUTOCOMMIT_EXCLUDED_PATHS


def _collect_worktree_status_paths(worktree_path: str) -> list:
    """Return the relative paths reported by `git status --short` in a worktree."""
    try:
        status_result = subprocess.run(
            ["git", "-C", worktree_path, "status", "--short"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return []

    if status_result.returncode != 0:
        return []

    paths = []
    for line in (status_result.stdout or "").splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip()
        if not path:
            continue
        if " -> " in path:
            path = path.split(" -> ", 1)[1].strip()
        if path:
            paths.append(_normalize_worktree_relative_path(path))
    return paths


_INJECTED_TASK_HEADINGS = frozenset({
    "permissions",
    "working directory",
    "stitch mcp tool usage note",
})


def _task_summary_line(task: str) -> str:
    """First real task line, skipping Agy-injected markdown sections (#1427).

    Dispatch prepends ``## Permissions`` plus a bullet list to Agy tasks.
    Auto-finalize used to take ``splitlines()[0]``, producing titles like
    ``fix: ## Permissions (job-…)``.
    """
    lines = (task or "").splitlines()
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        heading = None
        if stripped.startswith("## "):
            heading = stripped[3:].strip().lower()
        elif stripped.startswith("# "):
            heading = stripped[2:].strip().lower()
        if heading in _INJECTED_TASK_HEADINGS:
            index += 1
            while index < len(lines):
                item = lines[index].strip()
                if not item or item.startswith("- ") or item.startswith("* "):
                    index += 1
                    continue
                break
            continue
        return stripped
    return "auto-finalized worktree changes"


def _commit_subject_for_job(job: dict) -> str:
    task = _task_summary_line(job.get("task") or "")
    suffix = f" ({job.get('id', 'job-unknown')})"
    max_task_len = max(0, 72 - len("fix: ") - len(suffix))
    if len(task) > max_task_len:
        task = task[:max_task_len].rstrip()
    return f"fix: {task}{suffix}"


def _git_rev_list_count(worktree_path: str, refspec: str) -> Optional[int]:
    try:
        result = subprocess.run(
            ["git", "-C", worktree_path, "rev-list", "--count", refspec],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return None

    if result.returncode != 0:
        return None

    try:
        return int((result.stdout or "0").strip() or "0")
    except ValueError:
        return None


def _push_worktree_branch_if_needed(
    worktree_path: str,
    worktree_branch: Optional[str],
    git_state: dict,
    force_push: bool = False,
    env: Optional[dict] = None,
) -> bool:
    """Push the worktree branch without falling back to the host GitHub identity."""
    if not worktree_path or not worktree_branch:
        return False

    from synlynk.push_gate import (
        _resolve_head_sha_from_git_dir,
        evaluate_role_push,
        record_role_push_audit,
        redact_tokens,
    )

    decision = evaluate_role_push(worktree_branch, repo_path=worktree_path)
    if not decision.allowed:
        print(f"  ⚠ git push refused for {worktree_branch}: {decision.reason}")
        return False

    ahead_count = _git_rev_list_count(worktree_path, f"origin/{worktree_branch}..HEAD")
    should_push = bool(
        (ahead_count is not None and ahead_count > 0)
        or (ahead_count is None and force_push)
    )
    if not should_push:
        return False

    role_token = (env or {}).get("GH_TOKEN") or (env or {}).get("GITHUB_TOKEN") or ""
    extra_tokens = [role_token] if role_token else []

    try:
        push_result = subprocess.run(
            ["git", "-C", worktree_path, "push", "origin", worktree_branch],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
    except FileNotFoundError:
        print(f"  ⚠ git push skipped for {worktree_branch}: git binary not available")
        return False
    except Exception as exc:
        print(f"  ⚠ git push skipped for {worktree_branch}: {redact_tokens(str(exc), extra_tokens)}")
        return False

    if push_result.returncode != 0:
        stderr = redact_tokens((push_result.stderr or "").strip(), extra_tokens)
        print(
            f"  ⚠ git push failed for {worktree_branch}: "
            f"{stderr[:200] if stderr else 'unknown error'}"
        )
        return False

    if role_token and os.path.isdir(os.path.join(worktree_path, ".synlynk")):
        try:
            role = (env or {}).get("SYNLYNK_GH_ROLE") or "dev"
            head_sha = (git_state or {}).get("head_sha") or _resolve_head_sha_from_git_dir(worktree_path)
            record_role_push_audit(
                role=role,
                branch=decision.branch,
                head_sha=head_sha,
                repo_path=worktree_path,
                push_gate=decision.push_gate,
                extra_tokens=extra_tokens,
            )
        except Exception:
            pass

    return True


def _resolve_default_base_branch(worktree_path: Optional[str]) -> Optional[str]:
    """Resolve the repo's default base branch for gh pr create."""
    if not _worktree_path_is_available(worktree_path, "resolve default base branch"):
        return None

    try:
        head_result = subprocess.run(
            ["git", "-C", worktree_path, "symbolic-ref", "refs/remotes/origin/HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        head_result = None

    if head_result and head_result.returncode == 0:
        head_ref = (head_result.stdout or "").strip()
        if head_ref:
            return head_ref.rsplit("/", 1)[-1]

    for candidate in ("origin/unstable", "unstable", "origin/main", "origin/master", "main", "master"):
        try:
            verify_result = subprocess.run(
                ["git", "-C", worktree_path, "rev-parse", "--verify", candidate],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception:
            continue
        if verify_result.returncode == 0 and (verify_result.stdout or "").strip():
            return candidate.rsplit("/", 1)[-1]

    return None


def _resolve_worktree_pr_base_branch(job: dict, worktree_path: str) -> Optional[str]:
    """Resolve the PR base branch for a finalized worktree job.

    Prefer the dispatch-recorded base branch when it still exists in the
    worktree, but normalize the resolved ref to a PR-friendly branch name
    before handing it to `gh pr create`.
    """
    recorded_base = (job or {}).get("base_branch")
    if recorded_base:
        try:
            verify_result = subprocess.run(
                [
                    "git",
                    "-C",
                    worktree_path,
                    "rev-parse",
                    "--symbolic-full-name",
                    "--verify",
                    f"{recorded_base}^{{commit}}",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception:
            verify_result = None

        if verify_result and verify_result.returncode == 0:
            resolved_ref = (verify_result.stdout or "").strip()
            if resolved_ref.startswith("refs/heads/"):
                return resolved_ref[len("refs/heads/") :]
            if resolved_ref.startswith("refs/remotes/"):
                remote_relative = resolved_ref[len("refs/remotes/") :]
                return remote_relative.split("/", 1)[-1] if "/" in remote_relative else remote_relative
            if resolved_ref:
                return resolved_ref.rsplit("/", 1)[-1]

    return _resolve_default_base_branch(worktree_path) or "main"


def _worktree_has_no_diff_against_base_branch(job: dict, worktree_path: str) -> bool:
    """Return whether the worktree HEAD matches its resolved base branch."""
    base_branch = _resolve_worktree_pr_base_branch(job, worktree_path)
    if not base_branch:
        return False

    try:
        diff_result = subprocess.run(
            ["git", "-C", worktree_path, "diff", "--quiet", base_branch, "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return False

    return getattr(diff_result, "returncode", None) == 0


def _worktree_matches_recorded_base(worktree_path: str, base_sha: Optional[str]) -> bool:
    """Check HEAD against the commit recorded at dispatch."""
    if not base_sha or not base_sha.strip():
        return False
    try:
        head, base = (
            subprocess.run(
                ["git", "-C", worktree_path, "rev-parse", "--verify", "--end-of-options", ref],
                capture_output=True, text=True, check=False,
            )
            for ref in ("HEAD", f"{base_sha.strip()}^{{commit}}")
        )
    except OSError:
        return False
    return head.returncode == base.returncode == 0 and head.stdout == base.stdout


_SAFE_LOG_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _path_contained_in(base_dir: str, candidate: str) -> Optional[str]:
    """Return the realpath of *candidate* if it resolves inside *base_dir*, else None.

    Guards against a traversal or absolute-path *candidate* escaping *base_dir*
    (gh:#6170 finding 1) -- os.path.join silently discards its first argument
    when the second is absolute, and "../.." segments resolve outward, so the
    containment check must happen on the realpath, not the joined string.
    """
    resolved_base = os.path.realpath(base_dir)
    resolved_candidate = os.path.realpath(candidate)
    if resolved_candidate == resolved_base:
        return resolved_candidate
    if resolved_candidate.startswith(resolved_base + os.sep):
        return resolved_candidate
    return None


def _preserve_job_log_before_worktree_removal(
    worktree_path: str,
    job_id: str,
    job: Optional[dict] = None,
    repo_root: Optional[str] = None,
) -> Optional[str]:
    """Best-effort copy of a job's raw log out of *worktree_path* before removal.

    Dispatch writes the raw per-job log inside the worktree
    (``<worktree>/.synlynk/logs/<job_id>.log``). Deleting a no-op, rejected, or
    stale-hygiene worktree took that log with it, leaving only a 3-line
    ``.summary`` behind (gh:#6168). Copies to a durable per-workspace
    directory -- *repo_root*'s ``.synlynk/logs/`` when given, else the
    cwd-resolved main workspace via ``_daemon_state_path`` -- which is never
    inside the worktree being removed, so it survives cleanup. Sets
    ``job["log_file_durable"]`` (leaving ``log_file``/``log_path`` untouched)
    and best-effort mirrors it to the ``daemon_jobs`` row. A copy failure is
    logged and swallowed: it must never block worktree removal or fail the job.

    *job_id* is caller-supplied and only trusted as a single safe path
    component (gh:#6170 finding 1); a traversal or absolute job_id is
    rejected rather than joined into the fallback candidate path, and the
    durable destination path is likewise verified to stay under its own
    logs directory before anything is copied.
    """
    import shutil

    log_path = (job or {}).get("log_file") or (job or {}).get("log_path")
    if not log_path or not os.path.isfile(log_path):
        logs_dir = os.path.join(worktree_path, ".synlynk", "logs")
        if not job_id or not _SAFE_LOG_JOB_ID_RE.match(job_id):
            return None
        candidate = os.path.join(logs_dir, f"{job_id}.log")
        if _path_contained_in(logs_dir, candidate) is None:
            return None
        log_path = candidate if os.path.isfile(candidate) else None
    if not log_path:
        return None

    try:
        if repo_root:
            central_dir = os.path.join(repo_root, ".synlynk", "logs")
        else:
            from synlynk.daemon import _daemon_state_path

            central_dir = _daemon_state_path("logs")
        central_log = os.path.join(central_dir, os.path.basename(log_path))
        if _path_contained_in(central_dir, central_log) is None:
            return None
        os.makedirs(central_dir, exist_ok=True)
        if os.path.abspath(log_path) != os.path.abspath(central_log):
            shutil.copy2(log_path, central_log)
    except Exception as exc:
        print(f"  ⚠ could not preserve job log before worktree removal: {exc}")
        return None

    # The .exit sidecar is optional: its failure must never hide the durable
    # pointer for an already-copied primary log (gh:#6170 review).
    try:
        if os.path.abspath(log_path) != os.path.abspath(central_log):
            exit_src = log_path + ".exit"
            exit_dest = central_log + ".exit"
            if (
                os.path.isfile(exit_src)
                and not os.path.islink(exit_src)
                and not os.path.islink(exit_dest)
                and _path_contained_in(os.path.dirname(os.path.abspath(log_path)), exit_src)
                is not None
                and _path_contained_in(central_dir, exit_dest) is not None
            ):
                shutil.copy2(exit_src, exit_dest)
    except Exception as exc:
        print(f"  ⚠ could not preserve job log sidecar: {exc}")

    if job is not None:
        job["log_file_durable"] = central_log
    try:
        get_db = _pkg("_get_db")
        if get_db:
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE daemon_jobs SET log_file_durable=? WHERE job_id=?",
                    (central_log, (job or {}).get("id") or job_id),
                )
                conn.commit()
            finally:
                conn.close()
    except Exception:
        pass
    return central_log


def _cleanup_noop_worktree(job: Optional[dict]) -> bool:
    """Remove a no-op worktree after checking its branch and base, allowing dirty sweeps."""
    from synlynk.worktree import WorktreeEntry
    from synlynk.worktree_hygiene import _is_protected_entry

    if not job:
        return False
    worktree_path = job.get("worktree_path")
    if not _worktree_path_is_available(worktree_path, "clean up no-op job"):
        return False

    try:
        status = subprocess.run(
            ["git", "-C", worktree_path, "status", "--short", "--untracked-files=all"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return False
    capability_sweep = (job.get("task_type") or "").strip().lower() in {
        "calibration",
        "calibration_verify",
    }
    if status.returncode != 0 or (status.stdout.strip() and not capability_sweep):
        return False

    try:
        branch = subprocess.run(
            ["git", "-C", worktree_path, "symbolic-ref", "--quiet", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        common_dir = subprocess.run(
            ["git", "-C", worktree_path, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        repo_root = os.path.dirname(common_dir)
    except Exception:
        return False
    if not branch or (job.get("worktree_branch") and branch != job["worktree_branch"]):
        return False
    if _is_protected_entry(WorktreeEntry(path=worktree_path, branch=branch)):
        return False

    base_sha = (job.get("base_sha") or "").strip()
    if not base_sha:
        return False
    if not _worktree_matches_recorded_base(worktree_path, base_sha):
        try:
            ancestry = subprocess.run(
                ["git", "-C", repo_root, "merge-base", "--is-ancestor", base_sha, "origin/main"],
                capture_output=True, text=True, check=False,
            )
            if ancestry.returncode != 0:
                return False
            diff = subprocess.run(
                ["git", "-C", worktree_path, "diff", "--quiet", "origin/main", "HEAD"],
                capture_output=True, text=True, check=False,
            )
        except OSError:
            return False
        if diff.returncode != 0:
            return False

    # Keep completion diagnostics accessible after deleting their containing
    # worktree (gh:#6168) -- best-effort; a copy failure must not block cleanup.
    _preserve_job_log_before_worktree_removal(worktree_path, job.get("id", ""), job)

    remove_command = ["git", "-C", repo_root, "worktree", "remove"]
    if capability_sweep:
        remove_command.append("--force")
    remove_command.append(worktree_path)
    removed = subprocess.run(
        remove_command,
        capture_output=True,
        text=True,
        check=False,
    )
    if removed.returncode != 0:
        print(f"  ⚠ no-op worktree cleanup failed for {worktree_path}: {(removed.stderr or '').strip()}")
        return False

    try:
        from synlynk.worktree_lease import release_worktree_lease

        release_worktree_lease(worktree_path)
    except Exception:
        pass
    print(f"  🧹 removed no-op worktree; kept branch {branch}")
    return True


def _role_gh_env_for_job(job: dict) -> dict:
    """Env for parent-process `gh` so auto-PR uses the role App, not host keyring (#1436)."""
    env = os.environ.copy()
    host_tokens = {
        key: env[key]
        for key in ("GH_TOKEN", "GITHUB_TOKEN")
        if key in env
    }
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    role = (
        job.get("role")
        or job.get("resolved_agent_role")
        or job.get("agent_role")
        or job.get("charter_role")
    )
    if not role:
        if _host_gh_auth_allowed():
            env.update(host_tokens)
        return env
    try:
        from synlynk.dispatch import (
            _gh_write_allow_host_auth,
            _isolated_gh_config_dir,
            _resolve_dispatch_gh_token,
        )
    except Exception:
        if _host_gh_auth_allowed():
            env.update(host_tokens)
        return env
    token = _resolve_dispatch_gh_token(str(role))
    if not token:
        if _gh_write_allow_host_auth():
            env.update(host_tokens)
        return env
    env["GH_TOKEN"] = token
    env["GITHUB_TOKEN"] = token
    env["GH_CONFIG_DIR"] = _isolated_gh_config_dir()
    return env


def _host_gh_auth_allowed() -> bool:
    """Return whether explicit host GitHub auth opt-in permits ambient tokens."""
    try:
        from synlynk.dispatch import _gh_write_allow_host_auth
    except Exception:
        return False
    return _gh_write_allow_host_auth()


def _publish_coordinated_pr(build_attempt_id, create_args, gh_env, worktree_path):
    from contextlib import closing

    from synlynk import coordinator
    from synlynk.effects_journal import Refused, run_managed_pr

    with closing(_pkg("_get_db")()) as conn:
        identity = coordinator.claim_publication(conn, build_attempt_id)
        if identity is None:
            raise Refused("No current coordinated publication attempt")
        create_result = None

        def gh(args, *, capture_output):
            nonlocal create_result
            result = subprocess.run(
                ["gh", *args], capture_output=True, text=True, check=False,
                env=gh_env, cwd=worktree_path, timeout=60,
            )
            if not capture_output:
                create_result = result
            return result

        def git(args):
            return subprocess.run(
                ["git", *args], capture_output=True, text=True, check=True,
                cwd=worktree_path, timeout=60,
            ).stdout

        try:
            run_managed_pr(conn, *identity, create_args[1:], gh, git=git)
            return create_result
        finally:
            coordinator.complete(conn, *identity)


def _maybe_open_worktree_pr(job: dict, worktree_path: str, worktree_branch: Optional[str]) -> Optional[int]:
    """Opens a PR for a finalized worktree if one does not already exist."""
    if not worktree_path or not worktree_branch:
        return

    is_review_task = job.get("task_type") == "review"
    task_text = str(job.get("task") or "").lower()
    is_merge_task = "gh pr merge" in task_text or "squash-merge github pr" in task_text
    recorded_base = (job or {}).get("base_branch")
    is_non_default_base = bool(
        recorded_base
        and recorded_base not in ("main", "master", "unstable", "staging", "origin/main", "origin/master", "origin/unstable", "origin/staging")
    )
    is_empty_gh_write_worktree = (
        (job.get("requires_gh_write") or is_non_default_base)
        and _worktree_has_no_diff_against_base_branch(job, worktree_path)
    )
    skip_pr_phrases = (
        "do not start a separate pull request",
        "do not open a pull request",
        "do not open a pr",
        "push to the existing",
        "push to existing",
        "no separate pr",
        "no pull request",
        "do not create a pr",
        "do not create a pull request",
    )
    has_skip_phrase = any(phrase in task_text for phrase in skip_pr_phrases)

    if is_review_task or is_merge_task or is_empty_gh_write_worktree or has_skip_phrase:
        reason = "review" if is_review_task else ("merge" if is_merge_task else ("empty-worktree" if is_empty_gh_write_worktree else "task-instruction"))
        print(
            f"  ⚠ skipping automatic PR creation for {worktree_branch}: "
            f"job is {reason} (task_type={job.get('task_type') or 'none'}, "
            f"requires_gh_write={bool(job.get('requires_gh_write'))})"
        )
        return

    detect_remote_owner_repo = _pkg("detect_remote_owner_repo")
    if not detect_remote_owner_repo:
        return

    owner, repo = detect_remote_owner_repo()
    if not owner or not repo:
        return

    repo_slug = f"{owner}/{repo}"
    gh_env = _role_gh_env_for_job(job)
    try:
        from synlynk.dispatch import _gh_write_allow_host_auth
        allow_host = _gh_write_allow_host_auth()
    except Exception:
        allow_host = False
    if not (gh_env or {}).get("GH_TOKEN") and not allow_host:
        print(
            f"  ⚠ skipping automatic PR creation for {worktree_branch}: "
            "no role App token (refusing host gh). "
            "Set SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=1 to override."
        )
        return
    host_auth = not (gh_env or {}).get("GH_TOKEN") and allow_host
    if host_auth:
        from synlynk.gh_shim import record_host_auth_gh_call

    try:
        list_args = [
            "gh", "pr", "list",
            "--repo", repo_slug,
            "--head", worktree_branch,
            "--json", "number",
        ]
        if host_auth:
            record_host_auth_gh_call(list_args[1:], env=gh_env)
        list_result = subprocess.run(
            list_args,
            capture_output=True,
            text=True,
            check=False,
            env=gh_env,
        )
    except FileNotFoundError:
        print(f"  ⚠ gh pr list skipped for {worktree_branch}: gh binary not available")
        return
    except Exception as exc:
        print(f"  ⚠ gh pr list skipped for {worktree_branch}: {exc}")
        return

    if list_result.returncode != 0:
        stderr = (list_result.stderr or "").strip()
        print(
            f"  ⚠ gh pr list failed for {worktree_branch}: "
            f"{stderr[:200] if stderr else 'unknown error'}"
        )
        return

    try:
        existing_prs = json.loads(list_result.stdout or "[]")
    except json.JSONDecodeError:
        print(f"  ⚠ gh pr list returned invalid JSON for {worktree_branch}; skipping PR creation")
        return

    if existing_prs:
        return existing_prs[0].get("number")

    def resolve_ref(ref: str) -> str:
        result = subprocess.run(
            ["git", "-C", worktree_path, "rev-parse", "--verify", ref],
            capture_output=True, text=True, check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    try:
        open_pr_args = [
            "gh", "pr", "list", "--repo", repo_slug, "--state", "open",
            "--limit", "1000", "--json", "number,headRefOid,headRefName",
        ]
        if host_auth:
            record_host_auth_gh_call(open_pr_args[1:], env=gh_env)
        open_pr_result = subprocess.run(
            open_pr_args, capture_output=True, text=True, check=True, env=gh_env,
        )
        open_prs = json.loads(open_pr_result.stdout)
        if open_prs:
            head = resolve_ref("HEAD")
            head_tree = resolve_ref("HEAD^{tree}")
            if not head or not head_tree:
                raise ValueError("could not resolve worktree HEAD or tree")
            for pr in open_prs:
                oid = pr["headRefOid"]
                if oid == head or resolve_ref(f"{oid}^{{tree}}") == head_tree:
                    print(f"  Reusing PR #{pr['number']} ({pr['headRefName']}) for {worktree_branch}")
                    return pr["number"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        print(f"  Cross-branch PR lookup failed for {worktree_branch}: {exc}")

    task_line = _task_summary_line(job.get("task") or "")
    title = _commit_subject_for_job(job)
    body = (
        f"Auto-finalized by synlynk for job `{job.get('id', 'job-unknown')}`.\n\n"
        f"Task: {task_line}\n\n"
        f"This PR was created automatically by synlynk, not hand-written.\n"
    )
    base_branch = _resolve_worktree_pr_base_branch(job, worktree_path)
    try:
        create_args = [
            "gh", "pr", "create",
            "--repo", repo_slug,
            "--base", base_branch,
            "--head", worktree_branch,
            "--title", title,
            "--body", body,
        ]
        if host_auth:
            record_host_auth_gh_call(create_args[1:], env=gh_env)
        if build_attempt_id := job.get("coordination_attempt_id"):
            create_result = _publish_coordinated_pr(build_attempt_id, create_args, gh_env, worktree_path)
        else:
            create_result = subprocess.run(
                create_args, capture_output=True, text=True, check=False, env=gh_env,
            )
    except FileNotFoundError:
        print(f"  ⚠ gh pr create skipped for {worktree_branch}: gh binary not available")
        return
    except Exception as exc:
        if job.get("coordination_attempt_id"):
            job["coordination_publish_error"] = str(exc)
        print(f"  ⚠ gh pr create skipped for {worktree_branch}: {exc}")
        return

    if create_result.returncode != 0:
        stderr = (create_result.stderr or "").strip()
        print(
            f"  ⚠ gh pr create failed for {worktree_branch}: "
            f"{stderr[:200] if stderr else 'unknown error'}"
        )
        return None

    stdout = (create_result.stdout or "").strip()
    try:
        pr_number = int(stdout.rstrip("/").rsplit("/", 1)[-1])
    except (ValueError, IndexError):
        pr_number = None
    return pr_number


def _resolve_finalize_worktree_branch(job: dict, worktree_path: str) -> Optional[str]:
    """Prefer the worktree's actual current branch over the pre-recorded dispatch name.

    Agents commonly check out a human-readable branch mid-task (e.g. fix/foo). When
    that happens, push/PR must target the real branch — not the stale
    dispatch/<agent>/<job_id> name recorded at spawn. Detached HEAD (empty
    ``git branch --show-current``) falls back to the recorded worktree_branch.
    Updates job['worktree_branch'] in place when the actual branch differs so
    subsequent job-store persistence reports the real branch.
    """
    recorded = job.get("worktree_branch") if job else None
    actual = None
    try:
        result = subprocess.run(
            ["git", "-C", worktree_path, "branch", "--show-current"],
            capture_output=True,
            text=True,
            check=False,
        )
        actual = (result.stdout or "").strip() or None
    except Exception:
        actual = None
    if actual:
        if job is not None and actual != recorded:
            job["worktree_branch"] = actual
        return actual
    return recorded


def _record_gh_write_pr_effect(job: dict, pr_number: int) -> None:
    """Persist the PR opened by a job as its GitHub write effect.

    ``gh_write_target`` starts as the dispatch seed (often an issue number),
    but automatic PR creation is the actual effect that must be verified.
    Keep both the flat-file job and daemon row aligned before reconciliation.
    """
    if not job.get("requires_gh_write") or pr_number is None:
        return

    target = f"pr:{pr_number}"
    job["gh_write_target"] = target
    job["gh_write_expect"] = "pr_open"
    get_db = _pkg("_get_db")
    if not get_db:
        return
    conn = get_db()
    try:
        conn.execute(
            "UPDATE daemon_jobs SET gh_write_target=?, gh_write_expect=? WHERE job_id=?",
            (target, "pr_open", job.get("id", "")),
        )
        conn.commit()
    finally:
        conn.close()


def _finalize_completed_worktree_job(job: dict, git_state: Optional[dict]) -> None:
    """Best-effort git finalization for a completed job with genuine work."""
    # Always purge nested product state.db under the job worktree (fleet nested_state).
    worktree_path = (job or {}).get("worktree_path")
    if _worktree_path_is_available(worktree_path, "purge nested product state"):
        try:
            from synlynk.fleet import purge_nested_product_state_under

            n = purge_nested_product_state_under(worktree_path)
            if n:
                print(f"  🧹 purged {n} nested product state file(s) under {worktree_path}")
        except Exception:
            pass

    if not job or not git_state:
        return

    if not _job_has_real_work_landed(git_state):
        _cleanup_noop_worktree(job)
        return

    worktree_path = job.get("worktree_path")
    if not _worktree_path_is_available(worktree_path, "finalize completed job"):
        return

    # Re-derive from the live worktree so push/PR follow wherever the harness committed.
    worktree_branch = _resolve_finalize_worktree_branch(job, worktree_path)
    if not worktree_branch:
        return

    dirty_paths = []
    if git_state.get("dirty"):
        dirty_paths = _collect_worktree_status_paths(worktree_path)
        safe_paths = [path for path in dirty_paths if not _is_autocommit_excluded(path)]
        if safe_paths:
            try:
                add_result = subprocess.run(
                    ["git", "-C", worktree_path, "add", "-A", "--", *safe_paths],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            except FileNotFoundError:
                print(f"  ⚠ git add skipped for {worktree_branch}: git binary not available")
                return
            except Exception as exc:
                print(f"  ⚠ git add skipped for {worktree_branch}: {exc}")
                return

            if add_result.returncode != 0:
                stderr = (add_result.stderr or "").strip()
                print(
                    f"  ⚠ git add failed for {worktree_branch}: "
                    f"{stderr[:200] if stderr else 'unknown error'}"
                )
                return

        for excluded in _AUTOCOMMIT_EXCLUDED_PATHS:
            try:
                subprocess.run(
                    ["git", "-C", worktree_path, "reset", "--", excluded],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            except Exception:
                pass

    try:
        staged_result = subprocess.run(
            ["git", "-C", worktree_path, "diff", "--cached", "--quiet"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        staged_result = None

    created_commit = False
    if staged_result is not None and staged_result.returncode != 0:
        try:
            commit_result = subprocess.run(
                [
                    "git",
                    "-C",
                    worktree_path,
                    "commit",
                    "-m",
                    _commit_subject_for_job(job),
                    "-m",
                    _AUTOCOMMIT_TRAILER,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError:
            print(f"  ⚠ git commit skipped for {worktree_branch}: git binary not available")
            return
        except Exception as exc:
            print(f"  ⚠ git commit skipped for {worktree_branch}: {exc}")
            return

        if commit_result.returncode != 0:
            stderr = (commit_result.stderr or "").strip()
            print(
                f"  ⚠ git commit failed for {worktree_branch}: "
                f"{stderr[:200] if stderr else 'unknown error'}"
            )
            return
        created_commit = True

    if created_commit or git_state.get("remote_has_activity") or git_state.get("commits_ahead", 0):
        _push_worktree_branch_if_needed(
            worktree_path,
            worktree_branch,
            git_state,
            force_push=created_commit or git_state.get("commits_ahead", 0) > 0,
            env=_role_gh_env_for_job(job),
        )
        if job.get("scope_paths") and not job.get("requires_gh_write"):
            print(
                f"  ⚠ scope-declared job {job.get('id', '')}: skipping automatic PR creation "
                f"(pass --requires-gh-write to allow)"
            )
        else:
            pr_number = _maybe_open_worktree_pr(job, worktree_path, worktree_branch)
            if job.get("coordination_publish_error"):
                job["status"] = "coordination_publish_blocked"
            if pr_number is not None:
                _record_gh_write_pr_effect(job, pr_number)
                conn = _pkg("_get_db")()
                conn.execute(
                    "UPDATE capability_ratings SET pr_number=? WHERE story_id=?",
                    (pr_number, job.get("story_id", "")),
                )
                conn.commit()
                conn.close()


def _apply_dispatch_gate(job: dict) -> None:
    """Runs the configured gate suite in job's worktree; downgrades status on failure.

    Instruction receipts are checked before unattended completion so an untrusted
    job cannot be finalized for an automatic merge.  A non-empty
    ``instruction_receipt_waiver`` is the explicit operator waiver path.
    Also flags STALE_BASE when the job's stacked base branch has advanced since dispatch.
    """
    if job.get("status") != "completed":
        return

    expected_version = job.get("expected_instruction_version")
    receipt_status = job.get("instruction_receipt")
    waived = bool(job.get("instruction_receipt_waived") or job.get("instruction_receipt_waiver"))
    if not _instruction_receipt_is_trusted(receipt_status, expected_version, waived=waived):
        job["status"] = "instruction_receipt_untrusted"
        job["instruction_receipt_gate"] = "waived" if waived else "blocked"
        print(
            f"  ⚠ job {job.get('id', '')} instruction receipt is untrusted "
            f"(status={receipt_status!r}, expected={expected_version!r}) "
            "— unattended completion/merge blocked"
        )
        return
    load_config_fn = _pkg("load_config")
    config = load_config_fn() if load_config_fn else {}
    dispatch_cfg = config.get("dispatch") or {}
    gate_suite_cmd = dispatch_cfg.get("gate_suite_cmd", "")
    if gate_suite_cmd:
        run_gate = _pkg("_run_dispatch_gate")
        if run_gate:
            if "gate_suite_timeout_seconds" in dispatch_cfg:
                try:
                    sig = inspect.signature(run_gate)
                except (TypeError, ValueError):
                    sig = None
                if sig is not None and (
                    "timeout" in sig.parameters
                    or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD
                        for p in sig.parameters.values()
                    )
                ):
                    suite_result = run_gate(
                        job,
                        gate_suite_cmd,
                        timeout=dispatch_cfg.get("gate_suite_timeout_seconds"),
                    )
                else:
                    suite_result = run_gate(job, gate_suite_cmd)
            else:
                suite_result = run_gate(job, gate_suite_cmd)
            if suite_result is not None:
                suite_result["ran_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                job["suite_result"] = suite_result
                if suite_result.get("failed", 0) > 0:
                    job["status"] = "needs_fix"
                    reason = suite_result.get("reason")
                    reason_suffix = f" ({reason})" if reason else ""
                    print(
                        f"  ⚠ gate suite failed for job {job.get('id', '')}{reason_suffix}: "
                        f"{suite_result['failed']} failed, {suite_result['passed']} passed "
                        f"— status downgraded to needs_fix"
                    )

    if job.get("status") == "completed":
        check_fresh = _pkg("_check_dispatch_base_still_fresh")
        if check_fresh and not check_fresh(job):
            job["status"] = "stale_base"
            print(
                f"  ⚠ job {job.get('id', '')}'s base branch '{job.get('base_branch')}' "
                f"has advanced since dispatch — status set to stale_base "
                f"(re-dispatch fresh rather than force-merging)"
            )


def _job_cost_usd(
    agent: str,
    in_tokens: int,
    out_tokens: int,
    model_version: Optional[str] = None,
    cache_read_tokens: int = 0,
) -> float:
    from synlynk.costs import api_equivalent_usd
    return api_equivalent_usd(
        agent, in_tokens, out_tokens, cache_read_tokens, model=model_version or "unknown",
    )


def _task_sha256_and_preview(task: Optional[str]) -> tuple:
    """Returns (task_sha256, task_preview) for a task string, or (None, None) if task is falsy."""
    if not task:
        return None, None
    task_sha256 = hashlib.sha256(task.encode("utf-8")).hexdigest()
    collapsed = " ".join(task.split())
    task_preview = collapsed[:200]
    return task_sha256, task_preview


def _retry_internal_timeout_job(job: dict, jobs: list, git_state: Optional[dict]) -> bool:
    """Re-dispatches a clean internal-timeout job when it is still retryable."""
    if not git_state:
        return False
    if _job_has_real_work_landed(git_state):
        return False

    retry_count = _job_retry_count(job)
    if retry_count >= _HARNESS_INTERNAL_TIMEOUT_RETRY_CAP:
        return False

    dispatch = _pkg("dispatch_agent")
    if not dispatch:
        return False

    retry_job = dispatch(
        job.get("agent", ""),
        job.get("task", ""),
        story_id=job.get("story_id") or None,
        create_story=True,
        force_agent=True,
        context_mode=job.get("context_mode"),
        cycle=job.get("cycle", "work"),
    )
    if not isinstance(retry_job, dict):
        return False

    retry_job["retry_count"] = retry_count + 1
    jobs.append(retry_job)
    return True

def _git_is_ancestor(worktree_path: str, ancestor: str, descendant: str) -> bool:
    try:
        result = subprocess.run(
            ["git", "-C", worktree_path, "merge-base", "--is-ancestor", ancestor, descendant],
            capture_output=True, text=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _invoke_worktree_git_inspector(
    inspector,
    worktree_path,
    branch,
    started_at,
    task=None,
    base_sha=None,
):
    """Call a git inspector with only the positional args it accepts.

    Reconciliation tests stub inspectors at the historical 3- or 4-argument
    shape. The real inspector also takes the dispatch ``base_sha`` (gh:#2245).
    """
    args = [worktree_path, branch, started_at, task, base_sha]
    try:
        sig = inspect.signature(inspector)
    except (TypeError, ValueError):
        return inspector(worktree_path, branch, started_at)
    if any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()):
        return inspector(*args)
    positional = [
        p for p in sig.parameters.values()
        if p.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    return inspector(*args[:len(positional)])


def _resolve_job_diff_base(worktree_path: Optional[str], base_sha: Optional[str] = None) -> Optional[str]:
    """Return the commit that bounds files changed by this job.

    ``base_sha`` is HEAD at dispatch. Diffing only against merge-base(HEAD,
    origin/main) counts commits that were already on a stacked parent branch
    (gh:#2245). When recorded ``base_sha`` is an ancestor of that mainline
    merge-base, mainline is closer to HEAD and upstream commits must stay out
    of the job diff (job-09064300).
    """
    if not worktree_path:
        return None
    resolve_mainline = _pkg("_resolve_worktree_base_commit")
    mainline = None
    if resolve_mainline:
        mainline = (resolve_mainline(worktree_path) or {}).get("base_commit")
    recorded = (base_sha or "").strip() or None
    # No recorded dispatch base: keep the historical mainline merge-base.
    # Ancestor probes here would change command traces and hide a feature
    # branch's own commits when this checkout *is* main.
    if not recorded:
        return mainline
    if recorded:
        try:
            parsed = subprocess.run(
                ["git", "-C", worktree_path, "rev-parse", "--verify", f"{recorded}^{{commit}}"],
                capture_output=True, text=True, check=False, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            parsed = None
        if not parsed or parsed.returncode != 0:
            recorded = None
        else:
            recorded = (parsed.stdout or "").strip() or None
    if recorded and not _git_is_ancestor(worktree_path, recorded, "HEAD"):
        recorded = None
    # merge-base(HEAD, main) is HEAD when this branch *is* main. That is not
    # a floor: it would hide the job's own commits. Only a mainline commit
    # strictly behind HEAD can exclude upstream commits that landed after the
    # recorded dispatch base (job-09064300).
    if mainline and _git_is_ancestor(worktree_path, "HEAD", mainline):
        mainline = None
    if recorded and mainline and _git_is_ancestor(worktree_path, recorded, mainline):
        return mainline
    return recorded or mainline


def _inspect_worktree_git_state(
    worktree_path: Optional[str],
    worktree_branch: Optional[str] = None,
    started_at: Optional[str] = None,
    task: Optional[str] = None,
    base_sha: Optional[str] = None,
) -> Optional[dict]:
    """Returns git evidence for a worktree, or None when it is unavailable."""
    if not _worktree_path_is_available(worktree_path, "inspect git state"):
        return None

    try:
        status_result = subprocess.run(
            ["git", "-C", worktree_path, "status", "--short"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return None

    dirty = bool((status_result.stdout or "").strip())
    commits_ahead = 0
    base_ref = None
    base_commit = None
    if base_sha:
        base_commit = _resolve_job_diff_base(worktree_path, base_sha)
        if base_commit:
            base_ref = "dispatch-base"
    else:
        resolve_base = _pkg("_resolve_worktree_base_commit")
        base_info = resolve_base(worktree_path) if resolve_base else None
        if base_info:
            base_commit = base_info.get("base_commit")
            base_ref = base_info.get("base_ref")
    if base_commit:
        try:
            ahead_result = subprocess.run(
                ["git", "-C", worktree_path, "rev-list", "--count", f"{base_commit}..HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception:
            ahead_result = None

        if ahead_result and ahead_result.returncode == 0:
            try:
                commits_ahead = int((ahead_result.stdout or "0").strip() or "0")
            except ValueError:
                commits_ahead = 0

    remote_branch_has_activity = False
    remote_branch_ref = None
    remote_branch_commit_count = 0
    remote_branch_files_touched = []
    if not dirty and commits_ahead == 0:
        remote_branches = [worktree_branch] + _task_referenced_branches(task)
        seen_branches = set()
        remote_states = []
        for branch in remote_branches:
            if not branch or branch in seen_branches:
                continue
            seen_branches.add(branch)
            remote_state = _inspect_origin_branch_activity(worktree_path, branch, started_at)
            if remote_state:
                remote_states.append(remote_state)
        active_remote_states = [state for state in remote_states if state["remote_has_activity"]]
        if active_remote_states:
            remote_branch_has_activity = True
            remote_branch_ref = active_remote_states[0]["remote_ref"]
            remote_branch_commit_count = sum(state["remote_commit_count"] for state in active_remote_states)
            remote_branch_files_touched = sorted({
                path
                for state in active_remote_states
                for path in state["remote_files_touched"]
            })

    changed_files = []
    if base_commit:
        try:
            diff_result = subprocess.run(
                ["git", "-C", worktree_path, "diff", "--name-only", f"{base_commit}..HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception:
            diff_result = None
        if diff_result is not None and diff_result.returncode == 0:
            changed_files.extend(p for p in (diff_result.stdout or "").splitlines() if p)
    if dirty:
        changed_files.extend(_collect_worktree_status_paths(worktree_path))

    return {
        "worktree_path": worktree_path,
        "dirty": dirty,
        "commits_ahead": commits_ahead,
        "base_ref": base_ref,
        "base_commit": base_commit,
        "has_activity": dirty or commits_ahead > 0,
        "remote_ref": remote_branch_ref,
        "remote_commit_count": remote_branch_commit_count,
        "remote_files_touched": remote_branch_files_touched,
        "remote_has_activity": remote_branch_has_activity,
        "changed_files": sorted(set(changed_files)),
    }


_DEFAULT_INSPECT_WORKTREE_GIT_STATE = _inspect_worktree_git_state


def _worktree_git_state_inspector():
    """Resolve the inspector while honoring local and package-level overrides."""
    local_inspector = _inspect_worktree_git_state
    if local_inspector is not _DEFAULT_INSPECT_WORKTREE_GIT_STATE:
        return local_inspector
    return _pkg("_inspect_worktree_git_state") or local_inspector


def _inspect_origin_branch_activity(
    worktree_path: Optional[str],
    worktree_branch: Optional[str],
    started_at: Optional[str],
) -> Optional[dict]:
    """Returns commit/file evidence for origin/<branch> activity since started_at."""
    if (not _worktree_path_is_available(worktree_path, "inspect origin branch activity")
            or not worktree_branch or not started_at):
        return None

    remote_ref = f"origin/{worktree_branch}"

    try:
        commit_result = subprocess.run(
            ["git", "-C", worktree_path, "log", "--since", started_at, "--format=%H", remote_ref],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return None

    if commit_result.returncode != 0:
        return None

    commits = [line.strip() for line in (commit_result.stdout or "").splitlines() if line.strip()]
    files_touched = []
    if commits:
        try:
            files_result = subprocess.run(
                [
                    "git",
                    "-C",
                    worktree_path,
                    "log",
                    "--since",
                    started_at,
                    "--name-only",
                    "--pretty=format:",
                    remote_ref,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception:
            files_result = None

        if files_result and files_result.returncode == 0:
            seen = set()
            for path in (files_result.stdout or "").splitlines():
                path = path.strip()
                if not path or path in seen:
                    continue
                seen.add(path)
                files_touched.append(path)

    return {
        "remote_ref": remote_ref,
        "remote_commit_count": len(commits),
        "remote_files_touched": sorted(files_touched),
        "remote_has_activity": bool(commits),
    }

def _count_dispatch_rework(story_id: str) -> int:
    """Counts completed jobs for this story_id — each represents one dispatch cycle."""
    if not story_id:
        return 0
    jobs = _load_jobs()
    return sum(1 for j in jobs
               if j.get("story_id") == story_id and j.get("status") == "completed")

def _extract_micro_rework(log_text: str) -> int:
    """Counts sub-task retry signals in harness log output."""
    patterns = [r"retrying step", r"retry attempt", r"re-trying", r"attempt \d+"]
    count = 0
    for pat in patterns:
        count += len(re.findall(pat, log_text, re.IGNORECASE))
    return count

def _count_tool_calls(log_text: str) -> int:
    """Counts coarse tool-call markers in captured harness output."""
    patterns = ("Tool:", "Running tool", "function_call", "tool_use")
    return sum(log_text.count(pattern) for pattern in patterns)

def _ensure_role_dispatch_story(conn, org_role: str, story_id: str) -> None:
    """Lazily seeds the synthetic per-org-role story row (Phase 2 role-dispatch learning).

    Mirrors _seed_capability_ledger_from_baseline's INSERT OR IGNORE pattern in
    capability_sweep.py — idempotent, safe under concurrent dispatches for the same role.
    Role-dispatch capability signal is intentionally coarse (discipline="general" for every
    role) rather than discipline-aware; real story_id-based dispatches keep their own
    discipline value untouched.
    """
    conn.execute(
        "INSERT OR IGNORE INTO stories "
        "(story_id, title, engg_domain, discipline, org_domain, industry, phase, role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            story_id,
            f"Role-dispatch capability signal ({org_role}) — synthetic, not a real story",
            "general",
            "general",
            "general",
            "general",
            "build",
            org_role,
        ),
    )
    conn.commit()

def _write_capability_rating(job: dict, log_text: str) -> None:
    """Writes a capability_ratings row for a completed job."""
    story_id = job.get("story_id", "")
    org_role = None
    if not story_id:
        org_role = job.get("resolved_agent_role") or ""
        if not org_role:
            return
        from synlynk._constants import _role_dispatch_story_id
        story_id = _role_dispatch_story_id(org_role)

    conn = _pkg("_get_db")()
    if org_role:
        _ensure_role_dispatch_story(conn, org_role, story_id)
    exists = conn.execute("SELECT 1 FROM stories WHERE story_id=?", (story_id,)).fetchone()
    if not exists:
        conn.close()
        return

    agent = job.get("agent", "unknown")
    requested_harness = job.get("requested_harness") or agent
    if agent not in HARNESS_CAPABILITY_BASELINES:
        conn.close()
        known_agents = ", ".join(sorted(HARNESS_CAPABILITY_BASELINES))
        raise ValueError(
            f"Refusing capability rating write for unregistered agent {agent!r}. "
            f"Known agents: {known_agents}"
        )
    # Tier 1 only — synlynk-meta header, no config fallback (agent=None prevents Tier 3 contamination)
    tier1_completion = _pkg("extract_model_version")(log_text, agent=None)
    model_at_dispatch = job.get("model_at_dispatch", "unknown")
    # Tier 3: config default — used only as last resort label, never for split_model detection
    tier3_config = _pkg("extract_model_version")("", agent=agent)

    # Resolve hierarchy: Tier 1 > Tier 2 (live dispatch probe) > Tier 3 (config default)
    if tier1_completion != "unknown":
        model_at_completion = tier1_completion
        model_version = tier1_completion
    elif model_at_dispatch != "unknown":
        model_at_completion = model_at_dispatch
        model_version = model_at_dispatch
    else:
        model_at_completion = tier3_config
        model_version = tier3_config

    # Only flag split_model when BOTH Tier 1 and Tier 2 are concretely known and differ
    split_model = 1 if (
        tier1_completion != "unknown"
        and model_at_dispatch != "unknown"
        and tier1_completion != model_at_dispatch
    ) else 0

    signals = _pkg("_extract_auto_signals")(
        log_text,
        started_at=job.get("started_at"),
        ended_at=job.get("ended_at"),
        exit_code=job.get("exit_code"),
        worktree_path=job.get("worktree_path"),
        worktree_branch=job.get("worktree_branch"),
    )
    engg_domain = _pkg("_infer_engg_domain")(log_text)
    dispatch_rework = job.get("dispatch_rework", 0)
    micro_rework = job.get("micro_rework", 0)

    story_row = conn.execute(
        "SELECT engg_domain, discipline, org_domain, role, stage, industry, phase, stack_tags "
        "FROM stories WHERE story_id=?",
        (story_id,)
    ).fetchone()
    if not story_row:
        conn.close()
        return
    story_engg_domain, story_discipline, org_domain, role, stage, industry, phase, stack_tags = story_row
    if not org_role:
        from synlynk.db import _normalize_capability_tags
        story_discipline, org_domain, role, stage = _normalize_capability_tags(
            story_engg_domain,
            org_domain,
            discipline=story_discipline,
            role=role,
            stage=stage,
        )
    engg_domain = story_discipline or engg_domain

    weighted_sum, total_weight = 0.0, 0.0
    if signals["test_pass_rate"] is not None:
        weighted_sum += signals["test_pass_rate"] * 10 * 0.30
        total_weight += 0.30
    if signals["build_success"] is not None:
        weighted_sum += (10.0 if signals["build_success"] else 0.0) * 0.25
        total_weight += 0.25
    if signals.get("pr_review_cycles") is not None:
        pr_review_score = max(0.0, 10.0 - min(float(signals["pr_review_cycles"]) * 2.0, 10.0))
        weighted_sum += pr_review_score * 0.15
        total_weight += 0.15
    if signals.get("verified_by_ci") is not None:
        weighted_sum += (10.0 if signals["verified_by_ci"] else 0.0) * 0.15
        total_weight += 0.15
    rework_penalty = min(dispatch_rework * 2.0, 10.0)
    weighted_sum += max(0.0, 10.0 - rework_penalty) * 0.15
    total_weight += 0.15
    quality_auto = (weighted_sum / total_weight) if total_weight else 5.0

    # Anti-gaming: cap quality_auto at 5.0 when < 3 tests ran with perfect pass rate.
    test_count = signals.get("test_count")
    if (signals["test_pass_rate"] == 1.0
            and test_count is not None
            and test_count < 3):
        quality_auto = min(quality_auto, 5.0)

    # Check for verifier meta block — upgrades signal_source from 'auto' to 'verifier'
    verifier_meta = _pkg("extract_verifier_meta")(log_text)
    if verifier_meta:
        signal_source = "verifier"
        quality = (quality_auto * 0.15) + (verifier_meta["quality"] * 0.85)
        verifier_model = verifier_meta.get("verifier_model")
        verifier_agent_val = agent
        correct = 0 if verifier_meta.get("correct") is False else 1
    else:
        signal_source = "auto"
        quality = quality_auto
        verifier_model = None
        verifier_agent_val = None
        # Auto: infer correctness from build success (default 1 if unknown)
        correct = 1 if signals.get("build_success") is not False else 0

    sig_payload = {
        "story_id": story_id, "agent": agent, "model_version": model_version,
        "quality": quality, "quality_auto": quality_auto,
        "signal_source": signal_source, "engg_domain": engg_domain,
    }
    ed25519_sig = _pkg("_sign_capability_rating")(sig_payload)

    raw_task_type = (job.get("task_type") or "").strip()
    job_id = job.get("id") or job.get("job_id")
    if not raw_task_type and job_id:
        try:
            dj_row = conn.execute(
                "SELECT task_type, type_id FROM daemon_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()
            if dj_row:
                raw_task_type = (dj_row[0] or dj_row[1] or "").strip()
        except sqlite3.OperationalError:
            pass
    from synlynk.routing import valid_task_types
    task_type = raw_task_type if raw_task_type in valid_task_types() else None

    gateway = "native"
    if job.get("accounting_route"):
        agent, gateway, model_version = job["accounting_route"]

    insert_rating_sql = """INSERT INTO capability_ratings
           (story_id, agent, model_version, model_at_dispatch, model_at_completion, split_model,
            engg_domain, discipline, org_domain, role, stage, stack_tags, industry, phase,
            signal_source, quality, quality_auto,
            verifier_agent, verifier_model,
            test_pass_rate, build_success,
            dispatch_rework, micro_rework, pr_review_cycles,
            duration_vs_estimate, verified_by_ci, correct, ed25519_sig, requested_harness, task_type, gateway)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
    insert_rating_params = (story_id, agent, model_version, model_at_dispatch, model_at_completion, split_model,
         engg_domain, story_discipline, org_domain, role, stage, stack_tags, industry, phase,
         signal_source, quality, quality_auto,
         verifier_agent_val, verifier_model,
         signals["test_pass_rate"], signals["build_success"],
         dispatch_rework, micro_rework, signals.get("pr_review_cycles"),
         None, signals.get("verified_by_ci"), correct, ed25519_sig, requested_harness, task_type, gateway)
    try:
        conn.execute(insert_rating_sql, insert_rating_params)
    except sqlite3.OperationalError as exc:
        err_msg = str(exc).lower()
        if "has no column named requested_harness" in err_msg or "has no column named task_type" in err_msg:
            from synlynk.db import _add_column_if_missing
            _add_column_if_missing(conn, table="capability_ratings", column="requested_harness", definition="TEXT")
            _add_column_if_missing(conn, table="capability_ratings", column="task_type", definition="TEXT")
            conn.execute(insert_rating_sql, insert_rating_params)
        else:
            raise
    conn.commit()
    conn.close()

def _capability_candidates_for_story(conn, discipline, org, industry, phase) -> list:
    """Return [(harness, weighted_score, model_version), ...] best-first.

    Falls back through progressively wider coordinates (same as legacy
    _best_agent_for_story single-row lookup).
    """
    queries = [
        ("discipline=? AND org_domain=? AND industry=? AND phase=?",
         (discipline, org, industry, phase)),
        ("discipline=? AND org_domain=? AND phase=?",
         (discipline, org, phase)),
        ("discipline=? AND phase=?",
         (discipline, phase)),
    ]
    for where, params in queries:
        rows = conn.execute(
            f"SELECT agent, weighted_score, model_version FROM capability_scores "
            f"WHERE {where} ORDER BY weighted_score DESC",
            params,
        ).fetchall()
        if rows:
            # Deduplicate by agent, keep highest score (first due to ORDER BY).
            seen = set()
            out = []
            for agent, score, model in rows:
                if agent in seen:
                    continue
                seen.add(agent)
                out.append((agent, float(score or 0.0), model or "unknown"))
            return out
    return []


_STAGE0_EXPLORE_BONUS = 0.05  # bounded: smaller than typical _CAPABILITY_COST_TIE_GAP
_STAGE0_BASELINE_SCORE = 0.5  # neutral starting point for an injected, never-scored model


def _apply_stage0_explore_bonus(conn, candidates: list, discipline: str, phase: str) -> list:
    """Stage 0 (#786 Plan B): surface thin/zero-calibration-data active models
    instead of letting cold-start scoring starve them.

    Two cases, both bounded by _STAGE0_EXPLORE_BONUS (smaller than
    _CAPABILITY_COST_TIE_GAP, so this nudges exploration without overriding a
    well-calibrated cheaper option at Stage 3):
    1. Model is already in `candidates` (has a capability_scores row, e.g. via
       the legacy baseline seed) but has zero capability_calibration_results
       rows — bump its existing score.
    2. Model has a harness_models row but is absent from `candidates` entirely
       (true cold start — no capability_scores row yet) — inject it at
       _STAGE0_BASELINE_SCORE + the bonus, so it can compete for Stage 1-3
       instead of never being considered.
    """
    known_models = {model for _agent, _score, model in candidates}

    # Advisory shadow-review projections are not a story coordinate: they carry
    # discipline 'shadow_review', which matches no real one, so counting them
    # here would move COUNT(ma.model_id) from zero to one and strip an
    # uncalibrated model of its cold-start eligibility and explore bonus on the
    # strength of reviews that were never binding (gh:#5821).
    from synlynk.shadow_review_projection import BINDING_EXCLUSION_SQL

    # Calibration tasks carry the discipline association through their SFIA
    # skill. Existing capability ratings carry both discipline and phase. A
    # model with no association is a genuine cold-start model and remains
    # eligible; a model associated only with another story coordinate does not.
    thin_rows = conn.execute(
        f"""
        WITH model_associations AS (
            SELECT agent AS harness_name, model_version AS model_id,
                   discipline, phase
            FROM capability_ratings
            WHERE {BINDING_EXCLUSION_SQL}
            UNION ALL
            SELECT ccr.harness_name, ccr.model_id,
                   CASE cct.skill
                       WHEN 'PROG' THEN 'backend'
                       WHEN 'TEST' THEN 'testing'
                       WHEN 'REQM' THEN 'architecture'
                       ELSE cct.skill
                   END AS discipline,
                   NULL AS phase
            FROM capability_calibration_results ccr
            JOIN capability_calibration_tasks cct ON cct.task_id = ccr.task_id
        ), calibration_counts AS (
            SELECT harness_name, model_id, COUNT(*) AS result_count
            FROM capability_calibration_results
            GROUP BY harness_name, model_id
        )
        SELECT hm.harness_name, hm.model_id
        FROM harness_models hm
        LEFT JOIN calibration_counts cc
          ON cc.harness_name = hm.harness_name AND cc.model_id = hm.model_id
        LEFT JOIN model_associations ma
          ON ma.harness_name = hm.harness_name AND ma.model_id = hm.model_id
        WHERE hm.status = 'active'
        GROUP BY hm.harness_name, hm.model_id
        HAVING COALESCE(MAX(cc.result_count), 0) = 0
           AND (
               COUNT(ma.model_id) = 0
               OR SUM(
                   CASE WHEN ma.discipline = ?
                          AND (ma.phase IS NULL OR ma.phase = ?)
                        THEN 1 ELSE 0 END
               ) > 0
           )
        """,
        (discipline, phase),
    ).fetchall()
    thin_model_ids = {model_id for _harness_name, model_id in thin_rows}

    boosted = list(candidates)
    for harness_name, model_id in thin_rows:
        if model_id not in known_models:
            boosted.append((harness_name, _STAGE0_BASELINE_SCORE, model_id))

    result = []
    for agent, score, model in boosted:
        bumped_score = score + _STAGE0_EXPLORE_BONUS if model in thin_model_ids else score
        result.append((agent, bumped_score, model))
    return sorted(result, key=lambda c: c[1], reverse=True)


def _best_agent_for_story(
    story_id: str,
    required_capabilities: Optional[set] = None,
    *,
    read_only: bool = False,
) -> Optional[str]:
    """3-stage routing: capability score → quota headroom → cost.

    Stage 1 (capability, #139): rank agents by weighted capability score for
    the story's coordinate, falling back through wider coordinates.
    Stage 2 (quota, #141): filter agents with insufficient headroom. Real gate.
    Degraded-mode: when quota can't be read this cycle, keep the agent eligible
    (do not hard-block) but prefer agents with known headroom.
    Stage 3 (cost, #140): among remaining, if top scores are within
    _pkg("_CAPABILITY_COST_TIE_GAP"), pick the cheaper model; else highest capability.

    When ``read_only=True``, opens the ledger read-only and skips telemetry
    quota refreshes so preview paths never mutate or commit to state.db.

    Returns None on cold start (no capability data).
    """
    if not story_id:
        return None
    get_db = _pkg("_get_db")
    should_close = True
    if read_only:
        try:
            conn = get_db(read_only=True)
        except TypeError:
            conn = get_db()
            should_close = False
        except (sqlite3.OperationalError, FileNotFoundError):
            return None
    else:
        conn = get_db()
    try:
        story = conn.execute(
            "SELECT discipline, org_domain, industry, phase, estimated_tokens "
            "FROM stories WHERE story_id=?",
            (story_id,),
        ).fetchone()
        if not story:
            return None

        discipline, org, industry, phase, estimated_tokens = story
        candidates = _capability_candidates_for_story(
            conn, discipline, org, industry, phase
        )
        candidates = _apply_stage0_explore_bonus(conn, candidates, discipline, phase)
        if not candidates:
            return None

        if not read_only:
            # #291: keep harness_quotas rows current from telemetry before stage-2 gate
            # so routing sees non-zero used_tokens when exec history exists.
            refresh_quotas = _pkg("_refresh_agent_quotas_from_telemetry") or _pkg(
                "refresh_agent_quotas_from_telemetry"
            )
            if refresh_quotas:
                try:
                    refresh_quotas(conn=conn)
                except Exception:
                    pass  # degraded: empty/stale rows handled by stage-2 below

        # Stage 2 — quota headroom gate
        gated = []  # (agent, score, model, quota_status)
        for agent, score, model in candidates:
            qstatus = _pkg("_quota_status_for_agent")(
                conn, agent, estimated_tokens=estimated_tokens
            )
            if qstatus["status"] == "exhausted":
                continue  # real gate: drop
            gated.append((agent, score, model, qstatus))

        if not gated:
            # Every capability-eligible agent is quota-exhausted.
            return None

        # Prefer known-headroom (non-degraded) over unknown when both present.
        known = [g for g in gated if not g[3].get("degraded")]
        pool = known if known else gated

        # A cold-start tie used to pick `local` because its metered cost is
        # $0.00, before the capability gate ran (gh:#2048). Drop harnesses
        # that cannot satisfy the task so an air-gapped harness cannot win
        # a capability-blind cost tiebreak.
        if required_capabilities:
            from synlynk.capability_probe import evaluate_harness_capabilities

            pool = [
                item for item in pool
                if evaluate_harness_capabilities(item[0], set(required_capabilities)).allowed
            ]
            if not pool:
                return None

        # Stage 3 — cost among capability-near ties
        top_score = pool[0][1]
        near = [g for g in pool if (top_score - g[1]) <= _pkg("_CAPABILITY_COST_TIE_GAP")]
        if len(near) == 1:
            return near[0][0]

        best = min(
            near,
            key=lambda g: (
                _pkg("_estimate_story_cost_usd")(g[2], estimated_tokens, agent=g[0]),
                -g[1],  # higher capability as secondary
                g[0],   # stable tie-break
            ),
        )
        return best[0]
    finally:
        if should_close:
            conn.close()

def _reconciliation_persistence_warning(job: dict, operation: str, exc: Exception, sentinel_path: str) -> None:
    """Surface best-effort persistence failures without stopping reconciliation."""
    integrity = isinstance(exc, sqlite3.IntegrityError)
    code = "RECONCILIATION_DATA_INTEGRITY_FAILURE" if integrity else "RECONCILIATION_PERSISTENCE_DEGRADED"
    severity = "CRITICAL" if integrity else "WARN"
    message = (
        f"Job {job.get('id', '')}: {operation} failed ({type(exc).__name__}: {exc}); "
        "job reconciliation continued, but this persistence signal requires review."
    )
    try:
        _write_sentinel_alert(severity, code, message, sentinel_path)
    except Exception as sentinel_exc:
        print(
            f"  ⚠ {message} Sentinel write also failed: {sentinel_exc}",
            file=sys.stderr,
        )


def _record_job_truth_shadow(job: dict, source: str) -> None:
    """Append flat-file observations to the canonical ledger when available."""
    try:
        conn = _pkg("_get_db")()
        try:
            from synlynk.job_truth import record_evidence_and_reconcile
            record_evidence_and_reconcile(
                conn,
                job.get("id", ""),
                {
                    "kind": "legacy_terminal_status",
                    "result": "true",
                    "source": source,
                    "event_id": f"{source}:{job.get('id')}:{job.get('ended_at')}",
                    "observed_at": job.get("ended_at") or time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "exit_code": job.get("exit_code"),
                    "legacy_status": job.get("status"),
                },
                update_compatibility=False,
            )
        finally:
            conn.close()
    except (sqlite3.OperationalError, ValueError, OSError):
        # Flat-file compatibility must remain usable during migration and in
        # read-only/test ledgers; the SQLite reconciler will retry the signal.
        return


def _try_write_capability_rating(job: dict, log_text: str, sentinel_path: str) -> None:
    """Write one rating, isolating its DB/telemetry failure to this job."""
    try:
        _pkg("_write_capability_rating")(job, log_text)
    except Exception as exc:
        _reconciliation_persistence_warning(job, "capability rating persistence", exc, sentinel_path)
        print(
            f"  ⚠ capability rating skipped for job {job.get('id', '')}: {exc}"
        )


def _enforce_job_effect_verification(job: dict, git_state: Optional[dict], sentinel_path: str) -> tuple:
    """Enforces Invariant 1: Effect-Verified Completion Contract before a job is treated as completed.

    Returns (summary_status, summary_note) if verification failed, else (None, None).
    """
    if job.get("status") != "completed":
        return None, None

    task_class = "gh_write" if (job.get("requires_gh_write") or job.get("task_type") in ("review", "gh_write", "github_write")) else (
        "analysis" if job.get("task_type") in ("analysis", "read_only", "readonly", "probe", "audit") else "mutating"
    )
    task_type_norm = (job.get("task_type") or "").strip().lower()
    default_expect = "closed"
    if "merge" in task_type_norm:
        default_expect = "merged"
    elif "review" in task_type_norm:
        default_expect = "review_posted"
    elif "pr" in task_type_norm:
        default_expect = "pr_open"

    gh_kwargs = {}
    if job.get("requires_gh_write") or task_class == "gh_write":
        gh_kwargs = {
            "target": job.get("gh_write_target"),
            "expect": job.get("gh_write_expect") or default_expect,
            "since": job.get("started_at"),
            "expect_author": job.get("gh_write_author"),
            "expected_sha": job.get("gh_write_sha"),
        }
    from synlynk.verify_effects import verify_job_effects
    structured = None
    parse_telemetry = _pkg("parse_dispatch_telemetry")
    raw_log = None
    log_path = job.get("log_file") or job.get("log_path")
    if log_path and os.path.exists(log_path):
        try:
            with open(log_path) as log_handle:
                raw_log = log_handle.read()
                _ingest_structured_lifecycle(job, raw_log)
                if parse_telemetry:
                    telemetry = parse_telemetry(raw_log, agent=job.get("agent", ""))
                    if telemetry is not None:
                        structured = telemetry.__dict__
        except (OSError, AttributeError):
            structured = None
    if raw_log and (job.get("requires_gh_write") or task_class == "gh_write"):
        gh_kwargs["log_text"] = raw_log
    effect_res = verify_job_effects(
        worktree_path=job.get("worktree_path"),
        base_sha=job.get("base_sha"),
        task_class=task_class,
        expected_gh_effect=job.get("gh_write_expect"),
        verification_cmd=job.get("verification_cmd"),
        receipt_path=job.get("receipt_path"),
        gh_verify_kwargs=gh_kwargs,
        git_state=git_state,
        exit_code=job.get("exit_code") or 0,
        worktree_branch=job.get("worktree_branch"),
        started_at=job.get("started_at"),
        structured_telemetry=structured,
        cross_branch_pr=job.get("cross_branch_pr"),
    )
    # If worktree wasn't given on a mutating task (e.g. synthetic test), don't fail
    if not effect_res.verified and not (task_class == "mutating" and not job.get("worktree_path")):
        job["status"] = effect_res.status
        summary_status = effect_res.status.upper()
        summary_note = effect_res.reason
        if effect_res.status in (STATUS_COMPLETED_WITHOUT_CHANGES, STATUS_FAILED_NOOP_DENIED):
            _write_sentinel_alert(
                "WARNING",
                "TASK_NOOP_DENIED",
                f"Job {job.get('id')} on agent '{job.get('agent')}' finished with exit code 0 but produced no verified effects ({effect_res.reason}).",
                sentinel_path,
            )
        if effect_res.status == STATUS_UNPUSHED_BRANCH and (job.get("exit_code") in (None, 0)):
            job["exit_code"] = 1
        return summary_status, summary_note
    return None, None


def _ingest_structured_lifecycle(job: dict, raw_log: str) -> None:
    """Persist adapter events as observations while leaving terminal status to the oracle."""
    if not raw_log or not job.get("id"):
        return
    try:
        conn = _pkg("_get_db")()
        try:
            from synlynk.lifecycle import ingest_output
            ingest_output(conn, raw_log)
        finally:
            conn.close()
    except (OSError, sqlite3.Error, ValueError):
        # Compatibility logs must not make an otherwise valid reconciliation fail.
        return


def _gh_write_verified_is_false(value) -> bool:
    """Return whether a stored verification value is an explicit negative."""
    return value is False or (isinstance(value, str) and value.lower() == "false")


def _circuit_breaker_requires_terminal(result) -> bool:
    """Separate a real/uncertain cleanup attempt from a post-exit observation."""
    return bool(
        result.tripped
        and (
            result.process_killed
            or str(result.kill_method or "").startswith("cleanup_unverified:")
        )
    )


def _defer_local_gh_write_failure(job: dict, github_effect_consulted: bool) -> bool:
    """Hold a local failure-looking gh-write classification as non-terminal.

    ``_reconcile_jobs_unlocked`` does not call GitHub itself. Publishing
    ``failed`` / ``task_delivery_failed`` / similar from the log and worktree
    lets the next ``synlynk jobs --all`` copy that verdict before the daemon
    verification pass. An effect check that already consulted GitHub, or an
    explicit ``gh_write_verified=false``, is left unchanged.
    """
    if not job.get("requires_gh_write"):
        return False
    if github_effect_consulted or _gh_write_verified_is_false(job.get("gh_write_verified")):
        return False
    if job.get("status") not in FAILURE_LOOKING_JOB_STATUSES:
        return False
    job["status"] = STATUS_PENDING_VERIFICATION
    return True


def _displayed_job_status(stored_status: Optional[str], flat_status: Optional[str] = None) -> str:
    """Show a provisional flat-file hold over a still-active daemon row."""
    if stored_status in (STATUS_RUNNING, "queued") and flat_status == STATUS_PENDING_VERIFICATION:
        return STATUS_PENDING_VERIFICATION
    return stored_status or ""


def _job_status_is_active(status: Optional[str]) -> bool:
    """Return whether a status should stay on the default (non --all) jobs list."""
    return status in (STATUS_RUNNING, "queued", STATUS_PENDING_VERIFICATION)


def _job_status_color(status: Optional[str]) -> str:
    """Color an in-progress status differently from a recorded failure."""
    if status in (STATUS_RUNNING, "queued", STATUS_PENDING_VERIFICATION):
        return _GREEN
    if status in (STATUS_COMPLETED, "done"):
        return _DIM
    return _YELLOW


def _gate_and_finalize_completed_job(
    job: dict,
    git_state: Optional[dict],
    summary_status: Optional[str],
    summary_note: Optional[str],
) -> tuple:
    """Scope-check, gate, and finalize (commit/push/PR) a completed job."""
    if job.get("status") != "completed":
        return summary_status, summary_note
    scope_paths = job.get("scope_paths") or []
    if scope_paths and git_state and not _check_scope_compliance(
        git_state.get("changed_files", []), scope_paths
    ):
        job["status"] = "SCOPE_VIOLATION"
        job["scope_violation_files"] = [
            p for p in git_state.get("changed_files", [])
            if not any(fnmatch.fnmatch(p, pat) for pat in scope_paths)
        ]
        summary_status = "SCOPE_VIOLATION"
        summary_note = (
            f"declared scope {scope_paths} but changed files outside it: "
            f"{job['scope_violation_files']} — finalize/push/PR skipped, "
            f"worktree left intact for inspection"
        )
        return summary_status, summary_note
    _apply_dispatch_gate(job)
    if job.get("status") == "completed":
        _finalize_completed_worktree_job(job, git_state)
        if job.get("coordination_publish_error"):
            summary_status = job["status"]
            summary_note = job["coordination_publish_error"]
    return summary_status, summary_note


def _finalize_and_verify_completed_job(
    job: dict,
    git_state: Optional[dict],
    sentinel_path: str,
    summary_status: Optional[str],
    summary_note: Optional[str],
    github_effect_consulted: bool,
) -> tuple:
    """Gate, finalize (commit/push/PR), then verify effects for a completed job."""
    summary_status, summary_note = _gate_and_finalize_completed_job(
        job, git_state, summary_status, summary_note
    )
    if job.get("status") == "completed":
        if job.get("requires_gh_write"):
            github_effect_consulted = True
        eff_status, eff_note = _enforce_job_effect_verification(job, git_state, sentinel_path)
        if eff_status:
            summary_status = eff_status
            summary_note = eff_note
    return summary_status, summary_note, github_effect_consulted


def _reconcile_jobs_unlocked() -> None:
    """Probes PIDs of running jobs; marks unreachable ones as failed or completed.

    Called on every synlynk invocation before any command runs.
    Prevents stale jobs surviving reboots or external kills.

    A ``requires_gh_write`` job whose log and worktree look like a failure is
    stored as ``pending_verification`` until the daemon verification pass runs.
    """
    jobs = _load_jobs()
    changed = False
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    config = _pkg("load_config")()
    sentinel_path = ".synlynk/sentinel.md"
    for job in jobs:
        if job.get("status") not in ("running",):
            continue
        job["retry_count"] = _job_retry_count(job)

        # Invariant 2: Hard in-flight token / cost circuit breaker
        evaluate_cb = _pkg("evaluate_job_circuit_breaker")
        if not evaluate_cb:
            try:
                from synlynk.circuit_breaker import evaluate_job_circuit_breaker as evaluate_cb
            except Exception:
                evaluate_cb = None
        if evaluate_cb:
            cb_res = evaluate_cb(job, config, sentinel_path)
            if _circuit_breaker_requires_terminal(cb_res):
                # Only a confirmed process termination belongs to the circuit
                # breaker terminal state.  A limit breach observed after a
                # natural exit must continue through normal reaping below.
                job["status"] = STATUS_CIRCUIT_BREAKER_TRIPPED
                job["exit_code"] = -9
                ended_at = job.get("ended_at") or now
                started_at = job.get("started_at")
                duration_s = None
                try:
                    duration_s = max(0.0, time.mktime(time.strptime(ended_at, "%Y-%m-%dT%H:%M:%S")) -
                                     time.mktime(time.strptime(started_at, "%Y-%m-%dT%H:%M:%S")))
                except Exception:
                    duration_s = None
                model_version = job.get("model_version") or job.get("model_at_dispatch")
                try:
                    _pkg("update_costs")(
                        f"{job.get('harness') or job.get('agent', '')} job {job.get('id', '')}",
                        cb_res.in_tokens,
                        cb_res.out_tokens,
                        duration_s or 0,
                        model_version=model_version,
                        story_id=job.get("story_id"),
                        agent=job.get("agent", ""),
                        basis="circuit_breaker",
                        job_id=job.get("id"),
                        harness=job.get("harness") or job.get("agent", ""),
                        agent_role=job.get("resolved_agent_role") or job.get("role"),
                    )
                except Exception as exc:
                    _reconciliation_persistence_warning(job, "cost/telemetry persistence", exc, sentinel_path)

                task_sha256, task_preview = _task_sha256_and_preview(job.get("task"))
                summary = _pkg("_write_job_summary")(
                    job.get("id", ""),
                    job.get("agent", ""),
                    job.get("story_id"),
                    job.get("exit_code"),
                    duration_s,
                    cb_res.in_tokens,
                    cb_res.out_tokens,
                    cb_res.cost_usd,
                    _pkg("_worktree_files_touched")(job.get("worktree_path"), job.get("base_sha")),
                    job.get("worktree_path"),
                    job.get("worktree_branch"),
                    base_branch=job.get("base_branch"),
                    base_sha=job.get("base_sha"),
                    suite_result=job.get("suite_result"),
                    task_sha256=task_sha256,
                    task_preview=task_preview,
                )
                print(summary, end="")
                changed = True
                continue

        if _pkg("_check_job_stall")(job, config, sentinel_path):
            ended_at = job.get("ended_at") or now
            started_at = job.get("started_at")
            duration_s = None
            try:
                duration_s = max(0.0, time.mktime(time.strptime(ended_at, "%Y-%m-%dT%H:%M:%S")) -
                                 time.mktime(time.strptime(started_at, "%Y-%m-%dT%H:%M:%S")))
            except Exception:
                duration_s = None
            log_file = job.get("log_file")
            log_text = ""
            if log_file and os.path.exists(log_file):
                try:
                    with open(log_file) as f:
                        log_text = f.read()
                except Exception:
                    log_text = ""
            token_counts = _pkg("extract_tokens")(log_text, agent=job.get("agent", ""))
            in_tokens, out_tokens = token_counts
            cache_read_tokens = int(getattr(token_counts, "cache_read_tokens", 0) or 0)
            basis = getattr(token_counts, "basis", "none")
            model_version = job.get("model_version") or job.get("model_at_dispatch")
            try:
                _pkg("update_costs")(
                    f"{job.get('harness') or job.get('agent', '')} job {job.get('id', '')}",
                    in_tokens,
                    out_tokens,
                    duration_s or 0,
                    cache_read_tokens=cache_read_tokens,
                    model_version=model_version,
                    story_id=job.get("story_id"),
                    agent=job.get("agent", ""),
                    basis=basis,
                    job_id=job.get("id"),
                    harness=job.get("harness") or job.get("agent", ""),
                    agent_role=job.get("resolved_agent_role") or job.get("role"),
                )
            except Exception as exc:
                if isinstance(exc, sqlite3.IntegrityError):
                    try:
                        _write_sentinel_alert(
                            "WARN",
                            "ORPHANED_STORY_COST",
                            f"Skipped cost entry for job {job.get('id', '')} with missing story "
                            f"{job.get('story_id')!r}; reconciliation will continue.",
                            sentinel_path,
                        )
                    except Exception as sentinel_exc:
                        _reconciliation_persistence_warning(job, "cost persistence", sentinel_exc, sentinel_path)
                else:
                    _reconciliation_persistence_warning(job, "cost/telemetry persistence", exc, sentinel_path)
            cost_usd = _job_cost_usd(
                job.get("agent", ""),
                in_tokens,
                out_tokens,
                model_version,
                cache_read_tokens=cache_read_tokens,
            )
            check_token_bloat = _pkg("check_token_bloat")
            if check_token_bloat:
                files_touched_list = _pkg("_worktree_files_touched")(job.get("worktree_path"), job.get("base_sha")) or []
                check_token_bloat(
                    in_tokens=in_tokens,
                    out_tokens=out_tokens,
                    cost_usd=cost_usd,
                    files_touched=len(files_touched_list),
                    job_id=job.get("id", ""),
                    agent=job.get("agent", ""),
                    task_type=job.get("task_type", ""),
                    sentinel_path=sentinel_path,
                    cache_read_tokens=cache_read_tokens,
                )
            task_sha256, task_preview = _task_sha256_and_preview(job.get("task"))
            summary = _pkg("_write_job_summary")(
                job.get("id", ""),
                job.get("agent", ""),
                job.get("story_id"),
                job.get("exit_code"),
                duration_s,
                in_tokens,
                out_tokens,
                cost_usd,
                _pkg("_worktree_files_touched")(job.get("worktree_path"), job.get("base_sha")),
                job.get("worktree_path"),
                job.get("worktree_branch"),
                base_branch=job.get("base_branch"),
                base_sha=job.get("base_sha"),
                suite_result=job.get("suite_result"),
                task_sha256=task_sha256,
                task_preview=task_preview,
                log_text=log_text,
            )
            print(summary, end="")
            changed = True
            continue
        pid = job.get("pid")
        if pid is None:
            continue
        waitpid_exit_code = None
        waitpid_reaped = False
        try:
            wpid, raw_status = os.waitpid(pid, os.WNOHANG)
            if wpid != 0:
                waitpid_reaped = True
                waitpid_exit_code = _exit_code_from_wait_status(raw_status)
        except ChildProcessError:
            pass
        except PermissionError:
            # Process exists but is owned by another user — keep status as running.
            continue
        if waitpid_reaped:
            log_file = job.get("log_file")
            log_text = ""
            if log_file and os.path.exists(log_file):
                try:
                    with open(log_file) as f:
                        log_text = f.read()
                except Exception:
                    log_text = ""
            git_state = None
            if job.get("worktree_path"):
                git_state = _invoke_worktree_git_inspector(
                    _pkg("_inspect_worktree_git_state"),
                    job.get("worktree_path"),
                    job.get("worktree_branch"),
                    job.get("started_at"),
                    job.get("task"),
                    job.get("base_sha"),
                )
            permission_denied = False
            if waitpid_exit_code == 0:
                job["status"] = "completed"
                job["exit_code"] = 0
            elif waitpid_exit_code is not None:
                job["status"] = "failed"
                job["exit_code"] = waitpid_exit_code
            else:
                job["status"] = "unknown"
                job["exit_code"] = None
            if job.get("status") != "completed" and git_state and git_state.get("remote_has_activity") and not git_state.get("has_activity"):
                job["status"] = "completed"
                job["exit_code"] = 0
            if log_text:
                _record_local_adapter_evidence(job, log_text)
                permission_denied = _should_classify_permission_denied(
                    log_text,
                    git_state,
                    requires_gh_write=bool(job.get("requires_gh_write")),
                    gh_write_verified=job.get("gh_write_verified"),
                )
                if permission_denied and job.get("status") != "succeeded_gh_write_failed":
                    job["status"] = "permission_denied"
            is_harness_timeout_log = bool(log_text) and any(
                phrase in log_text.lower() for phrase in _pkg("HARNESS_TIMEOUT_PATTERNS")
            )
            task_delivery = {"hard_fail": False, "warn": False}
            if log_text and not permission_denied and not is_harness_timeout_log:
                task_sha256_for_receipt = None
                if job.get("task"):
                    task_sha256_for_receipt = hashlib.sha256(job["task"].encode("utf-8")).hexdigest()
                receipt_status = _check_task_receipt(
                    log_text, task_sha256_for_receipt, agent=job.get("agent")
                )
                has_corroborating_activity = _task_delivery_has_corroborating_activity(job, git_state, log_text=log_text)
                task_delivery = _classify_task_delivery(receipt_status, has_corroborating_activity)
                if task_delivery["hard_fail"]:
                    job["status"] = "task_delivery_failed"
                instruction_receipt_status = _check_instruction_receipt(
                    log_text, job.get("expected_instruction_version")
                )
                if instruction_receipt_status:
                    job["instruction_receipt"] = instruction_receipt_status
                    if instruction_receipt_status in ("mismatch", "none", "absent") and job.get("expected_instruction_version"):
                        _write_sentinel_alert(
                            "WARNING",
                            "INSTRUCTION_LOAD_MISMATCH" if instruction_receipt_status == "mismatch" else "INSTRUCTION_LOAD_ABSENT",
                            f"Job {job.get('id')} on agent '{job.get('agent')}' failed instruction verification: {instruction_receipt_status} "
                            f"(expected '{job.get('expected_instruction_version')}').",
                            sentinel_path,
                        )
            if job.get("status") != "completed" and log_text:
                log_text_lower = log_text.lower()
                for phrase in _pkg("HARNESS_TIMEOUT_PATTERNS"):
                    if phrase in log_text_lower:
                        cost_blocked = _cost_inflation_is_critical(job, log_text, sentinel_path)
                        if cost_blocked or not _retry_internal_timeout_job(job, jobs, git_state):
                            _write_sentinel_alert(
                                "CRITICAL",
                                "HARNESS_INTERNAL_TIMEOUT",
                                f"Job {job.get('id')} on agent '{job.get('agent')}' died from an internal "
                                f"harness timeout (matched \"{phrase}\"), "
                                f"{'and critical cost inflation blocked another retry' if cost_blocked else 'not a task failure. Consider retrying.'}",
                                sentinel_path,
                            )
                        break
            job["ended_at"] = now
            if log_text:
                job["micro_rework"] = _extract_micro_rework(log_text)
                _try_write_capability_rating(job, log_text, sentinel_path)
            token_counts = _pkg("extract_tokens")(log_text, agent=job.get("agent", ""))
            in_tokens, out_tokens = token_counts
            cache_read_tokens = int(getattr(token_counts, "cache_read_tokens", 0) or 0)
            cost_usd = _job_cost_usd(
                job.get("agent", ""),
                in_tokens,
                out_tokens,
                job.get("model_version") or job.get("model_at_dispatch"),
                cache_read_tokens=cache_read_tokens,
            )
            duration_s = None
            try:
                duration_s = max(0.0, time.mktime(time.strptime(job.get("ended_at"), "%Y-%m-%dT%H:%M:%S")) -
                                 time.mktime(time.strptime(job.get("started_at"), "%Y-%m-%dT%H:%M:%S")))
            except Exception:
                duration_s = None
            summary_status = None
            summary_note = None
            github_effect_consulted = False
            sentinel_scope_review = _force_scope_review_for_sentinel_cotrip(
                job,
                in_tokens=in_tokens,
                out_tokens=out_tokens,
                cost_usd=cost_usd,
                files_touched=len(_git_state_files_touched(git_state)),
                sentinel_path=sentinel_path,
                cache_read_tokens=cache_read_tokens,
            )
            if sentinel_scope_review:
                summary_status = STATUS_SCOPE_REVIEW_REQUIRED
                summary_note = (
                    "TOKEN_BLOAT and COST_INFLATION tripped for the same job; "
                    "scope review required before finalization"
                )
            if permission_denied:
                summary_status = "PERMISSION_DENIED (headless auto-denied)"
                summary_note = (
                    "headless permission auto-denial detected from log contents "
                    "(response empty, num_turns <= 1, or explicit no-output marker)"
                )
            elif task_delivery["hard_fail"]:
                summary_status = "TASK_DELIVERY_FAILED"
                summary_note = (
                    f"task receipt check failed ({receipt_status}); no corroborating "
                    "git activity found in worktree (see #720 receipt protocol)"
                )
            elif task_delivery["warn"]:
                summary_note = (
                    f"⚠ task-receipt: {receipt_status}, but real work detected in "
                    "the worktree — not blocking (see #720 receipt protocol)"
                )
                _write_sentinel_alert(
                    "WARN",
                    "TASK_RECEIPT_WARN",
                    f"Job {job.get('id')} on agent '{job.get('agent')}' skipped/mismatched the "
                    f"task receipt marker ({receipt_status}) but real work landed in its worktree — "
                    "not blocking, flagging for review.",
                    sentinel_path,
                )
            if job.get("status") == "unknown":
                summary_status = terminal_status_for_unknown_exit()
            elif job.get("status") == "succeeded_gh_write_failed" and not summary_status:
                summary_status = "succeeded_gh_write_failed"
            summary_status, summary_note, github_effect_consulted = (
                _finalize_and_verify_completed_job(
                    job,
                    git_state,
                    sentinel_path,
                    summary_status,
                    summary_note,
                    github_effect_consulted,
                )
            )
            if _defer_local_gh_write_failure(job, github_effect_consulted):
                summary_status = _PENDING_VERIFICATION_SUMMARY
                summary_note = _PENDING_VERIFICATION_NOTE
            if job.get("status") != STATUS_PENDING_VERIFICATION:
                _record_job_truth_shadow(job, "flat_file_reconciliation")
            task_sha256, task_preview = _task_sha256_and_preview(job.get("task"))
            summary = _pkg("_write_job_summary")(
                job.get("id", ""),
                job.get("agent", ""),
                job.get("story_id"),
                job.get("exit_code"),
                duration_s,
                in_tokens,
                out_tokens,
                cost_usd,
                _pkg("_worktree_files_touched")(job.get("worktree_path"), job.get("base_sha")),
                job.get("worktree_path"),
                job.get("worktree_branch"),
                status_label=summary_status,
                note=summary_note,
                base_branch=job.get("base_branch"),
                base_sha=job.get("base_sha"),
                suite_result=job.get("suite_result"),
                task_sha256=task_sha256,
                task_preview=task_preview,
                log_text=log_text,
            )
            print(summary, end="")
            changed = True
            continue
        try:
            os.kill(pid, 0)  # signal 0: check existence only, no actual signal
        except ProcessLookupError:
            # PID is dead. Check if wrapper wrote an exit code.
            log_file = job.get("log_file")
            exit_code = None
            exit_file_found = False
            ambiguous_exit = False
            git_state = None
            recovered_git_state = None
            reclassified_failed_unverified = False
            if log_file:
                exit_file = log_file + ".exit"
                if os.path.exists(exit_file):
                    exit_file_found = True
                    try:
                        with open(exit_file) as f:
                            exit_code = int(f.read().strip())
                    except Exception:
                        pass
                elif job.get("worktree_path"):
                    git_state = _invoke_worktree_git_inspector(
                        _pkg("_inspect_worktree_git_state"),
                        job.get("worktree_path"),
                        job.get("worktree_branch"),
                        job.get("started_at"),
                        job.get("task"),
                        job.get("base_sha"),
                    )
                    if git_state and git_state.get("has_activity"):
                        ambiguous_exit = True
                    # If the assigned worktree stayed clean but origin/<branch> advanced,
                    # the job likely ran in a borrowed worktree and still succeeded.
                    elif git_state and git_state.get("remote_has_activity"):
                        job["status"] = "completed"
                        job["exit_code"] = 0

            if exit_code == 0:
                job["status"] = "completed"
                job["exit_code"] = 0
            elif job.get("status") == "completed":
                pass
            elif ambiguous_exit:
                job["status"] = "failed_unverified"
                job["exit_code"] = None
            elif exit_code is None:
                job["status"] = "unknown"
                job["exit_code"] = None
            else:
                job["status"] = "failed"
                job["exit_code"] = exit_code if exit_code is not None else -1
            if job.get("status") in ("failed", "unknown") and not exit_file_found and job.get("worktree_path"):
                recovered_git_state = _invoke_worktree_git_inspector(
                    _pkg("_inspect_worktree_git_state"),
                    job.get("worktree_path"),
                    job.get("worktree_branch"),
                    job.get("started_at"),
                    job.get("task"),
                    job.get("base_sha"),
                )
                if recovered_git_state and _job_has_real_work_landed(recovered_git_state):
                    git_state = recovered_git_state
                    job["status"] = "failed_unverified"
                    job["exit_code"] = None
                    reclassified_failed_unverified = True
            if job.get("status") == "completed" and not git_state and job.get("worktree_path"):
                git_state = _invoke_worktree_git_inspector(
                    _pkg("_inspect_worktree_git_state"),
                    job.get("worktree_path"),
                    job.get("worktree_branch"),
                    job.get("started_at"),
                    job.get("task"),
                    job.get("base_sha"),
                )
            permission_denied = False
            task_delivery = {"hard_fail": False, "warn": False}
            receipt_status = None
            job["ended_at"] = now
            changed = True

            if log_file and os.path.exists(log_file):
                with open(log_file) as f:
                    log_text = f.read()
                _record_local_adapter_evidence(job, log_text)
                permission_denied = _should_classify_permission_denied(
                    log_text,
                    git_state,
                    requires_gh_write=bool(job.get("requires_gh_write")),
                    gh_write_verified=job.get("gh_write_verified"),
                )
                if permission_denied:
                    job["status"] = "permission_denied"
                is_harness_timeout_log = bool(log_text) and any(
                    phrase in log_text.lower() for phrase in _pkg("HARNESS_TIMEOUT_PATTERNS")
                )
                if not permission_denied and not is_harness_timeout_log:
                    task_sha256_for_receipt = None
                    if job.get("task"):
                        task_sha256_for_receipt = hashlib.sha256(job["task"].encode("utf-8")).hexdigest()
                    receipt_status = _check_task_receipt(
                        log_text, task_sha256_for_receipt, agent=job.get("agent")
                    )
                    has_corroborating_activity = _task_delivery_has_corroborating_activity(job, git_state, log_text=log_text)
                    task_delivery = _classify_task_delivery(receipt_status, has_corroborating_activity)
                    if task_delivery["hard_fail"]:
                        job["status"] = "task_delivery_failed"
                    instruction_receipt_status = _check_instruction_receipt(
                        log_text, job.get("expected_instruction_version")
                    )
                    if instruction_receipt_status:
                        job["instruction_receipt"] = instruction_receipt_status
                if job.get("status") != "completed":
                    log_text_lower = log_text.lower()
                    for phrase in _pkg("HARNESS_TIMEOUT_PATTERNS"):
                        if phrase in log_text_lower:
                            cost_blocked = _cost_inflation_is_critical(job, log_text, sentinel_path)
                            if cost_blocked or not _retry_internal_timeout_job(job, jobs, git_state):
                                _write_sentinel_alert(
                                    "CRITICAL",
                                    "HARNESS_INTERNAL_TIMEOUT",
                                    f"Job {job.get('id')} on agent '{job.get('agent')}' died from an internal "
                                    f"harness timeout (matched \"{phrase}\"), "
                                    f"{'and critical cost inflation blocked another retry' if cost_blocked else 'not a task failure. Consider retrying.'}",
                                    sentinel_path,
                                )
                            break
                job["micro_rework"] = _extract_micro_rework(log_text)
                _try_write_capability_rating(job, log_text, sentinel_path)
            else:
                log_text = ""

            token_counts = _pkg("extract_tokens")(log_text, agent=job.get("agent", ""))
            in_tokens, out_tokens = token_counts
            cache_read_tokens = int(getattr(token_counts, "cache_read_tokens", 0) or 0)
            cost_usd = _job_cost_usd(
                job.get("agent", ""),
                in_tokens,
                out_tokens,
                job.get("model_version") or job.get("model_at_dispatch"),
                cache_read_tokens=cache_read_tokens,
            )
            duration_s = None
            try:
                duration_s = max(0.0, time.mktime(time.strptime(job.get("ended_at"), "%Y-%m-%dT%H:%M:%S")) -
                                 time.mktime(time.strptime(job.get("started_at"), "%Y-%m-%dT%H:%M:%S")))
            except Exception:
                duration_s = None
            summary_note = None
            summary_status = None
            github_effect_consulted = False
            summary_files_touched = _pkg("_worktree_files_touched")(job.get("worktree_path"), job.get("base_sha"))
            if permission_denied:
                summary_status = "PERMISSION_DENIED (headless auto-denied)"
                summary_note = (
                    "headless permission auto-denial detected from log contents "
                    "(response empty, num_turns <= 1, or explicit no-output marker)"
                )
            elif task_delivery["hard_fail"]:
                summary_status = "TASK_DELIVERY_FAILED"
                summary_note = (
                    f"task receipt check failed ({receipt_status}); no corroborating "
                    "git activity found in worktree (see #720 receipt protocol)"
                )
            elif task_delivery["warn"]:
                summary_note = (
                    f"⚠ task-receipt: {receipt_status}, but real work detected in "
                    "the worktree — not blocking (see #720 receipt protocol)"
                )
                _write_sentinel_alert(
                    "WARN",
                    "TASK_RECEIPT_WARN",
                    f"Job {job.get('id')} on agent '{job.get('agent')}' skipped/mismatched the "
                    f"task receipt marker ({receipt_status}) but real work landed in its worktree — "
                    "not blocking, flagging for review.",
                    sentinel_path,
                )
            if git_state and git_state.get("remote_has_activity") and not git_state.get("has_activity"):
                summary_files_touched = git_state.get("remote_files_touched", [])
                remote_ref = git_state.get("remote_ref")
                remote_commit_count = git_state.get("remote_commit_count", 0)
                summary_note = (
                    f"borrowed worktree detected; attributed from {remote_ref} "
                    f"with {remote_commit_count} commit(s) since {job.get('started_at')}"
                )
            elif reclassified_failed_unverified:
                commit_count = recovered_git_state.get("commits_ahead", 0)
                dirty = recovered_git_state.get("dirty", False)
                parts = []
                if commit_count:
                    parts.append(f"{commit_count} commit(s)")
                if dirty:
                    parts.append("uncommitted changes")
                details = " and ".join(parts) if parts else "git activity"
                summary_note = (
                    f"job exited ambiguously, but a git-state recheck recovered {details} "
                    f"in the worktree (worktree: {job.get('worktree_path')})"
                )
                summary_status = terminal_status_for_unknown_exit()
            elif ambiguous_exit and git_state:
                commit_count = git_state.get("commits_ahead", 0)
                dirty = git_state.get("dirty", False)
                parts = []
                if commit_count:
                    parts.append(f"{commit_count} commit(s)")
                if dirty:
                    parts.append("uncommitted changes")
                details = " and ".join(parts) if parts else "git activity"
                summary_note = (
                    f"job exited ambiguously but the worktree contains {details} "
                    f"— inspect before discarding (worktree: {job.get('worktree_path')})"
                )
                summary_status = terminal_status_for_unknown_exit()
            elif job.get("status") == "unknown":
                summary_status = terminal_status_for_unknown_exit()
            summary_status, summary_note, github_effect_consulted = (
                _finalize_and_verify_completed_job(
                    job,
                    git_state,
                    sentinel_path,
                    summary_status,
                    summary_note,
                    github_effect_consulted,
                )
            )
            if _defer_local_gh_write_failure(job, github_effect_consulted):
                summary_status = _PENDING_VERIFICATION_SUMMARY
                summary_note = _PENDING_VERIFICATION_NOTE
            task_sha256, task_preview = _task_sha256_and_preview(job.get("task"))
            summary = _pkg("_write_job_summary")(
                job.get("id", ""),
                job.get("agent", ""),
                job.get("story_id"),
                job.get("exit_code"),
                duration_s,
                in_tokens,
                out_tokens,
                cost_usd,
                summary_files_touched,
                job.get("worktree_path"),
                job.get("worktree_branch"),
                status_label=summary_status,
                note=summary_note,
                base_branch=job.get("base_branch"),
                base_sha=job.get("base_sha"),
                suite_result=job.get("suite_result"),
                task_sha256=task_sha256,
                task_preview=task_preview,
                log_text=log_text,
            )
            print(summary, end="")

        except PermissionError:
            # Process exists but is owned by another user — keep status as running.
            pass
    if _reconcile_local_pilot_terminals(jobs):
        changed = True
    if changed:
        _save_jobs(jobs)


def _reconcile_jobs() -> None:
    """Reconcile jobs while preventing concurrent flat-file lost updates."""
    with _reconciliation_lock():
        _reconcile_jobs_unlocked()

def _pid_is_alive(pid) -> bool:
    """True if *pid* refers to a live process we can observe.

    ``PermissionError`` is treated as alive (process exists; we lack rights).
    ``None`` / invalid PIDs are dead.
    """
    if pid is None:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (TypeError, ValueError, OSError):
        return False


_UNSET_TERMINAL_CLAIM = object()
_UNRESOLVED_PROCESS_STATES = {
    "unknown", "running", "stop_requested", "cleanup_unverified",
}


def _terminal_process_state(
    conn, job_id: str, observed_state: str = "cleanup_unverified"
) -> str:
    """Refuse verified-stop projection while this job or a child is unresolved."""
    if observed_state != "stopped_verified":
        return observed_state
    try:
        own = conn.execute(
            "SELECT process_state FROM daemon_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        if own and own[0] == "cleanup_unverified":
            return "cleanup_unverified"
        child = conn.execute(
            "SELECT 1 FROM daemon_jobs WHERE parent_job_id=? AND "
            "(status IN ('running', 'queued') OR process_state IN "
            "('unknown', 'running', 'stop_requested', 'cleanup_unverified')) LIMIT 1",
            (job_id,),
        ).fetchone()
        if child:
            return "cleanup_unverified"
    except sqlite3.OperationalError:
        # Old fixture schemas cannot express descendant ownership. Preserve the
        # caller's observed state until their migration adds lifecycle columns.
        pass
    return "stopped_verified"


def _resolve_persisted_termination_domain(
    conn, job_id: str, termination_domain_json: Optional[str], config: Dict[str, Any]
) -> str:
    """Inspect/stop the immutable launch domain before publishing terminal truth."""
    try:
        domain = json.loads(termination_domain_json) if termination_domain_json else {}
    except (TypeError, ValueError):
        domain = {}
    if not isinstance(domain, dict) or not domain:
        observed = "cleanup_unverified"
    else:
        result = terminate_job_domain(
            domain,
            grace_seconds=float(config.get("termination_grace_seconds", 5) or 0),
        )
        observed = result.process_state
    return _terminal_process_state(conn, job_id, observed)


def _persist_daemon_job_terminal(
    conn, job_id: str, status: str, exit_code: Optional[int], completed_at: str,
    *, only_running: bool = False, terminal_claim_token=_UNSET_TERMINAL_CLAIM,
    evidence_strength: str = "local",
) -> bool:
    """Persist a terminal state, allowing stronger evidence to revise a verdict.

    Legacy callers retain their running-row-only behavior through ``only_running``.
    Reconciliation callers may pass ``only_running=False`` so a later GitHub
    observation can replace a weaker terminal heuristic, but never the reverse.
    """
    predicates = ["job_id=?"]
    params = [job_id]
    if only_running:
        predicates.append("status='running'")
    if terminal_claim_token is not _UNSET_TERMINAL_CLAIM:
        if terminal_claim_token is None:
            # An explicit null token means the caller failed to claim the row;
            # it must never be treated as an unclaimed-row match because that
            # would let a losing reconciler settle a zombie.
            return False
        else:
            predicates.append("terminal_claim_token=?")
            params.append(terminal_claim_token)
    where_clause = "WHERE " + " AND ".join(predicates)
    try:
        row = conn.execute(
            "SELECT status, COALESCE(terminal_evidence_strength, 'unknown') "
            "FROM daemon_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        row = conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone()
        row = (row[0], "unknown") if row else None
    if not row:
        return False
    old_status, old_strength = row
    if not only_running and old_status not in ("running", "queued", STATUS_PENDING_VERIFICATION):
        old_rank = _TERMINAL_EVIDENCE_RANK.get(old_strength, 0)
        new_rank = _TERMINAL_EVIDENCE_RANK.get(evidence_strength, 0)
        if old_status == status:
            return False
        # ``failed_verification`` is the explicit outcome of exhausting an
        # unknown window. It may replace an older unlabelled unknown verdict,
        # but never a local or GitHub-backed verdict.
        if new_rank <= old_rank and not (
            status == STATUS_FAILED_VERIFICATION and old_rank == 0
        ):
            return False
    try:
        update_sql = (
            "UPDATE daemon_jobs SET status=?, exit_code=?, completed_at=?, "
            "terminal_evidence_strength=? " + where_clause
        )
        cursor = conn.execute(
            update_sql,
            (status, exit_code, completed_at, evidence_strength, *params),
        )
    except sqlite3.OperationalError:
        cursor = conn.execute(
            "UPDATE daemon_jobs SET status=?, exit_code=?, completed_at=? " + where_clause,
            (status, exit_code, completed_at, *params),
        )
    return (cursor.rowcount or 0) > 0


def _extract_self_reported_timing(
    job_id: str, conn: Optional[sqlite3.Connection] = None
) -> Optional[dict]:
    """Parses a structured timing block from the job's own final transcript
    output, if present. Returns None when absent -- never raises."""
    close_conn = False
    try:
        if conn is None:
            get_db = _pkg("_get_db")
            if get_db is None:
                from synlynk import _get_db as get_db
            conn = get_db()
            close_conn = True
        row = conn.execute(
            "SELECT log_path FROM daemon_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        if not row:
            return None
        log_path = row[0]
        if not log_path:
            return None
        transcript = _read_job_log(log_path)
        if not transcript:
            return None
        tail = transcript[-4000:]
        match = re.search(r"SYNLYNK_TIMING_SELF_REPORT:\s*(\S.*)", tail)
        if not match:
            return None
        result = json.loads(match.group(1))
        if not isinstance(result, dict):
            return None
        return result
    except Exception:
        return None
    finally:
        if close_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _record_job_timing_metrics(conn, job_id: str, completed_at: str) -> None:
    try:
        row = conn.execute(
            "SELECT actual_harness, resolved_model, requested_harness, "
            "enqueued_at, started_at FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            return
        harness, model, _requested, enqueued_at, started_at = row

        def _parse(ts):
            if not ts:
                return None
            try:
                return time.mktime(time.strptime(ts, "%Y-%m-%dT%H:%M:%S"))
            except Exception:
                try:
                    clean_ts = ts.replace("Z", "+00:00")
                    return datetime.fromisoformat(clean_ts).timestamp()
                except Exception:
                    return None

        queue_s = None
        active_s = None
        t_enq, t_start, t_end = _parse(enqueued_at), _parse(started_at), _parse(completed_at)
        if t_enq is not None and t_start is not None:
            queue_s = t_start - t_enq
        if t_start is not None and t_end is not None:
            active_s = t_end - t_start

        try:
            sig = inspect.signature(_extract_self_reported_timing)
            if "conn" in sig.parameters:
                self_reported = _extract_self_reported_timing(job_id, conn=conn)
            else:
                self_reported = _extract_self_reported_timing(job_id)
        except TypeError:
            self_reported = _extract_self_reported_timing(job_id)

        cross_check = "absent"
        if self_reported is not None:
            try:
                if isinstance(self_reported, dict):
                    reported_active = self_reported.get("active_seconds")
                    if (
                        reported_active is not None
                        and not isinstance(reported_active, bool)
                        and isinstance(reported_active, (int, float))
                        and active_s is not None
                    ):
                        cross_check = (
                            "agree"
                            if abs(reported_active - active_s) < 5
                            else "disagree"
                        )
            except Exception:
                cross_check = "absent"

        self_reported_json = None
        if self_reported is not None:
            try:
                self_reported_json = json.dumps(self_reported)
            except Exception:
                self_reported_json = None

        conn.execute(
            """INSERT INTO job_timing_metrics
               (job_id, harness, model, queue_seconds, active_seconds,
                self_reported_json, cross_check_status)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(job_id) DO UPDATE SET
                 harness=excluded.harness, model=excluded.model,
                 queue_seconds=excluded.queue_seconds,
                 active_seconds=excluded.active_seconds,
                 self_reported_json=excluded.self_reported_json,
                 cross_check_status=excluded.cross_check_status""",
            (
                job_id,
                harness,
                model,
                queue_s,
                active_s,
                self_reported_json,
                cross_check,
            ),
        )
    except Exception:
        return


def _settle_daemon_job_terminal(
    conn,
    job_id: str,
    status: str,
    exit_code: Optional[int],
    completed_at: str,
    *,
    only_running: bool = True,
    terminal_claim_token=_UNSET_TERMINAL_CLAIM,
    release_reservation: bool = False,
    evidence_strength: str = "local",
    process_state: Optional[str] = None,
    effect_state: Optional[str] = None,
) -> bool:
    """Atomically persist already-observed process, effect, and capacity facts."""
    had_transaction = conn.in_transaction
    savepoint = f"settle_{uuid.uuid4().hex}"
    if had_transaction:
        conn.execute(f"SAVEPOINT {savepoint}")
    else:
        conn.execute("BEGIN IMMEDIATE")
    # PR1 shared decision entry point.  The compatibility status projection is
    # retained during the pilot, while the append-only ledger records the
    # evidence and the oracle's canonical shadow decision.
    try:
        settled = _persist_daemon_job_terminal(
            conn,
            job_id,
            status,
            exit_code,
            completed_at,
            only_running=only_running,
            terminal_claim_token=terminal_claim_token,
            evidence_strength=evidence_strength,
        )
        if not settled:
            if had_transaction:
                conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            else:
                conn.rollback()
            return False
        _record_job_timing_metrics(conn, job_id, completed_at)
        try:
            from synlynk.job_truth import canonical_status, record_evidence_and_reconcile
            terminal_ready = (
                None
                if process_state is None
                else process_state in {"stopped_verified", "cleanup_overridden"}
            )
            try:
                canonical_legacy_status = canonical_status(status)
            except ValueError:
                canonical_legacy_status = status
            retry_exhausted = (
                canonical_legacy_status == STATUS_FAILED_VERIFICATION
                and effect_state == "unknown"
            )
            forced_kind = {
                "timed_out": "timeout",
                "cancelled": "cancelled",
                "killed_zombie": "zombie",
                "circuit_breaker_tripped": "circuit_breaker",
            }.get(canonical_legacy_status)
            if forced_kind:
                record_evidence_and_reconcile(
                    conn,
                    job_id,
                    {
                        "kind": forced_kind,
                        "result": "true",
                        "source": "daemon_reconciliation",
                        "event_id": f"process:{job_id}:{completed_at}:{forced_kind}",
                        "observed_at": completed_at,
                        "exit_code": exit_code,
                        "process_live_at_observation": forced_kind == "circuit_breaker",
                    },
                    update_compatibility=False,
                    manage_transaction=False,
                    terminal_ready=terminal_ready,
                    retry_exhausted=retry_exhausted,
                )
            if effect_state in {"verified", "not_verified", "unknown"}:
                effect_result = {
                    "verified": "true", "not_verified": "false", "unknown": "unknown",
                }[effect_state]
                effect_evidence = {
                    "kind": "remote_effect",
                    "result": effect_result,
                    "source": "daemon_reconciliation",
                    "event_id": f"effect:{job_id}:{completed_at}:{effect_state}",
                    "observed_at": completed_at,
                    "causal_match": effect_state == "verified",
                }
                if effect_state == "verified":
                    effect_evidence.update({
                        "target_match": True,
                        "actor_match": True,
                        "sha_match": True,
                    })
                record_evidence_and_reconcile(
                    conn,
                    job_id,
                    effect_evidence,
                    update_compatibility=False,
                    manage_transaction=False,
                    terminal_ready=terminal_ready,
                    retry_exhausted=retry_exhausted,
                )
            record_evidence_and_reconcile(
                conn,
                job_id,
                {
                    "kind": "legacy_terminal_status",
                    "result": "true",
                    "source": "daemon_reconciliation",
                    "event_id": f"terminal:{job_id}:{completed_at}:{canonical_legacy_status}",
                    "observed_at": completed_at,
                    "exit_code": exit_code,
                    "legacy_status": canonical_legacy_status,
                },
                update_compatibility=False,
                manage_transaction=False,
                terminal_ready=terminal_ready,
                retry_exhausted=retry_exhausted,
            )
            if effect_state is not None:
                conn.execute(
                    "UPDATE job_terminal_decision SET effect_state=? "
                    "WHERE job_id=? AND revision=(SELECT MAX(revision) FROM job_terminal_decision WHERE job_id=?)",
                    (effect_state, job_id, job_id),
                )
        except (sqlite3.OperationalError, ValueError):
            # Unmigrated fixture databases are still supported by the
            # compatibility path; the next migration creates/backfills the ledger.
            pass
        if settled and process_state is not None:
            try:
                if process_state == "cleanup_unverified":
                    load_config_fn = _pkg("load_config")
                    config = load_config_fn() if load_config_fn else {}
                    timeout = float(
                        config.get("cleanup_verification_timeout_seconds", 300) or 300
                    )
                    deadline = (
                        datetime.now(timezone.utc) + timedelta(seconds=max(0, timeout))
                    ).isoformat()
                    conn.execute(
                        "UPDATE daemon_jobs SET process_state=?, "
                        "cleanup_deadline_at=COALESCE(cleanup_deadline_at, ?) WHERE job_id=?",
                        (process_state, deadline, job_id),
                    )
                else:
                    conn.execute(
                        "UPDATE daemon_jobs SET process_state=? WHERE job_id=?",
                        (process_state, job_id),
                    )
            except sqlite3.OperationalError:
                # Compatibility fixture/legacy DB; migration adds this axis.
                pass
        if settled and release_reservation:
            _release_daemon_job_reservation(conn, job_id, process_state=process_state)
        if had_transaction:
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        else:
            conn.commit()
    except Exception:
        if had_transaction:
            conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        else:
            conn.rollback()
        raise
    if settled:
        try:
            from synlynk.job_status_projection import record_shadow_comparison
            record_shadow_comparison(conn, job_id, manage_transaction=not had_transaction)
        except (sqlite3.OperationalError, ValueError):
            # Unmigrated fixture databases are still supported by the legacy
            # terminal path; the next migration creates the shadow table.
            if not had_transaction:
                conn.rollback()
    if settled:
        try:
            agent_row = conn.execute(
                "SELECT agent FROM daemon_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()
            agent_name = agent_row[0] if agent_row else None
        except Exception:
            agent_name = None
        from synlynk.quota_capture import note_job_settled
        note_job_settled(settled=True, harness=agent_name, job_id=job_id, status=status)
    return settled


def _claim_daemon_job_terminal(conn, job_id: str) -> Optional[str]:
    """Claim one running job generation before destructive zombie cleanup."""
    token = uuid.uuid4().hex
    cursor = conn.execute(
        "UPDATE daemon_jobs SET terminal_claim_token=? "
        "WHERE job_id=? AND status='running' AND terminal_claim_token IS NULL",
        (token, job_id),
    )
    if (cursor.rowcount or 0) == 1:
        conn.commit()
        return token
    return None


def _release_daemon_job_terminal_claim(conn, job_id: str, token: str) -> None:
    """Release a zombie claim when terminal evaluation could not complete."""
    conn.execute(
        "UPDATE daemon_jobs SET terminal_claim_token=NULL "
        "WHERE job_id=? AND status='running' AND terminal_claim_token=?",
        (job_id, token),
    )


def _release_daemon_job_terminal_claim_and_commit(conn, job_id: str, token: str) -> None:
    """Release a zombie claim and persist the retryable running state."""
    _release_daemon_job_terminal_claim(conn, job_id, token)
    conn.commit()


def _has_leaked_worktree(job_id: str, log_path: Optional[str]) -> bool:
    """Return whether a daemon job still has a worktree to clean up."""
    path = _daemon_job_worktree_path(job_id, log_path)
    return bool(path and os.path.exists(os.path.join(path, ".git")))


def _post_claim_zombie_evidence_is_valid(
    pid: Optional[int],
    exit_file: Optional[str],
    worktree_path: Optional[str],
    worktree_branch: Optional[str],
    started_at: Optional[str],
    inspect_fn,
    job_id: str,
    log_path: Optional[str],
) -> bool:
    """Return whether the post-claim evidence still supports zombie cleanup."""
    if exit_file and os.path.exists(exit_file):
        return False
    if pid is not None and _pid_is_alive(pid):
        return False
    if worktree_path:
        try:
            post_claim_git_state = inspect_fn(worktree_path, worktree_branch, started_at)
        except Exception:
            # An unavailable second read is uncertainty, not evidence of a
            # zombie.  Fail closed and let a later reconciliation retry.
            return False
        if _job_has_real_work_landed(post_claim_git_state):
            return False
    return bool(_has_leaked_worktree(job_id, log_path) or pid is None)


def _release_daemon_job_reservation(
    conn, job_id: str, *, process_state: Optional[str]
) -> None:
    """Release capacity only after cleanup is verified or explicitly overridden."""
    if process_state not in {"stopped_verified", "cleanup_overridden"}:
        return
    reservation = conn.execute(
        "SELECT id FROM harness_reservations WHERE job_id=? AND status='open'",
        (job_id,),
    ).fetchone()
    if reservation:
        conn.execute(
            "UPDATE harness_reservations SET status='released', released_at=CURRENT_TIMESTAMP "
            "WHERE id=? AND status='open'",
            (reservation[0],),
        )


def mark_daemon_job_terminal(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    status: str = "timed_out",
    exit_code: int = -9,
    completed_at: Optional[str] = None,
    effect_state: Optional[str] = None,
) -> bool:
    """Mark a *running* daemon_jobs row terminal. Returns True if a row changed.

    Used by ``jobs reap``, STALL/TIMEOUT auto-reap (#753), and hardened reconcile.
    Default status is ``timed_out`` (exit -9 = SIGKILL-ish) so platform ops can
    distinguish harness kills from ordinary task failures.
    """
    if not job_id:
        return False
    now = completed_at or time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        row = conn.execute(
            "SELECT status, termination_domain_json, requires_gh_write "
            "FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        row = conn.execute(
            "SELECT status, NULL, 0 FROM daemon_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
    if not row or row[0] != STATUS_RUNNING:
        return False
    load_config_fn = _pkg("load_config")
    config = load_config_fn() if load_config_fn else {}
    process_state = _resolve_persisted_termination_domain(
        conn, job_id, row[1], config
    )
    if effect_state is None:
        effect_state = "unknown" if bool(row[2]) else "not_required"
    return _settle_daemon_job_terminal(
        conn,
        job_id,
        status,
        exit_code,
        now,
        only_running=True,
        release_reservation=True,
        process_state=process_state,
        effect_state=effect_state,
    )


def auto_reap_job_from_sentinel(code: str, message: str) -> Optional[str]:
    """When STALL_NO_OUTPUT / HARNESS_INTERNAL_TIMEOUT fires, flip daemon_jobs.

    Parses ``job-<hex>`` from *message*, marks the row ``timed_out`` if still
    ``running``. No-op if the job is already terminal or not in this project DB.
    Returns the job_id when a row was updated, else None.
    """
    if code not in ("STALL_NO_OUTPUT", "HARNESS_INTERNAL_TIMEOUT"):
        return None
    m = re.search(r"(job-[a-f0-9]+)", message or "", re.I)
    if not m:
        return None
    job_id = m.group(1)
    get_db = _pkg("_get_db")
    if get_db is None:
        return None
    try:
        conn = get_db()
    except Exception:
        return None
    try:
        row = conn.execute(
            "SELECT agent, started_at, log_path, requires_gh_write, gh_write_target, "
            "gh_write_author, gh_write_expect FROM daemon_jobs "
            "WHERE job_id=? AND status='running'",
            (job_id,),
        ).fetchone()
        if not row:
            return None

        agent, started_at, log_path, requires_gh_write, target, author, expect = row
        exit_code = None
        exit_marker_present = bool(log_path and os.path.exists(log_path + ".exit"))
        if exit_marker_present:
            try:
                with open(log_path + ".exit") as f:
                    exit_code = int(f.read().strip())
            except (OSError, TypeError, ValueError):
                pass

        worktree_path = _daemon_job_worktree_path(job_id, log_path)
        git_state = None
        if worktree_path:
            inspect_fn = _worktree_git_state_inspector()
            try:
                git_state = inspect_fn(
                    worktree_path, f"dispatch/{agent}/{job_id}", started_at
                )
            except Exception:
                git_state = None
        status, terminal_exit_code, _, _ = _gtv_status_for_daemon_exit(exit_code, git_state)
        status, verified = _apply_gh_write_verification(
            conn, job_id, requires_gh_write, target, status,
            since=started_at, expect_author=author, expect=expect or "closed",
        )
        # A sentinel can race the shell wrapper's `.exit` write.  A verified
        # GitHub effect is success evidence, not evidence of a timeout.
        if (
            requires_gh_write and verified == "true" and
            status == "timed_out"
        ):
            status, terminal_exit_code = "done", 0

        # Effect verification may update retry counters.  Finish that small
        # transaction before process signaling/inspection begins.
        if conn.in_transaction:
            conn.commit()
        if mark_daemon_job_terminal(
            conn,
            job_id,
            status=status,
            exit_code=terminal_exit_code,
            effect_state=_effect_state_after_verification(
                verified, bool(requires_gh_write)
            ),
        ):
            conn.commit()
            return job_id
        return None
    except Exception:
        return None
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _iter_project_state_dbs(*, all_projects: bool = False) -> list:
    """Return state.db paths to scan for reap.

    Default: current project DB only. ``all_projects=True`` walks
    ``~/.synlynk/projects/*/state.db``.
    """
    if all_projects:
        root = os.path.expanduser("~/.synlynk/projects")
        if not os.path.isdir(root):
            return []
        out = []
        for name in sorted(os.listdir(root)):
            db = os.path.join(root, name, "state.db")
            if os.path.isfile(db):
                out.append(db)
        return out
    resolve = _pkg("_resolve_db_path")
    if resolve is not None:
        try:
            path = resolve()
            if path and os.path.isfile(path):
                return [path]
        except Exception:
            pass
    # Fallback: open current project via _get_db and read its path
    get_db = _pkg("_get_db")
    if get_db is None:
        return []
    try:
        conn = get_db()
        try:
            row = conn.execute("PRAGMA database_list").fetchone()
            # (seq, name, file)
            if row and row[2]:
                return [row[2]]
        finally:
            conn.close()
    except Exception:
        pass
    return []


def scan_zombie_running_jobs(db_path: str) -> list:
    """List ``status=running`` rows in *db_path* whose PID is dead or null.

    Each item: ``{job_id, agent, pid, started_at, project, action}`` where
    action is ``reap`` (dead/null) or ``keep`` (alive).
    """
    project = os.path.basename(os.path.dirname(db_path))
    out = []
    try:
        conn = sqlite3.connect(
            f"file:{os.path.abspath(db_path)}?mode=ro", uri=True, timeout=30.0
        )
    except Exception:
        return out
    try:
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(daemon_jobs)")}
            if "superseded_by" in cols:
                query = (
                    "SELECT job_id, agent, pid, started_at FROM daemon_jobs "
                    "WHERE status='running' AND (superseded_by IS NULL OR superseded_by = '')"
                )
            else:
                query = (
                    "SELECT job_id, agent, pid, started_at FROM daemon_jobs "
                    "WHERE status='running'"
                )
            rows = conn.execute(query).fetchall()
        except sqlite3.Error:
            return out
        for job_id, agent, pid, started_at in rows:
            alive = _pid_is_alive(pid)
            out.append({
                "job_id": job_id,
                "agent": agent or "?",
                "pid": pid,
                "started_at": started_at,
                "project": project,
                "db_path": db_path,
                "action": "keep" if alive else "reap",
            })
    finally:
        conn.close()
    return out


find_reapable_zombies = scan_zombie_running_jobs


def apply_reap_zombies(
    candidates: list,
    *,
    status: str = "timed_out",
    exit_code: int = -9,
) -> list:
    """Apply terminal status to candidates with action=='reap'. Mutates DB.

    Returns the list of successfully reaped items (with ``reaped_at`` set).
    """
    by_db: dict = {}
    for c in candidates:
        if c.get("action") != "reap":
            continue
        by_db.setdefault(c["db_path"], []).append(c)

    reaped = []
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    canonical = None
    get_db = _pkg("_get_db")
    get_state_db_path = _pkg("get_state_db_path")
    if get_state_db_path is not None:
        try:
            canonical = os.path.realpath(get_state_db_path())
        except Exception:
            canonical = None
    for db_path, items in by_db.items():
        # Zombie reaping is a write.  Never mutate a legacy/copy discovered by
        # the all-projects inventory; only the centrally selected ledger may be
        # changed.  Inspection of other ledgers remains read-only above.
        if get_db is None:
            continue
        if not _pkg("_IS_TESTING", False) and (
            canonical is None or os.path.realpath(db_path) != canonical
        ):
            continue
        try:
            conn = get_db(db_path=db_path)
        except Exception:
            continue
        try:
            for c in items:
                if mark_daemon_job_terminal(
                    conn, c["job_id"], status=status, exit_code=exit_code, completed_at=now
                ):
                    c = dict(c)
                    c["reaped_at"] = now
                    c["status"] = status
                    c["exit_code"] = exit_code
                    reaped.append(c)
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        finally:
            conn.close()
    return reaped


def cmd_jobs_reap(apply: bool = False, all_projects: bool = False) -> int:
    """Dry-run (default) or apply reaping of dead-PID ``running`` daemon jobs.

    Returns process exit code: 0 always on success (including "nothing to reap");
    1 on hard failure to scan.
    """
    dbs = _iter_project_state_dbs(all_projects=all_projects)
    if not dbs:
        print("  No project state.db found to scan.")
        return 1

    candidates = []
    for db in dbs:
        candidates.extend(scan_zombie_running_jobs(db))

    to_reap = [c for c in candidates if c["action"] == "reap"]
    to_keep = [c for c in candidates if c["action"] == "keep"]

    mode = "APPLY" if apply else "DRY-RUN"
    scope = "all projects" if all_projects else "current project"
    print(f"\n  {_BOLD}synlynk jobs reap{_RESET}  [{mode}]  scope={scope}")
    print(f"  dbs={len(dbs)}  running={len(candidates)}  "
          f"dead/null={len(to_reap)}  alive={len(to_keep)}\n")

    if to_reap:
        print(f"  {'JOB ID':14}  {'AGENT':8}  {'PID':8}  {'STARTED':20}  PROJECT")
        print("  " + "─" * 72)
        for c in to_reap:
            pid_s = str(c["pid"]) if c["pid"] is not None else "null"
            started = (c.get("started_at") or "—")[:20]
            print(
                f"  {c['job_id']:14}  {c['agent']:8}  {pid_s:8}  "
                f"{started:20}  {c['project']}"
            )
    else:
        print("  No dead-PID running jobs.")

    if to_keep and all_projects:
        print(f"\n  {_DIM}Kept alive ({len(to_keep)}):{_RESET}")
        for c in to_keep[:20]:
            print(f"    {c['job_id']} pid={c['pid']} agent={c['agent']} @ {c['project']}")
        if len(to_keep) > 20:
            print(f"    … +{len(to_keep) - 20} more")

    if not apply:
        if to_reap:
            print(
                f"\n  Dry-run only — re-run with {_BOLD}--apply{_RESET} to mark "
                f"{len(to_reap)} job(s) timed_out (exit_code=-9).\n"
            )
        else:
            print()
        return 0

    reaped = apply_reap_zombies(to_reap)
    try:
        from synlynk.worktree_lease import audit_and_reclaim_stale_worktree_leases
        stale_wt = audit_and_reclaim_stale_worktree_leases()
        if stale_wt:
            print(f"  Reclaimed {len(stale_wt)} stale worktree lease(s).")
    except Exception:
        pass
    print(
        f"\n  {_GREEN}Reaped {len(reaped)}{_RESET} → status=timed_out exit_code=-9"
        f"  (kept alive: {len(to_keep)})\n"
    )
    return 0


def reclaim_stranded_stories(
    max_age_minutes: int = 30,
    dry_run: bool = False,
    conn=None,
) -> List[Dict[str, Any]]:
    """Detect and revert orphaned claimed stories ('in_progress') to 'ready' (#1507).

    A story is stranded when:
    1. It is marked 'in_progress'.
    2. No daemon job exists for it, or all associated running jobs have a dead PID.
    """
    owns_conn = False
    if conn is None:
        try:
            from synlynk import _get_db
            conn = _get_db()
            owns_conn = True
        except Exception:
            return []
    if conn is None:
        return []

    now = time.time()
    reclaimed = []

    try:
        rows = conn.execute(
            "SELECT story_id, title FROM stories WHERE status='in_progress' OR readiness='in_progress'"
        ).fetchall()

        for story_id, title in rows:
            job_rows = conn.execute(
                "SELECT job_id, agent, status, pid, started_at FROM daemon_jobs "
                "WHERE story_id=? AND status IN ('running', 'queued') ORDER BY rowid DESC",
                (story_id,),
            ).fetchall()

            has_active_worker = False
            for job_id, agent, j_status, pid, started_at in job_rows:
                if j_status == "running" and pid is not None:
                    if _pid_is_alive(pid):
                        has_active_worker = True
                        break

            if not has_active_worker:
                lease_row = conn.execute(
                    "SELECT pid FROM task_leases WHERE story_id=? AND status='active' "
                    "ORDER BY rowid DESC LIMIT 1",
                    (story_id,),
                ).fetchone()
                if lease_row and lease_row[0] is not None and _pid_is_alive(lease_row[0]):
                    has_active_worker = True

            if not has_active_worker:
                reclaimed.append({
                    "story_id": story_id,
                    "title": title,
                    "reclaimed": not dry_run,
                })
                if not dry_run:
                    terminal_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    for job_id, agent, j_status, pid, started_at in job_rows:
                        if j_status == "running":
                            _settle_daemon_job_terminal(
                                conn,
                                job_id,
                                "failed",
                                137,
                                terminal_at,
                                only_running=True,
                                process_state=_terminal_process_state(conn, job_id),
                                effect_state="unknown",
                            )
                    conn.execute(
                        "UPDATE stories SET status='ready', readiness='ready' WHERE story_id=?",
                        (story_id,),
                    )
                    try:
                        conn.execute(
                            "UPDATE task_leases SET status='expired' WHERE story_id=? AND status='active'",
                            (story_id,),
                        )
                    except Exception:
                        pass

        if not dry_run and reclaimed:
            conn.commit()
            try:
                from synlynk import _generate_todo_md
                _generate_todo_md()
            except Exception:
                pass
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    return reclaimed


def _ensure_task_leases_columns(conn) -> None:
    """Ensure pid and harness columns exist on task_leases if table is present."""
    if conn is None:
        return
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(task_leases)")}
        if cols and "pid" not in cols:
            conn.execute("ALTER TABLE task_leases ADD COLUMN pid INTEGER")
        if cols and "harness" not in cols:
            conn.execute("ALTER TABLE task_leases ADD COLUMN harness TEXT")
        conn.commit()
    except Exception:
        pass


def acquire_task_lease(
    story_id: str,
    leased_by: str,
    duration_seconds: int = 1800,
    pid: int = None,
    harness: str = None,
    override: bool = False,
    conn=None,
) -> dict:
    """Acquire a coordinator claim and preserve the task lease response."""
    from synlynk import _get_db, coordinator

    owns_conn = conn is None
    try:
        if owns_conn:
            try:
                conn = _get_db()
            except Exception:
                return {"acquired": False, "reason": "db_unavailable"}
        if conn is None:
            return {"acquired": False, "reason": "db_unavailable"}
        result = coordinator.admit_story_claim(
            conn, alias=story_id, owner_session=leased_by, harness=harness,
            lease_seconds=duration_seconds, override=override,
            pid=pid if pid is not None else os.getpid(),
        )
        if not result["admitted"]:
            reason = result["reason"]
            return {
                "acquired": False,
                "reason": "already_leased" if reason == "already_owned" else reason,
                **{key: result[key] for key in ("leased_by", "harness", "expires_at", "detail")
                   if key in result},
            }
        return {
            "acquired": True, "lease_id": result["attempt_id"], "story_id": result["story_id"],
            "leased_by": leased_by, "harness": harness, "expires_at": result["expires_at"],
        }
    except (OSError, sqlite3.OperationalError):
        return {"acquired": False, "reason": "db_unavailable"}
    finally:
        if owns_conn and conn is not None:
            conn.close()


def complete_coordinated_worker(conn, attempt_id, token):
    """Complete the ledger attempt using the worker's original launch token."""
    from synlynk import coordinator

    return coordinator.complete(conn, attempt_id, token)


def renew_task_lease(
    story_id: str,
    leased_by: str,
    extend_seconds: int = 1800,
    conn=None,
) -> bool:
    """Send a heartbeat to renew the active task lease on a story."""
    owns_conn = False
    if conn is None:
        try:
            from synlynk import _get_db
            conn = _get_db()
            owns_conn = True
        except Exception:
            return False
    if conn is None:
        return False

    now = time.time()
    expires_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + extend_seconds))
    now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))

    try:
        res = conn.execute(
            "UPDATE task_leases SET heartbeat_at=?, expires_at=? "
            "WHERE story_id=? AND leased_by=? AND status='active'",
            (now_str, expires_at, story_id, leased_by),
        )
        conn.commit()
        return res.rowcount > 0
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def heartbeat_claims_for_pid(pid: int, extend_seconds: int = 2700, conn=None) -> int:
    """Renew every active task_lease held by the given PID. Returns count renewed."""
    owns_conn = False
    if conn is None:
        try:
            from synlynk import _get_db
            conn = _get_db()
            owns_conn = True
        except Exception:
            return 0
    if conn is None:
        return 0

    try:
        now = time.time()
        now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        expires_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + extend_seconds))
        cur = conn.execute(
            "UPDATE task_leases SET heartbeat_at=?, expires_at=? WHERE pid=? AND status='active'",
            (now_str, expires_at, pid),
        )
        conn.commit()
        return cur.rowcount
    except sqlite3.OperationalError:
        return 0
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def heartbeat_claims_by_story_ids(claim_leases: dict, extend_seconds: int = 2700, conn=None) -> int:
    """Renew the active task_lease for each {story_id: lease_id} this checkout holds.

    Renewal is scoped to the exact ``lease_id`` the marker was issued for, not
    just the story_id. If another session force-took the story via
    ``--override``, the active lease row now has a different lease_id; a
    stale marker from the original checkout then renews zero rows instead of
    silently extending the replacement claimant's lease (gh:#2511, found by
    cross-harness review on PR #2524).
    """
    if not claim_leases:
        return 0
    owns_conn = False
    if conn is None:
        try:
            from synlynk import _get_db
            conn = _get_db()
            owns_conn = True
        except Exception:
            return 0
    if conn is None:
        return 0

    try:
        now = time.time()
        now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        expires_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + extend_seconds))
        renewed = 0
        for story_id, lease_id in claim_leases.items():
            cur = conn.execute(
                "UPDATE task_leases SET heartbeat_at=?, expires_at=? "
                "WHERE story_id=? AND lease_id=? AND status='active'",
                (now_str, expires_at, story_id, lease_id),
            )
            renewed += cur.rowcount
        conn.commit()
        return renewed
    except sqlite3.OperationalError:
        return 0
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def release_task_lease(
    story_id: str,
    leased_by: str,
    new_status: str = "done",
    conn=None,
) -> bool:
    """Release a legacy claim or cancel a launch that has not started."""
    from synlynk.coordinator import _write_transaction

    owns_conn = False
    if conn is None:
        try:
            from synlynk import _get_db
            conn = _get_db()
            owns_conn = True
        except Exception:
            return False
    if conn is None:
        return False

    try:
        with _write_transaction(conn):
            # Serialize with worker-start CAS. A running or parked attempt
            # requires a fenced yield and effect reconciliation to release.
            if conn.execute(
                """SELECT 1 FROM attempts JOIN task_leases ON lease_id=attempt_id
                   WHERE story_id=? AND leased_by=?
                     AND attempts.status IN ('running', 'parked', 'revoking', 'yielding')""",
                (story_id, leased_by),
            ).fetchone():
                return False
            conn.execute(
                """UPDATE attempts SET status='abandoned'
                   WHERE status IN ('active', 'launching') AND attempt_id IN (
                       SELECT lease_id FROM task_leases
                       WHERE story_id=? AND leased_by=? AND status='active')""",
                (story_id, leased_by),
            )
            conn.execute(
                "UPDATE task_leases SET status='released' WHERE story_id=? AND leased_by=? AND status='active'",
                (story_id, leased_by),
            )
            if new_status:
                conn.execute(
                    "UPDATE stories SET status=?, readiness=? WHERE story_id=?",
                    (new_status, new_status, story_id),
                )
        return True
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def get_active_lease(story_id: str, conn=None) -> Optional[dict]:
    """Retrieve the currently active lease for a story."""
    owns_conn = False
    if conn is None:
        try:
            from synlynk import _get_db
            conn = _get_db()
            owns_conn = True
        except Exception:
            return None
    if conn is None:
        return None

    try:
        _ensure_task_leases_columns(conn)
        row = conn.execute(
            "SELECT lease_id, story_id, leased_by, pid, harness, acquired_at, heartbeat_at, expires_at, status "
            "FROM task_leases WHERE story_id=? AND status='active' ORDER BY rowid DESC LIMIT 1",
            (story_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "lease_id": row[0],
            "story_id": row[1],
            "leased_by": row[2],
            "pid": row[3],
            "harness": row[4],
            "acquired_at": row[5],
            "heartbeat_at": row[6],
            "expires_at": row[7],
            "status": row[8],
        }
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def cmd_story_reclaim(max_age_minutes: int = 30, dry_run: bool = False) -> int:
    """CLI handler for `synlynk story reclaim`."""
    reclaimed = reclaim_stranded_stories(max_age_minutes=max_age_minutes, dry_run=dry_run)
    mode = "DRY-RUN" if dry_run else "RECLAIMED"
    print(f"\n  {_BOLD}synlynk story reclaim{_RESET}  [{mode}]  found={len(reclaimed)}")
    for r in reclaimed:
        print(f"  ✓ {r['story_id']:16}  {r['title']}")
    print()
    return 0


def cmd_story_claim(
    story_id: str,
    harness: str = None,
    duration_seconds: int = 2700,
    override: bool = False,
) -> int:
    """CLI handler for `synlynk story claim` (gh:#2511)."""
    import socket
    from synlynk.context import detect_active_home_harness

    effective_harness = harness or detect_active_home_harness()
    session_id = f"{effective_harness}:{socket.gethostname()}:{os.getpid()}"

    result = acquire_task_lease(
        story_id,
        session_id,
        duration_seconds=duration_seconds,
        pid=os.getpid(),
        harness=effective_harness,
        override=override,
    )

    if result["acquired"]:
        from synlynk.session import _add_active_claim
        try:
            _add_active_claim(result["story_id"], result["lease_id"])
        except OSError:
            pass
        print(f"\n  {_BOLD}synlynk story claim{_RESET}  story={story_id}  harness={effective_harness}  session={session_id}")
        print(f"  Claim active until {result['expires_at']}\n")
        return 0

    if result["reason"] != "already_leased":
        print(f"  Story {story_id} claim refused: {result.get('detail', result['reason'])}")
        return 1
    print(f"\n  {_BOLD}synlynk story claim{_RESET}  REFUSED — story={story_id} already claimed")
    print(f"  Held by harness={result.get('harness')}  leased_by={result.get('leased_by')}  expires_at={result.get('expires_at')}")
    print("  Pass --override to force-take this claim.\n")
    return 1


def _existing_terminal_summary_truth(job_id: str) -> Optional[tuple]:
    """If a high-confidence terminal job summary already exists, prefer it.

    Returns ``(db_status, exit_code)`` or None. Prevents #753 dead-PID reconcile
    from clobbering a real completion that already wrote its summary while the
    daemon_jobs row was still stuck at ``running`` (race covered by
    test_chore_synlynk_jobs_all_shows_stale_faile_terminal_summary_survives_daemon_reconcile).
    """
    path_fn = _pkg("_job_summary_path")
    label_fn = _pkg("_summary_status_label")
    if path_fn is None:
        return None
    try:
        path = path_fn(job_id)
    except Exception:
        return None
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        return None
    label = label_fn(text) if label_fn else None
    if not label:
        return None
    m = re.match(r"^OK \(exit (\d+)\)$", label)
    if m:
        return ("done", int(m.group(1)))
    m = re.match(r"^FAILED \(exit (-?\d+)\)$", label)
    if m:
        return ("failed", int(m.group(1)))
    return None


def _daemon_job_base_sha(conn, job_id: str) -> Optional[str]:
    """Return the dispatch-time base commit stored for a daemon job, if any."""
    try:
        row = conn.execute(
            "SELECT base_sha FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row or not row[0]:
        return None
    return str(row[0])


def _daemon_job_worktree_path(job_id: str, log_path: Optional[str] = None) -> Optional[str]:
    """Best-effort worktree directory for a daemon job (for GTV)."""
    candidates = []
    if log_path:
        norm = os.path.abspath(log_path).replace("\\", "/")
        marker = "/worktrees/"
        if marker in norm:
            # Use rsplit to bind to the innermost nested worktree, preventing outer worktree deletion (#1369)
            prefix, after = norm.rsplit(marker, 1)
            job_dir = after.split("/", 1)[0]
            candidates.append(f"{prefix}/worktrees/{job_dir}")
    candidates.append(os.path.abspath(os.path.join("worktrees", job_id)))
    for path in candidates:
        if path and os.path.isdir(path):
            return path
    return None


def _reconcile_max_age_days() -> float:
    """Return configured age cutoff (days) for terminal jobs.json records."""
    load_config_fn = _pkg("load_config")
    config = load_config_fn() if load_config_fn else {}
    raw = config.get("reconcile_max_age_days") if isinstance(config, dict) else None
    if raw is None:
        return 7.0
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 7.0


def _is_record_past_age_cutoff(ended_at: Optional[str], cutoff_dt: datetime) -> bool:
    """Return True when a jobs.json record's ended_at precedes cutoff_dt."""
    ended_dt = _parse_iso8601(ended_at, naive_as="local")
    if ended_dt is None:
        return False
    return ended_dt < cutoff_dt


def _can_settle_terminal_row(
    old_status: str,
    old_strength: Optional[str],
    requires_gh_write: Any,
    attempted_status: str,
    gh_write_verification_attempts: int = 0,
    cross_branch_pr: Optional[str] = None,
) -> bool:
    """Return whether an already-terminal daemon_jobs row can change from jobs.json."""
    old_rank = _TERMINAL_EVIDENCE_RANK.get(old_strength or "unknown", 0)
    if old_rank >= 2:
        return False
    if not requires_gh_write:
        return old_rank == 0 and old_status != attempted_status
    if old_status in ("done", STATUS_ALREADY_DONE, "cancelled", "killed_zombie", STATUS_CIRCUIT_BREAKER_TRIPPED):
        return False
    if (
        old_status == STATUS_FAILED_VERIFICATION
        and not cross_branch_pr
        and int(gh_write_verification_attempts or 0) >= _GH_WRITE_VERIFICATION_RETRY_CAP
    ):
        return False
    if old_status == attempted_status and old_status not in ("failed_unverified", "succeeded_gh_write_failed"):
        return False
    return True


def _mark_reconcile_terminal_skipped(conn, job_id: str) -> None:
    """Persist in state.db that this terminal jobs.json record is not settleable."""
    try:
        conn.execute(
            "UPDATE daemon_jobs SET reconcile_terminal_skipped=1 WHERE job_id=?",
            (job_id,),
        )
    except sqlite3.OperationalError:
        pass


def _reconcile_terminal_jobs_json(conn, allow_network: bool = True) -> int:
    """Apply terminal flat-file events with monotonic evidence strength.

    ``jobs.json`` is a legacy event/projection store, while ``daemon_jobs`` is
    the store used by ``synlynk jobs``.  A process can finish after writing the
    flat-file record but before the daemon updates SQLite, leaving the latter
    permanently running because normal daemon reconciliation only scans running
    processes.  Treat terminal flat-file records as idempotent terminal events:
    Older versions only updated running rows. That absorbed a weak local
    verdict forever when a later GitHub verification became available. A
    terminal event is now revisable when its evidence is stronger, while a
    same-strength or weaker verdict remains untouched.
    """
    terminal_statuses = {
        "completed": "done",
        "done": "done",
        "failed": "failed",
        "failed_unverified": "failed",
        "permission_denied": "permission_denied",
        "task_delivery_failed": "failed",
        "SCOPE_VIOLATION": "failed",
        "succeeded_gh_write_failed": "succeeded_gh_write_failed",
    }
    terminal_jobs = {}
    for job in _load_jobs():
        job_id = job.get("id") or job.get("job_id")
        status = terminal_statuses.get(job.get("status"))
        if job_id and status:
            terminal_jobs[job_id] = (job, status)

    if not terminal_jobs:
        return 0

    ensure_cols = _pkg("_ensure_daemon_job_columns")
    if ensure_cols is None:
        from synlynk.dispatch import _ensure_daemon_job_columns as ensure_cols
    ensure_cols(conn, {
        "terminal_evidence_strength": "TEXT NOT NULL DEFAULT 'unknown'",
        "gh_write_verification_attempts": "INTEGER NOT NULL DEFAULT 0",
        "reconcile_terminal_skipped": "INTEGER NOT NULL DEFAULT 0",
        "cross_branch_pr": "TEXT",
    })

    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=_reconcile_max_age_days())
    repaired = 0
    dirty = False
    for job_id, (job, status) in terminal_jobs.items():
        row = conn.execute(
            "SELECT status, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect, "
            "worktree_path, worktree_branch, COALESCE(terminal_evidence_strength, 'unknown'), "
            "COALESCE(gh_write_verification_attempts, 0), "
            "COALESCE(reconcile_terminal_skipped, 0), cross_branch_pr "
            "FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            continue
        (
            old_status, requires_gh_write, target, author, expect,
            worktree_path, worktree_branch, old_strength,
            gh_attempts, already_skipped, cross_branch_pr,
        ) = row
        is_non_terminal = old_status in (STATUS_RUNNING, "queued", STATUS_PENDING_VERIFICATION)
        if not is_non_terminal:
            if already_skipped:
                continue
            if _is_record_past_age_cutoff(job.get("ended_at"), cutoff_dt):
                continue
            if not _can_settle_terminal_row(
                old_status,
                old_strength,
                requires_gh_write,
                status,
                gh_write_verification_attempts=gh_attempts,
                cross_branch_pr=cross_branch_pr,
            ):
                _mark_reconcile_terminal_skipped(conn, job_id)
                dirty = True
                continue

        evidence_strength = "local"
        preferred_path = worktree_path or _daemon_job_worktree_path(job_id, job.get("log_path"))
        preferred_branch = worktree_branch or job.get("worktree_branch")
        if is_non_terminal:
            preferred_state = None
            if preferred_path:
                try:
                    preferred_state = _invoke_worktree_git_inspector(
                        _worktree_git_state_inspector(),
                        preferred_path, preferred_branch, job.get("started_at"),
                        None, job.get("base_sha"),
                    )
                except Exception:
                    preferred_state = None
            pre_guard_status = status
            status = _guard_unpushed_branch(
                conn, job_id, status, preferred_path, preferred_branch, preferred_state,
                job.get("started_at"),
                allow_network=allow_network,
            )
            if _unpushed_branch_retry_pending(conn, job_id, pre_guard_status, status):
                confirmed = False
                if preferred_branch and allow_network:
                    confirmed = github_branch_effect_verified(
                        preferred_branch, since=job.get("started_at")
                    ) is True
                if confirmed:
                    try:
                        conn.execute(
                            "UPDATE daemon_jobs SET unpushed_branch_check_attempts=0 WHERE job_id=?",
                            (job_id,),
                        )
                    except sqlite3.OperationalError:
                        pass
                else:
                    conn.commit()
                    continue
        if requires_gh_write:
            status, verified = _verify_daemon_terminal_status(
                conn,
                job_id,
                requires_gh_write,
                target or job.get("gh_write_target"),
                status,
                job.get("started_at"),
                author or job.get("gh_write_author"),
                expect or job.get("gh_write_expect"),
                worktree_branch=preferred_branch,
                allow_network=allow_network,
            )
            dirty = True
            if verified == "true" or verified == "false":
                evidence_strength = "github"
            elif verified == "unknown":
                evidence_strength = "unknown"
                if is_non_terminal and _gh_write_verification_retry_pending(conn, job_id, True, verified):
                    conn.commit()
                    continue
                status = STATUS_FAILED_VERIFICATION
        else:
            verified = None
        exit_code = job.get("exit_code")
        status, exit_code = _terminal_status_after_verification(
            status, exit_code, verified, bool(requires_gh_write)
        )
        completed_at = job.get("ended_at") or time.strftime("%Y-%m-%dT%H:%M:%S")
        if _settle_daemon_job_terminal(
            conn, job_id, status, exit_code, completed_at, only_running=False,
            evidence_strength=evidence_strength,
            effect_state=_effect_state_after_verification(
                verified, bool(requires_gh_write)
            ),
            process_state=_terminal_process_state(conn, job_id),
        ):
            repaired += 1
            if not is_non_terminal and verified == "unknown":
                _mark_reconcile_terminal_skipped(conn, job_id)
                dirty = True
            emit_event(
                "job_terminal",
                {
                    "job_id": job_id,
                    "status": status,
                    "gh_write_verified": verified,
                    "source": "jobs.json",
                },
                emitted_by="_reconcile_terminal_jobs_json",
            )
        elif is_non_terminal and old_status != status:
            _RECONCILE_NOOP_COUNTER["count"] += 1
            print(
                f"  [reconcile] no-op: jobs.json terminal record for {job_id} "
                f"(attempted status={status}, evidence={evidence_strength}) "
                f"could not be applied -- daemon_jobs row was not in a "
                f"settleable state (old_status={old_status})",
                file=sys.stderr,
            )
        elif not is_non_terminal:
            _mark_reconcile_terminal_skipped(conn, job_id)
            dirty = True
    if repaired or dirty:
        conn.commit()
    return repaired

def _dispatch_cost_pr_number(log_text: str) -> int | None:
    from synlynk.verify_effects import extract_transcript_gh_evidence

    number = extract_transcript_gh_evidence(log_text).get("pr_number")
    return int(number) if number else None


def _ensure_daemon_job_cost_entry(
    job_id: str,
    agent: str,
    story_id: Optional[str],
    log_text: str = "",
    conn=None,
) -> bool:
    """Write a cost_entries row for *job_id* if none exists yet (Epic A2 / #752).

    Returns True when a new row was written. If the row cannot be written, the
    daemon job receives a durable ``cost_missing_reason`` marker so a terminal
    job is never mistaken for an unaccounted-for zero-cost job.
    """
    owns_conn = conn is None
    get_db = _pkg("_get_db")
    if owns_conn:
        if not get_db:
            print(f"cost capture failed for {job_id}: _get_db unavailable", file=sys.stderr)
            return False
        try:
            conn = get_db()
        except Exception as exc:
            print(f"cost capture failed for {job_id}: {exc}", file=sys.stderr)
            return False
    try:
        row = conn.execute(
            "SELECT actual_harness, resolved_model FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if row and row[0] and agent and row[0] != agent:
            raise CostAttributionMismatch(
                f"cost_entries write for {job_id} requested agent={agent!r} but "
                f"daemon_jobs.actual_harness={row[0]!r} -- refusing silent write"
            )
        try:
            existing = conn.execute(
                "SELECT 1 FROM cost_entries_effective WHERE job_id=?", (job_id,)
            ).fetchone()
        except sqlite3.Error as exc:
            _mark_daemon_job_cost_missing(conn, job_id, f"{type(exc).__name__}: {exc}")
            return False
        if existing:
            return False
        update_fn = _pkg("update_costs")
        if not update_fn:
            _mark_daemon_job_cost_missing(conn, job_id, "update_costs unavailable")
            return False
        extract = _pkg("extract_tokens")
        in_tokens, out_tokens = 0, 0
        cache_read_tokens = 0
        basis = "none"
        turn_breakdown = None
        if extract and log_text:
            try:
                token_counts = extract(log_text, agent=agent or "")
                in_tokens, out_tokens = token_counts
                cache_read_tokens = int(getattr(token_counts, "cache_read_tokens", 0) or 0)
                basis = getattr(token_counts, "basis", "none")
                turn_breakdown = getattr(token_counts, "turns", None) or None
            except Exception:
                in_tokens, out_tokens = 0, 0
                cache_read_tokens = 0
        model_version = None
        extract_mv = _pkg("extract_model_version")
        if extract_mv and log_text:
            try:
                model_version = extract_mv(log_text, agent=agent or "")
            except Exception:
                model_version = None
        try:
            update_fn(
                f"{agent or '?'} job {job_id}",
                in_tokens,
                out_tokens,
                0,
                cache_read_tokens=cache_read_tokens,
                model_version=model_version,
                story_id=story_id,
                agent=agent or "",
                basis=basis,
                job_id=job_id,
                harness=agent or "",
                turn_breakdown=turn_breakdown,
                pr_number=_dispatch_cost_pr_number(log_text),
            )
            try:
                recorded = conn.execute(
                    "SELECT 1 FROM cost_entries_effective WHERE job_id=?", (job_id,)
                ).fetchone()
            except Exception:
                recorded = None
            if recorded:
                return True
            _mark_daemon_job_cost_missing(
                conn, job_id, "update_costs returned without a cost_entries row"
            )
            return False
        except CostAttributionMismatch:
            raise
        except Exception as exc:
            _mark_daemon_job_cost_missing(conn, job_id, f"{type(exc).__name__}: {exc}")
            return False
    finally:
        if owns_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _mark_daemon_job_cost_missing(conn, job_id: str, reason: str) -> None:
    """Record why a terminal daemon job has no cost ledger row."""
    print(f"cost capture failed for {job_id}: {reason}", file=sys.stderr)
    try:
        conn.execute(
            "UPDATE daemon_jobs SET cost_missing_reason=? "
            "WHERE job_id=? AND (cost_missing_reason IS NULL OR cost_missing_reason='')",
            (reason[:1000], job_id),
        )
        conn.commit()
    except Exception as exc:
        print(f"  ⚠ cost-missing marker failed for {job_id}: {exc}")


def _gtv_status_for_daemon_exit(
    exit_code: Optional[int],
    git_state: Optional[dict],
    structured_telemetry: Optional[dict] = None,
) -> tuple:
    """Ground-truth status for a reaped daemon job (#331 / #579 / Epic A1).

    Returns ``(status, exit_code, summary_status, summary_note)``.
    Never leaves successful work as open-ended ``unknown`` with 0 files.
    """
    # Claude/Codex terminal JSON is the primary completion signal.  Keep the
    # process-exit/git logic below as the explicit fallback for other harnesses
    # and malformed structured output.
    if structured_telemetry and structured_telemetry.get("available"):
        if structured_telemetry.get("completed") is True:
            return ("done", 0, None, "structured harness completion event")
        if structured_telemetry.get("completed") is False:
            resolved_exit = exit_code if exit_code not in (None, 0) else 1
            return ("failed", resolved_exit, None, "structured harness failure event")

    files = _git_state_files_touched(git_state)
    work_landed = _job_has_real_work_landed(git_state)
    has_git_activity = work_landed or bool(files)

    if exit_code == 0:
        return ("done", 0, None, None)

    if exit_code is None:
        # No exit signal. Prefer git evidence over inventing timed_out.
        if git_state and git_state.get("remote_has_activity") and not git_state.get("has_activity"):
            # Borrowed worktree / pushed elsewhere — treat as successful completion.
            note = (
                f"borrowed/remote work detected"
                f"{(' on ' + git_state['remote_ref']) if git_state.get('remote_ref') else ''}; "
                "exit code missing but git shows activity (#331 GTV)"
            )
            return ("done", 0, "OK (exit 0)", note)
        if has_git_activity:
            note = (
                "process died without exit code, but worktree/origin has git activity "
                "(#579/#331 GTV) — inspect before discarding"
            )
            return (
                "failed_unverified",
                None,
                terminal_status_for_unknown_exit(),
                note,
            )
        # True zombie: dead PID, no exit, no git evidence.
        return (
            "timed_out",
            -9,
            "FAILED (exit -9)",
            "reaped dead/null PID (no exit signal, no git activity); see synlynk jobs reap",
        )

    # Non-zero exit
    if has_git_activity:
        note = (
            f"exit {exit_code}, but worktree/origin has git activity "
            "(#331 GTV) — outcome may still be usable"
        )
        return ("failed", exit_code, f"FAILED (exit {exit_code})", note)
    return ("failed", exit_code, None, None)


def _transcript_evidence_matches_target(
    transcript_ev: dict,
    gh_write_target: Optional[str],
    expect: Optional[str] = None,
) -> bool:
    """Return True if positive transcript GitHub evidence matches the job target/expect."""
    if not transcript_ev:
        return False

    target_str = str(gh_write_target or "").strip()
    target_kind = None
    target_num = None
    if target_str:
        if ":" in target_str:
            target_kind, target_num = target_str.split(":", 1)
            target_kind = target_kind.strip().lower()
            target_num = target_num.strip()
        elif target_str.isdigit():
            target_num = target_str

    # 1. PR review / merge evidence
    if transcript_ev.get("pr_merged") or transcript_ev.get("review_approved"):
        ev_pr = str(transcript_ev.get("pr_number") or "").strip()
        if not target_num or ev_pr == target_num:
            return True

    # 2. PR creation evidence
    if transcript_ev.get("pr_created"):
        ev_pr = str(transcript_ev.get("pr_number") or "").strip()
        if not target_num or target_kind == "issue" or ev_pr == target_num:
            return True

    # 3. Issue comment evidence
    if transcript_ev.get("comment_posted"):
        ev_issue = str(transcript_ev.get("issue_number") or "").strip()
        if not target_num or ev_issue == target_num:
            return True

    # 4. Target close evidence
    if transcript_ev.get("closed"):
        ev_close = str(transcript_ev.get("closed_number") or "").strip()
        if not target_num or ev_close == target_num:
            return True

    return False


def _job_verification_log_candidates(conn, job_id: str) -> list:
    """Return transcript paths to try for *job_id*, most authoritative first.

    ``daemon_jobs.log_path`` points inside the dispatch worktree, which is
    removed as soon as the job settles, so verification used to conclude "no
    transcript" for every cleaned-up job (gh:#6135). Fall back to the durable
    copy recorded by ``_preserve_job_log_before_worktree_removal`` and then to
    the central ``<workspace>/.synlynk/logs/<job_id>.log``.
    """
    candidates = []
    try:
        row = conn.execute(
            "SELECT log_path, log_file_durable FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        # Pre-migration schema without log_file_durable.
        try:
            row = conn.execute(
                "SELECT log_path FROM daemon_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()
        except Exception:
            row = None
    except Exception:
        row = None
    for value in list(row or []):
        if value:
            candidates.append(str(value))

    # Central per-workspace log directory. job_id is only trusted as a single
    # safe path component (same guard as the durable-copy writer).
    if job_id and _SAFE_LOG_JOB_ID_RE.match(job_id):
        try:
            from synlynk.daemon import _daemon_state_path

            central_dir = _daemon_state_path("logs")
            central = os.path.join(central_dir, f"{job_id}.log")
            if _path_contained_in(central_dir, central) is not None:
                candidates.append(central)
        except Exception:
            pass
    return candidates


def _read_job_transcript_for_verification(conn, job_id: str) -> Optional[str]:
    """Read the first readable transcript for *job_id*, or None."""
    for path in _job_verification_log_candidates(conn, job_id):
        try:
            if path and os.path.isfile(path):
                with open(path, "r", errors="replace") as handle:
                    text = handle.read()
                if text:
                    return text
        except Exception:
            continue
    return None


def _apply_gh_write_verification(
    conn, job_id: str, requires_gh_write, gh_write_target: Optional[str], status: str,
    since: Optional[str] = None, expect_author: Optional[str] = None,
    expect: str = "closed", log_text: Optional[str] = None,
    allow_network: bool = True,
) -> tuple:
    """Consult GitHub state for a --requires-gh-write job and return status/outcome."""
    if not requires_gh_write:
        return status, None
    if not allow_network:
        # gh:#5930: read-only render path. Never spawn `gh` here; the daemon
        # tick performs live verification and persists it to state.db.
        return status, "unknown"
    try:
        attempts = int(conn.execute(
            "SELECT COALESCE(gh_write_verification_attempts, 0) FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()[0])
    except (sqlite3.OperationalError, TypeError, ValueError, AttributeError):
        attempts = 0
    if attempts >= _GH_WRITE_VERIFICATION_RETRY_CAP:
        return status, "unknown"
    # daemon_jobs.started_at is local wall time with no offset. Parsing it as
    # UTC shifts `since` forward by the host offset (5.5h on IST) and hides
    # reviews that landed during the job (gh:#2163).
    since_dt = _parse_iso8601(since, naive_as="local")
    normalized_since = since_dt.isoformat() if since_dt is not None else since
    evidence = {}
    verification_kwargs = {
        "expect": expect,
        "since": normalized_since,
        "expect_author": expect_author,
        "evidence": evidence,
    }
    try:
        verified = gh_write_verified(gh_write_target, **verification_kwargs)
    except TypeError as exc:
        if "evidence" in str(exc):
            try:
                verification_kwargs.pop("evidence")
                verified = gh_write_verified(gh_write_target, **verification_kwargs)
            except Exception as e:
                print(f"  ⚠ gh_write_verified fallback failed for {job_id}: {e}", file=sys.stderr)
                verified = None
        else:
            print(f"  ⚠ gh_write_verified TypeError for {job_id}: {exc}", file=sys.stderr)
            verified = None
    except Exception as exc:
        print(f"  ⚠ gh_write_verified failed for {job_id}: {exc}", file=sys.stderr)
        verified = None

    if verified is not True:
        if log_text is None and conn is not None and job_id:
            log_text = _read_job_transcript_for_verification(conn, job_id)
        if log_text:
            from synlynk.verify_effects import extract_transcript_gh_evidence
            transcript_ev = extract_transcript_gh_evidence(log_text)
            if _transcript_evidence_matches_target(transcript_ev, gh_write_target, expect=expect):
                verified = True
                evidence.update(transcript_ev)
                evidence["source"] = "transcript"
                if transcript_ev.get("pr_created") and transcript_ev.get("pr_number"):
                    pr_num = transcript_ev["pr_number"]
                    if not gh_write_target or gh_write_target.startswith("issue:"):
                        try:
                            conn.execute(
                                "UPDATE daemon_jobs SET gh_write_target=?, gh_write_expect='pr_open' WHERE job_id=?",
                                (f"pr:{pr_num}", job_id),
                            )
                        except sqlite3.OperationalError:
                            pass

    verified_str = "true" if verified is True else ("false" if verified is False else "unknown")
    if verified_str == "unknown":
        attempts += 1
    if verified is False and status in ("done", "failed_unverified"):
        status = "succeeded_gh_write_failed"
    elif verified is True and status in ("succeeded_gh_write_failed", "failed_unverified"):
        status = "done"
    try:
        conn.execute(
            "UPDATE daemon_jobs SET gh_write_verified=?, gh_write_evidence=?, "
            "gh_write_verification_attempts=? WHERE job_id=?",
            (verified_str, json.dumps(evidence) if evidence else None, attempts, job_id),
        )
    except sqlite3.OperationalError:
        conn.execute("UPDATE daemon_jobs SET gh_write_verified=? WHERE job_id=?", (verified_str, job_id))
    return status, verified_str


def _gh_write_verification_retry_pending(
    conn, job_id: str, requires_gh_write: bool, verified_str: Optional[str],
) -> bool:
    """Return whether an unknown GH-write check should defer terminal settlement."""
    if not requires_gh_write or verified_str != "unknown":
        return False
    try:
        attempts = conn.execute(
            "SELECT COALESCE(gh_write_verification_attempts, 0) FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()[0]
    except (sqlite3.OperationalError, TypeError, ValueError):
        return False
    return int(attempts) < _GH_WRITE_VERIFICATION_RETRY_CAP


def _terminal_status_after_verification(
    status: str, exit_code: Optional[int], verified_str: Optional[str],
    requires_gh_write: bool = True,
) -> tuple:
    """Use an explicit terminal label after the bounded unknown window."""
    if requires_gh_write and verified_str == "unknown":
        # An unverified GitHub effect is a labelling problem, not a process
        # failure: a job that genuinely exited 0 keeps exit 0 (gh:#6135).
        # Only a missing exit signal is normalized to 1.
        resolved_exit = 0 if exit_code == 0 else (exit_code if exit_code is not None else 1)
        return STATUS_FAILED_VERIFICATION, resolved_exit
    return status, exit_code


def _effect_state_after_verification(
    verified_str: Optional[str], requires_gh_write: bool
) -> str:
    """Project the independent requested-effect axis from an external check."""
    if not requires_gh_write:
        return "not_required"
    if verified_str == "true":
        return "verified"
    if verified_str == "false":
        return "not_verified"
    return "unknown"


def check_job_verification_contract(job: dict, worktree_dir: Optional[str] = None) -> bool:
    """Check whether a job satisfied its verification contracts.

    If verification_contracts mandates 'mandatory_reproduction_test',
    inspect whether tests were modified or executed in the worktree.
    """
    contracts = job.get("verification_contracts") or []
    if isinstance(contracts, str):
        contracts = [c.strip() for c in contracts.split(",") if c.strip()]
    if not contracts or "mandatory_reproduction_test" not in contracts:
        return True

    if job.get("exit_code") not in (0, None):
        return False

    if worktree_dir and os.path.exists(worktree_dir):
        try:
            res = subprocess.run(
                ["git", "diff", "--name-only", "origin/main...HEAD"],
                cwd=worktree_dir,
                capture_output=True,
                text=True,
                timeout=5,
            )
            files = res.stdout.strip().split("\n")
            has_tests = any(f.startswith("tests/") or "test" in f for f in files if f.strip())
            return has_tests
        except Exception:
            pass
    if job.get("test_receipt") is True:
        return True
    return False


def _unpushed_branch_retry_pending(conn, job_id: str, pre_guard_status: str, post_guard_status: str) -> bool:
    """Return whether an inconclusive unpushed-branch check should defer terminal settlement."""
    if post_guard_status != pre_guard_status:
        return False
    try:
        attempts = conn.execute(
            "SELECT COALESCE(unpushed_branch_check_attempts, 0) FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()[0]
    except (sqlite3.OperationalError, TypeError, ValueError):
        return False
    return 0 < int(attempts) < _UNPUSHED_BRANCH_VERIFICATION_RETRY_CAP


def _load_cross_branch_pr(conn, job_id: str) -> Optional[str]:
    """Return the dispatch-time cross-branch PR marker, if the column exists."""
    try:
        row = conn.execute(
            "SELECT cross_branch_pr FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row or not row[0]:
        return None
    return str(row[0])


def _record_cross_branch_oracle(conn, job_id: str, evidence: dict) -> None:
    """Feed a confirmed cross-branch GitHub effect into the completion oracle."""
    try:
        row = conn.execute(
            "SELECT kind, required_predicates_json FROM job_effect_contract WHERE job_id=?",
            (job_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        return
    if not row or not row[0] or row[0] == "unknown_contract":
        return
    try:
        required = json.loads(row[1] or "{}")
    except json.JSONDecodeError:
        required = {}
    if not isinstance(required, dict):
        required = {}
    if required.get("sha_match") and evidence.get("sha_match") is not True:
        return
    if required.get("actor_match") and evidence.get("actor_match") is not True:
        return
    payload = {
        "kind": "github_effect",
        "result": "true",
        "source": "gh_pr_view",
        "causal_match": True,
        "target_match": True,
        "actor_match": True,
        "event_id": f"cross-branch:{job_id}:{evidence.get('matched_event') or 'effect'}",
        "target": evidence.get("target"),
    }
    try:
        from synlynk.job_truth import record_evidence_and_reconcile
        record_evidence_and_reconcile(
            conn, job_id, payload, update_compatibility=False,
        )
    except (sqlite3.Error, ValueError):
        conn.rollback()


def _confirmed_transcript_target(
    log_text: Optional[str],
    expect: Optional[str],
    stored_target: Optional[str],
    since: Optional[str],
    expect_author: Optional[str],
) -> Optional[str]:
    """Return a GitHub object the transcript names when GitHub confirms the effect.

    Used when the stored target is a different PR that the prompt only mentioned
    as context. A transcript line alone is not confirmation.
    """
    if not log_text or expect not in ("comment_posted", "closed"):
        return None
    from synlynk.verify_effects import extract_transcript_gh_evidence

    evidence = extract_transcript_gh_evidence(log_text)
    if expect == "comment_posted" and evidence.get("comment_posted"):
        number = str(evidence.get("issue_number") or "").strip()
        kind = evidence.get("comment_kind") or "issue"
    elif expect == "closed" and evidence.get("closed"):
        number = str(evidence.get("closed_number") or "").strip()
        kind = evidence.get("closed_kind") or "issue"
    else:
        return None
    if not number or kind not in ("issue", "pr"):
        return None
    stored_number = ""
    if stored_target and ":" in stored_target:
        stored_number = stored_target.split(":", 1)[1]
    if number == stored_number:
        return None
    candidate = f"{kind}:{number}"
    if gh_write_verified(
        candidate, expect, since=since, expect_author=expect_author,
    ) is True:
        return candidate
    return None


def _verify_daemon_terminal_status(
    conn,
    job_id: str,
    requires_gh_write: bool,
    gh_write_target: Optional[str],
    status: str,
    started_at: Optional[str],
    gh_write_author: Optional[str],
    gh_write_expect: Optional[str],
    worktree_branch: Optional[str] = None,
    log_text: Optional[str] = None,
    allow_network: bool = True,
) -> tuple:
    """Apply the configured GitHub-write check using daemon job metadata."""
    cross_branch_pr = _load_cross_branch_pr(conn, job_id)
    if cross_branch_pr and not allow_network:
        # gh:#5930: read-only render path skips live GitHub checks entirely.
        cross_branch_pr = None
    if cross_branch_pr:
        evidence = {}
        cross = cross_branch_pr_effect_verified(
            cross_branch_pr,
            since=started_at,
            worktree_branch=worktree_branch,
            expect_author=gh_write_author,
            accept_reviews=True,
            accept_commits=(gh_write_expect or "") != "review_posted",
            evidence=evidence,
        )
        if cross is True:
            verified_str = "true"
            try:
                conn.execute(
                    "UPDATE daemon_jobs SET gh_write_verified=?, gh_write_evidence=? WHERE job_id=?",
                    (verified_str, json.dumps(evidence) if evidence else None, job_id),
                )
            except sqlite3.OperationalError:
                pass
            _record_cross_branch_oracle(conn, job_id, evidence)
            if status in (
                "timed_out", "failed_unverified", "succeeded_gh_write_failed",
                STATUS_COMPLETED_WITHOUT_CHANGES, STATUS_FAILED_NOOP_DENIED,
            ):
                status = "done"
            return status, verified_str
        if (
            cross is False
            and not evidence.get("same_branch")
            and (gh_write_expect or "") not in (
                "merged", "pr_open", "created", "comment_posted", "closed",
            )
        ):
            transcript_ok = False
            if log_text is None and conn is not None and job_id:
                try:
                    row = conn.execute("SELECT log_path FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone()
                    if row and row[0] and os.path.exists(row[0]):
                        with open(row[0], "r", errors="replace") as f:
                            log_text = f.read()
                except Exception:
                    pass
            if log_text:
                from synlynk.verify_effects import extract_transcript_gh_evidence
                transcript_ev = extract_transcript_gh_evidence(log_text)
                if _transcript_evidence_matches_target(transcript_ev, cross_branch_pr, expect=gh_write_expect):
                    transcript_ok = True
                    evidence.update(transcript_ev)
                    evidence["source"] = "transcript"
            if transcript_ok:
                verified_str = "true"
                try:
                    conn.execute(
                        "UPDATE daemon_jobs SET gh_write_verified=?, gh_write_evidence=? WHERE job_id=?",
                        (verified_str, json.dumps(evidence) if evidence else None, job_id),
                    )
                except sqlite3.OperationalError:
                    pass
                _record_cross_branch_oracle(conn, job_id, evidence)
                if status in (
                    "timed_out", "failed_unverified", "succeeded_gh_write_failed",
                    STATUS_COMPLETED_WITHOUT_CHANGES, STATUS_FAILED_NOOP_DENIED,
                ):
                    status = "done"
                return status, verified_str

            verified_str = "false"
            try:
                conn.execute(
                    "UPDATE daemon_jobs SET gh_write_verified=?, gh_write_evidence=? WHERE job_id=?",
                    (verified_str, json.dumps(evidence) if evidence else None, job_id),
                )
            except sqlite3.OperationalError:
                pass
            if status in ("done", "failed_unverified"):
                status = "succeeded_gh_write_failed"
            return status, verified_str
        if cross is False and (gh_write_expect or "") in ("comment_posted", "closed"):
            # No new commit on the context PR. Confirm the comment or close
            # on the object the transcript actually wrote (gh:#2309).
            redirected = _confirmed_transcript_target(
                log_text, gh_write_expect, gh_write_target, started_at, gh_write_author,
            )
            if redirected is None and log_text is None and conn is not None and job_id:
                try:
                    row = conn.execute(
                        "SELECT log_path FROM daemon_jobs WHERE job_id=?", (job_id,),
                    ).fetchone()
                    if row and row[0] and os.path.exists(row[0]):
                        with open(row[0], "r", errors="replace") as handle:
                            log_text = handle.read()
                except OSError:
                    log_text = None
                redirected = _confirmed_transcript_target(
                    log_text, gh_write_expect, gh_write_target, started_at, gh_write_author,
                )
            if redirected:
                gh_write_target = redirected
                try:
                    conn.execute(
                        "UPDATE daemon_jobs SET gh_write_target=? WHERE job_id=?",
                        (redirected, job_id),
                    )
                except sqlite3.OperationalError:
                    pass
    if status == STATUS_UNPUSHED_BRANCH and worktree_branch:
        branch_evidence = {}
        if not allow_network:
            return status, "unknown"
        branch_verified = github_branch_effect_verified(
            worktree_branch, since=started_at, evidence=branch_evidence
        )
        if branch_verified is True:
            try:
                conn.execute(
                    "UPDATE daemon_jobs SET gh_write_verified='true', gh_write_evidence=? WHERE job_id=?",
                    (json.dumps(branch_evidence) if branch_evidence else None, job_id),
                )
            except sqlite3.OperationalError:
                pass
            return "done", "true"
        if branch_verified is None:
            return status, "unknown"
    if status == STATUS_UNPUSHED_BRANCH:
        try:
            conn.execute(
                "UPDATE daemon_jobs SET gh_write_verified='false' WHERE job_id=?",
                (job_id,),
            )
        except sqlite3.OperationalError:
            pass
        return status, "false"
    target_is_issue = bool(gh_write_target and gh_write_target.startswith("issue:"))
    resolved_expect = gh_write_expect or ("comment_posted" if target_is_issue else "closed")
    return _apply_gh_write_verification(
        conn,
        job_id,
        requires_gh_write,
        gh_write_target,
        status,
        since=started_at,
        expect_author=gh_write_author,
        expect=resolved_expect,
        log_text=log_text,
        allow_network=allow_network,
    )


def _guard_unpushed_branch(
    conn, job_id: str, status: str, worktree_path: Optional[str],
    worktree_branch: Optional[str], git_state: Optional[dict],
    started_at: Optional[str] = None,
    allow_network: bool = True,
) -> str:
    """Prevent terminal success while local commits remain off origin."""
    if not git_state or not git_state.get("commits_ahead"):
        return status
    if local_commits_pushed(worktree_path, worktree_branch, git_state.get("base_commit")):
        return status
    if not allow_network:
        # gh:#5930: read-only render path performs no live GitHub checks.
        return status
    verified = github_branch_effect_verified(worktree_branch, since=started_at)
    if verified is True:
        return status
    if verified is None:
        try:
            attempts = int(conn.execute(
                "SELECT COALESCE(unpushed_branch_check_attempts, 0) FROM daemon_jobs WHERE job_id=?",
                (job_id,),
            ).fetchone()[0])
        except (sqlite3.OperationalError, TypeError, ValueError):
            attempts = 0
        if attempts < _UNPUSHED_BRANCH_VERIFICATION_RETRY_CAP:
            try:
                conn.execute(
                    "UPDATE daemon_jobs SET unpushed_branch_check_attempts=? WHERE job_id=?",
                    (attempts + 1, job_id),
                )
            except sqlite3.OperationalError:
                pass
            return status
    try:
        conn.execute(
            "UPDATE daemon_jobs SET gh_write_verified='false' WHERE job_id=?",
            (job_id,),
        )
    except sqlite3.OperationalError:
        pass
    return STATUS_UNPUSHED_BRANCH


def _promote_merged_pr_result(
    status: str,
    exit_code: Optional[int],
    worktree_branch: Optional[str],
    started_at: Optional[str],
    allow_network: bool = True,
) -> tuple[str, Optional[int], Optional[str]]:
    """Use merged-PR state to correct stale process/local terminal labels."""
    if not allow_network:
        # gh:#5930: read-only render path performs no live GitHub checks.
        return status, exit_code, None
    if status not in {
        "failed", "failed_unverified", "permission_denied",
        STATUS_COMPLETED_WITHOUT_CHANGES, STATUS_FAILED_NOOP_DENIED,
    }:
        return status, exit_code, None
    if github_branch_effect_verified(
        worktree_branch, since=started_at, accepted_states={"MERGED"}
    ) is True:
        return "done", 0, "GitHub confirms the job branch was merged; corrected stale local result"
    return status, exit_code, None


def _mark_merged_job_story_done(story_id: Optional[str]) -> None:
    """Write confirmed merge state through to a linked story and roadmap phase."""
    if not story_id:
        return
    try:
        from synlynk.db import mark_story_done_after_merge
        mark_story_done_after_merge(story_id)
    except Exception:
        # This idempotent projection is retried by the next reconciliation.
        return


def _reap_zombie_worktree(job_id: str, log_path: Optional[str], conn=None) -> bool:
    """Remove a leaked worktree recorded by a dead daemon job."""
    path = _daemon_job_worktree_path(job_id, log_path)
    if not path or not os.path.exists(path):
        return False
    # Safety guard: outer / parent-session worktrees must never be deleted (#1369).
    # If the candidate worktree contains a nested 'worktrees' directory, refuse to delete it.
    if os.path.isdir(os.path.join(path, "worktrees")):
        return False
    # Preserve any log files located inside the worktree before deleting it
    central_log_path = None
    if log_path and os.path.exists(log_path):
        try:
            norm_log = os.path.abspath(log_path)
            norm_path = os.path.abspath(path)
            if norm_log.startswith(norm_path + os.sep):
                import shutil
                from synlynk.daemon import _daemon_state_path
                central_logs_dir = _daemon_state_path("logs")
                os.makedirs(central_logs_dir, exist_ok=True)
                dest = os.path.join(central_logs_dir, os.path.basename(log_path))
                if not os.path.exists(dest):
                    shutil.copy2(log_path, dest)
                central_log_path = dest
                if os.path.exists(log_path + ".exit"):
                    dest_exit = dest + ".exit"
                    if not os.path.exists(dest_exit):
                        shutil.copy2(log_path + ".exit", dest_exit)
        except Exception:
            pass
    result = subprocess.run(
        ["git", "-C", os.path.dirname(path), "worktree", "remove", "--force", path],
        capture_output=True, text=True, check=False,
    )
    reaped = (result.returncode == 0)
    if not reaped:
        try:
            if os.path.isdir(path):
                import shutil
                shutil.rmtree(path)
                reaped = True
        except OSError:
            pass
    if reaped:
        try:
            from synlynk.worktree_lease import release_worktree_lease
            release_worktree_lease(path, conn=conn)
        except Exception:
            pass
    if reaped and central_log_path and conn:
        try:
            conn.execute(
                "UPDATE daemon_jobs SET log_path=? WHERE job_id=?",
                (central_log_path, job_id),
            )
            conn.commit()
        except Exception:
            pass
    return reaped


def _reconcile_daemon_jobs_once(conn=None, allow_network: bool = True) -> None:
    """Reaps finished daemon_jobs; updates status/exit_code/completed_at in state.db.

    Epic A1 / #331: applies ground-truth verification (git worktree evidence)
    so jobs that landed real work are not summarized as unknown/0-files.

    Also invoked once on SynlynkDaemon child startup (#349) so orphans left
    behind by a prior daemon crash are adopted (still-alive PID) or settled
    through this same path rather than a divergent startup-only rule.

    Without network access, leave settlement to the daemon. Even local
    terminal evidence can be superseded by GitHub branch or write evidence.
    """
    if not allow_network:
        return

    owns_conn = conn is None
    conn = conn if conn is not None else _pkg("_get_db")()
    try:
        ensure_worktree_columns = _pkg("_ensure_daemon_job_columns")
        if ensure_worktree_columns is None:
            from synlynk.dispatch import _ensure_daemon_job_columns as ensure_worktree_columns
        ensure_worktree_columns(conn, {
            "worktree_path": "TEXT",
            "worktree_branch": "TEXT",
            "pid_identity": "TEXT",
            "gh_write_verification_attempts": "INTEGER NOT NULL DEFAULT 0",
            "terminal_evidence_strength": "TEXT NOT NULL DEFAULT 'unknown'",
            "base_sha": "TEXT",
        })
        # Repair the split-brain window before selecting running rows.  This is
        # deliberately conditional/idempotent so a late daemon update cannot be
        # clobbered by an older flat-file event.
        _reconcile_terminal_jobs_json(conn, allow_network=allow_network)
        rows = conn.execute(
            "SELECT job_id, agent, story_id, task, pid, started_at, completed_at, log_path, "
            "dispatch_context, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect, "
            "worktree_path, worktree_branch, pid_identity, termination_domain_json "
            "FROM daemon_jobs WHERE status='running'"
        ).fetchall()
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        load_config_fn = _pkg("load_config")
        config = load_config_fn() if load_config_fn else {}
        for (job_id, agent, story_id, task, pid, started_at, completed_at, log_path,
             dispatch_context, requires_gh_write, gh_write_target, gh_write_author,
             gh_write_expect, persisted_worktree_path, persisted_worktree_branch, pid_identity_json,
             termination_domain_json) in rows:
            try:
                job_base_sha = _daemon_job_base_sha(conn, job_id)
                # Invariant 2 must be enforced by the daemon's own polling
                # path.  CLI reconciliation is opportunistic and does not run
                # while `synlynk dispatch` jobs are active.
                evaluate_cb = _pkg("evaluate_job_circuit_breaker")
                if not evaluate_cb:
                    from synlynk.circuit_breaker import evaluate_job_circuit_breaker as evaluate_cb
                cb_job = {
                    "id": job_id,
                    "agent": agent,
                    "story_id": story_id,
                    "task": task,
                    "pid": pid,
                    "started_at": started_at,
                    "status": STATUS_RUNNING,
                    "log_file": log_path,
                    "worktree_path": persisted_worktree_path,
                    "worktree_branch": persisted_worktree_branch,
                }
                try:
                    cb_job["pid_identity"] = json.loads(pid_identity_json) if pid_identity_json else None
                except (TypeError, ValueError):
                    cb_job["pid_identity"] = None
                try:
                    cb_job["termination_domain"] = (
                        json.loads(termination_domain_json)
                        if termination_domain_json else None
                    )
                except (TypeError, ValueError):
                    cb_job["termination_domain"] = None
                cb_res = evaluate_cb(cb_job, config, ".synlynk/sentinel.md")
                if _circuit_breaker_requires_terminal(cb_res):
                    # Only a confirmed process termination belongs to the
                    # circuit breaker terminal state.  If the worker exited
                    # naturally, let the waitpid/exit-marker path below
                    # preserve its real result.
                    cb_job["status"] = STATUS_CIRCUIT_BREAKER_TRIPPED
                    cb_job["exit_code"] = -9
                    ended_at = cb_job.get("ended_at") or now
                    settled = _settle_daemon_job_terminal(
                        conn,
                        job_id,
                        cb_job["status"],
                        cb_job.get("exit_code", -9),
                        ended_at,
                        release_reservation=True,
                        process_state=_terminal_process_state(
                            conn,
                            job_id,
                            cb_job.get("process_state", "cleanup_unverified"),
                        ),
                        effect_state="unknown",
                    )
                    if settled:
                        cost_recorded = _ensure_daemon_job_cost_entry(
                            job_id, agent, story_id, _read_job_log(log_path), conn=conn
                        )
                        emit_event(
                            "job_terminal",
                            {
                                "job_id": job_id,
                                "status": cb_job["status"],
                                "cost_recorded": cost_recorded,
                                "source": "circuit_breaker",
                            },
                            emitted_by="_reconcile_daemon_jobs",
                        )
                    continue

                exited = False
                raw_exit_status = None
                if pid is None:
                    # Null PID while "running" is always a zombie (#753).
                    exited = True
                else:
                    try:
                        wpid, wstatus = os.waitpid(pid, os.WNOHANG)
                        if wpid != 0:
                            exited = True
                            raw_exit_status = wstatus
                    except ChildProcessError:
                        # Not our child (daemon restart / external spawn) — probe liveness.
                        if not _pid_is_alive(pid):
                            exited = True
                    except Exception:
                        if not _pid_is_alive(pid):
                            exited = True
                    # Double-check: waitpid can return 0 for non-children on some paths;
                    # if still not exited, trust kill(0).
                    if not exited and not _pid_is_alive(pid):
                        exited = True

                if not exited:
                    continue

                # This may signal, sleep, inspect a runtime, or call a container
                # engine.  It intentionally runs before settlement opens its
                # write transaction.
                terminal_process_state = _resolve_persisted_termination_domain(
                    conn, job_id, termination_domain_json, config
                )

                exit_code = None
                exit_file = None
                exit_marker_present = False
                if raw_exit_status is not None:
                    exit_code = _exit_code_from_wait_status(raw_exit_status)
                if log_path:
                    exit_file = log_path + ".exit"
                if not exit_file or not os.path.exists(exit_file):
                    worktree_dir = persisted_worktree_path or _daemon_job_worktree_path(job_id, log_path)
                    if worktree_dir:
                        alt_exit = os.path.join(worktree_dir, ".synlynk", "logs", f"{job_id}.log.exit")
                        if os.path.exists(alt_exit):
                            exit_file = alt_exit
                    if not exit_file or not os.path.exists(exit_file):
                        from synlynk.daemon import _daemon_state_path
                        central_exit = _daemon_state_path("logs", f"{job_id}.log.exit")
                        if os.path.exists(central_exit):
                            exit_file = central_exit
                if exit_file and os.path.exists(exit_file):
                    exit_marker_present = True
                    try:
                        with open(exit_file) as f:
                            exit_code = int(f.read().strip())
                    except Exception:
                        pass

                # Prefer an already-written terminal summary over inventing timed_out.
                preferred = None
                if exit_code is None and raw_exit_status is None:
                    preferred = _existing_terminal_summary_truth(job_id)

                if preferred is not None:
                    status, exit_code = preferred
                    preferred_path = persisted_worktree_path or _daemon_job_worktree_path(job_id, log_path)
                    preferred_branch = persisted_worktree_branch or (f"dispatch/{agent}/{job_id}" if agent else None)
                    preferred_state = None
                    if preferred_path:
                        try:
                            preferred_state = _invoke_worktree_git_inspector(
                                _worktree_git_state_inspector(),
                                preferred_path, preferred_branch, started_at, None, job_base_sha,
                            )
                        except Exception:
                            preferred_state = None
                    pre_guard_status = status
                    status = _guard_unpushed_branch(
                        conn, job_id, status, preferred_path, preferred_branch, preferred_state,
                        started_at,
                        allow_network=allow_network,
                    )
                    if _unpushed_branch_retry_pending(conn, job_id, pre_guard_status, status):
                        conn.commit()
                        continue
                    status, exit_code, _merged_note = _promote_merged_pr_result(
                        status, exit_code, preferred_branch, started_at,
                        allow_network=allow_network,
                    )
                    if _merged_note:
                        _mark_merged_job_story_done(story_id)
                    if status == STATUS_UNPUSHED_BRANCH and exit_code in (None, 0):
                        exit_code = 1
                    status, gh_write_verified_str = _verify_daemon_terminal_status(
                        conn, job_id, requires_gh_write, gh_write_target, status,
                        started_at, gh_write_author, gh_write_expect,
                        worktree_branch=preferred_branch,
                        allow_network=allow_network,
                    )
                    if _gh_write_verification_retry_pending(
                        conn, job_id, requires_gh_write, gh_write_verified_str
                    ):
                        conn.commit()
                        continue
                    status, exit_code = _terminal_status_after_verification(
                        status, exit_code, gh_write_verified_str, bool(requires_gh_write)
                    )
                    settled = _settle_daemon_job_terminal(
                        conn, job_id, status, exit_code, now, release_reservation=True,
                        evidence_strength=("github" if gh_write_verified_str in ("true", "false") else "unknown"),
                        process_state=terminal_process_state,
                        effect_state=_effect_state_after_verification(
                            gh_write_verified_str, bool(requires_gh_write)
                        ),
                    )
                    if not settled:
                        # Another actor already committed a terminal status.
                        continue
                    # Do not rewrite summary — but ensure a cost_entries row exists (#752 A2).
                    log_text_pref = _read_job_log(log_path)
                    cost_recorded = _ensure_daemon_job_cost_entry(
                        job_id, agent, story_id, log_text_pref, conn=conn
                    )
                    if not cost_recorded:
                        cost_recorded = bool(conn.execute(
                            "SELECT cost_missing_reason FROM daemon_jobs WHERE job_id=?",
                            (job_id,),
                        ).fetchone()[0])
                    emit_event(
                        "job_terminal",
                        {
                            "job_id": job_id,
                            "status": status,
                            "cost_recorded": cost_recorded,
                            "dispatch_context": dispatch_context,
                            "gh_write_verified": gh_write_verified_str,
                        },
                        emitted_by="_reconcile_daemon_jobs",
                    )
                    continue

                # --- Ground-truth verification (#331 / #579) ---
                worktree_path = persisted_worktree_path or _daemon_job_worktree_path(job_id, log_path)
                worktree_branch = persisted_worktree_branch or (f"dispatch/{agent}/{job_id}" if agent else None)
                git_state = None
                git_inspection_failed = False
                if worktree_path:
                    inspect_fn = _worktree_git_state_inspector()
                    try:
                        git_state = _invoke_worktree_git_inspector(
                            inspect_fn,
                            worktree_path, worktree_branch, started_at, None, job_base_sha,
                        )
                    except Exception:
                        git_state = None
                        git_inspection_failed = True

                if git_inspection_failed:
                    # An unavailable git read is uncertainty, not failure or zombie. Fail closed and retry.
                    continue

                # If no exit signal, no exit file, and no git activity, handle true zombie reap
                if (
                    not git_inspection_failed
                    and exit_code is None
                    and not exit_marker_present
                    and not _job_has_real_work_landed(git_state)
                    and (_has_leaked_worktree(job_id, log_path) or pid is None)
                ):
                    terminal_claim_token = _claim_daemon_job_terminal(conn, job_id)
                    if terminal_claim_token is None:
                        continue
                    try:
                        # The initial scan only established that this row was
                        # *eligible* for zombie handling.  It is not proof
                        # that the worker stayed silent while we waited for
                        # the SQLite claim.  Re-read all external evidence
                        # after acquiring the claim so a late exit marker,
                        # process revival/PID reuse, or newly-visible git
                        # activity cannot be mistaken for the same dead
                        # observation and trigger destructive cleanup.
                        post_claim_exit_file = (log_path + ".exit") if log_path else None
                        if not _post_claim_zombie_evidence_is_valid(
                            pid,
                            post_claim_exit_file,
                            worktree_path,
                            worktree_branch,
                            started_at,
                            _worktree_git_state_inspector(),
                            job_id,
                            log_path,
                        ):
                            _release_daemon_job_terminal_claim_and_commit(
                                conn, job_id, terminal_claim_token
                            )
                            continue
                        zombie_status, zombie_exit_code, _, _ = _gtv_status_for_daemon_exit(
                            None, git_state
                        )
                        pre_guard_zombie_status = zombie_status
                        zombie_status = _guard_unpushed_branch(
                            conn, job_id, zombie_status, worktree_path, worktree_branch, git_state,
                            started_at,
                            allow_network=allow_network,
                        )
                        if _unpushed_branch_retry_pending(
                            conn, job_id, pre_guard_zombie_status, zombie_status
                        ):
                            _release_daemon_job_terminal_claim_and_commit(
                                conn, job_id, terminal_claim_token
                            )
                            continue
                        zombie_status, zombie_exit_code, _merged_note = _promote_merged_pr_result(
                            zombie_status, zombie_exit_code, worktree_branch, started_at,
                            allow_network=allow_network,
                        )
                        if _merged_note:
                            _mark_merged_job_story_done(story_id)
                        if zombie_status == STATUS_UNPUSHED_BRANCH and zombie_exit_code in (None, 0):
                            zombie_exit_code = 1
                        zombie_status, gh_write_verified_str = _verify_daemon_terminal_status(
                            conn, job_id, requires_gh_write, gh_write_target, zombie_status,
                            started_at, gh_write_author, gh_write_expect,
                            worktree_branch=worktree_branch,
                            allow_network=allow_network,
                        )
                        if _gh_write_verification_retry_pending(
                            conn, job_id, requires_gh_write, gh_write_verified_str
                        ):
                            _release_daemon_job_terminal_claim_and_commit(
                                conn, job_id, terminal_claim_token
                            )
                            continue
                        zombie_status, zombie_exit_code = _terminal_status_after_verification(
                            zombie_status, zombie_exit_code, gh_write_verified_str, bool(requires_gh_write)
                        )
                        if (
                            requires_gh_write and gh_write_verified_str == "true"
                            and zombie_status == "timed_out"
                        ):
                            zombie_status, zombie_exit_code = "done", 0
                        if (
                            zombie_status != STATUS_UNPUSHED_BRANCH
                            and (not requires_gh_write or gh_write_verified_str != "true")
                        ):
                            zombie_status, zombie_exit_code = "killed_zombie", -9
                        # Claim terminal status before deleting the worktree so a
                        # concurrent reconciler that already settled the job as
                        # done/failed cannot lose its workspace to a late reap.
                        settled = _settle_daemon_job_terminal(
                            conn, job_id, zombie_status, zombie_exit_code, now,
                            only_running=True, terminal_claim_token=terminal_claim_token,
                            evidence_strength=("github" if gh_write_verified_str in ("true", "false") else "unknown"),
                            process_state=terminal_process_state,
                            effect_state=_effect_state_after_verification(
                                gh_write_verified_str, bool(requires_gh_write)
                            ),
                        )
                        if (
                            settled
                            and zombie_status == "killed_zombie"
                            and terminal_process_state == "stopped_verified"
                        ):
                            _reap_zombie_worktree(job_id, log_path, conn=conn)
                        if settled:
                            _ensure_daemon_job_cost_entry(
                                job_id, agent, story_id, _read_job_log(log_path), conn=conn
                            )
                    except Exception:
                        conn.rollback()
                        _release_daemon_job_terminal_claim_and_commit(conn, job_id, terminal_claim_token)
                        raise
                    continue

                log_text = _read_job_log(log_path)
                structured = None
                parse_telemetry = _pkg("parse_dispatch_telemetry")
                if parse_telemetry:
                    try:
                        telemetry = parse_telemetry(log_text, agent=agent)
                        if telemetry is not None:
                            structured = telemetry.__dict__
                    except (AttributeError, TypeError, ValueError):
                        structured = None
                if structured is None:
                    status, exit_code, summary_status, summary_note = _gtv_status_for_daemon_exit(
                        exit_code, git_state
                    )
                else:
                    status, exit_code, summary_status, summary_note = _gtv_status_for_daemon_exit(
                        exit_code, git_state, structured
                    )
                persisted_task_type = None
                persisted_role = None
                try:
                    meta_row = conn.execute(
                        "SELECT task_type, role FROM daemon_jobs WHERE job_id=?",
                        (job_id,),
                    ).fetchone()
                    if meta_row:
                        persisted_task_type, persisted_role = meta_row
                except sqlite3.OperationalError:
                    try:
                        meta_row = conn.execute(
                            "SELECT task_type FROM daemon_jobs WHERE job_id=?",
                            (job_id,),
                        ).fetchone()
                        if meta_row:
                            persisted_task_type = meta_row[0]
                    except sqlite3.OperationalError:
                        pass

                gate_blocked = False
                if status in ("done", "completed") and worktree_path:
                    if conn.in_transaction:
                        conn.commit()
                    daemon_job = {
                        "id": job_id,
                        "agent": agent,
                        "role": persisted_role or "",
                        "story_id": story_id or "",
                        "task": task or "",
                        "task_type": persisted_task_type or "",
                        "started_at": started_at,
                        "exit_code": exit_code,
                        "status": "completed",
                        "log_file": log_path,
                        "worktree_path": worktree_path,
                        "worktree_branch": worktree_branch,
                        "base_sha": job_base_sha,
                        "requires_gh_write": bool(requires_gh_write),
                        "gh_write_target": gh_write_target,
                        "gh_write_author": gh_write_author,
                        "gh_write_expect": gh_write_expect,
                    }
                    summary_status, summary_note = _gate_and_finalize_completed_job(
                        daemon_job, git_state, summary_status, summary_note
                    )
                    worktree_branch = daemon_job.get("worktree_branch") or worktree_branch
                    if worktree_branch and worktree_branch != persisted_worktree_branch:
                        try:
                            conn.execute(
                                "UPDATE daemon_jobs SET worktree_branch=? WHERE job_id=?",
                                (worktree_branch, job_id),
                            )
                        except sqlite3.OperationalError:
                            pass
                    gh_write_target = daemon_job.get("gh_write_target") or gh_write_target
                    gh_write_expect = daemon_job.get("gh_write_expect") or gh_write_expect
                    if daemon_job.get("status") != "completed":
                        status = daemon_job["status"]
                        gate_blocked = True
                        if status == "needs_fix" and daemon_job.get("suite_result"):
                            suite_res = daemon_job["suite_result"]
                            summary_status = "NEEDS_FIX"
                            reason = suite_res.get("reason")
                            if reason:
                                summary_note = (
                                    f"gate suite failed ({reason}; "
                                    f"{suite_res.get('failed', 0)} failed, "
                                    f"{suite_res.get('passed', 0)} passed)"
                                )
                            else:
                                summary_note = (
                                    f"gate suite failed ({suite_res.get('failed', 0)} failed, "
                                    f"{suite_res.get('passed', 0)} passed)"
                                )
                        elif status in ("stale_base", "instruction_receipt_untrusted"):
                            summary_status = status.upper()

                if gate_blocked:
                    gh_write_verified_str = None
                else:
                    pre_guard_status = status
                    status = _guard_unpushed_branch(
                        conn, job_id, status, worktree_path, worktree_branch, git_state, started_at,
                        allow_network=allow_network,
                    )
                    if _unpushed_branch_retry_pending(conn, job_id, pre_guard_status, status):
                        conn.commit()
                        continue
                    status, exit_code, merged_note = _promote_merged_pr_result(
                        status, exit_code, worktree_branch, started_at,
                        allow_network=allow_network,
                    )
                    if merged_note:
                        summary_note = merged_note
                        _mark_merged_job_story_done(story_id)
                    if status == STATUS_UNPUSHED_BRANCH and exit_code in (None, 0):
                        exit_code = 1
                    status, gh_write_verified_str = _verify_daemon_terminal_status(
                        conn, job_id, requires_gh_write, gh_write_target, status,
                        started_at, gh_write_author, gh_write_expect,
                        worktree_branch=worktree_branch,
                        allow_network=allow_network,
                    )
                    if _gh_write_verification_retry_pending(
                        conn, job_id, requires_gh_write, gh_write_verified_str
                    ):
                        conn.commit()
                        continue
                    status, exit_code = _terminal_status_after_verification(
                        status, exit_code, gh_write_verified_str, bool(requires_gh_write)
                    )
                    if (
                        requires_gh_write and gh_write_verified_str == "true"
                        and status == "timed_out" and not exit_marker_present
                    ):
                        status, exit_code = "done", 0

                permission_denied = _should_classify_permission_denied(
                    log_text,
                    git_state,
                    requires_gh_write=bool(requires_gh_write),
                    gh_write_verified=gh_write_verified_str,
                )
                if permission_denied and status != "succeeded_gh_write_failed":
                    status = "permission_denied"

                files_touched = _git_state_files_touched(git_state)
                if not files_touched and worktree_path:
                    files_fn = _pkg("_worktree_files_touched")
                    if files_fn:
                        try:
                            files_touched = list(files_fn(worktree_path, job_base_sha) or [])
                        except TypeError:
                            try:
                                files_touched = list(files_fn(worktree_path) or [])
                            except Exception:
                                files_touched = []
                        except Exception:
                            files_touched = []

                pre_token_counts = _pkg("extract_tokens")(log_text, agent=agent)
                pre_in_tokens, pre_out_tokens = pre_token_counts
                pre_cache_read = int(getattr(pre_token_counts, "cache_read_tokens", 0) or 0)
                pre_model_version = _pkg("extract_model_version")(log_text, agent=agent)
                pre_cost_usd = _job_cost_usd(
                    agent, pre_in_tokens, pre_out_tokens, pre_model_version,
                    cache_read_tokens=pre_cache_read,
                )
                scope_review_job = {
                    "id": job_id,
                    "agent": agent,
                    "task_type": persisted_task_type or (
                        "review" if "review" in (task or "").lower() else ""
                    ),
                }
                if _force_scope_review_for_sentinel_cotrip(
                    scope_review_job,
                    in_tokens=pre_in_tokens,
                    out_tokens=pre_out_tokens,
                    cost_usd=pre_cost_usd,
                    files_touched=len(files_touched),
                    sentinel_path=os.path.join(
                        persisted_worktree_path or worktree_path or os.getcwd(),
                        ".synlynk", "sentinel.md"),
                    cache_read_tokens=pre_cache_read,
                ):
                    status = STATUS_SCOPE_REVIEW_REQUIRED
                    summary_status = STATUS_SCOPE_REVIEW_REQUIRED
                    summary_note = (
                        "TOKEN_BLOAT and COST_INFLATION tripped for the same job; "
                        "scope review required before finalization"
                    )

                proved_empty_diff = bool(
                    git_state
                    and git_state.get("base_commit")
                    and not git_state.get("has_activity")
                    and not git_state.get("dirty")
                    and not git_state.get("changed_files")
                    and not git_state.get("remote_has_activity")
                    and int(git_state.get("commits_ahead") or 0) == 0
                )
                if status in ("done", "completed") and proved_empty_diff:
                    noop_status, noop_label, noop_note = _downgrade_exit_zero_mutating_noop(
                        status,
                        exit_code,
                        files_touched,
                        requires_gh_write=bool(requires_gh_write),
                        task_type=persisted_task_type,
                        remote_has_activity=bool((git_state or {}).get("remote_has_activity")),
                        gh_verified=gh_write_verified_str,
                    )
                    if noop_label:
                        status = noop_status
                        summary_status = noop_label
                        summary_note = noop_note

                # Reconciliation can overlap with the sentinel path or a
                # second daemon pass.  Do not let a stale inspection overwrite
                # a terminal state that another actor already committed.
                settled = _settle_daemon_job_terminal(
                    conn, job_id, status, exit_code, now, release_reservation=True,
                    evidence_strength=("github" if gh_write_verified_str in ("true", "false") else "local"),
                    process_state=terminal_process_state,
                    effect_state=_effect_state_after_verification(
                        gh_write_verified_str, bool(requires_gh_write)
                    ),
                )
                if not settled:
                    # Another reconciler/sentinel won the terminal-state
                    # race.  Its status is authoritative; avoid emitting
                    # stale summaries, costs, or permission classifications.
                    continue
                duration_s = None
                try:
                    end_ts = time.mktime(time.strptime(now, "%Y-%m-%dT%H:%M:%S"))
                    start_ts = time.mktime(time.strptime(started_at, "%Y-%m-%dT%H:%M:%S"))
                    duration_s = max(0.0, end_ts - start_ts)
                except Exception:
                    duration_s = None
                if permission_denied and status != "succeeded_gh_write_failed":
                    summary_status = "PERMISSION_DENIED (headless auto-denied)"
                    summary_note = (
                        "headless permission auto-denial detected from log contents "
                        "(response empty, num_turns <= 1, or explicit no-output marker)"
                    )
                token_counts = _pkg("extract_tokens")(log_text, agent=agent)
                in_tokens, out_tokens = token_counts
                cache_read_tokens = int(getattr(token_counts, "cache_read_tokens", 0) or 0)
                basis = getattr(token_counts, "basis", "none")
                turn_breakdown = getattr(token_counts, "turns", None) or None
                model_version = _pkg("extract_model_version")(log_text, agent=agent)
                try:
                    _pkg("update_costs")(
                        f"{agent} job {job_id}",
                        in_tokens,
                        out_tokens,
                        duration_s or 0,
                        cache_read_tokens=cache_read_tokens,
                        model_version=model_version,
                        story_id=story_id,
                        agent=agent,
                        basis=basis,
                        job_id=job_id,
                        harness=agent,
                        turn_breakdown=turn_breakdown,
                        pr_number=_dispatch_cost_pr_number(log_text),
                    )
                except Exception as exc:
                    print(f"cost capture failed for {job_id}: {exc}", file=sys.stderr)
                    _ensure_daemon_job_cost_entry(
                        job_id, agent, story_id, log_text, conn=conn
                    )
                # Guarantee a row even if update_costs no-op'd (unmigrated flat-file path).
                cost_recorded = _ensure_daemon_job_cost_entry(
                    job_id, agent, story_id, log_text, conn=conn
                )
                if not cost_recorded:
                    cost_recorded = bool(conn.execute(
                        "SELECT cost_missing_reason FROM daemon_jobs WHERE job_id=?",
                        (job_id,),
                    ).fetchone()[0])
                emit_event(
                    "job_terminal",
                    {
                        "job_id": job_id,
                        "status": status,
                        "cost_recorded": cost_recorded,
                        "dispatch_context": dispatch_context,
                        "gh_write_verified": gh_write_verified_str,
                    },
                    emitted_by="_reconcile_daemon_jobs",
                )
                cost_usd = _job_cost_usd(
                    agent, in_tokens, out_tokens, model_version,
                    cache_read_tokens=cache_read_tokens,
                )
                if status == "failed_unverified" and not summary_status:
                    summary_status = terminal_status_for_unknown_exit()
                elif status == "succeeded_gh_write_failed" and not summary_status:
                    summary_status = "succeeded_gh_write_failed"
                task_sha256, task_preview = _task_sha256_and_preview(task)
                _pkg("_write_job_summary")(
                    job_id, agent, story_id, exit_code, duration_s, in_tokens,
                    out_tokens, cost_usd, files_touched,
                    worktree_path=worktree_path,
                    worktree_branch=worktree_branch,
                    status_label=summary_status, note=summary_note,
                    task_sha256=task_sha256, task_preview=task_preview,
                    log_text=log_text,
                )
            except Exception as exc:
                print(f"  ⚠ exception reconciling job {job_id}: {exc}", file=sys.stderr)
                continue
        conn.commit()
        from synlynk.review_fallback import reconcile_attempts

        reconcile_attempts(conn)
    finally:
        if owns_conn:
            conn.close()


def _reconcile_daemon_jobs(allow_network: bool = True) -> None:
    """Run one reconciliation pass and always release its SQLite handle.

    gh:#5930: the daemon tick passes ``allow_network=True`` (live GitHub
    verification); read-only surfaces pass ``False`` so `synlynk jobs`
    renders from state.db without spawning ``gh``.
    """
    conn = None
    original_get_db = _pkg("_get_db")
    try:
        conn = original_get_db()
        # Keep the implementation above responsible for the pass itself while
        # ensuring failures during setup or reconciliation cannot leak a fd.
        _reconcile_daemon_jobs_once(conn, allow_network=allow_network)
    finally:
        if conn is not None:
            conn.close()

def _dispatch_ready_jobs(max_parallel: int = 4) -> int:
    """Launches queued daemon_jobs up to max_parallel concurrently. Returns count launched.

    Scheduling logic (priority order, dependency gating, concurrency caps) stays here.
    Per-job execution (worktree, preflight, dispatch/permission flags, spawn) is
    delegated to dispatch_agent() so the queue path cannot silently diverge from
    the interactive dispatch path (#190).
    """
    import json as _json
    conn = _pkg("_get_db")()
    ensure_worktree_columns = _pkg("_ensure_daemon_job_columns")
    if ensure_worktree_columns is None:
        from synlynk.dispatch import _ensure_daemon_job_columns as ensure_worktree_columns
    ensure_worktree_columns(conn, {
        "worktree_path": "TEXT",
        "worktree_branch": "TEXT",
        "blocked_reason": "TEXT",
    })
    try:
        running_count = conn.execute(
            "SELECT COUNT(*) FROM daemon_jobs WHERE status='running'"
        ).fetchone()[0]
        if running_count >= max_parallel:
            return 0

        slots = max_parallel - running_count
        candidates = conn.execute(
            "SELECT job_id, agent, task, story_id, depends_on, log_path "
            "FROM daemon_jobs WHERE status='queued' "
            "ORDER BY priority ASC, enqueued_at ASC"
        ).fetchall()

        launched = 0
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        local_running = conn.execute(
            "SELECT COUNT(*) FROM daemon_jobs "
            "WHERE status='running' AND agent='local'"
        ).fetchone()[0]
        from synlynk.dispatch import _local_max_concurrent
        local_max = _local_max_concurrent()
        for job_id, agent, task, story_id, depends_on_json, log_path in candidates:
            if launched >= slots:
                break
            deps = _json.loads(depends_on_json or "[]")
            if deps:
                placeholders = ",".join("?" * len(deps))
                dep_rows = conn.execute(
                    f"SELECT job_id, status FROM daemon_jobs WHERE job_id IN ({placeholders})",
                    deps
                ).fetchall()
                dep_statuses = {r[0]: r[1] for r in dep_rows}
                # Terminal failure cascade: if any dependency failed, timed out, cancelled, or aborted, abort the dependent job
                terminal_fail_states = {"failed", "timeout", "timed_out", "cancelled", "error", "aborted"}
                if any(dep_statuses.get(d) in terminal_fail_states for d in deps):
                    _settle_daemon_job_terminal(
                        conn, job_id, "failed", 1, now, only_running=False,
                        process_state=_terminal_process_state(conn, job_id),
                        effect_state="not_required",
                    )
                    continue
                done_ids = {jid for jid, st in dep_statuses.items() if st == "done"}
                if done_ids != set(deps):
                    continue

            if agent == "local" and local_running >= local_max:
                # Capacity is a normal transient state. Leave the job queued
                # for the next daemon tick and continue considering other
                # harnesses in this pass.
                continue

            dispatch_fn = _pkg("dispatch_agent")
            if dispatch_fn is None:
                continue

            # Keep the queue path aligned with dispatch_agent's quota gate.  In
            # particular, do not invoke dispatch_agent for a candidate that is
            # already exhausted: its deferred return is normally useful for a
            # race, but callers may also replace the dispatch function (and an
            # exhausted job should remain queued regardless).
            quota_status_fn = _pkg("_quota_status_for_agent")
            if quota_status_fn:
                estimated_tokens = None
                if story_id:
                    story_row = conn.execute(
                        "SELECT estimated_tokens FROM stories WHERE story_id=?",
                        (story_id,),
                    ).fetchone()
                    if story_row:
                        estimated_tokens = story_row[0]
                qstatus = quota_status_fn(
                    conn, agent, estimated_tokens=estimated_tokens
                )
                if qstatus.get("status") == "exhausted":
                    continue
            try:
                job = dispatch_fn(
                    agent,
                    task,
                    story_id=story_id,
                    create_story=True,
                    force_agent=True,
                    job_id=job_id,
                )
            except (RuntimeError, ValueError) as exc:
                # Preflight/worktree/unknown-harness failures: fail the queue row so
                # the daemon does not spin forever on an unlaunchable job.
                with conn:
                    if str(exc).startswith(f"{PREFLIGHT_BLOCKED}:"):
                        conn.execute(
                            "UPDATE daemon_jobs SET blocked_reason=? WHERE job_id=?",
                            (str(exc), job_id),
                        )
                    _settle_daemon_job_terminal(
                        conn, job_id, "failed", 1, now, only_running=False,
                        process_state=_terminal_process_state(conn, job_id),
                        effect_state="not_required",
                    )
                continue

            if isinstance(job, dict) and job.get("deferred"):
                # dispatch_agent has already recorded the queued/deferred
                # state.  Do not overwrite it as running or count it launched.
                continue

            if job.get("fence"):
                render_fence = _pkg("render_task_fence")
                if render_fence:
                    print(render_fence(job["fence"]))

            # dispatch_agent updates daemon_jobs when the row already exists; re-apply
            # on this connection so the per-job commit contract remains visible here.
            conn.execute(
                "UPDATE daemon_jobs SET status='running', pid=?, started_at=?, log_path=?, "
                "worktree_path=?, worktree_branch=? "
                "WHERE job_id=?",
                (
                    job.get("pid"),
                    job.get("started_at") or now,
                    job.get("log_file") or log_path,
                    job.get("worktree_path"),
                    job.get("worktree_branch"),
                    job_id,
                ),
            )
            conn.commit()
            launched += 1
            if agent == "local":
                local_running += 1

        return launched
    finally:
        conn.close()

def cmd_jobs(all_jobs: bool = False, watch: bool = False, summary: Optional[str] = None,
             stalled: bool = False, json_output: bool = False,
             verify: bool = False) -> None:
    """Prints jobs from daemon_jobs in state.db; --all includes done/failed; --watch refreshes.

    gh:#5930: the render path performs local-only reconciliation by default
    (no `gh` subprocess). Pass ``verify=True`` (``synlynk jobs --verify`` or
    ``SYNLYNK_JOBS_LIVE_VERIFY=1``) to opt into live GitHub verification.
    """
    import time as _time
    live_verify = _jobs_live_verify_requested(explicit=True if verify else None)

    if summary:
        if json_output:
            conn = _pkg("_get_db")()
            try:
                from synlynk.job_status_projection import project_job_status
                print(json.dumps(project_job_status(conn, summary), sort_keys=True))
            finally:
                conn.close()
            return
        summary_path = _pkg("_job_summary_path")(summary)
        if not os.path.exists(summary_path):
            print(f"No summary for {summary} -- job may still be running or predates this feature")
            return
        with open(summary_path) as f:
            summary_text = f.read()
            print(summary_text, end="" if summary_text.endswith("\n") else "\n")
        from synlynk.scan import format_scan_delta
        scan_delta = format_scan_delta()
        if scan_delta:
            print(scan_delta)
        return

    if stalled:
        sentinel_path = os.path.join(".synlynk", "sentinel.md")
        sentinel_text = ""
        if os.path.exists(sentinel_path):
            with open(sentinel_path) as f:
                sentinel_text = f.read()
        pending_ids = _pkg("_stalled_job_ids_from_sentinel")(sentinel_text)
        if not pending_ids:
            print("No stalled jobs awaiting handoff.")
            return

        conn = _pkg("_get_db")()
        print(f"\n  {_BOLD}Stalled jobs — awaiting handoff{_RESET}\n")
        print(f"  {'JOB ID':14}  {'AGENT':8}  {'AGE':8}  {'TASK':36}  RECOMMENDED")
        print("  " + "─" * 90)
        try:
            for job_id in sorted(pending_ids):
                row = conn.execute(
                    "SELECT agent, task, started_at FROM daemon_jobs WHERE job_id=?",
                    (job_id,),
                ).fetchone()
                if not row:
                    continue
                agent, task_text, started_at = row
                age = "?"
                try:
                    if started_at:
                        started_ts = _time.mktime(_time.strptime(started_at, "%Y-%m-%dT%H:%M:%S"))
                        age_s = int(_time.time() - started_ts)
                        age = f"{age_s // 60}m{age_s % 60:02d}s" if age_s >= 60 else f"{age_s}s"
                except Exception:
                    age = "?"
                recommended = _pkg("_recommend_handoff_agent")(task_text or "", agent, conn)
                print(f"  {job_id:14}  {agent:8}  {age:8}  {(task_text or '')[:36]:36}  → {recommended}")
        finally:
            conn.close()
        print(f"\n  Run: synlynk jobs handoff <job_id> [--to <agent>]\n")
        return

    def _parse_age(enqueued_at: str) -> str:
        try:
            enq = _time.mktime(_time.strptime(enqueued_at, "%Y-%m-%dT%H:%M:%S"))
            age_s = int(_time.time() - enq)
            if age_s < 60:
                return f"{age_s}s"
            if age_s < 3600:
                return f"{age_s // 60}m{age_s % 60:02d}s"
            return f"{age_s // 3600}h{(age_s % 3600) // 60}m"
        except Exception:
            return "?"

    def _render_legacy_jobs() -> None:
        if live_verify:
            _pkg("_reconcile_jobs")()
        jobs = _load_jobs()
        if not jobs:
            print("No jobs found. Use `synlynk dispatch <agent> --task <task>` to start one.")
            return
        visible = jobs if all_jobs else [j for j in jobs if _job_status_is_active(j.get("status"))]
        if not visible:
            completed = len([j for j in jobs if j["status"] in ("completed", "failed", "failed_unverified", "permission_denied", "SCOPE_VIOLATION")])
            unknown = len([j for j in jobs if j["status"] == "unknown"])
            suffix = f"{completed} completed/failed"
            if unknown:
                suffix += f", {unknown} unknown"
            print(f"No running jobs. ({suffix} — use `synlynk jobs --all` to see)")
            return
        header = f"{'ID':12}  {'AGENT':10}  {'STATUS':22}  {'STORY':6}  TASK"
        print(f"{_BOLD}{header}{_RESET}")
        print("─" * 70)
        for j in visible:
            sid = (j.get("story_id") or "—")[:6]
            task = (j.get("task") or "")[:40]
            status = j["status"]
            color = _job_status_color(status)
            print(f"{j['id']:12}  {j['agent']:10}  {color}{status:22}{_RESET}  {sid:6}  {task}")

    def _render() -> None:
        conn_for_purpose = _pkg("_get_db")()
        try:
            _reconcile_typed_purpose(conn_for_purpose)
        finally:
            conn_for_purpose.close()
        _pkg("_reconcile_daemon_jobs")(allow_network=live_verify)
        conn = _pkg("_get_db")()
        if json_output:
            try:
                from synlynk.job_status_projection import project_job_status, record_shadow_comparison
                job_rows = conn.execute("SELECT job_id FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 50").fetchall()
                projections = []
                for (job_id,) in job_rows:
                    projections.append(project_job_status(conn, job_id))
                    record_shadow_comparison(conn, job_id)
                print(json.dumps({"schema": "job-status-truth.v1", "jobs": projections}, sort_keys=True))
            finally:
                conn.close()
            return
        routing_sql = ""
        blocked_by_job = {}
        try:
            job_cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
            if {"requested_harness", "actual_harness"} <= job_cols:
                routing_sql = ", requested_harness, actual_harness"
            if "blocked_reason" in job_cols:
                blocked_by_job = dict(conn.execute(
                    "SELECT job_id, blocked_reason FROM daemon_jobs "
                    "WHERE status='failed' AND blocked_reason LIKE ?",
                    (f"{PREFLIGHT_BLOCKED}:%",),
                ))
        except Exception:
            routing_sql = ""
        try:
            rows = conn.execute(
                "SELECT job_id, agent, story_id, status, enqueued_at, exit_code, "
                "context_mode, requires_gh_write, gh_write_verified"
                f"{routing_sql} "
                "FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 50"
            ).fetchall()
        except Exception:
            rows = conn.execute(
                "SELECT job_id, agent, story_id, status, enqueued_at, exit_code "
                "FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 50"
            ).fetchall()

        # #1979: the structured completion oracle is useful to operators only
        # when its verified evidence is visible on the normal jobs surface.
        # Keep this compact for the table, while `--json` continues to expose
        # the full versioned projection.
        truth_by_job = {}
        try:
            for truth_row in conn.execute(
                "SELECT d.job_id, t.verification_state, t.decision_reason, "
                "COUNT(e.evidence_id) "
                "FROM daemon_jobs d "
                "LEFT JOIN job_terminal_decision t ON t.job_id = d.job_id "
                "  AND t.revision = (SELECT MAX(t2.revision) "
                "                    FROM job_terminal_decision t2 "
                "                    WHERE t2.job_id = d.job_id) "
                "LEFT JOIN job_evidence e ON e.job_id = d.job_id "
                "GROUP BY d.job_id, t.verification_state, t.decision_reason"
            ).fetchall():
                job_id, verification_state, reason_code, evidence_count = truth_row
                truth_by_job[job_id] = (
                    verification_state or "unknown",
                    reason_code or "oracle_decision_missing",
                    int(evidence_count or 0),
                )
        except (sqlite3.Error, TypeError):
            # Older state databases may not have the truth tables yet. The
            # legacy job table remains readable and reports unknown evidence.
            pass
        finally:
            conn.close()

        if not rows:
            _render_legacy_jobs()
            return

        flat_by_id = {
            (job.get("id") or job.get("job_id")): job.get("status")
            for job in _load_jobs()
            if job.get("id") or job.get("job_id")
        }
        if all_jobs:
            visible = rows
        else:
            visible = [r for r in rows if _job_status_is_active(
                _displayed_job_status(r[3], flat_by_id.get(r[0]))
            )]
            if not visible:
                done = sum(1 for r in rows if r[3] in ("done", "failed", "permission_denied"))
                unknown = sum(1 for r in rows if r[3] == "unknown")
                suffix = f"{done} completed"
                if unknown:
                    suffix += f", {unknown} unknown"
                print(f"  No active jobs. ({suffix} — use synlynk jobs --all)")
                return

        header = (
            f"{'ID':14}  {'AGENT':8}  {'STORY':12}  {'STATUS':22}  "
            f"{'CTX':6}  {'AGE':8}  {'EXIT':4}  GH-WRITE  VERIFY   EVIDENCE"
        )
        print(f"{_BOLD}{header}{_RESET}")
        print("  " + "─" * 96)
        for row in visible:
            # Support legacy 6-col rows, extended context rows, and gh-write rows.
            if len(row) >= 9:
                (job_id, agent, story_id, status, enqueued_at, exit_code,
                 ctx_mode, requires_gh_write, gh_write_verified_val) = row[:9]
            elif len(row) >= 7:
                job_id, agent, story_id, status, enqueued_at, exit_code, ctx_mode = row[:7]
                requires_gh_write, gh_write_verified_val = None, None
            else:
                job_id, agent, story_id, status, enqueued_at, exit_code = row[:6]
                ctx_mode = None
                requires_gh_write, gh_write_verified_val = None, None
            sid = (story_id or "—")[:12]
            age = _parse_age(enqueued_at)
            status = _displayed_job_status(status, flat_by_id.get(job_id))
            color = _job_status_color(status)
            exit_str = str(exit_code) if exit_code is not None else "—"
            ctx = (ctx_mode or "—")[:6]
            if not requires_gh_write:
                gh_write_display = "—"
            elif gh_write_verified_val == "true":
                gh_write_display = "✓"
            elif gh_write_verified_val == "false":
                gh_write_display = "✗"
            else:
                gh_write_display = "?"
            verification_state, reason_code, evidence_count = truth_by_job.get(
                job_id, ("unknown", "oracle_decision_missing", 0)
            )
            verify_display = verification_state[:7]
            evidence_display = f"{evidence_count} ({reason_code[:24]})"
            route = ""
            if len(row) >= 11 and row[9] and row[10] and row[9] != row[10]:
                route = f"  {row[9]}->{row[10]}"
            print(
                f"  {job_id:14}  {agent:8}  {sid:12}  "
                f"{color}{status:22}{_RESET}  {ctx:6}  {age:8}  {exit_str:4}  "
                f"{gh_write_display:^8} {verify_display:7}  {evidence_display}{route}"
            )
            if job_id in blocked_by_job:
                print(f"    {blocked_by_job[job_id]}")

    if watch:
        try:
            while True:
                print("\033[H\033[J", end="")
                try:
                    _render()
                except Exception as e:
                    print(f"  render error: {e}")
                print(f"\n  {_DIM}Refreshing every 2s... Ctrl-C to exit{_RESET}")
                _time.sleep(2)
        except KeyboardInterrupt:
            pass
    else:
        _render()


def cmd_jobs_reconcile_truth(job_id: str, evidence_json: str | None = None) -> int:
    """Append an operator observation through the canonical oracle."""
    conn = _pkg("_get_db")()
    try:
        from synlynk.job_truth import record_evidence_and_reconcile
        evidence = json.loads(evidence_json) if evidence_json else {
            "kind": "observer_error", "result": "unknown", "reason": "manual_reconciliation_requested",
        }
        if not isinstance(evidence, dict):
            raise ValueError("--evidence-json must decode to an object")
        evidence.setdefault("source", "cli-manual-reconciliation")
        evidence.setdefault("event_id", f"manual:{job_id}:{time.time_ns()}")
        decision = record_evidence_and_reconcile(conn, job_id, evidence)
        from synlynk.job_status_projection import project_job_status, record_shadow_comparison
        record_shadow_comparison(conn, job_id)
        print(json.dumps({"job_id": job_id, "decision": decision.status,
                          "reason_code": decision.reason_code,
                          "projection": project_job_status(conn, job_id)}, sort_keys=True))
        return 0
    except (ValueError, TypeError, sqlite3.Error) as exc:
        print(f"manual reconciliation failed: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def cmd_jobs_cleanup_resolve(
    job_id: str,
    *,
    accept_risk: bool = False,
    reason: str | None = None,
    now: str | None = None,
    actor: str | None = None,
) -> int:
    """Audit an operator's acceptance of aged, unresolved process cleanup."""
    if not accept_risk:
        print("cleanup-resolve requires --accept-risk", file=sys.stderr)
        return 2
    reason = (reason or "").strip()
    if not reason:
        print("cleanup-resolve requires a non-empty --reason", file=sys.stderr)
        return 2

    occurred_at = now or datetime.now().astimezone().isoformat()
    observed_now = _parse_iso8601(occurred_at)
    if observed_now is None:
        print("cleanup-resolve received an invalid timestamp", file=sys.stderr)
        return 1
    actor = actor or getpass.getuser()
    conn = _pkg("_get_db")()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT process_state, cleanup_deadline_at, "
            "COALESCE(harness, agent, 'unknown'), COALESCE(role, 'unknown') "
            "FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            conn.rollback()
            print(f"cleanup-resolve: job {job_id} not found", file=sys.stderr)
            return 1
        process_state, deadline_value, harness, role = row
        if process_state == "cleanup_overridden":
            conn.rollback()
            from synlynk.job_status_projection import project_job_status
            projection = project_job_status(conn, job_id)
            print(json.dumps({
                "job_id": job_id,
                "process_state": projection["process_state"],
                "process_stop_verified": projection["process_stop_verified"],
                "cleanup_risk_accepted": projection["cleanup_risk_accepted"],
                "effect_state": projection["effect_state"],
                "idempotent": True,
            }, sort_keys=True))
            return 0
        if process_state != "cleanup_unverified":
            conn.rollback()
            print(
                f"cleanup-resolve: job {job_id} is {process_state!r}, not cleanup_unverified",
                file=sys.stderr,
            )
            return 1
        deadline = _parse_iso8601(deadline_value)
        if deadline is None:
            conn.rollback()
            print(
                f"cleanup-resolve: job {job_id} has no valid cleanup deadline",
                file=sys.stderr,
            )
            return 1
        if observed_now < deadline:
            conn.rollback()
            print(
                f"cleanup-resolve is not available until {deadline.isoformat()}",
                file=sys.stderr,
            )
            return 1

        contract = conn.execute(
            "SELECT contract_id, contract_version FROM job_effect_contract WHERE job_id=?",
            (job_id,),
        ).fetchone()
        contract_id, contract_version = contract if contract else ("unknown_contract", 1)
        sequence = conn.execute(
            "SELECT COALESCE(MAX(sequence), -1) + 1 FROM job_lifecycle_event WHERE job_id=?",
            (job_id,),
        ).fetchone()[0]
        process_result = {
            "accept_risk": True,
            "actor": actor,
            "previous_process_state": process_state,
            "process_state": "cleanup_overridden",
            "reason": reason,
        }
        conn.execute(
            "INSERT INTO job_lifecycle_event "
            "(event_id, job_id, contract_id, contract_version, event_type, sequence, "
            "harness, role, process_result_json, evidence_refs_json, occurred_at, "
            "schema_version, compatibility, accepted, rejection_reason) "
            "VALUES (?, ?, ?, ?, 'correction', ?, ?, ?, ?, '[]', ?, "
            "'lifecycle.v1', 0, 1, NULL)",
            (
                f"cleanup-override:{job_id}", job_id, contract_id,
                int(contract_version or 1), int(sequence), harness or "unknown",
                role or "unknown", json.dumps(process_result, sort_keys=True), occurred_at,
            ),
        )
        conn.execute(
            "UPDATE daemon_jobs SET process_state='cleanup_overridden' "
            "WHERE job_id=? AND process_state='cleanup_unverified'",
            (job_id,),
        )
        _release_daemon_job_reservation(
            conn, job_id, process_state="cleanup_overridden"
        )
        from synlynk.job_truth import ensure_latest_terminal_outbox
        ensure_latest_terminal_outbox(conn, job_id)
        conn.commit()

        from synlynk.job_status_projection import project_job_status
        projection = project_job_status(conn, job_id)
        print(json.dumps({
            "job_id": job_id,
            "process_state": projection["process_state"],
            "process_stop_verified": projection["process_stop_verified"],
            "cleanup_risk_accepted": projection["cleanup_risk_accepted"],
            "effect_state": projection["effect_state"],
            "actor": actor,
            "reason": reason,
        }, sort_keys=True))
        return 0
    except sqlite3.Error as exc:
        conn.rollback()
        print(f"cleanup-resolve failed: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

def cmd_jobs_handoff(job_id: str, to_agent: str = None) -> None:
    """Transfer a stalled job to another harness, preserving context."""
    from synlynk.dispatch import dispatch_agent as _dispatch

    conn = _pkg("_get_db")()
    try:
        row = conn.execute(
            "SELECT agent, task, story_id, handoff_count, previous_agents FROM daemon_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            print(f"  ✗ Job {job_id} not found.")
            return

        orig_agent, task_text, story_id, handoff_count, previous_agents_json = row
        previous = json.loads(previous_agents_json) if previous_agents_json else []
        if not to_agent:
            to_agent = _pkg("_recommend_handoff_agent")(task_text or "", orig_agent, conn)

        ctx_path = os.path.join(".synlynk", "contexts", f"{job_id}.md")
        context_text = ""
        if os.path.exists(ctx_path):
            with open(ctx_path) as f:
                context_text = f.read()
        handoff_note = (
            "\n## Handoff Note\n"
            f"- Previous agent: {orig_agent}\n"
            "- Reason: HANDOFF_PENDING (stall/quota/flatline)\n"
            f"- Handoff #{int(handoff_count or 0) + 1}\n"
        )
        if context_text:
            with open(ctx_path, "a") as f:
                if "## Handoff Note" not in context_text:
                    f.write(handoff_note)
            with open(ctx_path) as f:
                context_text = f.read()
        else:
            os.makedirs(os.path.dirname(ctx_path), exist_ok=True)
            with open(ctx_path, "w") as f:
                f.write(handoff_note.lstrip("\n"))
            context_text = handoff_note.lstrip("\n")

        previous.append(orig_agent)
        conn.execute(
            "UPDATE daemon_jobs SET handoff_count=?, previous_agents=? WHERE job_id=?",
            (int(handoff_count or 0) + 1, json.dumps(previous), job_id),
        )
        conn.commit()
    finally:
        conn.close()

    sentinel_path = os.path.join(".synlynk", "sentinel.md")
    if os.path.exists(sentinel_path):
        with open(sentinel_path) as f:
            lines = f.readlines()
        with open(sentinel_path, "w") as f:
            for line in lines:
                if job_id in line and "HANDOFF_PENDING" in line:
                    continue
                f.write(line)

    handoff_task = task_text
    if context_text:
        handoff_task = f"{task_text}\n\n{context_text}"
    print(f"  ✓ Handing off {job_id} from {orig_agent} → {to_agent}")
    result = _dispatch(
        to_agent,
        task=handoff_task,
        story_id=story_id or None,
        create_story=True,
        context_mode="none",
        skip_preflight=False,
    )

    new_context_file = result.get("context_file")
    if not new_context_file:
        new_context_file = os.path.join(".synlynk", "contexts", f"{result.get('id', '')}.md")
    if new_context_file:
        os.makedirs(os.path.dirname(new_context_file), exist_ok=True)
        with open(new_context_file, "w") as f:
            f.write(handoff_task)

    print(f"  ✓ New job: {result.get('id', '?')}")
