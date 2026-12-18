"""Migration 44: shadow-mode review bookkeeping for untrusted reviewer harnesses.

Shadow reviews record what a not-yet-trusted reviewer (today: muse) *would*
have decided, alongside the binding reviewer's verdict, so the upgrade
decision can be made from data without letting shadow signals influence
routing. Separate from capability_ratings on purpose.
"""

import sqlite3

from synlynk.migrations import Migration

_VERDICTS = (
    "'WOULD-APPROVE'", "'WOULD-REQUEST-CHANGES'", "'WOULD-MERGE'",
    "'WOULD-NOT-MERGE'", "'APPROVE'", "'REQUEST_CHANGES'", "'NONE'",
)


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""CREATE TABLE IF NOT EXISTS shadow_reviews (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            pr_number           INTEGER NOT NULL,
            head_sha            TEXT NOT NULL,
            implementer_harness TEXT,
            implementer_model   TEXT,
            muse_verdict        TEXT CHECK (muse_verdict IS NULL OR muse_verdict IN ({", ".join(_VERDICTS)})),
            muse_review_url     TEXT,
            binding_verdict     TEXT CHECK (binding_verdict IS NULL OR binding_verdict IN ({", ".join(_VERDICTS)})),
            binding_reviewer    TEXT,
            agreement           INTEGER NOT NULL DEFAULT 0,
            false_approval      INTEGER NOT NULL DEFAULT 0,
            cost_usd            REAL NOT NULL DEFAULT 0.0,
            job_id              TEXT,
            created_at          TEXT DEFAULT (datetime('now')),
            resolved_at         TEXT
        )"""
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_shadow_reviews_pr_sha_job "
        "ON shadow_reviews (pr_number, head_sha, job_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_shadow_reviews_pr_number "
        "ON shadow_reviews (pr_number)"
    )


MIGRATION = Migration(version=44, name="shadow_reviews", up=_up)
