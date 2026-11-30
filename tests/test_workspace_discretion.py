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
