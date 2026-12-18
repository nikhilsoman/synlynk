"""Migration 49: create the work coordination ledger."""

import sqlite3

from synlynk.db_schema import COORDINATOR_SCHEMA
from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    for statement in COORDINATOR_SCHEMA:
        conn.execute(statement)


MIGRATION = Migration(version=49, name="coordinator_ledger", up=_up)
