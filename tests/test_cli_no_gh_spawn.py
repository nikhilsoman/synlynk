"""gh:#5930: read-only commands must not spawn `gh` subprocesses.

`synlynk jobs` and `synlynk status` render from state.db. Live GitHub
verification belongs to the daemon tick (or `synlynk jobs --verify`).
These guards fail if either render path shells out to `gh`.
"""
import pytest
import subprocess
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _block_gh(monkeypatch):
    """Replace subprocess.run with a wrapper that records and refuses `gh`."""
    gh_calls = []
    real_run = subprocess.run

    def _guarded_run(argv, *args, **kwargs):
        try:
            prog = argv[0] if argv else None
        except (TypeError, IndexError):
            prog = None
        if prog == "gh" or (isinstance(prog, str) and prog.endswith("/gh")):
            gh_calls.append(list(argv) if isinstance(argv, (list, tuple)) else argv)
            raise AssertionError(f"read-only command spawned gh: {argv!r}")
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _guarded_run)
    return gh_calls


def _seed_gh_write_job():
    from synlynk import _get_db

    conn = _get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, enqueued_at, "
        "pid, requires_gh_write, gh_write_target, gh_write_expect) "
        "VALUES ('job-nogh1', 'codex', 'story-1', 'close issue #1 for profiling', "
        "'running', '2026-12-01T00:00:00', 99999999, 1, 'pr:1', 'closed')"
    )
    conn.commit()
    conn.close()


def test_jobs_render_spawns_no_gh(project_dir, monkeypatch, capsys):
    """`cmd_jobs` (default flags) performs no live `gh` verification."""
    import synlynk.jobs as jobs_mod

    gh_calls = _block_gh(monkeypatch)
    _seed_gh_write_job()
    monkeypatch.delenv("SYNLYNK_JOBS_LIVE_VERIFY", raising=False)

    jobs_mod.cmd_jobs(all_jobs=True)
    out = capsys.readouterr().out
    assert "job-nogh1" in out
    assert gh_calls == []


def test_status_spawns_no_gh(project_dir, monkeypatch, capsys):
    """`cmd_status` (full hints path) performs no `gh` subprocess."""
    from synlynk.cli import main

    gh_calls = _block_gh(monkeypatch)
    monkeypatch.delenv("SYNLYNK_SKIP_RECONCILE", raising=False)
    with pytest.raises(SystemExit) as result:
        main(["status", "--platform"])
    assert result.value.code == 0
    capsys.readouterr()
    assert gh_calls == []


def test_jobs_preserves_required_write_for_network_tick(project_dir, monkeypatch):
    import synlynk.jobs as jobs

    _seed_gh_write_job()
    monkeypatch.delenv("SYNLYNK_JOBS_LIVE_VERIFY", raising=False)
    calls = []

    def verify(target, **kwargs):
        calls.append(target)
        return True

    monkeypatch.setattr(jobs, "gh_write_verified", verify)
    jobs.cmd_jobs(all_jobs=True)
    assert calls == []
    assert _job_status("job-nogh1")[0] == "running"
    jobs._reconcile_daemon_jobs()
    assert calls == ["pr:1"]
    assert _job_status("job-nogh1") == ("done", "true")


def _job_status(job_id):
    from synlynk import _get_db

    conn = _get_db()
    try:
        return conn.execute(
            "SELECT status, gh_write_verified FROM daemon_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
    finally:
        conn.close()


def test_todo_projection_deferred_until_sync(project_dir, monkeypatch):
    from synlynk import _get_db
    from synlynk import db
    from synlynk.cli import main

    monkeypatch.delenv("SYNLYNK_DEFER_TODO_MD", raising=False)
    todo = project_dir / "project-docs" / "todo.md"
    original = todo.read_bytes()
    db.cmd_story_create("Deferred projection example")
    assert todo.read_bytes() == original
    monkeypatch.setenv("SYNLYNK_DEFER_TODO_MD", "1")
    db.cmd_story_create("Explicitly deferred example")
    assert todo.read_bytes() == original
    assert main(["story", "sync"]) == 0
    assert b"Deferred projection example" in todo.read_bytes()
    synced = todo.read_bytes()
    conn = _get_db()
    conn.execute("DROP INDEX idx_stories_archived_created")
    conn.commit()
    conn.close()
    db._generate_todo_md()
    assert todo.read_bytes() == synced


def test_todo_indexes_installed_before_render(project_dir):
    from synlynk import _get_db

    conn = _get_db()
    try:
        indexes = {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        )}
    finally:
        conn.close()
    assert {
        "idx_goals_arc_version", "idx_goal_contributions_story_id",
        "idx_goal_contributions_goal_id", "idx_goals_status",
        "idx_stories_archived_created", "idx_stories_goal_id",
    } <= indexes


@pytest.mark.parametrize("opt_in", ["flag", "environment"])
def test_jobs_live_verification_opt_in(project_dir, monkeypatch, opt_in):
    from synlynk.cli import main
    import synlynk.jobs as jobs

    _seed_gh_write_job()
    monkeypatch.delenv("SYNLYNK_JOBS_LIVE_VERIFY", raising=False)
    monkeypatch.setattr(jobs, "gh_write_verified", lambda *args, **kwargs: True)
    args = ["jobs", "--all"]
    if opt_in == "flag":
        args.append("--verify")
    else:
        monkeypatch.setenv("SYNLYNK_JOBS_LIVE_VERIFY", "1")
    assert main(args) == 0
    assert _job_status("job-nogh1") == ("done", "true")


def test_jobs_defers_merged_branch_to_network_tick(project_dir, monkeypatch):
    from synlynk import _get_db
    import synlynk.jobs as jobs

    conn = _get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at, pid, worktree_branch) "
        "VALUES ('job-merged', 'codex', 'implement', 'running', '2026-12-01T00:00:00', "
        "99999999, 'fix/merged')"
    )
    conn.commit()
    conn.close()
    monkeypatch.delenv("SYNLYNK_JOBS_LIVE_VERIFY", raising=False)
    monkeypatch.setattr(jobs, "_existing_terminal_summary_truth", lambda job_id: ("failed", 1))
    monkeypatch.setattr(
        jobs, "github_branch_effect_verified",
        lambda branch, **kwargs: branch == "fix/merged",
    )

    jobs.cmd_jobs(all_jobs=True)
    assert _job_status("job-merged")[0] == "running"
    jobs._reconcile_daemon_jobs()
    assert _job_status("job-merged")[0] == "done"


def test_jobs_legacy_render_skips_reconciliation(project_dir, monkeypatch, capsys):
    import synlynk
    import synlynk.jobs as jobs

    monkeypatch.delenv("SYNLYNK_JOBS_LIVE_VERIFY", raising=False)
    jobs._save_jobs([{"id": "job-legacy", "agent": "codex", "status": "running"}])

    def unexpected_reconciliation():
        pytest.fail("legacy render attempted live reconciliation")

    monkeypatch.setattr(synlynk, "_reconcile_jobs", unexpected_reconciliation)
    jobs.cmd_jobs(all_jobs=True)
    assert "job-legacy" in capsys.readouterr().out
