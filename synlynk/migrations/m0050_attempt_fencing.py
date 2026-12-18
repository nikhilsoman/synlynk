"""Persist launch states and effect reconciliation on the coordination ledger."""

from synlynk.migrations import Migration


def _up(conn):
    for column, kind in (
        ("scope_order", "INTEGER"),
        ("parked_at", "TEXT"),
        ("reconcile_at", "TEXT"),
        ("park_alerted", "INTEGER NOT NULL DEFAULT 0"),
        ("reconcile_alerted", "INTEGER NOT NULL DEFAULT 0"),
    ):
        conn.execute(f"ALTER TABLE attempts ADD COLUMN {column} {kind}")
    conn.execute("DROP INDEX ux_attempts_active")
    conn.execute(
        """CREATE UNIQUE INDEX ux_attempts_active ON attempts(work_item_id, purpose)
           WHERE status IN ('active', 'launching', 'running', 'parked', 'yielding', 'revoking')"""
    )
    conn.execute(
        """CREATE TABLE attempt_effects (
               attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id),
               effect_key TEXT NOT NULL,
               reconciled_at TEXT,
               PRIMARY KEY (attempt_id, effect_key)
           )"""
    )


MIGRATION = Migration(version=50, name="attempt_fencing", up=_up)
