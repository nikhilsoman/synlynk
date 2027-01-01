"""Migration 68: observe-only routing decision log (quota-aware scheduler T6).

Records what the pure value selector would choose beside what dispatch
actually chose. Observe-only: writers log, readers aggregate, nothing blocks
or reroutes a dispatch.
"""
import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS routing_observe_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            observed_at TEXT NOT NULL DEFAULT (datetime('now')),
            task_type TEXT NOT NULL,
            eligible_harnesses TEXT NOT NULL,
            would_route_to TEXT NOT NULL,
            actual_pick TEXT NOT NULL,
            match INTEGER NOT NULL CHECK (match IN (0, 1)),
            scores TEXT
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_routing_observe_log_task_time
            ON routing_observe_log(task_type, observed_at);
    """)


MIGRATION = Migration(version=68, name="routing_observe_log", up=_up)
