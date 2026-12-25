"""L1/L2/L3 tiered worktree hygiene, needs-review digest, and zero-loss quarantine."""

from __future__ import annotations

import datetime
import fnmatch
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable

from synlynk.autonomy import AutonomyLevel, get_agent_autonomy_level
from synlynk.git_ref_lock import git_ref_operation_lock
from synlynk.worktree import (
    WorktreeEntry,
    _build_worktree_entries,
    _nesting_depth,
    _parse_worktree_porcelain,
)
from synlynk.worktree_prune import is_patch_equivalent

BOOKKEEPING_NOISE_FILES: tuple[str, ...] = (
    "GEMINI.md",
    "CLAUDE.md",
    "AGENTS.md",
    "synlynk_costs.md",
    "project-docs/archive/.costs-archive.cursor",
    "project-docs/archive/INDEX.md",
)

BOOKKEEPING_NOISE_PATTERNS: tuple[str, ...] = (
    "project-docs/archive/costs-*.md",
)

_PROTECTED_BRANCHES = frozenset({"main", "master"})


def _normalize_rel_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def is_bookkeeping_noise_file(
    rel_path: str,
    noise_files: Iterable[str] = BOOKKEEPING_NOISE_FILES,
) -> bool:
    """Return True if *rel_path* matches known agent/cost bookkeeping noise."""
    norm = _normalize_rel_path(rel_path)
    if norm in noise_files:
        return True
    return any(fnmatch.fnmatch(norm, pat) for pat in BOOKKEEPING_NOISE_PATTERNS)


def _resolve_base_ref(repo_root: str) -> str:
    """Pick the best available integration base ref in *repo_root*."""
    for candidate in ("origin/main", "main", "origin/master", "master"):
        res = subprocess.run(
            ["git", "-C", repo_root, "rev-parse", "--verify", candidate],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if res.returncode == 0:
            return candidate
    return "HEAD"


def _has_head_commit(worktree_path: str) -> bool:
    res = subprocess.run(
        ["git", "-C", worktree_path, "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    return res.returncode == 0


def _sanitize_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")
    return slug or "worktree"


def _unique_quarantine_dir(base_dir: Path) -> Path:
    if not base_dir.exists():
        return base_dir
    for idx in range(1, 1000):
        candidate = base_dir.parent / f"{base_dir.name}-{idx}"
        if not candidate.exists():
            return candidate
    return base_dir.parent / f"{base_dir.name}-{int(time.time())}"


def _copy_untracked_files(worktree_path: str, untracked_dir: Path) -> list[str]:
    res = subprocess.run(
        ["git", "-C", worktree_path, "ls-files", "--others", "--exclude-standard", "-z"],
        capture_output=True,
        check=False,
        timeout=15,
    )
    if res.returncode != 0:
        return []

    wt_root = Path(worktree_path).resolve()
    untracked_root = untracked_dir.resolve()
    copied: list[str] = []
    for raw_entry in res.stdout.split(b"\0"):
        if not raw_entry:
            continue
        rel_str = _normalize_rel_path(raw_entry.decode("utf-8", errors="surrogateescape"))
        src = (wt_root / rel_str).resolve()
        dst = (untracked_root / rel_str).resolve()
        # Prevent path traversal outside worktree or target quarantine directory.
        if wt_root not in src.parents and src != wt_root:
            continue
        if untracked_root not in dst.parents:
            continue
        if not src.exists() and not src.is_symlink():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            os.symlink(os.readlink(src), dst)
        elif src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)
        copied.append(rel_str)
    return copied


def quarantine_worktree(
    repo_root: str,
    worktree_path: str,
    branch: str,
    quarantine_dir: str,
) -> dict[str, Any]:
    """Archive commits, working-tree diff, and untracked files before removing a worktree."""
    if not os.path.isdir(worktree_path):
        raise FileNotFoundError(f"Worktree path does not exist: {worktree_path}")

    q_dir = Path(quarantine_dir)
    q_dir.mkdir(parents=True, exist_ok=True)

    base_ref = _resolve_base_ref(repo_root)
    has_head = _has_head_commit(worktree_path)

    commits_ahead = 0
    if has_head and base_ref != "HEAD":
        count_res = subprocess.run(
            ["git", "-C", worktree_path, "rev-list", "--count", f"{base_ref}..HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        if count_res.returncode == 0 and count_res.stdout.strip().isdigit():
            commits_ahead = int(count_res.stdout.strip())

    bundle_path = q_dir / "commits.bundle"
    bundle_exists = False
    if commits_ahead > 0:
        bundle_res = subprocess.run(
            ["git", "-C", worktree_path, "bundle", "create", str(bundle_path), f"{base_ref}..HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if bundle_res.returncode != 0 or not bundle_path.exists() or bundle_path.stat().st_size == 0:
            raise RuntimeError(
                f"Failed to create quarantine bundle for {branch}: {bundle_res.stderr.strip()}"
            )
        bundle_exists = True

    diff_cmd = ["git", "-C", worktree_path, "diff", "--binary"]
    if has_head:
        diff_cmd.append("HEAD")
    diff_res = subprocess.run(diff_cmd, capture_output=True, check=False, timeout=20)
    if diff_res.returncode != 0:
        raise RuntimeError(
            f"Failed to capture working diff for {branch}: "
            f"{diff_res.stderr.decode('utf-8', errors='replace').strip()}"
        )

    patch_path = q_dir / "working.patch"
    patch_path.write_bytes(diff_res.stdout)
    patch_bytes = patch_path.stat().st_size

    untracked_dir = q_dir / "untracked"
    untracked_files = _copy_untracked_files(worktree_path, untracked_dir)

    manifest_path = q_dir / "manifest.json"
    receipt: dict[str, Any] = {
        "repo_root": os.path.abspath(repo_root),
        "worktree_path": os.path.abspath(worktree_path),
        "branch": branch,
        "base_ref": base_ref,
        "commits_ahead": commits_ahead,
        "bundle_path": str(bundle_path),
        "bundle_exists": bundle_exists,
        "patch_path": str(patch_path),
        "patch_bytes": patch_bytes,
        "untracked_dir": str(untracked_dir),
        "untracked_files": untracked_files,
        "untracked_count": len(untracked_files),
        "manifest_path": str(manifest_path),
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    manifest_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return receipt


def build_l1_needs_review_digest(findings: list[dict[str, Any]]) -> str:
    """Format a markdown digest of L1 needs-review worktree blockers."""
    if not findings:
        return "## Needs-Review Worktree Digest\n\nNo needs-review worktrees found (0 items).\n"

    counts: dict[str, int] = {}
    for item in findings:
        cat = str(item.get("category") or "needs_review")
        counts[cat] = counts.get(cat, 0) + 1

    lines = [
        f"## Needs-Review Worktree Digest ({len(findings)} items)",
        "",
        "### Summary by Category",
    ]
    for cat, count in sorted(counts.items()):
        lines.append(f"- `{cat}`: {count}")

    lines.extend(["", "### Items"])
    for item in findings:
        branch = item.get("branch") or "(detached)"
        cat = item.get("category") or "needs_review"
        details = [f"category={cat}"]
        if item.get("nested_children"):
            details.append(f"nested_children={item['nested_children']}")
        if item.get("age_days") is not None:
            details.append(f"age_days={item['age_days']:.1f}")
        if item.get("reason"):
            details.append(str(item["reason"]))
        lines.append(f"- `{branch}` ({', '.join(details)})")

    return "\n".join(lines) + "\n"


def _parse_porcelain_z(raw: bytes) -> list[str]:
    """Parse `git status --porcelain=v1 -z -uall` output into normalized relative paths."""
    tokens = raw.split(b"\0")
    paths: list[str] = []
    idx = 0
    while idx < len(tokens):
        token = tokens[idx]
        idx += 1
        if not token or len(token) < 4:
            continue
        status = token[:2].decode("ascii", errors="replace")
        rel = token[3:].decode("utf-8", errors="surrogateescape")
        paths.append(_normalize_rel_path(rel))
        if "R" in status or "C" in status:
            if idx < len(tokens):
                orig = tokens[idx].decode("utf-8", errors="surrogateescape")
                if orig:
                    paths.append(_normalize_rel_path(orig))
                idx += 1
    return paths


def _get_dirty_paths(worktree_path: str) -> list[str]:
    res = subprocess.run(
        ["git", "-C", worktree_path, "status", "--porcelain=v1", "-z", "-uall"],
        capture_output=True,
        check=False,
        timeout=15,
    )
    if res.returncode != 0:
        return []
    return _parse_porcelain_z(res.stdout)


def _discard_dirty_paths(worktree_path: str, dirty_paths: list[str]) -> bool:
    """Discard bookkeeping-only tracked edits and untracked files in *worktree_path*."""
    if not dirty_paths:
        return True
    wt_root = Path(worktree_path).resolve()
    subprocess.run(
        ["git", "-C", worktree_path, "reset", "HEAD", "--", *dirty_paths],
        capture_output=True,
        check=False,
        timeout=15,
    )
    subprocess.run(
        ["git", "-C", worktree_path, "checkout", "--", *dirty_paths],
        capture_output=True,
        check=False,
        timeout=15,
    )
    for rel in dirty_paths:
        target = (wt_root / rel).resolve()
        if wt_root not in target.parents:
            continue
        # Remove any untracked bookkeeping file that checkout did not remove.
        if target.exists() or target.is_symlink():
            tracked = subprocess.run(
                ["git", "-C", worktree_path, "ls-files", "--error-unmatch", "--", rel],
                capture_output=True,
                check=False,
                timeout=10,
            )
            if tracked.returncode != 0:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target, ignore_errors=True)
                else:
                    target.unlink(missing_ok=True)
    return len(_get_dirty_paths(worktree_path)) == 0


def _is_merged(repo_root: str, worktree_path: str, branch: str, base_ref: str) -> bool:
    if branch:
        return is_patch_equivalent(repo_root, branch, base_ref)
    res = subprocess.run(
        ["git", "-C", worktree_path, "merge-base", "--is-ancestor", "HEAD", base_ref],
        capture_output=True,
        check=False,
        timeout=10,
    )
    return res.returncode == 0


def _get_worktree_age_days(worktree_path: str, now: float | None = None) -> float:
    current = now if now is not None else time.time()
    res = subprocess.run(
        ["git", "-C", worktree_path, "log", "-1", "--format=%ct"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if res.returncode == 0 and res.stdout.strip().isdigit():
        ts = float(res.stdout.strip())
    else:
        ts = os.path.getmtime(worktree_path)
    return max(0.0, (current - ts) / 86400.0)


def _has_active_lease(worktree_path: str) -> bool:
    lease_file = os.path.join(worktree_path, ".synlynk", "lease.json")
    if not os.path.exists(lease_file):
        return False
    try:
        with open(lease_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        pid = int(data.get("pid", 0))
        expires_at = str(data.get("expires_at", ""))
        now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if expires_at and expires_at <= now_str:
            return False
        if pid <= 0:
            return False
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False


def _is_protected_entry(entry: WorktreeEntry) -> bool:
    if entry.branch in _PROTECTED_BRANCHES:
        return True
    if "vscode-extension-design" in (entry.branch or "") or "feat-agy-vscode-extension-design" in entry.path:
        return True
    return _has_active_lease(entry.path)


def _load_noise_files(repo_root: str) -> tuple[str, ...]:
    ws_cfg = os.path.join(repo_root, ".synlynk", "workspace.json")
    if not os.path.exists(ws_cfg):
        return BOOKKEEPING_NOISE_FILES
    try:
        with open(ws_cfg, "r", encoding="utf-8") as f:
            data = json.load(f)
        configured = data.get("maintainer", {}).get("bookkeeping_noise_files")
        if isinstance(configured, list) and configured:
            return tuple(dict.fromkeys([*BOOKKEEPING_NOISE_FILES, *(str(x) for x in configured)]))
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return BOOKKEEPING_NOISE_FILES


_DISPATCH_JOB_BRANCH_RE = re.compile(r"^dispatch/[^/]+/(job-[0-9a-f-]+)$")


def _remove_worktree_and_branch(repo_root: str, entry: WorktreeEntry) -> bool:
    match = _DISPATCH_JOB_BRANCH_RE.match(entry.branch or "")
    if match:
        try:
            from synlynk.jobs import _preserve_job_log_before_worktree_removal
            _preserve_job_log_before_worktree_removal(
                entry.path, match.group(1), repo_root=repo_root,
            )
        except Exception:
            pass
    wt_res = subprocess.run(
        ["git", "-C", repo_root, "worktree", "remove", "--force", entry.path],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    if wt_res.returncode != 0 and os.path.exists(entry.path):
        return False
    if entry.branch:
        subprocess.run(
            ["git", "-C", repo_root, "branch", "-D", entry.branch],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    return True


def _categorize_needs_review(branch: str, is_dirty: bool, is_noise_only: bool) -> str:
    if is_dirty:
        return "dirty_noise" if is_noise_only else "dirty_code"
    if branch.startswith("dispatch/"):
        return "unpushed_dispatch"
    return "unmerged_wip"


def run_tiered_worktree_hygiene(
    repo_root: str,
    autonomy_level: AutonomyLevel | None = None,
    stale_ttl_days: int = 7,
    quarantine_root: str | None = None,
) -> dict[str, Any]:
    """Run L1/L2/L3 tiered worktree hygiene and return structured cleanup + digest summary."""
    if autonomy_level is None:
        level = get_agent_autonomy_level("maintainer")
    elif isinstance(autonomy_level, AutonomyLevel):
        level = autonomy_level
    else:
        level = AutonomyLevel(str(autonomy_level))
    repo_root = os.path.realpath(repo_root)
    q_root = Path(quarantine_root) if quarantine_root else Path.home() / ".synlynk" / "quarantine"
    noise_files = _load_noise_files(repo_root)
    base_ref = _resolve_base_ref(repo_root)

    porcelain = subprocess.run(
        ["git", "-C", repo_root, "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    raw_entries = _parse_worktree_porcelain(porcelain.stdout)
    entries = _build_worktree_entries(raw_entries, repo_root, os.getcwd())
    by_path = {e.path: e for e in entries}
    entries.sort(key=lambda e: _nesting_depth(e, by_path), reverse=True)

    children_by_parent: dict[str, list[str]] = {}
    for entry in entries:
        if entry.nested_under:
            children_by_parent.setdefault(os.path.realpath(entry.nested_under), []).append(
                os.path.realpath(entry.path)
            )

    removed_safe: list[str] = []
    removed_l2_noise: list[str] = []
    quarantined: list[dict[str, Any]] = []
    needs_review: list[dict[str, Any]] = []
    skipped_unsafe: list[str] = []
    removed_paths: set[str] = set()

    with git_ref_operation_lock(repo_root):
        for entry in entries:
            real_path = os.path.realpath(entry.path)
            label = entry.branch or entry.path

            if _is_protected_entry(entry):
                skipped_unsafe.append(label)
                continue

            remaining_children = [
                c for c in children_by_parent.get(real_path, []) if c not in removed_paths
            ]
            if remaining_children:
                needs_review.append({
                    "path": entry.path,
                    "branch": entry.branch or "(detached)",
                    "category": "nested_parent_blocker",
                    "nested_children": len(remaining_children),
                    "reason": f"blocked by {len(remaining_children)} unresolved nested worktree(s)",
                })
                continue

            if not os.path.isdir(entry.path):
                if _remove_worktree_and_branch(repo_root, entry):
                    removed_safe.append(label)
                    removed_paths.add(real_path)
                continue

            dirty_paths = _get_dirty_paths(entry.path)
            is_dirty = bool(dirty_paths)
            is_noise_only = is_dirty and all(
                is_bookkeeping_noise_file(p, noise_files) for p in dirty_paths
            )
            merged = _is_merged(repo_root, entry.path, entry.branch, base_ref)

            # Tier 1: clean & merged -> SAFE removal at all autonomy levels.
            if not is_dirty and merged:
                if _remove_worktree_and_branch(repo_root, entry):
                    removed_safe.append(label)
                    removed_paths.add(real_path)
                continue

            # Tier 2: L2_GATED+ discards bookkeeping-only noise on merged worktrees.
            if is_dirty and is_noise_only and merged:
                if level in (AutonomyLevel.L2_GATED, AutonomyLevel.L3_AUTONOMOUS):
                    if _discard_dirty_paths(entry.path, dirty_paths) and _remove_worktree_and_branch(repo_root, entry):
                        removed_l2_noise.append(label)
                        removed_paths.add(real_path)
                        continue
                needs_review.append({
                    "path": entry.path,
                    "branch": entry.branch or "(detached)",
                    "category": "dirty_noise",
                    "reason": f"bookkeeping noise on merged worktree ({len(dirty_paths)} file(s))",
                })
                continue

            # Tier 3: L3_AUTONOMOUS quarantines & removes stale unmerged worktrees.
            age_days = _get_worktree_age_days(entry.path)
            if level == AutonomyLevel.L3_AUTONOMOUS and age_days > stale_ttl_days:
                slug = _sanitize_slug(entry.branch or os.path.basename(entry.path))
                q_dir = _unique_quarantine_dir(q_root / os.path.basename(repo_root) / slug)
                try:
                    receipt = quarantine_worktree(
                        repo_root, entry.path, entry.branch or "(detached)", str(q_dir)
                    )
                except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                    needs_review.append({
                        "path": entry.path,
                        "branch": entry.branch or "(detached)",
                        "category": "quarantine_failed",
                        "age_days": age_days,
                        "reason": f"quarantine failed (worktree preserved): {exc}",
                    })
                    continue
                if _remove_worktree_and_branch(repo_root, entry):
                    quarantined.append(receipt)
                    removed_paths.add(real_path)
                    continue

            needs_review.append({
                "path": entry.path,
                "branch": entry.branch or "(detached)",
                "category": _categorize_needs_review(entry.branch, is_dirty, is_noise_only),
                "age_days": age_days,
                "reason": "unmerged or dirty WIP awaiting review",
            })

        subprocess.run(
            ["git", "-C", repo_root, "worktree", "prune"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

    digest = build_l1_needs_review_digest(needs_review)
    return {
        "autonomy_level": level.value,
        "removed": len(removed_safe) + len(removed_l2_noise) + len(quarantined),
        "removed_safe": removed_safe,
        "removed_l2_noise": removed_l2_noise,
        "quarantined": quarantined,
        "needs_review": needs_review,
        "digest": digest,
        "skipped_unsafe": skipped_unsafe,
    }
