"""Pure, read-only deterministic graders for Phase 1 continuous evals (Task 3)."""

from __future__ import annotations

import json
import sqlite3
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from synlynk.eval_trace import EVAL_STAGES
from synlynk.evals.thresholds import (
    CAPABILITY_MIN_MERGED_SAMPLES,
    GATE_FOLLOWUP_DAYS,
    GATE_MIN_MATURE_VERDICTS,
    METRIC_MAX_STALENESS_DAYS,
    METRIC_MIN_NON_NULL_RATE,
    METRIC_MIN_NON_ZERO_RATE,
    METRIC_MIN_ROWS,
    ROLE_CYCLE_GRANULARITY,
    ROLE_MIN_CYCLES,
)

STAGE_ORDER: tuple[str, ...] = EVAL_STAGES
_STAGE_INDEX: dict[str, int] = {stage: idx for idx, stage in enumerate(STAGE_ORDER)}

_PASSED_VERDICTS = frozenset(
    {
        "pass",
        "passed",
        "would_pass",
        "would-have-passed",
        "would-approve",
        "approve",
        "would-merge",
    }
)
_BLOCKED_VERDICTS = frozenset(
    {
        "warn",
        "block",
        "blocked",
        "fail",
        "failed",
        "would_block",
        "would-have-blocked",
        "would_warn",
        "would-request-changes",
        "request_changes",
        "would-not-merge",
    }
)
_SUCCESS_CLAIMED_STATUSES = frozenset(
    {"done", "completed", "completed_verified", "completed_without_changes", "ok", "success"}
)


@dataclass(frozen=True)
class GraderResult:
    grader: str
    n: int
    confidence: str
    ineligible: bool
    shortfall: str | None
    data: dict[str, Any]


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def resolve_now(now: datetime | str | None) -> datetime:
    if isinstance(now, datetime):
        return now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    if isinstance(now, str):
        parsed = parse_ts(now)
        if parsed is not None:
            return parsed
    return datetime.now(timezone.utc)


def parse_window_days(window: str | None) -> int | None:
    if window is None:
        return None
    raw = str(window).strip().lower()
    if raw.endswith("d") and raw[:-1].isdigit():
        return int(raw[:-1])
    raise ValueError(f"invalid window {window!r}; expected Nd (e.g. '7d', '28d')")


def resolve_bounds(
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[datetime | None, datetime]:
    end_dt = end if end is not None else resolve_now(now)
    if start is not None:
        return start, end_dt
    days = parse_window_days(window)
    if days is not None:
        return end_dt - timedelta(days=days), end_dt
    return None, end_dt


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


def _percentile_p90(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = 0.9 * (len(ordered) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    frac = pos - lo
    return float(ordered[lo] * (1.0 - frac) + ordered[hi] * frac)


def _summary_stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "median": None, "p90": None}
    return {
        "count": len(values),
        "median": float(statistics.median(values)),
        "p90": _percentile_p90(values),
    }


def _load_stage_events(
    conn: sqlite3.Connection,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    story_id: str | None = None,
) -> list[dict[str, Any]]:
    if not _table_exists(conn, "eval_stage_event"):
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if story_id is not None:
        clauses.append("story_id = ?")
        params.append(story_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""SELECT story_id, pr_number, job_id, stage, ts, source, initiator, attrs_json
            FROM eval_stage_event {where} ORDER BY ts ASC""",
        params,
    ).fetchall()
    events: list[dict[str, Any]] = []
    for sid, pr_num, job_id, stage, ts_raw, source, initiator, attrs_raw in rows:
        dt = parse_ts(ts_raw)
        if dt is None:
            continue
        if start is not None and dt < start:
            continue
        if end is not None and dt > end:
            continue
        attrs = {}
        if attrs_raw:
            try:
                attrs = json.loads(attrs_raw) or {}
            except json.JSONDecodeError:
                attrs = {}
        events.append(
            {
                "story_id": sid,
                "pr_number": pr_num,
                "job_id": job_id,
                "stage": stage,
                "ts": dt,
                "ts_str": ts_raw,
                "source": source,
                "initiator": initiator,
                "attrs": attrs,
            }
        )
    return events


def _group_by_story(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        grouped.setdefault(ev["story_id"], []).append(ev)
    return grouped


def _paired_escape_summary(
    conn: sqlite3.Connection,
    *,
    window: str | None,
    now: datetime | str | None,
) -> dict[str, Any]:
    if not _table_exists(conn, "policy_gate_events"):
        return {"escape_rate": None, "mature_passed": 0, "escapes": 0}
    gates = [
        row[0]
        for row in conn.execute("SELECT DISTINCT gate FROM policy_gate_events ORDER BY gate")
    ]
    if not gates:
        return {"escape_rate": None, "mature_passed": 0, "escapes": 0}
    escapes = 0
    mature_passed = 0
    for gate in gates:
        res = gate_quality(conn, gate, window=window, now=now)
        escapes += res.data["escape_numerator"]
        mature_passed += res.data["escape_denominator"]
    rate = (escapes / mature_passed) if mature_passed > 0 else None
    return {
        "escape_rate": rate,
        "mature_passed": mature_passed,
        "escapes": escapes,
    }


def dwell(
    conn: sqlite3.Connection,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    story_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> GraderResult:
    """Compute per-stage dwell (median/p90) and queue vs active split."""
    start_dt, end_dt = resolve_bounds(window=window, now=now, start=start, end=end)
    events = _load_stage_events(conn, start=start_dt, end=end_dt, story_id=story_id)
    by_story = _group_by_story(events)

    stage_durations: dict[str, list[float]] = {stage: [] for stage in STAGE_ORDER}
    queue_durations: list[float] = []
    active_durations: list[float] = []
    open_to_merge_durations: list[float] = []
    story_to_merge_durations: list[float] = []
    merged_count = 0

    for story_events in by_story.values():
        earliest: dict[str, datetime] = {}
        for ev in story_events:
            st = ev["stage"]
            if st not in earliest or ev["ts"] < earliest[st]:
                earliest[st] = ev["ts"]

        present = [(st, earliest[st]) for st in STAGE_ORDER if st in earliest]
        for idx in range(len(present) - 1):
            st_cur, t_cur = present[idx]
            _, t_next = present[idx + 1]
            stage_durations[st_cur].append(max(0.0, (t_next - t_cur).total_seconds()))

        if "dispatched" in earliest and "job_started" in earliest:
            queue_durations.append(
                max(0.0, (earliest["job_started"] - earliest["dispatched"]).total_seconds())
            )
        if "job_started" in earliest and "job_terminal" in earliest:
            active_durations.append(
                max(0.0, (earliest["job_terminal"] - earliest["job_started"]).total_seconds())
            )
        if "pr_opened" in earliest and "merged" in earliest:
            open_to_merge_durations.append(
                max(0.0, (earliest["merged"] - earliest["pr_opened"]).total_seconds())
            )
        if "story_created" in earliest and "merged" in earliest:
            story_to_merge_durations.append(
                max(0.0, (earliest["merged"] - earliest["story_created"]).total_seconds())
            )
        if "merged" in earliest:
            merged_count += 1

    n = len(by_story)
    merges_per_week = None
    if start_dt is not None:
        weeks = max((end_dt - start_dt).total_seconds() / (7 * 86400.0), 1e-9)
        merges_per_week = merged_count / weeks

    ineligible = n < CAPABILITY_MIN_MERGED_SAMPLES
    shortfall = (
        f"only {n} stories in window (requires >= {CAPABILITY_MIN_MERGED_SAMPLES})"
        if ineligible
        else None
    )
    if n == 0:
        confidence = "estimated"
    elif ineligible or not queue_durations or not active_durations:
        confidence = "partial"
    else:
        confidence = "measured"

    paired_escape = _paired_escape_summary(conn, window=window, now=end_dt)

    return GraderResult(
        grader="dwell",
        n=n,
        confidence=confidence,
        ineligible=ineligible,
        shortfall=shortfall,
        data={
            "stages": {st: _summary_stats(vals) for st, vals in stage_durations.items() if vals},
            "queue_seconds": _summary_stats(queue_durations),
            "active_seconds": _summary_stats(active_durations),
            "open_to_merge_seconds": _summary_stats(open_to_merge_durations),
            "story_to_merge_seconds": _summary_stats(story_to_merge_durations),
            "merged_count": merged_count,
            "merges_per_week": merges_per_week,
            "paired_escape_rate": paired_escape["escape_rate"],
            "paired_escape": paired_escape,
        },
    )


def loops(
    conn: sqlite3.Connection,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    story_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> GraderResult:
    """Count review-changes, update_branch, and dispatch-retry loops per story."""
    start_dt, end_dt = resolve_bounds(window=window, now=now, start=start, end=end)
    events = _load_stage_events(conn, start=start_dt, end=end_dt, story_id=story_id)
    by_story = _group_by_story(events)

    per_story: dict[str, dict[str, Any]] = {}
    total_cr = 0
    total_ub = 0
    total_retries = 0
    happy_count = 0
    stories_with_cr = 0
    stories_with_ub = 0
    stories_with_retries = 0

    for sid, evs in by_story.items():
        cr = sum(1 for e in evs if e["stage"] == "changes_requested")
        ub = sum(1 for e in evs if e["stage"] == "update_branch")
        dispatches = sum(1 for e in evs if e["stage"] == "dispatched")
        retries = max(0, dispatches - 1)
        happy = (cr == 0 and ub == 0 and retries == 0)
        if happy:
            happy_count += 1
        if cr > 0:
            stories_with_cr += 1
        if ub > 0:
            stories_with_ub += 1
        if retries > 0:
            stories_with_retries += 1
        total_cr += cr
        total_ub += ub
        total_retries += retries
        per_story[sid] = {
            "changes_requested": cr,
            "update_branch": ub,
            "retries": retries,
            "happy_path": happy,
        }

    n = len(by_story)
    ineligible = n < CAPABILITY_MIN_MERGED_SAMPLES
    shortfall = (
        f"only {n} stories in window (requires >= {CAPABILITY_MIN_MERGED_SAMPLES})"
        if ineligible
        else None
    )
    confidence = "estimated" if n == 0 else ("partial" if ineligible else "measured")

    return GraderResult(
        grader="loops",
        n=n,
        confidence=confidence,
        ineligible=ineligible,
        shortfall=shortfall,
        data={
            "happy_path_count": happy_count,
            "happy_path_share": (happy_count / n) if n > 0 else None,
            "total_changes_requested": total_cr,
            "total_update_branch": total_ub,
            "total_retries": total_retries,
            "stories_with_changes_requested": stories_with_cr,
            "stories_with_update_branch": stories_with_ub,
            "stories_with_retries": stories_with_retries,
            "per_story": per_story,
        },
    )


def autonomy(
    conn: sqlite3.Connection,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> GraderResult:
    """Measure autonomous transition fraction and unattended share over merged stories."""
    start_dt, end_dt = resolve_bounds(window=window, now=now, start=start, end=end)
    all_events = _load_stage_events(conn, end=end_dt)
    merged_stories: set[str] = set()
    for ev in all_events:
        if ev["stage"] == "merged":
            if start_dt is None or ev["ts"] >= start_dt:
                merged_stories.add(ev["story_id"])

    by_story = _group_by_story(
        [ev for ev in all_events if ev["story_id"] in merged_stories]
    )

    total_transitions = 0
    auto_transitions = 0
    human_transitions = 0
    unknown_transitions = 0
    unattended_count = 0

    for sid in merged_stories:
        evs = by_story.get(sid, [])
        story_human = 0
        for ev in evs:
            init = ev["initiator"]
            total_transitions += 1
            if init == "daemon" or init.startswith("sweep:"):
                auto_transitions += 1
            elif init == "human" or init.startswith("interactive:"):
                human_transitions += 1
                story_human += 1
            else:
                unknown_transitions += 1
        if story_human == 0:
            unattended_count += 1

    n = len(merged_stories)
    auto_fraction = (auto_transitions / total_transitions) if total_transitions > 0 else None
    unknown_share = (unknown_transitions / total_transitions) if total_transitions > 0 else None
    human_share = (human_transitions / total_transitions) if total_transitions > 0 else None
    unattended_share = (unattended_count / n) if n > 0 else None

    ineligible = n < CAPABILITY_MIN_MERGED_SAMPLES
    shortfall = (
        f"only {n} merged stories in window (requires >= {CAPABILITY_MIN_MERGED_SAMPLES})"
        if ineligible
        else None
    )
    if n == 0:
        confidence = "estimated"
    elif ineligible or (unknown_share is not None and unknown_share > 0.0):
        confidence = "partial"
    else:
        confidence = "measured"

    return GraderResult(
        grader="autonomy",
        n=n,
        confidence=confidence,
        ineligible=ineligible,
        shortfall=shortfall,
        data={
            "merged_stories": n,
            "total_transitions": total_transitions,
            "autonomous_transitions": auto_transitions,
            "human_interactive_transitions": human_transitions,
            "unknown_transitions": unknown_transitions,
            "autonomous_fraction": auto_fraction,
            "human_interactive_share": human_share,
            "unknown_share": unknown_share,
            "unattended_count": unattended_count,
            "unattended_share": unattended_share,
        },
    )


def _load_change_events(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    if not _table_exists(conn, "eval_change_event"):
        return []
    rows = conn.execute(
        "SELECT id, ts, kind, ref, attrs_json FROM eval_change_event ORDER BY ts ASC"
    ).fetchall()
    out: list[dict[str, Any]] = []
    for cid, ts_raw, kind, ref, attrs_raw in rows:
        dt = parse_ts(ts_raw)
        if dt is None:
            continue
        attrs: dict[str, Any] = {}
        if attrs_raw:
            try:
                attrs = json.loads(attrs_raw) or {}
            except json.JSONDecodeError:
                attrs = {}
        out.append({"id": cid, "ts": dt, "kind": kind, "ref": ref, "attrs": attrs})
    return out


def _overridden_prs(conn: sqlite3.Connection) -> set[int]:
    overridden: set[int] = set()
    if _table_exists(conn, "flow_control_events"):
        for kind, detail_raw in conn.execute(
            "SELECT kind, detail FROM flow_control_events"
        ):
            if "override" not in str(kind or "").lower():
                continue
            if not detail_raw:
                continue
            try:
                detail = json.loads(detail_raw)
                if isinstance(detail, dict) and detail.get("pr_number") is not None:
                    overridden.add(int(detail["pr_number"]))
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
    return overridden


def _merged_prs(conn: sqlite3.Connection, changes: list[dict[str, Any]]) -> dict[int, datetime]:
    merged: dict[int, datetime] = {}
    if _table_exists(conn, "eval_stage_event"):
        for pr_num, ts_raw in conn.execute(
            "SELECT pr_number, ts FROM eval_stage_event "
            "WHERE stage = 'merged' AND pr_number IS NOT NULL"
        ):
            dt = parse_ts(ts_raw)
            if dt is not None:
                merged.setdefault(int(pr_num), dt)
    for chg in changes:
        if chg["kind"] == "pr_merged":
            pr_num = chg["attrs"].get("pr_number")
            if pr_num is not None:
                merged.setdefault(int(pr_num), chg["ts"])
    return merged


def _load_gate_verdicts(
    conn: sqlite3.Connection,
    gate: str,
) -> list[dict[str, Any]]:
    verdicts: list[dict[str, Any]] = []
    if _table_exists(conn, "policy_gate_events"):
        rows = conn.execute(
            "SELECT id, pr_number, mode, verdict, detail, recorded_at "
            "FROM policy_gate_events WHERE gate = ? ORDER BY recorded_at ASC, id ASC",
            (gate,),
        ).fetchall()
        for row_id, pr_number, mode, verdict, detail, recorded_at in rows:
            dt = parse_ts(recorded_at)
            if dt is None:
                continue
            verdicts.append(
                {
                    "id": row_id,
                    "pr_number": int(pr_number) if pr_number is not None else None,
                    "mode": mode,
                    "verdict": str(verdict or "").strip().lower(),
                    "detail": detail or "",
                    "ts": dt,
                    "source": "policy_gate_events",
                }
            )
    if not verdicts and gate in {"muse_shadow", "muse_shadow_review"} and _table_exists(conn, "shadow_reviews"):
        cols = _table_columns(conn, "shadow_reviews")
        if {"pr_number", "muse_verdict", "created_at"} <= cols:
            resolved_col = "resolved_at" if "resolved_at" in cols else "NULL AS resolved_at"
            binding_col = "binding_verdict" if "binding_verdict" in cols else "NULL AS binding_verdict"
            fa_col = "false_approval" if "false_approval" in cols else "0 AS false_approval"
            rows = conn.execute(
                f"SELECT id, pr_number, muse_verdict, {binding_col}, {fa_col}, "
                f"COALESCE({resolved_col}, created_at) AS ts "
                "FROM shadow_reviews WHERE muse_verdict IS NOT NULL AND muse_verdict != 'NONE'"
            ).fetchall()
            for row_id, pr_number, muse_v, bind_v, fa, ts_raw in rows:
                dt = parse_ts(ts_raw)
                if dt is None:
                    continue
                verdicts.append(
                    {
                        "id": row_id,
                        "pr_number": int(pr_number),
                        "mode": "observe",
                        "verdict": str(muse_v).strip().lower(),
                        "detail": f"binding={bind_v or ''} false_approval={int(fa or 0)}",
                        "ts": dt,
                        "source": "shadow_reviews",
                        "false_approval": bool(fa),
                    }
                )
    return verdicts


def gate_quality(
    conn: sqlite3.Connection,
    gate: str,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> GraderResult:
    """Measure false-block and escape rates with strict 14-day follow-up maturity."""
    start_dt, end_dt = resolve_bounds(window=window, now=now, start=start, end=end)
    followup_delta = timedelta(days=GATE_FOLLOWUP_DAYS)
    all_verdicts = _load_gate_verdicts(conn, gate)
    verdicts = [
        v
        for v in all_verdicts
        if v["ts"] <= end_dt and (start_dt is None or v["ts"] >= start_dt)
    ]

    changes = _load_change_events(conn)
    overridden = _overridden_prs(conn)
    merged_prs = _merged_prs(conn, changes)

    defects_by_pr: dict[int, list[datetime]] = {}
    for chg in changes:
        attrs = chg["attrs"]
        for key in ("reverts_pr", "fixes_pr"):
            val = attrs.get(key)
            if val is not None:
                defects_by_pr.setdefault(int(val), []).append(chg["ts"])

    mature_decided: list[dict[str, Any]] = []
    immature_decided: list[dict[str, Any]] = []
    other_count = 0

    for v in verdicts:
        v_norm = v["verdict"]
        is_passed = v_norm in _PASSED_VERDICTS
        is_blocked = v_norm in _BLOCKED_VERDICTS or v_norm == "override"
        if not (is_passed or is_blocked):
            other_count += 1
            continue
        is_mature = (v["ts"] + followup_delta) <= end_dt
        entry = {**v, "is_passed": is_passed, "is_blocked": is_blocked}
        if is_mature:
            mature_decided.append(entry)
        else:
            immature_decided.append(entry)

    escape_num = 0
    escape_den = 0
    fb_num = 0
    fb_den = 0

    for v in mature_decided:
        pr = v["pr_number"]
        v_ts = v["ts"]
        window_end = v_ts + followup_delta
        defect_in_followup = False
        if pr is not None:
            defect_in_followup = any(
                v_ts <= d_ts <= window_end for d_ts in defects_by_pr.get(pr, ())
            )
        if v["is_passed"]:
            escape_den += 1
            if defect_in_followup or v.get("false_approval"):
                escape_num += 1
        elif v["is_blocked"]:
            fb_den += 1
            was_overridden = (
                v["verdict"] == "override"
                or "overrid" in v["detail"].lower()
                or (pr is not None and pr in overridden)
            )
            merged_clean = (
                pr is not None
                and pr in merged_prs
                and not defect_in_followup
            )
            if was_overridden or merged_clean:
                fb_num += 1

    # Clean-pass streak across mature decided verdicts (most recent backwards)
    clean_streak = 0
    for v in reversed(mature_decided):
        pr = v["pr_number"]
        v_ts = v["ts"]
        window_end = v_ts + followup_delta
        defect = (
            pr is not None
            and any(v_ts <= d_ts <= window_end for d_ts in defects_by_pr.get(pr, ()))
        )
        if v["is_passed"] and not defect and not v.get("false_approval"):
            clean_streak += 1
        else:
            break

    mature_count = len(mature_decided)
    immature_count = len(immature_decided)
    total_decided = mature_count + immature_count
    followup_coverage = (mature_count / total_decided) if total_decided > 0 else None
    verdict_span_days = (
        (mature_decided[-1]["ts"] - mature_decided[0]["ts"]).total_seconds() / 86400.0
        if mature_count >= 2
        else 0.0
    )

    escape_rate = (escape_num / escape_den) if escape_den > 0 else None
    false_block_rate = (fb_num / fb_den) if fb_den > 0 else None

    shortfalls: list[str] = []
    if mature_count < GATE_MIN_MATURE_VERDICTS:
        shortfalls.append(
            f"mature_verdicts: {mature_count} < {GATE_MIN_MATURE_VERDICTS}"
        )
    if escape_den == 0:
        shortfalls.append("escape_denominator: 0")
    if fb_den == 0:
        shortfalls.append("false_block_denominator: 0")

    ineligible = bool(shortfalls)
    confidence = (
        "estimated"
        if total_decided == 0
        else ("partial" if ineligible or immature_count > 0 else "measured")
    )

    return GraderResult(
        grader="gate_quality",
        n=mature_count,
        confidence=confidence,
        ineligible=ineligible,
        shortfall="; ".join(shortfalls) if shortfalls else None,
        data={
            "gate": gate,
            "mature_count": mature_count,
            "immature_count": immature_count,
            "other_verdict_count": other_count,
            "followup_coverage": followup_coverage,
            "verdict_span_days": verdict_span_days,
            "clean_pass_streak": clean_streak,
            "escape_numerator": escape_num,
            "escape_denominator": escape_den,
            "escape_rate": escape_rate,
            "false_block_numerator": fb_num,
            "false_block_denominator": fb_den,
            "false_block_rate": false_block_rate,
        },
    )


def _cost_by_job_and_story(
    conn: sqlite3.Connection,
) -> tuple[dict[str, float], dict[str, float]]:
    by_job: dict[str, float] = {}
    by_story: dict[str, float] = {}
    source = (
        "cost_entries_effective"
        if _table_exists(conn, "cost_entries_effective")
        else ("cost_entries" if _table_exists(conn, "cost_entries") else None)
    )
    if source is None:
        return by_job, by_story
    cols = _table_columns(conn, source)
    if "total_cost_usd" not in cols:
        return by_job, by_story
    where = (
        "WHERE COALESCE(estimate_basis, '') != 'superseded_by_transcript'"
        if source == "cost_entries" and "estimate_basis" in cols
        else ""
    )
    job_col = "job_id" if "job_id" in cols else "NULL"
    story_col = "story_id" if "story_id" in cols else "NULL"
    for job_id, story_id, cost in conn.execute(
        f"SELECT {job_col}, {story_col}, total_cost_usd FROM {source} {where}"
    ):
        if cost is None:
            continue
        val = float(cost)
        if job_id:
            by_job[job_id] = by_job.get(job_id, 0.0) + val
        elif story_id:
            by_story[story_id] = by_story.get(story_id, 0.0) + val
    return by_job, by_story


def role_yield(
    conn: sqlite3.Connection,
    role: str | None = None,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> GraderResult:
    """Evaluate role/sweep yield per UTC-day cycle without writing anything."""
    start_dt, end_dt = resolve_bounds(window=window, now=now, start=start, end=end)
    dj_cols = _table_columns(conn, "daemon_jobs")
    if not {"job_id", "enqueued_at"} <= dj_cols:
        return GraderResult(
            grader="role_yield",
            n=0,
            confidence="estimated",
            ineligible=True,
            shortfall="daemon_jobs table unavailable",
            data={
                "role": role,
                "cycle_granularity": ROLE_CYCLE_GRANULARITY,
                "surfaced": 0,
                "accepted": 0,
                "reverted": 0,
                "ignored": 0,
                "precision": None,
                "rework_count": 0,
                "rework_rate": None,
                "revert_rate": None,
                "cost_usd": 0.0,
                "cycles": {},
            },
        )

    role_col = "role" if "role" in dj_cols else "NULL"
    ctx_col = "dispatch_context" if "dispatch_context" in dj_cols else "NULL"
    story_col = "story_id" if "story_id" in dj_cols else "NULL"
    started_col = "started_at" if "started_at" in dj_cols else "NULL"

    rows = conn.execute(
        f"SELECT job_id, {role_col}, {ctx_col}, {story_col}, enqueued_at, {started_col} "
        "FROM daemon_jobs"
    ).fetchall()

    # Build job -> pr_number, merged PRs, reverted PRs, and loop rework per story
    job_prs: dict[str, int] = {}
    if _table_exists(conn, "cost_entries") and {"job_id", "pr_number"} <= _table_columns(conn, "cost_entries"):
        for jid, pr in conn.execute(
            "SELECT job_id, pr_number FROM cost_entries WHERE job_id IS NOT NULL AND pr_number IS NOT NULL"
        ):
            job_prs[jid] = int(pr)
    if _table_exists(conn, "review_attempts") and {"job_id", "pr_number"} <= _table_columns(conn, "review_attempts"):
        for jid, pr in conn.execute(
            "SELECT job_id, pr_number FROM review_attempts WHERE job_id IS NOT NULL AND pr_number IS NOT NULL"
        ):
            job_prs.setdefault(jid, int(pr))
    if _table_exists(conn, "eval_stage_event"):
        for jid, pr in conn.execute(
            "SELECT job_id, pr_number FROM eval_stage_event WHERE job_id IS NOT NULL AND pr_number IS NOT NULL"
        ):
            job_prs.setdefault(jid, int(pr))

    changes = _load_change_events(conn)
    merged_prs = _merged_prs(conn, changes)
    merged_stories: set[str] = set()
    if _table_exists(conn, "eval_stage_event"):
        for (sid,) in conn.execute(
            "SELECT DISTINCT story_id FROM eval_stage_event WHERE stage = 'merged'"
        ):
            merged_stories.add(sid)

    reverted_prs: set[int] = set()
    for chg in changes:
        if chg["ts"] > end_dt or (start_dt is not None and chg["ts"] < start_dt):
            continue
        rev = chg["attrs"].get("reverts_pr")
        if rev is not None:
            reverted_prs.add(int(rev))

    loop_res = loops(conn, start=start_dt, end=end_dt)
    rework_by_story = loop_res.data["per_story"]
    cost_by_job, cost_by_story = _cost_by_job_and_story(conn)

    # Latest terminal verification passes per job
    verified_jobs: set[str] = set()
    if _table_exists(conn, "job_terminal_decision"):
        for jid, vstate in conn.execute(
            """SELECT d.job_id, d.verification_state FROM (
                   SELECT job_id, verification_state,
                          ROW_NUMBER() OVER (PARTITION BY job_id ORDER BY revision DESC) AS rn
                   FROM job_terminal_decision
               ) d WHERE d.rn = 1"""
        ):
            if vstate == "verified":
                verified_jobs.add(jid)

    cycles: dict[str, dict[str, Any]] = {}
    counted_story_rework: set[tuple[str, str]] = set()
    counted_story_cost: set[tuple[str, str]] = set()
    target_role = role.strip().lower() if role else None

    for job_id, j_role, ctx, sid, enq_raw, start_raw in rows:
        role_norm = (j_role or "").strip().lower()
        ctx_norm = (ctx or "").strip().lower()
        if target_role is not None:
            if role_norm != target_role and ctx_norm != f"sweep:{target_role}":
                continue
        dt = parse_ts(enq_raw or start_raw)
        if dt is None or dt > end_dt or (start_dt is not None and dt < start_dt):
            continue
        day_key = dt.strftime("%Y-%m-%d")
        bucket = cycles.setdefault(
            day_key,
            {
                "utc_day": day_key,
                "surfaced": 0,
                "accepted": 0,
                "reverted": 0,
                "ignored": 0,
                "rework_count": 0,
                "verification_passes": 0,
                "cost_usd": 0.0,
            },
        )
        bucket["surfaced"] += 1
        pr_num = job_prs.get(job_id)
        is_accepted = (
            (pr_num is not None and pr_num in merged_prs)
            or (sid is not None and sid in merged_stories)
        )
        is_reverted = is_accepted and pr_num is not None and pr_num in reverted_prs
        if is_accepted:
            bucket["accepted"] += 1
        else:
            bucket["ignored"] += 1
        if is_reverted:
            bucket["reverted"] += 1
        if job_id in verified_jobs:
            bucket["verification_passes"] += 1

        if sid and (day_key, sid) not in counted_story_rework:
            counted_story_rework.add((day_key, sid))
            st_loops = rework_by_story.get(sid)
            if st_loops:
                bucket["rework_count"] += (
                    st_loops["changes_requested"]
                    + st_loops["update_branch"]
                    + st_loops["retries"]
                )

        if job_id in cost_by_job:
            bucket["cost_usd"] += cost_by_job[job_id]
        elif sid and (day_key, sid) not in counted_story_cost:
            counted_story_cost.add((day_key, sid))
            bucket["cost_usd"] += cost_by_story.get(sid, 0.0)

    n = len(cycles)
    surfaced = sum(c["surfaced"] for c in cycles.values())
    accepted = sum(c["accepted"] for c in cycles.values())
    reverted = sum(c["reverted"] for c in cycles.values())
    ignored = sum(c["ignored"] for c in cycles.values())
    rework_total = sum(c["rework_count"] for c in cycles.values())
    cost_total = sum(c["cost_usd"] for c in cycles.values())

    precision = (accepted / surfaced) if surfaced > 0 else None
    rework_rate = (rework_total / surfaced) if surfaced > 0 else None
    revert_rate = (reverted / accepted) if accepted > 0 else None

    shortfalls: list[str] = []
    if n < ROLE_MIN_CYCLES:
        shortfalls.append(f"role_cycles: {n} < {ROLE_MIN_CYCLES}")
    if surfaced == 0:
        shortfalls.append("surfaced_denominator: 0")
    if accepted == 0:
        shortfalls.append("accepted_denominator: 0")

    ineligible = bool(shortfalls)
    confidence = "estimated" if surfaced == 0 else ("partial" if ineligible else "measured")

    return GraderResult(
        grader="role_yield",
        n=n,
        confidence=confidence,
        ineligible=ineligible,
        shortfall="; ".join(shortfalls) if shortfalls else None,
        data={
            "role": role,
            "cycle_granularity": ROLE_CYCLE_GRANULARITY,
            "surfaced": surfaced,
            "accepted": accepted,
            "reverted": reverted,
            "ignored": ignored,
            "precision": precision,
            "rework_count": rework_total,
            "rework_rate": rework_rate,
            "revert_rate": revert_rate,
            "cost_usd": cost_total,
            "cycles": dict(sorted(cycles.items())),
        },
    )


def status_fidelity(
    conn: sqlite3.Connection,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> GraderResult:
    """Compare claimed ``job_terminal_decision.status`` against verified effects."""
    start_dt, end_dt = resolve_bounds(window=window, now=now, start=start, end=end)
    cols = _table_columns(conn, "job_terminal_decision")
    if not {"job_id", "status", "verification_state", "decided_at", "revision"} <= cols:
        return GraderResult(
            grader="status_fidelity",
            n=0,
            confidence="estimated",
            ineligible=True,
            shortfall="job_terminal_decision unavailable",
            data={
                "faithful_count": 0,
                "mismatch_count": 0,
                "fidelity_rate": None,
                "succeeded_gh_write_failed_count": 0,
                "silent_exit_count": 0,
                "false_completion_count": 0,
                "unknown_contract_count": 0,
            },
        )

    effect_col = "effect_state" if "effect_state" in cols else "'unknown' AS effect_state"
    reason_col = "decision_reason" if "decision_reason" in cols else "'' AS decision_reason"
    exit_col = "exit_code" if "exit_code" in cols else "NULL AS exit_code"

    has_contract = _table_exists(conn, "job_effect_contract")
    contracts: dict[str, str] = {}
    if has_contract:
        for jid, expect in conn.execute("SELECT job_id, expect FROM job_effect_contract"):
            contracts[jid] = str(expect or "")

    rows = conn.execute(
        f"""SELECT d.job_id, d.status, d.{exit_col if exit_col == 'exit_code' else 'exit_code'},
                   d.verification_state,
                   {"d.effect_state" if "effect_state" in cols else "'unknown'"},
                   {"d.decision_reason" if "decision_reason" in cols else "''"},
                   d.decided_at
            FROM (
                SELECT job_id, status, {exit_col}, verification_state, {effect_col},
                       {reason_col}, decided_at,
                       ROW_NUMBER() OVER (PARTITION BY job_id ORDER BY revision DESC) AS rn
                FROM job_terminal_decision
            ) d WHERE d.rn = 1"""
    ).fetchall()

    n = 0
    faithful = 0
    gh_write_failed = 0
    silent_exits = 0
    false_completions = 0
    unknown_contracts = 0

    for job_id, status_raw, exit_code, vstate, estate, reason, decided_raw in rows:
        dt = parse_ts(decided_raw)
        if dt is None or dt > end_dt or (start_dt is not None and dt < start_dt):
            continue
        n += 1
        status = str(status_raw or "").strip().lower()
        expect = contracts.get(job_id, "")
        if reason == "unknown_contract" or (has_contract and job_id not in contracts):
            unknown_contracts += 1

        mismatch = False
        if status == "succeeded_gh_write_failed":
            gh_write_failed += 1
            mismatch = True
        elif status == "completed_without_changes" and (
            estate == "not_verified" or vstate == "failed" or (expect and expect != "none" and estate != "not_required")
        ):
            silent_exits += 1
            mismatch = True
        elif status in _SUCCESS_CLAIMED_STATUSES and (
            vstate in {"failed", "failed_verification"} or estate == "not_verified"
        ):
            false_completions += 1
            mismatch = True
        elif exit_code == 0 and status not in _SUCCESS_CLAIMED_STATUSES and estate == "not_verified":
            silent_exits += 1
            mismatch = True

        if not mismatch:
            faithful += 1

    ineligible = n < CAPABILITY_MIN_MERGED_SAMPLES
    shortfall = (
        f"only {n} terminal decisions in window (requires >= {CAPABILITY_MIN_MERGED_SAMPLES})"
        if ineligible
        else None
    )
    if n == 0:
        confidence = "estimated"
    elif ineligible or unknown_contracts > 0:
        confidence = "partial"
    else:
        confidence = "measured"

    return GraderResult(
        grader="status_fidelity",
        n=n,
        confidence=confidence,
        ineligible=ineligible,
        shortfall=shortfall,
        data={
            "faithful_count": faithful,
            "mismatch_count": n - faithful,
            "fidelity_rate": (faithful / n) if n > 0 else None,
            "succeeded_gh_write_failed_count": gh_write_failed,
            "silent_exit_count": silent_exits,
            "false_completion_count": false_completions,
            "unknown_contract_count": unknown_contracts,
        },
    )


def _column_metric_health(
    conn: sqlite3.Connection,
    *,
    table: str,
    column: str,
    ts_column: str,
    now_dt: datetime,
    require_non_zero: bool = True,
) -> dict[str, Any]:
    cols = _table_columns(conn, table)
    if column not in cols:
        return {
            "metric": f"{table}.{column}",
            "row_count": 0,
            "non_null_count": 0,
            "non_null_rate": None,
            "non_zero_count": 0,
            "non_zero_rate": None,
            "staleness_hours": None,
            "ineligible": True,
            "reasons": ["missing_table_or_column"],
        }

    ts_expr = f"MAX({ts_column})" if ts_column in cols else "NULL"
    row_count, non_null, non_zero, latest_raw = conn.execute(
        f"""SELECT COUNT(*),
                   COUNT({column}),
                   SUM(CASE WHEN {column} IS NOT NULL AND {column} != 0 THEN 1 ELSE 0 END),
                   {ts_expr}
            FROM {table}"""
    ).fetchone()
    non_zero = int(non_zero or 0)
    non_null_rate = (non_null / row_count) if row_count > 0 else None
    non_zero_rate = (non_zero / row_count) if row_count > 0 else None

    latest_dt = parse_ts(latest_raw)
    staleness_hours = (
        max(0.0, (now_dt - latest_dt).total_seconds() / 3600.0)
        if latest_dt is not None
        else None
    )

    reasons: list[str] = []
    if row_count < METRIC_MIN_ROWS:
        reasons.append(f"row_count_below_floor ({row_count} < {METRIC_MIN_ROWS})")
    if non_null_rate is None or non_null_rate < METRIC_MIN_NON_NULL_RATE:
        reasons.append("non_null_rate_below_floor")
    if require_non_zero and (non_zero_rate is None or non_zero_rate < METRIC_MIN_NON_ZERO_RATE):
        reasons.append("non_zero_rate_below_floor")
    if staleness_hours is not None and staleness_hours > METRIC_MAX_STALENESS_DAYS * 24.0:
        reasons.append("stale")

    return {
        "metric": f"{table}.{column}",
        "row_count": int(row_count),
        "non_null_count": int(non_null),
        "non_null_rate": non_null_rate,
        "non_zero_count": non_zero,
        "non_zero_rate": non_zero_rate,
        "staleness_hours": staleness_hours,
        "ineligible": bool(reasons),
        "reasons": reasons,
    }


def _table_count_health(
    conn: sqlite3.Connection,
    *,
    table: str,
    ts_column: str,
    now_dt: datetime,
) -> dict[str, Any]:
    cols = _table_columns(conn, table)
    if not cols:
        return {
            "metric": table,
            "row_count": 0,
            "non_null_rate": None,
            "non_zero_rate": None,
            "staleness_hours": None,
            "ineligible": True,
            "reasons": ["missing_table"],
        }
    ts_expr = f"MAX({ts_column})" if ts_column in cols else "NULL"
    row_count, latest_raw = conn.execute(
        f"SELECT COUNT(*), {ts_expr} FROM {table}"
    ).fetchone()
    latest_dt = parse_ts(latest_raw)
    staleness_hours = (
        max(0.0, (now_dt - latest_dt).total_seconds() / 3600.0)
        if latest_dt is not None
        else None
    )
    reasons: list[str] = []
    if row_count < METRIC_MIN_ROWS:
        reasons.append(f"row_count_below_floor ({row_count} < {METRIC_MIN_ROWS})")
    if staleness_hours is not None and staleness_hours > METRIC_MAX_STALENESS_DAYS * 24.0:
        reasons.append("stale")
    return {
        "metric": table,
        "row_count": int(row_count),
        "non_null_rate": 1.0 if row_count > 0 else None,
        "non_zero_rate": 1.0 if row_count > 0 else None,
        "staleness_hours": staleness_hours,
        "ineligible": bool(reasons),
        "reasons": reasons,
    }


def metric_health(
    conn: sqlite3.Connection,
    *,
    now: datetime | str | None = None,
) -> GraderResult:
    """Assess row coverage, non-null/non-zero rates, and staleness for registered metrics."""
    now_dt = resolve_now(now)
    metrics = {
        "capability_ratings.pr_review_cycles": _column_metric_health(
            conn,
            table="capability_ratings",
            column="pr_review_cycles",
            ts_column="ts",
            now_dt=now_dt,
            require_non_zero=True,
        ),
        "capability_ratings.quality": _column_metric_health(
            conn,
            table="capability_ratings",
            column="quality",
            ts_column="ts",
            now_dt=now_dt,
            require_non_zero=True,
        ),
        "cost_entries.total_cost_usd": _column_metric_health(
            conn,
            table="cost_entries",
            column="total_cost_usd",
            ts_column="recorded_at",
            now_dt=now_dt,
            require_non_zero=True,
        ),
        "job_lifecycle_event": _table_count_health(
            conn,
            table="job_lifecycle_event",
            ts_column="occurred_at",
            now_dt=now_dt,
        ),
        "rsi_evaluations": _table_count_health(
            conn,
            table="rsi_evaluations",
            ts_column="cycle_timestamp",
            now_dt=now_dt,
        ),
        "flow_control_events": _table_count_health(
            conn,
            table="flow_control_events",
            ts_column="ts",
            now_dt=now_dt,
        ),
    }
    ineligible_list = [name for name, info in metrics.items() if info["ineligible"]]
    confidence = "measured" if not ineligible_list else "partial"
    shortfall = (
        f"ineligible metrics: {', '.join(ineligible_list)}"
        if ineligible_list
        else None
    )
    return GraderResult(
        grader="metric_health",
        n=len(metrics),
        confidence=confidence,
        ineligible=bool(ineligible_list),
        shortfall=shortfall,
        data={
            "metrics": metrics,
            "ineligible_metrics": ineligible_list,
        },
    )
