"""Rung-0 snapshot: read-only inventory + restorable backup (gh:#6470).

TDD contract: inventory never writes to the target; backup lives outside
the target; restore is dry-run unless explicitly applied.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from synlynk.rung_snapshot import (
    collect_snapshot,
    cmd_snapshot_backup,
    cmd_snapshot_inventory,
    cmd_snapshot_restore,
    create_backup,
    restore_backup,
    verify_backup,
)


def _make_state_db(path: Path, stories: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT)")
    for i in range(stories):
        conn.execute(
            "INSERT INTO stories (story_id, title) VALUES (?, ?)",
            (f"s-{i}", f"story {i}"),
        )
    conn.commit()
    conn.close()


def _tree_snapshot(target: Path) -> dict[str, bytes | None]:
    """Capture fixture bytes, including the Git index and stable metadata."""
    entries: dict[str, bytes | None] = {}
    for path in target.rglob("*"):
        rel = path.relative_to(target).as_posix()
        # Git maintenance can add or repack objects and create transient locks.
        if rel.startswith(".git/objects/") or (
            rel.startswith(".git/") and path.name.endswith(".lock")
        ):
            continue
        entries[rel] = path.read_bytes() if path.is_file() else None
    return entries


def _make_target(root: Path) -> Path:
    target = root / "workspace"
    (target / ".synlynk").mkdir(parents=True)
    (target / ".synlynk" / "config.json").write_text(
        json.dumps({"identity_slug": "tier-a-legacy"}) + "\n", encoding="utf-8"
    )
    _make_state_db(target / ".synlynk" / "state.db")
    subprocess.run(["git", "init", "-q", str(target)], check=True)
    subprocess.run(
        ["git", "-C", str(target), "config", "user.email", "t@t.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(target), "config", "user.name", "t"], check=True
    )
    (target / "notes.txt").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(target), "commit", "-qm", "init"], check=True
    )
    (target / "notes.txt").write_text("hello dirty\n", encoding="utf-8")
    return target


def test_inventory_is_read_only_and_records_versions_state_and_inflight(tmp_path):
    target = _make_target(tmp_path)
    db = target / ".synlynk" / "state.db"
    before = db.read_bytes()
    before_tree = _tree_snapshot(target)

    snap = collect_snapshot(target)

    assert db.read_bytes() == before
    assert _tree_snapshot(target) == before_tree
    assert snap["target"] == "<workspace>"
    assert snap["versions"]["synlynk"]
    assert snap["versions"]["python"]
    assert snap["versions"]["git"]
    assert snap["installed"]["config"] is True
    assert snap["installed"]["state_db"] is True
    state_entries = snap["state"]
    assert len(state_entries) == 1
    assert state_entries[0]["size_bytes"] > 0
    assert state_entries[0]["integrity_check"] == "ok"
    assert state_entries[0]["row_counts"]["stories"] == 2
    assert snap["inflight"]["dirty_count"] == 1
    assert snap["inflight"]["is_git_repo"] is True


def test_inventory_git_status_leaves_index_untouched(tmp_path):
    target = _make_target(tmp_path)
    probe = target / "probe.txt"
    probe.write_text("probe\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(target), "add", "probe.txt"], check=True)
    # Recreate with identical bytes but a fresh stat entry: a locking
    # status probe would refresh the cached stat in .git/index.
    probe.unlink()
    probe.write_text("probe\n", encoding="utf-8")
    stat = probe.stat()
    os.utime(probe, (stat.st_atime, stat.st_mtime + 10))
    index = target / ".git" / "index"
    before = index.read_bytes()

    snap = collect_snapshot(target)

    assert index.read_bytes() == before
    assert snap["inflight"]["is_git_repo"] is True


def test_inventory_missing_state_db_reports_absent_without_writing(tmp_path):
    target = tmp_path / "empty-ws"
    (target / ".synlynk").mkdir(parents=True)
    snap = collect_snapshot(target)
    assert snap["installed"]["state_db"] is False
    assert snap["state"] == []


def test_backup_lives_outside_target_and_verifies(tmp_path):
    target = _make_target(tmp_path)
    before = _tree_snapshot(target)
    backup_dir = tmp_path / "backups" / "rung0"

    manifest = create_backup(target, backup_dir)

    assert _tree_snapshot(target) == before
    assert (backup_dir / manifest["manifest"]).is_file()
    evidence = verify_backup(backup_dir)
    assert evidence["integrity_check"] == "ok"
    assert evidence["files"]
    for entry in evidence["files"]:
        assert entry["sha256_ok"] is True


def test_backup_refuses_destination_inside_target(tmp_path):
    target = _make_target(tmp_path)
    with pytest.raises(ValueError, match="outside the target"):
        create_backup(target, target / ".synlynk" / "backups")


@pytest.mark.parametrize("redirect", [".synlynk", ".synlynk/config.json", "manifest.json"])
def test_backup_rejects_symlink_destinations(tmp_path, redirect):
    target = _make_target(tmp_path)
    backup = tmp_path / "backup"
    link = backup / redirect
    link.parent.mkdir(parents=True)
    protected = target / "notes.txt"
    link.symlink_to(target / ".synlynk" if redirect == ".synlynk" else protected)
    before = _tree_snapshot(target)

    with pytest.raises(ValueError, match="redirect"):
        create_backup(target, backup)

    assert _tree_snapshot(target) == before


@pytest.mark.parametrize("json_output", [False, True])
def test_snapshot_commands_redact_private_paths(tmp_path, capsys, json_output):
    target = _make_target(tmp_path)
    backup = tmp_path / "private-backup"
    for command, args in (
        (cmd_snapshot_inventory, (str(target),)),
        (cmd_snapshot_backup, (str(target), str(backup))),
        (cmd_snapshot_restore, (str(backup), str(target), True)),
    ):
        assert command(*args, json_output=json_output) == 0
        output = capsys.readouterr().out
        assert str(tmp_path.resolve()) not in output
        assert "notes.txt" not in output
        assert "private-backup" not in output
        if json_output:
            assert json.loads(output)


def test_verify_detects_tampered_backup(tmp_path):
    target = _make_target(tmp_path)
    backup_dir = tmp_path / "backups"
    create_backup(target, backup_dir)
    tampered = next(backup_dir.rglob("state.db"))
    with tampered.open("r+b") as handle:
        handle.seek(0)
        handle.write(b"XX")
    with pytest.raises(ValueError, match="[Cc]hecksum|integrity"):
        verify_backup(backup_dir)


def test_restore_dry_run_writes_nothing_and_apply_restores(tmp_path):
    target = _make_target(tmp_path)
    backup_dir = tmp_path / "backups"
    create_backup(target, backup_dir)
    db = target / ".synlynk" / "state.db"
    db.unlink()

    plan = restore_backup(backup_dir, target, apply=False)
    assert not db.exists()
    assert plan["would_restore"]

    result = restore_backup(backup_dir, target, apply=True)
    assert db.is_file()
    assert result["restored"]
    conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 2
    finally:
        conn.close()
    verify_backup(backup_dir)


def test_restore_refuses_open_wal_database_before_writing(tmp_path):
    target = _make_target(tmp_path)
    backup_dir = tmp_path / "backup"
    create_backup(target, backup_dir)
    config = target / ".synlynk" / "config.json"
    config.write_text("{}\n", encoding="utf-8")
    db = target / ".synlynk" / "state.db"

    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        conn.execute("DELETE FROM stories")
        conn.commit()
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            restore_backup(backup_dir, target, apply=True)
        assert conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 0
    assert config.read_text(encoding="utf-8") == "{}\n"


def test_restore_preserves_wal_over_existing_database(tmp_path):
    target = _make_target(tmp_path)
    backup_dir = tmp_path / "backup"
    db = target / ".synlynk" / "state.db"
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    create_backup(target, backup_dir)

    with closing(sqlite3.connect(db)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("DELETE FROM stories")
        conn.commit()

    restore_backup(backup_dir, target, apply=True)

    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 2


def _make_8k_wal_db(path: Path, stories: int = 2) -> None:
    if path.exists():
        path.unlink()
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{path}{suffix}")
        if sidecar.exists():
            sidecar.unlink()
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA page_size=8192")
        conn.execute("VACUUM")
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT)")
        for i in range(stories):
            conn.execute(
                "INSERT INTO stories (story_id, title) VALUES (?, ?)",
                (f"s-{i}", f"story {i}"),
            )
        conn.commit()
        assert conn.execute("PRAGMA page_size").fetchone()[0] == 8192


def test_restore_reapplies_large_page_wal_snapshot(tmp_path):
    target = _make_target(tmp_path)
    db = target / ".synlynk" / "state.db"
    _make_8k_wal_db(db)
    backup_dir = tmp_path / "backups"
    create_backup(target, backup_dir)

    # Case 1: restore to a missing database.
    db.unlink()
    restore_backup(backup_dir, target, apply=True)
    with closing(
        sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    ) as conn:
        assert conn.execute("PRAGMA page_size").fetchone()[0] == 8192
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 2

    # Case 2: restore over an existing 4096-byte-page database.
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA page_size=4096")
        conn.execute("VACUUM")
        conn.execute("DELETE FROM stories")
        conn.commit()
    restore_backup(backup_dir, target, apply=True)
    with closing(
        sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    ) as conn:
        assert conn.execute("PRAGMA page_size").fetchone()[0] == 8192
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 2


def test_restore_large_page_wal_snapshot_over_closed_wal_target(tmp_path):
    target = _make_target(tmp_path)
    db = target / ".synlynk" / "state.db"
    _make_8k_wal_db(db)
    backup_dir = tmp_path / "backups"
    create_backup(target, backup_dir)

    # Recreate target as a 4096-byte-page WAL database and close its only connection.
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA page_size=4096")
        conn.execute("VACUUM")
        assert conn.execute("PRAGMA page_size").fetchone()[0] == 4096
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        conn.execute("DELETE FROM stories")
        conn.commit()

    restore_backup(backup_dir, target, apply=True)

    with closing(
        sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    ) as conn:
        assert conn.execute("PRAGMA page_size").fetchone()[0] == 8192
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        rows = conn.execute(
            "SELECT story_id, title FROM stories ORDER BY story_id"
        ).fetchall()
        assert rows == [("s-0", "story 0"), ("s-1", "story 1")]


def test_restore_large_page_wal_snapshot_refuses_open_wal_target(tmp_path):
    target = _make_target(tmp_path)
    db = target / ".synlynk" / "state.db"
    _make_8k_wal_db(db)
    backup_dir = tmp_path / "backups"
    create_backup(target, backup_dir)

    config = target / ".synlynk" / "config.json"
    config.write_text("{}\n", encoding="utf-8")

    with closing(sqlite3.connect(db)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA page_size=4096")
        conn.execute("VACUUM")
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        conn.execute("DELETE FROM stories")
        conn.commit()
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            restore_backup(backup_dir, target, apply=True)
        assert conn.execute("PRAGMA page_size").fetchone()[0] == 4096
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 0
    assert config.read_text(encoding="utf-8") == "{}\n"


def test_inventory_quiescent_wal_writes_nothing(tmp_path):
    target = _make_target(tmp_path)
    db = target / ".synlynk" / "state.db"
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for suffix in ("-wal", "-shm"):
        assert not Path(f"{db}{suffix}").exists()
    before = db.read_bytes()
    before_tree = _tree_snapshot(target)

    snap = collect_snapshot(target)

    assert db.read_bytes() == before
    assert _tree_snapshot(target) == before_tree
    assert snap["state"][0]["row_counts"]["stories"] == 2


def test_inventory_live_wal_sees_committed_frames(tmp_path):
    target = _make_target(tmp_path)
    db = target / ".synlynk" / "state.db"
    writer = sqlite3.connect(db, timeout=30.0)
    try:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute(
            "INSERT INTO stories (story_id, title) VALUES ('s-live', 'live')"
        )
        writer.commit()
        assert Path(f"{db}-wal").is_file()

        snap = collect_snapshot(target)

        assert snap["state"][0]["row_counts"]["stories"] == 3
    finally:
        writer.close()
