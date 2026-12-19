"""gh:#5930: read-only commands must not spawn `gh` subprocesses.

`synlynk jobs` and `synlynk status` render from state.db. Live GitHub
verification belongs to the daemon tick (or `synlynk jobs --verify`).
These guards fail if either render path shells out to `gh`.
"""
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
    from synlynk.status import cmd_status

    gh_calls = _block_gh(monkeypatch)
    cmd_status()
    capsys.readouterr()
    assert gh_calls == []
