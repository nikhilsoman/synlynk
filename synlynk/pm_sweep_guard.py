"""Pre-spawn guard for PM (and sibling) sweeps.

Default off. Observe mode records cap and double-claim breaches and still
lets the caller spawn. Enforce mode refuses before any job starts.

Caps: $3 per job, $60 per UTC day, $300 per Monday-start UTC week, and 3
concurrent jobs for the sweep role.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

MODE_OBSERVE = "observe"
MODE_ENFORCE = "enforce"
_MODES = (MODE_OBSERVE, MODE_ENFORCE)
_LIVE = ("active", "launching", "running")

DEFAULT_PM_SWEEP_GUARD = {
    "enabled": False,
    "mode": MODE_OBSERVE,
    "max_cost_per_job_usd": 3.0,
    "max_cost_per_day_usd": 60.0,
    "max_cost_per_week_usd": 300.0,
    "max_concurrent_jobs": 3,
}


def load_guard_config(config: dict | None = None) -> dict:
    """Merge a ``pm_sweep_guard`` block over fail-closed defaults."""
    merged = dict(DEFAULT_PM_SWEEP_GUARD)
    block = (config or {}).get("pm_sweep_guard")
    if not isinstance(block, dict):
        return merged
    for key, default in DEFAULT_PM_SWEEP_GUARD.items():
        if key not in block:
            continue
        value = block[key]
        try:
            if isinstance(default, bool):
                merged[key] = bool(value)
            elif isinstance(default, float):
                merged[key] = float(value)
            else:
                merged[key] = str(value)
        except (TypeError, ValueError):
            merged[key] = default
    if merged["mode"] not in _MODES:
        merged["mode"] = MODE_OBSERVE
    return merged


def load_workspace_guard(repo_root: str = ".") -> dict:
    """Read ``.synlynk/config.json``. Missing or malformed config stays off."""
    path = os.path.join(repo_root, ".synlynk", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except (OSError, ValueError):
        return load_guard_config(None)
    if not isinstance(loaded, dict):
        return load_guard_config(None)
    return load_guard_config(loaded)


def _monday(day):
    return day - timedelta(days=day.weekday())


def _reasons(conn, cfg, *, story_id, estimate_usd, sweep_role, active_jobs,
             already_claimed, now):
    reasons = []
    estimate = float(estimate_usd)
    if not math.isfinite(estimate) or estimate < 0:
        return ["cost_unavailable"]
    if estimate > float(cfg["max_cost_per_job_usd"]):
        reasons.append("per_job_cost_cap")

    if already_claimed is None or active_jobs is None:
        try:
            claimed, running, day_spend, week_spend = _ledger(
                conn, story_id=story_id, sweep_role=sweep_role, now=now,
            )
        except Exception:
            reasons.append("cost_unavailable")
            return reasons
        if already_claimed is None:
            already_claimed = claimed
        if active_jobs is None:
            active_jobs = running
    else:
        day_spend, week_spend = 0.0, 0.0
        if conn is not None and "per_job_cost_cap" not in reasons:
            try:
                day_spend, week_spend = _spend(conn, now)
            except Exception:
                reasons.append("cost_unavailable")
                return reasons

    if already_claimed:
        reasons.append("double_claim")
    if int(active_jobs) >= int(cfg["max_concurrent_jobs"]):
        reasons.append("concurrent_job_cap")
    if day_spend + estimate > float(cfg["max_cost_per_day_usd"]):
        reasons.append("daily_cost_cap")
    if week_spend + estimate > float(cfg["max_cost_per_week_usd"]):
        reasons.append("weekly_cost_cap")
    return reasons


def _spend(conn, now: datetime):
    day = now.date().isoformat()
    monday = _monday(now.date()).isoformat()
    row = conn.execute(
        "SELECT COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective "
        "WHERE session_date = ?",
        (day,),
    ).fetchone()
    week = conn.execute(
        "SELECT COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective "
        "WHERE session_date >= ?",
        (monday,),
    ).fetchone()
    return float(row[0] or 0.0), float(week[0] or 0.0)


def _ledger(conn, *, story_id, sweep_role, now):
    if conn is None:
        raise RuntimeError("sweep ledger is not open")
    day_spend, week_spend = _spend(conn, now)
    claimed = False
    if story_id:
        row = conn.execute(
            """SELECT 1 FROM work_item_aliases a
               JOIN attempts t ON t.work_item_id = a.work_item_id
               WHERE a.alias = ? AND t.status IN ('active', 'launching', 'running')
               LIMIT 1""",
            (story_id,),
        ).fetchone()
        claimed = row is not None
    prefix = f"{sweep_role}:"
    running = conn.execute(
        f"""SELECT COUNT(*) FROM attempts
            WHERE status IN ({",".join("?" * len(_LIVE))})
              AND owner_session LIKE ?""",
        (*_LIVE, prefix + "%"),
    ).fetchone()[0]
    return claimed, int(running or 0), day_spend, week_spend


def evaluate_pre_spawn(conn, *, story_id, estimate_usd, sweep_role="pm",
                       active_jobs=None, already_claimed=None, config=None,
                       now=None, spawn=None) -> dict:
    """Decide whether a sweep may start a job. Spawn only when allowed.

    ``spawn``, when given, runs only if the guard does not block. Disabled
    and observe modes never block.
    """
    if isinstance(config, dict) and "enabled" in config and "pm_sweep_guard" not in config:
        cfg = load_guard_config({"pm_sweep_guard": config})
    else:
        cfg = load_guard_config(config if isinstance(config, dict) else None)

    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    if not cfg["enabled"]:
        result = {
            "enabled": False,
            "mode": cfg["mode"],
            "decision": "allow",
            "reasons": [],
            "blocks_spawn": False,
        }
        if spawn is not None:
            result["spawn_result"] = spawn() if callable(spawn) else spawn
        return result

    reasons = _reasons(
        conn, cfg, story_id=story_id, estimate_usd=estimate_usd,
        sweep_role=sweep_role, active_jobs=active_jobs,
        already_claimed=already_claimed, now=moment,
    )
    refuse = bool(reasons)
    blocks = refuse and cfg["mode"] == MODE_ENFORCE
    result = {
        "enabled": True,
        "mode": cfg["mode"],
        "decision": "refuse" if refuse else "allow",
        "reasons": reasons,
        "blocks_spawn": blocks,
    }
    if spawn is not None and not blocks:
        result["spawn_result"] = spawn() if callable(spawn) else spawn
    return result


def evaluate_workspace_pre_spawn(conn=None, *, story_id, estimate_usd=None, sweep_role):
    """Use the supplied ledger or open the workspace ledger read-only."""
    from synlynk import _get_db

    config = load_workspace_guard()
    inputs = {
        "story_id": story_id,
        "estimate_usd": config["max_cost_per_job_usd"] if estimate_usd is None else estimate_usd,
        "sweep_role": sweep_role,
        "config": config,
    }
    if config["enabled"] and conn is None:
        try:
            ledger = _get_db(read_only=True)
        except (OSError, sqlite3.Error):
            return evaluate_pre_spawn(None, **inputs)
        with closing(ledger):
            return evaluate_pre_spawn(ledger, **inputs)
    return evaluate_pre_spawn(conn, **inputs)
