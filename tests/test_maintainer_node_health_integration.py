import json
import os
import sqlite3
import time
from unittest.mock import patch

from synlynk.autonomy import AutonomyLevel
from synlynk.maintainer import run_maintainer_wake_cycle


def test_wake_cycle_includes_worktree_hygiene_cycle_slas_and_node_health(tmp_path):
    with patch("synlynk.maintainer.get_agent_autonomy_level", return_value=AutonomyLevel.L1_ADVISORY), \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed": 0}) as m_wt, \
         patch("synlynk.maintainer.enforce_cycle_slas", return_value=[]) as m_sla, \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}) as m_nh:
        res = run_maintainer_wake_cycle(str(tmp_path))
    assert m_wt.called
    assert m_sla.called
    assert m_nh.called
    assert "worktree_hygiene" in res
    assert "cycle_slas" in res
    assert "node_health" in res


def test_wake_cycle_passes_autonomy_level_and_workspace_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    ws_cfg = {
        "schema_version": 1,
        "maintainer": {"stale_worktree_ttl_days": 11},
        "cycle_sla": {"per_stage_hours": {"goal": 12}, "breach_action": "auto_nudge"},
        "node_health": {"warn_free_pct": 25},
    }
    (synlynk_dir / "workspace.json").write_text(json.dumps(ws_cfg), encoding="utf-8")

    monkeypatch.setattr("synlynk.maintainer.triage_sentinel_alerts", lambda **kwargs: [])
    monkeypatch.setattr(
        "synlynk.maintainer.run_backlog_burndown_sweep",
        lambda **kwargs: {"closed": [], "sprint_staged": None, "clustered": {}},
    )
    monkeypatch.setattr("synlynk.maintainer.cmd_maintainer_sweep", lambda **kwargs: 0)

    with patch("synlynk.maintainer.get_agent_autonomy_level", return_value=AutonomyLevel.L2_GATED) as m_aut, \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed_safe": []}) as m_wt, \
         patch("synlynk.maintainer.enforce_cycle_slas", return_value=[]) as m_sla, \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}) as m_nh:
        res = run_maintainer_wake_cycle(repo_root=str(tmp_path))

    m_aut.assert_called_once_with("maintainer")
    assert m_wt.call_args.kwargs["repo_root"] == str(tmp_path)
    assert m_wt.call_args.kwargs["autonomy_level"] == AutonomyLevel.L2_GATED
    assert m_wt.call_args.kwargs["stale_ttl_days"] == 11

    assert m_sla.call_args.kwargs["autonomy_level"] == AutonomyLevel.L2_GATED
    assert m_sla.call_args.kwargs["config"] == ws_cfg["cycle_sla"]
    assert m_sla.call_args.kwargs["sentinel_path"] == os.path.join(str(tmp_path), ".synlynk", "sentinel.md")

    assert m_nh.call_args.kwargs["repo_root"] == str(tmp_path)
    assert m_nh.call_args.kwargs["synlynk_home"] == os.path.join(str(tmp_path), ".synlynk")
    assert m_nh.call_args.kwargs["autonomy_level"] == AutonomyLevel.L2_GATED
    assert m_nh.call_args.kwargs["sentinel_path"] == os.path.join(str(tmp_path), ".synlynk", "sentinel.md")

    assert res["worktree_hygiene"] == {"removed_safe": []}
    assert res["cycle_slas"] == {"actions": [], "breached": 0}
    assert res["node_health"] == {"status": "ok"}


def test_wake_cycle_records_exceptions_without_crashing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    monkeypatch.setattr("synlynk.maintainer.triage_sentinel_alerts", lambda **kwargs: [])
    monkeypatch.setattr(
        "synlynk.maintainer.run_backlog_burndown_sweep",
        lambda **kwargs: {"closed": [], "sprint_staged": None, "clustered": {}},
    )
    monkeypatch.setattr("synlynk.maintainer.cmd_maintainer_sweep", lambda **kwargs: 0)

    with patch("synlynk.maintainer.get_agent_autonomy_level", side_effect=RuntimeError("db down")), \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", side_effect=RuntimeError("wt boom")), \
         patch("synlynk.maintainer.enforce_cycle_slas", side_effect=ValueError("sla boom")), \
         patch("synlynk.maintainer.run_node_health_check", side_effect=OSError("disk boom")):
        res = run_maintainer_wake_cycle(repo_root=str(tmp_path))

    assert "wt boom" in res["worktree_hygiene"]["error"]
    assert "sla boom" in res["cycle_slas"]["error"]
    assert "disk boom" in res["node_health"]["error"]
    assert all(isinstance(v, dict) for v in res.values())


def test_wake_cycle_enforces_cycle_slas_for_active_goals(tmp_path, monkeypatch):
    from synlynk.db import _migrate_db

    monkeypatch.chdir(tmp_path)
    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "workspace.json").write_text(
        json.dumps({"cycle_sla": {"per_stage_hours": {"goal": 1}, "breach_action": "auto_nudge"}}),
        encoding="utf-8",
    )

    db_file = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_file))
    _migrate_db(conn)
    old_ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - 3 * 3600))
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, kind, created_at) "
        "VALUES ('goal-stale', 'Stale Goal', 'Done', 'active', 'feature', ?)",
        (old_ts,),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr("synlynk._get_db", lambda: sqlite3.connect(str(db_file)))
    monkeypatch.setattr("synlynk.maintainer.triage_sentinel_alerts", lambda **kwargs: [])
    monkeypatch.setattr(
        "synlynk.maintainer.run_backlog_burndown_sweep",
        lambda **kwargs: {"closed": [], "sprint_staged": None, "clustered": {}},
    )
    monkeypatch.setattr("synlynk.maintainer.cmd_maintainer_sweep", lambda **kwargs: 0)

    with patch("synlynk.maintainer.get_agent_autonomy_level", return_value=AutonomyLevel.L2_GATED), \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed_safe": []}), \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}):
        res = run_maintainer_wake_cycle(repo_root=str(tmp_path))

    assert res["cycle_slas"]["breached"] == 1
    assert res["cycle_slas"]["actions"][0]["goal_id"] == "goal-stale"
    assert res["cycle_slas"]["actions"][0]["action"] == "auto_nudge"
    sentinel_text = (synlynk_dir / "sentinel.md").read_text(encoding="utf-8")
    assert "CYCLE_SLA_BREACHED" in sentinel_text
    assert "goal-stale" in sentinel_text
