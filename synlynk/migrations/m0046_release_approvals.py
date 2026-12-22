"""Migration 46: local audit mirror for release approval events."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS release_approvals (
            approval_comment_id INTEGER PRIMARY KEY,
            version TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            manifest_digest TEXT NOT NULL,
            event TEXT NOT NULL,
            at TEXT NOT NULL
        )"""
    )


MIGRATION = Migration(version=46, name="release_approvals", up=_up)
