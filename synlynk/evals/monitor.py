"""Window monitors, advisory promotion reports, and cycle ledger persistence (Task 4)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from synlynk.evals.graders import (
    autonomy,
    dwell,
    gate_quality,
    loops,
    metric_health,
    parse_ts,
    parse_window_days,
    resolve_now,
    role_yield,
    status_fidelity,
)
from synlynk.evals.schema import ensure_eval_schema, write_guard
from synlynk.evals.thresholds import (
    CALCULATED_SCORE_FORMULA,
    CHANGE_ATTRIBUTION_LOOKBACK_DAYS,
    GATE_DEMOTE_ESCAPE_RATE,
    GATE_FOLLOWUP_DAYS,
    GATE_MAX_ESCAPE_RATE,
    GATE_MAX_FALSE_BLOCK_RATE,
    GATE_MIN_MATURE_VERDICTS,
    GATE_MIN_VERDICT_SPAN_DAYS,
    LOOP_SHARE_SHIFT_BAND,
    MONITOR_MIN_SAMPLES_PER_WINDOW,
    ROLE_CYCLE_GRANULARITY,
    ROLE_DEFAULT_SPEND_CAP_USD,
    ROLE_DEMOTE_REVERT_RATE,
    ROLE_MAX_REWORK_RATE,
    ROLE_MIN_CYCLES,
    ROLE_MIN_PRECISION,
    SHIFT_MIN_ABS_SECONDS,
    SHIFT_RELATIVE_BAND,
    calculate_cycle_score,
)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
            (table,),
        ).fetchone()
        is not None
    )


def _nearest_changes(
    conn: sqlite3.Connection,
    *,
    anchor: datetime,
    end_dt: datetime,
    limit: int = 5,
) -> list[dict[str, Any]]:
    if not _table_exists(conn, "eval_change_event"):
        return []
    lookback = anchor - timedelta(days=CHANGE_ATTRIBUTION_LOOKBACK_DAYS)
    rows = conn.execute(
        "SELECT id, ts, kind, ref, attrs_json FROM eval_change_event ORDER BY ts DESC"
    ).fetchall()
    candidates: list[tuple[tuple[int, float], dict[str, Any]]] = []
    for cid, ts_raw, kind, ref, attrs_raw in rows:
        dt = parse_ts(ts_raw)
        if dt is None or dt < lookback or dt > end_dt:
            continue
        attrs = {}
        if attrs_raw:
            try:
                attrs = json.loads(attrs_raw) or {}
            except json.JSONDecodeError:
                attrs = {}
        # Prefer changes at or shortly before the shift anchor, then closest in time.
        is_after = 0 if dt <= anchor else 1
        dist = abs((anchor - dt).total_seconds())
        candidates.append(
            (
                (is_after, dist),
                {"id": cid, "ts": ts_raw, "kind": kind, "ref": ref, "attrs": attrs},
            )
        )
    candidates.sort(key=lambda item: item[0])
    return [item[1] for item in candidates[:limit]]


def _is_duration_shift(recent: float | None, prior: float | None) -> bool:
    if recent is None or prior is None:
        return False
    diff = abs(recent - prior)
    if diff < SHIFT_MIN_ABS_SECONDS:
        return False
    if prior == 0.0:
        return recent >= SHIFT_MIN_ABS_SECONDS
    return (diff / abs(prior)) > SHIFT_RELATIVE_BAND


def _record_shift_finding(
    conn: sqlite3.Connection,
    *,
    kind: str,
    subject: str,
    window: str,
    evidence: dict[str, Any],
    now_dt: datetime,
) -> str:
    day_key = now_dt.strftime("%Y-%m-%d")
    fid = f"finding-{uuid.uuid5(uuid.NAMESPACE_OID, f'{kind}:{subject}:{window}:{day_key}').hex[:8]}"
    conn.execute(
        """INSERT OR IGNORE INTO eval_finding (
               id, kind, subject, "window", evidence_json, status, created_at
           ) VALUES (?, ?, ?, ?, ?, 'open', ?)""",
        (
            fid,
            kind,
            subject,
            window,
            json.dumps(evidence, sort_keys=True),
            now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ),
    )
    return fid


def detect_window_shifts(
    conn: sqlite3.Connection,
    *,
    window: str = "7d",
    now: datetime | str | None = None,
    persist: bool = True,
) -> list[dict[str, Any]]:
    """Compare recent vs prior rolling window and flag significant shifts."""
    days = parse_window_days(window)
    if days is None:
        raise ValueError(f"window must be '7d' or '28d', got {window!r}")
    end_dt = resolve_now(now)
    recent_start = end_dt - timedelta(days=days)
    prior_start = recent_start - timedelta(days=days)

    recent_dwell = dwell(conn, start=recent_start, end=end_dt)
    prior_dwell = dwell(conn, start=prior_start, end=recent_start)
    recent_loops = loops(conn, start=recent_start, end=end_dt)
    prior_loops = loops(conn, start=prior_start, end=recent_start)

    findings: list[dict[str, Any]] = []
    changes = _nearest_changes(conn, anchor=recent_start, end_dt=end_dt)

    if (
        recent_dwell.n >= MONITOR_MIN_SAMPLES_PER_WINDOW
        and prior_dwell.n >= MONITOR_MIN_SAMPLES_PER_WINDOW
    ):
        # Stage-level dwell comparisons
        all_stages = sorted(
            set(recent_dwell.data["stages"]) & set(prior_dwell.data["stages"])
        )
        for stage in all_stages:
            r_stats = recent_dwell.data["stages"][stage]
            p_stats = prior_dwell.data["stages"][stage]
            if (
                r_stats["count"] < MONITOR_MIN_SAMPLES_PER_WINDOW
                or p_stats["count"] < MONITOR_MIN_SAMPLES_PER_WINDOW
            ):
                continue
            for stat_name in ("median", "p90"):
                r_val = r_stats[stat_name]
                p_val = p_stats[stat_name]
                if _is_duration_shift(r_val, p_val):
                    findings.append(
                        {
                            "kind": "dwell_shift",
                            "subject": f"stage:{stage}:{stat_name}",
                            "window": window,
                            "evidence": {
                                "metric": f"stage.{stage}.{stat_name}",
                                "recent": r_val,
                                "prior": p_val,
                                "recent_n": r_stats["count"],
                                "prior_n": p_stats["count"],
                                "nearest_changes": changes,
                            },
                        }
                    )

        # Aggregate queue / active / open-to-merge comparisons
        for metric_key in ("queue_seconds", "active_seconds", "open_to_merge_seconds"):
            r_stats = recent_dwell.data[metric_key]
            p_stats = prior_dwell.data[metric_key]
            if (
                r_stats["count"] < MONITOR_MIN_SAMPLES_PER_WINDOW
                or p_stats["count"] < MONITOR_MIN_SAMPLES_PER_WINDOW
            ):
                continue
            for stat_name in ("median", "p90"):
                r_val = r_stats[stat_name]
                p_val = p_stats[stat_name]
                if _is_duration_shift(r_val, p_val):
                    findings.append(
                        {
                            "kind": "dwell_shift",
                            "subject": f"dwell:{metric_key}:{stat_name}",
                            "window": window,
                            "evidence": {
                                "metric": f"{metric_key}.{stat_name}",
                                "recent": r_val,
                                "prior": p_val,
                                "recent_n": r_stats["count"],
                                "prior_n": p_stats["count"],
                                "nearest_changes": changes,
                            },
                        }
                    )

    if (
        recent_loops.n >= MONITOR_MIN_SAMPLES_PER_WINDOW
        and prior_loops.n >= MONITOR_MIN_SAMPLES_PER_WINDOW
    ):
        r_hp = recent_loops.data["happy_path_share"]
        p_hp = prior_loops.data["happy_path_share"]
        if r_hp is not None and p_hp is not None and abs(r_hp - p_hp) > LOOP_SHARE_SHIFT_BAND:
            findings.append(
                {
                    "kind": "loop_shift",
                    "subject": "loops:happy_path_share",
                    "window": window,
                    "evidence": {
                        "metric": "happy_path_share",
                        "recent": r_hp,
                        "prior": p_hp,
                        "recent_n": recent_loops.n,
                        "prior_n": prior_loops.n,
                        "nearest_changes": changes,
                    },
                }
            )

    if persist and findings:
        ensure_eval_schema(conn)
        with write_guard(conn):
            for f in findings:
                f["id"] = _record_shift_finding(
                    conn,
                    kind=f["kind"],
                    subject=f["subject"],
                    window=f["window"],
                    evidence=f["evidence"],
                    now_dt=end_dt,
                )
            conn.commit()
    return findings


def _gate_thresholds_dict() -> dict[str, Any]:
    return {
        "min_mature_verdicts": GATE_MIN_MATURE_VERDICTS,
        "min_verdict_span_days": GATE_MIN_VERDICT_SPAN_DAYS,
        "followup_days": GATE_FOLLOWUP_DAYS,
        "max_false_block_rate": GATE_MAX_FALSE_BLOCK_RATE,
        "max_escape_rate": GATE_MAX_ESCAPE_RATE,
        "demote_escape_rate": GATE_DEMOTE_ESCAPE_RATE,
    }


def _role_thresholds_dict(spend_cap_usd: float | None = ROLE_DEFAULT_SPEND_CAP_USD) -> dict[str, Any]:
    return {
        "cycle_granularity": ROLE_CYCLE_GRANULARITY,
        "min_cycles": ROLE_MIN_CYCLES,
        "min_precision": ROLE_MIN_PRECISION,
        "max_rework_rate": ROLE_MAX_REWORK_RATE,
        "demote_revert_rate": ROLE_DEMOTE_REVERT_RATE,
        "spend_cap_usd": spend_cap_usd,
    }


def _evaluate_gate_promotion(
    conn: sqlite3.Connection,
    gate: str,
    *,
    window: str | None,
    now_dt: datetime,
    ineligible_metrics: list[str],
    unattributed_shifts: list[dict[str, Any]],
) -> dict[str, Any]:
    gq = gate_quality(conn, gate, window=window, now=now_dt)
    data = gq.data
    thresholds = _gate_thresholds_dict()

    mature = data["mature_count"]
    immature = data["immature_count"]
    span_days = data["verdict_span_days"]
    esc_den = data["escape_denominator"]
    esc_rate = data["escape_rate"]
    fb_den = data["false_block_denominator"]
    fb_rate = data["false_block_rate"]

    shortfalls: list[str] = []
    if mature < GATE_MIN_MATURE_VERDICTS:
        msg = f"mature_verdicts: {mature} < {GATE_MIN_MATURE_VERDICTS}"
        if immature > 0:
            msg += f" ({immature} immature awaiting {GATE_FOLLOWUP_DAYS}d follow-up)"
        shortfalls.append(msg)
    if span_days < GATE_MIN_VERDICT_SPAN_DAYS:
        shortfalls.append(
            f"verdict_span_days: {span_days:.2f} < {GATE_MIN_VERDICT_SPAN_DAYS}"
        )
    if esc_den == 0:
        shortfalls.append("escape_denominator: 0 eligible passed verdicts")
    if fb_den == 0:
        shortfalls.append("false_block_denominator: 0 eligible blocked verdicts")
    if unattributed_shifts:
        shortfalls.append(
            f"unattributed_shifts: {len(unattributed_shifts)} shift(s) without change annotation"
        )

    # Demotion check requires eligible cohort & denominator; strictly above 4%
    if (
        mature >= GATE_MIN_MATURE_VERDICTS
        and esc_den > 0
        and esc_rate is not None
        and esc_rate > GATE_DEMOTE_ESCAPE_RATE
    ):
        recommendation = "demote"
        reason = f"escape_rate {esc_rate:.4f} > {GATE_DEMOTE_ESCAPE_RATE:.4f}"
    elif shortfalls:
        recommendation = "hold"
        reason = "; ".join(shortfalls)
    elif (
        fb_rate is not None
        and esc_rate is not None
        and fb_rate <= GATE_MAX_FALSE_BLOCK_RATE
        and esc_rate <= GATE_MAX_ESCAPE_RATE
    ):
        recommendation = "promote"
        reason = "all promotion thresholds met"
    else:
        failed_bars: list[str] = []
        if fb_rate is not None and fb_rate > GATE_MAX_FALSE_BLOCK_RATE:
            failed_bars.append(f"false_block_rate {fb_rate:.4f} > {GATE_MAX_FALSE_BLOCK_RATE:.4f}")
        if esc_rate is not None and esc_rate > GATE_MAX_ESCAPE_RATE:
            failed_bars.append(f"escape_rate {esc_rate:.4f} > {GATE_MAX_ESCAPE_RATE:.4f}")
        shortfalls.extend(failed_bars)
        recommendation = "hold"
        reason = "; ".join(failed_bars) if failed_bars else "clean bar not met"

    return {
        "kind": "gate",
        "subject": gate,
        "recommendation": recommendation,
        "advisory_only": True,
        "reason": reason,
        "confidence": gq.confidence,
        "shortfalls": shortfalls,
        "thresholds": thresholds,
        "evidence": {
            "mature_count": mature,
            "immature_count": immature,
            "followup_coverage": data["followup_coverage"],
            "verdict_span_days": span_days,
            "clean_pass_streak": data["clean_pass_streak"],
            "escape_numerator": data["escape_numerator"],
            "escape_denominator": esc_den,
            "escape_rate": esc_rate,
            "false_block_numerator": data["false_block_numerator"],
            "false_block_denominator": fb_den,
            "false_block_rate": fb_rate,
        },
        "ineligible_metrics": ineligible_metrics,
    }


def _evaluate_role_promotion(
    conn: sqlite3.Connection,
    role: str,
    *,
    window: str | None,
    now_dt: datetime,
    ineligible_metrics: list[str],
    spend_cap_usd: float | None = ROLE_DEFAULT_SPEND_CAP_USD,
) -> dict[str, Any]:
    ry = role_yield(conn, role, window=window, now=now_dt)
    data = ry.data
    thresholds = _role_thresholds_dict(spend_cap_usd=spend_cap_usd)

    cycles = ry.n
    surfaced = data["surfaced"]
    accepted = data["accepted"]
    reverted = data["reverted"]
    precision = data["precision"]
    rework_rate = data["rework_rate"]
    revert_rate = data["revert_rate"]
    cost_usd = data["cost_usd"]

    shortfalls: list[str] = []
    if cycles < ROLE_MIN_CYCLES:
        shortfalls.append(f"role_cycles: {cycles} < {ROLE_MIN_CYCLES}")
    if surfaced == 0:
        shortfalls.append("surfaced_denominator: 0 surfaced items")
    if accepted == 0:
        shortfalls.append("accepted_denominator: 0 accepted items")

    # Demotion check: >= 10 cycles + eligible accepted denominator + strictly > 10% revert rate
    if (
        cycles >= ROLE_MIN_CYCLES
        and accepted > 0
        and revert_rate is not None
        and revert_rate > ROLE_DEMOTE_REVERT_RATE
    ):
        recommendation = "demote"
        reason = f"revert_rate {revert_rate:.4f} > {ROLE_DEMOTE_REVERT_RATE:.4f}"
    elif shortfalls:
        recommendation = "hold"
        reason = "; ".join(shortfalls)
    else:
        failed_bars: list[str] = []
        if precision is not None and precision < ROLE_MIN_PRECISION:
            failed_bars.append(f"precision {precision:.4f} < {ROLE_MIN_PRECISION:.4f}")
        if rework_rate is not None and rework_rate > ROLE_MAX_REWORK_RATE:
            failed_bars.append(f"rework_rate {rework_rate:.4f} > {ROLE_MAX_REWORK_RATE:.4f}")
        if spend_cap_usd is not None and cost_usd > spend_cap_usd:
            failed_bars.append(f"cost_usd {cost_usd:.2f} > {spend_cap_usd:.2f}")
        if failed_bars:
            shortfalls.extend(failed_bars)
            recommendation = "hold"
            reason = "; ".join(failed_bars)
        else:
            recommendation = "promote"
            reason = "all promotion thresholds met"

    return {
        "kind": "role",
        "subject": role,
        "recommendation": recommendation,
        "advisory_only": True,
        "reason": reason,
        "confidence": ry.confidence,
        "shortfalls": shortfalls,
        "thresholds": thresholds,
        "evidence": {
            "cycles": cycles,
            "cycle_granularity": data["cycle_granularity"],
            "surfaced": surfaced,
            "accepted": accepted,
            "reverted": reverted,
            "ignored": data["ignored"],
            "precision": precision,
            "rework_count": data["rework_count"],
            "rework_rate": rework_rate,
            "revert_rate": revert_rate,
            "cost_usd": cost_usd,
        },
        "ineligible_metrics": ineligible_metrics,
    }


def promotion_report(
    conn: sqlite3.Connection,
    gate: str | None = None,
    role: str | None = None,
    *,
    window: str | None = None,
    now: datetime | str | None = None,
    spend_cap_usd: float | None = ROLE_DEFAULT_SPEND_CAP_USD,
) -> dict[str, Any]:
    """Produce an advisory ``promote`` / ``hold`` / ``demote`` report without writing or mutating autonomy."""
    now_dt = resolve_now(now)
    mh = metric_health(conn, now=now_dt)
    ineligible_metrics = list(mh.data["ineligible_metrics"])

    shifts_7d = detect_window_shifts(conn, window="7d", now=now_dt, persist=False)
    unattributed = [
        s for s in shifts_7d if not s["evidence"].get("nearest_changes")
    ]

    if gate is not None:
        return _evaluate_gate_promotion(
            conn,
            gate,
            window=window,
            now_dt=now_dt,
            ineligible_metrics=ineligible_metrics,
            unattributed_shifts=unattributed,
        )
    if role is not None:
        return _evaluate_role_promotion(
            conn,
            role,
            window=window,
            now_dt=now_dt,
            ineligible_metrics=ineligible_metrics,
            spend_cap_usd=spend_cap_usd,
        )

    gate_names: list[str] = ["muse_shadow"]
    if _table_exists(conn, "policy_gate_events"):
        for (gname,) in conn.execute(
            "SELECT DISTINCT gate FROM policy_gate_events ORDER BY gate"
        ):
            if gname and gname not in gate_names:
                gate_names.append(gname)

    role_names: list[str] = ["pm", "tpm", "maintainer"]
    if _table_exists(conn, "daemon_jobs"):
        cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)")}
        if "role" in cols:
            for (rname,) in conn.execute(
                "SELECT DISTINCT role FROM daemon_jobs WHERE role IS NOT NULL ORDER BY role"
            ):
                if rname and rname not in role_names:
                    role_names.append(rname)

    return {
        "advisory_only": True,
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gates": [
            _evaluate_gate_promotion(
                conn,
                gname,
                window=window,
                now_dt=now_dt,
                ineligible_metrics=ineligible_metrics,
                unattributed_shifts=unattributed,
            )
            for gname in gate_names
        ],
        "roles": [
            _evaluate_role_promotion(
                conn,
                rname,
                window=window,
                now_dt=now_dt,
                ineligible_metrics=ineligible_metrics,
                spend_cap_usd=spend_cap_usd,
            )
            for rname in role_names
        ],
        "ineligible_metrics": ineligible_metrics,
    }


def _resolve_agent_id(conn: sqlite3.Connection, role: str) -> tuple[str, bool]:
    """Return ``(agent_id, fk_satisfied)`` for ``rsi_evaluations``."""
    ws_exists = _table_exists(conn, "workspace_agents")
    fk_targets = {
        row[2] for row in conn.execute("PRAGMA foreign_key_list(rsi_evaluations)")
    }
    requires_ws = "workspace_agents" in fk_targets and ws_exists
    if ws_exists:
        row = conn.execute(
            "SELECT agent_id FROM workspace_agents WHERE agent_id = ? OR LOWER(role) = LOWER(?) LIMIT 1",
            (role, role),
        ).fetchone()
        if row:
            return str(row[0]), True
        if requires_ws:
            return role, False
    return role, True


def persist_cycle_ledger(
    conn: sqlite3.Connection,
    role: str | None = None,
    *,
    window: str | None = "28d",
    now: datetime | str | None = None,
) -> list[dict[str, Any]]:
    """Persist derived ``role_yield`` UTC-day cycles into ``rsi_evaluations``."""
    ensure_eval_schema(conn)
    now_dt = resolve_now(now)

    roles: list[str]
    if role is not None:
        roles = [role]
    else:
        roles = ["pm", "tpm", "maintainer"]
        if _table_exists(conn, "daemon_jobs"):
            cols = {r[1] for r in conn.execute("PRAGMA table_info(daemon_jobs)")}
            if "role" in cols:
                for (rname,) in conn.execute(
                    "SELECT DISTINCT role FROM daemon_jobs WHERE role IS NOT NULL"
                ):
                    if rname and rname not in roles:
                        roles.append(rname)

    to_write: list[dict[str, Any]] = []
    for rname in roles:
        ry = role_yield(conn, rname, window=window, now=now_dt)
        if not ry.data["cycles"]:
            continue
        agent_id, fk_ok = _resolve_agent_id(conn, rname)
        if not fk_ok:
            continue
        for day_key, c in ry.data["cycles"].items():
            score = calculate_cycle_score(
                c["accepted"], c["rework_count"], c["cost_usd"]
            )
            eval_id = f"eval-cycle-{agent_id}-{day_key}"
            to_write.append(
                {
                    "eval_id": eval_id,
                    "agent_id": agent_id,
                    "cycle_timestamp": f"{day_key}T00:00:00Z",
                    "proposals_count": c["surfaced"],
                    "proposals_accepted": c["accepted"],
                    "rework_count": c["rework_count"],
                    "verification_passes": c["verification_passes"],
                    "estimated_cost": 0.0,
                    "actual_cost": float(c["cost_usd"]),
                    "calculated_score": score,
                    "notes": f"role={rname}; granularity={ROLE_CYCLE_GRANULARITY}; formula={CALCULATED_SCORE_FORMULA}",
                }
            )

    if not to_write:
        return []

    with write_guard(conn):
        for row in to_write:
            conn.execute(
                """INSERT OR REPLACE INTO rsi_evaluations (
                       eval_id, agent_id, cycle_timestamp, proposals_count,
                       proposals_accepted, rework_count, verification_passes,
                       estimated_cost, actual_cost, calculated_score,
                       circuit_breaker_tripped, notes
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (
                    row["eval_id"],
                    row["agent_id"],
                    row["cycle_timestamp"],
                    row["proposals_count"],
                    row["proposals_accepted"],
                    row["rework_count"],
                    row["verification_passes"],
                    row["estimated_cost"],
                    row["actual_cost"],
                    row["calculated_score"],
                    row["notes"],
                ),
            )
        conn.commit()
    return to_write


def eval_report_data(
    conn: sqlite3.Connection,
    *,
    story_id: str | None = None,
    window: str = "28d",
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Assemble a read-only continuous-eval report for CLI and callers."""
    now_dt = resolve_now(now)
    effective_window = None if story_id else window
    d = dwell(conn, window=effective_window, now=now_dt, story_id=story_id)
    lp = loops(conn, window=effective_window, now=now_dt, story_id=story_id)
    au = autonomy(conn, window=effective_window, now=now_dt)
    sf = status_fidelity(conn, window=effective_window, now=now_dt)
    mh = metric_health(conn, now=now_dt)
    shifts = (
        []
        if story_id
        else detect_window_shifts(conn, window=window, now=now_dt, persist=False)
    )
    return {
        "window": window,
        "story_id": story_id,
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dwell": {
            "n": d.n,
            "confidence": d.confidence,
            "ineligible": d.ineligible,
            "shortfall": d.shortfall,
            "data": d.data,
        },
        "loops": {
            "n": lp.n,
            "confidence": lp.confidence,
            "ineligible": lp.ineligible,
            "shortfall": lp.shortfall,
            "data": lp.data,
        },
        "autonomy": {
            "n": au.n,
            "confidence": au.confidence,
            "ineligible": au.ineligible,
            "shortfall": au.shortfall,
            "data": au.data,
        },
        "status_fidelity": {
            "n": sf.n,
            "confidence": sf.confidence,
            "ineligible": sf.ineligible,
            "shortfall": sf.shortfall,
            "data": sf.data,
        },
        "metric_health": mh.data,
        "shifts": shifts,
    }


def eval_status_summary(
    conn: sqlite3.Connection | None,
    *,
    now: datetime | str | None = None,
) -> dict[str, Any] | None:
    """Return a compact, strictly read-only summary for ``synlynk status --json``."""
    if conn is None:
        return None
    now_dt = resolve_now(now)
    try:
        trace_events = (
            conn.execute("SELECT COUNT(*) FROM eval_stage_event").fetchone()[0]
            if _table_exists(conn, "eval_stage_event")
            else 0
        )
        change_events = (
            conn.execute("SELECT COUNT(*) FROM eval_change_event").fetchone()[0]
            if _table_exists(conn, "eval_change_event")
            else 0
        )
        open_findings = (
            conn.execute(
                "SELECT COUNT(*) FROM eval_finding WHERE status = 'open'"
            ).fetchone()[0]
            if _table_exists(conn, "eval_finding")
            else 0
        )
        d7 = dwell(conn, window="7d", now=now_dt)
        a7 = autonomy(conn, window="7d", now=now_dt)
        l7 = loops(conn, window="7d", now=now_dt)
        mh = metric_health(conn, now=now_dt)
        return {
            "trace_events": int(trace_events),
            "change_events": int(change_events),
            "open_findings": int(open_findings),
            "dwell_7d": {
                "n": d7.n,
                "confidence": d7.confidence,
                "open_to_merge_median_seconds": d7.data["open_to_merge_seconds"]["median"],
                "queue_median_seconds": d7.data["queue_seconds"]["median"],
                "active_median_seconds": d7.data["active_seconds"]["median"],
                "merges_per_week": d7.data["merges_per_week"],
                "paired_escape_rate": d7.data["paired_escape_rate"],
            },
            "loops_7d": {
                "n": l7.n,
                "confidence": l7.confidence,
                "happy_path_share": l7.data["happy_path_share"],
            },
            "autonomy_7d": {
                "n": a7.n,
                "confidence": a7.confidence,
                "unattended_share": a7.data["unattended_share"],
                "unknown_share": a7.data["unknown_share"],
            },
            "ineligible_metrics": mh.data["ineligible_metrics"],
        }
    except sqlite3.Error:
        return None
