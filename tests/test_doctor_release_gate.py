from types import SimpleNamespace

import pytest

from synlynk import doctor


@pytest.fixture
def authority(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("synlynk.release_authority.validate_release_authority", lambda root: ("0.41.0", []))
    return tmp_path


def run_doctor(capsys):
    code = doctor.cmd_doctor(SimpleNamespace(version=True))
    return code, capsys.readouterr().out


def test_off_gate_is_closed(authority, monkeypatch, capsys):
    monkeypatch.setattr("synlynk.policy.load_policy", lambda root: {"release_authority": {}})
    code, output = run_doctor(capsys)
    assert code == 0
    assert "mode=off" in output and "approvers=0" in output
    assert "closed" in output and "ticket=not checked" in output


def test_enforce_without_approvers_is_error(authority, monkeypatch, capsys):
    monkeypatch.setattr("synlynk.policy.load_policy", lambda root: {"release_authority": {"approval_gate_mode": "enforce", "approvers": []}})
    code, output = run_doctor(capsys)
    assert code == 1
    assert "mode=enforce" in output and "approvers=0" in output
    assert "error" in output.lower()


def test_reports_ticket_state(authority, monkeypatch, capsys):
    monkeypatch.setattr("synlynk.policy.load_policy", lambda root: {"release_authority": {"approval_gate_mode": "dry_run", "approvers": ["alice"]}})
    monkeypatch.setattr("synlynk.release_sop._approval_repo", lambda root: "owner/repo")
    monkeypatch.setattr("synlynk.release_approval_github.find_approval_ticket", lambda runner, repo, version: {"state": "open", "number": 42})
    code, output = run_doctor(capsys)
    assert code == 0
    assert "mode=dry_run" in output and "approvers=1" in output
    assert "ticket=open" in output and "42" in output
