"""Local-first change capture and tenant-scoped FinOps primitives.

The module deliberately works with a plain ``sqlite3.Connection``.  Network
transport is a separate concern: callers can ship rows from ``_sync_outbox``
to a relay and apply them again safely.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def ensure_sync_schema(conn) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS _sync_outbox (
            seq_id INTEGER PRIMARY KEY AUTOINCREMENT,
            change_id TEXT NOT NULL UNIQUE,
            tenant_id TEXT NOT NULL,
            table_name TEXT NOT NULL,
            action TEXT NOT NULL,
            record_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            committed_at TEXT NOT NULL DEFAULT (datetime('now')),
            synced_at TEXT
        );
        CREATE TABLE IF NOT EXISTS _sync_applied (
            change_id TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS _sync_costs (
            change_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            amount_usd REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sync_outbox_pending
            ON _sync_outbox (tenant_id, synced_at, seq_id);
        """
    )
    conn.commit()


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("invalid SQL identifier")
    return value


def enqueue_change(conn, *, tenant_id: str, table_name: str, action: str,
                   record_id: str, payload: dict[str, Any], change_id: str | None = None) -> str:
    ensure_sync_schema(conn)
    if not tenant_id or action not in {"INSERT", "UPDATE", "DELETE"}:
        raise ValueError("invalid change metadata")
    change_id = change_id or str(uuid.uuid4())
    conn.execute(
        "INSERT INTO _sync_outbox (change_id, tenant_id, table_name, action, record_id, payload_json) VALUES (?, ?, ?, ?, ?, ?)",
        (change_id, tenant_id, _identifier(table_name), action, str(record_id), json.dumps(payload, sort_keys=True)),
    )
    conn.commit()
    return change_id


def apply_change(conn, change: dict[str, Any], *, expected_tenant: str) -> bool:
    """Apply one remote change; return False when it was already applied."""
    ensure_sync_schema(conn)
    required = ("change_id", "tenant_id", "table_name", "action", "record_id", "payload")
    if any(key not in change for key in required):
        raise ValueError("incomplete change envelope")
    if not isinstance(expected_tenant, str) or not expected_tenant or change["tenant_id"] != expected_tenant:
        raise ValueError("tenant mismatch")
    table_name = _identifier(change["table_name"])
    if table_name.lower().startswith("_sync_"):
        raise ValueError("internal sync tables cannot be remote targets")
    if conn.execute("SELECT 1 FROM _sync_applied WHERE change_id=?", (change["change_id"],)).fetchone():
        return False
    table = f'"{table_name}"'
    payload = change["payload"]
    if not isinstance(payload, dict):
        raise ValueError("change payload must be an object")
    primary_key = next((row[1] for row in conn.execute(f"PRAGMA table_info({table})") if row[5]), None)
    key_column = f'"{_identifier(primary_key or "rowid")}"'
    if change["action"] == "DELETE":
        cursor = conn.execute(f"DELETE FROM {table} WHERE {key_column} = ?", (change["record_id"],))
    elif change["action"] in {"INSERT", "UPDATE"}:
        columns = [f'"{_identifier(key)}"' for key in payload]
        values = [payload[key] for key in payload]
        placeholders = ", ".join("?" for _ in columns)
        if change["action"] == "INSERT":
            cursor = conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", values)
        else:
            assignments = ", ".join(f"{column}=?" for column in columns)
            cursor = conn.execute(f"UPDATE {table} SET {assignments} WHERE {key_column} = ?", [*values, change["record_id"]])
    else:
        raise ValueError("unsupported change action")
    if cursor.rowcount == 0:
        raise ValueError("change affected no rows")
    conn.execute("INSERT INTO _sync_applied (change_id) VALUES (?)", (change["change_id"],))
    conn.commit()
    return True


def finops_rollup(conn, tenant_id: str) -> dict[str, Any]:
    if conn.execute("SELECT 1 FROM _sync_costs WHERE tenant_id=? AND amount_usd < 0 LIMIT 1", (tenant_id,)).fetchone():
        raise ValueError("negative cost amount")
    rows = conn.execute(
        "SELECT workspace_id, SUM(amount_usd) FROM _sync_costs WHERE tenant_id=? GROUP BY workspace_id ORDER BY workspace_id",
        (tenant_id,),
    ).fetchall()
    return {"tenant_id": tenant_id, "total_usd": sum(row[1] for row in rows),
            "workspaces": {row[0]: row[1] for row in rows}}
