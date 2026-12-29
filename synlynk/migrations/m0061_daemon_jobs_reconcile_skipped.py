"""Migration 61: add reconcile_terminal_skipped column to daemon_jobs if absent."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daemon_jobs'"
    ).fetchone()
    if not table_exists:
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
    if "reconcile_terminal_skipped" not in columns:
        conn.execute(
            "ALTER TABLE daemon_jobs ADD COLUMN reconcile_terminal_skipped INTEGER NOT NULL DEFAULT 0"
        )


MIGRATION = Migration(version=61, name="daemon_jobs_reconcile_skipped", up=_up)
