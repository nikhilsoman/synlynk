"""Migration 53: create the shared sweep run ledger.

Generalises the per-role run-record idea (gh:#6157) into one table written by
every sweep cycle — PM, TPM and MAINTAINER — so sweep health is measurable
across roles and domains. Additive only.
"""

import sqlite3

from synlynk.db_schema import SWEEP_RUNS_SCHEMA
from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    for statement in SWEEP_RUNS_SCHEMA:
        conn.execute(statement)


MIGRATION = Migration(version=53, name="sweep_runs", up=_up)
