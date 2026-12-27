"""Standing release envelope.

Owner-signed permission to cut releases inside a rung, a named workspace
set, a permitted operation set, a spend cap (spent plus reservations), and
an expiry. Unsigned, expired, out-of-scope, excluded, and over-budget
requests fail closed. Red main, orphan-lease recurrence, a stale scorecard,
and an exhausted budget freeze the envelope and roll back cut releases.
Policy, security, merge authority, and destructive upgrades are never
inside an envelope. Renewal and rung promotion require the owner secret.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4


EXCLUDED_OPERATIONS = frozenset({
    "policy",
    "security",
    "merge_authority",
    "destructive_upgrade",
})


class EnvelopeRefused(RuntimeError):
    """Fail-closed refusal. The message is the machine-readable reason."""


def connect(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    ensure_schema(conn)
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS approval_tickets (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            story_id      TEXT NOT NULL,
            action        TEXT NOT NULL,
            issue_url     TEXT NOT NULL UNIQUE,
            status        TEXT NOT NULL DEFAULT 'open',
            opened_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at   TIMESTAMP,
            consumed_at   TIMESTAMP,
            constituent_story_ids TEXT,
            theme         TEXT,
            goal_id       TEXT,
            part_index    INTEGER DEFAULT 1,
            total_parts   INTEGER DEFAULT 1,
            continuation_ticket_url TEXT,
            split_reason  TEXT
        );
        CREATE TABLE IF NOT EXISTS release_envelopes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER,
            scope TEXT NOT NULL,
            rung INTEGER NOT NULL,
            workspaces_json TEXT NOT NULL,
            operations_json TEXT NOT NULL,
            spend_cap_usd REAL NOT NULL,
            spent_usd REAL NOT NULL DEFAULT 0,
            reserved_usd REAL NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            owner_signature TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            freeze_reason TEXT,
            daily_release_cap INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS release_envelope_releases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            envelope_id INTEGER NOT NULL,
            version TEXT NOT NULL,
            day TEXT NOT NULL,
            status TEXT NOT NULL,
            audit_json TEXT NOT NULL,
            recorded_at TEXT NOT NULL,
            UNIQUE(envelope_id, version)
        );
        """
    )
    conn.commit()


def sign_envelope(
    *,
    secret: str,
    scope: str,
    rung: int,
    workspaces,
    operations,
    spend_cap_usd: float,
    expires_at: str,
    daily_release_cap: int,
) -> str:
    payload = _canonical(
        scope=scope,
        rung=rung,
        workspaces=workspaces,
        operations=operations,
        spend_cap_usd=spend_cap_usd,
        expires_at=expires_at,
        daily_release_cap=daily_release_cap,
    )
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_envelope(
    conn: sqlite3.Connection,
    *,
    scope: str,
    rung: int,
    workspaces,
    operations,
    spend_cap_usd: float,
    expires_at: str,
    daily_release_cap: int,
    owner_signature: str,
    story_id: str,
) -> int:
    ensure_schema(conn)
    issue_url = f"envelope://local/{story_id}/{uuid4().hex}"
    cur = conn.execute(
        "INSERT INTO approval_tickets (story_id, action, issue_url, status, theme) "
        "VALUES (?, 'release_envelope', ?, 'resolved', ?)",
        (story_id, issue_url, scope),
    )
    ticket_id = int(cur.lastrowid)
    now = datetime.now(timezone.utc).isoformat()
    env = conn.execute(
        """
        INSERT INTO release_envelopes (
            ticket_id, scope, rung, workspaces_json, operations_json, spend_cap_usd,
            expires_at, owner_signature, daily_release_cap, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticket_id,
            scope,
            int(rung),
            json.dumps(sorted(workspaces)),
            json.dumps(sorted(operations)),
            float(spend_cap_usd),
            expires_at,
            owner_signature or "",
            int(daily_release_cap),
            now,
        ),
    )
    conn.commit()
    return int(env.lastrowid)


def reserve_spend(conn, envelope_id: int, amount: float, *, owner_secret: str, now: datetime) -> None:
    row = _load(conn, envelope_id)
    _require_operable(row, owner_secret, now)
    amount = _require_valid_amount(amount)
    if row["spent_usd"] + row["reserved_usd"] + amount > row["spend_cap_usd"]:
        raise EnvelopeRefused("over_budget")
    conn.execute(
        "UPDATE release_envelopes SET reserved_usd = reserved_usd + ? WHERE id=?",
        (amount, envelope_id),
    )
    conn.commit()


def authorize_release(
    conn,
    *,
    envelope_id: int,
    version: str,
    workspace: str,
    operation: str,
    cost_usd: float,
    rung: int,
    now: datetime,
    owner_secret: str,
    main_red: bool = False,
    orphan_lease_recurrence: bool = False,
    scorecard_stale: bool = False,
) -> dict:
    cost_usd = _require_valid_amount(cost_usd)
    row = _load(conn, envelope_id)
    _require_operable(row, owner_secret, now)
    _apply_freeze_signals(
        conn, row, now,
        main_red=main_red,
        orphan_lease_recurrence=orphan_lease_recurrence,
        scorecard_stale=scorecard_stale,
    )
    _require_operation_allowed(row, workspace, operation, rung)
    _require_capacity(conn, row, version, cost_usd, now)
    audit = {
        "event": "release_cut",
        "version": version,
        "workspace": workspace,
        "operation": operation,
        "cost_usd": float(cost_usd),
        "rung": int(rung),
    }
    conn.execute(
        """
        INSERT INTO release_envelope_releases (
            envelope_id, version, day, status, audit_json, recorded_at
        ) VALUES (?, ?, ?, 'cut', ?, ?)
        """,
        (envelope_id, version, _day(now), json.dumps(audit, sort_keys=True), _iso(now)),
    )
    conn.execute(
        "UPDATE release_envelopes SET spent_usd = spent_usd + ? WHERE id=?",
        (float(cost_usd), envelope_id),
    )
    conn.commit()
    return {"status": "cut", "version": version, "ticket_id": row["ticket_id"]}


def observe_signals(
    conn,
    envelope_id: int,
    *,
    owner_secret: str,
    now: datetime,
    main_red: bool = False,
    orphan_lease_recurrence: bool = False,
    scorecard_stale: bool = False,
) -> None:
    row = _load(conn, envelope_id)
    _require_operable(row, owner_secret, now)
    _apply_freeze_signals(
        conn, row, now,
        main_red=main_red,
        orphan_lease_recurrence=orphan_lease_recurrence,
        scorecard_stale=scorecard_stale,
    )


def fail_release(conn, envelope_id: int, version: str, *, now: datetime) -> None:
    _rollback(conn, envelope_id, "release_failed", now, version=version)
    conn.commit()


def engage_kill_switch(conn, envelope_id: int, *, now: datetime) -> None:
    row = _load(conn, envelope_id)
    _rollback(conn, envelope_id, "kill_switch", now)
    conn.execute(
        "UPDATE release_envelopes SET status='killed', freeze_reason='kill_switch' WHERE id=?",
        (row["id"],),
    )
    conn.commit()


def renew_envelope(conn, envelope_id: int, *, expires_at: str, owner_secret: str, now: datetime) -> None:
    row = _load(conn, envelope_id)
    _require_owner(row, owner_secret)
    if row["status"] == "killed":
        raise EnvelopeRefused("killed")
    signature = sign_envelope(
        secret=owner_secret,
        scope=row["scope"],
        rung=row["rung"],
        workspaces=json.loads(row["workspaces_json"]),
        operations=json.loads(row["operations_json"]),
        spend_cap_usd=row["spend_cap_usd"],
        expires_at=expires_at,
        daily_release_cap=row["daily_release_cap"],
    )
    conn.execute(
        """
        UPDATE release_envelopes
        SET expires_at=?, owner_signature=?, status='active', freeze_reason=NULL
        WHERE id=?
        """,
        (expires_at, signature, envelope_id),
    )
    conn.commit()


def promote_rung(conn, envelope_id: int, *, rung: int, owner_secret: str, now: datetime) -> None:
    row = _load(conn, envelope_id)
    _require_owner(row, owner_secret)
    if row["status"] == "killed":
        raise EnvelopeRefused("killed")
    signature = sign_envelope(
        secret=owner_secret,
        scope=row["scope"],
        rung=int(rung),
        workspaces=json.loads(row["workspaces_json"]),
        operations=json.loads(row["operations_json"]),
        spend_cap_usd=row["spend_cap_usd"],
        expires_at=row["expires_at"],
        daily_release_cap=row["daily_release_cap"],
    )
    conn.execute(
        "UPDATE release_envelopes SET rung=?, owner_signature=? WHERE id=?",
        (int(rung), signature, envelope_id),
    )
    conn.commit()


def release_rows(conn, envelope_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT version, status, audit_json, day, recorded_at
        FROM release_envelope_releases WHERE envelope_id=? ORDER BY id
        """,
        (envelope_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _require_valid_amount(value) -> float:
    """Fail closed on non-numeric, non-finite or negative monetary amounts."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        raise EnvelopeRefused("invalid_amount") from None
    if not math.isfinite(amount) or amount < 0:
        raise EnvelopeRefused("invalid_amount")
    return amount


def _canonical(*, scope, rung, workspaces, operations, spend_cap_usd, expires_at, daily_release_cap) -> str:
    body = {
        "daily_release_cap": int(daily_release_cap),
        "expires_at": expires_at,
        "operations": sorted(operations),
        "rung": int(rung),
        "scope": scope,
        "spend_cap_usd": float(spend_cap_usd),
        "workspaces": sorted(workspaces),
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def _load(conn, envelope_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM release_envelopes WHERE id=?", (envelope_id,)).fetchone()
    if row is None:
        raise EnvelopeRefused("missing")
    return row


def _require_owner(row: sqlite3.Row, owner_secret: str) -> None:
    if not row["owner_signature"]:
        raise EnvelopeRefused("owner_only")
    expected = sign_envelope(
        secret=owner_secret,
        scope=row["scope"],
        rung=row["rung"],
        workspaces=json.loads(row["workspaces_json"]),
        operations=json.loads(row["operations_json"]),
        spend_cap_usd=row["spend_cap_usd"],
        expires_at=row["expires_at"],
        daily_release_cap=row["daily_release_cap"],
    )
    if not hmac.compare_digest(expected, row["owner_signature"]):
        raise EnvelopeRefused("owner_only")


def _require_operable(row: sqlite3.Row, owner_secret: str, now: datetime) -> None:
    if row["status"] == "killed":
        raise EnvelopeRefused("killed")
    if row["status"] == "frozen":
        raise EnvelopeRefused(f"frozen:{row['freeze_reason'] or 'frozen'}")
    if not row["owner_signature"]:
        raise EnvelopeRefused("unsigned")
    try:
        _require_owner(row, owner_secret)
    except EnvelopeRefused:
        raise EnvelopeRefused("unsigned")
    expires = datetime.fromisoformat(row["expires_at"])
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if now.astimezone(timezone.utc) >= expires.astimezone(timezone.utc):
        raise EnvelopeRefused("expired")


def _apply_freeze_signals(
    conn, row: sqlite3.Row, now: datetime, *, main_red: bool, orphan_lease_recurrence: bool, scorecard_stale: bool,
) -> None:
    reason = None
    if main_red:
        reason = "red_main"
    elif orphan_lease_recurrence:
        reason = "orphan_lease_recurrence"
    elif scorecard_stale:
        reason = "stale_scorecard"
    elif row["spent_usd"] + row["reserved_usd"] >= row["spend_cap_usd"]:
        reason = "exhausted_budget"
    if reason is None:
        return
    _rollback(conn, row["id"], reason, now)
    conn.execute(
        "UPDATE release_envelopes SET status='frozen', freeze_reason=? WHERE id=?",
        (reason, row["id"]),
    )
    conn.commit()
    raise EnvelopeRefused(f"frozen:{reason}")


def _require_operation_allowed(row: sqlite3.Row, workspace: str, operation: str, rung: int) -> None:
    if operation in EXCLUDED_OPERATIONS:
        raise EnvelopeRefused("excluded")
    workspaces = set(json.loads(row["workspaces_json"]))
    operations = set(json.loads(row["operations_json"]))
    if workspace not in workspaces or operation not in operations or int(rung) != int(row["rung"]):
        raise EnvelopeRefused("out_of_scope")


def _require_capacity(conn, row: sqlite3.Row, version: str, cost_usd: float, now: datetime) -> None:
    existing = conn.execute(
        "SELECT 1 FROM release_envelope_releases WHERE envelope_id=? AND version=?",
        (row["id"], version),
    ).fetchone()
    if existing:
        raise EnvelopeRefused("duplicate")
    day = _day(now)
    count = conn.execute(
        """
        SELECT COUNT(*) AS n FROM release_envelope_releases
        WHERE envelope_id=? AND day=? AND status='cut'
        """,
        (row["id"], day),
    ).fetchone()["n"]
    if count >= row["daily_release_cap"]:
        raise EnvelopeRefused("daily_cap")
    if row["spent_usd"] + row["reserved_usd"] + float(cost_usd) > row["spend_cap_usd"]:
        raise EnvelopeRefused("over_budget")


def _rollback(conn, envelope_id: int, reason: str, now: datetime, version: str | None = None) -> None:
    if version is None:
        rows = conn.execute(
            "SELECT id, audit_json FROM release_envelope_releases WHERE envelope_id=? AND status='cut'",
            (envelope_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, audit_json FROM release_envelope_releases
            WHERE envelope_id=? AND version=? AND status='cut'
            """,
            (envelope_id, version),
        ).fetchall()
    for release in rows:
        audit = json.loads(release["audit_json"])
        audit["automatic_rollback"] = reason
        conn.execute(
            """
            UPDATE release_envelope_releases
            SET status='rolled_back', audit_json=?, recorded_at=?
            WHERE id=?
            """,
            (json.dumps(audit, sort_keys=True), _iso(now), release["id"]),
        )


def _day(now: datetime) -> str:
    current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).date().isoformat()


def _iso(now: datetime) -> str:
    current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).isoformat()
