"""Migration 53: eval_stage_event and eval_finding trace tables."""

import sqlite3
from contextlib import closing

import pytest

from synlynk import db
from synlynk.migrations.runner import run_pending_migrations


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    with closing(db._get_db()) as connection:
        yield connection


def test_fresh_database_creates_eval_stage_event(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 53

    columns = {
        row[1]: (row[2], row[3])
        for row in conn.execute("PRAGMA table_info(eval_stage_event)")
    }
    assert columns == {
        "story_id": ("TEXT", 1),
        "pr_number": ("INTEGER", 0),
        "job_id": ("TEXT", 0),
        "stage": ("TEXT", 1),
        "ts": ("TEXT", 1),
        "source": ("TEXT", 1),
        "initiator": ("TEXT", 1),
        "attrs_json": ("TEXT", 0),
    }


def test_fresh_database_creates_eval_finding(conn):
    info = list(conn.execute("PRAGMA table_info(eval_finding)"))
    assert {row[1]: (row[2], row[3]) for row in info} == {
        "id": ("TEXT", 1),
        "kind": ("TEXT", 1),
        "subject": ("TEXT", 1),
        "window": ("TEXT", 1),
        "evidence_json": ("TEXT", 0),
        "status": ("TEXT", 1),
        "created_at": ("TEXT", 1),
    }
    assert [row[1] for row in info if row[5]] == ["id"]


def test_stage_event_unique_key_is_story_stage_ts_source(conn):
    insert = (
        "INSERT INTO eval_stage_event (story_id, pr_number, job_id, stage, ts, "
        "source, initiator, attrs_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    )
    conn.execute(
        insert,
        ("story-1", None, None, "merged", "2026-12-25T00:00:00Z", "daemon_jobs", "daemon", None),
    )
    conn.commit()

    # Same (story, stage, ts, source) collides even with a differing payload.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            insert,
            ("story-1", 7, "job-a", "merged", "2026-12-25T00:00:00Z", "daemon_jobs", "human", "{}"),
        )
    conn.rollback()

    # A different source for the same stage and timestamp is a distinct row.
    conn.execute(
        insert,
        ("story-1", None, None, "merged", "2026-12-25T00:00:00Z", "cost_entries", "daemon", None),
    )
    conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM eval_stage_event").fetchone()[0] == 2


def test_stage_event_indexes_exist(conn):
    indexes = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'eval_stage_event'"
        )
    }
    assert "idx_eval_stage_event_story_stage" in indexes
    assert "idx_eval_stage_event_ts" in indexes


def test_finding_status_index_exists(conn):
    indexes = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'eval_finding'"
        )
    }
    assert "idx_eval_finding_status" in indexes


def test_migration_is_idempotent(conn):
    conn.execute(
        'INSERT INTO eval_finding (id, kind, subject, "window", evidence_json, '
        "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "finding-1",
            "dwell_shift",
            "stage:review_posted",
            "7d",
            "{}",
            "open",
            "2026-12-25T00:00:00Z",
        ),
    )
    conn.commit()
    history_query = "SELECT name, applied_at FROM migration_history WHERE version = 53"
    history = conn.execute(history_query).fetchall()
    assert [row[0] for row in history] == ["eval_trace_tables"]

    run_pending_migrations(conn)

    assert conn.execute("SELECT id FROM eval_finding").fetchall() == [("finding-1",)]
    assert conn.execute(history_query).fetchall() == history
