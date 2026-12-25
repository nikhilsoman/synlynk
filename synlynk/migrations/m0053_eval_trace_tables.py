"""Migration 53: continuous-eval Phase 1 trace tables.

Creates the two derived, observe-only tables from
docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md:

- `eval_stage_event` — the story trajectory, one row per (story, stage, ts,
  source). The unique key makes `eval collect` idempotent and safe to re-run.
- `eval_finding` — monitor findings read by the TPM sweep as attributable
  intake. Writing a finding creates no ticket and changes no scope.

Both are additive. Nothing in the dispatch path writes to them.
"""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS eval_stage_event (
            story_id TEXT NOT NULL,
            pr_number INTEGER,
            job_id TEXT,
            stage TEXT NOT NULL,
            ts TEXT NOT NULL,
            source TEXT NOT NULL,
            initiator TEXT NOT NULL DEFAULT 'unknown',
            attrs_json TEXT,
            UNIQUE (story_id, stage, ts, source)
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_eval_stage_event_story_stage "
        "ON eval_stage_event (story_id, stage)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_eval_stage_event_ts ON eval_stage_event (ts)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS eval_finding (
            id TEXT PRIMARY KEY NOT NULL,
            kind TEXT NOT NULL,
            subject TEXT NOT NULL,
            "window" TEXT NOT NULL,
            evidence_json TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_eval_finding_status "
        "ON eval_finding (status, created_at)"
    )


MIGRATION = Migration(version=53, name="eval_trace_tables", up=_up)
