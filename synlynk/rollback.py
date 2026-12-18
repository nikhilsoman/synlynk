"""Checkpoint-and-restore rollback mechanism for init/migrate/upgrade.

Two independent legs share one manifest format:
Leg 1 (rollback_checkpoint): git-repo checkpoint for init/migrate
Leg 2 (rollback_checkpoint_upgrade): global install snapshot for upgrade,
since upgrade never touches the git repo
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Optional

ROLLBACK_DIR = os.path.join(".synlynk", "rollback")
MANIFEST_PATH = os.path.join(ROLLBACK_DIR, "last.json")
ARCHIVE_DIR = os.path.join(ROLLBACK_DIR, "archive")

_BOLD = "\033[1m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_CYAN = "\033[36m"
_DIM = "\033[2m"
_RESET = "\033[0m"


def _new_op_id() -> str:
    return uuid.uuid4().hex[:8]


def _dest_for(backup_dir: str, path: str) -> Path:
    """Map a (possibly absolute) source path onto a location inside backup_dir."""
    normalized = str(path)
    if os.path.isabs(normalized):
        normalized = os.path.splitdrive(normalized)[1].lstrip(os.sep)
    return Path(backup_dir) / normalized


def _backup_paths(op_id: str, paths: list) -> str:
    backup_dir = os.path.join(ROLLBACK_DIR, op_id, "backup")
    os.makedirs(backup_dir, exist_ok=True)
    for raw_path in paths:
        src = Path(raw_path)
        dest = _dest_for(backup_dir, raw_path)
        if not src.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest)
    return backup_dir


def _restore_paths(backup_dir: str, paths: list) -> None:
    for raw_path in paths:
        src = _dest_for(backup_dir, raw_path)
        dest = Path(raw_path)
        if not src.exists():
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)


def _write_manifest(manifest: dict) -> None:
    os.makedirs(ROLLBACK_DIR, exist_ok=True)
    with open(MANIFEST_PATH, "w") as f:
        json.dump(manifest, f, indent=2)


def _read_manifest(op_id: Optional[str] = None) -> Optional[dict]:
    path = MANIFEST_PATH if op_id is None else os.path.join(ARCHIVE_DIR, f"{op_id}.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def _archive_manifest(manifest: dict) -> None:
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    archive_path = os.path.join(ARCHIVE_DIR, f"{manifest['op_id']}.json")
    with open(archive_path, "w") as f:
        json.dump(manifest, f, indent=2)
    if os.path.exists(MANIFEST_PATH):
        os.remove(MANIFEST_PATH)


def _git_head_sha() -> Optional[str]:
    result = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    if result is None or result.returncode != 0:
        return None
    return result.stdout.strip()


def _git_dirty() -> bool:
    result = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
    if result is None:
        return False
    return bool(result.stdout.strip())


def _operation_owned(path: str, outputs: list) -> bool:
    """Return whether ``path`` is an operation output or the rollback backup."""
    norm = os.path.normpath(path)
    rollback_dir = os.path.normpath(os.path.join(".synlynk", "rollback"))
    if norm == rollback_dir or norm.startswith(rollback_dir + os.sep):
        return True
    return any(norm == output or norm.startswith(output + os.sep) for output in outputs)


def _dir_contains_owned(path: str, outputs: list) -> bool:
    """Return whether a collapsed status directory holds an owned path."""
    norm = os.path.normpath(path)
    if _operation_owned(norm, outputs):
        return True
    rollback_dir = os.path.normpath(os.path.join(".synlynk", "rollback"))
    if (
        (rollback_dir == norm or rollback_dir.startswith(norm + os.sep))
        and os.path.isdir(rollback_dir)
    ):
        return True
    return any(
        output == norm or output.startswith(norm + os.sep)
        for output in outputs
    )


def _dir_contains_harness_temp_path(path: str) -> bool:
    """Return whether a collapsed status directory contains harness temp files."""
    for dirpath, dirnames, _filenames in os.walk(path):
        if _is_harness_temp_path(dirpath):
            return True
        if any(_is_harness_temp_path(os.path.join(dirpath, name)) for name in dirnames):
            return True
    return False


def _expand_owned_directory(path: str, outputs: list) -> list:
    """List stashable children of a directory that also holds owned paths.

    ``git status`` reports an untracked directory as one line, for example
    ``?? .synlynk/``. Stashing that directory also stashes the operation's
    outputs and the rollback backup created inside it. Those files are
    recreated during the operation, and ``git stash pop`` then refuses to
    restore them.
    """
    kept = []
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [
            name for name in dirnames
            if not _operation_owned(os.path.join(dirpath, name), outputs)
        ]
        for name in filenames:
            full = os.path.normpath(os.path.join(dirpath, name))
            if _operation_owned(full, outputs):
                continue
            if full.endswith(("-shm", "-wal", ".lock")):
                continue
            if os.path.basename(full).startswith(".sentinel-"):
                continue
            if _is_harness_temp_path(full):
                continue
            if os.path.exists(full):
                kept.append(full)
    return kept


def _is_harness_temp_path(path: str) -> bool:
    """Check if a path is under an ephemeral harness temp directory.

    Harness discovery and execution processes (codex, agy, grok, claude)
    write temporary files to directories like .codex/tmp/, .agy/tmp/, etc.
    These should not be stashed as they conflict when restored.
    """
    norm = os.path.normpath(path)
    harness_temp_patterns = (
        ".codex/tmp/",
        ".agy/tmp/",
        ".grok/tmp/",
        ".claude/tmp/",
    )
    return any(
        norm == pattern.rstrip("/") or norm.startswith(pattern)
        for pattern in harness_temp_patterns
    )


def _stash_paths(untracked_paths: list) -> list:
    """Return dirty paths except files owned by the operation.

    Supplying explicit dirty paths avoids making git expand ``.`` while
    SQLite is creating ignored WAL/SHM files under the central runtime tree.
    """
    result = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True
    )
    if result is None or result.returncode != 0:
        return []
    outputs = [os.path.normpath(str(path)) for path in untracked_paths]
    paths = []
    for line in result.stdout.splitlines():
        if len(line) < 4:
            continue
        status = line[:2]
        path = line[3:]
        if " -> " in path:
            path = path.rsplit(" -> ", 1)[-1]
        path = os.path.normpath(path)
        if _operation_owned(path, outputs):
            continue
        # SQLite creates these transient sidecars while a database is open.
        # They can disappear between `git status` and `git stash`, which makes
        # an explicit pathspec fail with "does not match index".
        if path.endswith(("-shm", "-wal", ".lock")):
            continue
        # Sentinel alerts are written through a temporary `.sentinel-*` file
        # before being atomically renamed into place.  The temporary file can
        # disappear between `git status` and `git stash` for the same reason.
        if os.path.basename(path).startswith(".sentinel-"):
            continue
        # Harness temp directories contain ephemeral probe/cache files that
        # conflict when restoring the stash after the operation completes.
        if _is_harness_temp_path(path):
            continue
        # A missing untracked path may have disappeared before we invoke
        # stash.  Keep missing tracked paths, especially deletions, in the
        # pathspec so the stash can preserve them across a rollback.
        if not os.path.exists(path) and status == "??":
            continue
        entries = [path]
        workspace_lock = os.path.normpath(os.path.join(
            ".synlynk", "workspaces", "sentinel.md.lock"
        ))
        if os.path.isdir(path) and (
            _dir_contains_owned(path, outputs)
            or _dir_contains_harness_temp_path(path)
            or workspace_lock.startswith(path + os.sep)
        ):
            entries = _expand_owned_directory(path, outputs)
        for entry in entries:
            if entry not in paths:
                paths.append(entry)
    return paths


def _stash_dirty_paths(stash_ref: str, untracked_paths: list) -> None:
    """Stash dirty paths while coordinating with workspace sentinel writers."""
    workspace_sentinel = os.path.join(".synlynk", "workspaces", "sentinel.md")
    if os.path.isdir(os.path.dirname(workspace_sentinel)):
        # The sentinel writer atomically replaces this file under the same
        # advisory lock. Hold it across status and stash so git cannot observe
        # one version and remove another while saving untracked files.
        from synlynk.sentinel import _sentinel_file_lock

        with _sentinel_file_lock(workspace_sentinel):
            _stash_dirty_paths_locked(stash_ref, untracked_paths)
    else:
        _stash_dirty_paths_locked(stash_ref, untracked_paths)


def _stash_dirty_paths_locked(stash_ref: str, untracked_paths: list) -> None:
    """Retry once if an unrelated path vanishes during the stash."""
    stash_paths = _stash_paths(untracked_paths)
    if not stash_paths:
        return
    command = ["git", "stash", "push", "-u", "-m", stash_ref, "--", *stash_paths]
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError:
        surviving_paths = _stash_paths(untracked_paths)
        if surviving_paths == stash_paths:
            raise
        if surviving_paths:
            subprocess.run(
                ["git", "stash", "push", "-u", "-m", stash_ref, "--", *surviving_paths],
                check=True,
            )


def _pop_stash(stash_ref: str, op_type: Optional[str] = None, fatal: bool = True) -> None:
    """Pop stash by ref. If fatal=False and op_type is 'init', print warning instead of raising."""
    listing = subprocess.run(["git", "stash", "list"], capture_output=True, text=True)
    if listing is None or listing.returncode != 0:
        return
    for line in listing.stdout.splitlines():
        if stash_ref in line:
            stash_id = line.split(":", 1)[0]
            popped = subprocess.run(
                ["git", "stash", "pop", stash_id],
                capture_output=True,
                text=True,
            )
            if popped.returncode != 0:
                detail = (popped.stderr or popped.stdout or "").strip()
                error_msg = f"git stash pop failed for {stash_id}: {detail}"
                if not fatal and op_type == "init":
                    print(f"  {_YELLOW}⚠ {error_msg}{_RESET}")
                    print(f"  {_DIM}Your working tree state may be incomplete. "
                          f"Run 'git status' to verify and 'synlynk rollback --last' to restore if needed.{_RESET}")
                else:
                    raise RuntimeError(error_msg)
            break


def restore_leg1(manifest: dict) -> None:
    sha = manifest.get("checkpoint_sha")
    if sha:
        subprocess.run(["git", "reset", "--hard", sha], check=True)
    pop_error = None
    stash_ref = manifest.get("stash_ref")
    if stash_ref:
        try:
            _pop_stash(stash_ref)
        except RuntimeError as exc:
            pop_error = exc
    if manifest.get("backup_dir"):
        _restore_paths(manifest["backup_dir"], manifest.get("untracked_paths", []))
    _archive_manifest(manifest)
    if pop_error is not None:
        raise pop_error


@contextlib.contextmanager
def rollback_checkpoint(op_type: str, untracked_paths: Optional[list] = None):
    """Leg 1: repo checkpoint wrapping init()/cmd_migrate().

    Records the pre-op HEAD SHA (auto-stashing a dirty tree first) and backs up
    untracked_paths before yielding.
    On any exception raised inside the `with` block, restores the repo and
    untracked paths to their pre-op state, then re-raises.
    On success, pops the auto-stash back (if one was created) so a dirty
    pre-op working tree is left exactly as it was. The manifest is left at
    MANIFEST_PATH (not archived) so `synlynk rollback --last` can still act
    on it.
    """
    untracked_paths = untracked_paths or []
    op_id = _new_op_id()
    backup_dir = _backup_paths(op_id, untracked_paths)
    stash_ref = None
    # `git stash` cannot operate before the repository has its initial
    # commit. Init is intentionally supported in a freshly-created repo, so
    # rely on the explicit output backups in that case and skip auto-stashing.
    if _git_dirty() and _git_head_sha():
        stash_ref = f"synlynk-rollback-{op_id}"
        # untracked_paths are the op's own outputs (already covered by the
        # _backup_paths/_restore_paths mechanism above) — exclude them from
        # the auto-stash so popping the stash back on success doesn't clobber
        # what the op just wrote. Paths already covered by .gitignore (e.g.
        # anything under .synlynk/) must NOT get an explicit `:!` exclude
        # pathspec — git treats an exclude pathspec pointing at an ignored
        # path as an attempt to add an ignored file and aborts with exit 1,
        # even though the stash itself already succeeded.
        try:
            _stash_dirty_paths(stash_ref, untracked_paths)
        except subprocess.CalledProcessError:
            shutil.rmtree(backup_dir, ignore_errors=True)
            raise
    checkpoint_sha = _git_head_sha()
    manifest = {
        "op_id": op_id,
        "op_type": op_type,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checkpoint_sha": checkpoint_sha,
        "stash_ref": stash_ref,
        "backup_dir": backup_dir,
        "untracked_paths": untracked_paths,
    }
    _write_manifest(manifest)
    try:
        yield manifest
    except BaseException as exc:
        try:
            restore_leg1(manifest)
        except Exception as restore_exc:
            raise restore_exc from exc
        raise
    else:
        if stash_ref:
            _pop_stash(stash_ref, op_type=op_type, fatal=(op_type != "init"))


_SCRIPT_INSTALL_PATHS = ("~/.synlynk/bin", "~/.synlynk/lib")


def restore_leg2(manifest: dict) -> None:
    install_type = manifest.get("install_type")
    old_version = manifest.get("previous_version")
    if install_type == "pipx" and old_version:
        subprocess.run(
            [
                "pipx",
                "install",
                f"git+https://github.com/nikhilsoman/synlynk@v{old_version}",
                "--force",
            ]
        )
    elif install_type == "standalone_venv":
        from synlynk.standalone_venv import rollback_standalone_release

        rollback_standalone_release()
    elif install_type == "script" and manifest.get("backup_dir"):
        _restore_paths(
            manifest["backup_dir"],
            [os.path.expanduser(p) for p in _SCRIPT_INSTALL_PATHS],
        )
    _archive_manifest(manifest)


@contextlib.contextmanager
def rollback_checkpoint_upgrade(current_version: str, install_type: str):
    """Leg 2: install-location snapshot wrapping _run_upgrade().

    upgrade() never touches the git repo, so this does not use Leg 1 at all.
    pipx installs roll back by reinstalling the recorded old version tag;
    script installs additionally snapshot ~/.synlynk/{bin,lib} since there is
    no version-pinned reinstall path for that install type.
    """
    op_id = _new_op_id()
    backup_dir = None
    if install_type == "script":
        backup_dir = _backup_paths(
            op_id, [os.path.expanduser(p) for p in _SCRIPT_INSTALL_PATHS]
        )
    manifest = {
        "op_id": op_id,
        "op_type": "upgrade",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "previous_version": current_version,
        "install_type": install_type,
        "backup_dir": backup_dir,
    }
    _write_manifest(manifest)
    try:
        yield manifest
    except BaseException:
        restore_leg2(manifest)
        raise


def cmd_rollback(last: bool = False, op_id: Optional[str] = None, clear: bool = False) -> None:
    manifest = _read_manifest(op_id=op_id) if op_id else _read_manifest()
    if manifest is None:
        print("  No rollback checkpoint found for this session.")
        return
    if clear:
        _archive_manifest(manifest)
        print(f"  ✓ Cleared checkpoint {manifest['op_id']} ({manifest['op_type']}) without restoring")
        return
    if manifest["op_type"] in ("init", "migrate"):
        restore_leg1(manifest)
    else:
        restore_leg2(manifest)
    print(f"  ✓ Rolled back {manifest['op_type']} checkpoint {manifest['op_id']}")
