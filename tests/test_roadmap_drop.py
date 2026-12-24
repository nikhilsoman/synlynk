import json
from contextlib import closing

import pytest

import synlynk
from synlynk import db, flow_control
from synlynk.roadmap_drift import find_roadmap_drift


@pytest.fixture
def state(tmp_path, monkeypatch):
    path = str(tmp_path / "state.db")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(synlynk, "DB_PATH", path)
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", path)
    monkeypatch.delenv("SYNLYNK_COMPANION", raising=False)
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr(db, "_try_sync_arc_by_version", lambda version: None)
    with closing(synlynk._get_db()) as conn:
        with conn:
            conn.execute(
                "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, placement_status) "
                "VALUES ('g1', 'Ship first', 'First ships', 'active', 'v2', 'placed'), "
                "('g2', 'Ship second', 'Second ships', 'active', 'v2', 'placed')"
            )
            conn.execute(
                "INSERT INTO stories (story_id, goal_id, status) VALUES ('s1', 'g1', 'done')"
            )
            conn.execute(
                "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text) "
                "VALUES ('d1', 'topic', '2026-12-24', 'pm', 'approved', 'input', 'summary', 'decision')"
            )
        yield conn


def snapshot(conn):
    return {
        table: conn.execute(f"SELECT * FROM {table} ORDER BY {key}").fetchall()
        for table, key in (("goals", "goal_id"), ("stories", "story_id"), ("decisions", "decision_id"))
    }


def assert_no_events(conn):
    assert conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='flow_control_events'"
    ).fetchone() is None or conn.execute("SELECT COUNT(*) FROM flow_control_events").fetchone()[0] == 0


def test_drop_removes_arc_and_drift(state):
    def has_arc_drift():
        return any(
            row["kind"] == "ARC_NO_DECISION" and row["arc_version"] == "v2"
            for row in find_roadmap_drift(state)
        )

    assert has_arc_drift()
    before = snapshot(state)
    assert db.cmd_roadmap_drop("v2", "Cancelled") == 0
    assert state.execute("SELECT version FROM roadmap_arcs").fetchall() == []
    assert not has_arc_drift()
    after = snapshot(state)
    assert after["stories"] == before["stories"]
    assert after["decisions"] == before["decisions"]
    rows = state.execute(
        "SELECT arc_version, status, placement_status, placement_reason FROM goals ORDER BY goal_id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [("v2", "active", "unplaced", "Cancelled")] * 2


def test_dry_run_lists_goals_without_changes(state, capsys):
    before = snapshot(state)
    assert db.cmd_roadmap_drop("v2", "Cancelled", dry_run=True) == 0
    lines = capsys.readouterr().out.splitlines()
    for goal, outcome in (("g1", "Ship first"), ("g2", "Ship second")):
        assert any(goal in line and outcome in line and "active" in line for line in lines)
    assert snapshot(state) == before
    assert_no_events(state)


def test_unknown_arc(state):
    with pytest.raises(ValueError, match="unknown"):
        db.cmd_roadmap_drop("unknown", "Cancelled")


def test_already_dropped_arc(state):
    db.cmd_roadmap_drop("v2", "Cancelled")
    with pytest.raises(ValueError, match="v2"):
        db.cmd_roadmap_drop("v2", "Cancelled")


def test_live_stories_block_drop(state):
    with state:
        state.execute("UPDATE stories SET status='in_progress'")
        state.execute(
            "INSERT INTO stories (story_id, goal_id, status) VALUES ('s2', 'g2', 'in_progress')"
        )
    before = snapshot(state)
    with pytest.raises(ValueError) as error:
        db.cmd_roadmap_drop("v2", "Cancelled")
    assert "s1" in str(error.value) and "s2" in str(error.value)
    assert snapshot(state) == before
    assert_no_events(state)


@pytest.mark.parametrize("reason", ["", "  "])
def test_drop_requires_reason(state, reason):
    with pytest.raises(ValueError, match="reason"):
        db.cmd_roadmap_drop("v2", reason)


def test_dev_cannot_drop_arc(state):
    with pytest.raises(RuntimeError, match="dev"):
        db.cmd_roadmap_drop("v2", "Cancelled", role="dev")


def test_companion_cannot_drop_arc(state, monkeypatch):
    monkeypatch.setenv("SYNLYNK_COMPANION", "1")
    with pytest.raises(RuntimeError, match="Companion"):
        db.cmd_roadmap_drop("v2", "Cancelled", role="pm")


def test_audit_failure_rolls_back_drop(state, monkeypatch):
    before = snapshot(state)

    def fail_audit(conn, item, kind, detail):
        assert conn.execute(
            "SELECT COUNT(*) FROM goals WHERE placement_status='unplaced'"
        ).fetchone()[0] == 2
        raise RuntimeError("audit failed")

    monkeypatch.setattr(flow_control, "record_event_in", fail_audit)
    with pytest.raises(RuntimeError, match="audit failed"):
        db.cmd_roadmap_drop("v2", "Cancelled")
    assert snapshot(state) == before
    assert_no_events(state)


def test_drop_writes_one_audit_event(state):
    db.cmd_roadmap_drop("v2", "Cancelled", role="pm")
    (item, kind, detail), = state.execute(
        "SELECT item, kind, detail FROM flow_control_events"
    ).fetchall()
    assert (item, kind) == ("roadmap", "drop")
    assert json.loads(detail) == {
        "arc": "v2", "goals": ["g1", "g2"], "reason": "Cancelled", "role": "pm"
    }


def test_roadmap_add_restores_dropped_arc(state):
    db.cmd_roadmap_drop("v2", "Cancelled")
    db.cmd_roadmap_add("v2", title="Restored", goal_id="g1")
    assert [
        tuple(row) for row in state.execute("SELECT version, goal_id FROM roadmap_arcs")
    ] == [("v2", "g1")]
