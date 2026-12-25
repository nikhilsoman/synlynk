"""Migration 54: record observe-only sweep findings on the sweep run ledger.

MAINTAINER hygiene observe (v0.41.3) reports fetch currency, stale branches and
main alignment without acting on any of them. The findings live on the existing
``sweep_runs`` row for that cycle rather than in a second table, so one read
gives both the run and what it saw. Additive only.
"""

import sqlite3

from synlynk.db_schema import SWEEP_RUNS_SCHEMA
from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    for statement in SWEEP_RUNS_SCHEMA:
        conn.execute(statement)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(sweep_runs)")}
    if "findings" not in columns:
        conn.execute("ALTER TABLE sweep_runs ADD COLUMN findings TEXT")


MIGRATION = Migration(version=54, name="sweep_run_findings", up=_up)
