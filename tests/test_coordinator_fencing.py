"""PR-4 lifecycle and fencing against the migrated workspace ledger."""

import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest

from synlynk import _get_db, coordinator


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with closing(_get_db(str(tmp_path / "ledger.db"))) as conn:
        conn.execute("INSERT INTO stories (story_id) VALUES ('story-one')")
        conn.commit()
        yield conn


def admit(conn, key="request"):
    return coordinator.admit(conn, alias="story-one", purpose="build",
                             owner_session="original", request_key=key)


def launch(conn):
    attempt = admit(conn)
    args = (attempt["attempt_id"], attempt["token"])
    assert coordinator.record_launch_intent(conn, *args, "request", branch="work/keep")
    return args


def test_only_one_start_with_matching_request(conn):
    args = launch(conn)
    assert not coordinator.start_worker(conn, *args, "another-request")
    assert not coordinator.start_worker(conn, args[0], "wrong-token", "request")
    assert coordinator.start_worker(conn, *args, "request")
    assert not coordinator.start_worker(conn, *args, "request")
    assert admit(conn, "other")["reason"] == "already_owned"


def test_concurrent_workers_cannot_both_start(conn):
    args = launch(conn)
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    barrier = Barrier(2)

    def start():
        with closing(sqlite3.connect(db)) as worker:
            barrier.wait(timeout=5)
            return coordinator.start_worker(worker, *args, "request")

    with ThreadPoolExecutor(2) as pool:
        contenders = [pool.submit(start) for _ in range(2)]
        assert sorted(future.result() for future in contenders) == [False, True]


def test_takeover_preserves_branch_and_order_and_rejects_stale_worker(conn):
    args = launch(conn)
    replacement = coordinator.takeover(conn, args[0], "replacement")
    assert replacement["branch"] == "work/keep"
    assert replacement["scope_order"] == 1
    assert replacement["seq"] > replacement["scope_order"]
    assert not coordinator.start_worker(conn, *args, "request")
    assert not coordinator.renew(conn, *args)
    assert not coordinator.complete(conn, *args)
    assert not coordinator.yield_attempt(conn, *args)
    assert not coordinator.check_protected_write(conn, *args)


def test_crash_before_start_abandons_attempt_and_retains_branch(conn):
    args = launch(conn)
    coordinator.recover(conn, datetime.now(timezone.utc) + timedelta(hours=1))
    row = conn.execute("SELECT status, branch FROM attempts WHERE attempt_id=?", args[:1])
    assert tuple(row.fetchone()) == ("abandoned", "work/keep")
    assert not coordinator.start_worker(conn, *args, "request")


@pytest.mark.parametrize("running", [False, True])
def test_legacy_release_can_cancel_launch_but_cannot_release_running_worker(conn, running):
    from synlynk.jobs import release_task_lease

    attempt = coordinator.gate_dispatch(
        conn, alias="story-one", owner_session="legacy-owner", request_key="request",
        role="dev", legacy_story=True,
    )
    args = (attempt["attempt_id"], attempt["token"])
    assert coordinator.record_launch_intent(conn, *args, "request")
    if running:
        assert coordinator.start_worker(conn, *args, "request")
    assert release_task_lease("story-one", "legacy-owner", conn=conn) is not running
    assert not coordinator.start_worker(conn, *args, "request")
    assert admit(conn, "another")["admitted"] is not running


def test_rotation_blocks_admission_until_uncertainty_reconciled(conn):
    args = launch(conn)
    assert coordinator.start_worker(conn, *args, "request")
    assert coordinator.record_effect(conn, *args, "uncertain")
    coordinator.new_incarnation(conn)
    conn.commit()
    assert not coordinator.start_worker(conn, *args, "request")
    assert not admit(conn, "request")["admitted"]
    assert not admit(conn, "next")["admitted"]
    assert not coordinator.reconcile_uncertain(conn)
    assert coordinator.reconcile_effect(conn, args[0], "uncertain")
    assert coordinator.reconcile_uncertain(conn)
    assert admit(conn, "next")["admitted"]


def test_applied_restore_fences_snapshot_tokens(conn, tmp_path, monkeypatch):
    from synlynk.state_repair import restore_state_db

    attempt_id, token = launch(conn)
    assert coordinator.start_worker(conn, attempt_id, token, "request")
    source = conn.execute("PRAGMA database_list").fetchone()[2]
    restored_path = tmp_path / "restored.db"
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(tmp_path / "registry.json"))
    restore_state_db(source, restored_path, slug="demo", archive_root=tmp_path / "archive", apply=True)
    with closing(sqlite3.connect(restored_path)) as restored:
        assert not coordinator.check_protected_write(restored, attempt_id, token)
        assert not admit(restored, "next")["admitted"]
        assert coordinator.reconcile_uncertain(restored)
        assert admit(restored, "next")["admitted"]


def test_yield_fences_and_holds_ownership_until_reconciliation(conn):
    args = launch(conn)
    assert coordinator.start_worker(conn, *args, "request")
    assert coordinator.record_effect(conn, *args, "pending-write")
    assert not coordinator.yield_attempt(conn, *args)
    assert not coordinator.check_protected_write(conn, *args)
    assert not admit(conn, "other")["admitted"]
    assert coordinator.reconcile_effect(conn, args[0], "pending-write")
    assert coordinator.yield_attempt(conn, *args)
    assert admit(conn, "other")["admitted"]


def test_park_and_takeover_deadlines_alert_and_retain_reservation(conn, monkeypatch):
    alerts = []
    monkeypatch.setattr("synlynk.sentinel._write_sentinel_alert", lambda *args: alerts.append(args))
    now = datetime.now(timezone.utc)
    args = launch(conn)
    assert coordinator.start_worker(conn, *args, "request")
    assert coordinator.record_effect(conn, *args, "pending-write")
    assert coordinator.park(conn, *args, now=now)
    assert coordinator.takeover(conn, args[0], "replacement", now=now) is None
    coordinator.enforce_deadlines(conn, now + timedelta(hours=3))
    assert alerts == []
    coordinator.enforce_deadlines(conn, now + timedelta(hours=4))
    assert len(alerts) == 1 and "owner" in alerts[0][2]
    coordinator.enforce_deadlines(conn, now + timedelta(hours=24))
    assert len(alerts) == 2 and "owner" in alerts[1][2]
    assert not admit(conn, "other")["admitted"]
    assert coordinator.reconcile_effect(conn, args[0], "pending-write")
    assert coordinator.takeover(conn, args[0], "replacement")["scope_order"] == 1


def test_running_worker_can_renew_and_complete_once(conn):
    args = launch(conn)
    assert coordinator.start_worker(conn, *args, "request")
    assert coordinator.renew(conn, *args)
    assert coordinator.complete(conn, *args)
    assert not coordinator.complete(conn, *args)


def test_completion_preserves_uncertain_effect_reservation(conn):
    args = launch(conn)
    assert coordinator.start_worker(conn, *args, "request")
    assert coordinator.record_effect(conn, *args, "unconfirmed")
    assert coordinator.complete(conn, *args)
    assert not admit(conn, "next")["admitted"]
    assert not coordinator.check_protected_write(conn, *args)


def test_worker_entrypoint_consumes_intent_before_running_command(conn, tmp_path):
    attempt_id, token = launch(conn)
    env = dict(os.environ, SYNLYNK_COORDINATION_DB=conn.execute("PRAGMA database_list").fetchone()[2],
               SYNLYNK_ATTEMPT_ID=attempt_id, SYNLYNK_ATTEMPT_TOKEN=token,
               SYNLYNK_ATTEMPT_REQUEST="request")
    env.pop("SYNLYNK_ALLOW_CWD_FALLBACK", None)
    from synlynk import coordinator_worker

    command = [sys.executable, coordinator_worker.__file__, "sh", "-c", "echo run >> launches"]
    assert subprocess.run(command, env=env, check=False).returncode == 0
    assert subprocess.run(command, env=env, check=False).returncode != 0
    assert (tmp_path / "launches").read_text() == "run\n"
    assert conn.execute("SELECT status FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()[0] == "completed"


def test_gh_write_guard_rejects_old_worker_even_with_current_request_environment(conn):
    from synlynk.gh_shim import coordination_write_refusal

    attempt_id, token = launch(conn)
    assert coordinator.start_worker(conn, attempt_id, token, "request")
    env = dict(SYNLYNK_COORDINATION_DB=conn.execute("PRAGMA database_list").fetchone()[2],
               SYNLYNK_ATTEMPT_ID=attempt_id, SYNLYNK_ATTEMPT_TOKEN=token)
    assert coordination_write_refusal(["pr", "merge", "3"], env) is None
    assert coordinator.takeover(conn, attempt_id, "replacement")
    assert coordination_write_refusal(["pr", "merge", "3"], env)
    assert coordination_write_refusal(["pr", "view", "3"], env) is None
