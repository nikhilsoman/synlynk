"""Tests for `synlynk epic open` / `synlynk epic rollup` (GA T9)."""

import subprocess

import pytest


def _git(args, cwd):
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
    )


@pytest.fixture
def repo_with_origin(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(["init", "-q"], repo)
    _git(["checkout", "-q", "-b", "main"], repo)
    _git(["config", "user.name", "test"], repo)
    _git(["config", "user.email", "test@example.com"], repo)
    _git(["commit", "-q", "--allow-empty", "-m", "init"], repo)

    bare = tmp_path / "origin.git"
    _git(["init", "-q", "--bare", str(bare)], tmp_path)
    _git(["remote", "add", "origin", str(bare)], repo)
    _git(["push", "-q", "-u", "origin", "main"], repo)
    return repo


def test_cmd_epic_open_creates_branch_from_origin_main(repo_with_origin, monkeypatch):
    from synlynk.epic import cmd_epic_open

    monkeypatch.chdir(repo_with_origin)
    result = cmd_epic_open("widgets")

    assert result == 0
    branch_check = _git(
        ["rev-parse", "--verify", "--quiet", "refs/heads/epic/widgets"],
        repo_with_origin,
    )
    assert branch_check.returncode == 0

    origin_main = _git(["rev-parse", "origin/main"], repo_with_origin).stdout.strip()
    epic_tip = _git(["rev-parse", "epic/widgets"], repo_with_origin).stdout.strip()
    assert origin_main == epic_tip


def test_cmd_epic_open_is_idempotent_when_branch_exists(repo_with_origin, monkeypatch, capsys):
    from synlynk.epic import cmd_epic_open

    monkeypatch.chdir(repo_with_origin)
    assert cmd_epic_open("widgets") == 0
    capsys.readouterr()

    result = cmd_epic_open("widgets")

    assert result == 0
    out = capsys.readouterr().out
    assert "already exists" in out


def test_cmd_epic_rollup_prints_gh_pr_create_args_without_network_write(
    repo_with_origin, monkeypatch, capsys
):
    from synlynk.epic import cmd_epic_rollup

    monkeypatch.chdir(repo_with_origin)

    called = {"run": False}
    real_run = subprocess.run

    def spy_run(cmd, *args, **kwargs):
        if cmd[:2] == ["gh", "pr"]:
            called["run"] = True
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)

    result = cmd_epic_rollup("widgets")

    assert result == 0
    assert called["run"] is False
    out = capsys.readouterr().out
    assert "gh pr create" in out
    assert "--base main" in out
    assert "--head epic/widgets" in out


def test_cli_epic_open_and_rollup_dispatch(repo_with_origin, monkeypatch):
    import synlynk.cli as cli_mod

    monkeypatch.chdir(repo_with_origin)

    calls = []
    monkeypatch.setattr(
        "synlynk.epic.cmd_epic_open", lambda name: calls.append(("open", name)) or 0
    )
    monkeypatch.setattr(
        "synlynk.epic.cmd_epic_rollup", lambda name: calls.append(("rollup", name)) or 0
    )

    monkeypatch.setattr("sys.argv", ["synlynk", "epic", "open", "widgets"])
    with pytest.raises(SystemExit) as exc_info:
        cli_mod.main()
    assert exc_info.value.code == 0

    monkeypatch.setattr("sys.argv", ["synlynk", "epic", "rollup", "widgets"])
    with pytest.raises(SystemExit) as exc_info:
        cli_mod.main()
    assert exc_info.value.code == 0

    assert calls == [("open", "widgets"), ("rollup", "widgets")]


def test_epic_open_and_rollup_registered_in_taxonomy():
    from synlynk.taxonomy import COMMAND_TAXONOMY

    commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    assert "epic open" in commands
    assert "epic rollup" in commands
