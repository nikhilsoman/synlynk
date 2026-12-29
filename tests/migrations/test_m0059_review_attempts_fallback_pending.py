"""Migration 59: add fallback_pending to review_attempts if absent."""

import sqlite3

from synlynk import db
from synlynk import review_fallback as rf
from synlynk.migrations.runner import run_pending_migrations


OLD_REVIEW_ATTEMPTS_DDL = """CREATE TABLE review_attempts (
    pr_number INTEGER NOT NULL,
    head_oid TEXT NOT NULL,
    job_id TEXT PRIMARY KEY NOT NULL,
    harness TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT
)"""


def test_old_schema_review_attempts_is_migrated_and_reconcile_runs(tmp_path, monkeypatch):
    db_path = tmp_path / "old_state.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(OLD_REVIEW_ATTEMPTS_DDL)
        conn.execute(
            "CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, completed_at TEXT, gh_write_author TEXT)"
        )
        conn.execute(
            "INSERT INTO daemon_jobs VALUES ('job-1', 'completed', '2026-12-12T10:05:00Z', 'synlynk-qa')"
        )
        conn.execute(
            """INSERT INTO review_attempts
               (pr_number, head_oid, job_id, harness, status, reason, started_at, completed_at)
               VALUES (42, 'abc123', 'job-1', 'codex', 'running', NULL, '2026-12-12T10:00:00Z', NULL)"""
        )
        conn.execute("PRAGMA user_version = 58")
        conn.commit()

        run_pending_migrations(conn)

        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 59
        cols = {row[1]: row for row in conn.execute("PRAGMA table_info(review_attempts)")}
        assert "fallback_pending" in cols
        assert cols["fallback_pending"][2] == "INTEGER"
        assert cols["fallback_pending"][3] == 1  # NOT NULL
        assert cols["fallback_pending"][4] == "0"  # DEFAULT 0

        monkeypatch.setattr("synlynk.flow_control._load_config", lambda: {"flow_control": {"review": {"mode": "observe"}}})
        monkeypatch.setattr("synlynk.flow_control.record_event", lambda *args: None)
        monkeypatch.setattr(
            rf,
            "_pr",
            lambda number, **kwargs: {"headRefOid": "abc123", "state": "OPEN", "reviews": []},
        )
        monkeypatch.setattr(rf, "_eligible", lambda *args: {"other": "model"})

        rf.reconcile_attempts(conn)

        row = conn.execute(
            "SELECT status, fallback_pending FROM review_attempts WHERE job_id = 'job-1'"
        ).fetchone()
        assert row == ("review_not_posted", 0)


def test_migration_is_idempotent_on_repeated_runs(tmp_path):
    from synlynk.migrations.m0059_review_attempts_fallback_pending import MIGRATION

    db_path = tmp_path / "idempotent.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(OLD_REVIEW_ATTEMPTS_DDL)
        conn.execute(
            """INSERT INTO review_attempts
               (pr_number, head_oid, job_id, harness, status, reason, started_at, completed_at)
               VALUES (7, 'deadbeef', 'job-7', 'agy', 'review_not_posted', 'review_not_posted',
                       '2026-12-12T10:00:00Z', '2026-12-12T10:05:00Z')"""
        )
        conn.execute("PRAGMA user_version = 58")
        conn.commit()

        run_pending_migrations(conn)
        conn.execute("UPDATE review_attempts SET fallback_pending = 1 WHERE job_id = 'job-7'")
        conn.commit()

        # Re-running runner and direct migration up() must both be safe no-ops.
        run_pending_migrations(conn)
        MIGRATION.up(conn)

        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 59
        assert conn.execute(
            "SELECT fallback_pending FROM review_attempts WHERE job_id = 'job-7'"
        ).fetchone() == (1,)


def test_migration_skips_database_without_review_attempts(tmp_path):
    from synlynk.migrations.m0059_review_attempts_fallback_pending import MIGRATION

    with sqlite3.connect(tmp_path / "empty.db") as conn:
        MIGRATION.up(conn)
        assert (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'review_attempts'"
            ).fetchone()
            is None
        )


def test_fresh_database_has_fallback_pending_column(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "fresh.db"))
    conn = db._get_db()
    try:
        cols = {row[1]: row for row in conn.execute("PRAGMA table_info(review_attempts)")}
        assert "fallback_pending" in cols
        assert cols["fallback_pending"][2] == "INTEGER"
        assert cols["fallback_pending"][3] == 1
        assert cols["fallback_pending"][4] == "0"
    finally:
        conn.close()
