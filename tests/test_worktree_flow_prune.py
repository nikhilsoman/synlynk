import sqlite3
import subprocess
from pathlib import Path
from contextlib import closing

import pytest

from synlynk import worktree_flow_prune as wfp
from synlynk.jobs import NOOP_JOB_STATUSES


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    db = tmp_path / "prune.db"

    def connect():
        return sqlite3.connect(db)

    with closing(connect()) as conn, conn:
        conn.execute(
            "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, worktree_path TEXT, "
            "worktree_branch TEXT, base_sha TEXT, task_type TEXT, status TEXT, log_path TEXT, "
            "story_id TEXT, gh_write_target TEXT, cross_branch_pr TEXT, process_state TEXT)"
        )
        conn.execute("CREATE TABLE capability_ratings (story_id TEXT, pr_number INT)")
    monkeypatch.setattr(wfp, "_get_db", connect)
    return connect


def add_job(repo, ledger, name="worker", task_type="review", status="completed", log_path=None):
    path = repo / "worktrees" / name
    branch = f"dispatch/codex/{name}"
    git(repo, "worktree", "add", "-b", branch, str(path))
    base = git(path, "rev-parse", "HEAD")
    with closing(ledger()) as conn, conn:
        conn.execute(
            "INSERT INTO daemon_jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL)",
            (name, str(path), branch, base, task_type, status, log_path, name),
        )
    return str(path), branch, base


def prune(repo, ledger, *, apply, jobs=None):
    if jobs is None:
        with closing(ledger()) as conn:
            jobs = wfp.load_jobs_by_worktree(conn)
    return wfp.prune_safe_worktrees(str(repo), apply=apply, jobs=jobs)


@pytest.mark.parametrize("status", ["completed", "done", "failed", "timed_out", *sorted(NOOP_JOB_STATUSES)])
def test_review_dry_run_and_removal_preserve_branch(git_worktree_repo, ledger, status):
    repo = git_worktree_repo
    path, branch, base = add_job(repo, ledger, status=status)
    assert prune(repo, ledger, apply=False)["candidates"] == [path]
    assert prune(repo, ledger, apply=True)["removed"] == [path]
    assert git(repo, "rev-parse", branch) == base


def test_keeps_dirty_running_protected_and_unsupported_jobs(git_worktree_repo, ledger, monkeypatch):
    repo = git_worktree_repo
    dirty, _, _ = add_job(repo, ledger, "dirty")
    with open(dirty + "/dirty.txt", "w") as f:
        f.write("untracked")
    running, _, _ = add_job(repo, ledger, "running", status="running")
    protected, _, _ = add_job(repo, ledger, "vscode-extension-design")
    unsupported, branch, base = add_job(repo, ledger, "test", task_type="test")
    git(repo, "update-ref", f"refs/remotes/origin/{branch}", base)
    result = prune(repo, ledger, apply=True)
    assert result["removed"] == []
    assert set(result["kept"]) == {dirty, running, protected, unsupported}


def test_enforce_uses_fresh_push_ref_and_observe_does_not_fetch(git_worktree_repo, ledger, tmp_path):
    repo = git_worktree_repo
    path, branch, base = add_job(repo, ledger, task_type="implement")
    remote = tmp_path / "remote.git"
    git(repo, "init", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "update-ref", f"refs/remotes/origin/{branch}", base)
    assert prune(repo, ledger, apply=False)["candidates"] == [path]
    assert prune(repo, ledger, apply=True)["removed"] == []
    git(repo, "push", "origin", f"{branch}:refs/heads/{branch}")
    git(repo, "update-ref", "-d", f"refs/remotes/origin/{branch}")
    assert prune(repo, ledger, apply=False)["candidates"] == []
    assert prune(repo, ledger, apply=True)["removed"] == [path]


@pytest.mark.parametrize(("state", "ahead", "removed"), [
    ("MERGED", False, True), ("MERGED", True, False), ("CLOSED", False, False),
])
def test_merged_pr_must_include_local_head(git_worktree_repo, ledger, monkeypatch, state, ahead, removed):
    repo = git_worktree_repo
    path, branch, base = add_job(repo, ledger, task_type="fix")
    with closing(ledger()) as conn, conn:
        conn.execute("INSERT INTO capability_ratings VALUES ('worker', 42)")
        assert wfp.load_jobs_by_worktree(conn)[path]["pr_number"] == 42
    if ahead:
        git(path, "commit", "--allow-empty", "-m", "unpushed follow-up")

    def pr_view(root, number):
        assert root == str(repo)
        assert number == 42
        return {"state": state, "headRefOid": base, "headRefName": branch}

    monkeypatch.setattr(wfp, "_pr_view", pr_view)
    assert prune(repo, ledger, apply=True)["removed"] == ([path] if removed else [])


def test_rereads_job_status_from_ledger(git_worktree_repo, ledger):
    repo = git_worktree_repo
    path, _, _ = add_job(repo, ledger)
    with closing(ledger()) as conn, conn:
        jobs = wfp.load_jobs_by_worktree(conn)
        conn.execute("UPDATE daemon_jobs SET status='running'")
    assert prune(repo, ledger, apply=True, jobs=jobs)["removed"] == []
    assert prune(repo, ledger, apply=False, jobs=jobs)["candidates"] == [path]


@pytest.mark.parametrize("copy_fails", [False, True])
def test_log_and_receipt_are_preserved_and_ledger_updated(git_worktree_repo, ledger, monkeypatch, tmp_path, copy_fails):
    repo = git_worktree_repo
    path, _, _ = add_job(repo, ledger)
    log = Path(path) / ".synlynk" / "logs" / "worker.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("diagnostics")
    log.with_suffix(".log.exit").write_text("0")
    with closing(ledger()) as conn, conn:
        conn.execute("UPDATE daemon_jobs SET log_path=?", (str(log),))
    central = tmp_path / "central" / log.name
    monkeypatch.setattr("synlynk.daemon._daemon_state_path", lambda *a, **kw: str(central))
    if copy_fails:
        central.parent.write_text("directory unavailable")
    out = prune(repo, ledger, apply=True)
    if copy_fails:
        assert out["removed"] == []
        assert log.is_file()
    else:
        assert out["removed"] == [path]
        assert central.read_text() == "diagnostics"
        assert central.with_suffix(".log.exit").read_text() == "0"
        with closing(ledger()) as conn:
            assert conn.execute("SELECT log_path FROM daemon_jobs").fetchone() == (str(central),)


def test_prune_removes_worktree_when_recorded_log_is_missing(git_worktree_repo, ledger):
    repo = git_worktree_repo
    log = str(repo / "worktrees" / "worker" / "missing.log")
    path, _, _ = add_job(repo, ledger, log_path=log)

    assert prune(repo, ledger, apply=True)["removed"] == [path]
    with closing(ledger()) as conn:
        assert conn.execute("SELECT log_path FROM daemon_jobs").fetchone() == (log,)


def test_prune_rolls_back_log_path_when_removal_fails(git_worktree_repo, ledger, monkeypatch, tmp_path):
    repo = git_worktree_repo
    log = tmp_path / "worker.log"
    log.write_text("diagnostics")
    path, _, _ = add_job(repo, ledger, log_path=str(log))
    central = tmp_path / "central" / log.name
    monkeypatch.setattr("synlynk.daemon._daemon_state_path", lambda *a, **kw: str(central))
    git(repo, "worktree", "lock", path)

    out = prune(repo, ledger, apply=True)

    assert out["removed"] == []
    assert out["kept"][path].startswith("remove failed:")
    assert Path(path).is_dir()
    with closing(ledger()) as conn:
        assert conn.execute("SELECT log_path FROM daemon_jobs").fetchone() == (str(log),)


def test_prune_keeps_the_caller_checkout(git_worktree_repo, ledger):
    path, _, _ = add_job(git_worktree_repo, ledger)
    assert prune(path, ledger, apply=True)["removed"] == []
    assert Path(path).is_dir()
