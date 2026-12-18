"""Workspace incarnation and fencing token helpers for the work ledger."""

import sqlite3
from uuid import uuid4


def current_incarnation(conn: sqlite3.Connection) -> str:
    """Read or initialize the incarnation in the caller's transaction."""
    query = "SELECT value FROM coordinator_meta WHERE key = 'incarnation'"
    row = conn.execute(query).fetchone()
    if row is None:
        conn.execute(
            """INSERT INTO coordinator_meta (key, value) VALUES ('incarnation', ?)
               ON CONFLICT(key) DO NOTHING""",
            (uuid4().hex,),
        )
        row = conn.execute(query).fetchone()
    return row[0]


def new_incarnation(conn: sqlite3.Connection) -> str:
    """Rotate the incarnation in the caller's transaction, fencing old tokens."""
    incarnation = uuid4().hex
    conn.execute(
        """INSERT INTO coordinator_meta (key, value) VALUES ('incarnation', ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (incarnation,),
    )
    return incarnation


def token_valid(conn: sqlite3.Connection, token: str) -> bool:
    """Check that an issued token belongs to the current incarnation."""
    return conn.execute(
        """SELECT 1 FROM attempts
           JOIN coordinator_meta
             ON coordinator_meta.key = 'incarnation'
            AND coordinator_meta.value = attempts.incarnation
           WHERE attempts.token = ?""",
        (token,),
    ).fetchone() is not None
