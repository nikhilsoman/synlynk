"""Rung-0 snapshot: read-only inventory + restorable backup (gh:#6470).

TDD contract: inventory never writes to the target; backup lives outside
the target; restore is dry-run unless explicitly applied.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from synlynk.rung_snapshot import (
    collect_snapshot,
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
    before_tree = sorted(p.relative_to(target).as_posix() for p in target.rglob("*"))

    snap = collect_snapshot(target)

    assert db.read_bytes() == before
    assert sorted(p.relative_to(target).as_posix() for p in target.rglob("*")) == before_tree
    assert snap["target"] == str(target.resolve())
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
    assert "notes.txt" in snap["inflight"]["dirty_files"]
    assert snap["inflight"]["is_git_repo"] is True


def test_inventory_missing_state_db_reports_absent_without_writing(tmp_path):
    target = tmp_path / "empty-ws"
    (target / ".synlynk").mkdir(parents=True)
    snap = collect_snapshot(target)
    assert snap["installed"]["state_db"] is False
    assert snap["state"] == []


def test_backup_lives_outside_target_and_verifies(tmp_path):
    target = _make_target(tmp_path)
    before = sorted(p.relative_to(target).as_posix() for p in target.rglob("*"))
    backup_dir = tmp_path / "backups" / "rung0"

    manifest = create_backup(target, backup_dir)

    assert sorted(p.relative_to(target).as_posix() for p in target.rglob("*")) == before
    assert Path(manifest["manifest"]).is_file()
    assert Path(manifest["backup_dir"]).resolve() == backup_dir.resolve()
    evidence = verify_backup(backup_dir)
    assert evidence["integrity_check"] == "ok"
    assert evidence["files"]
    for entry in evidence["files"]:
        assert entry["sha256_ok"] is True


def test_backup_refuses_destination_inside_target(tmp_path):
    target = _make_target(tmp_path)
    with pytest.raises(ValueError, match="outside the target"):
        create_backup(target, target / ".synlynk" / "backups")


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
