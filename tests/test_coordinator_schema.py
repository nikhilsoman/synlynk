"""PR-1 ledger schema, incarnation and pilot settings."""

import json
import sqlite3
from contextlib import closing

import pytest

import synlynk
from synlynk.migrations.runner import run_pending_migrations


TABLES = {"work_items", "work_item_aliases", "attempts", "coordinator_meta"}


@pytest.fixture
def conn(tmp_path):
    with closing(synlynk._get_db(str(tmp_path / "ledger.db"))) as conn:
        yield conn


def assert_ledger_tables(conn):
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )}
    assert TABLES <= tables


def test_fresh_database_has_ledger_tables(conn):
    assert_ledger_tables(conn)


def test_existing_database_gains_ledger_tables():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("PRAGMA user_version = 48")
        run_pending_migrations(conn)
        assert_ledger_tables(conn)


def insert_attempt(conn, incarnation, seq, *, purpose="build", status="active"):
    token = f"{incarnation}:{seq}:nonce"
    conn.execute(
        """INSERT INTO attempts
           (attempt_id, work_item_id, purpose, incarnation, seq, token,
            owner_session, request_key, status)
           VALUES (?, 'item', ?, ?, ?, ?, 'session', ?, ?)""",
        (f"attempt-{seq}", purpose, incarnation, seq, token, f"request-{seq}", status),
    )
    return token


def test_only_one_active_attempt_per_item_and_purpose(conn):
    from synlynk import coordinator

    incarnation = coordinator.current_incarnation(conn)
    conn.execute("INSERT INTO work_items (work_item_id) VALUES ('item')")
    insert_attempt(conn, incarnation, 1)
    with pytest.raises(sqlite3.IntegrityError, match="attempts.work_item_id, attempts.purpose"):
        insert_attempt(conn, incarnation, 2)
    insert_attempt(conn, incarnation, 3, purpose="review")
    insert_attempt(conn, incarnation, 4, status="completed")


def test_incarnation_persists_and_rotation_invalidates_tokens(conn):
    from synlynk import coordinator

    incarnation = coordinator.current_incarnation(conn)
    assert incarnation
    assert coordinator.current_incarnation(conn) == incarnation
    conn.execute("INSERT INTO work_items (work_item_id) VALUES ('item')")
    token = insert_attempt(conn, incarnation, 1)
    conn.commit()
    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    with closing(sqlite3.connect(db_path)) as other:
        assert coordinator.current_incarnation(other) == incarnation
        assert coordinator.token_valid(other, token) is True
        assert coordinator.token_valid(other, f"{incarnation}:1:forged") is False
    replacement = coordinator.new_incarnation(conn)
    assert replacement and replacement != incarnation
    assert coordinator.current_incarnation(conn) == replacement
    assert coordinator.token_valid(conn, token) is False


def test_pilot_defaults(tmp_path, monkeypatch):
    from synlynk import coordination_config

    monkeypatch.chdir(tmp_path)
    assert {key: coordination_config.get(key) for key in (
        "heartbeat_seconds", "lease_seconds", "park_deadline_hours",
        "reconcile_deadline_hours", "epic", "alert_owner", "admission.mode",
        "reservations.mode", "overlap.mode",
    )} == {
        "heartbeat_seconds": 60,
        "lease_seconds": 300,
        "park_deadline_hours": 24,
        "reconcile_deadline_hours": 4,
        "epic": "gh:#5821",
        "alert_owner": "owner",
        "admission.mode": "enforce",
        "reservations.mode": "observe",
        "overlap.mode": "observe",
    }


def test_workspace_overrides_pilot_defaults(tmp_path, monkeypatch):
    from synlynk import coordination_config

    monkeypatch.chdir(tmp_path)
    workspace = tmp_path / ".synlynk" / "workspace.json"
    workspace.parent.mkdir()
    workspace.write_text(json.dumps({"coordination": {
        "heartbeat_seconds": 30,
        "reservations": {"mode": "enforce"},
    }}))
    assert coordination_config.get("heartbeat_seconds") == 30
    assert coordination_config.get("reservations.mode") == "enforce"
    assert coordination_config.get("lease_seconds") == 300
