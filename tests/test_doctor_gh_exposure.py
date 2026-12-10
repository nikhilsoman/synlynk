from unittest import mock

from synlynk import doctor


def test_gh_exposure_check_reports_personal_login_without_failing(monkeypatch):
    monkeypatch.delenv("GH_CONFIG_DIR", raising=False)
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
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / ".synlynk" / "gh-config" / "exec"))
    with mock.patch.object(doctor, "_gh_auth_status_text", return_value="You are not logged in"):
        assert doctor._check_gh_exposure()["status"] == "ok"
