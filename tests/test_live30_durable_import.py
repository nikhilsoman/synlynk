"""Test durable import root resolution for LIVE-30 (gh:#5144, gh:#5142)."""

import logging
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from synlynk import _constants, dispatch, vizor_daemon


def test_synlynk_import_root_resolves_canonical_repo_from_worktree(tmp_path):
    """When synlynk is imported from a linked worktree, _synlynk_import_root()
    must resolve to the main repository root, never the ephemeral worktree path."""
    # Setup simulated git repo structure
    main_repo = tmp_path / "main_repo"
    main_repo.mkdir()
    subprocess.run(["git", "init"], cwd=main_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=main_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=main_repo, check=True, capture_output=True)

    # Create synlynk package in main_repo
    pkg_dir = main_repo / "synlynk"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text("# main synlynk\n")
    (main_repo / "README.md").write_text("# Main\n")
    subprocess.run(["git", "add", "."], cwd=main_repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=main_repo, check=True, capture_output=True)

    # Create linked worktree
    wt_dir = tmp_path / "worktrees" / "job-123"
    wt_dir.parent.mkdir()
    subprocess.run(["git", "worktree", "add", str(wt_dir), "-b", "feat/job-123"], cwd=main_repo, check=True, capture_output=True)

    # Simulate synlynk.__file__ being inside the linked worktree
    simulated_init = wt_dir / "synlynk" / "__init__.py"
    assert simulated_init.is_file()

    import synlynk
    with patch.object(synlynk, "__file__", str(simulated_init)):
        resolved = vizor_daemon._synlynk_import_root()
        # MUST resolve to main_repo, NOT wt_dir
        assert resolved == str(main_repo.resolve())
        assert resolved != str(wt_dir.resolve())


def test_synlynk_import_root_non_worktree_fallback(tmp_path):
    """When synlynk is imported from a normal non-worktree repo or directory,
    _synlynk_import_root() resolves to parent directory containing synlynk package."""
    pkg_dir = tmp_path / "standalone_repo" / "synlynk"
    pkg_dir.mkdir(parents=True)
    simulated_init = pkg_dir / "__init__.py"
    simulated_init.write_text("# standalone synlynk\n")

    import synlynk
    with patch.object(synlynk, "__file__", str(simulated_init)):
        resolved = vizor_daemon._synlynk_import_root()
        assert resolved == str((tmp_path / "standalone_repo").resolve())


def test_resolve_stable_import_root_env_override_wins_over_recorded_and_fallback(tmp_path, monkeypatch):
    """SYNLYNK_STABLE_ROOT wins over ~/.synlynk/stable_root and fallback for helper and both consumers."""
    override_dir = tmp_path / "override_stable"
    recorded_dir = tmp_path / "recorded_stable"
    for root in (override_dir, recorded_dir):
        (root / "synlynk").mkdir(parents=True)
        (root / "synlynk" / "__init__.py").touch()
    wt_dir = tmp_path / "worktrees" / "job-override"
    (wt_dir / "synlynk").mkdir(parents=True)
    (wt_dir / "synlynk" / "__init__.py").write_text("# wt\n", encoding="utf-8")

    syn_home = tmp_path / ".synlynk"
    syn_home.mkdir()
    (syn_home / "stable_root").write_text(f"{recorded_dir}\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SYNLYNK_STABLE_ROOT", str(override_dir))

    assert _constants.resolve_stable_import_root(fallback=lambda: str(wt_dir)) == str(override_dir)
    assert vizor_daemon._synlynk_import_root() == str(override_dir)

    env, shim_dir = dispatch._build_subprocess_env(
        "codex",
        {},
        requires_gh_write=False,
        story_id="story-1",
        worktree_path=str(wt_dir),
    )
    try:
        assert env["PYTHONPATH"] == str(override_dir)
    finally:
        shim_dir.cleanup()


def test_resolve_stable_import_root_uses_recorded_path_read_only(tmp_path, monkeypatch):
    """When SYNLYNK_STABLE_ROOT is unset, ~/.synlynk/stable_root is read and used by helper and consumers."""
    monkeypatch.delenv("SYNLYNK_STABLE_ROOT", raising=False)
    recorded_dir = tmp_path / "recorded_stable"
    (recorded_dir / "synlynk").mkdir(parents=True)
    (recorded_dir / "synlynk" / "__init__.py").touch()
    wt_dir = tmp_path / "worktrees" / "job-recorded"
    (wt_dir / "synlynk").mkdir(parents=True)
    (wt_dir / "synlynk" / "__init__.py").write_text("# wt\n", encoding="utf-8")

    syn_home = tmp_path / ".synlynk"
    syn_home.mkdir()
    stable_file = syn_home / "stable_root"
    stable_file.write_text(f"# comment\n{recorded_dir}\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert _constants.resolve_stable_import_root(fallback=lambda: str(wt_dir)) == str(recorded_dir)
    assert vizor_daemon._synlynk_import_root() == str(recorded_dir)

    env, shim_dir = dispatch._build_subprocess_env(
        "codex",
        {},
        requires_gh_write=False,
        story_id="story-1",
        worktree_path=str(wt_dir),
    )
    try:
        assert env["PYTHONPATH"] == str(recorded_dir)
    finally:
        shim_dir.cleanup()

    assert stable_file.read_text(encoding="utf-8") == f"# comment\n{recorded_dir}\n"


@pytest.mark.parametrize("override_exists", [False, True])
def test_invalid_override_falls_through_to_valid_recorded(tmp_path, monkeypatch, override_exists):
    override = tmp_path / "override"
    if override_exists:
        override.mkdir()
    recorded = tmp_path / "recorded"
    (recorded / "synlynk").mkdir(parents=True)
    (recorded / "synlynk" / "__init__.py").touch()
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "stable_root").write_text(str(recorded))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SYNLYNK_STABLE_ROOT", str(override))
    assert _constants.resolve_stable_import_root(fallback="fallback") == str(recorded)


@pytest.mark.parametrize("recorded_exists", [False, True])
def test_invalid_recorded_root_falls_back(tmp_path, monkeypatch, recorded_exists):
    recorded = tmp_path / "recorded"
    if recorded_exists:
        recorded.mkdir()
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "stable_root").write_text(str(recorded))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SYNLYNK_STABLE_ROOT", raising=False)
    assert _constants.resolve_stable_import_root(fallback="fallback") == "fallback"


def test_vizor_service_environment_ignores_missing_override(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SYNLYNK_STABLE_ROOT", str(tmp_path / "missing"))
    assert Path(vizor_daemon._service_environment()["PYTHONPATH"]).is_dir()


def test_resolve_stable_import_root_warns_once_on_worktree_fallback_and_still_works(
    tmp_path, monkeypatch, caplog
):
    """Fallback resolving to a /worktrees/ path logs a clear warning once and still returns the path."""
    monkeypatch.delenv("SYNLYNK_STABLE_ROOT", raising=False)
    monkeypatch.setattr(_constants, "_WARNED_WORKTREE_ROOTS", set())

    wt_dir = tmp_path / "worktrees" / "job-warn"
    pkg_dir = wt_dir / "synlynk"
    pkg_dir.mkdir(parents=True)
    simulated_init = pkg_dir / "__init__.py"
    simulated_init.write_text("# wt\n", encoding="utf-8")

    import synlynk

    with caplog.at_level(logging.WARNING, logger=_constants.__name__):
        with patch.object(synlynk, "__file__", str(simulated_init)):
            first = vizor_daemon._synlynk_import_root()
            second = vizor_daemon._synlynk_import_root()

        assert first == str(wt_dir.resolve())
        assert second == str(wt_dir.resolve())

        env, shim_dir = dispatch._build_subprocess_env(
            "codex",
            {},
            requires_gh_write=False,
            story_id="story-1",
            worktree_path=str(wt_dir),
        )
        try:
            assert env["PYTHONPATH"] == os.path.abspath(str(wt_dir))
        finally:
            shim_dir.cleanup()

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "/worktrees/" in warnings[0]


def test_both_consumers_delegate_to_shared_helper(tmp_path, monkeypatch):
    """Both vizor_daemon._synlynk_import_root and dispatch._build_subprocess_env use the shared helper."""
    calls = []
    sentinel_root = str(tmp_path / "helper_root")

    def spy_helper(*, fallback=None):
        calls.append(fallback)
        return sentinel_root

    monkeypatch.setattr(_constants, "resolve_stable_import_root", spy_helper)

    assert vizor_daemon._synlynk_import_root() == sentinel_root

    env, shim_dir = dispatch._build_subprocess_env(
        "codex",
        {},
        requires_gh_write=False,
        story_id="story-1",
        worktree_path=str(tmp_path),
    )
    try:
        assert env["PYTHONPATH"] == sentinel_root
    finally:
        shim_dir.cleanup()

    assert len(calls) == 2
    assert all(callable(cb) for cb in calls)

