"""Migration 67: eval_change_event table and trace indexes."""

import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.migrations import runner


@pytest.mark.parametrize("upgrade", [False, True])
def test_eval_framework_migration_creates_change_event_and_indexes(
    tmp_path, monkeypatch, upgrade
):
    with closing(sqlite3.connect(tmp_path / "state.db")) as conn:
        if upgrade:
            with monkeypatch.context() as patch:
                patch.setattr(
                    runner,
                    "MIGRATIONS",
                    [m for m in runner.MIGRATIONS if m.version <= 66],
                )
                _migrate_db(conn)
            assert conn.execute("PRAGMA user_version").fetchone() == (66,)
            conn.execute(
                """INSERT INTO eval_stage_event (
                    story_id, stage, ts, source, initiator
                ) VALUES ('story-keep', 'merged', '2026-12-28T00:00:00Z', 'daemon_jobs', 'daemon')"""
            )
            conn.commit()

        _migrate_db(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 67

        cols = {
            row[1]: (row[2], row[3])
            for row in conn.execute("PRAGMA table_info(eval_change_event)")
        }
        assert cols == {
            "id": ("TEXT", 1),
            "ts": ("TEXT", 1),
            "kind": ("TEXT", 1),
            "ref": ("TEXT", 0),
            "attrs_json": ("TEXT", 1),
            "dedupe_key": ("TEXT", 1),
        }

        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            )
        }
        assert "idx_eval_change_event_ts" in indexes
        assert "idx_eval_stage_event_story_ts" in indexes
        assert "idx_eval_stage_event_stage_ts" in indexes

        if upgrade:
            rows = conn.execute(
                "SELECT story_id FROM eval_stage_event"
            ).fetchall()
            assert rows == [("story-keep",)]

        # Unique dedupe_key constraint
        conn.execute(
            """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
               VALUES ('chg-1', '2026-12-29T00:00:00Z', 'pr_merged', 'pr#1', '{}', 'pr:1')"""
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
                   VALUES ('chg-2', '2026-12-29T00:00:00Z', 'pr_merged', 'pr#1', '{}', 'pr:1')"""
            )
        conn.rollback()

        # Re-running migration is a no-op
        before = list(conn.iterdump())
        runner.run_pending_migrations(conn)
        runner.M0067.up(conn)
        assert list(conn.iterdump()) == before
