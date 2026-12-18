"""Atomic ownership and identity resolution for the workspace work ledger."""

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from synlynk import coordination_config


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
           WHERE attempts.token = ? AND attempts.status = 'active'""",
        (token,),
    ).fetchone() is not None


@contextmanager
def _write_transaction(conn):
    # Callers must enter outside any transaction: admission reserves the write
    # lock before resolving aliases and must own the transaction through commit.
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _issue_alias(value):
    match = re.fullmatch(r"(?:gh:#|#|https://github\.com/[^/]+/[^/]+/issues/)?(\d+)",
                         str(value or ""))
    return f"gh:#{int(match[1])}" if match else None


def _resolve_item(conn, alias, product_id=None, repository=None):
    """Find or backfill every candidate before deciding whether it is unique."""
    if alias.isdigit() and conn.execute(
        "SELECT 1 FROM stories WHERE story_id=?", (alias,)
    ).fetchone():
        issue_alias = None
    else:
        issue_alias = _issue_alias(alias)
    generated = re.fullmatch(r"story-issue-(\d+)", alias)
    if generated:
        issue_alias = _issue_alias(generated[1])
    alias = issue_alias or alias
    if issue_alias:
        number = issue_alias.removeprefix("gh:#")
        references = (number, f"#{number}", issue_alias)
        rows = conn.execute(
            """SELECT story_id, repo_id, gh_issue, source_ref FROM stories
               WHERE gh_issue IN (?, ?, ?) OR source_ref IN (?, ?, ?)
                  OR gh_issue LIKE ? OR source_ref LIKE ?""",
            (*references, *references, f"https://github.com/%/issues/{number}",
             f"https://github.com/%/issues/{number}"),
        ).fetchall()
        if not rows:
            rows = conn.execute(
                "SELECT story_id, repo_id, gh_issue, source_ref FROM stories WHERE story_id=?",
                (f"story-issue-{number}",),
            ).fetchall()
    else:
        rows = conn.execute(
            "SELECT story_id, repo_id, gh_issue, source_ref FROM stories WHERE story_id=?",
            (alias,),
        ).fetchall()

    for story_id, repo_id, gh_issue, source_ref in rows:
        if repository is not None and repo_id is not None and repository != repo_id:
            continue
        item_repo = repository if repository is not None else repo_id
        existing = conn.execute(
            """SELECT w.work_item_id FROM work_item_aliases a
               JOIN work_items w USING (work_item_id)
               WHERE a.alias=? AND a.kind='story' AND w.product_id IS ? AND w.repository IS ?""",
            (story_id, product_id, item_repo),
        ).fetchall()
        if not existing:
            item = uuid4().hex
            conn.execute("INSERT INTO work_items VALUES (?, ?, ?)", (item, product_id, item_repo))
            conn.execute("INSERT INTO work_item_aliases VALUES (?, 'story', ?)", (story_id, item))
            existing = [(item,)]
        issues = {_issue_alias(gh_issue), _issue_alias(source_ref), issue_alias} - {None}
        synthetic_issue = _issue_alias(story_id.removeprefix("story-issue-")) if (
            story_id.startswith("story-issue-")
        ) else None
        if synthetic_issue:
            issues.add(synthetic_issue)
        conn.executemany(
            "INSERT OR IGNORE INTO work_item_aliases VALUES (?, 'issue', ?)",
            [(issue, item) for (item,) in existing for issue in issues],
        )

    candidates = conn.execute(
        """SELECT DISTINCT w.work_item_id FROM work_item_aliases a
           JOIN work_items w USING (work_item_id)
           WHERE a.alias=? AND w.product_id IS ?
             AND (? IS NULL OR w.repository=?)""",
        (alias, product_id, repository, repository),
    ).fetchall()
    if not candidates:
        return False
    if len(candidates) != 1:
        return None
    item = candidates[0][0]
    conflict = conn.execute(
        """SELECT 1 FROM work_item_aliases known
           JOIN work_item_aliases other ON other.alias=known.alias AND other.kind='issue'
           JOIN work_items candidate ON candidate.work_item_id=other.work_item_id
           JOIN work_items resolved ON resolved.work_item_id=known.work_item_id
           WHERE known.work_item_id=? AND known.kind='issue' AND other.work_item_id<>?
             AND candidate.product_id IS resolved.product_id
             AND candidate.repository IS resolved.repository LIMIT 1""",
        (item, item),
    ).fetchone()
    return None if conflict else item


def _story_for_item(conn, item):
    row = conn.execute(
        """SELECT a.alias FROM work_item_aliases a JOIN stories s ON s.story_id=a.alias
           WHERE a.work_item_id=? AND a.kind='story' ORDER BY a.alias LIMIT 1""",
        (item,),
    ).fetchone()
    return row[0] if row else None


def _timestamp(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _metadata(conn, key):
    row = conn.execute("SELECT value FROM coordinator_meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _set_metadata(conn, key, value):
    conn.execute(
        """INSERT INTO coordinator_meta VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
        (key, json.dumps(value)),
    )


def record_readiness(conn, *, alias, approved_revision, ready_revision, role, budget_grant,
                     product_id=None, repository=None):
    """Persist TPM's current approved revision and the grants bound to its readiness."""
    with _write_transaction(conn):
        item = _resolve_item(conn, alias, product_id, repository)
        if item is None or item is False:
            raise ValueError(f"Ambiguous work alias: {alias}")
        _set_metadata(conn, f"readiness:{item}", {
            "approved_revision": approved_revision, "ready_revision": ready_revision,
            "role": role, "budget_grant": budget_grant,
        })


def review_assignment(conn, attempt_id):
    """Read the role and head revision captured by review admission."""
    return _metadata(conn, f"review:{attempt_id}")


def _requires_readiness(conn, item, readiness):
    if readiness is not None:
        return True
    epic = coordination_config.get("epic")
    if not epic:
        return False
    return conn.execute(
        """SELECT 1 FROM work_item_aliases a LEFT JOIN stories s ON s.story_id=a.alias
           WHERE a.work_item_id=? AND (a.alias=? OR s.title LIKE ?)""",
        (item, epic, f"[% {epic.removeprefix('gh:')}]%"),
    ).fetchone() is not None


def _admit(
    conn, *, alias, purpose, owner_session, request_key, harness, lease_seconds, override,
    product_id=None, repository=None, dispatch=False, role=None, head_revision=None,
    legacy=False, pid=None, legacy_story=False,
):
    if lease_seconds is None:
        lease_seconds = coordination_config.get("lease_seconds")
    try:
        with _write_transaction(conn):
            existing = conn.execute(
                "SELECT attempt_id, token, work_item_id FROM attempts WHERE request_key=?",
                (request_key,),
            ).fetchone()
            if existing:
                if dispatch:
                    return {"admitted": False, "reason": "queued", "detail": "request already admitted"}
                return dict(zip(("admitted", "attempt_id", "token", "work_item_id"),
                                (True, *existing)))

            item = _resolve_item(conn, alias, product_id, repository)
            if item is False:
                return {"admitted": False, "reason": "not_found"}
            if item is None:
                return {"admitted": False, "reason": "ambiguous"}
            story_id = _story_for_item(conn, item)
            readiness = _metadata(conn, f"readiness:{item}") if purpose == "build" else None
            protected = not legacy_story or _requires_readiness(conn, item, readiness)
            if purpose == "build" and protected:
                if role is None and story_id and (legacy or legacy_story):
                    role = conn.execute("SELECT role FROM stories WHERE story_id=?",
                                        (story_id,)).fetchone()[0]
                if (not readiness or not readiness["approved_revision"]
                        or readiness["ready_revision"] != readiness["approved_revision"]
                        or not role or readiness["role"] != role or not readiness["budget_grant"]):
                    return {"admitted": False, "reason": "queued", "detail": "missing or stale TPM readiness"}
            if purpose == "review" and dispatch and protected and (not role or not head_revision):
                return {"admitted": False, "reason": "queued", "detail": "review requires role and head revision"}

            now = datetime.now(timezone.utc)
            heartbeat = _timestamp(now)
            expires = _timestamp(now + timedelta(seconds=lease_seconds))
            cutoff = _timestamp(now - timedelta(seconds=lease_seconds))
            incarnation = current_incarnation(conn)
            active = conn.execute(
                """SELECT a.attempt_id, a.owner_session, a.harness,
                          a.expires_at, a.heartbeat_at, a.incarnation,
                          l.status, l.expires_at
                   FROM attempts a LEFT JOIN task_leases l ON l.lease_id=a.attempt_id
                   WHERE a.work_item_id=? AND a.purpose=? AND a.status='active'""",
                (item, purpose),
            ).fetchone()
            if active:
                attempt, holder, active_harness, expiry, beat, epoch, old_status, old_expiry = active
                if old_status is not None:
                    fresh = old_status == "active" and old_expiry > heartbeat
                    expiry = old_expiry
                else:
                    fresh = bool(beat and beat > cutoff and expiry and expiry > heartbeat)
                if fresh and epoch == incarnation and not override and not (legacy and holder == owner_session):
                    return {
                        "admitted": False, "reason": "already_owned", "leased_by": holder,
                        "harness": active_harness, "expires_at": expiry,
                    }
                conn.execute("UPDATE attempts SET status='expired' WHERE attempt_id=?", (attempt,))
                conn.execute("UPDATE task_leases SET status='expired' WHERE lease_id=?", (attempt,))

            if purpose == "build" and story_id and product_id is None and repository is None:
                # Honor leases written before the coordinator migration.
                previous = conn.execute(
                    """SELECT leased_by, harness, expires_at FROM task_leases
                       WHERE story_id=? AND status='active' AND expires_at>?
                       ORDER BY rowid DESC LIMIT 1""",
                    (story_id, heartbeat),
                ).fetchone()
                if previous and not override and not (legacy and previous[0] == owner_session):
                    return dict(zip(("admitted", "reason", "leased_by", "harness", "expires_at"),
                                    (False, "already_owned", *previous)))
                conn.execute("UPDATE task_leases SET status='expired' WHERE story_id=? AND status='active'",
                             (story_id,))

            seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM attempts").fetchone()[0]
            attempt_id = f"lease-{uuid4().hex}"
            token = f"{incarnation}:{seq}:{uuid4().hex}"
            conn.execute(
                """INSERT INTO attempts
                   (attempt_id, work_item_id, purpose, incarnation, seq, token, owner_session,
                    request_key, status, harness, pid, heartbeat_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)""",
                (attempt_id, item, purpose, incarnation, seq, token, owner_session,
                 request_key, harness, pid, heartbeat, expires),
            )
            if purpose == "review" and dispatch:
                _set_metadata(conn, f"review:{attempt_id}", {"role": role, "head_revision": head_revision})
            if purpose == "build" and story_id and (legacy or (dispatch and legacy_story)):
                conn.execute(
                    """INSERT INTO task_leases
                       (lease_id, story_id, leased_by, pid, harness, acquired_at,
                        heartbeat_at, expires_at, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active')""",
                    (attempt_id, story_id, owner_session, pid, harness, heartbeat, heartbeat, expires),
                )
                if legacy:
                    conn.execute(
                        "UPDATE stories SET status='in_progress', readiness='in_progress' WHERE story_id=?",
                        (story_id,),
                    )
            result = {"admitted": True, "attempt_id": attempt_id, "token": token, "work_item_id": item}
            if legacy:
                result["expires_at"] = expires
            if legacy or dispatch:
                result["story_id"] = story_id
            return result
    except sqlite3.IntegrityError:
        return {"admitted": False, "reason": "already_owned"}


def admit(conn, *, alias: str, purpose: str, owner_session: str, request_key: str,
          harness: str | None = None, lease_seconds: int | None = None,
          override: bool = False) -> dict:
    """Atomically admit one owner per item and purpose, replaying by request key."""
    return _admit(
        conn, alias=alias, purpose=purpose, owner_session=owner_session,
        request_key=request_key, harness=harness, lease_seconds=lease_seconds,
        override=override, legacy_story=True,
    )


def admit_story_claim(conn, *, alias, owner_session, harness, lease_seconds, override, pid):
    """Keep the legacy lease and story projection in the admission transaction."""
    return _admit(
        conn, alias=alias, purpose="build", owner_session=owner_session, request_key=uuid4().hex,
        harness=harness, lease_seconds=lease_seconds, override=override, legacy=True,
        legacy_story=True, pid=pid,
    )


def gate_dispatch(conn, *, alias, owner_session, request_key, role, purpose="build",
                  harness=None, head_revision=None, product_id=None, repository=None,
                  override=False, legacy_story=False):
    """Admit before spawning, or queue when ownership or the ledger prevents launch."""
    owned = callable(conn) and not isinstance(conn, sqlite3.Connection)
    try:
        if owned:
            conn = conn()
        if conn is None:
            return {"admitted": False, "reason": "queued", "detail": "ledger unavailable"}
        result = _admit(
            conn, alias=alias, purpose=purpose, owner_session=owner_session,
            request_key=request_key, harness=harness, lease_seconds=None,
            override=override, dispatch=True, role=role, head_revision=head_revision,
            product_id=product_id, repository=repository, legacy_story=legacy_story,
        )
        if result.get("reason") == "already_owned":
            result.update(reason="queued", detail="already owned")
        return result
    except (sqlite3.OperationalError, OSError, AttributeError):
        return {"admitted": False, "reason": "queued", "detail": "ledger unavailable"}
    finally:
        if owned and isinstance(conn, sqlite3.Connection):
            conn.close()


def record_worker(conn, token, *, pid, harness):
    """Record the process on the admitted attempt and its legacy lease."""
    with _write_transaction(conn):
        if token_valid(conn, token):
            conn.execute("UPDATE attempts SET pid=?, harness=? WHERE token=?", (pid, harness, token))
            conn.execute(
                """UPDATE task_leases SET pid=?, harness=? WHERE status='active'
                   AND lease_id=(SELECT attempt_id FROM attempts WHERE token=?)""",
                (pid, harness, token),
            )
            conn.execute(
                """UPDATE stories SET status='in_progress', readiness='in_progress'
                   WHERE story_id IN (SELECT l.story_id FROM task_leases l
                                      JOIN attempts a ON a.attempt_id=l.lease_id
                                      WHERE a.token=? AND l.status='active')""",
                (token,),
            )


def abandon_dispatch(conn, token):
    """Release an admission when dispatch could not start a worker."""
    with _write_transaction(conn):
        conn.execute(
            """UPDATE task_leases SET status='released' WHERE status='active'
               AND lease_id=(SELECT attempt_id FROM attempts WHERE token=? AND status='active')""",
            (token,),
        )
        conn.execute("UPDATE attempts SET status='failed' WHERE token=? AND status='active'", (token,))
