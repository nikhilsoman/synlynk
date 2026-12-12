"""Classify and prune terminal dispatch worktrees while keeping their branches."""

import json
import os
import shutil
import sqlite3
import stat
import subprocess
from contextlib import closing

from synlynk.job_truth import STATUS_ALIASES, TERMINAL_STATUSES
from synlynk.jobs import TERMINAL_JOB_STATUSES
from synlynk.worktree import WorktreeEntry, _is_subpath, _parse_worktree_porcelain
from synlynk.worktree_hygiene import _is_protected_entry


def _get_db():
    from synlynk import _get_db

    return _get_db(migrate=False)


def _git(path, *args):
    return subprocess.run(
        ["git", "-C", path, *args], capture_output=True, text=True, timeout=20,
    )


def load_jobs_by_worktree(conn):
    """Load the newest ledger job for each path, including known PR identity."""
    return _load_jobs(conn)


def _load_jobs(conn, path=None):
    columns = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
    optional = ("base_sha", "gh_write_target", "cross_branch_pr", "process_state")
    fields = ", ".join(f"j.{key}" if key in columns else f"NULL AS {key}" for key in optional)
    where = "j.worktree_path IS NOT NULL" if path is None else "j.worktree_path = ?"
    rows = conn.execute(
        f"""SELECT j.job_id, j.worktree_path, j.worktree_branch, j.task_type,
                   j.status, j.log_path, {fields},
                   (SELECT CASE WHEN COUNT(DISTINCT r.pr_number) = 1 THEN MAX(r.pr_number) END
                      FROM capability_ratings r WHERE r.story_id = j.story_id)
            FROM daemon_jobs j WHERE {where} ORDER BY j.rowid""",
        () if path is None else (path,),
    )
    jobs = {}
    keys = ("id", "worktree_path", "worktree_branch", "task_type", "status", "log_path",
            *optional, "pr_number")
    for row in rows:
        job = dict(zip(keys, row))
        jobs[job["worktree_path"]] = job
    return jobs


def _pr_view(repo_root, number):
    try:
        res = subprocess.run(
            ["synlynk", "gh", "--role", "qa", "--", "pr", "view", str(number),
             "--json", "state,headRefOid,headRefName"],
            cwd=repo_root, capture_output=True, text=True, timeout=20,
        )
        if res.returncode == 0:
            return json.loads(res.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {}


def _merged_pr_covers_head(repo_root, path, job, branch, head):
    target = job.get("gh_write_target") or job.get("cross_branch_pr") or ""
    number = job.get("pr_number")
    if target.startswith("pr:") and target[3:].isdecimal():
        number = int(target[3:])
    if not number:
        return False
    pr = _pr_view(repo_root, number)
    final_head = pr.get("headRefOid")
    return (
        pr.get("state") == "MERGED"
        and pr.get("headRefName") == branch
        and bool(final_head)
        and _git(path, "merge-base", "--is-ancestor", head, final_head).returncode == 0
    )


def _push_ref_covers_head(path, branch, head, apply):
    ref = f"refs/remotes/origin/{branch}"
    if apply:
        fetch = _git(path, "fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{branch}:{ref}")
        if fetch.returncode:
            return False
    return _git(path, "merge-base", "--is-ancestor", head, ref).returncode == 0


def _safety_reason(path, job, branch):
    status = job.get("status")
    canonical = STATUS_ALIASES.get(status, status)
    terminal = canonical in TERMINAL_STATUSES or (status != "unknown" and status in TERMINAL_JOB_STATUSES)
    if not terminal or job.get("process_state") in {
        "running", "stop_requested", "cleanup_unverified",
    }:
        return "job not safely terminal"
    if branch != job.get("worktree_branch") or not branch:
        return "worktree branch changed"
    if _is_protected_entry(WorktreeEntry(path=path, branch=branch)):
        return "protected"
    status = _git(path, "--no-optional-locks", "status", "--short", "--untracked-files=all")
    if status.returncode or status.stdout.strip():
        return "dirty or unavailable"
    return None


def _preserve_job_log(conn, job, workspace_root):
    from synlynk.daemon import _daemon_state_path

    log = job.get("log_path")
    if not log:
        return
    try:
        log_mode = os.stat(log).st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISREG(log_mode):
        raise OSError(f"job log is not a regular file: {log}")
    central = _daemon_state_path("logs", os.path.basename(log), workspace_root=workspace_root)
    if os.path.realpath(log) != os.path.realpath(central):
        os.makedirs(os.path.dirname(central), exist_ok=True)
        shutil.copy2(log, central)
        if os.path.isfile(log + ".exit"):
            shutil.copy2(log + ".exit", central + ".exit")
    conn.execute("UPDATE daemon_jobs SET log_path=? WHERE job_id=?", (central, job["id"]))


def _remove(repo_root, workspace_root, path, job, branch, head):
    with closing(_get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _load_jobs(conn, path).get(path)
        current_branch = _git(path, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip()
        if (
            current != job or current_branch != branch
            or _safety_reason(path, current, branch)
            or _git(path, "rev-parse", "HEAD").stdout.strip() != head
        ):
            return "changed before removal"
        try:
            _preserve_job_log(conn, current, workspace_root)
        except (OSError, sqlite3.Error):
            return "log not preserved"
        removed = _git(repo_root, "worktree", "remove", path)
        if removed.returncode:
            conn.rollback()
            return f"remove failed: {removed.stderr.strip()}"
    return None


def prune_safe_worktrees(repo_root, *, apply, jobs):
    """Return the candidates, removed paths, and reasons other paths were kept."""
    out = {"candidates": [], "removed": [], "kept": {}}
    if not jobs:
        return out
    listing = _git(repo_root, "worktree", "list", "--porcelain")
    if listing.returncode:
        raise RuntimeError(listing.stderr.strip())
    primary, *linked = _parse_worktree_porcelain(listing.stdout)
    branches = {os.path.realpath(entry["path"]): entry["branch"] for entry in linked}
    callers = {os.path.realpath(repo_root), os.path.realpath(os.getcwd())}
    for path, job in jobs.items():
        real_path = os.path.realpath(path)
        if any(caller == real_path or _is_subpath(caller, real_path) for caller in callers):
            out["kept"][path] = "caller checkout"
            continue
        branch = branches.get(real_path)
        try:
            reason = _safety_reason(path, job, branch)
            if reason:
                out["kept"][path] = reason
                continue
            head = _git(path, "rev-parse", "HEAD").stdout.strip()
            task_type = job.get("task_type")
            if task_type == "review":
                base = job.get("base_sha")
                safe = bool(head and base) and head == _git(
                    path, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}",
                ).stdout.strip()
            elif task_type in ("implement", "fix"):
                safe = bool(head) and (
                    _merged_pr_covers_head(repo_root, path, job, branch, head)
                    or _push_ref_covers_head(path, branch, head, apply)
                )
            else:
                safe = False
            if not safe:
                out["kept"][path] = "no safe removal rule matched"
                continue
            out["candidates"].append(path)
            if apply:
                reason = _remove(repo_root, primary["path"], path, job, branch, head)
                if reason:
                    out["kept"][path] = reason
                else:
                    out["removed"].append(path)
        except (OSError, subprocess.TimeoutExpired) as exc:
            out["kept"][path] = str(exc)
    return out
