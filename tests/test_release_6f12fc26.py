"""Non-destructive fleet upgrade for already-adopted repos (T10, #2154, #4916)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from synlynk._constants import VERSION
from synlynk.fleet import (
    apply_nondestructive_upgrade,
    plan_nondestructive_upgrade,
    rollback_nondestructive_upgrade,
)
from synlynk.upgrade import upgrade_adopted_repos


HUMAN = "# Project notes\n\nKeep this human paragraph exactly.\n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def _init_repo(path: Path, *, branch: str = "feat/adopted") -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(["git", "init", "-b", branch], cwd=path, stdout=subprocess.DEVNULL)
    subprocess.check_call(["git", "config", "user.email", "t@example.com"], cwd=path)
    subprocess.check_call(["git", "config", "user.name", "Test"], cwd=path)
    (path / "GROK.md").write_text(
        HUMAN
        + f'<!-- synlynk:start version="0.1.0" tool="grok" -->\n'
        + "managed body\n"
        + "<!-- synlynk:end -->\n",
        encoding="utf-8",
    )
    (path / "NOTES.md").write_text("do not touch\n", encoding="utf-8")
    subprocess.check_call(["git", "add", "GROK.md", "NOTES.md"], cwd=path)
    subprocess.check_call(["git", "commit", "-m", "seed"], cwd=path, stdout=subprocess.DEVNULL)


def test_dry_run_reports_fence_refresh_without_writing(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    before = (repo / "GROK.md").read_text(encoding="utf-8")

    plan = plan_nondestructive_upgrade(repo)

    assert plan["dry_run"] is True
    assert plan["create_ledger"] is False
    assert plan["would_commit"] is False
    actions = {item["path"]: item["action"] for item in plan["changes"]}
    assert actions["GROK.md"] == "refresh_fence"
    assert (repo / "GROK.md").read_text(encoding="utf-8") == before
    assert not (repo / ".synlynk" / "state.db").exists()
    assert _git(repo, "status", "--porcelain") == ""


def test_apply_refreshes_fence_and_preserves_human_text(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    text = (repo / "GROK.md").read_text(encoding="utf-8")
    assert text.startswith(HUMAN)
    assert f'version="{VERSION}"' in text
    assert "Keep this human paragraph exactly." in text
    assert (repo / "NOTES.md").read_text(encoding="utf-8") == "do not touch\n"
    assert result["applied"] is True
    assert result["would_commit"] is False
    assert not (repo / ".synlynk" / "state.db").exists()
    commit_count = _git(repo, "rev-list", "--count", "HEAD")
    assert commit_count == "1"


def test_apply_refuses_main_without_edits(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo, branch="main")
    before = (repo / "GROK.md").read_text(encoding="utf-8")

    result = apply_nondestructive_upgrade(repo, dry_run=False)

    assert result["applied"] is False
    assert result["refused"] == "main"
    assert (repo / "GROK.md").read_text(encoding="utf-8") == before
    assert _git(repo, "rev-list", "--count", "HEAD") == "1"


def test_rollback_restores_pre_upgrade_bytes(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    before = (repo / "GROK.md").read_text(encoding="utf-8")

    result = apply_nondestructive_upgrade(repo, dry_run=False)
    assert (repo / "GROK.md").read_text(encoding="utf-8") != before

    rollback_nondestructive_upgrade(repo, result["rollback"])

    assert (repo / "GROK.md").read_text(encoding="utf-8") == before


def test_apply_rolls_back_when_a_write_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "ws"
    _init_repo(repo)
    (repo / "AGENTS.md").write_text(
        HUMAN + '<!-- synlynk:start version="0.1.0" tool="codex" -->\nbody\n<!-- synlynk:end -->\n',
        encoding="utf-8",
    )
    before_grok = (repo / "GROK.md").read_text(encoding="utf-8")
    before_agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    real_write = __import__("synlynk.fleet", fromlist=["_write_upgrade_file"])._write_upgrade_file

    def exploding_write(path: Path, text: str) -> None:
        if path.name == "AGENTS.md":
            raise OSError("simulated write failure")
        real_write(path, text)

    monkeypatch.setattr("synlynk.fleet._write_upgrade_file", exploding_write)

    with pytest.raises(OSError, match="simulated write failure"):
        apply_nondestructive_upgrade(repo, dry_run=False)

    assert (repo / "GROK.md").read_text(encoding="utf-8") == before_grok
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == before_agents


def test_upgrade_processes_one_workspace_at_a_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = tmp_path / "one"
    second = tmp_path / "two"
    _init_repo(first)
    _init_repo(second)
    active = {"repo": None}

    def fake_apply(repo, *, dry_run=True):
        assert active["repo"] is None
        active["repo"] = str(repo)
        nested = False
        try:
            upgrade_adopted_repos([second], dry_run=True)
        except RuntimeError:
            nested = True
        active["repo"] = None
        return {"repo": str(repo), "applied": False, "dry_run": dry_run, "nested_rejected": nested}

    monkeypatch.setattr("synlynk.fleet.apply_nondestructive_upgrade", fake_apply)

    results = upgrade_adopted_repos([first, second], dry_run=True)

    assert [item["repo"] for item in results] == [str(first), str(second)]
    assert all(item["nested_rejected"] for item in results)
    assert not (first / ".synlynk" / "state.db").exists()
    assert not (second / ".synlynk" / "state.db").exists()
