"""Pre-dispatch disk space and git worktree circuit breaker (#5778).

Blocks new dispatch worktree creation when host disk availability drops below
the safety floor or when active git worktree count exceeds the configured cap.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional

_DATA_VOLUME_PATH = "/System/Volumes/Data"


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


def check_dispatch_worktree_circuit_breaker(
    repo_root: str,
    min_free_gb: float = 20.0,
    max_worktrees: int = 150,
    free_gb_override: Optional[float] = None,
    worktree_count_override: Optional[int] = None,
) -> dict:
    """Evaluate pre-dispatch disk and worktree-count safety limits.

    Returns a dict with ``allowed``, ``reason``, ``free_gb``, and ``worktree_count``.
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

    reasons: list[str] = []
    if free_gb < min_free_gb:
        reasons.append(
            f"low disk space: {free_gb:.2f} GB free (< {min_free_gb:.1f} GB minimum)"
        )
    if worktree_count >= max_worktrees:
        reasons.append(
            f"excessive git worktrees: {worktree_count} active (>= {max_worktrees} limit)"
        )

    return {
        "allowed": len(reasons) == 0,
        "reason": "; ".join(reasons) if reasons else "ok",
        "free_gb": free_gb,
        "worktree_count": worktree_count,
    }
