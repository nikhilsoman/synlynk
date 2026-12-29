"""Migration 59: add fallback_pending column to review_attempts if absent."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_attempts'"
    ).fetchone()
    if not table_exists:
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(review_attempts)")}
    if "fallback_pending" not in columns:
        conn.execute(
            "ALTER TABLE review_attempts ADD COLUMN fallback_pending INTEGER NOT NULL DEFAULT 0"
        )


MIGRATION = Migration(version=59, name="review_attempts_fallback_pending", up=_up)
