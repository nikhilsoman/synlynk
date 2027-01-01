"""PM sweep pre-spawn guard: caps and double-claim run before any job starts."""

import sqlite3
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock

from synlynk.pm_sweep_guard import (
    DEFAULT_PM_SWEEP_GUARD,
    evaluate_pre_spawn,
    load_guard_config,
)


def _cost_db():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """CREATE TABLE cost_entries (
               session_date TEXT NOT NULL,
               total_cost_usd REAL
           )"""
    )
    conn.execute(
        """CREATE VIEW cost_entries_effective AS
           SELECT session_date, total_cost_usd FROM cost_entries"""
    )
    conn.execute(
        """CREATE TABLE work_items (
               work_item_id TEXT PRIMARY KEY
           )"""
    )
    conn.execute(
        """CREATE TABLE work_item_aliases (
               alias TEXT, kind TEXT, work_item_id TEXT
           )"""
    )
    conn.execute(
        """CREATE TABLE attempts (
               attempt_id TEXT, work_item_id TEXT, status TEXT,
               owner_session TEXT
           )"""
    )
    return conn


def _enforce(**overrides):
    cfg = dict(DEFAULT_PM_SWEEP_GUARD)
    cfg["enabled"] = True
    cfg["mode"] = "enforce"
    cfg.update(overrides)
    return cfg


def test_default_config_is_off_and_observe():
    loaded = load_guard_config({})
    assert loaded["enabled"] is False
    assert loaded["mode"] == "observe"
    assert loaded["max_cost_per_job_usd"] == 3.0
    assert loaded["max_cost_per_day_usd"] == 60.0
    assert loaded["max_cost_per_week_usd"] == 300.0
    assert loaded["max_concurrent_jobs"] == 3


def test_disabled_guard_does_not_block_even_when_caps_would_breach():
    verdict = evaluate_pre_spawn(
        None,
        story_id="story-1",
        estimate_usd=100.0,
        active_jobs=9,
        already_claimed=True,
        config={"pm_sweep_guard": {"enabled": False, "mode": "enforce"}},
    )
    assert verdict["blocks_spawn"] is False
    assert verdict["decision"] == "allow"


def test_observe_reports_breaches_without_blocking():
    conn = _cost_db()
    conn.execute(
        "INSERT INTO cost_entries VALUES (?, ?)",
        ("2026-12-29", 59.0),
    )
    verdict = evaluate_pre_spawn(
        conn,
        story_id="story-1",
        estimate_usd=3.0,
        sweep_role="pm",
        active_jobs=3,
        already_claimed=True,
        config=_enforce(mode="observe"),
        now=datetime(2026, 12, 29, 12, tzinfo=timezone.utc),
    )
    assert verdict["blocks_spawn"] is False
    assert "daily_cost_cap" in verdict["reasons"]
    assert "concurrent_job_cap" in verdict["reasons"]
    assert "double_claim" in verdict["reasons"]


def test_enforce_refuses_before_spawn_callback():
    spawned = MagicMock()
    verdict = evaluate_pre_spawn(
        None,
        story_id="story-1",
        estimate_usd=3.01,
        active_jobs=0,
        already_claimed=False,
        config=_enforce(),
        spawn=spawned,
    )
    assert verdict["blocks_spawn"] is True
    assert verdict["reasons"] == ["per_job_cost_cap"]
    spawned.assert_not_called()


def test_enforce_refuses_week_cap_and_double_claim_from_ledger():
    conn = _cost_db()
    conn.execute("INSERT INTO cost_entries VALUES ('2026-12-28', 298.0)")
    conn.execute("INSERT INTO work_items VALUES ('item-1')")
    conn.execute(
        "INSERT INTO work_item_aliases VALUES ('story-9', 'story', 'item-1')"
    )
    conn.execute(
        "INSERT INTO attempts VALUES ('a1', 'item-1', 'active', 'pm:1')"
    )
    verdict = evaluate_pre_spawn(
        conn,
        story_id="story-9",
        estimate_usd=3.0,
        sweep_role="pm",
        config=_enforce(),
        now=datetime(2026, 12, 29, 12, tzinfo=timezone.utc),
    )
    assert verdict["blocks_spawn"] is True
    assert "weekly_cost_cap" in verdict["reasons"]
    assert "double_claim" in verdict["reasons"]


def test_enforce_allows_when_inside_caps_and_unclaimed():
    conn = _cost_db()
    conn.execute("INSERT INTO cost_entries VALUES ('2026-12-29', 1.0)")
    verdict = evaluate_pre_spawn(
        conn,
        story_id="story-free",
        estimate_usd=3.0,
        sweep_role="pm",
        config=_enforce(),
        now=datetime(2026, 12, 29, 12, tzinfo=timezone.utc),
        spawn=lambda: "started",
    )
    assert verdict["blocks_spawn"] is False
    assert verdict["decision"] == "allow"
    assert verdict["spawn_result"] == "started"


def test_unreadable_ledger_fails_closed_only_in_enforce():
    conn = sqlite3.connect(":memory:")
    enforce = evaluate_pre_spawn(
        conn,
        story_id="story-1",
        estimate_usd=1.0,
        sweep_role="pm",
        config=_enforce(),
        now=datetime(2026, 12, 29, tzinfo=timezone.utc),
    )
    observe = evaluate_pre_spawn(
        conn,
        story_id="story-1",
        estimate_usd=1.0,
        sweep_role="pm",
        config=_enforce(mode="observe"),
        now=datetime(2026, 12, 29, tzinfo=timezone.utc),
    )
    assert enforce["blocks_spawn"] is True
    assert "cost_unavailable" in enforce["reasons"]
    assert observe["blocks_spawn"] is False
    assert "cost_unavailable" in observe["reasons"]


def test_route_ready_story_does_not_spawn_when_guard_enforces(monkeypatch):
    from synlynk import tpm_sweep

    monkeypatch.setattr(
        "synlynk.pm_sweep_guard.load_workspace_guard",
        lambda repo_root=".": _enforce(),
    )
    monkeypatch.setattr(
        "synlynk.pm_sweep_guard.evaluate_pre_spawn",
        lambda *args, **kwargs: {
            "enabled": True,
            "mode": "enforce",
            "decision": "refuse",
            "reasons": ["double_claim"],
            "blocks_spawn": True,
        },
    )
    dispatched = MagicMock()
    monkeypatch.setattr(tpm_sweep, "dispatch_agent", dispatched)
    routed = tpm_sweep.route_ready_story(
        {"story_id": "story-1", "title": "t", "role": "dev"},
        "codex",
        "implement",
    )
    assert routed["spawned"] is False
    assert routed["refused"] == ["double_claim"]
    dispatched.assert_not_called()


def test_unknown_mode_falls_back_to_observe():
    loaded = load_guard_config({"pm_sweep_guard": {"enabled": True, "mode": "act"}})
    assert loaded["mode"] == "observe"


@pytest.mark.parametrize(("spend", "claimed", "mode", "reasons"), [
    (0, False, "enforce", []),
    (59, False, "enforce", ["daily_cost_cap"]),
    (0, True, "enforce", ["double_claim"]),
    (59, True, "observe", ["double_claim", "daily_cost_cap"]),
])
def test_pm_checks_candidate_against_real_ledger(
    monkeypatch, tmp_path, capsys, spend, claimed, mode, reasons,
):
    from synlynk import pm_agent

    path = tmp_path / "state.db"
    conn = _cost_db()
    conn.execute("INSERT INTO cost_entries VALUES (?, ?)",
                 (datetime.now(timezone.utc).date().isoformat(), spend))
    if claimed:
        conn.execute("INSERT INTO work_item_aliases VALUES ('story-1', 'story', 'item')")
        conn.execute("INSERT INTO attempts VALUES ('a1', 'item', 'active', 'pm:1')")
    conn.commit()
    ledger = sqlite3.connect(path)
    conn.backup(ledger)
    ledger.close()
    conn.close()
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(path))
    monkeypatch.setattr("synlynk.pm_sweep_guard.load_workspace_guard",
                        lambda: _enforce(mode=mode, max_cost_per_job_usd=2))
    monkeypatch.setattr(pm_agent, "save_radar_opportunities", MagicMock())
    spawn = MagicMock(return_value={"returncode": 0, "stdout": '{"result": "{}"}'})
    monkeypatch.setattr(pm_agent, "_invoke_headless_claude", spawn)

    result = pm_agent.cmd_pm_sweep(story_id="story-1", estimate_usd=1.5)

    if reasons and mode == "enforce":
        assert result == {"refused": True, "reasons": reasons}
        spawn.assert_not_called()
    else:
        assert result == {}
        spawn.assert_called_once()
    if reasons:
        assert ",".join(reasons) in capsys.readouterr().err


@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_tpm_missing_ledger_does_not_create_state(monkeypatch, tmp_path, caplog, mode):
    from synlynk import tpm_sweep

    path = tmp_path / "missing" / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(path))
    monkeypatch.setattr("synlynk.pm_sweep_guard.load_workspace_guard",
                        lambda: _enforce(mode=mode))
    spawn = MagicMock()
    monkeypatch.setattr(tpm_sweep, "dispatch_agent", spawn)

    routed = tpm_sweep.route_ready_story(
        {"story_id": "story-1", "title": "t"}, "codex", "review",
    )

    assert not path.parent.exists()
    assert "cost_unavailable" in caplog.text
    assert routed["spawned"] is (mode == "observe")
    assert spawn.call_count == int(mode == "observe")
