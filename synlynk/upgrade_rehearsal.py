"""Disposable-copy upgrade rehearsal harness (story-8443dcf2, plan #6470).

Copy a legacy workspace into a scratch directory, run the upgrade there,
report differences, and discard the copy. The original is never operated on.

For standalone repositories, disable sparse checkout before the upgrade so
a sparse legacy checkout rehearses as a full working tree.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional

_UPGRADE_FN = Callable[[Path], dict]


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _snapshot_tree(root: Path) -> dict:
    """Map relative file path -> sha256, ignoring ``.git`` internals."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        # Never descend into .git; it is control data, not workspace content.
        if ".git" in dirnames:
            dirnames.remove(".git")
        for name in filenames:
            full = Path(dirpath) / name
            try:
                rel = str(full.relative_to(root))
            except ValueError:
                continue
            try:
                snap[rel] = _hash_file(full)
            except OSError:
                continue
    return snap


def _diff_snapshots(before: dict, after: dict) -> list:
    changes = []
    for path in sorted(set(before) | set(after)):
        if path not in before:
            changes.append({"path": path, "kind": "added"})
        elif path not in after:
            changes.append({"path": path, "kind": "deleted"})
        elif before[path] != after[path]:
            changes.append({"path": path, "kind": "modified"})
    return changes


def _copy_to_scratch(source: Path, scratch_parent: Optional[str] = None) -> Path:
    """Copy ``source`` into a fresh scratch directory. Returns scratch path."""
    parent = scratch_parent or tempfile.gettempdir()
    tmp_base = tempfile.mkdtemp(prefix="synlynk-rehearse-", dir=parent)
    dst = Path(tmp_base) / source.resolve().name
    # copytree requires a non-existent destination.
    shutil.copytree(source, dst, symlinks=True, ignore_dangling_symlinks=True)
    return dst


def _disable_sparse_checkout(scratch: Path) -> bool:
    """Run ``git sparse-checkout disable`` inside the scratch copy.

    Returns True when the command succeeds and False when it fails or Git
    is unavailable.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(scratch), "sparse-checkout", "disable"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0
    except OSError:
        return False


def _validate_scratch_symlinks(scratch: Path) -> None:
    """Reject symlinks whose targets cannot be confined to the scratch tree."""
    root = scratch.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            if not path.is_symlink():
                continue
            try:
                target = path.resolve()
            except (OSError, RuntimeError) as exc:
                raise ValueError(
                    f"cannot resolve rehearsal symlink: {path.relative_to(root)}"
                ) from exc
            if not target.is_relative_to(root):
                raise ValueError(f"rehearsal symlink escapes scratch: {path.relative_to(root)}")


def _default_upgrade_fn(scratch: Path) -> dict:
    """Offline default: nondestructive fence refresh inside the scratch copy."""
    from synlynk.fleet import apply_nondestructive_upgrade

    try:
        return apply_nondestructive_upgrade(scratch, dry_run=False)
    except Exception:
        from synlynk.fleet import plan_nondestructive_upgrade

        plan = plan_nondestructive_upgrade(scratch)
        plan["applied"] = False
        return plan


def rehearse_upgrade(
    source: str | Path,
    upgrade_fn: Optional[_UPGRADE_FN] = None,
    scratch_parent: Optional[str] = None,
    keep: bool = False,
) -> dict:
    """Rehearse an upgrade on a disposable scratch copy of ``source``.

    Never writes to ``source``: the upgrade callable only receives the
    scratch path. The scratch copy is removed before return unless
    ``keep=True`` (debugging only).
    """
    src = Path(source)
    if not src.is_dir():
        raise FileNotFoundError(f"rehearsal source not found: {src}")
    git_metadata = src / ".git"
    if git_metadata.is_symlink() or git_metadata.is_file():
        raise ValueError("rehearsal requires local Git metadata; linked worktrees are unsupported")
    fn = upgrade_fn or _default_upgrade_fn

    original_snapshot = _snapshot_tree(src)
    scratch = _copy_to_scratch(src, scratch_parent=scratch_parent)
    try:
        _validate_scratch_symlinks(scratch)
        if (scratch / ".git").is_dir():
            _disable_sparse_checkout(scratch)
            # Expanding a sparse checkout can materialize additional symlinks.
            _validate_scratch_symlinks(scratch)
        before = _snapshot_tree(scratch)
        result = fn(Path(scratch)) or {}
        after = _snapshot_tree(scratch)
        changes = _diff_snapshots(before, after)
        # Guard: the original must be byte-identical after the rehearsal.
        untouched = _snapshot_tree(src) == original_snapshot
        report = {
            "source": str(src),
            "scratch": str(scratch),
            "applied": bool(result.get("applied", True)),
            "changes": changes,
            "skipped": result.get("skipped", []),
            "original_untouched": untouched,
            "discarded": not keep,
        }
        if not untouched:
            raise RuntimeError(f"rehearsal mutated the original: {src}")
        return report
    finally:
        if not keep and scratch.exists():
            # Discard the disposable copy; never leave rehearsal state behind.
            shutil.rmtree(scratch, ignore_errors=True)
