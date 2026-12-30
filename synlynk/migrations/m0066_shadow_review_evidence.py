"""Persist private shadow verdict evidence and pause-ticket delivery state."""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    existing = {row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")}
    # Earlier migrations already provide binding_review_id, binding_reviewer,
    # and binding_verdict.
    for column in ("verdict_artifact_ref", "binding_review_url", "binding_job_id"):
        if column not in existing:
            conn.execute(f"ALTER TABLE shadow_reviews ADD COLUMN {column} TEXT")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_review_pause_outbox (
            dedup_key TEXT PRIMARY KEY NOT NULL,
            reason TEXT NOT NULL,
            payload TEXT NOT NULL,
            delivery_state TEXT NOT NULL DEFAULT 'pending'
                CHECK (delivery_state IN ('pending', 'delivered')),
            attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            delivered_at TEXT
        )
    """)
    pause_columns = {row[1] for row in conn.execute("PRAGMA table_info(shadow_review_pause)")}
    if "outbox_key" not in pause_columns:
        conn.execute("""
            ALTER TABLE shadow_review_pause ADD COLUMN outbox_key TEXT
                REFERENCES shadow_review_pause_outbox(dedup_key)
        """)


MIGRATION = Migration(version=66, name="shadow_review_evidence", up=_up)
