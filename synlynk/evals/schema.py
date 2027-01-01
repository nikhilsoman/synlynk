"""Schema helpers and write-boundary enforcement for Phase 1 continuous evals.

Phase 1 writes only to `eval_stage_event`, `eval_change_event`, `eval_finding`,
and `rsi_evaluations`; operational source tables remain strictly read-only.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import uuid
from typing import Any, Iterator

from synlynk.migrations.m0054_eval_trace_tables import _up as _create_trace_tables
from synlynk.migrations.m0067_eval_framework import _up as _create_change_table

EVAL_WRITE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "eval_stage_event",
        "eval_change_event",
        "eval_finding",
        "rsi_evaluations",
    }
)

EVAL_CHANGE_KINDS: tuple[str, ...] = (
    "pr_merged",
    "policy_changed",
    "mode_flipped",
    "model_changed",
    "daemon_restarted",
    "version_bumped",
)

_WRITE_ACTIONS = frozenset(
    {
        sqlite3.SQLITE_INSERT,
        sqlite3.SQLITE_UPDATE,
        sqlite3.SQLITE_DELETE,
    }
)

_DDL_ACTIONS = frozenset(
    {
        sqlite3.SQLITE_ALTER_TABLE,
        sqlite3.SQLITE_CREATE_TABLE,
        sqlite3.SQLITE_DROP_TABLE,
        sqlite3.SQLITE_CREATE_INDEX,
        sqlite3.SQLITE_DROP_INDEX,
        sqlite3.SQLITE_CREATE_TRIGGER,
        sqlite3.SQLITE_DROP_TRIGGER,
        sqlite3.SQLITE_CREATE_VIEW,
        sqlite3.SQLITE_DROP_VIEW,
    }
)


def ensure_eval_schema(conn: sqlite3.Connection) -> None:
    """Idempotently ensure Phase 1 eval tables and indexes exist on ``conn``."""
    _create_trace_tables(conn)
    _create_change_table(conn)
    rsi_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'rsi_evaluations'"
    ).fetchone()
    if not rsi_exists:
        ws_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'workspace_agents'"
        ).fetchone()
        agent_col = (
            "agent_id TEXT NOT NULL REFERENCES workspace_agents(agent_id)"
            if ws_exists
            else "agent_id TEXT NOT NULL"
        )
        conn.execute(
            f"""CREATE TABLE IF NOT EXISTS rsi_evaluations (
                eval_id TEXT PRIMARY KEY,
                {agent_col},
                cycle_timestamp TEXT NOT NULL,
                proposals_count INTEGER DEFAULT 0,
                proposals_accepted INTEGER DEFAULT 0,
                rework_count INTEGER DEFAULT 0,
                verification_passes INTEGER DEFAULT 0,
                estimated_cost REAL DEFAULT 0.0,
                actual_cost REAL DEFAULT 0.0,
                calculated_score REAL NOT NULL,
                circuit_breaker_tripped INTEGER DEFAULT 0,
                notes TEXT
            )"""
        )
    conn.commit()


@contextlib.contextmanager
def write_guard(
    conn: sqlite3.Connection,
    allowlist: frozenset[str] | set[str] = EVAL_WRITE_ALLOWLIST,
) -> Iterator[None]:
    """Install a SQLite authorizer denying writes outside ``allowlist``."""
    allowed = frozenset(allowlist)

    def _authorizer(
        action_code: int,
        arg1: str | None,
        arg2: str | None,
        db_name: str | None,
        trigger_name: str | None,
    ) -> int:
        if action_code in _WRITE_ACTIONS:
            if arg1 in allowed:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        if action_code in _DDL_ACTIONS:
            if arg1 in allowed:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    conn.set_authorizer(_authorizer)
    try:
        yield
    finally:
        # Python 3.10 rejects subsequent queries if the callback is None.
        conn.set_authorizer(lambda *_args: sqlite3.SQLITE_OK)


def record_change_event(
    conn: sqlite3.Connection,
    *,
    ts: str,
    kind: str,
    dedupe_key: str,
    ref: str | None = None,
    attrs: dict[str, Any] | None = None,
    event_id: str | None = None,
) -> bool:
    """Insert an ``eval_change_event`` row idempotently on ``dedupe_key``."""
    if kind not in EVAL_CHANGE_KINDS:
        raise ValueError(
            f"invalid change kind {kind!r}; expected one of {', '.join(EVAL_CHANGE_KINDS)}"
        )
    row_id = event_id or f"chg-{uuid.uuid4().hex[:12]}"
    payload = json.dumps(attrs or {}, sort_keys=True)
    cursor = conn.execute(
        """INSERT OR IGNORE INTO eval_change_event (
            id, ts, kind, ref, attrs_json, dedupe_key
        ) VALUES (?, ?, ?, ?, ?, ?)""",
        (row_id, ts, kind, ref, payload, dedupe_key),
    )
    conn.commit()
    return cursor.rowcount == 1
