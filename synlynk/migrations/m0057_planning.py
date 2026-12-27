"""Schema for issue-first planning records."""
import sqlite3
from synlynk.migrations import Migration


def _up(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS plan_ledger (
      seq INTEGER PRIMARY KEY AUTOINCREMENT, plan_id TEXT NOT NULL, event TEXT NOT NULL,
      payload_json TEXT NOT NULL, actor TEXT NOT NULL, prev_hash TEXT NOT NULL,
      entry_hash TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TRIGGER IF NOT EXISTS plan_ledger_no_update BEFORE UPDATE ON plan_ledger
      BEGIN SELECT RAISE(ABORT, 'plan_ledger is append-only'); END;
    CREATE TRIGGER IF NOT EXISTS plan_ledger_no_delete BEFORE DELETE ON plan_ledger
      BEGIN SELECT RAISE(ABORT, 'plan_ledger is append-only'); END;
    CREATE TABLE IF NOT EXISTS plan_seals (
      plan_id TEXT, revision INTEGER, digest TEXT, source_ref TEXT, approved_by TEXT,
      approval_digest TEXT, sealed_at TEXT, supersedes_plan_id TEXT,
      PRIMARY KEY(plan_id, revision));
    CREATE TABLE IF NOT EXISTS plan_stage_evidence (
      plan_id TEXT, stage TEXT, evidence_json TEXT, recorded_by TEXT, at TEXT,
      PRIMARY KEY(plan_id, stage));
    CREATE TABLE IF NOT EXISTS plan_links (
      plan_id TEXT, other_plan_id TEXT, kind TEXT CHECK(kind IN
      ('depends_on','overlaps','supersedes','consolidates')), note TEXT, at TEXT,
      PRIMARY KEY(plan_id, other_plan_id, kind));
    """)


MIGRATION = Migration(version=57, name="planning", up=_up)
