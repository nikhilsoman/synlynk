import json

import synlynk
from synlynk.support_engineer import cmd_harness_list
from synlynk import status


def test_fleet_distinguishes_cli_installation_and_gateway_configuration(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(synlynk, "AGENT_DISCOVERY_DEFAULTS", {})
    monkeypatch.setattr(synlynk, "load_config", lambda: {})
    for name in ("codex", "synlynk"):
        executable = tmp_path / name
        executable.write_text(f"#!/bin/sh\necho '{name} 1.0'\n")
        executable.chmod(0o755)

    assert [agent["name"] for agent in synlynk.discover_agents()] == ["codex"]
    cmd_harness_list()
    output = capsys.readouterr().out
    assert "installed" in next(line for line in output.splitlines() if "codex" in line)
    assert "unavailable" in next(line for line in output.splitlines() if "openrouter" in line)

    registry = tmp_path / ".synlynk" / "registry.json"
    registry.parent.mkdir()
    registry.write_text(json.dumps({"gateways": {"openrouter": {"enabled": True}}}))
    assert synlynk.resolve_fleet()["openrouter"]["availability"] == "configured"
    assert synlynk.resolve_fleet()["openrouter"]["version"] is None


def test_launch_reports_missing_cli(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(synlynk, "load_config", lambda: {})
    monkeypatch.setattr(synlynk, "generate_context", lambda **kwargs: None)
    synlynk.cmd_launch("codex")
    assert "codex is unavailable" in capsys.readouterr().out


def test_status_uses_live_fleet_instead_of_stored_attachment(monkeypatch, tmp_path):
    import sqlite3

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(synlynk, "load_config", lambda: {})
    monkeypatch.setattr(synlynk, "_check_agent_functional", lambda cli: None)
    with sqlite3.connect(":memory:") as conn:
        conn.execute("CREATE TABLE harness_status (harness_name, attach_point_in_time)")
        conn.execute("INSERT INTO harness_status VALUES ('codex', 1)")
        payload = json.loads(status.cmd_status(
            db_conn=conn, json_output=True, include_worktree_hint=False,
        ))
    assert payload["fleet"]["attached"] == 0
    assert payload["agents"]["codex"]["availability"] == "unavailable"
