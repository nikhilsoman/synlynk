"""Unit tests for daemon resilience, supervisor heartbeat, and auto-rollups (Issues #5211 & #5215)."""

import os
import time
from unittest.mock import MagicMock, patch
import pytest
import synlynk.daemon as daemon_mod

from synlynk.daemon import (
    SynlynkDaemon,
    check_daemon_health,
    _daemon_state_path,
)
from synlynk.tpm_sweep import post_proposal_interim_rollup


def test_loop_records_heartbeat_after_reconcile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / "daemon.pid")
    heartbeat = tmp_path / "daemon.heartbeat"
    monkeypatch.setattr(daemon_mod, "_pkg", lambda name, default=None: (lambda: {"watch_interval_seconds": 0}) if name == "load_config" else default)
    monkeypatch.setattr(daemon_mod.local_http_auth, "ensure_local_token", lambda: None)
    monkeypatch.setattr(d, "_get_mtimes", lambda path: {})
    monkeypatch.setattr(d, "_refresh_github_tokens", lambda: None)
    monkeypatch.setattr(d, "_run_capability_watch_tick", lambda config: None)
    monkeypatch.setattr(d, "_run_quota_calibration_tick", lambda config: None)
    monkeypatch.setattr(daemon_mod, "_reconcile_daemon_jobs", lambda: heartbeat.unlink(missing_ok=True))
    monkeypatch.setattr(daemon_mod, "_dispatch_ready_jobs", lambda **kwargs: (_ for _ in ()).throw(KeyboardInterrupt()))

    class FakeServer:
        def __init__(self, *args): pass
        def serve_forever(self): pass

    monkeypatch.setattr("http.server.HTTPServer", FakeServer)
    before = time.time()
    with pytest.raises(KeyboardInterrupt):
        d._run_loop()
    assert before <= float(heartbeat.read_text()) <= time.time()


def test_loop_records_heartbeat_when_reconcile_raises(tmp_path, monkeypatch):
    """gh:#6176: a persistently-failing _reconcile_daemon_jobs() must not

    block the dead-man's-switch heartbeat for the tick -- the heartbeat
    write used to be sequenced after reconcile inside the same try block,
    so an unguarded exception there (unlike every sibling step, which
    already has its own try/except) silently skipped the heartbeat every
    tick until whatever is raising is fixed, even though the daemon
    process itself stays alive. GitHub token refresh is a separate,
    independently try/except-guarded statement later in the loop body, so
    it was never blocked by reconcile raising -- this test also lets the
    loop run a bounded number of ticks (instead of ending the first tick
    via dispatch itself raising) so it can assert that later refresh step
    still runs after a reconcile failure, not just the one-off refresh
    before the loop starts.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / "daemon.pid")
    heartbeat = tmp_path / "daemon.heartbeat"
    monkeypatch.setattr(daemon_mod, "_pkg", lambda name, default=None: (lambda: {"watch_interval_seconds": 0}) if name == "load_config" else default)
    monkeypatch.setattr(daemon_mod.local_http_auth, "ensure_local_token", lambda: None)
    monkeypatch.setattr(d, "_get_mtimes", lambda path: {})
    token_refresh_calls = []
    monkeypatch.setattr(d, "_refresh_github_tokens", lambda: token_refresh_calls.append(1))
    d.token_refresh_interval_seconds = 0
    monkeypatch.setattr(d, "_run_capability_watch_tick", lambda config: None)
    monkeypatch.setattr(d, "_run_quota_calibration_tick", lambda config: None)
    monkeypatch.setattr("synlynk.quota_capture.poll_once", lambda: None)

    reconcile_calls = []

    def exploding_reconcile():
        reconcile_calls.append(1)
        # Safety net: on unfixed code this raise is swallowed by the loop's
        # broad outer except and the loop spins forever (reconcile is never
        # given its own try/except), so bail out deterministically after a
        # few ticks rather than hanging the test suite.
        if len(reconcile_calls) >= 3:
            raise KeyboardInterrupt()
        raise RuntimeError("simulated persistent reconcile failure")

    monkeypatch.setattr(daemon_mod, "_reconcile_daemon_jobs", exploding_reconcile)
    # Dispatch must return normally here (not raise) so the loop actually
    # reaches the later time-based token-refresh check within the same
    # tick as a reconcile failure. reconcile's own safety net above still
    # bounds the test deterministically after 3 ticks.
    monkeypatch.setattr(daemon_mod, "_dispatch_ready_jobs", lambda **kwargs: 0)

    class FakeServer:
        def __init__(self, *args): pass
        def serve_forever(self): pass

    monkeypatch.setattr("http.server.HTTPServer", FakeServer)
    before = time.time()
    with pytest.raises(KeyboardInterrupt):
        d._run_loop()
    assert heartbeat.exists(), "heartbeat must still be recorded when reconcile raises"
    assert before <= float(heartbeat.read_text()) <= time.time()
    assert len(reconcile_calls) >= 2, "reconcile must keep running on later ticks too"
    # token_refresh_calls[0] is the one-off refresh before the loop starts;
    # anything beyond that happened inside a tick where reconcile had
    # already raised, proving token refresh isn't blocked by it.
    assert len(token_refresh_calls) > 1, (
        "token refresh must run again during the loop, after a reconcile "
        "failure, not just once before the loop starts"
    )


def test_loop_stops_on_emfile_during_heartbeat_write(tmp_path, monkeypatch, capsys):
    """gh:#6176 PR review: splitting the heartbeat write into its own
    try/except (so a raising reconcile no longer skips it) must not drop
    the pre-existing EMFILE-specific handling that used to wrap the
    heartbeat write together with reconcile and dispatch -- a heartbeat
    write that fails with EMFILE must still log the reason and raise
    SystemExit(1) rather than being swallowed by a bare `except Exception`.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / "daemon.pid")
    monkeypatch.setattr(daemon_mod, "_pkg", lambda name, default=None: (lambda: {"watch_interval_seconds": 0}) if name == "load_config" else default)
    monkeypatch.setattr(daemon_mod.local_http_auth, "ensure_local_token", lambda: None)
    monkeypatch.setattr(d, "_get_mtimes", lambda path: {})
    monkeypatch.setattr(d, "_refresh_github_tokens", lambda: None)
    monkeypatch.setattr(d, "_run_capability_watch_tick", lambda config: None)
    monkeypatch.setattr(d, "_run_quota_calibration_tick", lambda config: None)
    monkeypatch.setattr(daemon_mod, "_reconcile_daemon_jobs", lambda: None)

    def exploding_heartbeat():
        raise OSError(daemon_mod.errno.EMFILE, "Too many open files")

    monkeypatch.setattr(d, "_record_heartbeat", exploding_heartbeat)
    monkeypatch.setattr(daemon_mod, "_dispatch_ready_jobs", lambda **kwargs: (_ for _ in ()).throw(AssertionError("dispatch must not run after heartbeat EMFILE")))

    class FakeServer:
        def __init__(self, *args): pass
        def serve_forever(self): pass

    monkeypatch.setattr("http.server.HTTPServer", FakeServer)
    with pytest.raises(SystemExit) as excinfo:
        d._run_loop()
    assert excinfo.value.code == 1
    assert "too many open files (EMFILE)" in capsys.readouterr().err


@pytest.mark.parametrize("age,wedged", [(0, False), (300, True)])
def test_status_reports_heartbeat_age(tmp_path, monkeypatch, capsys, age, wedged):
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / "daemon.pid")
    (tmp_path / "daemon.pid").write_text(str(os.getpid()))
    (tmp_path / "daemon.heartbeat").write_text(str(time.time() - age))
    monkeypatch.setattr(d, "_is_running", lambda: True)
    d.status()
    assert ("[WEDGED]" in capsys.readouterr().out) is wedged


def test_stop_removes_heartbeat_with_pidfile(tmp_path, monkeypatch):
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / "daemon.pid")
    (tmp_path / "daemon.pid").write_text("1234")
    heartbeat = tmp_path / "daemon.heartbeat"
    heartbeat.write_text(str(time.time()))
    monkeypatch.setattr(d, "_resolve_live_pid", lambda: 1234)
    monkeypatch.setattr(daemon_mod.os, "kill", lambda *args: None)
    monkeypatch.setattr(daemon_mod, "_pid_is_alive", lambda pid: False)
    d.stop()
    assert not (tmp_path / "daemon.pid").exists()
    assert not heartbeat.exists()


@pytest.mark.parametrize("pid", [None, 1234])
def test_stop_removes_heartbeat_when_process_missing(tmp_path, monkeypatch, pid):
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / "daemon.pid")
    heartbeat = tmp_path / "daemon.heartbeat"
    heartbeat.write_text(str(time.time()))
    monkeypatch.setattr(d, "_resolve_live_pid", lambda: pid)
    def missing(*_args):
        raise ProcessLookupError()
    monkeypatch.setattr(daemon_mod.os, "kill", missing)
    d.stop()
    assert not heartbeat.exists()


def test_daemon_heartbeat_updated_on_tick(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("synlynk.daemon._repo_common_dir", lambda strict=True: str(tmp_path))
    os.makedirs(".synlynk", exist_ok=True)
    d = SynlynkDaemon()
    d.pidfile = str(tmp_path / ".synlynk" / "daemon.pid")

    # Record heartbeat
    d._record_heartbeat()
    hb_file = tmp_path / ".synlynk" / "daemon.heartbeat"
    assert hb_file.exists()
    ts = float(hb_file.read_text().strip())
    assert abs(ts - time.time()) < 2.0


def test_check_daemon_health_detects_flatline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("synlynk.daemon._repo_common_dir", lambda strict=True: str(tmp_path))
    os.makedirs(".synlynk", exist_ok=True)
    sentinel_path = str(tmp_path / ".synlynk" / "sentinel.json")

    # Mock running daemon with an old heartbeat (>120s)
    pid_file = tmp_path / ".synlynk" / "daemon.pid"
    pid_file.write_text(str(os.getpid()))
    hb_file = tmp_path / ".synlynk" / "daemon.heartbeat"
    hb_file.write_text(str(time.time() - 300))  # 5 mins ago

    monkeypatch.setattr("synlynk.daemon._daemon_state_path", lambda name: str(tmp_path / ".synlynk" / name))
    monkeypatch.setattr("synlynk.daemon._probe_pidfile_health", lambda p: "running")

    alerts = []
    def fake_write_alert(level, code, msg, **kwargs):
        alerts.append((level, code, msg))

    monkeypatch.setattr("synlynk.daemon._write_sentinel_alert", fake_write_alert)

    check_daemon_health(sentinel_path=sentinel_path)
    flatline_alerts = [a for a in alerts if a[1] == "DAEMON_FLATLINE"]
    assert len(flatline_alerts) == 1
    assert "heartbeat flatlined" in flatline_alerts[0][2]


def test_daemon_loop_survives_autonomous_tick_exception(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("synlynk.daemon._repo_common_dir", lambda strict=True: str(tmp_path))
    d = SynlynkDaemon(autonomous=True)
    d.pidfile = str(tmp_path / "daemon.pid")

    # Mock _autonomous_tick to raise an exception once then stop
    call_count = 0
    def exploding_tick():
        nonlocal call_count
        call_count += 1
        raise RuntimeError("Simulated autonomous tick database crash")

    monkeypatch.setattr(d, "_autonomous_tick", exploding_tick)

    # Run single iteration of protected tick
    success = d._safe_autonomous_tick()
    assert success is False
    assert call_count == 1
    # Daemon did not crash, caught gracefully


def test_post_proposal_interim_rollup_posts_to_active_proposal(tmp_path, monkeypatch):
    import synlynk as sl

    db_file = tmp_path / "state.db"
    conn = sl._get_db(str(db_file))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, issue_url TEXT, status TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS stories (story_id TEXT PRIMARY KEY, title TEXT, status TEXT, readiness TEXT)")
        conn.execute("INSERT INTO approval_tickets (story_id, action, issue_url, status) VALUES ('v0.32.4', 'release_proposal', 'https://github.com/nikhilsoman/synlynk/issues/5219', 'open')")
        conn.execute("INSERT INTO stories (story_id, title, status, readiness) VALUES ('story-1', 'Task 1', 'done', 'ready')")
        conn.execute("INSERT INTO stories (story_id, title, status, readiness) VALUES ('story-2', 'Task 2', 'open', 'ready')")
        conn.commit()

        captured = {}
        def fake_run_gh_as_role(role, args, **kwargs):
            captured["role"] = role
            captured["args"] = args
            mock = MagicMock()
            mock.returncode = 0
            mock.stdout = "https://github.com/nikhilsoman/synlynk/issues/5219#issuecomment-999"
            return mock

        monkeypatch.setattr("synlynk.gh_role.run_gh_as_role", fake_run_gh_as_role)

        res = post_proposal_interim_rollup(
            story_id="story-1",
            pr_number=5221,
            pr_title="feat: implement task 1",
            status="merged",
            conn=conn,
        )
        assert res is not None
        assert captured["role"] == "tpm"
        assert "5219" in captured["args"]
        assert "PR #5221" in " ".join(captured["args"])
    finally:
        conn.close()
