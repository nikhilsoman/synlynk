import pytest

from synlynk.policy import DEFAULT_WORKSPACE_POLICY, load_policy
from synlynk.release_gate_config import GateConfig, load_gate_config


def test_defaults_are_off_and_closed():
    cfg = load_gate_config({"release_authority": {"can_cut_release": ["pm"]}})
    assert cfg == GateConfig(mode="off", approvers=[], ttl_hours=72)


def test_enforce_requires_approvers():
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "enforce", "approvers": []}})


def test_unknown_mode_rejected():
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "yes"}})


def test_ttl_capped_at_168():
    cfg = load_gate_config({"release_authority": {"approval_ttl_hours": 9999}})
    assert cfg.ttl_hours == 168


def test_approver_must_not_be_bot_login():
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "dry_run", "approvers": ["x[bot]"]}})


def test_enforce_with_valid_approvers_succeeds():
    cfg = load_gate_config({
        "release_authority": {
            "approval_gate_mode": "enforce",
            "approvers": ["nikhil"],
            "approval_ttl_hours": 48,
        }
    })
    assert cfg == GateConfig(mode="enforce", approvers=["nikhil"], ttl_hours=48)


@pytest.mark.parametrize("bad_approvers", ["nikhil", None, 123, [""], ["  "], [123]])
def test_invalid_approvers_rejected(bad_approvers):
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "dry_run", "approvers": bad_approvers}})


@pytest.mark.parametrize("bad_ttl", [0, -1, True, False, "abc", None])
def test_invalid_ttl_rejected(bad_ttl):
    with pytest.raises((ValueError, TypeError)):
        load_gate_config({"release_authority": {"approval_ttl_hours": bad_ttl}})


@pytest.mark.parametrize("bad_policy", ["not-a-dict", [], {"release_authority": "bad"}, {"release_authority": []}])
def test_malformed_policy_structure_rejected(bad_policy):
    with pytest.raises(ValueError):
        load_gate_config(bad_policy)


def test_policy_defaults_produce_closed_gate_config(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    repo.mkdir()
    default_ra = DEFAULT_WORKSPACE_POLICY["defaults"]["release_authority"]
    assert default_ra["approval_gate_mode"] == "off"
    assert default_ra["approvers"] == []
    assert default_ra["approval_ttl_hours"] == 72

    policy = load_policy(repo_path=str(repo), workspace_name="default")
    cfg = load_gate_config(policy)
    assert cfg == GateConfig(mode="off", approvers=[], ttl_hours=72)


def test_dry_run_is_a_valid_mode():
    cfg = load_gate_config({"release_authority": {"approval_gate_mode": "dry_run"}})
    assert cfg.mode == "dry_run"
