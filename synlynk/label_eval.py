"""Observe terminal labels against independently collected, three-valued evidence."""

import hashlib
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone

from synlynk.eval_trace import record_finding, record_stage_event
from synlynk.job_truth import STATUS_ALIASES, TERMINAL_STATUSES
from synlynk.jobs import TERMINAL_JOB_STATUSES
from synlynk.sentinel import capture_process_identity


def pr_exists(pulls):
    return None if pulls is None else bool(pulls)


def branch_pushed(remote_refs):
    return None if remote_refs is None else bool(remote_refs.strip())


def commits_present(pull, local_count):
    if pull is not None and "commits" in pull:
        return bool(pull["commits"])
    return None if local_count is None else int(local_count) > 0


def _timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def review_posted(reviews, actor, started_at, completed_at, head_oid):
    if reviews is None or not (actor and started_at and completed_at):
        return None
    start = _timestamp(started_at)
    end = _timestamp(completed_at)
    return any(
        review.get("submittedAt")
        and start <= _timestamp(review["submittedAt"]) <= end
        and (review.get("author") or {}).get("login", "").removesuffix("[bot]").casefold()
        == actor.removesuffix("[bot]").casefold()
        and (not head_oid or (review.get("commit") or {}).get("oid") == head_oid)
        for review in reviews
    )


def process_exited(pid_present, expected_start, observed_start, process_state):
    if pid_present is False:
        return True
    if expected_start and observed_start:
        return expected_start != observed_start
    return True if process_state == "stopped_verified" else None


def _read(*args, cwd):
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def _pid_present(pid):
    if not pid or pid < 1:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _observe(job, repo, read):
    branch = job["worktree_branch"]
    target = job["pr_number"]
    if not target and job["kind"] in {"github_review", "github_pr_merge", "github_pr_open"}:
        target = job["target"]
    fields = "number,state,commits,reviews"
    pulls = None
    if target:
        raw = read("gh", "pr", "view", "--json", fields, "--", str(target), cwd=repo)
        pulls = [json.loads(raw)] if raw is not None else None
    elif branch:
        raw = read("gh", "pr", "list", "--state", "all", "--head", branch,
                   "--json", fields, cwd=repo)
        pulls = json.loads(raw) if raw is not None else None
    pull = pulls[0] if pulls and len(pulls) == 1 else None
    refs = read("git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}",
                cwd=repo) if branch else None
    local_count = None
    if job["worktree_path"] and branch and (pull is None or target):
        local_count = read("git", "rev-list", "--count",
                           f"refs/remotes/origin/main..refs/heads/{branch}", "--",
                           cwd=job["worktree_path"])
    pid = job["pid"]
    present = _pid_present(pid)
    expected = json.loads(job["pid_identity"] or "{}") or {}
    current = (capture_process_identity(pid) or {}) if present and expected else {}
    return {
        "pr_exists": pr_exists(pulls),
        "pr_state": pull["state"] if pull else None,
        "branch_pushed": branch_pushed(refs),
        "commits_present": commits_present(pull if not target else None, local_count),
        "review_posted": review_posted(
            pull.get("reviews") if pull else None, job["expected_actor"],
            job["started_at"], job["completed_at"], job["head_oid"],
        ),
        "process_exited": process_exited(
            present, expected.get("start_time"), current.get("start_time"), job["process_state"],
        ),
    }, pull["number"] if pull else None


def _compare(job, outcome):
    label = job["status"]
    canonical = STATUS_ALIASES.get(label, label)
    claims = {}
    if canonical in {"completed", "completed_without_changes", "failed_noop_denied", "timed_out"}:
        claims["process_exited"] = True
    if canonical in {"completed_without_changes", "failed_noop_denied"}:
        claims["commits_present"] = False
    if label == "unpushed_branch":
        claims["branch_pushed"] = False
    if canonical == "completed" or label == "succeeded_gh_write_failed":
        if job["purpose"] == "review" or job["kind"] == "github_review":
            claims["review_posted"] = canonical == "completed"
        elif job["kind"] == "github_pr_open":
            claims["pr_exists"] = canonical == "completed"
        elif job["kind"] == "github_pr_merge":
            claims["pr_merged"] = canonical == "completed"
    state = outcome["pr_state"]
    observed = {**outcome, "pr_merged": None if state is None else state == "MERGED"}

    contradictions = [
        field for field, expected in claims.items()
        if observed[field] is not None and observed[field] != expected
    ]
    if contradictions:
        return "mismatch", contradictions
    if claims and all(observed[field] is not None for field in claims):
        return "match", []
    return "unknown", []


def evaluate_terminal_jobs(conn, repo, *, read=_read, window="7d"):
    """Collect one sample per terminal job and record proven contradictions.

    Missing probes remain unknown. The caller supplies a migrated connection
    and the checkout for this job database's repository.
    """
    statuses = sorted((TERMINAL_JOB_STATUSES | TERMINAL_STATUSES | STATUS_ALIASES.keys())
                      - {"unknown", "verifying", "pending_verification"})
    placeholders = ", ".join("?" for _ in statuses)
    cursor = conn.execute(
        f"""SELECT j.job_id, j.story_id, j.status, j.purpose, j.worktree_branch,
                   j.worktree_path, j.started_at, j.completed_at, j.enqueued_at,
                   j.pid, j.pid_identity, j.process_state,
                   c.kind, c.target, c.expected_actor, r.pr_number, r.head_oid
            FROM daemon_jobs AS j
            LEFT JOIN job_effect_contract AS c ON c.job_id = j.job_id
            LEFT JOIN review_attempts AS r ON r.job_id = j.job_id
            WHERE j.status IN ({placeholders})
            ORDER BY j.job_id""",
        statuses,
    )
    columns = [column[0] for column in cursor.description]
    results = []
    for row in cursor.fetchall():
        job = dict(zip(columns, row))
        outcome, number = _observe(job, repo, read)
        verdict, contradictions = _compare(job, outcome)
        evidence = {
            "job_id": job["job_id"], "stored_label": job["status"],
            "verified_outcome": outcome, "verdict": verdict,
            "contradictions": contradictions, "pr_number": number,
        }
        results.append(evidence)
        record_stage_event(
            conn, story_id=job["story_id"] or job["job_id"], stage="job_terminal",
            ts=job["completed_at"] or job["enqueued_at"], source="github",
            job_id=job["job_id"], pr_number=number, attrs=evidence,
        )
        if verdict == "mismatch":
            digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
            finding_id = f"label-eval-{window}-{digest}"
            try:
                record_finding(conn, kind="label_mismatch", subject=job["job_id"],
                               window=window, evidence=evidence, finding_id=finding_id)
            except sqlite3.IntegrityError:
                if not conn.execute("SELECT 1 FROM eval_finding WHERE id = ?",
                                    (finding_id,)).fetchone():
                    raise
    return results


def summarize_terminal_labels(conn, repo, *, read=_read, window="7d"):
    """Count observe-only samples and label contradictions for a window."""
    results = evaluate_terminal_jobs(conn, repo, read=read, window=window)
    samples = len(results)
    contradictions = sum(1 for row in results if row["verdict"] == "mismatch")
    rate = (contradictions / samples) if samples else 0.0
    return {
        "window": window,
        "samples": samples,
        "contradictions": contradictions,
        "mismatch_rate": rate,
    }


def format_label_eval_report(summary) -> str:
    return (
        f"label-eval window={summary['window']} samples={summary['samples']} "
        f"contradictions={summary['contradictions']} "
        f"mismatch_rate={summary['mismatch_rate']:.3f}"
    )


def cmd_jobs_label_eval(conn, repo, *, read=_read, window="7d") -> int:
    """Print the observe-only terminal label report. Does not change job status."""
    print(format_label_eval_report(
        summarize_terminal_labels(conn, repo, read=read, window=window)
    ))
    return 0
