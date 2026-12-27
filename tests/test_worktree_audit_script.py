"""Tests for scripts/worktree_audit.sh.

Runs the read-only audit script inside a throwaway git repo containing
one worktree per status (SAFE / DIRTY / UNMERGED) and asserts on the
real table output. Also asserts the script never mutates the repo.
"""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "worktree_audit.sh"

GIT_IDENTITY = ["-c", "user.name=synlynk-test", "-c", "user.email=test@example.com"]


def run_git(args, cwd):
    subprocess.run(
        ["git", *GIT_IDENTITY, *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def run_audit(cwd):
    return subprocess.run(
        ["sh", str(SCRIPT)],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def status_rows(stdout):
    """Parse audit output into {worktree_path: status} (skips header)."""
    rows = {}
    for line in stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 5:
            rows[parts[0]] = parts[-1]
    return rows


@pytest.fixture()
def repo_with_worktrees(tmp_path):
    """Temp repo with origin/main plus one SAFE, DIRTY, UNMERGED worktree."""
    origin = tmp_path / "origin.git"
    repo = tmp_path / "repo"
    origin.mkdir()
    repo.mkdir()
    run_git(["init", "--bare", "--quiet"], cwd=origin)
    run_git(["init", "--quiet"], cwd=repo)
    (repo / "file.txt").write_text("one\n")
    run_git(["add", "file.txt"], cwd=repo)
    run_git(["commit", "--quiet", "-m", "init"], cwd=repo)
    run_git(["branch", "-M", "main"], cwd=repo)
    run_git(["remote", "add", "origin", str(origin)], cwd=repo)
    run_git(["push", "--quiet", "-u", "origin", "main"], cwd=repo)

    wt_safe = tmp_path / "wt-safe"
    wt_dirty = tmp_path / "wt-dirty"
    wt_unmerged = tmp_path / "wt-unmerged"

    # SAFE: clean worktree whose tip equals origin/main.
    run_git(["branch", "safe", "main"], cwd=repo)
    run_git(["worktree", "add", "--quiet", str(wt_safe), "safe"], cwd=repo)
    # DIRTY: clean tip but uncommitted changes.
    run_git(["branch", "dirty", "main"], cwd=repo)
    run_git(["worktree", "add", "--quiet", str(wt_dirty), "dirty"], cwd=repo)
    (wt_dirty / "file.txt").write_text("modified-not-committed\n")
    # UNMERGED: clean worktree with a commit not on origin/main.
    run_git(["branch", "unmerged", "main"], cwd=repo)
    run_git(["worktree", "add", "--quiet", str(wt_unmerged), "unmerged"], cwd=repo)
    (wt_unmerged / "extra.txt").write_text("ahead\n")
    run_git(["add", "extra.txt"], cwd=wt_unmerged)
    run_git(["commit", "--quiet", "-m", "ahead of main"], cwd=wt_unmerged)

    return {
        "repo": repo,
        "safe": wt_safe,
        "dirty": wt_dirty,
        "unmerged": wt_unmerged,
    }


def test_audit_reports_safe_dirty_unmerged(repo_with_worktrees):
    proc = run_audit(repo_with_worktrees["repo"])
    assert proc.returncode == 0, proc.stderr
    rows = status_rows(proc.stdout)
    assert rows[str(repo_with_worktrees["safe"])] == "SAFE"
    assert rows[str(repo_with_worktrees["dirty"])] == "DIRTY"
    assert rows[str(repo_with_worktrees["unmerged"])] == "UNMERGED"


def test_audit_table_lists_branch_and_checks(repo_with_worktrees):
    proc = run_audit(repo_with_worktrees["repo"])
    assert proc.returncode == 0, proc.stderr
    header, *body = proc.stdout.splitlines()
    for column in ("WORKTREE", "BRANCH", "DIRTY", "ANCESTOR", "STATUS"):
        assert column in header
    body_text = "\n".join(body)
    for branch in ("safe", "dirty", "unmerged"):
        assert branch in body_text
    # The dirty worktree row reports uncommitted changes; the merged
    # worktree row reports ancestry of origin/main.
    dirty_row = next(line for line in body if "dirty" in line)
    assert "yes" in dirty_row.split()
    safe_row = next(line for line in body if " safe " in f" {line} ")
    assert safe_row.split()[-2:] == ["yes", "SAFE"]


def test_audit_is_read_only(repo_with_worktrees):
    repo = repo_with_worktrees["repo"]
    before = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    first = run_audit(repo)
    second = run_audit(repo)
    assert first.returncode == 0, first.stderr
    assert first.stdout == second.stdout
    after = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert before == after
    for path in ("safe", "dirty", "unmerged"):
        assert repo_with_worktrees[path].is_dir()


def test_audit_script_contains_no_mutating_commands():
    text = SCRIPT.read_text()
    assert text.startswith("#!/bin/sh")
    for forbidden in ("worktree remove", "worktree prune", "worktree move",
                       "git clean", "git reset", "rm -rf /"):
        assert forbidden not in text


def test_audit_fails_outside_git_repo(tmp_path):
    proc = run_audit(tmp_path)
    assert proc.returncode != 0
