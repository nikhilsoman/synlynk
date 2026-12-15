"""Migration 47: add priority to backlog items on existing databases."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(backlog_items)")}
    if "priority" not in columns:
        conn.execute("ALTER TABLE backlog_items ADD COLUMN priority INTEGER DEFAULT 5")


MIGRATION = Migration(version=47, name="backlog_priority", up=_up)
