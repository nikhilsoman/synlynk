import subprocess

import pytest

import synlynk


def _init_git_repo(path):
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)


def _stub_init_inputs(monkeypatch):
    monkeypatch.setattr(synlynk, "discover_agents", lambda: [])
    monkeypatch.setattr(
        synlynk,
        "_static_scan",
        lambda path: {
            "project_name": "test",
            "commit_count": 1,
            "languages": ["Python"],
            "recent_topics": [],
            "has_structured_commits": True,
        },
    )
    monkeypatch.setattr("builtins.input", lambda prompt="": "")


@pytest.mark.parametrize("marker", ["workspace.json", "config.json"])
def test_quickstart_preserves_initialized_worktree(tmp_path, monkeypatch, marker):
    from synlynk.coldstart import cmd_quickstart

    monkeypatch.chdir(tmp_path)
    _init_git_repo(tmp_path)
    _stub_init_inputs(monkeypatch)
    monkeypatch.setattr(synlynk, "install_pre_commit_hook", lambda repo_root: None)
    monkeypatch.setattr(synlynk, "discover_agents", lambda: [
        {"name": "codex", "functional": True, "roles": [], "version": "test"}
    ])
    monkeypatch.setattr(synlynk, "dispatch_agent", lambda *args, **kwargs: {
        "id": "job-1", "status": "running"
    })

    def git(*args):
        return subprocess.check_output(["git", *args])

    tracked = tmp_path / "tracked.txt"
    tracked.write_bytes(b"committed\n")
    git("add", "tracked.txt")
    git("commit", "-qm", "seed")
    tracked.write_bytes(b"staged\n")
    git("add", "tracked.txt")
    tracked.write_bytes(b"unstaged\n")
    (tmp_path / "notes.txt").write_bytes(b"untracked\n")
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / marker).write_bytes(b"{}\n")

    def snapshot():
        return {
            path.relative_to(tmp_path): path.read_bytes()
            for path in tmp_path.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(tmp_path).parts
        }

    before = snapshot()
    staged = git("diff", "--cached", "--binary")

    assert cmd_quickstart()["status"] == "verified"
    assert git("stash", "list") == b""
    assert snapshot() == before
    assert git("diff", "--cached", "--binary") == staged


def test_init_preserves_existing_claude_content_on_success(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init_git_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "seed", "-q"], cwd=tmp_path, check=True)
    existing_claude = tmp_path / "CLAUDE.md"
    existing_claude.write_text("pre-existing content\n")

    _stub_init_inputs(monkeypatch)
    monkeypatch.setattr(synlynk, "install_pre_commit_hook", lambda repo_root: None)

    synlynk.init(force=False, agents=["claude"], mode="solo")

    text = existing_claude.read_text()
    assert "pre-existing content\n" in text
    assert "<!-- synlynk:start" in text
    assert text.index("pre-existing content\n") < text.index("<!-- synlynk:start")


def test_init_rolls_back_on_mid_operation_failure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init_git_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "seed", "-q"], cwd=tmp_path, check=True)
    existing_claude = tmp_path / "CLAUDE.md"
    existing_claude.write_text("pre-existing content\n")

    _stub_init_inputs(monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure installing pre-commit hook")

    monkeypatch.setattr(synlynk, "install_pre_commit_hook", boom)

    with pytest.raises(RuntimeError):
        synlynk.init(force=False, agents=["claude"], mode="solo")

    assert existing_claude.read_text() == "pre-existing content\n"


def test_init_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _init_git_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "seed", "-q"], cwd=tmp_path, check=True)
    monkeypatch.setattr(synlynk, "discover_agents", lambda: [])
    monkeypatch.setattr(
        synlynk, "_static_scan",
        lambda path: {
            "project_name": "test", "commit_count": 1, "languages": ["Python"],
            "recent_topics": [], "has_structured_commits": True,
        },
    )

    synlynk.init(force=False, agents=["claude"], mode="solo", dry_run=True)

    assert not (tmp_path / ".synlynk").exists()
    assert not (tmp_path / "CLAUDE.md").exists()
    captured = capsys.readouterr()
    assert "DRY RUN" in captured.out
    assert ".github/copilot-instructions.md" in captured.out or "always overwrite" in captured.out.lower()
