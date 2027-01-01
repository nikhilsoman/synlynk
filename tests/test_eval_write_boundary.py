"""Write-boundary tests for Phase 1 continuous-eval package."""

import sqlite3
from contextlib import closing

import pytest

from synlynk.evals.schema import (
    EVAL_WRITE_ALLOWLIST,
    ensure_eval_schema,
    write_guard,
)


def _minimal_db(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, title TEXT)")
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute(
        """CREATE TABLE rsi_evaluations (
            eval_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            cycle_timestamp TEXT NOT NULL,
            proposals_count INTEGER DEFAULT 0,
            proposals_accepted INTEGER DEFAULT 0,
            rework_count INTEGER DEFAULT 0,
            verification_passes INTEGER DEFAULT 0,
            estimated_cost REAL DEFAULT 0.0,
            actual_cost REAL DEFAULT 0.0,
            calculated_score REAL NOT NULL,
            circuit_breaker_tripped INTEGER DEFAULT 0,
            notes TEXT
        )"""
    )
    ensure_eval_schema(conn)
    conn.commit()
    return conn


def test_allowlist_matches_spec_section_7():
    assert set(EVAL_WRITE_ALLOWLIST) == {
        "eval_stage_event",
        "eval_change_event",
        "eval_finding",
        "rsi_evaluations",
    }


def test_write_guard_blocks_writes_outside_allowlist(tmp_path):
    with closing(_minimal_db(tmp_path / "state.db")) as conn:
        with write_guard(conn):
            conn.execute(
                """INSERT INTO eval_stage_event (story_id, stage, ts, source)
                   VALUES ('story-1', 'merged', '2026-12-29T00:00:00Z', 'daemon_jobs')"""
            )
            conn.execute(
                """INSERT INTO eval_change_event (id, ts, kind, ref, attrs_json, dedupe_key)
                   VALUES ('chg-1', '2026-12-29T00:00:00Z', 'policy_changed', 'abc', '{}', 'k1')"""
            )
            conn.execute(
                """INSERT INTO eval_finding (id, kind, subject, "window", evidence_json, status, created_at)
                   VALUES ('f-1', 'dwell_shift', 'stage:dispatched', '7d', '{}', 'open', '2026-12-29T00:00:00Z')"""
            )
            conn.execute(
                """INSERT INTO rsi_evaluations (eval_id, agent_id, cycle_timestamp, calculated_score)
                   VALUES ('e-1', 'tpm', '2026-12-29T00:00:00Z', 0.5)"""
            )

            with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
                conn.execute(
                    "INSERT INTO stories (story_id, title) VALUES ('s-2', 'bad')"
                )
            with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
                conn.execute(
                    "INSERT INTO daemon_jobs (job_id, status) VALUES ('j-1', 'done')"
                )
            with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
                conn.execute("DELETE FROM stories")

        # Authorizer is restored after exiting the context manager
        conn.execute("INSERT INTO stories (story_id, title) VALUES ('s-ok', 'ok')")
        conn.commit()
        assert conn.execute("SELECT story_id FROM stories").fetchall() == [("s-ok",)]


def test_write_guard_allows_queries_after_exception(tmp_path):
    with closing(_minimal_db(tmp_path / "state.db")) as conn:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            with write_guard(conn):
                conn.execute("INSERT INTO stories VALUES ('s-1', 'test')")

        conn.execute("INSERT INTO stories VALUES ('s-1', 'test')")
        assert conn.execute("SELECT story_id FROM stories").fetchall() == [("s-1",)]


def test_write_guard_readonly_allowlist_blocks_all_writes(tmp_path):
    with closing(_minimal_db(tmp_path / "state.db")) as conn:
        with write_guard(conn, allowlist=frozenset()):
            with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
                conn.execute(
                    """INSERT INTO eval_stage_event (story_id, stage, ts, source)
                       VALUES ('story-1', 'merged', '2026-12-29T00:00:00Z', 'daemon_jobs')"""
                )
            with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
                conn.execute(
                    """INSERT INTO eval_finding (id, kind, subject, "window", evidence_json, status, created_at)
                       VALUES ('f-1', 'x', 'y', '7d', '{}', 'open', '2026-12-29T00:00:00Z')"""
                )
