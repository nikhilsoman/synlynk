"""Decision-to-goal linkage via `decide --goal` and `goal link --decision` (gh:#5792)."""

from __future__ import annotations

import pytest


def test_decide_record_forwards_goal_id(project_dir, monkeypatch):
    import synlynk

    monkeypatch.setattr(
        synlynk, "_run_agent_sync",
        lambda agent, prompt, timeout=120: f"Analysis from {agent}. Decision: proceed."
    )

    captured = {}
    real_record = synlynk.cmd_decision_record

    def fake_record(*args, **kwargs):
        captured.update(kwargs)
        return real_record(*args, **kwargs)

    monkeypatch.setattr(synlynk, "cmd_decision_record", fake_record)

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion) VALUES (?, ?, ?)",
        ("goal-aaaaaaaa", "Outcome", "Criterion"),
    )
    conn.commit()
    conn.close()

    synlynk.cmd_decide("Topic forwarding goal", panel=["claude"], record=True, goal_id="goal-aaaaaaaa")

    assert captured.get("goal_id") == "goal-aaaaaaaa"

    conn = synlynk._get_db()
    row = conn.execute(
        "SELECT goal_id FROM decisions WHERE topic=?", ("Topic forwarding goal",)
    ).fetchone()
    conn.close()
    assert row == ("goal-aaaaaaaa",)


def test_decision_link_goal_success_sets_goal_id_and_writes_event(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion) VALUES (?, ?, ?)",
        ("goal-bbbbbbbb", "Outcome", "Criterion"),
    )
    conn.execute(
        "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("dec-11111111", "Topic", "2026-12-24", "[]", "approved", "{}", "synthesis", "Decision: go"),
    )
    conn.commit()
    conn.close()

    db.cmd_decision_link_goal("dec-11111111", "goal-bbbbbbbb")

    conn = synlynk._get_db()
    try:
        row = conn.execute(
            "SELECT goal_id FROM decisions WHERE decision_id=?", ("dec-11111111",)
        ).fetchone()
        assert row == ("goal-bbbbbbbb",)

        event = conn.execute(
            "SELECT item, kind, detail FROM flow_control_events WHERE item='decision' AND kind='link_goal'"
        ).fetchone()
        assert event is not None
        import json
        detail = json.loads(event[2])
        assert detail["decision_id"] == "dec-11111111"
        assert detail["goal_id"] == "goal-bbbbbbbb"
    finally:
        conn.close()


def test_decision_link_goal_refuses_unknown_decision(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion) VALUES (?, ?, ?)",
        ("goal-cccccccc", "Outcome", "Criterion"),
    )
    conn.commit()
    conn.close()

    with pytest.raises(ValueError):
        db.cmd_decision_link_goal("dec-does-not-exist", "goal-cccccccc")


def test_decision_link_goal_refuses_unknown_goal(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("dec-22222222", "Topic", "2026-12-24", "[]", "approved", "{}", "synthesis", "Decision: go"),
    )
    conn.commit()
    conn.close()

    with pytest.raises(ValueError):
        db.cmd_decision_link_goal("dec-22222222", "goal-does-not-exist")


def test_decision_link_goal_clears_arc_no_decision_drift(tmp_path, monkeypatch):
    import synlynk
    import synlynk.db as db
    from synlynk.roadmap_drift import find_roadmap_drift

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    conn = synlynk._get_db()
    conn.execute("INSERT INTO roadmap_arcs (version, status, goal_id) VALUES (?, ?, ?)",
                 ("v9.9.0", "active", "goal-dddddddd"))
    conn.execute(
        "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("dec-33333333", "Topic", "2026-12-24", "[]", "approved", "{}", "synthesis", "Decision: go"),
    )
    conn.commit()
    conn.close()

    conn = synlynk._get_db()
    try:
        findings = find_roadmap_drift(conn)
    finally:
        conn.close()
    assert any(
        f["kind"] == "ARC_NO_DECISION" and f["arc_version"] == "v9.9.0" for f in findings
    )

    db.cmd_decision_link_goal("dec-33333333", "goal-dddddddd")

    conn = synlynk._get_db()
    try:
        findings = find_roadmap_drift(conn)
    finally:
        conn.close()
    assert not any(
        f["kind"] == "ARC_NO_DECISION" and f["arc_version"] == "v9.9.0" for f in findings
    )
