"""Focused unit tests for synlynk.git_ref_lock public behavior."""

import fcntl
import os
import shutil
import subprocess

import pytest

from synlynk.git_ref_lock import _common_git_dir, git_ref_operation_lock


def _write(path, text):
    path.write_text(text, encoding="utf-8")


def test_common_git_dir_returns_dot_git_dir(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert _common_git_dir(str(repo)) == str(repo / ".git")


def test_common_git_dir_resolves_worktree_commondir(tmp_path):
    common = tmp_path / "common"
    (common).mkdir()
    worktree_gitdir = tmp_path / "worktrees" / "wt1"
    worktree_gitdir.mkdir(parents=True)
    # commondir content is relative to gitdir: point it at common
    _write(worktree_gitdir / "commondir", os.path.relpath(str(common), str(worktree_gitdir)))

    repo = tmp_path / "wt-checkout"
    repo.mkdir()
    _write(repo / ".git", f"gitdir: {worktree_gitdir}\n")

    assert _common_git_dir(str(repo)) == os.path.realpath(str(common))


def test_common_git_dir_relative_gitdir_without_commondir(tmp_path):
    target = tmp_path / "real-gitdir"
    target.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo / ".git", "gitdir: ../real-gitdir\n")
    assert _common_git_dir(str(repo)) == os.path.realpath(str(target))


def test_common_git_dir_absolute_gitdir(tmp_path):
    target = tmp_path / "abs-gitdir"
    target.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo / ".git", f"gitdir: {target}\n")
    assert _common_git_dir(str(repo)) == os.path.realpath(str(target))


def test_common_git_dir_malformed_gitfile_raises(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo / ".git", "not a gitdir pointer\n")
    with pytest.raises(RuntimeError):
        _common_git_dir(str(repo))


def test_common_git_dir_missing_git_path_raises(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    with pytest.raises((FileNotFoundError, NotADirectoryError, OSError)):
        _common_git_dir(str(repo))


def test_lock_creates_lock_file_in_common_git_dir(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    with git_ref_operation_lock(str(repo)):
        pass
    assert (repo / ".git" / "synlynk-ref-operations.lock").exists()


def test_lock_holds_exclusive_flock_inside_context(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    lock_path = str(repo / ".git" / "synlynk-ref-operations.lock")

    with git_ref_operation_lock(str(repo)):
        probe = open(lock_path, "a+", encoding="utf-8")
        try:
            with pytest.raises(OSError):
                fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            # Release the failed non-blocking request state, then close.
            try:
                fcntl.flock(probe.fileno(), fcntl.LOCK_UN)
            finally:
                probe.close()

    # After the context exits the lock must be free again.
    probe2 = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(probe2.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(probe2.fileno(), fcntl.LOCK_UN)
    finally:
        probe2.close()


def test_lock_releases_on_exception(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    lock_path = str(repo / ".git" / "synlynk-ref-operations.lock")

    with pytest.raises(ValueError, match="boom"):
        with git_ref_operation_lock(str(repo)):
            raise ValueError("boom")

    probe = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(probe.fileno(), fcntl.LOCK_UN)
    finally:
        probe.close()


def test_lock_does_not_truncate_existing_lock_file(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    lock_file = repo / ".git" / "synlynk-ref-operations.lock"
    _write(lock_file, "sentinel")
    with git_ref_operation_lock(str(repo)):
        pass
    assert lock_file.read_text(encoding="utf-8") == "sentinel"


def test_lock_sequential_reacquire_ok(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    with git_ref_operation_lock(str(repo)):
        pass
    with git_ref_operation_lock(str(repo)):
        pass


def test_worktree_and_main_repo_share_lock_file(tmp_path):
    common = tmp_path / "common"
    common.mkdir()
    worktree_gitdir = tmp_path / "worktrees" / "wt1"
    worktree_gitdir.mkdir(parents=True)
    _write(worktree_gitdir / "commondir", os.path.relpath(str(common), str(worktree_gitdir)))

    main = tmp_path / "main"
    (main / ".git").mkdir(parents=True)
    # Simulate the common dir being the main .git dir.
    shutil.rmtree(str(common))
    os.symlink(str(main / ".git"), str(common))

    wt_checkout = tmp_path / "wt-checkout"
    wt_checkout.mkdir()
    _write(wt_checkout / ".git", f"gitdir: {worktree_gitdir}\n")

    with git_ref_operation_lock(str(wt_checkout)):
        pass
    assert (main / ".git" / "synlynk-ref-operations.lock").exists()


def test_lock_resolves_symlinked_repo_path(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    link = tmp_path / "link-repo"
    os.symlink(str(repo), str(link))
    with git_ref_operation_lock(str(link)):
        pass
    assert (repo / ".git" / "synlynk-ref-operations.lock").exists()


def test_common_git_dir_empty_gitfile_raises(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo / ".git", "\n")
    with pytest.raises(RuntimeError):
        _common_git_dir(str(repo))


def test_common_git_dir_gitdir_line_whitespace_tolerant(tmp_path):
    target = tmp_path / "real-gitdir"
    target.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo / ".git", f"  gitdir: {target}  \n")
    assert _common_git_dir(str(repo)) == os.path.realpath(str(target))


def test_common_git_dir_commondir_absolute_path(tmp_path):
    common = tmp_path / "common"
    common.mkdir()
    worktree_gitdir = tmp_path / "worktrees" / "wt1"
    worktree_gitdir.mkdir(parents=True)
    _write(worktree_gitdir / "commondir", f"{common}\n")

    repo = tmp_path / "wt-checkout"
    repo.mkdir()
    _write(repo / ".git", f"gitdir: {worktree_gitdir}\n")

    assert _common_git_dir(str(repo)) == os.path.realpath(str(common))


def test_common_git_dir_commondir_whitespace_stripped(tmp_path):
    common = tmp_path / "common"
    common.mkdir()
    worktree_gitdir = tmp_path / "worktrees" / "wt1"
    worktree_gitdir.mkdir(parents=True)
    rel = os.path.relpath(str(common), str(worktree_gitdir))
    _write(worktree_gitdir / "commondir", f"  {rel}  \n")

    repo = tmp_path / "wt-checkout"
    repo.mkdir()
    _write(repo / ".git", f"gitdir: {worktree_gitdir}\n")

    assert _common_git_dir(str(repo)) == os.path.realpath(str(common))


def test_lock_context_yields_none_and_runs_body(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    seen = []
    with git_ref_operation_lock(str(repo)) as value:
        seen.append("body")
    assert value is None
    assert seen == ["body"]


def test_lock_for_worktree_checkout_lands_in_common_dir(tmp_path):
    common = tmp_path / "common"
    common.mkdir()
    worktree_gitdir = tmp_path / "worktrees" / "wt1"
    worktree_gitdir.mkdir(parents=True)
    _write(worktree_gitdir / "commondir", os.path.relpath(str(common), str(worktree_gitdir)))

    repo = tmp_path / "wt-checkout"
    repo.mkdir()
    _write(repo / ".git", f"gitdir: {worktree_gitdir}\n")

    with git_ref_operation_lock(str(repo)):
        pass
    assert (common / "synlynk-ref-operations.lock").exists()
    assert not (worktree_gitdir / "synlynk-ref-operations.lock").exists()


def test_lock_body_mutation_visible_after_exit(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    marker = repo / "marker.txt"
    with git_ref_operation_lock(str(repo)):
        marker.write_text("done", encoding="utf-8")
    assert marker.read_text(encoding="utf-8") == "done"


def _isolated_git_env():
    """Build a controlled env for test-owned git subprocesses.

    Strips repo-scoped GIT_* overrides the runner may have set (GIT_DIR,
    GIT_INDEX_FILE, GIT_WORK_TREE, etc.) so these calls always operate on the
    tmp_path repo they're given, not whatever repo the test runner itself is
    inside.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _run_git(args, cwd):
    subprocess.run(
        ["git"]
        + [
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgSign=false",
        ]
        + args,
        cwd=str(cwd),
        check=True,
        capture_output=True,
        env=_isolated_git_env(),
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="git binary not available")
def test_lock_on_real_git_repo_with_linked_worktree(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    _run_git(["init", "-b", "main"], cwd=main)
    _run_git(["config", "user.name", "Test"], cwd=main)
    _run_git(["config", "user.email", "test@example.com"], cwd=main)
    (main / "f.txt").write_text("hi", encoding="utf-8")
    _run_git(["add", "."], cwd=main)
    _run_git(["commit", "-m", "init"], cwd=main)
    wt = tmp_path / "wt"
    _run_git(["worktree", "add", str(wt)], cwd=main)

    with git_ref_operation_lock(str(wt)):
        pass
    expected = os.path.join(os.path.realpath(str(main / ".git")), "synlynk-ref-operations.lock")
    assert os.path.exists(expected)
