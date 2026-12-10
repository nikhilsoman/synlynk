"""``synlynk exec`` must isolate the personal GitHub login (gh:#5764 F2)."""

import os
import shutil
import stat
import subprocess

import pytest

from synlynk import dispatch, gh_shim


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN",
        "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH",
        "GH_CONFIG_DIR",
    ):
        monkeypatch.delenv(key, raising=False)
    return tmp_path


def _env():
    env, shim_dir = dispatch._exec_child_env()
    try:
        return env
    finally:
        shim_dir.cleanup()


def test_exec_env_isolates_gh_config_dir(clean_env):
    env = _env()
    assert env["GH_CONFIG_DIR"].startswith(str(clean_env))
    assert env["GH_CONFIG_DIR"].endswith(os.path.join("gh-config", "exec"))
    assert oct(os.stat(env["GH_CONFIG_DIR"]).st_mode & 0o777) == "0o700"


def test_exec_env_keeps_shim_on_path_and_sets_no_token(clean_env):
    env = _env()
    assert env["SYNLYNK_HARNESS"] == "1"
    assert env["PATH"].split(os.pathsep)[0] == env["SYNLYNK_SHIM_DIR"]
    assert "GH_TOKEN" not in env and "GITHUB_TOKEN" not in env


@pytest.mark.parametrize(
    "key",
    ["GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"],
)
def test_exec_env_strips_inherited_tokens(clean_env, monkeypatch, key):
    monkeypatch.setenv(key, "personal-token-value")
    assert key not in _env()


def test_exec_env_disables_git_credential_helpers(clean_env):
    env = _env()
    assert env["GIT_CONFIG_COUNT"] == "1"
    assert env["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert env["GIT_CONFIG_VALUE_0"] == ""
    assert env["GIT_TERMINAL_PROMPT"] == "0"


def test_exec_env_does_not_inherit_host_auth_opt_in(clean_env, monkeypatch):
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    env = _env()
    assert "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH" not in env


def test_exec_env_host_auth_opt_in_is_the_only_way_to_unisolate(clean_env, monkeypatch):
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    env = _env()
    assert "GH_CONFIG_DIR" not in env or not env["GH_CONFIG_DIR"].endswith(
        os.path.join("gh-config", "exec")
    )


@pytest.mark.skipif(shutil.which("gh") is None, reason="gh not installed")
def test_real_gh_by_absolute_path_is_unauthenticated(clean_env):
    env = _env()
    real_gh = shutil.which("gh", path=os.environ.get("PATH", ""))
    result = subprocess.run(
        [real_gh, "auth", "status"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "not logged in" in (result.stdout + result.stderr).lower()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_git_credential_fill_returns_no_password(clean_env):
    env = _env()
    result = subprocess.run(
        ["git", "credential", "fill"],
        env=env,
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert "password=" not in result.stdout


def test_exec_env_role_path_resolves_role_token(clean_env, monkeypatch, tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_gh = fake_bin / "gh"
    fake_gh.write_text("#!/bin/sh\nprintf 'gh-ran:%s' \"$GH_TOKEN\"\n")
    fake_gh.chmod(stat.S_IRWXU)
    monkeypatch.setenv("PATH", str(fake_bin))
    monkeypatch.setattr(dispatch, "_resolve_dispatch_gh_token", lambda role: "role-token")

    env = _env()
    env["SYNLYNK_GH_ROLE"] = "pm"
    result = gh_shim.run_gh(["--version"], env=env, capture_output=True, text=True)

    assert result.returncode == 0
    assert result.stdout == "gh-ran:role-token"
