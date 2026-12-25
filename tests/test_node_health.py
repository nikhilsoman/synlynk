import os
import sqlite3
import sys
import time
import synlynk
from synlynk.autonomy import AutonomyLevel
from synlynk.node_health import (
    check_pytest_ini_retention,
    prune_old_logs_and_backups,
    prune_stale_pytest_tmp,
    rotate_daemon_log,
    run_node_health_check,
)


def test_prune_stale_pytest_tmp_skips_when_pytest_active(tmp_path):
    d = tmp_path / "pytest-of-user" / "pytest-1"
    d.mkdir(parents=True)
    removed = prune_stale_pytest_tmp(str(tmp_path), is_pytest_running_fn=lambda: True)
    assert removed == []
    assert d.exists()


def test_prune_stale_pytest_tmp_removes_dirs_when_idle(tmp_path):
    d1 = tmp_path / "pytest-of-user" / "pytest-1"
    d2 = tmp_path / "pytest-of-user" / "pytest-2"
    unrelated = tmp_path / "keep-me"
    d1.mkdir(parents=True)
    d2.mkdir(parents=True)
    unrelated.mkdir()
    (d1 / "artifact.txt").write_text("temp")

    removed = prune_stale_pytest_tmp(str(tmp_path), is_pytest_running_fn=lambda: False)
    assert set(removed) == {str(d1), str(d2)}
    assert not d1.exists()
    assert not d2.exists()
    assert unrelated.exists()


def test_rotate_daemon_log_truncates_to_tail(tmp_path):
    log = tmp_path / "daemon.log"
    log.write_bytes(b"a" * 1536 + b"b" * 512)
    rotated = rotate_daemon_log(str(log), max_bytes=512)
    assert rotated is True
    assert log.stat().st_size == 512
    assert log.read_bytes() == b"b" * 512


def test_rotate_daemon_log_noop_when_missing_or_small(tmp_path):
    missing = tmp_path / "missing.log"
    assert rotate_daemon_log(str(missing), max_bytes=512) is False

    small = tmp_path / "small.log"
    small.write_bytes(b"hello")
    assert rotate_daemon_log(str(small), max_bytes=512) is False
    assert small.read_bytes() == b"hello"


def test_check_pytest_ini_retention_detects_missing_policy(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n")
    res = check_pytest_ini_retention(str(tmp_path))
    assert res["applicable"] is True
    assert res["configured"] is False


def test_check_pytest_ini_retention_accepts_pytest_ini_and_pyproject(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\ntmp_path_retention_policy = failed\n")
    res_ini = check_pytest_ini_retention(str(tmp_path))
    assert res_ini["applicable"] is True
    assert res_ini["configured"] is True
    assert res_ini["source"] == "pytest.ini"
    assert res_ini["policy"] == "failed"

    (tmp_path / "pytest.ini").unlink()
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntmp_path_retention_policy = "failed"\n'
    )
    res_toml = check_pytest_ini_retention(str(tmp_path))
    assert res_toml["applicable"] is True
    assert res_toml["configured"] is True
    assert res_toml["source"] == "pyproject.toml"
    assert res_toml["policy"] == "failed"


def test_check_pytest_ini_retention_pyproject_stdlib_fallback(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "tomllib", None)
    monkeypatch.setitem(sys.modules, "tomli", None)

    toml_path = tmp_path / "pyproject.toml"
    toml_path.write_text(
        "[tool.pytest.ini_options] # comment\n"
        '  tmp_path_retention_policy = "failed" # bounded\n'
    )
    res_ini_opts = check_pytest_ini_retention(str(tmp_path))
    assert res_ini_opts["applicable"] is True
    assert res_ini_opts["configured"] is True
    assert res_ini_opts["source"] == "pyproject.toml"
    assert res_ini_opts["policy"] == "failed"

    toml_path.write_text("[tool.pytest]\ntmp_path_retention_policy = 'none'\n")
    res_pytest_tbl = check_pytest_ini_retention(str(tmp_path))
    assert res_pytest_tbl["configured"] is True
    assert res_pytest_tbl["policy"] == "none"

    toml_path.write_text(
        "[tool.pytest.ini_options]\n"
        '# tmp_path_retention_policy = "failed"\n'
    )
    res_commented = check_pytest_ini_retention(str(tmp_path))
    assert res_commented["configured"] is False
    assert res_commented["policy"] is None

    toml_path.write_text(
        '[tool.pytest.ini_options]\ntmp_path_retention_policy = "all"\n'
    )
    res_invalid = check_pytest_ini_retention(str(tmp_path))
    assert res_invalid["configured"] is False
    assert res_invalid["policy"] == "all"


def test_check_pytest_ini_retention_not_applicable_when_no_config(tmp_path):
    res = check_pytest_ini_retention(str(tmp_path))
    assert res["applicable"] is False
    assert res["configured"] is False


def test_prune_old_logs_and_backups_keeps_latest_two_backups(tmp_path):
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    old_log = logs_dir / "old.log"
    old_log.write_text("x")
    old_ts = time.time() - 20 * 86400
    os.utime(old_log, (old_ts, old_ts))

    fresh_log = logs_dir / "fresh.log"
    fresh_log.write_text("y")

    for i in range(3):
        bak = tmp_path / f"state.db.pre-migration-{i}.bak"
        bak.write_text("bak")
        ts = time.time() - (40 - i) * 86400
        os.utime(bak, (ts, ts))

    res = prune_old_logs_and_backups(
        str(tmp_path), log_retention_days=14, backup_retention_days=30, keep_backups=2
    )
    assert str(old_log) in res["logs_removed"]
    assert fresh_log.exists()
    assert len(res["backups_removed"]) == 1
    assert (tmp_path / "state.db.pre-migration-1.bak").exists()
    assert (tmp_path / "state.db.pre-migration-2.bak").exists()


def test_preserved_job_logs_are_pruned_by_retention_pass(tmp_path):
    """gh:#6168: durable job logs copied out of removed worktrees land in the
    same .synlynk/logs/ directory the existing retention pass already prunes
    by age -- an old one is pruned, a fresh (e.g. still-running job's) one is
    kept."""
    import synlynk.jobs as jobs

    repo_root = tmp_path / "repo"
    worktree = tmp_path / "repo" / "worktrees" / "job-old"
    old_log_dir = worktree / ".synlynk" / "logs"
    old_log_dir.mkdir(parents=True)
    (old_log_dir / "job-old.log").write_text("stale job output\n", encoding="utf-8")

    fresh_worktree = tmp_path / "repo" / "worktrees" / "job-fresh"
    fresh_log_dir = fresh_worktree / ".synlynk" / "logs"
    fresh_log_dir.mkdir(parents=True)
    (fresh_log_dir / "job-fresh.log").write_text("still running\n", encoding="utf-8")

    durable_old = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), "job-old", repo_root=str(repo_root),
    )
    durable_fresh = jobs._preserve_job_log_before_worktree_removal(
        str(fresh_worktree), "job-fresh", repo_root=str(repo_root),
    )
    assert durable_old and os.path.exists(durable_old)
    assert durable_fresh and os.path.exists(durable_fresh)

    old_ts = time.time() - 20 * 86400
    os.utime(durable_old, (old_ts, old_ts))

    res = prune_old_logs_and_backups(str(repo_root / ".synlynk"), log_retention_days=14)

    assert durable_old in res["logs_removed"]
    assert not os.path.exists(durable_old)
    assert os.path.exists(durable_fresh)


def test_prune_old_logs_and_backups_keeps_still_running_job_log(tmp_path, monkeypatch):
    """gh:#6170 finding 2: retention pruning must not delete a durable job
    log whose job_id is still marked 'running' in daemon_jobs, even when the
    log file's mtime is past the retention cutoff."""
    synlynk_home = tmp_path / ".synlynk"
    logs_dir = synlynk_home / "logs"
    logs_dir.mkdir(parents=True)

    running_log = logs_dir / "job-running.log"
    running_log.write_text("still working\n", encoding="utf-8")
    old_ts = time.time() - 20 * 86400
    os.utime(running_log, (old_ts, old_ts))

    done_log = logs_dir / "job-done.log"
    done_log.write_text("finished\n", encoding="utf-8")
    os.utime(done_log, (old_ts, old_ts))

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-running', 'running')")
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-done', 'succeeded')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(synlynk, "_get_db", lambda: sqlite3.connect(str(db_path)))

    res = prune_old_logs_and_backups(str(synlynk_home), log_retention_days=14)

    assert str(running_log) not in res["logs_removed"]
    assert running_log.exists()
    assert str(done_log) in res["logs_removed"]
    assert not done_log.exists()


def test_prune_old_logs_and_backups_defers_job_logs_on_db_lookup_failure(tmp_path, monkeypatch):
    """gh:#6170 finding 1: a lookup failure (no DB available, schema mismatch,
    etc.) is indistinguishable from "no jobs running" if it degrades to an
    empty set -- that let the pruner delete a still-running job's durable log
    on a stale mtime. A lookup failure must defer job-log pruning entirely
    rather than degrade to age-only behavior."""
    synlynk_home = tmp_path / ".synlynk"
    logs_dir = synlynk_home / "logs"
    logs_dir.mkdir(parents=True)

    old_log = logs_dir / "old.log"
    old_log.write_text("x", encoding="utf-8")
    old_ts = time.time() - 20 * 86400
    os.utime(old_log, (old_ts, old_ts))

    active_log = logs_dir / "job-active.log"
    active_log.write_text("still working\n", encoding="utf-8")
    active_exit = logs_dir / "job-active.log.exit"
    active_exit.write_text("0\n", encoding="utf-8")
    os.utime(active_log, (old_ts, old_ts))
    os.utime(active_exit, (old_ts, old_ts))

    def _boom():
        raise RuntimeError("no db")

    monkeypatch.setattr(synlynk, "_get_db", _boom)

    res = prune_old_logs_and_backups(str(synlynk_home), log_retention_days=14)

    assert res["logs_removed"] == []
    assert old_log.exists()
    assert active_log.exists()
    assert active_exit.exists()


def test_run_node_health_check_warns_under_20_pct_without_mutating(tmp_path):
    home = tmp_path / ".synlynk"
    home.mkdir()
    sentinel = home / "sentinel.md"
    log = home / "daemon.log"
    log.write_bytes(b"a" * 4096)

    res = run_node_health_check(
        str(tmp_path),
        str(home),
        AutonomyLevel.L2_GATED,
        free_pct=18.0,
        config={"daemon_log_max_mb": 0},
        sentinel_path=str(sentinel),
    )
    assert res["status"] == "warn"
    assert res["sentinel_alerted"] is True
    assert "DISK_PRESSURE_WARN" in sentinel.read_text()
    assert res["daemon_log_rotated"] is False
    assert log.stat().st_size == 4096


def test_run_node_health_check_respects_autonomy_levels_for_action_and_emergency(tmp_path):
    home = tmp_path / ".synlynk"
    home.mkdir()
    logs_dir = home / "logs"
    logs_dir.mkdir()
    old_log = logs_dir / "old.log"
    old_log.write_text("old")
    old_ts = time.time() - 20 * 86400
    os.utime(old_log, (old_ts, old_ts))

    tmp_dir = tmp_path / "tmp"
    pytest_dir = tmp_dir / "pytest-of-user" / "pytest-0"
    pytest_dir.mkdir(parents=True)

    sentinel = home / "sentinel.md"
    emergency_calls = []

    # L1_ADVISORY at <15%: advisory only, no cleanup
    res_l1 = run_node_health_check(
        str(tmp_path),
        str(home),
        AutonomyLevel.L1_ADVISORY,
        free_pct=12.0,
        tmp_root=str(tmp_dir),
        sentinel_path=str(sentinel),
        is_pytest_running_fn=lambda: False,
        run_emergency_cmd_fn=lambda cmd: emergency_calls.append(cmd),
    )
    assert res_l1["status"] == "action"
    assert old_log.exists()
    assert pytest_dir.exists()
    assert emergency_calls == []

    # L2_GATED at <10%: runs L2 cleanup, but NOT L3 emergency cache commands
    res_l2 = run_node_health_check(
        str(tmp_path),
        str(home),
        AutonomyLevel.L2_GATED,
        free_pct=8.0,
        tmp_root=str(tmp_dir),
        sentinel_path=str(sentinel),
        is_pytest_running_fn=lambda: False,
        run_emergency_cmd_fn=lambda cmd: emergency_calls.append(cmd),
    )
    assert res_l2["status"] == "emergency"
    assert not old_log.exists()
    assert not pytest_dir.exists()
    assert emergency_calls == []

    # L3_AUTONOMOUS at <10%: runs emergency cache cleanups
    res_l3 = run_node_health_check(
        str(tmp_path),
        str(home),
        AutonomyLevel.L3_AUTONOMOUS,
        free_pct=8.0,
        tmp_root=str(tmp_dir),
        sentinel_path=str(sentinel),
        is_pytest_running_fn=lambda: False,
        run_emergency_cmd_fn=lambda cmd: emergency_calls.append(cmd) or True,
    )
    assert res_l3["status"] == "emergency"
    assert len(emergency_calls) >= 1
    assert len(res_l3["emergency_caches_cleaned"]) >= 1


def test_doctor_wires_pytest_retention_health_check(tmp_path, monkeypatch):
    from synlynk.doctor import HEALTH_CHECKS, _hc_pytest_retention

    assert _hc_pytest_retention in HEALTH_CHECKS
    names = [fn.__name__ for fn in HEALTH_CHECKS]
    assert names[-1] == "_hc_graphify_dependency"

    monkeypatch.chdir(tmp_path)
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n")
    warn_res = _hc_pytest_retention()
    assert warn_res.name == "pytest_retention"
    assert warn_res.status == "warn"

    (tmp_path / "pytest.ini").write_text("[pytest]\ntmp_path_retention_policy = failed\n")
    ok_res = _hc_pytest_retention()
    assert ok_res.status == "ok"
