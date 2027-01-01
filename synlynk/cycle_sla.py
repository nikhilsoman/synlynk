"""Per-stage cycle SLA clock, quota-exhaustion pause, autonomy-gated enforcement,
and the shared sweep run ledger every sweep cycle writes to."""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from synlynk.autonomy import AutonomyLevel
from synlynk.sentinel import _write_sentinel_alert

logger = logging.getLogger(__name__)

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


# --- Shared sweep run ledger (S1) -------------------------------------------
#
# One table for every sweep role (PM, TPM, MAINTAINER) rather than a per-role
# run table, so runs compare across roles and domains. Rows key on role,
# archetype and SFIA code; domain vocabulary stays in the workspace profile.
# Observe-only: writing a run record never changes what a sweep closes or edits.

SWEEP_OUTCOME_COMPLETED = "completed"
SWEEP_OUTCOME_NO_CHANGE = "completed_without_changes"
SWEEP_OUTCOME_FAILED = "failed"
SWEEP_OUTCOME_IN_PROGRESS = "in_progress"

SWEEP_RUN_OUTCOMES: tuple[str, ...] = (
    SWEEP_OUTCOME_COMPLETED,
    SWEEP_OUTCOME_NO_CHANGE,
    SWEEP_OUTCOME_FAILED,
    SWEEP_OUTCOME_IN_PROGRESS,
)

SWEEP_CYCLE_FAILED_CODE = "SWEEP_CYCLE_FAILED"

_SWEEP_ON_ERROR_MODES = ("raise", "log")


def ensure_sweep_runs_schema(conn: sqlite3.Connection) -> None:
    """Create the sweep_runs table and its indexes if they are not present."""
    from synlynk.db_schema import SWEEP_RUNS_SCHEMA
    from synlynk.migrations.m0056_sweep_eligibility import MIGRATION

    for statement in SWEEP_RUNS_SCHEMA:
        conn.execute(statement)
    MIGRATION.up(conn)
    # A table created before the findings column existed is widened in place;
    # ALTER TABLE ADD COLUMN leaves existing rows untouched.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(sweep_runs)")}
    if "findings" not in columns:
        conn.execute("ALTER TABLE sweep_runs ADD COLUMN findings TEXT")
    conn.commit()


def _as_timestamp(value) -> Optional[str]:
    """Normalize an epoch float or ISO-8601 string into a UTC ISO-8601 string."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).isoformat()
    return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()


def _as_findings_json(findings) -> Optional[str]:
    """Serialize observe-only findings; None and empty collections stay NULL."""
    if findings is None:
        return None
    if isinstance(findings, str):
        return findings
    if not findings:
        return None
    return json.dumps(findings, default=str)


def record_sweep_run(
    conn: sqlite3.Connection,
    *,
    role: str,
    cycle_id: str,
    started_at,
    outcome: str,
    finished_at=None,
    archetype: Optional[str] = None,
    sfia_code: Optional[str] = None,
    effect_count: int = 0,
    eligible_count: Optional[int] = None,
    error: Optional[str] = None,
    findings=None,
) -> None:
    """Upsert one sweep run record, keyed on (role, cycle_id).

    ``findings`` carries observe-only output (what the cycle saw but did not
    act on) and is serialized to JSON. Findings are not effects: recording them
    never changes ``effect_count`` or the outcome.

    Idempotent per cycle so a re-entered or resumed cycle updates its own row
    instead of inflating the ledger with duplicates.
    """
    if outcome not in SWEEP_RUN_OUTCOMES:
        raise ValueError(
            f"unknown sweep run outcome {outcome!r}; expected one of {SWEEP_RUN_OUTCOMES}"
        )

    ensure_sweep_runs_schema(conn)
    conn.execute(
        """INSERT INTO sweep_runs
               (role, archetype, sfia_code, cycle_id, started_at,
                finished_at, outcome, effect_count, eligible_count, error, findings)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(role, cycle_id) DO UPDATE SET
               archetype    = excluded.archetype,
               sfia_code    = excluded.sfia_code,
               started_at   = excluded.started_at,
               finished_at  = excluded.finished_at,
               outcome      = excluded.outcome,
               effect_count = excluded.effect_count,
               eligible_count = excluded.eligible_count,
               error        = excluded.error,
               findings     = excluded.findings""",
        (
            str(role),
            archetype,
            sfia_code,
            str(cycle_id),
            _as_timestamp(started_at),
            _as_timestamp(finished_at),
            outcome,
            int(effect_count or 0),
            eligible_count,
            error,
            _as_findings_json(findings),
        ),
    )
    conn.commit()


def list_sweep_runs(
    conn: sqlite3.Connection,
    role: Optional[str] = None,
    limit: Optional[int] = None,
) -> list:
    """Return sweep run records, newest first, optionally filtered to one role."""
    ensure_sweep_runs_schema(conn)
    sql = "SELECT * FROM sweep_runs"
    params: list = []
    if role:
        sql += " WHERE role = ?"
        params.append(str(role))
    sql += " ORDER BY started_at DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return list(conn.execute(sql, params).fetchall())


def latest_sweep_run(conn: sqlite3.Connection, role: Optional[str] = None):
    """Return the most recent sweep run record, or None when there is none."""
    rows = list_sweep_runs(conn, role=role, limit=1)
    return rows[0] if rows else None


class SweepRunRecorder:
    """Effect counter handed to the body of a :func:`sweep_cycle` block."""

    def __init__(self, role: str, cycle_id: str, *, checkpoint=None) -> None:
        self.role = str(role)
        self.cycle_id = str(cycle_id)
        self.effect_count = 0
        self.findings: list = []
        self.eligible_count = None
        self._checkpoint = checkpoint

    def checkpoint(self) -> None:
        """Persist the current audit before an action changes external state."""
        if self._checkpoint is None:
            raise RuntimeError("sweep audit checkpoint requires a persisted cycle")
        self._checkpoint()

    def add_eligible_work(self, count: int = 1) -> None:
        """Record work eligible for processing, including a known empty queue."""
        self.eligible_count = (self.eligible_count or 0) + count

    def add_effects(self, count: int = 1) -> int:
        """Count effects this cycle produced; returns the running total."""
        self.effect_count += int(count)
        return self.effect_count

    def add_findings(self, findings) -> list:
        """Attach observe-only findings to this cycle's run record.

        Findings describe what the cycle saw without acting on it, so they
        deliberately do not touch the effect count or the outcome.
        """
        self.findings.extend(findings or [])
        return self.findings


@contextmanager
def sweep_cycle(
    conn: sqlite3.Connection,
    *,
    role: str,
    cycle_id: str,
    archetype: Optional[str] = None,
    sfia_code: Optional[str] = None,
    sentinel_path: Optional[str] = None,
    on_error: str = "raise",
    now=None,
) -> Iterator[SweepRunRecorder]:
    """Wrap one sweep cycle so it always leaves a run record.

    A clean cycle records ``completed`` when it reported effects and
    ``completed_without_changes`` when it did not. A failing cycle records
    ``failed`` with the error, raises a sentinel alert, and then either
    re-raises (``on_error="raise"``, the default) or logs the failure at ERROR
    (``on_error="log"``). The exception is never silently swallowed.

    The wrapper only reads the clock and writes the row — it adds no waiting of
    its own, so sweep timing is unchanged.
    """
    if on_error not in _SWEEP_ON_ERROR_MODES:
        raise ValueError(
            f"unknown on_error mode {on_error!r}; expected one of {_SWEEP_ON_ERROR_MODES}"
        )

    clock = now if callable(now) else (lambda: datetime.now(timezone.utc).timestamp())
    started_at = clock()
    def checkpoint():
        record_sweep_run(
            conn,
            role=role,
            cycle_id=cycle_id,
            archetype=archetype,
            sfia_code=sfia_code,
            started_at=started_at,
            outcome=SWEEP_OUTCOME_IN_PROGRESS,
            effect_count=recorder.effect_count,
            eligible_count=recorder.eligible_count,
            findings=recorder.findings,
        )

    recorder = SweepRunRecorder(role=role, cycle_id=cycle_id, checkpoint=checkpoint)

    try:
        yield recorder
    except BaseException as exc:  # noqa: BLE001 - recorded, alerted, then re-raised or logged
        detail = f"{type(exc).__name__}: {exc}"
        record_sweep_run(
            conn,
            role=role,
            cycle_id=cycle_id,
            archetype=archetype,
            sfia_code=sfia_code,
            started_at=started_at,
            finished_at=clock(),
            outcome=SWEEP_OUTCOME_FAILED,
            effect_count=recorder.effect_count,
            eligible_count=recorder.eligible_count,
            error=detail,
            findings=recorder.findings,
        )
        _write_sentinel_alert(
            "CRITICAL",
            SWEEP_CYCLE_FAILED_CODE,
            f"Sweep role {role} cycle {cycle_id} failed: {detail}",
            sentinel_path=sentinel_path,
        )
        if on_error == "raise":
            raise
        logger.error(
            "Sweep role %s cycle %s failed: %s", role, cycle_id, detail, exc_info=exc
        )
        return

    record_sweep_run(
        conn,
        role=role,
        cycle_id=cycle_id,
        archetype=archetype,
        sfia_code=sfia_code,
        started_at=started_at,
        finished_at=clock(),
        outcome=(
            SWEEP_OUTCOME_COMPLETED
            if recorder.effect_count > 0
            else SWEEP_OUTCOME_NO_CHANGE
        ),
        effect_count=recorder.effect_count,
        eligible_count=recorder.eligible_count,
        findings=recorder.findings,
    )


SWEEP_ROLES = ("pm", "tpm", "maintainer")


def sweep_health(conn: sqlite3.Connection, config: dict, *, now=None, mode=None) -> list[dict]:
    """Read sweep health without migrating or writing to the workspace."""
    from synlynk.autonomy import AutonomyMode, LEVEL_ORDER, get_autonomy_mode

    mode = AutonomyMode(mode) if mode is not None else get_autonomy_mode()
    mode_ceiling = {
        AutonomyMode.MANUAL: 1,
        AutonomyMode.SUPERVISED: 2,
        AutonomyMode.AUTONOMOUS: 3,
    }[mode]
    clock = datetime.now(timezone.utc).timestamp() if now is None else now
    per_sweep_hours = _extract_sla_config(config).get("per_sweep_hours") or {}
    columns = {row[1] for row in conn.execute("PRAGMA table_info(sweep_runs)")}
    agent_columns = {row[1] for row in conn.execute("PRAGMA table_info(workspace_agents)")}
    eligibility = "eligible_count" if "eligible_count" in columns else "NULL"
    results = []
    for role in SWEEP_ROLES:
        cutoff = clock - float(per_sweep_hours.get(role, DEFAULT_STAGE_HOURS)) * 3600
        runs = conn.execute(
            f"""SELECT started_at, outcome, {eligibility}
                FROM sweep_runs WHERE role = ?
                ORDER BY julianday(started_at) DESC, id DESC LIMIT 2""",
            (role,),
        ).fetchall() if columns else []
        latest = runs[0] if runs else (None, None, None)
        started, outcome, eligible = latest
        flags = []
        moment = datetime.fromisoformat(started) if started else None
        if moment is None or moment.replace(tzinfo=moment.tzinfo or timezone.utc).timestamp() < cutoff:
            flags.append("STALLED")
        if outcome == SWEEP_OUTCOME_NO_CHANGE:
            if eligible:
                flags.append("NO_CHANGE")
            if (
                len(runs) == 2
                and runs[1][1] == SWEEP_OUTCOME_NO_CHANGE
                and runs[1][2] != 0
                and eligible != 0
            ):
                flags.append("NO_CHANGE_REPEATED")
        levels = conn.execute(
            "SELECT autonomy_level FROM workspace_agents WHERE lower(role) = ?",
            (role,),
        ).fetchall() if {"role", "autonomy_level"} <= agent_columns else []
        rank = max((LEVEL_ORDER.get(row[0], 1) for row in levels), default=1)
        if rank > mode_ceiling:
            flags.append("MODE_DRIFT")
        if min(rank, mode_ceiling) > 1 and eligible and outcome == SWEEP_OUTCOME_NO_CHANGE:
            prior_effect = conn.execute(
                "SELECT 1 FROM sweep_runs WHERE role = ? AND effect_count > 0 LIMIT 1",
                (role,),
            ).fetchone()
            if prior_effect is None:
                flags.append("UNUSED_EFFECT_PERMISSION")
        results.append({
            "role": role, "last_run": started, "outcome": outcome, "flags": flags,
        })
    return results


def workspace_sweep_health(config: dict) -> list[dict]:
    """Read the current workspace ledger through a read-only connection."""
    from contextlib import closing
    from synlynk import _get_db

    with closing(_get_db(read_only=True)) as conn:
        return sweep_health(conn, config)


def format_sweep_health(row: dict) -> str:
    flags = ", ".join(row["flags"]) or "no flags"
    return (
        f"{row['role']}: last run {row['last_run'] or 'never'}, "
        f"outcome {row['outcome'] or 'unknown'} ({flags})"
    )
