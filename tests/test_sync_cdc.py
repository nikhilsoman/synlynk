import json
import sqlite3

import pytest


@pytest.mark.parametrize("tenant", [None, "other", ""])
def test_apply_rejects_missing_or_mismatched_tenant(tenant):
    from synlynk.cdc import apply_change, ensure_sync_schema

    conn = sqlite3.connect(":memory:")
    ensure_sync_schema(conn)
    conn.execute("CREATE TABLE stories (id TEXT PRIMARY KEY)")
    change = {"change_id": "bad", "table_name": "stories", "action": "INSERT",
              "record_id": "x", "payload": {"id": "x"}}
    if tenant is not None:
        change["tenant_id"] = tenant
    with pytest.raises(ValueError):
        apply_change(conn, change, expected_tenant="acme")
    assert conn.execute("SELECT count(*) FROM stories").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM _sync_applied").fetchone() == (0,)


def test_outbox_captures_synced_rows_and_replays_idempotently():
    from synlynk.cdc import apply_change, ensure_sync_schema, enqueue_change

    conn = sqlite3.connect(":memory:")
    ensure_sync_schema(conn)
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT NOT NULL)")
    enqueue_change(conn, tenant_id="acme", table_name="stories", action="INSERT",
                   record_id="s-1", payload={"story_id": "s-1", "status": "in_progress"})
    assert conn.execute("SELECT tenant_id, table_name, record_id FROM _sync_outbox").fetchone() == (
        "acme", "stories", "s-1"
    )

    change = conn.execute("SELECT payload_json, change_id FROM _sync_outbox").fetchone()
    payload = {"change_id": change[1], "tenant_id": "acme", "table_name": "stories",
               "action": "INSERT", "record_id": "s-1", "payload": json.loads(change[0])}
    assert apply_change(conn, payload, expected_tenant="acme") is True
    assert apply_change(conn, payload, expected_tenant="acme") is False
    assert conn.execute("SELECT status FROM stories WHERE story_id='s-1'").fetchone() == ("in_progress",)


def test_finops_rollup_is_tenant_scoped_and_append_only():
    from synlynk.cdc import ensure_sync_schema, finops_rollup

    conn = sqlite3.connect(":memory:")
    ensure_sync_schema(conn)
    conn.executemany(
        "INSERT INTO _sync_costs (change_id, tenant_id, workspace_id, amount_usd) VALUES (?, ?, ?, ?)",
        [("a", "acme", "eng", 1.25), ("b", "acme", "ops", 2.75), ("c", "other", "eng", 99.0)],
    )
    assert finops_rollup(conn, "acme") == {"tenant_id": "acme", "total_usd": 4.0, "workspaces": {"eng": 1.25, "ops": 2.75}}
    conn.execute("INSERT INTO _sync_costs VALUES (?, ?, ?, ?)", ("d", "acme", "eng", 0.5))
    assert finops_rollup(conn, "acme")["workspaces"]["eng"] == 1.75
    conn.execute("INSERT INTO _sync_costs VALUES (?, ?, ?, ?)", ("e", "acme", "eng", -0.1))
    with pytest.raises(ValueError):
        finops_rollup(conn, "acme")


@pytest.mark.parametrize("action", ["UPDATE", "DELETE", "INSERT"])
def test_failed_write_is_not_recorded(action):
    from synlynk.cdc import apply_change, ensure_sync_schema

    conn = sqlite3.connect(":memory:")
    ensure_sync_schema(conn)
    conn.execute("CREATE TABLE stories (id TEXT PRIMARY KEY, status TEXT)")
    conn.execute("INSERT INTO stories VALUES ('existing', 'old')")
    change = {"change_id": "failed", "tenant_id": "acme", "table_name": "stories",
              "action": action, "record_id": "missing", "payload": {"id": "existing", "status": "new"}}
    with pytest.raises((ValueError, sqlite3.IntegrityError)):
        apply_change(conn, change, expected_tenant="acme")
    assert conn.execute("SELECT count(*) FROM _sync_applied").fetchone() == (0,)


@pytest.mark.parametrize("table", ["_sync_applied", "_sync_outbox", "_sync_costs", "_sync_custom", "_SYNC_custom"])
def test_internal_tables_cannot_be_remote_targets(table):
    from synlynk.cdc import apply_change, ensure_sync_schema

    conn = sqlite3.connect(":memory:")
    ensure_sync_schema(conn)
    change = {"change_id": "bad", "tenant_id": "acme", "table_name": table,
              "action": "DELETE", "record_id": "x", "payload": {}}
    with pytest.raises(ValueError):
        apply_change(conn, change, expected_tenant="acme")
    assert conn.execute("SELECT count(*) FROM _sync_applied").fetchone() == (0,)


@pytest.mark.parametrize("action", ["UPDATE", "DELETE"])
def test_invalid_primary_key_identifier_is_rejected(action):
    from synlynk.cdc import apply_change, ensure_sync_schema

    conn = sqlite3.connect(":memory:")
    ensure_sync_schema(conn)
    conn.execute('CREATE TABLE stories ("bad key" TEXT PRIMARY KEY, status TEXT)')
    change = {"change_id": "bad", "tenant_id": "acme", "table_name": "stories",
              "action": action, "record_id": "x", "payload": {"status": "new"}}
    with pytest.raises(ValueError):
        apply_change(conn, change, expected_tenant="acme")
    assert conn.execute("SELECT count(*) FROM _sync_applied").fetchone() == (0,)
