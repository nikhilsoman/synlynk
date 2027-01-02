"""Evidence collection and deterministic classification for story reconciliation.

Reconciles in-progress stories against linked daemon jobs, local/remote git
branch state, active task claims/attempts, and GitHub pull request evidence.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from uuid import uuid4

from synlynk import db as db_mod
from synlynk import jobs as jobs_mod
from synlynk.gh_verify import _parse_iso8601

CLASS_DELIVERED = "delivered"
CLASS_LIVE = "live"
CLASS_FAILED_OR_STRANDED = "failed_or_stranded"
CLASS_UNKNOWN = "unknown"

PROPOSED_STATUS_BY_CLASS = {
    CLASS_DELIVERED: "done",
    CLASS_LIVE: None,
    CLASS_FAILED_OR_STRANDED: "ready",
    CLASS_UNKNOWN: None,
}

_PR_LIST_LIMIT = 50
_PR_FIELDS = (
    "number,state,title,body,url,headRefName,headRefOid,"
    "headRepository,headRepositoryOwner,isCrossRepository,"
    "baseRefName,mergedAt,closingIssuesReferences,files"
)
_PROTECTED_BRANCHES = frozenset({"main", "master", "develop", "staging", "head"})
_LIVE_JOB_STATUSES = frozenset({"running", "queued", "pending_verification", "verifying"})
_LIVE_ATTEMPT_STATUSES = frozenset({"active", "launching", "running", "parked", "yielding", "revoking"})
_ABANDONED_ATTEMPT_STATUSES = frozenset({"abandoned", "expired", "failed"})
_NWO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_PR_URL_RE = re.compile(r"https?://github\.com/([^/]+/[^/]+)/pull/(\d+)")
_STORY_ID_RE = re.compile(r"\b(story-[A-Za-z0-9_-]+)\b")
_CLOSING_ISSUE_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)\b",
    re.IGNORECASE,
)
_UNCHECKED_BOX_RE = re.compile(r"^\s*[-*]\s*\[\s\]\s*(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class JobEvidence:
    """Evidence collected for a single daemon job linked to a story."""

    job_id: str
    status: str
    worktree_branch: Optional[str] = None
    worktree_path: Optional[str] = None
    base_sha: Optional[str] = None
    head_sha: Optional[str] = None
    pid: Optional[int] = None
    pid_alive: Optional[bool] = None
    purpose: Optional[str] = None
    exit_code: Optional[int] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    gh_write_target: Optional[str] = None
    cross_branch_pr: Optional[str] = None
    lineage_root: Optional[str] = None
    superseded_by: Optional[str] = None
    is_live: bool = False
    is_terminal_failure_or_abandoned: bool = False
    is_terminal_success: bool = False
    scope_violation: bool = False


@dataclass(frozen=True)
class BranchObservation:
    """Local and remote git observations for an attributable branch."""

    branch: str
    attributable: bool = True
    reused_by_stories: tuple[str, ...] = ()
    local_exists: Optional[bool] = None
    local_head_sha: Optional[str] = None
    commits_ahead: Optional[int] = None
    dirty: Optional[bool] = None
    head_merged_into_base: Optional[bool] = None
    remote_exists: Optional[bool] = None
    remote_head_sha: Optional[str] = None
    remote_commits_ahead: Optional[int] = None
    recoverable_work: Optional[bool] = None
    history_missing: bool = False
    error: Optional[str] = None


@dataclass(frozen=True)
class ClaimEvidence:
    """Claim/lease state from task_leases or attempts."""

    claim_id: str
    source: str
    status: str
    leased_by: Optional[str] = None
    harness: Optional[str] = None
    pid: Optional[int] = None
    pid_alive: Optional[bool] = None
    expires_at: Optional[str] = None
    is_live: bool = False
    is_abandoned: bool = False


@dataclass(frozen=True)
class PullRequestEvidence:
    """Normalized GitHub pull request evidence and scope evaluation."""

    number: int
    identifier: str
    state: str
    head_ref: str
    head_sha: Optional[str] = None
    target_repo: Optional[str] = None
    source_repo: Optional[str] = None
    is_cross_repository: bool = False
    title: str = ""
    body: str = ""
    url: Optional[str] = None
    merged_at: Optional[str] = None
    closing_issues: tuple[int, ...] = ()
    matches_target_repo: bool = False
    matches_source_repo: bool = False
    matches_attributable_branch: bool = False
    scope_status: str = "unverified"
    covered_criteria: tuple[str, ...] = ()
    missing_criteria: tuple[str, ...] = ()
    unchecked_items: tuple[str, ...] = ()
    conflict_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class StoryEvidence:
    """Aggregated evidence snapshot for one story."""

    story_id: str
    story_exists: bool = True
    story_status: Optional[str] = None
    readiness: Optional[str] = None
    title: str = ""
    gh_issue: Optional[str] = None
    repo_id: Optional[str] = None
    target_repo: Optional[str] = None
    superseded_by: Optional[str] = None
    approved_criteria: tuple[str, ...] = ()
    criteria_conflict: bool = False
    jobs: tuple[JobEvidence, ...] = ()
    branches: tuple[BranchObservation, ...] = ()
    claims: tuple[ClaimEvidence, ...] = ()
    pull_requests: tuple[PullRequestEvidence, ...] = ()
    lookup_errors: tuple[str, ...] = ()
    github_lookup_failed: bool = False
    github_truncated: bool = False
    branch_history_missing: bool = False
    ambiguous_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class StoryDecision:
    """Deterministic classification result for a reconciled story."""

    story_id: str
    classification: str
    reason_code: str
    proposed_status: Optional[str]
    needs_human_review: bool = False
    review_reasons: tuple[str, ...] = ()
    ambiguous: bool = False
    job_ids: tuple[str, ...] = ()
    branch_refs: tuple[str, ...] = ()
    pr_numbers: tuple[int, ...] = ()
    pr_identifiers: tuple[str, ...] = ()


def _default_gh_runner(
    args: list[str],
    *,
    cwd: Optional[str] = None,
    timeout: int = 15,
) -> subprocess.CompletedProcess:
    """Invoke `gh` using the TPM role App token when configured."""
    from synlynk.gh_role import run_gh_as_role

    return run_gh_as_role(
        "tpm",
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=cwd,
    )


_gh_runner: Callable[..., subprocess.CompletedProcess] = _default_gh_runner


def _table_columns(conn, table: str) -> set[str]:
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    except Exception:
        return set()
    return {row[1] for row in rows}


def _parse_json_list(raw: Any) -> list[str]:
    if isinstance(raw, (list, tuple)):
        items = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if not isinstance(parsed, list):
            return []
        items = parsed
    else:
        return []
    result: list[str] = []
    for item in items:
        text = str(item).strip()
        if text:
            result.append(text)
    return result


def _parse_issue_number(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value > 0 else None
    text = str(value).strip()
    if not text:
        return None
    match = re.search(r"(\d+)$", text)
    if match:
        return int(match.group(1))
    return None


def _parse_repo_from_remote_url(url: str) -> Optional[str]:
    cleaned = url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if "github.com/" in cleaned:
        slug = cleaned.split("github.com/", 1)[1]
    elif "github.com:" in cleaned:
        slug = cleaned.split("github.com:", 1)[1]
    else:
        return None
    parts = slug.split("/")
    if len(parts) >= 2 and parts[0] and parts[1]:
        return f"{parts[0]}/{parts[1]}".lower()
    return None


def _resolve_target_repo(story: dict[str, Any], repo_root: str) -> Optional[str]:
    """Resolve the target owner/repo slug for a story, normalized lowercase."""
    repo_id = story.get("repo_id")
    if repo_id:
        try:
            from synlynk.board import _repo_names
            from synlynk.product_store import identity_slug_from_config

            slug = identity_slug_from_config(repo_root)
            mapped = _repo_names(slug).get(str(repo_id))
            if mapped and _NWO_RE.fullmatch(mapped):
                return mapped.lower()
        except Exception:
            pass
        if _NWO_RE.fullmatch(str(repo_id)):
            return str(repo_id).lower()

    config_path = os.path.join(repo_root, ".synlynk", "config.json")
    if os.path.isfile(config_path):
        try:
            with open(config_path, encoding="utf-8") as stream:
                cfg = json.load(stream)
            if isinstance(cfg, dict):
                for key in ("github_repo", "repo", "repo_id"):
                    val = cfg.get(key)
                    if isinstance(val, str) and _NWO_RE.fullmatch(val.strip()):
                        return val.strip().lower()
        except (OSError, ValueError):
            pass

    if not repo_id:
        try:
            res = subprocess.run(
                ["git", "-C", repo_root, "remote", "get-url", "origin"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if res.returncode == 0 and res.stdout:
                parsed = _parse_repo_from_remote_url(res.stdout)
                if parsed:
                    return parsed
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def _read_story_record(conn, story_id: str) -> Optional[dict[str, Any]]:
    cols = _table_columns(conn, "stories")
    if not cols or "story_id" not in cols:
        return None
    wanted = [
        col for col in (
            "story_id", "title", "status", "readiness", "gh_issue",
            "goal_id", "repo_id", "source_type", "source_ref",
            "fingerprint", "summary", "acceptance_criteria", "superseded_by",
        )
        if col in cols
    ]
    row = conn.execute(
        f"SELECT {', '.join(wanted)} FROM stories WHERE story_id = ?",
        (story_id,),
    ).fetchone()
    if row is None:
        return None
    record = dict(zip(wanted, row))
    record.setdefault("status", "open")
    record.setdefault("readiness", "draft")
    record.setdefault("title", "")
    return record


def _collect_approved_criteria(
    conn,
    story: dict[str, Any],
) -> tuple[tuple[str, ...], bool]:
    """Collect linked acceptance criteria and detect source conflicts."""
    story_id = story["story_id"]
    sources: list[set[str]] = []

    story_criteria = _parse_json_list(story.get("acceptance_criteria"))
    if story_criteria:
        sources.append(set(story_criteria))

    backlog_cols = _table_columns(conn, "backlog_items")
    if backlog_cols and "acceptance_criteria" in backlog_cols:
        clauses = ["story_id = ?"]
        params: list[Any] = [story_id]
        fp = story.get("fingerprint")
        if fp and "fingerprint" in backlog_cols:
            clauses.append("(story_id IS NULL AND fingerprint = ?)")
            params.append(fp)
        issue_num = _parse_issue_number(story.get("gh_issue"))
        if issue_num is not None and "issue_number" in backlog_cols:
            clauses.append("(story_id IS NULL AND issue_number = ?)")
            params.append(issue_num)
        rows = conn.execute(
            f"SELECT acceptance_criteria FROM backlog_items WHERE {' OR '.join(clauses)} ORDER BY id ASC",
            params,
        ).fetchall()
        for (raw_crit,) in rows:
            parsed = _parse_json_list(raw_crit)
            if parsed:
                sources.append(set(parsed))

    if not sources:
        return (), False

    normalized_sets = [
        {_normalize_text(item) for item in src if _normalize_text(item)}
        for src in sources
    ]
    conflict = False
    if len(normalized_sets) > 1:
        first = normalized_sets[0]
        for other in normalized_sets[1:]:
            if other != first:
                conflict = True
                break

    merged = sorted({item for src in sources for item in src})
    return tuple(merged), conflict


def _classify_job_row(row: dict[str, Any], pid_alive_fn: Callable[[int], bool]) -> JobEvidence:
    status = str(row.get("status") or "unknown").strip()
    pid = row.get("pid")
    pid_alive: Optional[bool] = None
    if pid is not None:
        try:
            pid = int(pid)
            pid_alive = bool(pid_alive_fn(pid))
        except (TypeError, ValueError):
            pid = None

    scope_violation = status in {
        jobs_mod.STATUS_SCOPE_VIOLATION,
        jobs_mod.STATUS_SCOPE_REVIEW_REQUIRED,
    }
    status_lower = status.lower()

    is_live = False
    is_terminal_success = False
    is_terminal_failure_or_abandoned = False

    if status_lower == jobs_mod.STATUS_RUNNING:
        if pid is None or pid_alive is True:
            is_live = True
        else:
            is_terminal_failure_or_abandoned = True
    elif status_lower in _LIVE_JOB_STATUSES:
        is_live = True
    elif status_lower in {"completed", "done", jobs_mod.STATUS_ALREADY_DONE} or jobs_mod.is_successful_status(status_lower):
        is_terminal_success = True
    elif (
        status_lower in jobs_mod.FAILURE_LOOKING_JOB_STATUSES
        or status_lower in {"abandoned", "expired", "timed_out"}
        or jobs_mod.is_noop_status(status_lower)
        or (jobs_mod.is_terminal_status(status) and not scope_violation)
    ):
        is_terminal_failure_or_abandoned = True

    return JobEvidence(
        job_id=str(row["job_id"]),
        status=status,
        worktree_branch=(row.get("worktree_branch") or "").strip() or None,
        worktree_path=(row.get("worktree_path") or "").strip() or None,
        base_sha=(row.get("base_sha") or "").strip() or None,
        head_sha=None,
        pid=pid,
        pid_alive=pid_alive,
        purpose=row.get("purpose"),
        exit_code=row.get("exit_code"),
        started_at=row.get("started_at"),
        completed_at=row.get("completed_at"),
        gh_write_target=row.get("gh_write_target"),
        cross_branch_pr=row.get("cross_branch_pr"),
        lineage_root=row.get("lineage_root"),
        superseded_by=row.get("superseded_by"),
        is_live=is_live,
        is_terminal_failure_or_abandoned=is_terminal_failure_or_abandoned,
        is_terminal_success=is_terminal_success,
        scope_violation=scope_violation,
    )


def _collect_jobs(conn, story_id: str, pid_alive_fn: Callable[[int], bool]) -> tuple[JobEvidence, ...]:
    cols = _table_columns(conn, "daemon_jobs")
    if not cols or "job_id" not in cols or "story_id" not in cols:
        return ()
    wanted = [
        col for col in (
            "job_id", "status", "worktree_branch", "worktree_path", "base_sha",
            "pid", "purpose", "exit_code", "started_at", "completed_at",
            "gh_write_target", "cross_branch_pr", "lineage_root", "superseded_by",
        )
        if col in cols
    ]
    rows = conn.execute(
        f"SELECT {', '.join(wanted)} FROM daemon_jobs WHERE story_id = ? ORDER BY job_id ASC",
        (story_id,),
    ).fetchall()
    evidences = [_classify_job_row(dict(zip(wanted, r)), pid_alive_fn) for r in rows]
    return tuple(sorted(evidences, key=lambda j: j.job_id))


def _branch_reused_by_other_stories(conn, branch: str, story_id: str) -> tuple[str, ...]:
    others: set[str] = set()
    dj_cols = _table_columns(conn, "daemon_jobs")
    if {"worktree_branch", "story_id"}.issubset(dj_cols):
        rows = conn.execute(
            "SELECT DISTINCT story_id FROM daemon_jobs "
            "WHERE worktree_branch = ? AND story_id IS NOT NULL AND story_id != ''",
            (branch,),
        ).fetchall()
        for (sid,) in rows:
            if sid != story_id:
                others.add(str(sid))

    attempt_cols = _table_columns(conn, "attempts")
    alias_cols = _table_columns(conn, "work_item_aliases")
    if {"branch", "work_item_id"}.issubset(attempt_cols) and {"work_item_id", "alias", "kind"}.issubset(alias_cols):
        rows = conn.execute(
            "SELECT DISTINCT w.alias FROM attempts a "
            "JOIN work_item_aliases w ON w.work_item_id = a.work_item_id "
            "WHERE a.branch = ? AND w.kind = 'story'",
            (branch,),
        ).fetchall()
        for (sid,) in rows:
            if sid and sid != story_id:
                others.add(str(sid))

    if others:
        others.add(story_id)
    return tuple(sorted(others))


def _git_stdout(repo_path: str, *args: str) -> tuple[int, str]:
    res = subprocess.run(
        ["git", "-C", repo_path, *args],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return res.returncode, (res.stdout or "").strip()


def _resolve_git_base_commit(
    repo_path: str,
    recorded_base_sha: Optional[str],
) -> tuple[Optional[str], bool]:
    """Return (base_commit, recorded_base_missing)."""
    if recorded_base_sha:
        rc, out = _git_stdout(repo_path, "rev-parse", "--verify", f"{recorded_base_sha}^{{commit}}")
        if rc == 0 and out:
            return out, False
        return None, True

    for candidate in (
        "refs/remotes/origin/main",
        "refs/heads/main",
        "refs/remotes/origin/master",
        "refs/heads/master",
    ):
        rc, out = _git_stdout(repo_path, "rev-parse", "--verify", candidate)
        if rc == 0 and out:
            return out, False
    return None, False


def _observe_branch(
    conn,
    story_id: str,
    branch: str,
    branch_jobs: list[JobEvidence],
    repo_root: str,
) -> BranchObservation:
    """Observe local and remote branch refs and worktree state offline."""
    reused_by = _branch_reused_by_other_stories(conn, branch, story_id)
    attributable = (branch.lower() not in _PROTECTED_BRANCHES) and not reused_by

    dirty: Optional[bool] = None
    worktree_commits_ahead: Optional[int] = None
    base_sha = next((j.base_sha for j in branch_jobs if j.base_sha), None)

    for job in branch_jobs:
        wt_path = job.worktree_path or jobs_mod._daemon_job_worktree_path(job.job_id, None)
        if wt_path and os.path.isdir(wt_path):
            state = jobs_mod._inspect_worktree_git_state(
                wt_path,
                branch,
                job.started_at,
                None,
                job.base_sha,
            )
            if state is not None:
                dirty = bool(dirty) or bool(state.get("dirty"))
                ahead_val = state.get("commits_ahead")
                if isinstance(ahead_val, int):
                    worktree_commits_ahead = max(worktree_commits_ahead or 0, ahead_val)

    try:
        rc_git, in_tree = _git_stdout(repo_root, "rev-parse", "--is-inside-work-tree")
    except (OSError, subprocess.SubprocessError) as exc:
        return BranchObservation(
            branch=branch,
            attributable=attributable,
            reused_by_stories=reused_by,
            dirty=dirty,
            commits_ahead=worktree_commits_ahead,
            recoverable_work=True if dirty or (worktree_commits_ahead or 0) > 0 else None,
            history_missing=True,
            error=f"git_error:{type(exc).__name__}",
        )

    if rc_git != 0 or in_tree != "true":
        return BranchObservation(
            branch=branch,
            attributable=attributable,
            reused_by_stories=reused_by,
            dirty=dirty,
            commits_ahead=worktree_commits_ahead,
            recoverable_work=True if dirty or (worktree_commits_ahead or 0) > 0 else None,
            history_missing=False,
            error="git_repo_unavailable",
        )

    rc_local, local_sha = _git_stdout(repo_root, "rev-parse", "--verify", f"refs/heads/{branch}")
    local_exists = rc_local == 0 and bool(local_sha)
    local_head_sha = local_sha if local_exists else None

    remote_ref = f"refs/heads/{branch}"
    try:
        rc_remote, remote_out = _git_stdout(
            repo_root, "ls-remote", "--exit-code", "--refs", "origin", remote_ref,
        )
    except (OSError, subprocess.TimeoutExpired):
        rc_remote, remote_out = -1, ""
    remote_sha, _, observed_ref = remote_out.partition("\t")
    remote_head_sha = remote_sha if rc_remote == 0 and observed_ref == remote_ref and remote_sha else None
    remote_exists = True if remote_head_sha else False if rc_remote == 2 else None
    remote_error = "remote_branch_unavailable" if remote_exists is None else None

    if not local_exists and remote_exists is not True:
        has_work = bool(dirty) or (worktree_commits_ahead or 0) > 0
        return BranchObservation(
            branch=branch,
            attributable=attributable,
            reused_by_stories=reused_by,
            local_exists=False,
            dirty=bool(dirty),
            commits_ahead=worktree_commits_ahead if worktree_commits_ahead is not None else 0,
            remote_exists=remote_exists,
            remote_commits_ahead=0 if remote_exists is False else None,
            recoverable_work=has_work if has_work or remote_exists is False else None,
            history_missing=False,
            error=remote_error,
        )

    base_commit, recorded_base_missing = _resolve_git_base_commit(repo_root, base_sha)
    if base_commit is None:
        return BranchObservation(
            branch=branch,
            attributable=attributable,
            reused_by_stories=reused_by,
            local_exists=local_exists,
            local_head_sha=local_head_sha,
            dirty=dirty,
            remote_exists=remote_exists,
            remote_head_sha=remote_head_sha,
            recoverable_work=None,
            history_missing=True,
            error=remote_error or ("missing_base_history" if recorded_base_missing else "missing_base_ref"),
        )

    commits_ahead = worktree_commits_ahead
    head_merged_into_base: Optional[bool] = None
    history_missing = False
    error = remote_error

    if local_exists and local_head_sha:
        rc_cnt, cnt_out = _git_stdout(repo_root, "rev-list", "--count", f"{base_commit}..{local_head_sha}")
        if rc_cnt == 0 and cnt_out.isdigit():
            ahead_local = int(cnt_out)
            commits_ahead = max(commits_ahead or 0, ahead_local)
            head_merged_into_base = jobs_mod._git_is_ancestor(repo_root, local_head_sha, base_commit)
        else:
            history_missing = True
            error = error or "rev_list_failed"

    remote_commits_ahead: Optional[int] = None
    if remote_exists and remote_head_sha:
        rc_rcnt, rcnt_out = _git_stdout(repo_root, "rev-list", "--count", f"{base_commit}..{remote_head_sha}")
        if rc_rcnt == 0 and rcnt_out.isdigit():
            remote_commits_ahead = int(rcnt_out)
        else:
            history_missing = True
            error = error or "remote_rev_list_failed"

    if history_missing:
        recoverable_work: Optional[bool] = None
    else:
        recoverable_work = bool(
            dirty
            or (commits_ahead or 0) > 0
            or (remote_commits_ahead or 0) > 0
        )
        if not recoverable_work and remote_exists is None:
            recoverable_work = None

    return BranchObservation(
        branch=branch,
        attributable=attributable,
        reused_by_stories=reused_by,
        local_exists=local_exists,
        local_head_sha=local_head_sha,
        commits_ahead=commits_ahead if commits_ahead is not None else 0,
        dirty=bool(dirty),
        head_merged_into_base=head_merged_into_base,
        remote_exists=remote_exists,
        remote_head_sha=remote_head_sha,
        remote_commits_ahead=0 if remote_exists is False else remote_commits_ahead,
        recoverable_work=recoverable_work,
        history_missing=history_missing,
        error=error,
    )


def _collect_claims(
    conn,
    story_id: str,
    now_utc: datetime,
    pid_alive_fn: Callable[[int], bool],
) -> tuple[ClaimEvidence, ...]:
    claims: list[ClaimEvidence] = []

    lease_cols = _table_columns(conn, "task_leases")
    if {"lease_id", "story_id", "status"}.issubset(lease_cols):
        wanted = [
            col for col in ("lease_id", "leased_by", "harness", "pid", "expires_at", "status")
            if col in lease_cols
        ]
        rows = conn.execute(
            f"SELECT {', '.join(wanted)} FROM task_leases WHERE story_id = ? ORDER BY lease_id ASC",
            (story_id,),
        ).fetchall()
        for r in rows:
            item = dict(zip(wanted, r))
            status = str(item.get("status") or "").strip().lower()
            expires_at = item.get("expires_at")
            expires_dt = _parse_iso8601(expires_at, naive_as="utc") if expires_at else None
            expired = expires_dt is not None and expires_dt <= now_utc
            pid = item.get("pid")
            pid_alive = bool(pid_alive_fn(int(pid))) if pid is not None else None
            is_live = status == "active" and not expired
            is_abandoned = (status in {"expired", "released", "abandoned"}) or (status == "active" and expired)
            claims.append(
                ClaimEvidence(
                    claim_id=str(item["lease_id"]),
                    source="task_lease",
                    status=status,
                    leased_by=item.get("leased_by"),
                    harness=item.get("harness"),
                    pid=int(pid) if pid is not None else None,
                    pid_alive=pid_alive,
                    expires_at=expires_at,
                    is_live=is_live,
                    is_abandoned=is_abandoned,
                )
            )

    attempt_cols = _table_columns(conn, "attempts")
    alias_cols = _table_columns(conn, "work_item_aliases")
    if {"attempt_id", "work_item_id", "status"}.issubset(attempt_cols) and {"work_item_id", "alias", "kind"}.issubset(alias_cols):
        rows = conn.execute(
            "SELECT DISTINCT a.attempt_id, a.status, a.owner_session, a.harness, a.pid, a.expires_at "
            "FROM attempts a "
            "JOIN work_item_aliases w ON w.work_item_id = a.work_item_id "
            "WHERE w.kind = 'story' AND w.alias = ? "
            "ORDER BY a.attempt_id ASC",
            (story_id,),
        ).fetchall()
        seen_ids = {c.claim_id for c in claims}
        for attempt_id, raw_status, owner_session, harness, pid, expires_at in rows:
            if attempt_id in seen_ids:
                continue
            status = str(raw_status or "").strip().lower()
            expires_dt = _parse_iso8601(expires_at, naive_as="utc") if expires_at else None
            expired = expires_dt is not None and expires_dt <= now_utc
            pid_alive = bool(pid_alive_fn(int(pid))) if pid is not None else None
            is_live = status in _LIVE_ATTEMPT_STATUSES and not expired
            is_abandoned = status in _ABANDONED_ATTEMPT_STATUSES or (status in _LIVE_ATTEMPT_STATUSES and expired)
            claims.append(
                ClaimEvidence(
                    claim_id=str(attempt_id),
                    source="attempt",
                    status=status,
                    leased_by=owner_session,
                    harness=harness,
                    pid=int(pid) if pid is not None else None,
                    pid_alive=pid_alive,
                    expires_at=expires_at,
                    is_live=is_live,
                    is_abandoned=is_abandoned,
                )
            )

    return tuple(sorted(claims, key=lambda c: (c.claim_id, c.source)))


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[`*]+", "", (text or "").strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip(" .,:;")


def _extract_pr_target_repo(raw_pr: dict[str, Any], default_repo: Optional[str]) -> Optional[str]:
    base_repo = raw_pr.get("baseRepository")
    if isinstance(base_repo, dict) and base_repo.get("nameWithOwner"):
        return str(base_repo["nameWithOwner"]).strip().lower()
    if isinstance(raw_pr.get("target_repo"), str) and raw_pr["target_repo"].strip():
        return raw_pr["target_repo"].strip().lower()
    url = raw_pr.get("url") or ""
    match = _PR_URL_RE.search(url)
    if match:
        return match.group(1).lower()
    return default_repo


def _extract_pr_source_repo(raw_pr: dict[str, Any]) -> Optional[str]:
    if isinstance(raw_pr.get("source_repo"), str) and raw_pr["source_repo"].strip():
        return raw_pr["source_repo"].strip().lower()
    head_repo = raw_pr.get("headRepository")
    if isinstance(head_repo, dict):
        if head_repo.get("nameWithOwner"):
            return str(head_repo["nameWithOwner"]).strip().lower()
        name = head_repo.get("name")
        owner = (raw_pr.get("headRepositoryOwner") or {}).get("login")
        if owner and name:
            return f"{owner}/{name}".lower()
    return None


def _extract_closing_issues(raw_pr: dict[str, Any], body: str) -> tuple[int, ...]:
    nums: set[int] = set()
    for ref in raw_pr.get("closingIssuesReferences") or ():
        if isinstance(ref, dict) and ref.get("number") is not None:
            try:
                nums.add(int(ref["number"]))
            except (TypeError, ValueError):
                pass
        elif isinstance(ref, int):
            nums.add(ref)
    for match in _CLOSING_ISSUE_RE.findall(body or ""):
        nums.add(int(match))
    return tuple(sorted(nums))


def _evaluate_pr_scope(
    conn,
    raw_pr: dict[str, Any],
    story: dict[str, Any],
    approved_criteria: tuple[str, ...],
    closing_issues: tuple[int, ...],
) -> tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Evaluate PR scope coverage against approved story acceptance criteria."""
    title = str(raw_pr.get("title") or "")
    body = str(raw_pr.get("body") or "")
    story_id = story["story_id"]
    story_issue = _parse_issue_number(story.get("gh_issue"))

    conflicts: list[str] = []
    if raw_pr.get("scope_status") == "conflict":
        conflicts.append("explicit_scope_conflict")

    mentioned_stories = set(_STORY_ID_RE.findall(f"{title}\n{body}"))
    for other_sid in sorted(mentioned_stories):
        if other_sid != story_id:
            conflicts.append(f"mentions_other_story:{other_sid}")

    if closing_issues and story_issue is not None and story_issue not in closing_issues:
        conflicts.append(f"closes_different_issue:{closing_issues[0]}")

    if closing_issues:
        story_cols = _table_columns(conn, "stories")
        if "gh_issue" in story_cols:
            for issue_num in closing_issues:
                if story_issue is not None and issue_num == story_issue:
                    continue
                other_rows = conn.execute(
                    "SELECT story_id FROM stories WHERE gh_issue IN (?, ?) AND story_id != ?",
                    (str(issue_num), f"#{issue_num}", story_id),
                ).fetchall()
                for (other_sid,) in other_rows:
                    conflicts.append(f"closes_other_story_issue:{other_sid}")

    unchecked_items = tuple(sorted({_normalize_text(m) for m in _UNCHECKED_BOX_RE.findall(body) if m.strip()}))
    structured_covered = set(raw_pr.get("covered_criteria") or ())
    changed_paths = {
        entry["path"]
        for entry in (raw_pr.get("files") or ())
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    }

    covered: list[str] = []
    missing: list[str] = []
    for criterion in approved_criteria:
        norm_c = _normalize_text(criterion)
        if not norm_c:
            continue
        criterion_paths = set(re.findall(r"`([^`]+)`", criterion))
        matched = (
            criterion in structured_covered
            or criterion in changed_paths
            or (criterion_paths and criterion_paths <= changed_paths)
        )
        if matched:
            covered.append(criterion)
        else:
            missing.append(criterion)

    if conflicts:
        scope_status = "conflict"
    elif raw_pr.get("scope_status") == "partial" or raw_pr.get("partial_scope"):
        scope_status = "partial"
    elif not approved_criteria:
        scope_status = "unverified"
    elif unchecked_items or (0 < len(covered) < len(approved_criteria)):
        scope_status = "partial"
    elif not covered:
        scope_status = "unverified"
    else:
        scope_status = "complete"

    return (
        scope_status,
        tuple(sorted(covered)),
        tuple(sorted(missing)),
        unchecked_items,
        tuple(sorted(set(conflicts))),
    )


def _parse_pr_list_response(raw_stdout: str) -> tuple[Optional[list[dict[str, Any]]], bool]:
    try:
        payload = json.loads(raw_stdout or "[]")
    except (TypeError, ValueError):
        return None, False
    truncated = False
    if isinstance(payload, dict):
        truncated = bool(payload.get("truncated") or payload.get("incomplete_results"))
        rows = payload.get("items") or payload.get("pulls") or payload.get("nodes")
        if not isinstance(rows, list):
            return None, truncated
        return rows, truncated
    if not isinstance(payload, list):
        return None, False
    if len(payload) >= _PR_LIST_LIMIT:
        truncated = True
    return payload, truncated


def _collect_pull_requests(
    conn,
    story: dict[str, Any],
    jobs: tuple[JobEvidence, ...],
    branches: tuple[BranchObservation, ...],
    target_repo: Optional[str],
    approved_criteria: tuple[str, ...],
    repo_root: str,
) -> tuple[tuple[PullRequestEvidence, ...], bool, bool, tuple[str, ...]]:
    """Query all-state PRs for attributable heads and PR hints."""
    attributable_branches = {b.branch for b in branches if b.attributable}
    query_branches = sorted({b.branch for b in branches if b.branch})
    pr_hints: set[int] = set()
    for job in jobs:
        for raw_ref in (job.gh_write_target, job.cross_branch_pr):
            if not raw_ref:
                continue
            text = str(raw_ref).strip()
            if text.startswith("pr:") and text[3:].isdigit():
                pr_hints.add(int(text[3:]))
            elif text.isdigit():
                pr_hints.add(int(text))

    if not target_repo and (query_branches or pr_hints):
        return (), True, False, ("target_repo_unknown",)

    raw_prs_by_key: dict[tuple[Optional[str], int], dict[str, Any]] = {}
    lookup_failed = False
    truncated = False
    errors: list[str] = []

    for branch in query_branches:
        args = [
            "pr", "list", "--repo", target_repo, "--state", "all",
            "--head", branch, "--limit", str(_PR_LIST_LIMIT), "--json", _PR_FIELDS,
        ]
        try:
            res = _gh_runner(args, cwd=repo_root, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            lookup_failed = True
            errors.append(f"gh_pr_list_error:{branch}:{type(exc).__name__}")
            continue
        if res.returncode != 0:
            lookup_failed = True
            errors.append(f"gh_pr_list_failed:{branch}")
            continue
        rows, is_trunc = _parse_pr_list_response(res.stdout)
        if rows is None:
            lookup_failed = True
            errors.append(f"gh_pr_list_invalid_json:{branch}")
            continue
        if is_trunc:
            truncated = True
            errors.append(f"gh_pr_list_truncated:{branch}")
        for row in rows:
            if not isinstance(row, dict) or row.get("number") is None:
                continue
            pr_num = int(row["number"])
            pr_repo = _extract_pr_target_repo(row, target_repo)
            raw_prs_by_key[(pr_repo, pr_num)] = row

    seen_numbers = {num for (_, num) in raw_prs_by_key}
    for pr_num in sorted(pr_hints):
        if pr_num in seen_numbers:
            continue
        args = ["pr", "view", str(pr_num), "--repo", target_repo, "--json", _PR_FIELDS]
        try:
            res = _gh_runner(args, cwd=repo_root, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            lookup_failed = True
            errors.append(f"gh_pr_view_error:{pr_num}:{type(exc).__name__}")
            continue
        if res.returncode != 0:
            lookup_failed = True
            errors.append(f"gh_pr_view_failed:{pr_num}")
            continue
        try:
            row = json.loads(res.stdout or "{}")
        except (TypeError, ValueError):
            lookup_failed = True
            errors.append(f"gh_pr_view_invalid_json:{pr_num}")
            continue
        if not isinstance(row, dict) or row.get("number") is None:
            lookup_failed = True
            errors.append(f"gh_pr_view_empty:{pr_num}")
            continue
        pr_repo = _extract_pr_target_repo(row, target_repo)
        raw_prs_by_key[(pr_repo, int(row["number"]))] = row

    results: list[PullRequestEvidence] = []
    for (pr_repo, pr_num), row in sorted(raw_prs_by_key.items(), key=lambda kv: (kv[0][1], kv[0][0] or "")):
        state = str(row.get("state") or "UNKNOWN").strip().upper()
        head_ref = str(row.get("headRefName") or "").strip()
        source_repo = _extract_pr_source_repo(row)
        is_cross = bool(row.get("isCrossRepository"))
        matches_target = bool(target_repo and pr_repo == target_repo)
        matches_source = bool(target_repo and source_repo == target_repo and not is_cross)
        matches_branch = bool(head_ref and head_ref in attributable_branches)
        body = str(row.get("body") or "")
        closing_issues = _extract_closing_issues(row, body)
        scope_status, covered, missing, unchecked, conflicts = _evaluate_pr_scope(
            conn, row, story, approved_criteria, closing_issues
        )
        identifier = f"{pr_repo}#{pr_num}" if pr_repo else f"#{pr_num}"
        results.append(
            PullRequestEvidence(
                number=pr_num,
                identifier=identifier,
                state=state,
                head_ref=head_ref,
                head_sha=row.get("headRefOid"),
                target_repo=pr_repo,
                source_repo=source_repo,
                is_cross_repository=is_cross,
                title=str(row.get("title") or ""),
                body=body,
                url=row.get("url"),
                merged_at=row.get("mergedAt"),
                closing_issues=closing_issues,
                matches_target_repo=matches_target,
                matches_source_repo=matches_source,
                matches_attributable_branch=matches_branch,
                scope_status=scope_status,
                covered_criteria=covered,
                missing_criteria=missing,
                unchecked_items=unchecked,
                conflict_reasons=conflicts,
            )
        )

    return tuple(results), lookup_failed, truncated, tuple(sorted(set(errors)))


def collect_story_evidence(
    story_id: str,
    *,
    conn=None,
    repo_root: str = ".",
) -> StoryEvidence:
    """Collect job, branch, claim, scope, and PR evidence for *story_id*."""
    owns_conn = conn is None
    if owns_conn:
        conn = db_mod._get_db()
    try:
        story = _read_story_record(conn, story_id)
        if story is None:
            return StoryEvidence(
                story_id=story_id,
                story_exists=False,
                lookup_errors=("story_not_found",),
            )

        target_repo = _resolve_target_repo(story, repo_root)
        approved_criteria, criteria_conflict = _collect_approved_criteria(conn, story)
        pid_alive_fn = getattr(jobs_mod, "_pid_is_alive")
        jobs = _collect_jobs(conn, story_id, pid_alive_fn)

        jobs_by_branch: dict[str, list[JobEvidence]] = {}
        missing_branch_job = False
        for job in jobs:
            if job.worktree_branch:
                jobs_by_branch.setdefault(job.worktree_branch, []).append(job)
            else:
                missing_branch_job = True

        branches = tuple(
            _observe_branch(conn, story_id, branch, jobs_by_branch[branch], repo_root)
            for branch in sorted(jobs_by_branch)
        )

        now_utc = datetime.now(timezone.utc)
        claims = _collect_claims(conn, story_id, now_utc, pid_alive_fn)
        prs, gh_failed, gh_truncated, lookup_errors = _collect_pull_requests(
            conn, story, jobs, branches, target_repo, approved_criteria, repo_root
        )

        ambiguous_reasons: list[str] = []
        for branch_obs in branches:
            if branch_obs.reused_by_stories:
                ambiguous_reasons.append(f"reused_branch:{branch_obs.branch}")
            elif not branch_obs.attributable:
                ambiguous_reasons.append(f"unattributable_branch:{branch_obs.branch}")
        if missing_branch_job:
            ambiguous_reasons.append("job_missing_branch")
        if criteria_conflict:
            ambiguous_reasons.append("criteria_conflict")

        branch_history_missing = missing_branch_job or any(b.history_missing for b in branches)

        return StoryEvidence(
            story_id=story_id,
            story_exists=True,
            story_status=story.get("status"),
            readiness=story.get("readiness"),
            title=str(story.get("title") or ""),
            gh_issue=story.get("gh_issue"),
            repo_id=story.get("repo_id"),
            target_repo=target_repo,
            superseded_by=story.get("superseded_by"),
            approved_criteria=approved_criteria,
            criteria_conflict=criteria_conflict,
            jobs=jobs,
            branches=branches,
            claims=claims,
            pull_requests=prs,
            lookup_errors=lookup_errors,
            github_lookup_failed=gh_failed,
            github_truncated=gh_truncated,
            branch_history_missing=branch_history_missing,
            ambiguous_reasons=tuple(sorted(set(ambiguous_reasons))),
        )
    finally:
        if owns_conn and conn is not None:
            conn.close()


def _is_attributable_target_pr(pr: PullRequestEvidence) -> bool:
    return (
        pr.matches_target_repo
        and pr.matches_source_repo
        and pr.matches_attributable_branch
        and not pr.is_cross_repository
    )


def _post_merge_branch_divergence(
    merged_prs: list[PullRequestEvidence],
    branches: tuple[BranchObservation, ...],
) -> bool:
    by_branch = {b.branch: b for b in branches}
    for pr in merged_prs:
        obs = by_branch.get(pr.head_ref)
        if obs is None or not obs.recoverable_work:
            continue
        if pr.head_sha and obs.local_head_sha and obs.local_head_sha != pr.head_sha:
            return True
        if pr.head_sha and obs.remote_head_sha and obs.remote_head_sha != pr.head_sha:
            return True
    return False


def _collect_ambiguity_and_review_reasons(evidence: StoryEvidence) -> list[str]:
    reasons: set[str] = set(evidence.ambiguous_reasons)
    reasons.update(evidence.lookup_errors)
    if evidence.github_lookup_failed:
        reasons.add("github_lookup_failed")
    if evidence.github_truncated:
        reasons.add("github_lookup_truncated")
    if evidence.branch_history_missing:
        reasons.add("missing_branch_history")
    if evidence.criteria_conflict:
        reasons.add("conflicting_scope")
    if evidence.superseded_by:
        reasons.add("story_superseded")
    if any(j.scope_violation for j in evidence.jobs):
        reasons.add("scope_violation")
    for pr in evidence.pull_requests:
        if pr.state == "MERGED" and not _is_attributable_target_pr(pr):
            if not pr.matches_target_repo:
                reasons.add(f"wrong_target_repo:{pr.identifier}")
            elif pr.is_cross_repository or not pr.matches_source_repo:
                reasons.add(f"fork_owned_pr:{pr.identifier}")
            elif not pr.matches_attributable_branch:
                reasons.add(f"unrelated_or_reused_branch:{pr.identifier}")
        if _is_attributable_target_pr(pr) and pr.state == "MERGED":
            if pr.scope_status == "conflict":
                reasons.add(f"conflicting_scope:{pr.identifier}")
            elif pr.scope_status == "partial":
                reasons.add(f"partial_scope:{pr.identifier}")
            elif pr.scope_status == "unverified":
                reasons.add(f"unverified_scope:{pr.identifier}")
    return sorted(reasons)


def classify_story(evidence: StoryEvidence) -> StoryDecision:
    """Pure classifier mapping StoryEvidence to a StoryDecision."""
    job_ids = tuple(sorted({j.job_id for j in evidence.jobs}))
    branch_refs = tuple(sorted(
        {b.branch for b in evidence.branches if b.branch}
        | {j.worktree_branch for j in evidence.jobs if j.worktree_branch}
    ))

    if not evidence.story_exists:
        return StoryDecision(
            story_id=evidence.story_id,
            classification=CLASS_UNKNOWN,
            reason_code="story_not_found",
            proposed_status=None,
            needs_human_review=True,
            review_reasons=("story_not_found",),
            ambiguous=True,
            job_ids=job_ids,
            branch_refs=branch_refs,
        )

    valid_prs = [pr for pr in evidence.pull_requests if _is_attributable_target_pr(pr)]
    open_valid_prs = [pr for pr in valid_prs if pr.state == "OPEN"]
    merged_valid_prs = [pr for pr in valid_prs if pr.state == "MERGED"]
    any_open_prs = [pr for pr in evidence.pull_requests if pr.state == "OPEN"]

    has_live_job = any(j.is_live for j in evidence.jobs)
    has_live_claim = any(c.is_live for c in evidence.claims)
    review_reasons = _collect_ambiguity_and_review_reasons(evidence)
    incomplete_lookup = evidence.github_lookup_failed or evidence.github_truncated

    merged_conflicts = any(pr.scope_status == "conflict" for pr in merged_valid_prs)
    merged_partials = any(pr.scope_status == "partial" for pr in merged_valid_prs)
    merged_completes = [pr for pr in merged_valid_prs if pr.scope_status == "complete"]
    post_merge_divergence = _post_merge_branch_divergence(merged_valid_prs, evidence.branches)

    can_deliver = (
        bool(merged_completes)
        and bool(evidence.approved_criteria)
        and not merged_conflicts
        and not merged_partials
        and not incomplete_lookup
        and not evidence.branch_history_missing
        and not evidence.criteria_conflict
        and not evidence.ambiguous_reasons
        and not evidence.superseded_by
        and not any(j.scope_violation for j in evidence.jobs)
        and not has_live_job
        and not open_valid_prs
        and not any_open_prs
        and not post_merge_divergence
    )
    if can_deliver:
        pr_numbers = tuple(sorted({pr.number for pr in merged_completes}))
        pr_identifiers = tuple(sorted({pr.identifier for pr in merged_completes}))
        return StoryDecision(
            story_id=evidence.story_id,
            classification=CLASS_DELIVERED,
            reason_code="verified_full_scope_merge",
            proposed_status=PROPOSED_STATUS_BY_CLASS[CLASS_DELIVERED],
            needs_human_review=False,
            review_reasons=(),
            ambiguous=False,
            job_ids=job_ids,
            branch_refs=branch_refs,
            pr_numbers=pr_numbers,
            pr_identifiers=pr_identifiers,
        )

    all_pr_numbers = tuple(sorted({pr.number for pr in evidence.pull_requests}))
    all_pr_identifiers = tuple(sorted({pr.identifier for pr in evidence.pull_requests}))

    if has_live_job or has_live_claim or open_valid_prs or any_open_prs:
        if has_live_job:
            reason_code = "running_job"
        elif open_valid_prs or any_open_prs:
            reason_code = "open_pr"
        else:
            reason_code = "active_claim"
        ambiguous = bool(review_reasons)
        return StoryDecision(
            story_id=evidence.story_id,
            classification=CLASS_LIVE,
            reason_code=reason_code,
            proposed_status=PROPOSED_STATUS_BY_CLASS[CLASS_LIVE],
            needs_human_review=ambiguous,
            review_reasons=tuple(review_reasons),
            ambiguous=ambiguous,
            job_ids=job_ids,
            branch_refs=branch_refs,
            pr_numbers=all_pr_numbers,
            pr_identifiers=all_pr_identifiers,
        )

    has_terminal_failure_or_abandoned = any(j.is_terminal_failure_or_abandoned for j in evidence.jobs)
    has_terminal_success = any(j.is_terminal_success for j in evidence.jobs)
    any_merged_candidates = any(pr.state == "MERGED" for pr in evidence.pull_requests)
    branch_work_verified_absent = (
        bool(evidence.branches)
        and all(b.attributable and not b.history_missing and b.recoverable_work is False for b in evidence.branches)
    )

    can_requeue = (
        bool(evidence.jobs)
        and has_terminal_failure_or_abandoned
        and not has_terminal_success
        and not incomplete_lookup
        and evidence.target_repo is not None
        and not evidence.branch_history_missing
        and not evidence.ambiguous_reasons
        and not evidence.criteria_conflict
        and not evidence.superseded_by
        and not any(j.scope_violation for j in evidence.jobs)
        and not any_merged_candidates
        and branch_work_verified_absent
    )
    if can_requeue:
        return StoryDecision(
            story_id=evidence.story_id,
            classification=CLASS_FAILED_OR_STRANDED,
            reason_code="confirmed_failed_or_stranded",
            proposed_status=PROPOSED_STATUS_BY_CLASS[CLASS_FAILED_OR_STRANDED],
            needs_human_review=False,
            review_reasons=(),
            ambiguous=False,
            job_ids=job_ids,
            branch_refs=branch_refs,
            pr_numbers=all_pr_numbers,
            pr_identifiers=all_pr_identifiers,
        )

    reason_code = _select_unknown_reason_code(
        evidence,
        merged_valid_prs=merged_valid_prs,
        merged_conflicts=merged_conflicts,
        merged_partials=merged_partials,
        has_terminal_success=has_terminal_success,
        post_merge_divergence=post_merge_divergence,
    )
    final_review_reasons = tuple(sorted(set(review_reasons) | {reason_code}))
    return StoryDecision(
        story_id=evidence.story_id,
        classification=CLASS_UNKNOWN,
        reason_code=reason_code,
        proposed_status=PROPOSED_STATUS_BY_CLASS[CLASS_UNKNOWN],
        needs_human_review=True,
        review_reasons=final_review_reasons,
        ambiguous=True,
        job_ids=job_ids,
        branch_refs=branch_refs,
        pr_numbers=all_pr_numbers,
        pr_identifiers=all_pr_identifiers,
    )


def _select_unknown_reason_code(
    evidence: StoryEvidence,
    *,
    merged_valid_prs: list[PullRequestEvidence],
    merged_conflicts: bool,
    merged_partials: bool,
    has_terminal_success: bool,
    post_merge_divergence: bool,
) -> str:
    if (
        evidence.criteria_conflict
        or evidence.superseded_by
        or any(j.scope_violation for j in evidence.jobs)
        or merged_conflicts
    ):
        return "conflicting_scope"
    if merged_partials:
        return "partial_scope"
    if post_merge_divergence:
        return "post_merge_branch_divergence"
    if merged_valid_prs:
        return "unverified_scope"
    if evidence.github_truncated:
        return "github_lookup_truncated"
    if evidence.github_lookup_failed:
        return "github_lookup_failed"
    if (
        any(r.startswith(("reused_branch:", "unattributable_branch:")) for r in evidence.ambiguous_reasons)
        or any(pr.state == "MERGED" for pr in evidence.pull_requests)
    ):
        return "unrelated_or_reused_branch"
    if evidence.branch_history_missing:
        return "missing_branch_history"
    if any(b.recoverable_work is True for b in evidence.branches):
        return "recoverable_branch_work"
    if any(b.recoverable_work is None for b in evidence.branches):
        return "unverified_branch_work"
    if has_terminal_success:
        return "terminal_success_without_delivery"
    if not evidence.jobs:
        return "no_job_evidence"
    return "insufficient_evidence"


@dataclass(frozen=True)
class ReconcileMove:
    """Outcome record for one proposed reconciliation transition."""

    story_id: str
    previous_status: str
    proposed_status: Optional[str]
    classification: str
    outcome: str
    reason: str
    transition_key: str
    job_ids: tuple[str, ...] = ()
    branch_refs: tuple[str, ...] = ()
    pr_numbers: tuple[int, ...] = ()
    pr_identifiers: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReconcileReport:
    """Deterministic report returned by :func:`reconcile_stories`."""

    apply: bool
    scanned: int
    counts: dict[str, int]
    decisions: tuple[StoryDecision, ...] = ()
    proposals: tuple[StoryDecision, ...] = ()
    human_review: tuple[StoryDecision, ...] = ()
    applied: tuple[ReconcileMove, ...] = ()
    skipped: tuple[ReconcileMove, ...] = ()
    failed: tuple[ReconcileMove, ...] = ()
    events: tuple[dict[str, Any], ...] = ()


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SECRET_KV_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*\S+"
)
_KNOWN_TOKEN_RE = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]{8,})\b")
_URL_USERINFO_RE = re.compile(r"(https?://)([^/@\s]+)@")


def sanitize_reason(reason: Optional[str]) -> str:
    """Normalize and redact sensitive tokens from an audit reason string."""
    text = _ANSI_RE.sub("", str(reason or ""))
    text = re.sub(r"[\r\n\t]+", " ", text).strip()
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = _SECRET_KV_RE.sub(r"\1=[redacted]", text)
    text = _KNOWN_TOKEN_RE.sub("[redacted]", text)
    text = _URL_USERINFO_RE.sub(r"\1[redacted]@", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if not text:
        return "unspecified"
    return text[:240]


def _compute_transition_key(
    story_id: str,
    previous_status: str,
    proposed_status: Optional[str],
    decision: StoryDecision,
) -> str:
    payload = {
        "story_id": story_id,
        "previous_status": previous_status,
        "proposed_status": proposed_status,
        "classification": decision.classification,
        "reason_code": decision.reason_code,
        "job_ids": list(decision.job_ids),
        "branch_refs": list(decision.branch_refs),
        "pr_identifiers": list(decision.pr_identifiers),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]
    return f"reconcile:{story_id}:{digest}"


def _build_audit_event(
    *,
    story_id: str,
    previous_status: str,
    proposed_status: Optional[str],
    classification: str,
    reason: str,
    job_ids: tuple[str, ...],
    branch_refs: tuple[str, ...],
    pr_numbers: tuple[int, ...],
    pr_identifiers: tuple[str, ...],
    transition_key: Optional[str],
    outcome: str,
    needs_human_review: bool = False,
    review_reasons: tuple[str, ...] = (),
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "check": "story_reconcile",
        "story_id": story_id,
        "previous_status": previous_status,
        "proposed_status": proposed_status,
        "classification": classification,
        "reason": sanitize_reason(reason),
        "job_ids": list(job_ids),
        "branch_refs": list(branch_refs),
        "pr_numbers": list(pr_numbers),
        "pr_identifiers": list(pr_identifiers),
        "outcome": outcome,
    }
    if transition_key is not None:
        event["transition_key"] = transition_key
    if needs_human_review or review_reasons:
        event["needs_human_review"] = bool(needs_human_review)
        event["review_reasons"] = list(review_reasons)
    return event


def _recover_pending_audits(conn, recorder) -> tuple[list[dict[str, Any]], list[ReconcileMove]]:
    """Recover transitions committed before their sweep audit finished."""
    recovered_events: list[dict[str, Any]] = []
    failed_moves: list[ReconcileMove] = []
    if not db_mod._db_table_exists(conn, "story_reconcile_transitions"):
        return recovered_events, failed_moves

    rows = conn.execute(
        """SELECT transition_key, story_id, previous_status, proposed_status,
                  classification, reason, job_ids_json, branch_refs_json,
                  pr_numbers_json, pr_ids_json
           FROM story_reconcile_transitions
           WHERE audit_status = 'applied_pending_audit'
           ORDER BY story_id ASC, created_at ASC, transition_key ASC"""
    ).fetchall()

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for (
        tkey,
        sid,
        prev_status,
        prop_status,
        classification,
        reason,
        jobs_raw,
        branches_raw,
        prs_raw,
        pr_ids_raw,
    ) in rows:
        job_ids = tuple(_parse_json_list(jobs_raw))
        branch_refs = tuple(_parse_json_list(branches_raw))
        pr_numbers = tuple(int(x) for x in (json.loads(prs_raw) if prs_raw else ()))
        pr_identifiers = tuple(_parse_json_list(pr_ids_raw))
        story_row = conn.execute(
            "SELECT status FROM stories WHERE story_id=?",
            (sid,),
        ).fetchone()
        if story_row is None or story_row[0] != prop_status:
            continue

        event = _build_audit_event(
            story_id=sid,
            previous_status=prev_status,
            proposed_status=prop_status,
            classification=classification,
            reason=reason,
            job_ids=job_ids,
            branch_refs=branch_refs,
            pr_numbers=pr_numbers,
            pr_identifiers=pr_identifiers,
            transition_key=tkey,
            outcome="audit_recovered",
        )
        try:
            recorder.add_findings([event])
            recorder.checkpoint()
            conn.execute(
                "UPDATE story_reconcile_transitions SET audit_status='audited', audited_at=? WHERE transition_key=?",
                (now_iso, tkey),
            )
            conn.commit()
            recovered_events.append(event)
        except Exception:
            failed_moves.append(
                ReconcileMove(
                    story_id=sid,
                    previous_status=prev_status,
                    proposed_status=prop_status,
                    classification=classification,
                    outcome="failed",
                    reason="audit_unavailable",
                    transition_key=tkey,
                    job_ids=job_ids,
                    branch_refs=branch_refs,
                    pr_numbers=pr_numbers,
                    pr_identifiers=pr_identifiers,
                )
            )
    return recovered_events, failed_moves


def _transition_key_recorded(conn, transition_key: str) -> bool:
    if not db_mod._db_table_exists(conn, "story_reconcile_transitions"):
        return False
    row = conn.execute(
        "SELECT 1 FROM story_reconcile_transitions WHERE transition_key=?",
        (transition_key,),
    ).fetchone()
    return row is not None


def _run_reconcile(
    conn,
    *,
    apply: bool,
    recorder,
    repo_root: str,
) -> ReconcileReport:
    audit_events: list[dict[str, Any]] = []
    applied_moves: list[ReconcileMove] = []
    skipped_moves: list[ReconcileMove] = []
    failed_moves: list[ReconcileMove] = []

    if apply:
        try:
            db_mod.ensure_reconcile_transitions_schema(conn)
            if not conn.in_transaction:
                conn.commit()
        except sqlite3.Error:
            pass
        if recorder is not None:
            rec_events, rec_failed = _recover_pending_audits(conn, recorder)
            audit_events.extend(rec_events)
            failed_moves.extend(rec_failed)

    story_rows = conn.execute(
        "SELECT story_id FROM stories WHERE status = 'in_progress' ORDER BY story_id ASC"
    ).fetchall()
    story_ids = [str(row[0]) for row in story_rows]

    counts = {
        CLASS_DELIVERED: 0,
        CLASS_LIVE: 0,
        CLASS_FAILED_OR_STRANDED: 0,
        CLASS_UNKNOWN: 0,
    }
    decisions: list[StoryDecision] = []
    for story_id in story_ids:
        evidence = collect_story_evidence(story_id, conn=conn, repo_root=repo_root)
        decision = classify_story(evidence)
        counts[decision.classification] = counts.get(decision.classification, 0) + 1
        decisions.append(decision)

    decisions.sort(key=lambda d: d.story_id)
    proposals = tuple(d for d in decisions if d.proposed_status is not None)
    human_review = tuple(d for d in decisions if d.needs_human_review)

    if recorder is not None:
        observe_events = [
            _build_audit_event(
                story_id=d.story_id,
                previous_status="in_progress",
                proposed_status=d.proposed_status,
                classification=d.classification,
                reason=d.reason_code,
                job_ids=d.job_ids,
                branch_refs=d.branch_refs,
                pr_numbers=d.pr_numbers,
                pr_identifiers=d.pr_identifiers,
                transition_key=(
                    _compute_transition_key(d.story_id, "in_progress", d.proposed_status, d)
                    if d.proposed_status is not None
                    else None
                ),
                outcome="proposed" if d.proposed_status is not None else "observed",
                needs_human_review=d.needs_human_review,
                review_reasons=d.review_reasons,
            )
            for d in decisions
            if not apply or d.proposed_status is None
        ]
        if observe_events:
            recorder.add_findings(observe_events)
            audit_events.extend(observe_events)

    if apply:
        for decision in proposals:
            previous_status = "in_progress"
            proposed_status = decision.proposed_status
            sanitized_reason = sanitize_reason(decision.reason_code)
            transition_key = _compute_transition_key(
                decision.story_id, previous_status, proposed_status, decision
            )

            def _record_non_applied(target_list: list[ReconcileMove], outcome_name: str, reason_val: str) -> None:
                clean_reason = sanitize_reason(reason_val)
                move = ReconcileMove(
                    story_id=decision.story_id,
                    previous_status=previous_status,
                    proposed_status=proposed_status,
                    classification=decision.classification,
                    outcome=outcome_name,
                    reason=clean_reason,
                    transition_key=transition_key,
                    job_ids=decision.job_ids,
                    branch_refs=decision.branch_refs,
                    pr_numbers=decision.pr_numbers,
                    pr_identifiers=decision.pr_identifiers,
                )
                target_list.append(move)
                ev = _build_audit_event(
                    story_id=decision.story_id,
                    previous_status=previous_status,
                    proposed_status=proposed_status,
                    classification=decision.classification,
                    reason=clean_reason,
                    job_ids=decision.job_ids,
                    branch_refs=decision.branch_refs,
                    pr_numbers=decision.pr_numbers,
                    pr_identifiers=decision.pr_identifiers,
                    transition_key=transition_key,
                    outcome=outcome_name,
                )
                audit_events.append(ev)
                if recorder is not None:
                    try:
                        recorder.add_findings([ev])
                    except Exception:
                        pass

            refreshed_ev = collect_story_evidence(decision.story_id, conn=conn, repo_root=repo_root)
            refreshed_dec = classify_story(refreshed_ev)

            if not refreshed_ev.story_exists or refreshed_ev.story_status != "in_progress":
                _record_non_applied(skipped_moves, "skipped", "stale_snapshot")
                continue
            if any(c.is_live for c in refreshed_ev.claims):
                _record_non_applied(skipped_moves, "skipped", "competing_claim")
                continue
            if any(j.is_live for j in refreshed_ev.jobs):
                _record_non_applied(skipped_moves, "skipped", "newer_work")
                continue
            if (
                refreshed_dec.classification != decision.classification
                or refreshed_dec.proposed_status != decision.proposed_status
                or refreshed_dec.reason_code != decision.reason_code
                or refreshed_dec.job_ids != decision.job_ids
                or refreshed_dec.branch_refs != decision.branch_refs
                or refreshed_dec.pr_identifiers != decision.pr_identifiers
            ):
                _record_non_applied(skipped_moves, "skipped", "evidence_changed")
                continue
            if proposed_status == "done" and not refreshed_dec.pr_numbers:
                _record_non_applied(skipped_moves, "skipped", "missing_pr_evidence")
                continue
            if _transition_key_recorded(conn, transition_key):
                _record_non_applied(skipped_moves, "skipped", "duplicate_transition")
                continue

            pending_event = _build_audit_event(
                story_id=decision.story_id,
                previous_status=previous_status,
                proposed_status=proposed_status,
                classification=decision.classification,
                reason=sanitized_reason,
                job_ids=refreshed_dec.job_ids,
                branch_refs=refreshed_dec.branch_refs,
                pr_numbers=refreshed_dec.pr_numbers,
                pr_identifiers=refreshed_dec.pr_identifiers,
                transition_key=transition_key,
                outcome="pending",
            )
            try:
                if recorder is None:
                    raise RuntimeError("sweep audit recorder unavailable")
                recorder.add_findings([pending_event])
                recorder.checkpoint()
            except Exception:
                _record_non_applied(failed_moves, "failed", "audit_unavailable")
                continue

            outcome_out: dict[str, Any] = {}
            try:
                rc = db_mod.cmd_story_update(
                    decision.story_id,
                    status=proposed_status,
                    conn=conn,
                    expected_status="in_progress",
                    reject_active_claim=True,
                    known_job_ids=refreshed_dec.job_ids,
                    known_claim_ids=tuple(c.claim_id for c in refreshed_ev.claims),
                    transition_key=transition_key,
                    transition_reason=sanitized_reason,
                    transition_evidence={
                        "classification": decision.classification,
                        "job_ids": list(refreshed_dec.job_ids),
                        "branch_refs": list(refreshed_dec.branch_refs),
                        "pr_numbers": list(refreshed_dec.pr_numbers),
                        "pr_identifiers": list(refreshed_dec.pr_identifiers),
                        "cycle_id": getattr(recorder, "cycle_id", None),
                    },
                    sync_github=False,
                    outcome_out=outcome_out,
                )
            except Exception as exc:
                rc = 1
                outcome_out = {
                    "outcome": "failed",
                    "reason": f"transition_error:{type(exc).__name__}",
                }

            out_kind = outcome_out.get("outcome") or ("applied" if rc == 0 else "failed")
            out_reason = sanitize_reason(
                outcome_out.get("reason") or (sanitized_reason if rc == 0 else "transition_failed")
            )
            if rc == 0 and out_kind == "applied":
                applied_event = _build_audit_event(
                    story_id=decision.story_id,
                    previous_status=previous_status,
                    proposed_status=proposed_status,
                    classification=decision.classification,
                    reason=sanitized_reason,
                    job_ids=refreshed_dec.job_ids,
                    branch_refs=refreshed_dec.branch_refs,
                    pr_numbers=refreshed_dec.pr_numbers,
                    pr_identifiers=refreshed_dec.pr_identifiers,
                    transition_key=transition_key,
                    outcome="applied",
                )
                recorder.add_findings([applied_event])
                recorder.add_effects(1)
                recorder.checkpoint()

                if db_mod._db_table_exists(conn, "story_reconcile_transitions"):
                    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    conn.execute(
                        "UPDATE story_reconcile_transitions SET audit_status='audited', audited_at=? "
                        "WHERE transition_key=?",
                        (now_iso, transition_key),
                    )
                    conn.commit()

                applied_moves.append(
                    ReconcileMove(
                        story_id=decision.story_id,
                        previous_status=previous_status,
                        proposed_status=proposed_status,
                        classification=decision.classification,
                        outcome="applied",
                        reason=sanitized_reason,
                        transition_key=transition_key,
                        job_ids=refreshed_dec.job_ids,
                        branch_refs=refreshed_dec.branch_refs,
                        pr_numbers=refreshed_dec.pr_numbers,
                        pr_identifiers=refreshed_dec.pr_identifiers,
                    )
                )
                audit_events.append(applied_event)
            elif out_kind == "skipped":
                _record_non_applied(skipped_moves, "skipped", out_reason)
            else:
                _record_non_applied(failed_moves, "failed", out_reason)

    return ReconcileReport(
        apply=bool(apply),
        scanned=len(decisions),
        counts=counts,
        decisions=tuple(decisions),
        proposals=proposals,
        human_review=human_review,
        applied=tuple(sorted(applied_moves, key=lambda m: (m.story_id, m.transition_key))),
        skipped=tuple(sorted(skipped_moves, key=lambda m: (m.story_id, m.transition_key))),
        failed=tuple(sorted(failed_moves, key=lambda m: (m.story_id, m.transition_key))),
        events=tuple(audit_events),
    )


def reconcile_stories(
    *,
    apply: bool = False,
    recorder=None,
    conn=None,
    repo_root: str = ".",
) -> ReconcileReport:
    """Reconcile all in-progress stories and optionally apply verified transitions."""
    owns_conn = conn is None
    if owns_conn:
        conn = db_mod._get_db()
    try:
        if apply and recorder is None:
            from synlynk.cycle_sla import sweep_cycle

            with sweep_cycle(conn, role="tpm", cycle_id=f"reconcile-{uuid4().hex[:12]}") as cycle_recorder:
                return _run_reconcile(
                    conn,
                    apply=True,
                    recorder=cycle_recorder,
                    repo_root=repo_root,
                )
        return _run_reconcile(
            conn,
            apply=bool(apply),
            recorder=recorder,
            repo_root=repo_root,
        )
    finally:
        if owns_conn and conn is not None:
            conn.close()


def format_reconcile_report(report: ReconcileReport) -> str:
    """Render a stable human-readable summary of a :class:`ReconcileReport`."""
    mode = "apply" if report.apply else "report"
    lines = [
        f"Story reconciliation (mode={mode}, scanned={report.scanned}):",
        f"  {CLASS_DELIVERED}: {report.counts.get(CLASS_DELIVERED, 0)}",
        f"  {CLASS_LIVE}: {report.counts.get(CLASS_LIVE, 0)}",
        f"  {CLASS_FAILED_OR_STRANDED}: {report.counts.get(CLASS_FAILED_OR_STRANDED, 0)}",
        f"  {CLASS_UNKNOWN}: {report.counts.get(CLASS_UNKNOWN, 0)}",
    ]

    if report.proposals:
        lines.append(f"Proposed changes ({len(report.proposals)}):")
        for d in report.proposals:
            prs = ",".join(d.pr_identifiers) if d.pr_identifiers else "none"
            jobs = ",".join(d.job_ids) if d.job_ids else "none"
            branches = ",".join(d.branch_refs) if d.branch_refs else "none"
            lines.append(
                f"  - {d.story_id}: in_progress -> {d.proposed_status} "
                f"[{d.classification}] reason={d.reason_code} jobs={jobs} branches={branches} prs={prs}"
            )

    if report.human_review:
        lines.append(f"Human review required ({len(report.human_review)}):")
        for d in report.human_review:
            reasons = ",".join(d.review_reasons) if d.review_reasons else d.reason_code
            lines.append(
                f"  - {d.story_id}: [{d.classification}] reason={d.reason_code} review={reasons}"
            )

    if report.apply or report.applied or report.skipped or report.failed:
        lines.append(f"Applied ({len(report.applied)}):")
        for m in report.applied:
            prs = ",".join(m.pr_identifiers) if m.pr_identifiers else "none"
            lines.append(
                f"  - {m.story_id}: {m.previous_status} -> {m.proposed_status} "
                f"reason={m.reason} key={m.transition_key} prs={prs}"
            )
        lines.append(f"Skipped ({len(report.skipped)}):")
        for m in report.skipped:
            lines.append(
                f"  - {m.story_id}: {m.previous_status} -> {m.proposed_status} "
                f"reason={m.reason} key={m.transition_key}"
            )
        lines.append(f"Failed ({len(report.failed)}):")
        for m in report.failed:
            lines.append(
                f"  - {m.story_id}: {m.previous_status} -> {m.proposed_status} "
                f"reason={m.reason} key={m.transition_key}"
            )

    return "\n".join(lines)
