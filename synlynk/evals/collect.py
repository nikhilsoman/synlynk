"""Idempotent story-trajectory and change-annotation collector (Phase 1 Task 2)."""

from __future__ import annotations

import inspect
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from synlynk.eval_trace import EVAL_INITIATORS, EVAL_INITIATOR_PREFIXES, EVAL_STAGES
from synlynk.evals.schema import EVAL_CHANGE_KINDS, ensure_eval_schema, write_guard

GITHUB_COLLECT_LIMIT: int = 100

_RE_REVERTS_PR = re.compile(r"\breverts?\s+#(\d+)\b", re.IGNORECASE)
_RE_FIXES_PR = re.compile(r"\bfixes?\s+#(\d+)\b", re.IGNORECASE)
_RE_PR_REF = re.compile(r"\(#(\d+)\)")


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
            (table,),
        ).fetchone()
        is not None
    )


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def normalize_ts(ts: str | None) -> str | None:
    """Normalize SQLite / ISO timestamps to canonical UTC ``YYYY-MM-DDTHH:MM:SSZ``."""
    if ts is None:
        return None
    raw = str(ts).strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def derive_initiator(
    dispatch_context: str | None,
    *,
    role: str | None = None,
    harness: str | None = None,
) -> str:
    """Map ``daemon_jobs.dispatch_context`` (+ role/harness) to spec §4.1 initiator."""
    ctx = (dispatch_context or "").strip().lower()
    if not ctx:
        return "unknown"
    if ctx.startswith("sweep:") and len(ctx) > len("sweep:"):
        return ctx
    if ctx == "sweep":
        clean_role = (role or "").strip().lower()
        return f"sweep:{clean_role}" if clean_role else "daemon"
    if ctx in {"headless", "daemon", "dispatch"}:
        return "daemon"
    if ctx.startswith("interactive:") and len(ctx) > len("interactive:"):
        return ctx
    if ctx in {"home", "interactive"}:
        clean_harness = (harness or "").strip().lower()
        return f"interactive:{clean_harness}" if clean_harness else "human"
    if ctx == "human":
        return "human"
    return "unknown"


def _valid_initiator(value: str | None) -> str:
    if not value:
        return "unknown"
    if value in EVAL_INITIATORS:
        return value
    for prefix in EVAL_INITIATOR_PREFIXES:
        if value.startswith(prefix) and len(value) > len(prefix):
            return value
    return "unknown"


def _insert_stage_event(
    conn: sqlite3.Connection,
    *,
    story_id: str,
    stage: str,
    ts: str,
    source: str,
    pr_number: int | None = None,
    job_id: str | None = None,
    initiator: str = "unknown",
    attrs: dict[str, Any] | None = None,
) -> int:
    if stage not in EVAL_STAGES:
        raise ValueError(f"invalid eval stage: {stage!r}")
    norm_ts = normalize_ts(ts)
    if not norm_ts:
        return 0
    attrs_json = json.dumps(attrs, sort_keys=True) if attrs is not None else None
    cursor = conn.execute(
        """INSERT OR IGNORE INTO eval_stage_event (
            story_id, pr_number, job_id, stage, ts, source, initiator, attrs_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            story_id,
            pr_number,
            job_id,
            stage,
            norm_ts,
            source,
            _valid_initiator(initiator),
            attrs_json,
        ),
    )
    return 1 if cursor.rowcount == 1 else 0


def _collect_stories(conn: sqlite3.Connection) -> int:
    cols = _table_columns(conn, "stories")
    if not {"story_id", "created_at"} <= cols:
        return 0
    inserted = 0
    rows = conn.execute(
        "SELECT story_id, created_at FROM stories WHERE created_at IS NOT NULL"
    ).fetchall()
    for story_id, created_at in rows:
        if not story_id:
            continue
        inserted += _insert_stage_event(
            conn,
            story_id=story_id,
            stage="story_created",
            ts=created_at,
            source="stories",
            initiator="unknown",
        )
    return inserted


def _latest_terminal_decisions(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    cols = _table_columns(conn, "job_terminal_decision")
    if not {"job_id", "status", "verification_state", "revision"} <= cols:
        return {}
    effect_col = "effect_state" if "effect_state" in cols else "'unknown' AS effect_state"
    rows = conn.execute(
        f"""SELECT d.job_id, d.status, d.verification_state, d.{effect_col if effect_col == 'effect_state' else "effect_state"}
            FROM (
                SELECT job_id, status, verification_state,
                       {"effect_state" if "effect_state" in cols else "'unknown' AS effect_state"},
                       revision,
                       ROW_NUMBER() OVER (PARTITION BY job_id ORDER BY revision DESC) AS rn
                FROM job_terminal_decision
            ) d
            WHERE d.rn = 1"""
    ).fetchall()
    return {
        job_id: {
            "status": status,
            "verification_state": verification_state,
            "effect_state": effect_state,
        }
        for job_id, status, verification_state, effect_state in rows
    }


def _job_pr_lookup(conn: sqlite3.Connection) -> dict[str, int]:
    prs: dict[str, int] = {}
    ce_cols = _table_columns(conn, "cost_entries_effective")
    if {"job_id", "pr_number"} <= ce_cols:
        for job_id, pr_number in conn.execute(
            "SELECT job_id, pr_number FROM cost_entries_effective "
            "WHERE job_id IS NOT NULL AND pr_number IS NOT NULL"
        ):
            prs[job_id] = int(pr_number)
    ra_cols = _table_columns(conn, "review_attempts")
    if {"job_id", "pr_number"} <= ra_cols:
        for job_id, pr_number in conn.execute(
            "SELECT job_id, pr_number FROM review_attempts WHERE job_id IS NOT NULL AND pr_number IS NOT NULL"
        ):
            prs.setdefault(job_id, int(pr_number))
    return prs


def _collect_daemon_jobs(conn: sqlite3.Connection) -> int:
    cols = _table_columns(conn, "daemon_jobs")
    if not {"job_id", "enqueued_at"} <= cols:
        return 0
    decisions = _latest_terminal_decisions(conn)
    job_prs = _job_pr_lookup(conn)
    select_parts = [
        "job_id",
        "story_id" if "story_id" in cols else "NULL AS story_id",
        "role" if "role" in cols else "NULL AS role",
        "actual_harness" if "actual_harness" in cols else "NULL AS actual_harness",
        "harness" if "harness" in cols else "NULL AS harness",
        "agent" if "agent" in cols else "NULL AS agent",
        "status" if "status" in cols else "NULL AS status",
        "enqueued_at",
        "started_at" if "started_at" in cols else "NULL AS started_at",
        "completed_at" if "completed_at" in cols else "NULL AS completed_at",
        "dispatch_context" if "dispatch_context" in cols else "NULL AS dispatch_context",
    ]
    rows = conn.execute(f"SELECT {', '.join(select_parts)} FROM daemon_jobs").fetchall()
    inserted = 0
    for (
        job_id,
        story_id,
        role,
        actual_harness,
        harness,
        agent,
        status,
        enqueued_at,
        started_at,
        completed_at,
        dispatch_context,
    ) in rows:
        sid = story_id or f"job:{job_id}"
        eff_harness = actual_harness or harness or agent
        initiator = derive_initiator(dispatch_context, role=role, harness=eff_harness)
        pr_number = job_prs.get(job_id)
        base_attrs: dict[str, Any] = {}
        if role:
            base_attrs["role"] = role
        if eff_harness:
            base_attrs["harness"] = eff_harness

        if enqueued_at:
            inserted += _insert_stage_event(
                conn,
                story_id=sid,
                stage="dispatched",
                ts=enqueued_at,
                source="daemon_jobs",
                pr_number=pr_number,
                job_id=job_id,
                initiator=initiator,
                attrs=base_attrs or None,
            )
        if started_at:
            inserted += _insert_stage_event(
                conn,
                story_id=sid,
                stage="job_started",
                ts=started_at,
                source="daemon_jobs",
                pr_number=pr_number,
                job_id=job_id,
                initiator=initiator,
                attrs=base_attrs or None,
            )
        if completed_at:
            term_attrs = dict(base_attrs)
            decision = decisions.get(job_id)
            if decision:
                term_attrs.update(decision)
            elif status:
                term_attrs["status"] = status
            inserted += _insert_stage_event(
                conn,
                story_id=sid,
                stage="job_terminal",
                ts=completed_at,
                source="daemon_jobs",
                pr_number=pr_number,
                job_id=job_id,
                initiator=initiator,
                attrs=term_attrs or None,
            )
    return inserted


def _story_by_job_or_pr(
    conn: sqlite3.Connection,
) -> tuple[dict[str, str], dict[int, str], dict[str, str]]:
    job_story: dict[str, str] = {}
    pr_story: dict[int, str] = {}
    job_initiator: dict[str, str] = {}

    dj_cols = _table_columns(conn, "daemon_jobs")
    if {"job_id", "story_id"} <= dj_cols:
        ctx_col = "dispatch_context" if "dispatch_context" in dj_cols else "NULL"
        role_col = "role" if "role" in dj_cols else "NULL"
        harness_col = "COALESCE(actual_harness, harness, agent)" if {"actual_harness", "harness", "agent"} <= dj_cols else "NULL"
        for job_id, story_id, ctx, role, harness in conn.execute(
            f"SELECT job_id, story_id, {ctx_col}, {role_col}, {harness_col} FROM daemon_jobs"
        ):
            if story_id:
                job_story[job_id] = story_id
            job_initiator[job_id] = derive_initiator(ctx, role=role, harness=harness)

    for table in ("cost_entries", "capability_ratings"):
        cols = _table_columns(conn, table)
        if {"pr_number", "story_id"} <= cols:
            for pr_number, story_id in conn.execute(
                f"SELECT pr_number, story_id FROM {table} WHERE pr_number IS NOT NULL AND story_id IS NOT NULL"
            ):
                pr_story.setdefault(int(pr_number), story_id)
    return job_story, pr_story, job_initiator


def _collect_review_attempts(conn: sqlite3.Connection) -> int:
    cols = _table_columns(conn, "review_attempts")
    if not {"pr_number", "job_id", "harness", "status", "started_at"} <= cols:
        return 0
    job_story, pr_story, job_initiator = _story_by_job_or_pr(conn)
    completed_col = "completed_at" if "completed_at" in cols else "NULL AS completed_at"
    head_col = "head_oid" if "head_oid" in cols else "NULL AS head_oid"
    rows = conn.execute(
        f"SELECT pr_number, {head_col}, job_id, harness, status, started_at, {completed_col} "
        "FROM review_attempts"
    ).fetchall()
    inserted = 0
    for pr_number, head_oid, job_id, harness, status, started_at, completed_at in rows:
        sid = job_story.get(job_id) or pr_story.get(int(pr_number)) or f"pr:{int(pr_number)}"
        initiator = job_initiator.get(job_id, "daemon")
        attrs = {
            "pr_number": int(pr_number),
            "harness": harness,
            "status": status,
        }
        if head_oid:
            attrs["head_oid"] = head_oid
        if started_at:
            inserted += _insert_stage_event(
                conn,
                story_id=sid,
                stage="review_requested",
                ts=started_at,
                source="review_attempts",
                pr_number=int(pr_number),
                job_id=job_id,
                initiator=initiator,
                attrs=attrs,
            )
        if status == "posted" and completed_at:
            inserted += _insert_stage_event(
                conn,
                story_id=sid,
                stage="review_posted",
                ts=completed_at,
                source="review_attempts",
                pr_number=int(pr_number),
                job_id=job_id,
                initiator=initiator,
                attrs=attrs,
            )
    return inserted


def _collect_flow_control_events(conn: sqlite3.Connection) -> int:
    cols = _table_columns(conn, "flow_control_events")
    if not {"ts", "item", "kind", "detail"} <= cols:
        return 0
    job_story, pr_story, _ = _story_by_job_or_pr(conn)
    rows = conn.execute(
        "SELECT id, ts, item, kind, detail FROM flow_control_events"
    ).fetchall()
    inserted = 0
    for row_id, ts, item, kind, detail_raw in rows:
        kind_s = (kind or "").strip().lower()
        item_s = (item or "").strip().lower()
        if not (
            kind_s in {"update_branch", "branch_updated", "behind_update", "pr_update_branch"}
            or item_s == "update_branch"
            or "update_branch" in kind_s
        ):
            continue
        detail: dict[str, Any] = {}
        if detail_raw:
            try:
                parsed = json.loads(detail_raw)
                if isinstance(parsed, dict):
                    detail = parsed
            except json.JSONDecodeError:
                detail = {"raw": str(detail_raw)}
        pr_number = detail.get("pr_number")
        pr_int = int(pr_number) if pr_number is not None else None
        job_id = detail.get("job_id")
        sid = (
            detail.get("story_id")
            or (job_story.get(job_id) if job_id else None)
            or (pr_story.get(pr_int) if pr_int is not None else None)
            or (f"pr:{pr_int}" if pr_int is not None else f"flow:{row_id}")
        )
        initiator = _valid_initiator(detail.get("initiator"))
        inserted += _insert_stage_event(
            conn,
            story_id=str(sid),
            stage="update_branch",
            ts=ts,
            source="flow_control_events",
            pr_number=pr_int,
            job_id=job_id,
            initiator=initiator,
            attrs=detail or None,
        )
    return inserted


def _candidate_uncached_prs(conn: sqlite3.Connection) -> list[int]:
    known: set[int] = set()
    for table in ("review_attempts", "policy_gate_events", "cost_entries", "eval_stage_event"):
        cols = _table_columns(conn, table)
        if "pr_number" in cols:
            for (pr_num,) in conn.execute(
                f"SELECT DISTINCT pr_number FROM {table} WHERE pr_number IS NOT NULL"
            ):
                known.add(int(pr_num))
    merged = {
        int(row[0])
        for row in conn.execute(
            "SELECT DISTINCT pr_number FROM eval_stage_event "
            "WHERE stage = 'merged' AND pr_number IS NOT NULL"
        )
    }
    return sorted(known - merged)[:GITHUB_COLLECT_LIMIT]


def _invoke_reader(reader: Callable[..., Any], *args: Any) -> Any:
    sig = inspect.signature(reader)
    positional = [
        p
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(
        p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()
    )
    if args and (positional or has_varargs):
        return reader(*args)
    return reader()


def _collect_github(
    conn: sqlite3.Connection,
    github_reader: Callable[..., Iterable[dict[str, Any]]] | None,
) -> int:
    if github_reader is None:
        return 0
    uncached = _candidate_uncached_prs(conn)
    sig = inspect.signature(github_reader)
    takes_arg = any(
        p.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.VAR_POSITIONAL,
        )
        for p in sig.parameters.values()
    )
    if takes_arg and not uncached:
        return 0

    records = _invoke_reader(github_reader, uncached) or []
    _, pr_story, _ = _story_by_job_or_pr(conn)
    inserted = 0
    for rec in records:
        if not isinstance(rec, dict):
            continue
        pr_raw = rec.get("pr_number")
        pr_int = int(pr_raw) if pr_raw is not None else None
        sid = rec.get("story_id") or (pr_story.get(pr_int) if pr_int is not None else None)
        if not sid:
            if pr_int is None:
                continue
            sid = f"pr:{pr_int}"
        initiator = _valid_initiator(rec.get("initiator"))

        if "stage" in rec and "ts" in rec:
            inserted += _insert_stage_event(
                conn,
                story_id=str(sid),
                stage=str(rec["stage"]),
                ts=str(rec["ts"]),
                source="github",
                pr_number=pr_int,
                job_id=rec.get("job_id"),
                initiator=initiator,
                attrs=rec.get("attrs"),
            )
            continue

        opened = rec.get("opened_at") or rec.get("created_at")
        if opened:
            inserted += _insert_stage_event(
                conn,
                story_id=str(sid),
                stage="pr_opened",
                ts=str(opened),
                source="github",
                pr_number=pr_int,
                initiator=initiator,
            )
        changes_req = rec.get("changes_requested_at") or []
        if isinstance(changes_req, str):
            changes_req = [changes_req]
        for cr_ts in changes_req:
            if cr_ts:
                inserted += _insert_stage_event(
                    conn,
                    story_id=str(sid),
                    stage="changes_requested",
                    ts=str(cr_ts),
                    source="github",
                    pr_number=pr_int,
                    initiator=initiator,
                )
        ci_green = rec.get("ci_green_at")
        if ci_green:
            inserted += _insert_stage_event(
                conn,
                story_id=str(sid),
                stage="ci_green",
                ts=str(ci_green),
                source="github",
                pr_number=pr_int,
                initiator=initiator,
            )
        merged = rec.get("merged_at")
        if merged:
            inserted += _insert_stage_event(
                conn,
                story_id=str(sid),
                stage="merged",
                ts=str(merged),
                source="github",
                pr_number=pr_int,
                initiator=initiator,
            )
    return inserted


def parse_change_annotations(subject: str) -> dict[str, int]:
    """Parse ``Reverts #N``, ``Fixes #N``, and PR number ``(#N)`` from commit text."""
    parsed: dict[str, int] = {}
    rev = _RE_REVERTS_PR.search(subject or "")
    if rev:
        parsed["reverts_pr"] = int(rev.group(1))
    fix = _RE_FIXES_PR.search(subject or "")
    if fix:
        parsed["fixes_pr"] = int(fix.group(1))
    pr = _RE_PR_REF.search(subject or "")
    if pr:
        parsed["pr_number"] = int(pr.group(1))
    return parsed


def _classify_git_change_kind(entry: dict[str, Any]) -> str:
    explicit = entry.get("kind")
    if explicit in EVAL_CHANGE_KINDS:
        return str(explicit)
    files = [str(f) for f in (entry.get("files") or ())]
    if any(f.endswith("policy.json") or "/policy.json" in f for f in files):
        return "policy_changed"
    subject = str(entry.get("subject") or entry.get("message") or "")
    if subject.lower().startswith("release:") or "version bump" in subject.lower():
        return "version_bumped"
    return "pr_merged"


def _collect_git_log(
    conn: sqlite3.Connection,
    git_log_reader: Callable[[], Iterable[dict[str, Any]]] | None,
) -> int:
    if git_log_reader is None:
        return 0
    entries = git_log_reader() or []
    inserted = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ts = normalize_ts(entry.get("ts") or entry.get("committed_at"))
        if not ts:
            continue
        subject = str(entry.get("subject") or entry.get("message") or "")
        ref = entry.get("ref") or entry.get("sha")
        kind = _classify_git_change_kind(entry)
        attrs: dict[str, Any] = dict(entry.get("attrs") or {})
        if subject:
            attrs.setdefault("subject", subject)
        attrs.update(parse_change_annotations(subject))
        if entry.get("files"):
            attrs["files"] = list(entry["files"])
        dedupe_key = str(entry.get("dedupe_key") or f"git:{ref or ts}:{kind}")
        row_id = f"chg-{uuid.uuid5(uuid.NAMESPACE_OID, dedupe_key).hex[:12]}"
        cursor = conn.execute(
            """INSERT OR IGNORE INTO eval_change_event (
                id, ts, kind, ref, attrs_json, dedupe_key
            ) VALUES (?, ?, ?, ?, ?, ?)""",
            (row_id, ts, kind, str(ref) if ref is not None else None, json.dumps(attrs, sort_keys=True), dedupe_key),
        )
        if cursor.rowcount == 1:
            inserted += 1
    return inserted


def collect_trace(
    conn: sqlite3.Connection,
    *,
    github_reader: Callable[..., Iterable[dict[str, Any]]] | None = None,
    git_log_reader: Callable[[], Iterable[dict[str, Any]]] | None = None,
    now: datetime | str | None = None,
) -> dict[str, int]:
    """Materialize operational rows into ``eval_stage_event`` / ``eval_change_event``.

    Both readers are injectable; defaults perform no network or subprocess I/O.
    Runs inside ``write_guard(conn)`` so operational tables stay read-only.
    """
    del now  # Reserved for bounded lookback windows; collection is full-source idempotent.
    ensure_eval_schema(conn)
    counts: dict[str, int] = {}
    with write_guard(conn):
        counts["stories"] = _collect_stories(conn)
        counts["daemon_jobs"] = _collect_daemon_jobs(conn)
        counts["review_attempts"] = _collect_review_attempts(conn)
        counts["flow_control_events"] = _collect_flow_control_events(conn)
        counts["github"] = _collect_github(conn, github_reader)
        counts["git_log"] = _collect_git_log(conn, git_log_reader)
        conn.commit()
    return counts
