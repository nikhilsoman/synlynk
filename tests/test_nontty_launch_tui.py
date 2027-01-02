"""Non-TTY contract: launch and tui must refuse a missing terminal cleanly."""
import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import synlynk
from synlynk import wizard
from synlynk.cli import main

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "bin" / "synlynk.py"
# Interactive redraw loops would exceed this. A single screen does not.
_OUTPUT_BOUND = 64_000


def _run(args, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(cwd or REPO),
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=20,
        check=False,
    )


def test_launch_needs_a_terminal_and_exits_nonzero(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    synlynk_dir = repo / ".synlynk"
    synlynk_dir.mkdir()
    jobs_file = synlynk_dir / "jobs.json"
    jobs_file.write_text("[]", encoding="utf-8")
    db_path = synlynk_dir / "state.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY)")
        conn.commit()

    env = os.environ.copy()
    env["SYNLYNK_STATE_DB_PATH"] = str(db_path)
    result = _run(["launch"], cwd=repo, env=env)
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert result.stdout == b""
    assert b"terminal" in result.stderr.lower()
    assert b"dry-run" in result.stderr.lower()
    assert b"dispatch" in result.stderr.lower()
    assert b"report --last" not in output.lower()
    assert len(output) < _OUTPUT_BOUND
    assert json.loads(jobs_file.read_text(encoding="utf-8")) == []
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM daemon_jobs").fetchone()[0] == 0


def test_noninteractive_launch_skips_workspace_scan(monkeypatch, capsys):
    scans = []

    def scan_workspace(**options):
        scans.append(options)
        return {"workspace_name": "test"}

    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(synlynk, "run_workspace_scan", scan_workspace)

    assert main(["launch"]) == 1
    assert scans == []
    captured = capsys.readouterr()
    assert "terminal" in captured.err.lower()
    assert "dry-run" in captured.err.lower()
    assert "dispatch" in captured.err.lower()
    assert "report --last" not in (captured.out + captured.err).lower()


def test_launch_dry_run_and_list_succeed_without_tty(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for flag in ("--dry-run", "--list"):
        result = _run(["launch", flag], cwd=repo)
        output = result.stdout + result.stderr
        assert result.returncode == 0
        assert len(output) < _OUTPUT_BOUND


def test_launch_reads_key_when_terminal_raw_mode_is_unavailable(monkeypatch):
    stdin = io.StringIO("q\n")
    monkeypatch.setattr(stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", stdin)

    assert wizard._read_launch_key() == "q"


def test_cmd_launch_ftue_returns_false_on_eof_mid_session(monkeypatch):
    dispatched = []
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(synlynk, "_select_launch_tasks", lambda scan: [{"id": "t1", "agent": "codex", "cycle": "build", "title": "T1", "description": "D1"}])
    monkeypatch.setattr(synlynk, "_returning_launch_summary", lambda scan: None)
    monkeypatch.setattr(synlynk, "resolve_fleet", lambda: {"codex": {"availability": "installed"}})
    monkeypatch.setattr(synlynk, "dispatch_agent", lambda **kw: dispatched.append(kw))

    monkeypatch.setattr(wizard, "_launch_screen_tasks", lambda tasks, scan: (_ for _ in ()).throw(EOFError()))
    assert wizard.cmd_launch_ftue(workspace={"workspace_name": "ws"}) is False
    assert dispatched == []

    monkeypatch.setattr(wizard, "_launch_screen_tasks", lambda tasks, scan: {"id": "t1", "agent": "codex", "cycle": "build", "title": "T1", "description": "D1"})
    monkeypatch.setattr(wizard, "_launch_screen_preview", lambda task, scan: (_ for _ in ()).throw(EOFError()))
    assert wizard.cmd_launch_ftue(workspace={"workspace_name": "ws"}) is False
    assert dispatched == []


def test_cmd_launch_ftue_direct_nontty_skips_workspace_scan_and_returns_false(monkeypatch, capsys):
    scans = []
    dispatched = []

    def scan_workspace(**options):
        scans.append(options)
        return {"workspace_name": "test"}

    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(synlynk, "run_workspace_scan", scan_workspace)
    monkeypatch.setattr(synlynk, "dispatch_agent", lambda **kw: dispatched.append(kw))

    assert wizard.cmd_launch_ftue() is False
    assert scans == []
    assert dispatched == []
    err = capsys.readouterr().err.lower()
    assert "terminal" in err
    assert "dry-run" in err
    assert "dispatch" in err


def test_cmd_launch_ftue_with_confirmed_workspace_runs_without_tty(monkeypatch):
    selected_from = {}
    dispatched = []
    confirmed_workspace = {
        "workspace_name": "confirmed-ws",
        "topology": "multi",
        "repos": [{"name": "api"}],
    }
    chosen = {
        "id": "t1",
        "agent": "codex",
        "cycle": "build",
        "title": "T1",
        "description": "D1",
    }

    def select_tasks(scan):
        selected_from.update(scan)
        return [chosen]

    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(
        synlynk,
        "run_workspace_scan",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("must not rescan")),
    )
    monkeypatch.setattr(synlynk, "_select_launch_tasks", select_tasks)
    monkeypatch.setattr(synlynk, "_returning_launch_summary", lambda scan: None)
    monkeypatch.setattr(synlynk, "resolve_fleet", lambda: {"codex": {"availability": "installed"}})
    monkeypatch.setattr(wizard, "_launch_screen_tasks", lambda tasks, scan: chosen)
    monkeypatch.setattr(wizard, "_launch_screen_preview", lambda task, scan: (True, "do it"))
    monkeypatch.setattr(
        synlynk,
        "dispatch_agent",
        lambda **kw: dispatched.append(kw) or {"id": "job-1"},
    )

    assert wizard.cmd_launch_ftue(workspace=confirmed_workspace) is True
    assert selected_from["workspace_name"] == "confirmed-ws"
    assert len(dispatched) == 1


def test_tui_needs_a_terminal_and_exits_nonzero():
    result = _run(["tui"])
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert b"needs a terminal" in output.lower()
    assert len(output) < _OUTPUT_BOUND
    assert b"usage: synlynk" not in output.lower()
