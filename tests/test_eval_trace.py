"""Minimal write helpers for the Phase 1 continuous-eval trace tables.

Observe-only: these helpers persist derived evaluation records and nothing
else. See docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md
sections 4.1, 4.3 and 7.
"""

import json
from contextlib import closing

import pytest

from synlynk import db, eval_trace


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    with closing(db._get_db()) as connection:
        yield connection


def _events(conn):
    return [
        dict(
            zip(
                ("story_id", "pr_number", "job_id", "stage", "ts", "source", "initiator", "attrs_json"),
                row,
            )
        )
        for row in conn.execute(
            "SELECT story_id, pr_number, job_id, stage, ts, source, initiator, "
            "attrs_json FROM eval_stage_event ORDER BY ts, source"
        )
    ]


def test_record_stage_event_writes_one_row(conn):
    inserted = eval_trace.record_stage_event(
        conn,
        story_id="story-1",
        stage="dispatched",
        ts="2026-12-25T00:00:00Z",
        source="daemon_jobs",
        pr_number=42,
        job_id="job-1",
        initiator="sweep:tpm",
        attrs={"harness": "example"},
    )

    assert inserted is True
    assert _events(conn) == [
        {
            "story_id": "story-1",
            "pr_number": 42,
            "job_id": "job-1",
            "stage": "dispatched",
            "ts": "2026-12-25T00:00:00Z",
            "source": "daemon_jobs",
            "initiator": "sweep:tpm",
            "attrs_json": json.dumps({"harness": "example"}, sort_keys=True),
        }
    ]


def test_record_stage_event_defaults_initiator_to_unknown(conn):
    eval_trace.record_stage_event(
        conn,
        story_id="story-1",
        stage="merged",
        ts="2026-12-25T00:00:00Z",
        source="daemon_jobs",
    )

    event = _events(conn)[0]
    assert event["initiator"] == "unknown"
    assert event["attrs_json"] is None
    assert event["pr_number"] is None and event["job_id"] is None


def test_record_stage_event_is_idempotent_on_the_unique_key(conn):
    kwargs = dict(
        story_id="story-1",
        stage="merged",
        ts="2026-12-25T00:00:00Z",
        source="daemon_jobs",
    )

    assert eval_trace.record_stage_event(conn, **kwargs) is True
    assert eval_trace.record_stage_event(conn, pr_number=9, **kwargs) is False

    assert len(_events(conn)) == 1
    assert _events(conn)[0]["pr_number"] is None


def test_record_stage_event_rejects_unknown_stage_and_source(conn):
    with pytest.raises(ValueError, match="stage"):
        eval_trace.record_stage_event(
            conn,
            story_id="story-1",
            stage="teleported",
            ts="2026-12-25T00:00:00Z",
            source="daemon_jobs",
        )
    with pytest.raises(ValueError, match="source"):
        eval_trace.record_stage_event(
            conn,
            story_id="story-1",
            stage="merged",
            ts="2026-12-25T00:00:00Z",
            source="hearsay",
        )
    assert _events(conn) == []


@pytest.mark.parametrize(
    "initiator", ["daemon", "human", "unknown", "sweep:tpm", "interactive:example"]
)
def test_record_stage_event_accepts_every_initiator_form(conn, initiator):
    assert eval_trace.record_stage_event(
        conn,
        story_id="story-1",
        stage="merged",
        ts="2026-12-25T00:00:00Z",
        source="daemon_jobs",
        initiator=initiator,
    )


@pytest.mark.parametrize("initiator", ["robot", "sweep:", "interactive:", "sweep"])
def test_record_stage_event_rejects_malformed_initiator(conn, initiator):
    with pytest.raises(ValueError, match="initiator"):
        eval_trace.record_stage_event(
            conn,
            story_id="story-1",
            stage="merged",
            ts="2026-12-25T00:00:00Z",
            source="daemon_jobs",
            initiator=initiator,
        )


def test_record_finding_returns_a_generated_id(conn):
    finding_id = eval_trace.record_finding(
        conn,
        kind="dwell_shift",
        subject="stage:review_posted",
        window="7d",
        evidence={"p90_hours": 31},
    )

    assert finding_id.startswith("finding-")
    rows = conn.execute(
        'SELECT id, kind, subject, "window", evidence_json, status FROM eval_finding'
    ).fetchall()
    assert rows == [
        (
            finding_id,
            "dwell_shift",
            "stage:review_posted",
            "7d",
            json.dumps({"p90_hours": 31}, sort_keys=True),
            "open",
        )
    ]


def test_record_finding_rejects_unknown_status(conn):
    with pytest.raises(ValueError, match="status"):
        eval_trace.record_finding(
            conn,
            kind="dwell_shift",
            subject="stage:merged",
            window="7d",
            status="escalated",
        )
    assert conn.execute("SELECT COUNT(*) FROM eval_finding").fetchone()[0] == 0


def test_record_finding_rejects_unknown_window(conn):
    with pytest.raises(ValueError, match="window"):
        eval_trace.record_finding(
            conn, kind="dwell_shift", subject="stage:merged", window="90d"
        )


def test_set_finding_status_updates_only_the_named_finding(conn):
    kept = eval_trace.record_finding(
        conn, kind="loop_shift", subject="gate:qa", window="28d"
    )
    changed = eval_trace.record_finding(
        conn, kind="dwell_shift", subject="stage:merged", window="7d"
    )

    assert eval_trace.set_finding_status(conn, changed, "resolved") is True

    statuses = dict(conn.execute("SELECT id, status FROM eval_finding"))
    assert statuses == {kept: "open", changed: "resolved"}


def test_set_finding_status_reports_a_missing_finding(conn):
    assert eval_trace.set_finding_status(conn, "finding-absent", "resolved") is False


def test_writers_touch_only_the_allowlisted_eval_tables(conn):
    """Section 7 write boundary: operational sources stay read-only."""
    before = {
        row[0]: conn.execute(f"SELECT COUNT(*) FROM {row[0]}").fetchone()[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%'"
        )
    }

    eval_trace.record_stage_event(
        conn,
        story_id="story-1",
        stage="merged",
        ts="2026-12-25T00:00:00Z",
        source="daemon_jobs",
    )
    eval_trace.record_finding(
        conn, kind="dwell_shift", subject="stage:merged", window="7d"
    )

    after = {
        name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        for name in before
    }
    changed = {name for name in before if before[name] != after[name]}
    assert changed <= set(eval_trace.EVAL_WRITE_ALLOWLIST)
    assert changed == {"eval_stage_event", "eval_finding"}
