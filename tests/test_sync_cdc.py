import sqlite3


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
               "action": "INSERT", "record_id": "s-1", "payload": {"story_id": "s-1", "status": "in_progress"}}
    assert apply_change(conn, payload) is True
    assert apply_change(conn, payload) is False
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
