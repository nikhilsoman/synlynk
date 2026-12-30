"""Verify the GitHub effect attributable to a review dispatch."""

import fcntl
import json
import logging
import sqlite3
import subprocess
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from synlynk import flow_control
from synlynk.gh_verify import _gh_logins_match, _parse_iso8601

_LOG = logging.getLogger(__name__)
_UNCOUNTED = {"quota", "preflight_blocked"}


def review_posted_for_attempt(
    reviews, *, head_oid, expected_author, started_at, completed_at,
    next_attempt_started_at=None, now=None,
):
    start = _parse_iso8601(started_at, naive_as="local")
    if not head_oid or not expected_author or start is None:
        return "review_not_posted"

    completion = _parse_iso8601(completed_at, naive_as="local")
    next_start = _parse_iso8601(next_attempt_started_at, naive_as="local")
    end = completion or next_start or now or datetime.now(timezone.utc)
    for review in reviews or []:
        if (review.get("commit") or {}).get("oid") != head_oid:
            continue
        if not _gh_logins_match((review.get("author") or {}).get("login"), expected_author):
            continue
        submitted = _parse_iso8601(review.get("submittedAt"))
        if submitted is not None and start <= submitted <= end:
            if next_start is None or submitted < next_start:
                return "posted"
    return "review_not_posted"


def max_attempts():
    return int(flow_control.setting("review.max_attempts", 3))


def next_attempt(state, *, eligible, author_harness, head_oid):
    attempts = state.get("attempts", []) if state.get("head_oid") == head_oid else []
    if sum(attempt["status"] not in _UNCOUNTED for attempt in attempts) >= max_attempts():
        return "escalate", "attempts_exhausted"
    tried = {attempt["harness"] for attempt in attempts if attempt["status"] != "preflight_blocked"}
    for harness in eligible:
        if harness != author_harness and harness not in tried:
            return "dispatch", harness
    return "escalate", "no_eligible"


_gh_runner = subprocess.run


def _gh(*args):
    return _gh_runner(
        ["synlynk", "gh", "--role", "pm", "--", *args],
        check=True, capture_output=True, text=True, timeout=20,
    ).stdout


def _pr(pr_number, *, reviews=True, gh_runner=None):
    fields = "headRefOid,state,reviews" if reviews else "headRefOid,state"
    try:
        result = json.loads((gh_runner or _gh)("pr", "view", str(pr_number), "--json", fields))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(result, dict) or not result.get("headRefOid"):
        return None
    if reviews and not isinstance(result.get("reviews"), list):
        return None
    return result


def dispatch_head(pr_number, *, gh_runner=None):
    pr = _pr(pr_number, reviews=False, gh_runner=gh_runner) if gh_runner else _pr(pr_number, reviews=False)
    return pr["headRefOid"] if pr and pr.get("state") == "OPEN" else None


def record_attempt(conn, pr_number, head_oid, job_id, harness, *, started_at, status="running", reason=None):
    conn.execute(
        """INSERT INTO review_attempts
           (pr_number, head_oid, job_id, harness, started_at, status, reason, completed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(job_id) DO UPDATE SET
               head_oid=excluded.head_oid, started_at=excluded.started_at,
               harness=excluded.harness, status=excluded.status,
               reason=excluded.reason, completed_at=excluded.completed_at
           WHERE review_attempts.status='quota' AND excluded.status='running'""",
        (pr_number, head_oid, job_id, harness, started_at, status, reason,
         started_at if status in _UNCOUNTED else None),
    )


def _excluded(conn, pr_number):
    row = conn.execute(
        "SELECT excluded_until FROM review_sweep_exclusions WHERE pr_number=?", (pr_number,)
    ).fetchone()
    return bool(row and datetime.fromisoformat(row[0]) > datetime.now(timezone.utc))


def sweep_excluded(conn, pr_number):
    return flow_control.mode("review") == "enforce" and _excluded(conn, pr_number)


def escalate(pr_number, outcomes, reason):
    from synlynk import _get_db

    if flow_control.mode("review") != "enforce":
        return
    with closing(_get_db()) as conn:
        if _excluded(conn, pr_number):
            return
        attempts = [attempt for attempt in outcomes if attempt["status"] not in _UNCOUNTED]
        lines = [f"Review fallback needs human review ({reason}).", "", f"Attempts made: {len(attempts)}"]
        lines.extend(
            f"- {attempt['harness']} ({attempt['job_id']}): {attempt['status']}"
            for attempt in attempts
        )
        days = int(flow_control.setting("review.exclusion_days", 7))
        excluded_until = datetime.now(timezone.utc) + timedelta(days=days)
        _gh("pr", "edit", str(pr_number), "--add-label", "needs-human-review")
        _gh("pr", "comment", str(pr_number), "--body", "\n".join(lines))
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO review_sweep_exclusions VALUES (?, ?, ?)",
                (pr_number, excluded_until.isoformat(), reason),
            )


def _eligible(conn, pr_number, task, *, model_override=None):
    from synlynk.db import (
        _implementation_identity_from_native_cost_entry,
        _implementation_job_from_branch,
        _job_execution_identity,
    )
    from synlynk.dispatch import (
        _eligible_harnesses_for_task_type,
        _filter_review_collision_harnesses,
        _filter_dispatch_harnesses,
        resolve_dispatch_model,
    )
    from synlynk.models import valid_harness_model_ids
    from synlynk.quota import provider_pool_preflight

    job = _implementation_job_from_branch(conn, pr_number)
    _, author_model = _job_execution_identity(conn, job) if job else (None, None)
    if not author_model:
        _, author_model = _implementation_identity_from_native_cost_entry(conn, pr_number)
    harnesses = _filter_review_collision_harnesses(
        _eligible_harnesses_for_task_type("review"), task_type="review", task=task, db_conn=conn,
    )
    harnesses = _filter_dispatch_harnesses(
        harnesses, task=task, task_type="review", requires_gh_write=True,
    )
    eligible = {}
    for harness in harnesses:
        compatible_override = (
            model_override
            if model_override and model_override in valid_harness_model_ids(harness, conn=conn)
            else None
        )
        model = resolve_dispatch_model(
            harness, task, role="qa", task_type="review", model=compatible_override,
        )["resolved_model"]
        if (not author_model or model != author_model) and (
            provider_pool_preflight(conn, harness, model, None).get("status") != "exhausted"
        ):
            eligible[harness] = model
    return eligible


def _attempts(conn, pr_number, head_oid):
    return [
        dict(zip(("job_id", "harness", "status", "reason"), row))
        for row in conn.execute(
            """SELECT job_id, harness, status, reason FROM review_attempts
               WHERE pr_number=? AND head_oid=? ORDER BY started_at, rowid""",
            (pr_number, head_oid),
        )
    ]


def _review_task(pr_number):
    return (
        f"Review PR #{pr_number} on its current head and post the review to GitHub. "
        f"Check out PR #{pr_number} in your worktree before running synlynk pr check."
    )


def _decision(conn, pr_number, head_oid):
    attempts = _attempts(conn, pr_number, head_oid)
    if any(attempt["status"] in {"running", "posted", "review_check_unavailable"} for attempt in attempts):
        return None, None, attempts, {}
    models = _eligible(conn, pr_number, _review_task(pr_number))
    action, target = next_attempt(
        {"head_oid": head_oid, "attempts": attempts},
        eligible=models, author_harness=None, head_oid=head_oid,
    )
    return action, target, attempts, models


def enforce_fallback(conn, pr_number):
    """Serialize decision and launch across dispatchers sharing the ledger."""
    with review_lock(conn, pr_number, "fallback") as acquired:
        return acquired and _enforce_locked(conn, pr_number)


@contextmanager
def review_lock(conn, pr_number, operation):
    db_path = next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), None)
    if not db_path:
        yield True
        return
    lock_path = Path(db_path).with_name(f".review-{operation}-{pr_number}.lock")
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def _enforce_locked(conn, pr_number):
    from synlynk.dispatch import dispatch_agent

    while flow_control.mode("review") == "enforce" and not _excluded(conn, pr_number):
        head = dispatch_head(pr_number)
        if not head:
            pr = _pr(pr_number, reviews=False)
            return bool(pr and pr["state"] != "OPEN")
        action, target, attempts, models = _decision(conn, pr_number, head)
        if action is None:
            return True
        fresh_head = dispatch_head(pr_number)
        if not fresh_head:
            return False
        if fresh_head != head:
            continue
        if flow_control.mode("review") != "enforce":
            return True
        if action == "escalate":
            escalate(pr_number, attempts, target)
            return True
        result = dispatch_agent(
            target, _review_task(pr_number) + f" Review only commit {head}.",
            role="qa", task_type="review",
            force_agent=True, pin_harness=True, requires_gh_write=True,
            gh_write_target_kind="pr", gh_write_expect="review_posted",
            _startup_failover=False, model=models[target], review_head=head,
        )
        if not (result.get("review_quota") or result.get("review_head_changed")):
            return bool(result.get("pid"))
    return True


def handle_initial_exhaustion(conn, pr_number):
    """Handle an empty auto-routing pool before the first review job exists."""
    head = dispatch_head(pr_number)
    if not head:
        return
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='review_attempts'").fetchone():
        action, reason, _, _ = _decision(conn, pr_number, head)
        if action != "escalate":
            return
    else:
        reason = "no_eligible"
    flow_control.record_event("review", "review_not_posted", {
        "pr_number": pr_number, "head_oid": head, "reason": reason, "next_harness": None,
    })
    if flow_control.mode("review") == "enforce":
        from synlynk import _get_db

        with closing(_get_db()) as writer:
            enforce_fallback(writer, pr_number)


def dispatch_allowed(conn, pr_number, head_oid, harness):
    if flow_control.mode("review") != "enforce":
        return True
    attempts = _attempts(conn, pr_number, head_oid)
    if any(attempt["status"] in {"running", "posted", "review_check_unavailable"} for attempt in attempts):
        return False
    return next_attempt(
        {"head_oid": head_oid, "attempts": attempts}, eligible=[harness],
        head_oid=head_oid, author_harness=None,
    )[0] == "dispatch"


def reconcile_attempts(conn):
    """Settle attempts after daemon terminal state has been committed."""
    from synlynk.jobs import is_terminal_status

    try:
        rows = conn.execute(
            """SELECT a.rowid, a.pr_number, a.head_oid, a.job_id, a.started_at,
                      j.status, j.completed_at, j.gh_write_author
               FROM review_attempts a JOIN daemon_jobs j ON j.job_id=a.job_id
               WHERE a.status='running' ORDER BY a.started_at, a.rowid"""
        ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table: review_attempts" in str(exc):
            return
        raise
    for rowid, pr_number, head, job_id, start, job_status, end, author in rows:
        if not is_terminal_status(job_status) and job_status not in {
            "timed_out", "killed_zombie", "succeeded_gh_write_failed",
        }:
            continue
        pr = _pr(pr_number)
        next_row = conn.execute(
            """SELECT started_at FROM review_attempts
               WHERE pr_number=? AND (started_at, rowid) > (?, ?) AND status NOT IN ('quota', 'preflight_blocked')
               ORDER BY started_at, rowid LIMIT 1""",
            (pr_number, start, rowid),
        ).fetchone()
        status = "review_check_unavailable"
        if pr is not None and not author:
            status = "author_unrecorded"
        if pr is not None and author:
            status = review_posted_for_attempt(
                pr["reviews"], head_oid=head, expected_author=author,
                started_at=start, completed_at=end, next_attempt_started_at=next_row[0] if next_row else None,
            )
        can_fallback = status == "review_not_posted" and pr.get("state") == "OPEN" and not next_row
        pending = int(can_fallback and flow_control.mode("review") == "enforce")
        with conn:
            updated = conn.execute(
                """UPDATE review_attempts SET status=?, reason=?, completed_at=?, fallback_pending=?
                   WHERE job_id=? AND status='running'""",
                (status, status, end, pending, job_id),
            ).rowcount
        if not updated or status == "posted":
            continue
        detail = {"pr_number": pr_number, "head_oid": head, "job_id": job_id}
        if can_fallback:
            try:
                action, target, _, _ = _decision(conn, pr_number, pr["headRefOid"])
                detail["next_harness"] = target if action == "dispatch" else None
                if action == "escalate":
                    detail["reason"] = target
            except (OSError, RuntimeError, sqlite3.Error, subprocess.SubprocessError, ValueError):
                _LOG.exception("Could not compute review eligibility for PR %s", pr_number)
        flow_control.record_event("review", status, detail)
    pending = conn.execute(
        "SELECT job_id, pr_number FROM review_attempts WHERE fallback_pending=1"
    ).fetchall()
    for job_id, pr_number in pending:
        try:
            if enforce_fallback(conn, pr_number):
                with conn:
                    conn.execute("UPDATE review_attempts SET fallback_pending=0 WHERE job_id=?", (job_id,))
        except (OSError, RuntimeError, sqlite3.Error, subprocess.SubprocessError, ValueError):
            _LOG.exception("Review fallback failed for PR %s", pr_number)
