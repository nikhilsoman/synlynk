"""Migration 43: durable terminal-decision outbox and evidence replay."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS job_terminal_outbox (
            event_id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL,
            decision_revision INTEGER NOT NULL,
            schema_version TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            payload_digest TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(job_id, decision_revision)
        );
        CREATE INDEX IF NOT EXISTS idx_job_terminal_outbox_pending
            ON job_terminal_outbox(created_at);
        """
    )

    required = {"job_terminal_decision", "job_effect_contract"}
    present = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    if required <= present:
        # Reuse the canonical writer so merged-PR terminal decisions retain
        # the same payload, digest, and idempotency contract as live writes.
        from synlynk.job_truth import ensure_terminal_outbox

        ensure_terminal_outbox(conn)


MIGRATION = Migration(version=43, name="terminal_outbox", up=_up)
