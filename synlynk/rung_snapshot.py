"""Rung-0 workspace snapshot: read-only inventory + restorable backup.

Implements rung 0 of the T10/T11 risk-ordered autonomy ladder (gh:#6470):
read-only inventory (what is installed, versions, state size, in-flight
work) that never writes to the target, plus a backup that lives outside
the target and can restore it. Restores are dry-run plans unless the
caller passes ``apply=True`` (the explicit gate before the first write).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path

STATE_FILENAMES = ("state.db",)
CONFIG_REL_PATHS = (
    Path(".synlynk/state.db"),
    Path(".synlynk/config.json"),
    Path(".synlynk/workspace.json"),
    Path("state.db"),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(argv: list[str], cwd: Path) -> str | None:
    # Rung 0 inventory never writes to the target: refuse the optional
    # index lock so read-only probes cannot refresh .git/index.
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        result = subprocess.run(
            argv,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def _versions() -> dict:
    from synlynk._constants import VERSION

    git_version = None
    git = shutil.which("git")
    if git:
        out = _run([git, "--version"], Path.cwd())
        git_version = out.strip() if out else None
    return {
        "synlynk": VERSION,
        "python": platform.python_version(),
        "git": git_version,
        "sqlite": sqlite3.sqlite_version,
    }


def _installed(target: Path) -> dict:
    return {
        "config": (target / ".synlynk" / "config.json").is_file()
        or (target / ".synlynk" / "workspace.json").is_file(),
        "state_db": (target / ".synlynk" / "state.db").is_file()
        or (target / "state.db").is_file(),
    }


def _row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    for (name,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ):
        counts[name] = int(conn.execute(f' SELECT COUNT(*) FROM "{name}"').fetchone()[0])
    return counts


def _connect_source_ro(path: Path, timeout: float = 5.0) -> sqlite3.Connection:
    """Open a read-only connection that never creates WAL sidecars.

    ``mode=ro`` alone still lets SQLite create ``-wal``/``-shm`` next to a
    quiescent WAL database. When no ``-wal`` file exists there are no
    committed frames to miss, so open immutable; when one exists, open
    normally so committed WAL frames stay visible.
    """
    resolved = path.resolve()
    if not Path(f"{resolved}-wal").exists():
        return sqlite3.connect(
            f"file:{resolved}?mode=ro&immutable=1", uri=True, timeout=timeout
        )
    return sqlite3.connect(f"file:{resolved}?mode=ro", uri=True, timeout=timeout)


def _describe_state_db(path: Path, label: str) -> dict:
    """Describe one state.db over a read-only connection; never writes."""
    conn = _connect_source_ro(path)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        user_version = conn.execute("PRAGMA user_version").fetchone()[0]
        page_count = conn.execute("PRAGMA page_count").fetchone()[0]
        rows = _row_counts(conn)
    finally:
        conn.close()
    stat = path.stat()
    return {
        "path": label,
        "size_bytes": stat.st_size,
        "sha256": _sha256(path),
        "integrity_check": integrity,
        "user_version": user_version,
        "page_count": page_count,
        "row_counts": rows,
        "sidecars": {
            suffix: Path(f"{path}{suffix}").is_file()
            for suffix in ("-wal", "-shm", "-journal")
        },
    }


def _inflight(target: Path) -> dict:
    """In-flight work via read-only git probes and a read-only story count."""
    git = shutil.which("git")
    is_repo = False
    dirty_count = 0
    worktree_count = 0
    if git:
        is_repo = (
            _run(
                [git, "--no-optional-locks", "-C", str(target), "rev-parse", "--git-dir"],
                target,
            )
            is not None
        )
        if is_repo:
            status = _run(
                [git, "--no-optional-locks", "-C", str(target), "status", "--porcelain"],
                target,
            )
            if status:
                dirty_count = len(status.splitlines())
            wt = _run(
                [git, "--no-optional-locks", "-C", str(target), "worktree", "list", "--porcelain"],
                target,
            )
            if wt:
                worktree_count = sum(line.startswith("worktree ") for line in wt.splitlines())
    open_stories: int | None = None
    for rel in (Path(".synlynk/state.db"), Path("state.db")):
        db = target / rel
        if db.is_file():
            try:
                conn = _connect_source_ro(db)
                try:
                    tables = {
                        row[0]
                        for row in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        )
                    }
                    if "stories" in tables:
                        cols = {row[1] for row in conn.execute("PRAGMA table_info(stories)")}
                        if "status" in cols:
                            open_stories = int(
                                conn.execute(
                                    "SELECT COUNT(*) FROM stories WHERE status NOT IN ('done', 'closed', 'merged')"
                                ).fetchone()[0]
                            )
                        else:
                            open_stories = int(
                                conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
                            )
                finally:
                    conn.close()
            except Exception:
                open_stories = None
            break
    return {
        "is_git_repo": is_repo,
        "dirty_count": dirty_count,
        "worktree_count": worktree_count,
        "open_stories": open_stories,
    }


def collect_snapshot(target: str | Path = ".") -> dict:
    """Collect a read-only inventory of a workspace; writes nothing."""
    resolved = Path(target).expanduser().resolve()
    if not resolved.is_dir():
        raise FileNotFoundError("workspace target not found")
    state: list[dict] = []
    for rel in (Path(".synlynk/state.db"), Path("state.db")):
        db = resolved / rel
        if db.is_file():
            state.append(_describe_state_db(db, rel.as_posix()))
    return {
        "format": 1,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "target": "<workspace>",
        "versions": _versions(),
        "installed": _installed(resolved),
        "state": state,
        "inflight": _inflight(resolved),
    }


def _assert_outside_target(target: Path, backup_dir: Path) -> Path:
    resolved_target = target.expanduser().resolve()
    resolved_backup = backup_dir.expanduser().resolve()
    if resolved_backup == resolved_target or resolved_target in resolved_backup.parents:
        raise ValueError("backup_dir must live outside the target")
    return resolved_backup


def _backup_destination(root: Path, rel: Path) -> Path:
    path = root / rel
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"backup destination redirects: {rel}")
    if not path.resolve().is_relative_to(root):
        raise ValueError(f"backup destination redirects: {rel}")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError(f"backup destination must be an unshared regular file: {rel}")
    return path


def create_backup(target: str | Path = ".", backup_dir: str | Path = "backups") -> dict:
    """Back up state + config outside the target; never writes to the target."""
    resolved_target = Path(target).expanduser().resolve()
    if not resolved_target.is_dir():
        raise FileNotFoundError("workspace target not found")
    destination = _assert_outside_target(resolved_target, Path(backup_dir))
    destination.mkdir(parents=True, exist_ok=True)

    manifest_path = _backup_destination(destination, Path("manifest.json"))
    artifacts = [rel for rel in CONFIG_REL_PATHS if (resolved_target / rel).is_file()]
    destinations = {rel: _backup_destination(destination, rel) for rel in artifacts}
    for rel in artifacts:
        if rel.suffix == ".db":
            for suffix in ("-wal", "-shm", "-journal"):
                _backup_destination(destination, Path(f"{rel}{suffix}"))

    files: list[dict] = []
    for rel, dest in destinations.items():
        source = resolved_target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        metadata = {}
        if source.suffix == ".db":
            src_conn = _connect_source_ro(source, timeout=30.0)
            dst_conn = sqlite3.connect(str(dest), timeout=30.0)
            try:
                src_conn.backup(dst_conn)
                dst_conn.commit()
                # Read the mode back from the backup copy: the backup
                # preserves the source's persistent journal mode, while an
                # immutable source connection always reports "delete".
                metadata["journal_mode"] = dst_conn.execute(
                    "PRAGMA journal_mode"
                ).fetchone()[0]
                integrity = dst_conn.execute("PRAGMA integrity_check").fetchone()[0]
                if integrity != "ok":
                    raise sqlite3.DatabaseError(
                        f"backup failed integrity_check: {rel}"
                    )
                dst_conn.execute("PRAGMA journal_mode=DELETE")
                dst_conn.commit()
            finally:
                dst_conn.close()
                src_conn.close()
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = Path(f"{dest}{suffix}")
                if sidecar.exists():
                    sidecar.unlink()
        else:
            shutil.copy2(source, dest)
        files.append(
            {
                "rel": rel.as_posix(),
                "sha256": _sha256(dest),
                "size_bytes": dest.stat().st_size,
                **metadata,
            }
        )
    if not files:
        raise FileNotFoundError("nothing to back up under the workspace")
    manifest = {
        "format": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": "<workspace>",
        "backup_dir": "<backup>",
        "manifest": "manifest.json",
        "files": files,
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def verify_backup(backup_dir: str | Path) -> dict:
    """Verify a backup's checksums and SQLite integrity; writes nothing."""
    destination = Path(backup_dir).expanduser().resolve()
    manifest_path = destination / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("backup manifest not found: manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checked: list[dict] = []
    for entry in manifest.get("files", []):
        rel = entry["rel"]
        if rel not in {path.as_posix() for path in CONFIG_REL_PATHS}:
            raise ValueError("unexpected artifact in backup manifest")
        path = destination / rel
        if not path.is_file():
            raise FileNotFoundError(f"backup file missing: {rel}")
        digest = _sha256(path)
        ok = digest == entry.get("sha256")
        if not ok:
            raise ValueError(f"backup file checksum mismatch: {rel}")
        integrity: str | None = None
        if path.suffix == ".db":
            try:
                conn = sqlite3.connect(
                    f"file:{path.resolve()}?mode=ro", uri=True, timeout=30.0
                )
                try:
                    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise ValueError(f"backup database unreadable: {rel}") from exc
            if integrity != "ok":
                raise ValueError(f"backup database failed integrity_check: {rel}")
        checked.append(
            {"rel": entry["rel"], "sha256_ok": True, "integrity_check": integrity}
        )
    return {
        "backup_dir": "<backup>",
        "integrity_check": "ok",
        "files": checked,
    }


def restore_backup(
    backup_dir: str | Path, target: str | Path = ".", *, apply: bool = False
) -> dict:
    """Plan (default) or apply a restore of a backup into the target."""
    destination = Path(backup_dir).expanduser().resolve()
    resolved_target = Path(target).expanduser().resolve()
    evidence = verify_backup(destination)
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    would_restore = [entry["rel"] for entry in manifest.get("files", [])]
    if not apply:
        return {
            "dry_run": True,
            "restored": [],
            "would_restore": would_restore,
            "verified": evidence,
        }
    if not resolved_target.is_dir():
        raise FileNotFoundError("workspace target not found")
    restored: list[str] = []
    with ExitStack() as connections:
        existing = {}
        for rel in would_restore:
            dest = resolved_target / rel
            if dest.suffix == ".db" and dest.is_file():
                conn = connections.enter_context(closing(sqlite3.connect(dest, timeout=0)))
                # Keep the exclusive lock after COMMIT so a daemon cannot
                # reopen the database between the check and the backup.
                conn.execute("PRAGMA locking_mode=EXCLUSIVE")
                conn.execute("BEGIN EXCLUSIVE")
                conn.commit()
                existing[dest] = conn

        for entry in manifest.get("files", []):
            source = destination / entry["rel"]
            dest = resolved_target / entry["rel"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.suffix == ".db":
                dst_conn = existing.get(dest)
                if dst_conn is None:
                    dst_conn = connections.enter_context(closing(sqlite3.connect(dest)))
                with closing(
                    _connect_source_ro(source, timeout=30.0)
                ) as src_conn:
                    mode = entry.get("journal_mode")
                    if mode is None:
                        mode = src_conn.execute("PRAGMA journal_mode").fetchone()[0]
                    if mode not in {"delete", "wal", "truncate", "persist", "memory", "off"}:
                        raise ValueError(f"unsupported SQLite journal mode: {mode}")
                    # Copy while the destination is in DELETE mode: SQLite
                    # pins the page size of an already-WAL destination and
                    # raises OperationalError on backup() when page sizes differ.
                    if (
                        dst_conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
                        != "delete"
                    ):
                        raise sqlite3.OperationalError(
                            f"could not switch {dest} to DELETE journal mode before restore"
                        )
                    src_conn.backup(dst_conn)
                    dst_conn.commit()
                    actual_mode = dst_conn.execute(
                        f"PRAGMA journal_mode={mode}"
                    ).fetchone()[0]
                    if actual_mode != mode:
                        raise sqlite3.OperationalError(f"could not set journal mode on {dest}")
                    dst_conn.commit()
                if dst_conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise sqlite3.DatabaseError(f"restore failed integrity_check: {dest}")
            else:
                shutil.copy2(source, dest)
            restored.append(entry["rel"])
    final: list[dict] = []
    for rel in restored:
        dest = resolved_target / rel
        final.append({"rel": rel, "sha256": _sha256(dest)})
    return {
        "dry_run": False,
        "restored": restored,
        "would_restore": [],
        "verified": evidence,
        "final": final,
    }


def cmd_snapshot_inventory(target: str = ".", json_output: bool = False) -> int:
    snap = collect_snapshot(target)
    if json_output:
        print(json.dumps(snap, indent=2, sort_keys=True))
    else:
        print(f"target: {snap['target']}")
        print(f"synlynk: {snap['versions']['synlynk']}")
        print(f"python: {snap['versions']['python']}")
        print(f"git: {snap['versions'].get('git') or 'not found'}")
        print(f"config: {'present' if snap['installed']['config'] else 'absent'}")
        print(f"state_db: {'present' if snap['installed']['state_db'] else 'absent'}")
        for entry in snap["state"]:
            print(
                f"state: {entry['path']} size={entry['size_bytes']} "
                f"integrity={entry['integrity_check']} rows={entry['row_counts']}"
            )
        inflight = snap["inflight"]
        print(
            f"in-flight: dirty={inflight['dirty_count']} "
            f"worktrees={inflight['worktree_count']} "
            f"open_stories={inflight['open_stories']}"
        )
    return 0


def cmd_snapshot_backup(
    target: str = ".", backup_dir: str = "backups", *, json_output: bool = False
) -> int:
    manifest = create_backup(target, backup_dir)
    if json_output:
        print(json.dumps(manifest, indent=2, sort_keys=True))
        return 0
    print(f"  ✓ Backup created: {manifest['backup_dir']}")
    print(f"  ✓ Manifest: {manifest['manifest']}")
    print(f"  ✓ Files: {len(manifest['files'])}")
    return 0


def cmd_snapshot_verify(backup_dir: str) -> int:
    evidence = verify_backup(backup_dir)
    print(f"  ✓ Backup verified: {evidence['backup_dir']}")
    print(f"  ✓ Integrity: {evidence['integrity_check']}")
    print(f"  ✓ Files: {len(evidence['files'])}")
    return 0


def cmd_snapshot_restore(
    backup_dir: str, target: str = ".", apply: bool = False, *, json_output: bool = False
) -> int:
    result = restore_backup(backup_dir, target, apply=apply)
    if json_output:
        print(json.dumps(result, indent=2, sort_keys=True))
    elif result["dry_run"]:
        print("  ! Dry run: nothing written (re-run with --apply to restore)")
        for rel in result["would_restore"]:
            print(f"  - would restore: {rel}")
    else:
        print(f"  ✓ Restored {len(result['restored'])} file(s) into the workspace")
        for rel in result["restored"]:
            print(f"  - restored: {rel}")
    return 0


__all__ = [
    "collect_snapshot",
    "create_backup",
    "restore_backup",
    "verify_backup",
    "cmd_snapshot_inventory",
    "cmd_snapshot_backup",
    "cmd_snapshot_verify",
    "cmd_snapshot_restore",
]
