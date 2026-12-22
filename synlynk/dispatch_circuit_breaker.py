"""Pre-dispatch disk space and git worktree circuit breaker (#5778).

Blocks new dispatch worktree creation when host disk availability drops below
the safety floor or when active git worktree count exceeds the configured cap.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections import Counter
from contextlib import closing
from typing import Optional

_DATA_VOLUME_PATH = "/System/Volumes/Data"
PREFLIGHT_BLOCKED = "PREFLIGHT_BLOCKED"


def _measure_free_gb(repo_root: str) -> float:
    """Return available disk space in GiB for ``repo_root`` (and macOS Data volume)."""
    probe_path = repo_root if os.path.exists(repo_root) else os.path.dirname(os.path.abspath(repo_root)) or "."
    if not os.path.exists(probe_path):
        probe_path = "."
    free_bytes = shutil.disk_usage(probe_path).free
    if os.path.exists(_DATA_VOLUME_PATH):
        try:
            data_free = shutil.disk_usage(_DATA_VOLUME_PATH).free
            if os.stat(probe_path).st_dev == os.stat(_DATA_VOLUME_PATH).st_dev:
                free_bytes = min(free_bytes, data_free)
        except OSError:
            pass
    return round(free_bytes / (1024 ** 3), 2)


def _inside_git_repo(path: str) -> bool:
    """Return True if ``path`` sits inside a git repository or worktree."""
    if os.environ.get("GIT_DIR") or os.environ.get("GIT_COMMON_DIR"):
        return True
    cur = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


def _count_git_worktrees(repo_root: str) -> int:
    """Count registered git worktrees for ``repo_root`` via ``git worktree list``."""
    if not repo_root or not os.path.isdir(repo_root) or not _inside_git_repo(repo_root):
        return 0
    try:
        res = subprocess.run(
            ["git", "-C", repo_root, "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return 0
    if res.returncode != 0:
        return 0
    lines = [line for line in (res.stdout or "").splitlines() if line.strip()]
    porcelain_entries = [line for line in lines if line.startswith("worktree ")]
    if porcelain_entries:
        return len(porcelain_entries)
    return len(lines)


def _flow_mode() -> str:
    from synlynk import flow_control

    return flow_control.mode("worktrees")


def _record(kind: str, detail: dict) -> None:
    from synlynk import flow_control

    flow_control.record_event("worktrees", kind, detail)


def _prune(repo_root: str, apply: bool) -> dict:
    from synlynk import _get_db, worktree_flow_prune

    with closing(_get_db(read_only=True)) as conn:
        jobs = worktree_flow_prune.load_jobs_by_worktree(conn)
    return worktree_flow_prune.prune_safe_worktrees(repo_root, apply=apply, jobs=jobs)


def check_dispatch_worktree_circuit_breaker(
    repo_root: str,
    min_free_gb: float = 20.0,
    max_worktrees: int = 150,
    free_gb_override: Optional[float] = None,
    worktree_count_override: Optional[int] = None,
) -> dict:
    """Evaluate pre-dispatch disk and worktree-count safety limits.

    Returns the decision, reason, measurements, and sentinel for a block.
    """
    free_gb = (
        float(free_gb_override)
        if free_gb_override is not None
        else _measure_free_gb(repo_root)
    )
    worktree_count = (
        int(worktree_count_override)
        if worktree_count_override is not None
        else _count_git_worktrees(repo_root)
    )

    effective_max = max_worktrees
    mode = "observe"
    prune_result = None
    prune_error = None
    try:
        from synlynk import flow_control

        mode = _flow_mode()
        apply = mode == "enforce"
        if apply:
            effective_max = int(flow_control.setting("worktrees.max", max_worktrees))
        if (
            worktree_count_override is None
            and worktree_count >= effective_max
            and flow_control.setting("worktrees.prune_on_preflight")
        ):
            result = _prune(repo_root, apply)
            if apply:
                worktree_count = _count_git_worktrees(repo_root)
                prune_result = result
                _record("pruned", {"removed": result["removed"], "kept": result["kept"]})
            else:
                candidates = result["candidates"]
                _record("would_prune", {
                    "candidates": candidates,
                    "projected_count": worktree_count - len(candidates),
                    "count": worktree_count,
                })
    except Exception as exc:
        try:
            _record("prune_error", {"error": str(exc)})
        except Exception:
            pass
        if mode == "enforce":
            # Fail closed with PREFLIGHT_BLOCKED rather than raising.
            prune_error = str(exc)

    reasons: list[str] = []
    if prune_error is not None:
        reasons.append(f"worktree prune unavailable: {prune_error}")
    if free_gb < min_free_gb:
        reasons.append(
            f"low disk space: {free_gb:.2f} GB free (< {min_free_gb:.1f} GB minimum)"
        )
    if worktree_count >= effective_max:
        reason = f"excessive git worktrees: {worktree_count} active (>= {effective_max} limit)"
        if prune_result is not None:
            kept = Counter(prune_result["kept"].values())
            details = ", ".join(f"{count} {why}" for why, count in sorted(kept.items()))
            reason += f"; pruned {len(prune_result['removed'])}; retained: {details or 'no other eligible jobs'}"
        reasons.append(reason)

    return {
        "allowed": len(reasons) == 0,
        "reason": "; ".join(reasons) if reasons else "ok",
        "free_gb": free_gb,
        "worktree_count": worktree_count,
        "sentinel": PREFLIGHT_BLOCKED if reasons else None,
    }
