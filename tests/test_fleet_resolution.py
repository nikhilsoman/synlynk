import json
import sqlite3

import pytest
import synlynk
from synlynk.support_engineer import cmd_harness_list
from synlynk import status


def test_resolve_fleet_is_reexported():
    from synlynk.fleet import resolve_fleet

    assert synlynk.resolve_fleet is resolve_fleet


def test_first_run_commands_agree_on_shared_path(monkeypatch, tmp_path, capsys):
    from synlynk import rollback, wizard

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(synlynk, "AGENT_DISCOVERY_DEFAULTS", {})
    monkeypatch.setattr(synlynk, "load_config", lambda: {})
    codex = tmp_path / "codex"
    codex.write_text("#!/bin/sh\necho 'codex 1.0'\n")
    codex.chmod(0o755)

    class DiscoveryComplete(Exception):
        pass

    def stop_before_workspace_writes(*args, **kwargs):
        raise DiscoveryComplete

    monkeypatch.setattr(rollback, "rollback_checkpoint", stop_before_workspace_writes)
    with pytest.raises(DiscoveryComplete):
        synlynk.init(non_interactive=True)
    init_output = capsys.readouterr().out
    assert "codex 1.0" in init_output
    assert "(installed)" in init_output

    with sqlite3.connect(":memory:") as conn:
        payload = json.loads(status.cmd_status(
            db_conn=conn, json_output=True, include_worktree_hint=False,
        ))
    assert payload["agents"]["codex"]["availability"] == "installed"
    assert payload["fleet"]["attached"] == 0
    assert payload["agents"]["codex"]["attach_point_in_time"] == 0
    assert payload["agents"]["claude"]["availability"] == "unavailable"

    capsys.readouterr()
    cmd_harness_list()
    assert dict(line.split() for line in capsys.readouterr().out.splitlines()) == {
        name: entry["availability"] for name, entry in payload["agents"].items()
    }

    monkeypatch.setattr(synlynk, "_select_launch_tasks", lambda scan: [])
    monkeypatch.setattr(synlynk, "_returning_launch_summary", lambda scan: None)
    monkeypatch.setattr(wizard, "_launch_screen_preview", lambda task, scan: (True, "test"))
    dispatched = []

    def dispatch(**kwargs):
        dispatched.append(kwargs["agent"])
        return {"id": "test-job"}

    monkeypatch.setattr(synlynk, "dispatch_agent", dispatch)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    for agent, expected in (("codex", True), ("claude", False)):
        monkeypatch.setattr(wizard, "_launch_screen_tasks", lambda tasks, scan: {"agent": agent})
        assert wizard.cmd_launch_ftue(workspace={}) is expected
    assert dispatched == ["codex"]
    assert "claude is unavailable" in capsys.readouterr().out


def test_status_counts_only_configured_usable_routes(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(synlynk, "AGENT_DISCOVERY_DEFAULTS", {})
    monkeypatch.setattr(synlynk, "load_config", lambda: {"workgroup_agents": ["codex"]})
    monkeypatch.setattr("synlynk.probe_binding.probe_harness_live",
                        lambda name, **kwargs: {"auth_verified": True})
    for name in ("codex", "claude"):
        cli = tmp_path / name
        cli.write_text("#!/bin/sh\n")
        cli.chmod(0o755)

    with sqlite3.connect(":memory:") as conn:
        payload = json.loads(status.cmd_status(
            db_conn=conn, json_output=True, include_worktree_hint=False,
        ))
    assert payload["fleet"]["total"] == payload["fleet"]["attached"] == 1
    assert payload["agents"]["codex"]["readiness"]["usable"]
    assert payload["agents"]["claude"]["attach_point_in_time"] == 0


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
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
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
