"""Persist shadow review admissions, settlements, and sweep membership."""

import sqlite3

from synlynk.migrations import Migration
from synlynk.migrations.m0044_shadow_reviews import _up as create_shadow_reviews


def _up(conn: sqlite3.Connection) -> None:
    create_shadow_reviews(conn)
    existing = {row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")}
    for column in (
        "repository TEXT",
        "binding_review_id INTEGER",
        "sweep_id TEXT REFERENCES shadow_review_sweeps(id)",
        "candidate_harness TEXT",
        "candidate_model TEXT",
        "status TEXT CHECK (status IN ('reserved', 'running', 'verdict_recorded', "
        "'resolved', 'stale', 'failed', 'prespawn_failed'))",
        "reserved_usd REAL",
        "actual_cost_usd REAL",
        "known_cost_usd REAL NOT NULL DEFAULT 0",
        "started_at TEXT",
        "finished_at TEXT",
        "settled_at TEXT",
        "failure_reason TEXT",
        "needs_reconciliation INTEGER NOT NULL DEFAULT 0",
    ):
        if column.split()[0] not in existing:
            conn.execute(f"ALTER TABLE shadow_reviews ADD COLUMN {column}")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_review_sweeps (
            id TEXT PRIMARY KEY,
            repository TEXT NOT NULL,
            revisions TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_review_pause (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            reason TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_shadow_review_active_sample
        ON shadow_reviews (repository, pr_number, head_sha, candidate_model)
        WHERE status IN ('reserved', 'running', 'verdict_recorded', 'resolved')
    """)
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_shadow_review_run_job
        ON shadow_reviews (job_id) WHERE status IS NOT NULL
    """)


MIGRATION = Migration(version=65, name="shadow_review_runs", up=_up)
