"""Add eligibility evidence to the shared sweep ledger."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(sweep_runs)")}
    if "eligible_count" not in columns:
        conn.execute("ALTER TABLE sweep_runs ADD COLUMN eligible_count INTEGER")


MIGRATION = Migration(version=55, name="sweep_eligibility", up=_up)
