"""Per-stage cycle SLA clock with quota-exhaustion pause and autonomy-gated enforcement."""

from __future__ import annotations

from typing import Optional

from synlynk.autonomy import AutonomyLevel
from synlynk.sentinel import _write_sentinel_alert

DEFAULT_STAGE_HOURS = 24.0

STAGE_OWNER_ROLES: dict[str, str] = {
    "goal": "pm",
    "spec": "architect",
    "plan": "pm",
    "implement": "dev",
    "review": "qa",
    "merge": "qa",
}

_ACTION_RANK: dict[str, int] = {
    "alert_only": 1,
    "auto_nudge": 2,
    "reroute_or_park": 3,
}

_AUTONOMY_MAX_ACTION: dict[AutonomyLevel, str] = {
    AutonomyLevel.L1_ADVISORY: "alert_only",
    AutonomyLevel.L2_GATED: "auto_nudge",
    AutonomyLevel.L3_AUTONOMOUS: "reroute_or_park",
}


def _merge_clamped_intervals(
    started_at: float,
    now: float,
    pause_intervals: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Clamp pause intervals to [started_at, now] and merge overlapping spans."""
    clamped: list[tuple[float, float]] = []
    for raw_start, raw_end in pause_intervals:
        end_val = now if raw_end is None else float(raw_end)
        start_val = float(raw_start)
        if end_val <= start_val:
            continue
        s = max(started_at, start_val)
        e = min(now, end_val)
        if e > s:
            clamped.append((s, e))

    if not clamped:
        return []

    clamped.sort(key=lambda interval: (interval[0], interval[1]))
    merged: list[tuple[float, float]] = [clamped[0]]
    for s, e in clamped[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))
    return merged


def compute_effective_elapsed_seconds(
    started_at: float,
    now: float,
    pause_intervals: list[tuple[float, float]],
) -> float:
    """Return wall-clock seconds between started_at and now minus merged pause intervals."""
    if now <= started_at:
        return 0.0
    merged = _merge_clamped_intervals(float(started_at), float(now), pause_intervals or [])
    paused = sum(end - start for start, end in merged)
    return max(0.0, (float(now) - float(started_at)) - paused)


def _extract_sla_config(config: Optional[dict]) -> dict:
    """Normalize either a direct cycle_sla dict or a full workspace config dict."""
    if not isinstance(config, dict):
        return {}
    if "cycle_sla" in config and "per_stage_hours" not in config:
        nested = config.get("cycle_sla")
        return nested if isinstance(nested, dict) else {}
    return config


def _cap_breach_action(requested_action: str, autonomy_level: AutonomyLevel) -> str:
    """Cap requested breach action to the maximum permitted by autonomy_level."""
    normalized = requested_action if requested_action in _ACTION_RANK else "alert_only"
    max_allowed = _AUTONOMY_MAX_ACTION.get(autonomy_level, "alert_only")
    if _ACTION_RANK[normalized] <= _ACTION_RANK[max_allowed]:
        return normalized
    return max_allowed


def evaluate_stage_sla(
    stage: str,
    started_at: float,
    now: float,
    pause_intervals: list[tuple[float, float]],
    config: dict,
    autonomy_level: AutonomyLevel,
) -> dict:
    """Evaluate whether a goal's current stage has breached its SLA budget."""
    cfg = _extract_sla_config(config)
    stage_key = str(stage or "goal").strip().lower()
    per_stage_hours = cfg.get("per_stage_hours") or {}
    budget_hours = float(per_stage_hours.get(stage_key, DEFAULT_STAGE_HOURS))
    budget_seconds = max(0.0, budget_hours * 3600.0)

    pause_enabled = bool(cfg.get("pause_on_quota_exhaustion", True))
    effective_pauses = pause_intervals if pause_enabled else []
    wall_elapsed = max(0.0, float(now) - float(started_at))
    elapsed_seconds = compute_effective_elapsed_seconds(started_at, now, effective_pauses)
    paused_seconds = max(0.0, wall_elapsed - elapsed_seconds)

    breached = elapsed_seconds > budget_seconds
    requested_action = str(cfg.get("breach_action", "auto_nudge"))
    effective_action = _cap_breach_action(requested_action, autonomy_level) if breached else None

    return {
        "stage": stage_key,
        "breached": breached,
        "elapsed_seconds": elapsed_seconds,
        "paused_seconds": paused_seconds,
        "budget_seconds": budget_seconds,
        "action": effective_action,
        "requested_action": requested_action,
        "owner_role": STAGE_OWNER_ROLES.get(stage_key, "pm"),
    }


def _build_breach_action(goal: dict, verdict: dict, sentinel_result: dict) -> dict:
    """Construct structured nudge/reroute/alert action record for a breached goal."""
    goal_id = str(goal.get("goal_id") or goal.get("id") or "unknown")
    stage = verdict["stage"]
    owner_role = str(goal.get("owner_role") or verdict["owner_role"])
    action = verdict["action"]

    record: dict = {
        "goal_id": goal_id,
        "stage": stage,
        "breached": True,
        "action": action,
        "owner_role": owner_role,
        "elapsed_seconds": verdict["elapsed_seconds"],
        "paused_seconds": verdict["paused_seconds"],
        "budget_seconds": verdict["budget_seconds"],
        "sentinel_code": "CYCLE_SLA_BREACHED",
        "sentinel_result": sentinel_result,
        "nudge_target": owner_role if action in ("auto_nudge", "reroute_or_park") else None,
    }

    if action == "auto_nudge":
        record["dispatch_hint"] = (
            f"Nudge/re-dispatch role '{owner_role}' for goal '{goal_id}' in stage '{stage}'"
        )
    elif action == "reroute_or_park":
        fallback = goal.get("fallback_harness")
        if fallback:
            record["escalation_mode"] = "reroute"
            record["reroute_harness"] = fallback
        else:
            record["escalation_mode"] = "park"
            record["reroute_harness"] = None
            record["escalate_to"] = "pm"

    return record


def enforce_cycle_slas(
    goals: list[dict],
    now: float,
    config: dict,
    autonomy_level: AutonomyLevel,
    sentinel_path: str | None = None,
) -> list[dict]:
    """Evaluate stage SLAs across goals, emit sentinel alerts on breach, and return actions."""
    actions: list[dict] = []
    for goal in goals or []:
        started_at = goal.get("started_at")
        if started_at is None:
            started_at = goal.get("stage_started_at")
        if started_at is None:
            continue

        stage = goal.get("stage", "goal")
        pause_intervals = goal.get("pause_intervals") or []
        verdict = evaluate_stage_sla(
            stage=stage,
            started_at=float(started_at),
            now=float(now),
            pause_intervals=pause_intervals,
            config=config,
            autonomy_level=autonomy_level,
        )
        if not verdict["breached"]:
            continue

        goal_id = str(goal.get("goal_id") or goal.get("id") or "unknown")
        owner_role = str(goal.get("owner_role") or verdict["owner_role"])
        elapsed_h = verdict["elapsed_seconds"] / 3600.0
        budget_h = verdict["budget_seconds"] / 3600.0
        msg = (
            f"Goal {goal_id} breached {verdict['stage']} SLA "
            f"({elapsed_h:.1f}h > {budget_h:.1f}h); "
            f"action={verdict['action']}, owner_role={owner_role}."
        )
        sentinel_result = _write_sentinel_alert(
            "WARN",
            "CYCLE_SLA_BREACHED",
            msg,
            sentinel_path=sentinel_path,
        )
        actions.append(_build_breach_action(goal, verdict, sentinel_result))

    return actions
