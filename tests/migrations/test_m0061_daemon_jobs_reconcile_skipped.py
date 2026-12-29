"""Migration 61: add reconcile_terminal_skipped to daemon_jobs if absent."""

import sqlite3

from synlynk import db
from synlynk.migrations.m0061_daemon_jobs_reconcile_skipped import MIGRATION
from synlynk.migrations.runner import run_pending_migrations


OLD_DAEMON_JOBS_DDL = """CREATE TABLE daemon_jobs (
    job_id TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    enqueued_at TEXT NOT NULL
)"""


def test_old_daemon_jobs_gets_reconcile_terminal_skipped_column(tmp_path):
    db_path = tmp_path / "old_state.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(OLD_DAEMON_JOBS_DDL)
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at) "
            "VALUES ('job-1', 'codex', 'task', 'done', '2026-12-20T00:00:00')"
        )
        conn.execute("PRAGMA user_version = 60")
        conn.commit()

        run_pending_migrations(conn)

        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 61
        cols = {row[1]: row for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
        assert "reconcile_terminal_skipped" in cols
        assert cols["reconcile_terminal_skipped"][2] == "INTEGER"
        assert cols["reconcile_terminal_skipped"][3] == 1
        assert cols["reconcile_terminal_skipped"][4] == "0"

        # Idempotent re-run must preserve non-zero values.
        conn.execute("UPDATE daemon_jobs SET reconcile_terminal_skipped = 1 WHERE job_id = 'job-1'")
        conn.commit()
        MIGRATION.up(conn)
        assert conn.execute(
            "SELECT reconcile_terminal_skipped FROM daemon_jobs WHERE job_id = 'job-1'"
        ).fetchone() == (1,)


def test_fresh_database_has_reconcile_terminal_skipped_column(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "fresh.db"))
    conn = db._get_db()
    try:
        cols = {row[1]: row for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
        assert "reconcile_terminal_skipped" in cols
        assert cols["reconcile_terminal_skipped"][2] == "INTEGER"
        assert cols["reconcile_terminal_skipped"][3] == 1
        assert cols["reconcile_terminal_skipped"][4] == "0"
    finally:
        conn.close()
