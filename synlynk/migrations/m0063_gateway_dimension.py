"""Migration 63: add gateway TEXT column to cost_entries, capability_ratings, harness_quotas.

Implements D4 / T2 (gh:#6184): introduces the gateway dimension on the cost,
capability-rating, and quota tables, defaulting and backfilling existing rows
to ``'native'`` so historical records remain attributed to each harness's own
native endpoint.
"""

import sqlite3

from synlynk.migrations import Migration

_TARGET_TABLES = ("cost_entries", "capability_ratings", "harness_quotas")


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
        is not None
    )


def _up(conn: sqlite3.Connection) -> None:
    for table in _TARGET_TABLES:
        if not _table_exists(conn, table):
            continue
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if "gateway" not in cols:
            try:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN gateway TEXT NOT NULL DEFAULT 'native'"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
        conn.execute(
            f"UPDATE {table} SET gateway = 'native' "
            "WHERE gateway IS NULL OR TRIM(gateway) = ''"
        )
        conn.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{table}_gateway ON {table}(gateway)"
        )


MIGRATION = Migration(
    version=63,
    name="gateway_dimension",
    up=_up,
)
