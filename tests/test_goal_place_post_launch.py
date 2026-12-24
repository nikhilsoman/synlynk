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
    with closing(synlynk._get_db()) as conn:
        with conn:
            conn.execute("INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, placement_status) VALUES ('g1', 'Ship', 'Done', 'active', 'v2', 'unplaced')")
            conn.execute("INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) VALUES ('d1', 'topic', '2026-12-24', 'pm', 'approved', 'input', 'summary', 'decision', 'g1')")
        yield conn


def test_place_and_audit(state):
    assert any(f['kind'] == 'DECISION_GOAL_UNPLACED' and f['goal_id'] == 'g1' for f in find_roadmap_drift(state))
    assert db.cmd_goal_place_post_launch('g1', 'Later') == 0
    assert tuple(state.execute("SELECT placement_status, placement_reason, arc_version FROM goals WHERE goal_id='g1'").fetchone()) == ('post_launch', 'Later', 'v2')
    assert not any(f['kind'] == 'DECISION_GOAL_UNPLACED' and f['goal_id'] == 'g1' for f in find_roadmap_drift(state))
    rows = state.execute('SELECT item, kind, detail FROM flow_control_events').fetchall()
    assert len(rows) == 1
    assert tuple(rows[0][:2]) == ('roadmap', 'place_post_launch')
    assert json.loads(rows[0][2]) == {'goal_id': 'g1', 'reason': 'Later', 'role': 'pm', 'previous_placement_status': 'unplaced'}


def test_invalid_inputs_and_authority(state, monkeypatch):
    with pytest.raises(ValueError):
        db.cmd_goal_place_post_launch('g1', '  ')
    with pytest.raises(ValueError):
        db.cmd_goal_place_post_launch('missing', 'Later')
    with pytest.raises(RuntimeError):
        db.cmd_goal_place_post_launch('g1', 'Later', role='dev')
    monkeypatch.setenv('SYNLYNK_COMPANION', '1')
    with pytest.raises(RuntimeError):
        db.cmd_goal_place_post_launch('g1', 'Later')


def test_audit_failure_rolls_back(state, monkeypatch):
    def fail(*args):
        raise RuntimeError('audit failure')
    monkeypatch.setattr(flow_control, 'record_event_in', fail)
    with pytest.raises(RuntimeError, match='audit failure'):
        db.cmd_goal_place_post_launch('g1', 'Later')
    assert tuple(state.execute("SELECT placement_status, placement_reason FROM goals WHERE goal_id='g1'").fetchone()) == ('unplaced', None)
