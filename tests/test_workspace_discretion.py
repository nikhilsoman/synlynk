import json

import pytest

from synlynk.policy import load_policy
from synlynk.workspace_discretion import (
    DEFAULT_DISCRETION,
    get_workspace_discretion,
    set_workspace_discretion,
)


def test_workspace_discretion_defaults_to_balanced_levels(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    assert get_workspace_discretion("default") == DEFAULT_DISCRETION


def test_workspace_discretion_persists_each_slider_independently(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    result = set_workspace_discretion("acme", governs=5, review=2, charter=4)

    assert result == {"governs": 5, "review": 2, "charter": 4}
    assert get_workspace_discretion("acme") == result
    saved = json.loads((tmp_path / ".synlynk/workspaces/acme/policy.json").read_text())
    assert saved["defaults"]["workspace_discretion"] == result


def test_workspace_discretion_rejects_unknown_or_out_of_range_values(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    with pytest.raises(ValueError, match="governs must be an integer from 0 to 5"):
        set_workspace_discretion("acme", governs=6)
    with pytest.raises(ValueError, match="review must be an integer from 0 to 5"):
        set_workspace_discretion("acme", review="high")
    with pytest.raises(ValueError, match="unknown discretion slider: foo"):
        set_workspace_discretion("acme", foo=1)


@pytest.mark.parametrize("stored", [9, "high", None])
def test_workspace_discretion_defaults_invalid_stored_values(tmp_path, monkeypatch, stored):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".synlynk/workspaces/acme/policy.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"defaults": {"workspace_discretion": {"governs": stored}}}))

    assert get_workspace_discretion("acme") == DEFAULT_DISCRETION


def test_workspace_discretion_defaults_non_dict_block(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".synlynk/workspaces/acme/policy.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"defaults": {"workspace_discretion": 3}}))

    assert get_workspace_discretion("acme") == DEFAULT_DISCRETION


def test_workspace_discretion_rejects_corrupt_existing_policy_without_overwrite(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".synlynk/workspaces/acme/policy.json"
    path.parent.mkdir(parents=True)
    original = '{"schema_version": 1, "defaults": {"merge_authority": {"can_merge": ["qa"]}}} trailing-garbage'
    path.write_text(original)

    with pytest.raises(json.JSONDecodeError):
        set_workspace_discretion("acme", governs=1)
    assert path.read_text() == original


def test_partial_repo_override_preserves_workspace_discretion_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    set_workspace_discretion("acme", governs=5, review=5, charter=5)
    repo = tmp_path / "repo"
    (repo / ".synlynk").mkdir(parents=True)
    (repo / ".synlynk/policy.json").write_text(json.dumps({"overrides": {"workspace_discretion": {"governs": 0}}}))

    assert load_policy(str(repo), workspace_name="acme")["workspace_discretion"] == {
        "governs": 0,
        "review": 5,
        "charter": 5,
    }


@pytest.mark.parametrize("name", ["../escape", "nested/name", ".."])
def test_workspace_discretion_rejects_path_like_workspace_names(tmp_path, monkeypatch, name):
    monkeypatch.setenv("HOME", str(tmp_path))

    with pytest.raises(ValueError, match="invalid workspace name"):
        set_workspace_discretion(name, governs=2)


def test_load_policy_exposes_workspace_discretion(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    set_workspace_discretion("acme", governs=1, review=3, charter=5)
    repo = tmp_path / "repo"
    repo.mkdir()

    assert load_policy(str(repo), workspace_name="acme")["workspace_discretion"] == {
        "governs": 1,
        "review": 3,
        "charter": 5,
    }
