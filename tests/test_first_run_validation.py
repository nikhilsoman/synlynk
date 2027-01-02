import json
import os
import subprocess
import sys
from importlib import import_module
from pathlib import Path

import pytest

import synlynk
from synlynk import doctor
from synlynk.cli import main


@pytest.fixture(autouse=True)
def disable_update_checks(monkeypatch):
    monkeypatch.setattr(import_module("synlynk.upgrade"), "check_for_updates_background", lambda: None)


@pytest.mark.parametrize("command", ["doctor", "status", "launch"])
def test_commands_outside_git(tmp_path, monkeypatch, capsys, command):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc:
        main([command])
    assert exc.value.code != 0
    captured = capsys.readouterr()
    lines = (captured.out + captured.err).splitlines()
    assert len(lines) == 1
    assert "git init" in lines[0]


@pytest.mark.parametrize("args", [("status", "--json"), ("doctor",), ("launch",)])
def test_module_entrypoint_outside_git(tmp_path, args):
    env = os.environ.copy()
    env.pop("SYNLYNK_ALLOW_CWD_FALLBACK", None)
    env["PYTHONPATH"] = str(Path(synlynk.__file__).resolve().parent.parent)
    result = subprocess.run(
        [sys.executable, "-m", "synlynk", *args],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert "git init" in result.stderr


@pytest.fixture
def fresh_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    monkeypatch.setattr(
        synlynk, "_check_agent_functional", lambda cli: "1.0" if cli == "codex" else None
    )
    monkeypatch.setattr(synlynk, "AGENT_DISCOVERY_DEFAULTS", {})
    monkeypatch.setattr("synlynk.probe_binding.probe_harness_live",
                        lambda name, **kwargs: {"auth_verified": False})
    synlynk.init(non_interactive=True, quiet=True)
    return tmp_path


@pytest.mark.parametrize("missing_policy", [False, True])
def test_first_capability_report(fresh_project, capsys, missing_policy):
    if missing_policy:
        (fresh_project / ".synlynk/policy.json").unlink()
    capsys.readouterr()
    assert main(["capability", "report"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert "synlynk " in lines[0]


def test_fresh_init_schema_and_fleet(fresh_project, capsys):
    assert doctor._hc_config_schema().status == "ok"
    assert doctor._hc_policy_schema().status == "ok"
    capsys.readouterr()
    assert main(["status", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fleet"]["attached"] == 0
    assert payload["fleet"]["total"] == 1
    assert payload["agents"]["codex"]["readiness"]["state"] == "installed"
    assert payload["sweeps"] == []
    assert main(["status"]) == 0
    output = capsys.readouterr().out
    assert "FLEET   0/1" in output
    assert "STALLED" not in output
    assert "overdue" not in output


def test_doctor_skips_unconfigured_claude(fresh_project, monkeypatch):
    monkeypatch.setattr(doctor, "_CLAUDE_SETTINGS_PATH", fresh_project / "missing.json")
    monkeypatch.setattr(doctor, "_workspace_is_fresh", lambda: False)
    assert doctor._hc_native_capture().status == "ok"
    assert doctor._configured_harnesses(synlynk.load_config()) == {"codex"}
    assert doctor._hc_instruction_files().status == "ok"


def test_doctor_summarizes_unavailable_harnesses(fresh_project, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "HEALTH_CHECKS", [doctor._hc_native_capture])
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        main(["doctor"])
    assert exc.value.code == 0
    output = capsys.readouterr().out
    assert output.count("Harnesses unavailable") == 1
    assert "doctor [claude]" not in output
    assert "Claude settings" not in output
