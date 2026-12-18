"""Active-session marker file: which session is open in this working directory.

Mirrors the existing .synlynk/config.json / .synlynk/telemetry.json file-marker
convention rather than introducing a new state mechanism. Single active session
per working directory — concurrent dispatch across worktrees races on this file
(documented gap, see plan header).
"""

import json
import os


def _active_session_path() -> str:
    return os.path.join(".synlynk", "active_session.json")


def _read_active_session() -> str:
    """Returns the open session_id, or None if no session is active."""
    path = _active_session_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    return data.get("session_id")


def _write_active_session(session_id: str) -> None:
    os.makedirs(".synlynk", exist_ok=True)
    with open(_active_session_path(), "w") as f:
        json.dump({"session_id": session_id}, f)


def _clear_active_session() -> None:
    path = _active_session_path()
    if os.path.exists(path):
        os.remove(path)


import fcntl
from contextlib import contextmanager

from synlynk import _write_json_atomic


def _active_claims_path() -> str:
    return os.path.join(".synlynk", "active_claims.json")


@contextmanager
def _claims_lock():
    path = _active_claims_path()
    lock_path = f"{path}.lock"
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    handle = open(lock_path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            handle.close()
        except Exception:
            pass


def _read_active_claim_leases_unlocked() -> dict:
    path = _active_claims_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
    return data.get("claims", {})


def _read_active_claim_leases() -> dict:
    """Returns {story_id: lease_id} for every story this checkout has claimed."""
    with _claims_lock():
        return _read_active_claim_leases_unlocked()


def _read_active_claims() -> list:
    """Returns the list of story_ids this checkout has claimed via `synlynk story claim`."""
    return list(_read_active_claim_leases().keys())


def _add_active_claim(story_id: str, lease_id: str) -> None:
    with _claims_lock():
        claims = _read_active_claim_leases_unlocked()
        claims[story_id] = lease_id
        os.makedirs(".synlynk", exist_ok=True)
        _write_json_atomic(_active_claims_path(), {"claims": claims})


def _remove_active_claim(story_id: str) -> None:
    with _claims_lock():
        claims = _read_active_claim_leases_unlocked()
        claims.pop(story_id, None)
        os.makedirs(".synlynk", exist_ok=True)
        _write_json_atomic(_active_claims_path(), {"claims": claims})


import hashlib
import sqlite3
import time
from typing import Optional, Dict, Any
from synlynk.wal_ledger import write_transaction

HEARTBEAT_INTERVAL_SECONDS = 60
SESSION_LEASE_SECONDS = 900


def init_session_registry_schema(conn: sqlite3.Connection) -> None:
    """Ensure the session_registry table exists in state.db."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_registry (
            session_id    TEXT PRIMARY KEY,
            harness       TEXT NOT NULL,
            role          TEXT,
            pid           INTEGER NOT NULL,
            hostname      TEXT,
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            heartbeat_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at    TIMESTAMP NOT NULL,
            status        TEXT NOT NULL DEFAULT 'active'
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_session_registry_status ON session_registry(status, expires_at);"
    )


def register_session(
    harness: str,
    role: Optional[str] = None,
    session_id: Optional[str] = None,
    duration_seconds: int = SESSION_LEASE_SECONDS,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Register an active session in state.db with heartbeat tracking."""
    import os
    owns_conn = False
    if conn is None:
        from synlynk import _get_db
        conn = _get_db()
        owns_conn = True

    try:
        init_session_registry_schema(conn)
        
        if session_id is None:
            now = time.time()
            session_id = f"sess-{hashlib.md5(f'{harness}:{role}:{now}:{os.getpid()}'.encode()).hexdigest()[:12]}"
        
        pid = os.getpid()
        hostname = os.uname().nodename if hasattr(os, 'uname') else 'unknown'
        now = time.time()
        now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        expires_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + duration_seconds))
        
        with write_transaction(conn):
            existing = conn.execute(
                "SELECT session_id FROM session_registry WHERE session_id=? AND status='active'",
                (session_id,),
            ).fetchone()
            
            if existing:
                conn.execute(
                    "UPDATE session_registry SET heartbeat_at=?, expires_at=? WHERE session_id=?",
                    (now_str, expires_at, session_id),
                )
                action = "renewed"
            else:
                conn.execute(
                    """INSERT INTO session_registry
                       (session_id, harness, role, pid, hostname, registered_at, heartbeat_at, expires_at, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active')""",
                    (session_id, harness, role, pid, hostname, now_str, now_str, expires_at),
                )
                action = "registered"
        
        return {
            "session_id": session_id,
            "harness": harness,
            "role": role,
            "pid": pid,
            "expires_at": expires_at,
            "action": action,
        }
    finally:
        if owns_conn:
            conn.close()


def heartbeat_session(
    session_id: str,
    extend_seconds: int = SESSION_LEASE_SECONDS,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Send a heartbeat to renew an active session."""
    owns_conn = False
    if conn is None:
        from synlynk import _get_db
        conn = _get_db()
        owns_conn = True

    try:
        init_session_registry_schema(conn)
        now = time.time()
        now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        expires_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + extend_seconds))
        
        with write_transaction(conn):
            res = conn.execute(
                "UPDATE session_registry SET heartbeat_at=?, expires_at=MAX(expires_at, ?) WHERE session_id=? AND status='active'",
                (now_str, expires_at, session_id),
            )
            return res.rowcount > 0
    finally:
        if owns_conn:
            conn.close()


def get_active_sessions(conn: Optional[sqlite3.Connection] = None) -> list:
    """Return all active sessions that have not expired."""
    owns_conn = False
    if conn is None:
        from synlynk import _get_db
        conn = _get_db()
        owns_conn = True

    try:
        init_session_registry_schema(conn)
        now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))
        rows = conn.execute(
            """SELECT session_id, harness, role, pid, heartbeat_at, expires_at
               FROM session_registry 
               WHERE status='active' AND expires_at > ?
               ORDER BY heartbeat_at DESC""",
            (now_str,),
        ).fetchall()
        
        return [
            {
                "session_id": row[0],
                "harness": row[1],
                "role": row[2],
                "pid": row[3],
                "heartbeat_at": row[4],
                "expires_at": row[5],
            }
            for row in rows
        ]
    finally:
        if owns_conn:
            conn.close()
