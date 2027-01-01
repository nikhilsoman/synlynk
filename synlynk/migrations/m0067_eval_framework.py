"""Migration 67: continuous-eval Phase 1 change events and trace indexes.

Adds `eval_change_event` (used by monitors to attribute shifts to PR merges,
policy edits, mode flips, model changes, daemon restarts, or version bumps)
and the `(story_id, ts)` / `(stage, ts)` indexes on `eval_stage_event`.

`eval_stage_event` and `eval_finding` already exist from migration 54 and are
left untouched.
"""

import sqlite3

from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS eval_change_event (
            id TEXT PRIMARY KEY NOT NULL,
            ts TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN (
                'pr_merged',
                'policy_changed',
                'mode_flipped',
                'model_changed',
                'daemon_restarted',
                'version_bumped'
            )),
            ref TEXT,
            attrs_json TEXT NOT NULL DEFAULT '{}',
            dedupe_key TEXT NOT NULL UNIQUE
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_eval_change_event_ts "
        "ON eval_change_event (ts)"
    )

    stage_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'eval_stage_event'"
    ).fetchone()
    if stage_table:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eval_stage_event_story_ts "
            "ON eval_stage_event (story_id, ts)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eval_stage_event_stage_ts "
            "ON eval_stage_event (stage, ts)"
        )


MIGRATION = Migration(version=67, name="eval_framework", up=_up)
