"""Tests for Phase 1 continuous-eval trace collector (Task 2)."""

import json
import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.evals.collect import collect_trace, derive_initiator


@pytest.fixture()
def conn(tmp_path):
    with closing(sqlite3.connect(tmp_path / "state.db")) as connection:
        _migrate_db(connection)
        yield connection


def _seed_base_operational_rows(conn):
    conn.execute(
        """INSERT INTO stories (story_id, title, created_at)
           VALUES ('story-1', 'First story', '2026-12-20T10:00:00Z')"""
    )
    conn.execute(
        """INSERT INTO daemon_jobs (
               job_id, agent, harness, role, task, story_id, status,
               enqueued_at, started_at, completed_at, dispatch_context
           ) VALUES (
               'job-1', 'codex', 'codex', 'dev', 'implement', 'story-1', 'completed',
               '2026-12-20T10:05:00Z', '2026-12-20T10:06:00Z',
               '2026-12-20T10:20:00Z', 'headless'
           )"""
    )
    conn.execute(
        """INSERT INTO job_terminal_decision (
               job_id, status, exit_code, verification_state, effect_state,
               decision_reason, decided_at, decided_by, revision, contract_version
           ) VALUES
           ('job-1', 'verifying', 0, 'unknown', 'verifying', 'pending',
            '2026-12-20T10:20:00Z', 'verifier', 1, 1),
           ('job-1', 'completed', 0, 'verified', 'verified', 'pr_opened',
            '2026-12-20T10:21:00Z', 'verifier', 2, 1)"""
    )
    conn.execute(
        """INSERT INTO review_attempts (
               pr_number, head_oid, job_id, harness, status, started_at, completed_at
           ) VALUES (
               101, 'sha1', 'job-rev-1', 'claude', 'posted',
               '2026-12-20T10:25:00Z', '2026-12-20T10:30:00Z'
           )"""
    )
    conn.execute(
        """INSERT INTO daemon_jobs (
               job_id, agent, harness, role, task, story_id, status,
               enqueued_at, started_at, completed_at, dispatch_context
           ) VALUES (
               'job-rev-1', 'claude', 'claude', 'qa', 'review', 'story-1', 'completed',
               '2026-12-20T10:24:00Z', '2026-12-20T10:25:00Z',
               '2026-12-20T10:30:00Z', 'sweep:qa'
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS flow_control_events (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               ts TEXT DEFAULT CURRENT_TIMESTAMP,
               item TEXT,
               kind TEXT,
               detail TEXT
           )"""
    )
    conn.execute(
        """INSERT INTO flow_control_events (ts, item, kind, detail)
           VALUES (
               '2026-12-20T10:35:00Z', 'pr', 'update_branch',
               '{"story_id": "story-1", "pr_number": 101}'
           )"""
    )
    conn.commit()


def test_derive_initiator_variants():
    assert derive_initiator("headless") == "daemon"
    assert derive_initiator("daemon") == "daemon"
    assert derive_initiator("sweep:tpm") == "sweep:tpm"
    assert derive_initiator("sweep", role="pm") == "sweep:pm"
    assert derive_initiator("home", harness="codex") == "interactive:codex"
    assert derive_initiator("interactive:claude") == "interactive:claude"
    assert derive_initiator("human") == "human"
    assert derive_initiator(None) == "unknown"
    assert derive_initiator("weird") == "unknown"


def test_collect_trace_maps_sources_and_is_idempotent(conn):
    _seed_base_operational_rows(conn)

    first = collect_trace(conn)
    assert first["stories"] == 1
    assert first["daemon_jobs"] >= 4
    assert first["review_attempts"] == 2
    assert first["flow_control_events"] == 1
    assert first["github"] == 0
    assert first["git_log"] == 0

    rows = conn.execute(
        "SELECT story_id, stage, ts, source, initiator, pr_number, job_id, attrs_json "
        "FROM eval_stage_event ORDER BY ts, stage"
    ).fetchall()
    stages = [r[1] for r in rows]
    assert "story_created" in stages
    assert "dispatched" in stages
    assert "job_started" in stages
    assert "job_terminal" in stages
    assert "review_requested" in stages
    assert "review_posted" in stages
    assert "update_branch" in stages

    # Verify latest job_terminal_decision enriched job_terminal
    term_rows = [r for r in rows if r[1] == "job_terminal" and r[6] == "job-1"]
    assert len(term_rows) == 1
    attrs = json.loads(term_rows[0][7])
    assert attrs["status"] == "completed"
    assert attrs["verification_state"] == "verified"
    assert attrs["effect_state"] == "verified"

    # Verify review_attempts carry pr_number and harness
    rev_rows = [r for r in rows if r[3] == "review_attempts"]
    assert all(r[5] == 101 for r in rev_rows)
    assert all(json.loads(r[7])["harness"] == "claude" for r in rev_rows)

    # Re-run is completely idempotent
    second = collect_trace(conn)
    assert all(v == 0 for v in second.values())
    rows_after = conn.execute(
        "SELECT story_id, stage, ts, source, initiator, pr_number, job_id, attrs_json "
        "FROM eval_stage_event ORDER BY ts, stage"
    ).fetchall()
    assert rows_after == rows


def test_collect_trace_incremental_equals_full_rebuild(conn, tmp_path):
    _seed_base_operational_rows(conn)
    collect_trace(conn)

    # Add a second story incrementally
    conn.execute(
        """INSERT INTO stories (story_id, title, created_at)
           VALUES ('story-2', 'Second story', '2026-12-21T12:00:00Z')"""
    )
    conn.execute(
        """INSERT INTO daemon_jobs (
               job_id, agent, harness, role, task, story_id, status,
               enqueued_at, dispatch_context
           ) VALUES (
               'job-2', 'agy', 'agy', 'dev', 'implement', 'story-2', 'queued',
               '2026-12-21T12:05:00Z', 'home'
           )"""
    )
    conn.commit()
    collect_trace(conn)

    incremental = conn.execute(
        "SELECT story_id, stage, ts, source, initiator, pr_number, job_id, attrs_json "
        "FROM eval_stage_event ORDER BY story_id, stage, ts, source"
    ).fetchall()

    # Rebuild from scratch on the same operational rows
    conn.execute("DELETE FROM eval_stage_event")
    conn.commit()
    collect_trace(conn)

    rebuilt = conn.execute(
        "SELECT story_id, stage, ts, source, initiator, pr_number, job_id, attrs_json "
        "FROM eval_stage_event ORDER BY story_id, stage, ts, source"
    ).fetchall()
    assert incremental == rebuilt


def test_collect_trace_github_reader_cached_and_git_log_change_annotations(conn):
    _seed_base_operational_rows(conn)
    calls = []

    def fake_github(pr_numbers):
        calls.append(list(pr_numbers))
        return [
            {
                "pr_number": 101,
                "story_id": "story-1",
                "opened_at": "2026-12-20T10:22:00Z",
                "changes_requested_at": ["2026-12-20T10:26:00Z"],
                "ci_green_at": "2026-12-20T10:40:00Z",
                "merged_at": "2026-12-20T10:45:00Z",
                "initiator": "daemon",
            }
        ]

    def fake_git_log():
        return [
            {
                "sha": "abc1234",
                "ts": "2026-12-20T10:45:00Z",
                "subject": "feat(eval): add something (#101)",
            },
            {
                "sha": "def5678",
                "ts": "2026-12-21T09:00:00Z",
                "subject": "revert: Reverts #101 and Fixes #99",
            },
            {
                "sha": "ghi9012",
                "ts": "2026-12-22T09:00:00Z",
                "subject": "chore: tighten policy",
                "files": [".synlynk/policy.json"],
            },
        ]

    counts = collect_trace(conn, github_reader=fake_github, git_log_reader=fake_git_log)
    assert counts["github"] == 4
    assert counts["git_log"] == 3
    assert calls == [[101]]

    # Second run skips PR 101 because `merged` is already cached in eval_stage_event
    calls.clear()
    counts2 = collect_trace(conn, github_reader=fake_github, git_log_reader=fake_git_log)
    assert counts2["github"] == 0
    assert counts2["git_log"] == 0
    assert calls == []

    changes = conn.execute(
        "SELECT kind, ref, attrs_json FROM eval_change_event ORDER BY ts"
    ).fetchall()
    assert len(changes) == 3
    assert changes[0][0] == "pr_merged"
    assert json.loads(changes[0][2])["pr_number"] == 101

    revert_attrs = json.loads(changes[1][2])
    assert revert_attrs["reverts_pr"] == 101
    assert revert_attrs["fixes_pr"] == 99

    assert changes[2][0] == "policy_changed"


def test_collect_trace_handles_job_only_and_pr_only_rows_idempotently(conn):
    conn.execute(
        """INSERT INTO daemon_jobs (
               job_id, agent, task, status, enqueued_at, dispatch_context
           ) VALUES (
               'job-orphan', 'codex', 'ad-hoc', 'queued',
               '2026-12-23T08:00:00Z', 'headless'
           )"""
    )
    conn.execute(
        """INSERT INTO review_attempts (
               pr_number, head_oid, job_id, harness, status, started_at
           ) VALUES (
               202, 'sha202', 'job-rev-orphan', 'claude', 'running',
               '2026-12-23T09:00:00Z'
           )"""
    )
    conn.commit()

    first = collect_trace(conn)
    assert first["daemon_jobs"] == 1
    assert first["review_attempts"] == 1

    second = collect_trace(conn)
    assert all(v == 0 for v in second.values())

    rows = conn.execute(
        "SELECT story_id, stage, pr_number, job_id FROM eval_stage_event ORDER BY ts"
    ).fetchall()
    assert rows == [
        ("job:job-orphan", "dispatched", None, "job-orphan"),
        ("pr:202", "review_requested", 202, "job-rev-orphan"),
    ]

