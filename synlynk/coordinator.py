"""Atomic ownership and identity resolution for the workspace work ledger."""

import json
import posixpath
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from synlynk import coordination_config

_LIVE = "('active', 'launching', 'running')"
_HELD = "('active', 'launching', 'running', 'parked', 'yielding', 'revoking')"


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
    _set_metadata(conn, "restore_pending", True)
    return incarnation


def _current_token(conn, token, *, attempt_id=None, running=False):
    return conn.execute(
        f"""SELECT 1 FROM attempts
           JOIN coordinator_meta
             ON coordinator_meta.key = 'incarnation'
            AND coordinator_meta.value = attempts.incarnation
           WHERE attempts.token = ? AND attempts.status IN {_LIVE}
             AND (attempts.expires_at IS NULL OR attempts.expires_at > ?)
             AND (? IS NULL OR attempts.attempt_id = ?)
             AND (NOT ? OR attempts.status = 'running')""",
        (token, _timestamp(_now()), attempt_id, attempt_id, running),
    ).fetchone() is not None


def token_valid(conn: sqlite3.Connection, token: str) -> bool:
    """Check that an issued token belongs to the current incarnation."""
    return _current_token(conn, token)


def verify_admission(conn, admission) -> bool:
    """True when a previously issued admission token and request key are still current."""
    if not isinstance(admission, dict) or not admission.get("admitted"):
        return False
    attempt_id = admission.get("attempt_id")
    token = admission.get("token")
    request_key = admission.get("request_key")
    if not attempt_id or not token or not request_key or not token_valid(conn, token):
        return False
    row = conn.execute(
        """SELECT request_key FROM attempts
           WHERE attempt_id=? AND token=? AND status='active'""",
        (attempt_id, token),
    ).fetchone()
    return row is not None and row[0] == request_key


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
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _now():
    return datetime.now(timezone.utc)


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
    product_id=None, repository=None, dispatch=False, role=None, head_revision=None, pr_number=None,
    legacy=False, pid=None, legacy_story=False, scope_paths=(), review_repository=None,
):
    if lease_seconds is None:
        lease_seconds = coordination_config.get("lease_seconds")
    try:
        with _write_transaction(conn):
            if _metadata(conn, "restore_pending"):
                return {"admitted": False, "reason": "queued", "detail": "restore reconciliation pending"}
            existing = conn.execute(
                "SELECT attempt_id, token, work_item_id FROM attempts WHERE request_key=?",
                (request_key,),
            ).fetchone()
            if existing:
                if dispatch or not token_valid(conn, existing[1]):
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

            now = _now()
            heartbeat = _timestamp(now)
            expires = _timestamp(now + timedelta(seconds=lease_seconds))
            cutoff = _timestamp(now - timedelta(seconds=lease_seconds))
            incarnation = current_incarnation(conn)
            active = conn.execute(
                f"""SELECT a.attempt_id, a.owner_session, a.harness,
                          a.expires_at, a.heartbeat_at, a.incarnation,
                          l.status, l.expires_at, a.status, a.branch, COALESCE(a.scope_order, a.seq)
                   FROM attempts a LEFT JOIN task_leases l ON l.lease_id=a.attempt_id
                   WHERE a.work_item_id=? AND a.purpose=? AND a.status IN {_HELD}""",
                (item, purpose),
            ).fetchone()
            branch = scope_order = None
            if active:
                (attempt, holder, active_harness, expiry, beat, epoch, old_status, old_expiry,
                 status, branch, scope_order) = active
                if status in ("parked", "yielding", "revoking") or _pending_effects(conn, attempt):
                    return {"admitted": False, "reason": "queued", "detail": "reservation held"}
                if status == "active" and old_status is not None:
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

            seq = _next_sequence(conn)
            attempt_id = f"lease-{uuid4().hex}"
            token = f"{incarnation}:{seq}:{uuid4().hex}"
            conn.execute(
                """INSERT INTO attempts
                   (attempt_id, work_item_id, purpose, incarnation, seq, token, owner_session,
                    request_key, status, harness, pid, heartbeat_at, expires_at, branch, scope_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)""",
                (attempt_id, item, purpose, incarnation, seq, token, owner_session,
                 request_key, harness, pid, heartbeat, expires, branch, scope_order),
            )
            if scope_paths:
                _reserve_paths(conn, attempt_id, scope_paths, coordination_config.get("reservations.mode"))
            if purpose == "review" and dispatch:
                assignment = {"role": role, "head_revision": head_revision}
                if pr_number is not None:
                    assignment["pr_number"] = pr_number
                if review_repository:
                    assignment["repository"] = review_repository.lower()
                _set_metadata(conn, f"review:{attempt_id}", assignment)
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
            if dispatch:
                result["request_key"] = request_key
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
                  harness=None, head_revision=None, pr_number=None, product_id=None, repository=None,
                  override=False, legacy_story=False, scope_paths=(), review_repository=None):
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
            pr_number=pr_number, scope_paths=scope_paths, review_repository=review_repository,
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
        row = conn.execute(
            "SELECT attempt_id FROM attempts WHERE token=? AND status IN ('active', 'launching')",
            (token,),
        ).fetchone()
        if row:
            _retire(conn, row[0], "abandoned")


def _next_sequence(conn):
    return conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM attempts").fetchone()[0]


def _retire(conn, attempt_id, status):
    conn.execute("UPDATE attempts SET status=? WHERE attempt_id=?", (status, attempt_id))
    conn.execute(
        "UPDATE task_leases SET status='released' WHERE lease_id=? AND status='active'",
        (attempt_id,),
    )


def _pending_effects(conn, attempt_id):
    return conn.execute(
        "SELECT 1 FROM attempt_effects WHERE attempt_id=? AND reconciled_at IS NULL LIMIT 1",
        (attempt_id,),
    ).fetchone() is not None


def normalize_path(path):
    """Keep an explicit trailing slash for directory scopes."""
    normalized = posixpath.normpath(path)
    if not path or "\x00" in path or path.startswith("/") or normalized in (".", "..") or normalized.startswith("../"):
        raise ValueError(f"Invalid repository-relative path: {path!r}")
    return normalized + ("/" if path.endswith("/") else "")


def _covers(scope, path):
    return scope == path or (scope.endswith("/") and path.startswith(scope))


def _paths(conn, attempt_id=None):
    return conn.execute(
        """SELECT r.seq, r.attempt_id, r.scope, a.work_item_id, w.repository
           FROM reservations r JOIN attempts a USING (attempt_id)
           JOIN work_items w USING (work_item_id)
           WHERE r.kind='path' AND r.disposition IS NULL
             AND (? IS NULL OR r.attempt_id=?) ORDER BY r.seq""",
        (attempt_id, attempt_id),
    ).fetchall()


def _item(conn, attempt_id):
    row = conn.execute("SELECT work_item_id FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown coordination attempt")
    return row[0]


def _precedence(own, rows):
    seq, _, path, item, repository = own
    for earlier, holder, scope, other_item, other_repository in rows:
        if earlier >= seq:
            break
        if item != other_item and repository == other_repository and (
            _covers(scope, path) or _covers(path, scope)
        ):
            yield {"path": path, "precedence_scope": scope, "precedence_seq": earlier,
                   "precedence_attempt": holder}


def overlaps(conn, attempt_id):
    """Return the earlier reservations that have precedence over this attempt."""
    item = _item(conn, attempt_id)
    rows = _paths(conn)
    handoffs = conn.execute(
        """SELECT parked.work_item_id FROM reservation_handoffs h
           JOIN attempts winner ON winner.attempt_id=h.precedence_attempt
           JOIN attempts parked ON parked.attempt_id=h.parked_attempt
           WHERE winner.work_item_id=? AND h.mode='enforce' AND parked.status='parked'""",
        (item,),
    )
    delegated = {holder for (holder,) in handoffs}
    blockers = [row for row in rows if row[3] not in delegated or _pending_effects(conn, row[1])]
    return [finding for row in rows if row[3] == item for finding in _precedence(row, blockers)]


def compare_pr_paths(conn, attempt_id, pr_paths):
    """Find new paths relative to the work item's held scopes."""
    item = _item(conn, attempt_id)
    scopes = [row[2] for row in _paths(conn) if row[3] == item]
    paths = {normalize_path(raw) for raw in pr_paths}
    return sorted(path for path in paths if not any(_covers(scope, path) for scope in scopes))


def _record_handoffs(conn, seq, mode):
    rows = _paths(conn)
    by_seq = {row[0]: row for row in rows}
    added = by_seq[seq]
    waits = {}
    for row in rows:
        edges = waits.setdefault(row[3], set())
        edges.update(by_seq[finding["precedence_seq"]][3] for finding in _precedence(row, rows))

    def reaches(start, target):
        visited = set()
        remaining = [start]
        while remaining:
            item = remaining.pop()
            if item == target:
                return True
            if item not in visited:
                visited.add(item)
                remaining.extend(waits.get(item, ()))
        return False

    if not any(reaches(other, added[3]) for other in waits[added[3]]):
        return
    members = {item for item in waits if reaches(item, added[3]) and reaches(added[3], item)}
    first_scopes = {}
    for row in rows:
        if row[3] in members:
            first_scopes.setdefault(row[3], row)
    *earlier, last = first_scopes.values()
    conn.executemany(
        "INSERT INTO reservation_handoffs VALUES (?, ?, ?, ?)",
        [(seq, last[1], row[1], mode) for row in earlier],
    )
    if mode == "enforce":
        conn.execute(
            f"""UPDATE attempts SET status='parked', parked_at=?
                WHERE work_item_id=? AND status IN {_LIVE}""",
            (_timestamp(_now()), last[3]),
        )


def _reserve_paths(conn, attempt_id, paths, mode):
    item = _item(conn, attempt_id)
    held = {row[2]: row[0] for row in _paths(conn) if row[3] == item}
    result = {}
    for path in sorted({normalize_path(raw) for raw in paths}):
        previous = [seq for scope, seq in held.items() if _covers(scope, path)]
        if previous:
            result[path] = min(previous)
            continue
        seq = conn.execute(
            "INSERT INTO reservations (attempt_id, kind, scope) VALUES (?, 'path', ?)",
            (attempt_id, path),
        ).lastrowid
        held[path] = result[path] = seq
        _record_handoffs(conn, seq, mode)
    return result


def reserve(conn, attempt_id, paths, *, mode=None):
    """Accept new scopes in ledger order, preserving the order of held scopes."""
    with _write_transaction(conn):
        return _reserve_paths(conn, attempt_id, paths, mode or coordination_config.get("reservations.mode"))


def _reserve_target(conn, attempt_id, key):
    if not key or not key.strip():
        raise ValueError("A target reservation needs a key")
    cursor = conn.execute(
        "INSERT OR IGNORE INTO reservations (attempt_id, kind, scope) VALUES (?, 'target', ?)",
        (attempt_id, key),
    )
    return cursor.lastrowid if cursor.rowcount else None


def reserve_target(conn, attempt_id, key):
    """Reserve a target exclusively, independent of path overlap mode."""
    with _write_transaction(conn):
        return _reserve_target(conn, attempt_id, key)


def _release_paths(conn, attempt_id, disposition, *, work_item=False):
    conn.execute(
        """UPDATE reservations SET disposition=? WHERE disposition IS NULL AND kind='path'
           AND attempt_id IN (SELECT attempt_id FROM attempts WHERE attempt_id=?
                OR (? AND work_item_id=(SELECT work_item_id FROM attempts WHERE attempt_id=?)))""",
        (disposition, attempt_id, work_item, attempt_id),
    )


def release_reservations(conn, attempt_id, disposition):
    """Record a caller-verified disposition without bypassing unresolved effects."""
    if disposition not in ("verified_merge", "verified_withdrawal"):
        raise ValueError("Invalid verified disposition")
    with _write_transaction(conn):
        item = _item(conn, attempt_id)
        attempts = conn.execute("SELECT attempt_id FROM attempts WHERE work_item_id=?", (item,))
        if any(_pending_effects(conn, holder) for (holder,) in attempts):
            return False
        conn.execute(
            """UPDATE reservations SET disposition=? WHERE disposition IS NULL
               AND attempt_id IN (SELECT attempt_id FROM attempts WHERE work_item_id=?)""",
            (disposition, item),
        )
        return True


def check_write_paths(conn, attempt_id, paths, mode=None, *, accept_expansion=True):
    """Record path evidence. Only enforcement mode blocks on path conflicts."""
    mode = mode or coordination_config.get("reservations.mode")
    with _write_transaction(conn):
        expansion = compare_pr_paths(conn, attempt_id, paths)
        if accept_expansion:
            _reserve_paths(conn, attempt_id, expansion, mode)
        conflicts = overlaps(conn, attempt_id)
        if expansion and not accept_expansion:
            item = _item(conn, attempt_id)
            repository = conn.execute("SELECT repository FROM work_items WHERE work_item_id=?", (item,)).fetchone()[0]
            rows = _paths(conn)
            next_seq = rows[-1][0] + 1 if rows else 1
            for path in expansion:
                conflicts.extend(_precedence((next_seq, attempt_id, path, item, repository), rows))
        if expansion or conflicts:
            conn.execute(
                "INSERT INTO reservation_findings (attempt_id, mode, details) VALUES (?, ?, ?)",
                (attempt_id, mode, json.dumps({"expansion": expansion, "overlaps": conflicts})),
            )
        return {"allowed": mode != "enforce" or not conflicts,
                "expansion": expansion, "overlaps": conflicts, "mode": mode}


def record_launch_intent(conn, attempt_id, token, request_key, *, branch=None):
    """Persist the exact launch identity before a dispatcher spawns a worker."""
    with _write_transaction(conn):
        return token_valid(conn, token) and conn.execute(
            """UPDATE attempts SET status='launching', branch=COALESCE(branch, ?)
               WHERE attempt_id=? AND token=? AND request_key=? AND status='active'""",
            (branch, attempt_id, token, request_key),
        ).rowcount == 1


def start_worker(conn, attempt_id, token, request_key):
    """Consume the launch intent exactly once across all worker processes."""
    with _write_transaction(conn):
        return token_valid(conn, token) and conn.execute(
            """UPDATE attempts SET status='running'
               WHERE attempt_id=? AND token=? AND request_key=? AND status='launching'""",
            (attempt_id, token, request_key),
        ).rowcount == 1


def check_protected_write(conn, attempt_id, token):
    return bool(attempt_id) and _current_token(conn, token, attempt_id=attempt_id, running=True)


def claim_publication(conn, build_attempt_id):
    """Fence the daemon publisher separately from the worker that has exited."""
    with _write_transaction(conn):
        incarnation = current_incarnation(conn)
        build = conn.execute(
            """SELECT work_item_id, owner_session, branch FROM attempts b
               WHERE attempt_id=? AND incarnation=? AND purpose='build' AND status='completed'
                 AND NOT EXISTS (SELECT 1 FROM attempts newer WHERE newer.work_item_id=b.work_item_id
                     AND newer.purpose='build' AND newer.seq>b.seq)""",
            (build_attempt_id, incarnation),
        ).fetchone()
        if not build or _metadata(conn, "restore_pending"):
            return None
        item, owner, branch = build
        prior = conn.execute(
            f"""SELECT 1 FROM attempts WHERE work_item_id=? AND purpose='publish'
                AND status IN {_HELD}""",
            (item,),
        ).fetchone()
        if prior:
            return None
        seq = _next_sequence(conn)
        attempt_id = f"lease-{uuid4().hex}"
        token = f"{incarnation}:{seq}:{uuid4().hex}"
        now = _now()
        expiry = now + timedelta(seconds=coordination_config.get("lease_seconds"))
        conn.execute(
            """INSERT INTO attempts
               (attempt_id, work_item_id, purpose, incarnation, seq, token,
                owner_session, request_key, status, branch, heartbeat_at, expires_at)
               VALUES (?, ?, 'publish', ?, ?, ?, ?, ?, 'running', ?, ?, ?)""",
            (attempt_id, item, incarnation, seq, token, owner, attempt_id, branch,
             _timestamp(now), _timestamp(expiry)),
        )
        return attempt_id, token


def renew(conn, attempt_id, token):
    with _write_transaction(conn):
        now = _now()
        heartbeat = _timestamp(now)
        expiry = _timestamp(now + timedelta(seconds=coordination_config.get("lease_seconds")))
        if not token_valid(conn, token) or conn.execute(
            f"""UPDATE attempts SET heartbeat_at=?, expires_at=?
                WHERE attempt_id=? AND token=? AND status IN {_LIVE}""",
            (heartbeat, expiry, attempt_id, token),
        ).rowcount != 1:
            return False
        conn.execute(
            "UPDATE task_leases SET heartbeat_at=?, expires_at=? WHERE lease_id=? AND status='active'",
            (heartbeat, expiry, attempt_id),
        )
        return True


def complete(conn, attempt_id, token):
    """Settle a running worker, holding uncertain effects for reconciliation."""
    with _write_transaction(conn):
        if not check_protected_write(conn, attempt_id, token):
            return False
        if _pending_effects(conn, attempt_id):
            _park(conn, attempt_id, _now())
        else:
            _retire(conn, attempt_id, "completed")
        return True


def record_effect(conn, attempt_id, token, effect_key):
    """Reserve an effect under the current token before sending it."""
    with _write_transaction(conn):
        return check_protected_write(conn, attempt_id, token) and conn.execute(
            "INSERT OR IGNORE INTO attempt_effects (attempt_id, effect_key) VALUES (?, ?)",
            (attempt_id, effect_key),
        ).rowcount == 1


def reconcile_effect(conn, attempt_id, effect_key):
    """Record TPM's verified disposition of an effect."""
    with _write_transaction(conn):
        return conn.execute(
            """UPDATE attempt_effects SET reconciled_at=?
               WHERE attempt_id=? AND effect_key=? AND reconciled_at IS NULL
                 AND NOT EXISTS (SELECT 1 FROM managed_effects WHERE effect_id=effect_key)""",
            (_timestamp(_now()), attempt_id, effect_key),
        ).rowcount == 1


def _park(conn, attempt_id, now):
    conn.execute(
        "UPDATE attempts SET status='parked', parked_at=? WHERE attempt_id=?",
        (_timestamp(now), attempt_id),
    )


def park(conn, attempt_id, token, *, now=None):
    with _write_transaction(conn):
        if not check_protected_write(conn, attempt_id, token):
            return False
        _park(conn, attempt_id, now or _now())
        return True


def yield_attempt(conn, attempt_id, token):
    """Fence first and hold ownership until TPM reconciles prior effects."""
    with _write_transaction(conn):
        row = conn.execute(
            """SELECT status FROM attempts JOIN coordinator_meta
               ON key='incarnation' AND value=incarnation WHERE attempt_id=? AND token=?""",
            (attempt_id, token),
        ).fetchone()
        if not row or (row[0] not in ("parked", "yielding") and not token_valid(conn, token)):
            return False
        conn.execute("UPDATE attempts SET status='yielding' WHERE attempt_id=?", (attempt_id,))
        if _pending_effects(conn, attempt_id):
            return False
        _retire(conn, attempt_id, "yielded")
        conn.execute(
            "UPDATE reservations SET disposition='yielded' WHERE attempt_id=? AND disposition IS NULL",
            (attempt_id,),
        )
        return True


def takeover(conn, attempt_id, new_session, *, now=None):
    """Apply TPM's authorized transfer, preserving the branch and scope order."""
    now = now or _now()
    with _write_transaction(conn):
        if _metadata(conn, "restore_pending"):
            return None
        row = conn.execute(
            f"""SELECT work_item_id, purpose, branch, COALESCE(scope_order, seq), harness
                FROM attempts WHERE attempt_id=? AND status IN {_HELD}""",
            (attempt_id,),
        ).fetchone()
        if not row:
            return None
        item, purpose, branch, scope_order, harness = row
        conn.execute(
            """UPDATE attempts SET status='revoking', reconcile_at=COALESCE(reconcile_at, ?)
               WHERE attempt_id=?""",
            (_timestamp(now), attempt_id),
        )
        if _pending_effects(conn, attempt_id):
            return None
        _retire(conn, attempt_id, "revoked")
        incarnation = current_incarnation(conn)
        seq = _next_sequence(conn)
        replacement = f"lease-{uuid4().hex}"
        request_key = uuid4().hex
        token = f"{incarnation}:{seq}:{uuid4().hex}"
        expiry = now + timedelta(seconds=coordination_config.get("lease_seconds"))
        conn.execute(
            """INSERT INTO attempts (attempt_id, work_item_id, purpose, incarnation, seq, token,
                   owner_session, request_key, status, branch, harness, heartbeat_at, expires_at, scope_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)""",
            (replacement, item, purpose, incarnation, seq, token, new_session, request_key,
             branch, harness, _timestamp(now), _timestamp(expiry), scope_order),
        )
        review = review_assignment(conn, attempt_id)
        if review:
            _set_metadata(conn, f"review:{replacement}", review)
        conn.execute(
            "UPDATE reservations SET attempt_id=? WHERE attempt_id=? AND disposition IS NULL",
            (replacement, attempt_id),
        )
        return dict(attempt_id=replacement, token=token, request_key=request_key,
                    seq=seq, branch=branch, scope_order=scope_order)


def recover(conn, now=None):
    """Abandon expired launch intents whose workers never consumed the CAS."""
    with _write_transaction(conn):
        for (attempt_id,) in conn.execute(
            "SELECT attempt_id FROM attempts WHERE status='launching' AND expires_at<=?",
            (_timestamp(now or _now()),),
        ).fetchall():
            _retire(conn, attempt_id, "abandoned")


def reconcile_uncertain(conn):
    """Reopen admission only after all prior-incarnation effects are resolved."""
    with _write_transaction(conn):
        incarnation = current_incarnation(conn)
        if conn.execute(
            """SELECT 1 FROM attempt_effects e JOIN attempts a USING (attempt_id)
               WHERE a.incarnation<>? AND e.reconciled_at IS NULL LIMIT 1""",
            (incarnation,),
        ).fetchone():
            return False
        for (attempt_id,) in conn.execute(
            f"SELECT attempt_id FROM attempts WHERE incarnation<>? AND status IN {_HELD}",
            (incarnation,),
        ).fetchall():
            _retire(conn, attempt_id, "abandoned")
        _set_metadata(conn, "restore_pending", False)
        return True


def enforce_deadlines(conn, now=None):
    """Alert the pilot owner once per breached deadline, retaining ownership."""
    from synlynk.sentinel import _write_sentinel_alert

    now = now or _now()
    owner = coordination_config.get("alert_owner")
    with _write_transaction(conn):
        for prefix, timestamp, condition in (
            ("park", "parked_at", "1"),
            ("reconcile", "reconcile_at", """EXISTS (
                SELECT 1 FROM attempt_effects e
                WHERE e.attempt_id=attempts.attempt_id AND e.reconciled_at IS NULL)"""),
        ):
            hours = coordination_config.get(f"{prefix}_deadline_hours")
            cutoff = _timestamp(now - timedelta(hours=hours))
            for (attempt_id,) in conn.execute(
                f"""SELECT attempt_id FROM attempts WHERE status IN {_HELD}
                    AND {timestamp}<=? AND {prefix}_alerted=0 AND {condition}""",
                (cutoff,),
            ).fetchall():
                _write_sentinel_alert("WARNING", f"COORDINATION_{prefix.upper()}_DEADLINE",
                                      f"{owner}: attempt {attempt_id} exceeded its {hours}h {prefix} deadline")
                conn.execute(
                    f"UPDATE attempts SET {prefix}_alerted=1 WHERE attempt_id=?", (attempt_id,),
                )
