from unittest import mock

import pytest

from synlynk import doctor

_TOKEN_VARS = (
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_ENTERPRISE_TOKEN",
    "GITHUB_ENTERPRISE_TOKEN",
)


@pytest.fixture(autouse=True)
def _clean_gh_env(monkeypatch):
    """Keep ambient credentials from the developer's shell out of every test."""
    for name in _TOKEN_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("GH_CONFIG_DIR", raising=False)


def test_gh_exposure_check_reports_personal_login_without_failing():
    with mock.patch.object(
        doctor,
        "_gh_auth_status_text",
        return_value="Logged in to github.com account someone (keyring)",
    ):
        result = doctor._check_gh_exposure()
    assert result["status"] == "warn"
    assert "personal" in result["detail"].lower()
    assert "synlynk exec" in result["detail"]


def test_gh_exposure_check_ok_when_isolated(monkeypatch, tmp_path):
    # HOME must point at tmp_path so the managed root (~/.synlynk/gh-config)
    # resolves under it; otherwise the isolation-prefix branch is never taken
    # and the test passes through the "not logged in" path instead.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / ".synlynk" / "gh-config" / "exec"))
    with mock.patch.object(doctor, "_gh_auth_status_text") as auth_status:
        result = doctor._check_gh_exposure()
    assert result["status"] == "ok"
    assert "isolated" in result["detail"]
    auth_status.assert_not_called()


def test_gh_exposure_check_outside_managed_root_is_not_treated_as_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "elsewhere"))
    with mock.patch.object(
        doctor,
        "_gh_auth_status_text",
        return_value="Logged in to github.com account someone (keyring)",
    ):
        assert doctor._check_gh_exposure()["status"] == "warn"


@pytest.mark.parametrize("name", _TOKEN_VARS)
def test_gh_exposure_check_warns_on_token_env_even_when_config_isolated(
    monkeypatch, tmp_path, name
):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / ".synlynk" / "gh-config" / "exec"))
    monkeypatch.setenv(name, "ghp_not_a_real_token")
    with mock.patch.object(doctor, "_gh_auth_status_text", return_value="You are not logged in"):
        result = doctor._check_gh_exposure()
    assert result["status"] == "warn"
    assert name in result["detail"]
    assert "synlynk exec" in result["detail"]
    # The token value itself must never be echoed into doctor output.
    assert "ghp_not_a_real_token" not in result["detail"]
