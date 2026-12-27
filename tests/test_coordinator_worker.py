"""Tests for synlynk.coordinator_worker public functions."""

import os
import signal
import sqlite3
import subprocess

import pytest

from synlynk import coordinator_worker


@pytest.fixture()
def coord_env(tmp_path, monkeypatch):
    db = tmp_path / "coord.db"
    db.touch()
    monkeypatch.setenv("SYNLYNK_ATTEMPT_ID", "attempt-1")
    monkeypatch.setenv("SYNLYNK_ATTEMPT_TOKEN", "token-1")
    monkeypatch.setenv("SYNLYNK_ATTEMPT_REQUEST", "request-1")
    monkeypatch.setenv("SYNLYNK_COORDINATION_DB", str(db))
    monkeypatch.delenv("SYNLYNK_COORDINATION_EXIT_FILE", raising=False)
    return db


def _patch_coord(monkeypatch, start=True, renew=True, complete=True, interval=60):
    from synlynk import coordinator
    from synlynk import coordination_config
    from synlynk import jobs

    monkeypatch.setattr(coordinator, "start_worker", lambda conn, a, t, r: start)
    monkeypatch.setattr(coordinator, "renew", lambda conn, a, t: renew)
    monkeypatch.setattr(jobs, "complete_coordinated_worker", lambda conn, a, t: complete)
    monkeypatch.setattr(coordination_config, "get", lambda key: interval)


class FakeWorker:
    def __init__(self, results, killed=None):
        self.results = list(results)
        self.killed = killed if killed is not None else []
        self.wait_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def wait(self, timeout=None):
        self.wait_calls += 1
        outcome = self.results.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def kill(self):
        self.killed.append(True)


def _patch_popen(monkeypatch, fake):
    monkeypatch.setattr(subprocess, "Popen", lambda argv, env=None: fake)


def test_record_exit_without_env_returns_code(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNLYNK_COORDINATION_EXIT_FILE", raising=False)
    assert coordinator_worker._record_exit(3) == 3


def test_record_exit_writes_file(monkeypatch, tmp_path):
    dest = tmp_path / "exit-code"
    monkeypatch.setenv("SYNLYNK_COORDINATION_EXIT_FILE", str(dest))
    assert coordinator_worker._record_exit(7) == 7
    assert dest.read_text(encoding="utf-8") == "7\n"


def test_record_exit_zero(monkeypatch, tmp_path):
    dest = tmp_path / "exit-code"
    monkeypatch.setenv("SYNLYNK_COORDINATION_EXIT_FILE", str(dest))
    assert coordinator_worker._record_exit(0) == 0
    assert dest.read_text(encoding="utf-8") == "0\n"


def test_main_start_refused(coord_env, monkeypatch, capsys):
    _patch_coord(monkeypatch, start=False)
    rc = coordinator_worker.main(["true"], {"A": "1"})
    assert rc == 1
    assert "start refused" in capsys.readouterr().err


def test_main_success_zero(coord_env, monkeypatch, tmp_path):
    _patch_coord(monkeypatch, start=True, complete=True)
    dest = tmp_path / "exit-code"
    monkeypatch.setenv("SYNLYNK_COORDINATION_EXIT_FILE", str(dest))
    fake = FakeWorker([0])
    _patch_popen(monkeypatch, fake)
    rc = coordinator_worker.main(["echo", "hi"], {"A": "1"})
    assert rc == 0
    assert dest.read_text(encoding="utf-8") == "0\n"


def test_main_success_nonzero_passthrough(coord_env, monkeypatch):
    _patch_coord(monkeypatch, start=True, complete=True)
    fake = FakeWorker([5])
    _patch_popen(monkeypatch, fake)
    rc = coordinator_worker.main(["false"], {})
    assert rc == 5


def test_main_negative_result_maps_to_signal_code(coord_env, monkeypatch):
    _patch_coord(monkeypatch, start=True, complete=True)
    fake = FakeWorker([-signal.SIGTERM])
    _patch_popen(monkeypatch, fake)
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 128 - (-signal.SIGTERM)


def test_main_completion_refused(coord_env, monkeypatch, capsys, tmp_path):
    _patch_coord(monkeypatch, start=True, complete=False)
    dest = tmp_path / "exit-code"
    monkeypatch.setenv("SYNLYNK_COORDINATION_EXIT_FILE", str(dest))
    fake = FakeWorker([0])
    _patch_popen(monkeypatch, fake)
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 1
    assert "completion refused" in capsys.readouterr().err
    assert dest.read_text(encoding="utf-8") == "1\n"


def test_main_lease_lost_kills_worker(coord_env, monkeypatch, capsys, tmp_path):
    _patch_coord(monkeypatch, start=True, renew=False, complete=True)
    dest = tmp_path / "exit-code"
    monkeypatch.setenv("SYNLYNK_COORDINATION_EXIT_FILE", str(dest))
    fake = FakeWorker([subprocess.TimeoutExpired("cmd", 60)])
    _patch_popen(monkeypatch, fake)
    # Force the worker.kill() branch (not process-group leader).
    monkeypatch.setattr(os, "getpgrp", lambda: 999999)
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 1
    assert fake.killed == [True]
    assert "lease lost" in capsys.readouterr().err
    assert dest.read_text(encoding="utf-8") == "1\n"


def test_main_lease_lost_killpg_branch(coord_env, monkeypatch, capsys):
    _patch_coord(monkeypatch, start=True, renew=False, complete=True)
    fake = FakeWorker([subprocess.TimeoutExpired("cmd", 60)])
    _patch_popen(monkeypatch, fake)
    sentinel = object()
    monkeypatch.setattr(os, "getpgrp", lambda: sentinel)
    monkeypatch.setattr(os, "getpid", lambda: sentinel)
    killed = []
    monkeypatch.setattr(os, "killpg", lambda pgid, sig: killed.append((pgid, sig)))
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 1
    assert killed == [(sentinel, signal.SIGTERM)]
    assert fake.killed == []
    assert "lease lost" in capsys.readouterr().err


def test_main_renew_then_success(coord_env, monkeypatch):
    from synlynk import coordinator

    _patch_coord(monkeypatch, start=True, complete=True)
    calls = []
    monkeypatch.setattr(
        coordinator, "renew", lambda conn, a, t: calls.append(1) or True
    )
    fake = FakeWorker([subprocess.TimeoutExpired("cmd", 60), 0])
    _patch_popen(monkeypatch, fake)
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 0
    assert calls == [1]
    assert fake.wait_calls == 2


def test_main_renew_sqlite_error_is_lease_lost(coord_env, monkeypatch, capsys):
    from synlynk import coordinator

    _patch_coord(monkeypatch, start=True, complete=True)

    def _boom(conn, attempt, token):
        raise sqlite3.Error("db gone")

    monkeypatch.setattr(coordinator, "renew", _boom)
    fake = FakeWorker([subprocess.TimeoutExpired("cmd", 60)])
    _patch_popen(monkeypatch, fake)
    monkeypatch.setattr(os, "getpgrp", lambda: 999999)
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 1
    assert "lease lost" in capsys.readouterr().err


def test_main_sqlite_connect_failure(coord_env, monkeypatch, capsys):
    _patch_coord(monkeypatch, start=True, complete=True)
    monkeypatch.setattr(
        sqlite3, "connect", lambda *a, **k: (_ for _ in ()).throw(sqlite3.Error("no db"))
    )
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 1
    assert "failed" in capsys.readouterr().err


def test_main_oserror_from_popen(coord_env, monkeypatch, capsys):
    _patch_coord(monkeypatch, start=True, complete=True)
    monkeypatch.setattr(
        subprocess, "Popen", lambda argv, env=None: (_ for _ in ()).throw(OSError("exec"))
    )
    rc = coordinator_worker.main(["cmd"], {})
    assert rc == 1
    assert "failed" in capsys.readouterr().err


def test_main_missing_env_raises_keyerror(tmp_path, monkeypatch):
    monkeypatch.delenv("SYNLYNK_ATTEMPT_ID", raising=False)
    monkeypatch.delenv("SYNLYNK_ATTEMPT_TOKEN", raising=False)
    monkeypatch.delenv("SYNLYNK_ATTEMPT_REQUEST", raising=False)
    monkeypatch.delenv("SYNLYNK_COORDINATION_DB", raising=False)
    with pytest.raises(KeyError):
        coordinator_worker.main(["cmd"], {})
