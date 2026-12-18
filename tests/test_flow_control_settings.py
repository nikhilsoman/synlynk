import json
import sqlite3

from synlynk import flow_control


def test_defaults_when_unset(monkeypatch):
    monkeypatch.setattr(flow_control, "_load_config", lambda: {})
    assert flow_control.setting("worktrees.max") == 150
    assert flow_control.setting("worktrees.prune_on_preflight") is True
    assert flow_control.setting("wip.soft") == 15
    assert flow_control.setting("wip.hard") == 30
    assert flow_control.setting("wip.cache_minutes") == 5
    assert flow_control.setting("wip.stale_cache_minutes") == 30
    assert flow_control.setting("review.max_attempts") == 3
    assert flow_control.setting("review.exclusion_days") == 7
    assert flow_control.setting("stale.days") == 14
    assert flow_control.setting("stale.grace_days") == 7
    for item in ("worktrees", "wip", "review", "stale"):
        assert flow_control.setting(f"{item}.min_observe_days") == 7
        assert flow_control.mode(item) == "observe"


def test_flow_control_survives_load_config(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    workspace = tmp_path / ".synlynk" / "workspace.json"
    workspace.parent.mkdir()
    workspace.write_text(json.dumps({"flow_control": {"worktrees": {"max": 90, "mode": "enforce"}}}))
    assert flow_control.setting("worktrees.max") == 90
    assert flow_control.mode("worktrees") == "enforce"
    workspace.write_text(json.dumps({"flow_control": {"worktrees": {"max": 100, "mode": "invalid"}}}))
    assert flow_control.setting("worktrees.max") == 100
    assert flow_control.mode("worktrees") == "observe"


def test_record_event(monkeypatch, tmp_path):
    db = tmp_path / "state.db"
    monkeypatch.setattr(flow_control, "_get_db", lambda: sqlite3.connect(db))
    assert flow_control.record_event("worktrees", "would_prune", {"n": 1})
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT item, kind, detail FROM flow_control_events").fetchone() == (
            "worktrees", "would_prune", '{"n": 1}'
        )


def test_record_event_returns_without_raising_when_no_db(monkeypatch):
    monkeypatch.setattr(flow_control, "_get_db", lambda: None)
    assert flow_control.record_event("worktrees", "would_prune", {"n": 1}) is False
