"""Migration 45: review attempt attribution and sweep exclusions."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS review_attempts (
            pr_number INTEGER NOT NULL,
            head_oid TEXT NOT NULL,
            job_id TEXT PRIMARY KEY NOT NULL,
            harness TEXT NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            fallback_pending INTEGER NOT NULL DEFAULT 0
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_review_attempts_pr_start "
        "ON review_attempts (pr_number, started_at)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS review_sweep_exclusions (
            pr_number INTEGER PRIMARY KEY,
            excluded_until TEXT NOT NULL,
            reason TEXT NOT NULL
        )"""
    )


MIGRATION = Migration(version=45, name="review_attempts", up=_up)
