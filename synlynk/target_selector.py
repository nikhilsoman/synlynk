"""Pure target-selector value layer (quota-aware scheduler T3, gh:#6184).

Eligibility + value as pure functions over a connection: reads only, never a
commit, cursor advance, or any other write, so observe mode (T6) can measure
the selector and T5 can swap call sites without a flag day.

Confidence discount: a harness estimate blends its own median toward the
pooled fleet median with weight ``min(1, n / SAMPLE_SIZE_FLOOR)``. A thin
sample keeps little weight instead of winning on a lucky observation at face
value; a missing harness imputes the fleet median exactly as before; a fully
degenerate cell (nothing observed anywhere) stays neutral. The discount
applies to capability measurements (review cycles, rework, duration, success
ratio). Cost rows are exact ledger amounts already spent, not noisy samples of
future capability, so they keep plain median imputation.
"""
import json
import logging
import sqlite3
from statistics import median

SAMPLE_SIZE_FLOOR = 5
EXPLORATION_SPEND_CAP_USD = 10.0
SCORE_COST_DIVISOR = {
    "implement": 50.0,
    "test": 50.0,
    "review": 30.0,
    "refactor": 50.0,
    "cli-plumbing": 50.0,
}
_DEFAULT_SCORE_COST_DIVISOR = 50.0
MIN_VERDICTS_FOR_SUCCESS_RATIO = 3
SCORE_WEIGHTS = {
    "success_deficit": 2.0,
    "rework": 1.0,
    "cost_time": 1.0,
}

logger = logging.getLogger(__name__)

ROUTING_OBSERVE_LOG_DDL = """
CREATE TABLE IF NOT EXISTS routing_observe_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observed_at TEXT NOT NULL DEFAULT (datetime('now')),
    task_type TEXT NOT NULL,
    eligible_harnesses TEXT NOT NULL,
    would_route_to TEXT NOT NULL,
    actual_pick TEXT NOT NULL,
    match INTEGER NOT NULL CHECK (match IN (0, 1)),
    scores TEXT
)
"""

ROUTING_OBSERVE_LOG_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS idx_routing_observe_log_task_time
    ON routing_observe_log(task_type, observed_at);
"""


def ensure_observe_table(conn: sqlite3.Connection) -> None:
    """Create the observe-only log table when it is missing (idempotent)."""
    conn.execute(ROUTING_OBSERVE_LOG_DDL)
    conn.execute(ROUTING_OBSERVE_LOG_INDEX_DDL)


def predict_best(
    conn: sqlite3.Connection,
    task_type: str,
    eligible_harnesses: list[str],
) -> str:
    """Return the harness the pure value selector would choose.

    Lowest :func:`value_score` wins; ties break toward the higher sample
    count, then alphabetically — mirroring ``LiveQueryRouter.select`` so the
    observe log compares like with like. Read-only.
    """
    if not eligible_harnesses:
        raise ValueError("eligible_harnesses must be non-empty")
    if len(eligible_harnesses) == 1:
        return eligible_harnesses[0]
    ranked = sorted(
        (
            value_score(conn, harness, task_type, eligible_harnesses),
            -sample_count(conn, harness, task_type),
            harness,
        )
        for harness in eligible_harnesses
    )
    return ranked[0][2]


def record_observe_decision(
    conn: sqlite3.Connection,
    task_type: str,
    eligible_harnesses: list[str],
    actual_pick: str,
    would_pick: str | None = None,
) -> dict:
    """Log what the selector would choose beside what dispatch chose.

    Observe-only: performs one INSERT into ``routing_observe_log`` and never
    alters the returned routing. Callers must catch and ignore errors so a
    logging failure can never block a dispatch.
    """
    if not eligible_harnesses:
        raise ValueError("eligible_harnesses must be non-empty")
    would_route_to = would_pick if would_pick is not None else predict_best(
        conn, task_type, eligible_harnesses
    )
    scores = {
        harness: value_score(conn, harness, task_type, eligible_harnesses)
        for harness in eligible_harnesses
    }
    matched = would_route_to == actual_pick
    ensure_observe_table(conn)
    conn.execute(
        "INSERT INTO routing_observe_log "
        "(task_type, eligible_harnesses, would_route_to, actual_pick, match, scores) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            task_type,
            json.dumps(list(eligible_harnesses)),
            would_route_to,
            actual_pick,
            1 if matched else 0,
            json.dumps(scores),
        ),
    )
    conn.commit()
    logger.debug(
        "routing observe task_type=%s would=%s actual=%s match=%s",
        task_type, would_route_to, actual_pick, matched,
    )
    return {
        "task_type": task_type,
        "eligible_harnesses": list(eligible_harnesses),
        "would_route_to": would_route_to,
        "actual_pick": actual_pick,
        "match": matched,
        "scores": scores,
    }


def observe_summary(
    conn: sqlite3.Connection,
    task_type: str | None = None,
) -> dict:
    """Aggregate observe-log rows into totals and a mismatch rate.

    Read-only except for ensuring the log table exists so fresh databases
    report ``{"total": 0, ...}`` instead of raising.
    """
    ensure_observe_table(conn)
    if task_type is None:
        row = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(CASE WHEN match=0 THEN 1 ELSE 0 END), 0) "
            "FROM routing_observe_log"
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(CASE WHEN match=0 THEN 1 ELSE 0 END), 0) "
            "FROM routing_observe_log WHERE task_type=?",
            (task_type,),
        ).fetchone()
    total = int(row[0] or 0)
    mismatches = int(row[1] or 0)
    return {
        "task_type": task_type,
        "total": total,
        "mismatches": mismatches,
        "matches": total - mismatches,
        "mismatch_rate": (mismatches / total) if total else 0.0,
    }


def sample_count(conn: sqlite3.Connection, harness: str, task_type: str) -> int:
    """Return measured (non-baseline-seed) rating rows for one harness cell."""
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)").fetchall()
    }
    if "task_type" not in columns:
        return 0
    source_filter = (
        " AND (signal_source IS NULL OR signal_source != 'baseline_seed')"
        if "signal_source" in columns
        else ""
    )
    row = conn.execute(
        "SELECT COUNT(*) FROM capability_ratings "
        "WHERE agent=? AND task_type=?" + source_filter,
        (harness, task_type),
    ).fetchone()
    return int(row[0]) if row else 0


def is_calibrated(conn: sqlite3.Connection, harness: str, task_type: str) -> bool:
    """Return whether a harness has enough measured samples for one task cell."""
    return sample_count(conn, harness, task_type) >= SAMPLE_SIZE_FLOOR


def _discount(
    values_by_harness: dict[str, list[float]],
    eligible_harnesses: list[str],
    label: str,
    floor: int = SAMPLE_SIZE_FLOOR,
) -> dict[str, float]:
    """Blend each harness median toward the pooled fleet median by confidence.

    Weight is sample completeness (``min(1, n / floor)``): full weight at or
    above the floor, the fleet median carrying the rest below it, and the
    fleet median alone when the harness has no values. A fully degenerate
    sub-statistic stays neutral for every harness.
    """
    pooled = [value for values in values_by_harness.values() for value in values]
    if not pooled:
        logger.debug("target selector degenerate cell substat=%s", label)
        return {harness: 0.0 for harness in eligible_harnesses}
    fleet = median(pooled)
    result = {}
    for harness in eligible_harnesses:
        values = values_by_harness.get(harness, [])
        if not values:
            result[harness] = fleet
            continue
        own = median(values)
        weight = min(1.0, len(values) / floor)
        discounted = weight * own + (1.0 - weight) * fleet
        if weight < 1.0:
            logger.debug(
                "target selector discounted cell harness=%s substat=%s "
                "value=%s (own=%s n=%d fleet=%s)",
                harness, label, discounted, own, len(values), fleet,
            )
        result[harness] = discounted
    return result


def _impute(
    values_by_harness: dict[str, list[float]],
    eligible_harnesses: list[str],
    label: str,
    task_type: str = "",
) -> dict[str, float]:
    """Median-impute a ledger-amount sub-statistic (costs are exact amounts,
    not capability measurements, so they are imputed, never discounted)."""
    observed = {h: median(values) for h, values in values_by_harness.items() if values}
    if not observed:
        logger.debug(
            "target selector degenerate cell substat=%s task_type=%s", label, task_type
        )
        return {harness: 0.0 for harness in eligible_harnesses}
    fleet = median(observed.values())
    result = {}
    for harness in eligible_harnesses:
        if harness in observed:
            result[harness] = observed[harness]
            continue
        logger.debug(
            "target selector imputed cell harness=%s substat=%s value=%s",
            harness, label, fleet,
        )
        result[harness] = fleet
    return result


def normalize(values: dict[str, float]) -> dict[str, float]:
    """Min-max normalize one sub-statistic across the eligible set."""
    low = min(values.values())
    high = max(values.values())
    if high == low:
        return {harness: 0.0 for harness in values}
    return {harness: (value - low) / (high - low) for harness, value in values.items()}


def score_components(
    conn: sqlite3.Connection,
    task_type: str,
    eligible_harnesses: list[str],
) -> dict:
    """Return raw, normalized, and success-ratio value components for one cell.

    Lower is better. Read-only: performs SELECTs and PRAGMA probes only.
    """
    try:
        cols = {
            row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)").fetchall()
        }
    except Exception:
        cols = set()

    def col_or_null(name: str) -> str:
        return name if name in cols else f"NULL AS {name}"

    if "task_type" not in cols:
        ratings = {harness: [] for harness in eligible_harnesses}
    else:
        query = (
            f"SELECT {col_or_null('pr_review_cycles')}, "
            f"{col_or_null('dispatch_rework')}, "
            f"{col_or_null('micro_rework')}, "
            f"{col_or_null('duration_vs_estimate')}, "
            f"{col_or_null('correct')} "
            f"FROM capability_ratings WHERE agent=? AND task_type=?"
        )
        ratings = {}
        for harness in eligible_harnesses:
            ratings[harness] = conn.execute(
                query,
                (harness, task_type),
            ).fetchall()

    cycles = {
        harness: [row[0] for row in rows if row[0] is not None]
        for harness, rows in ratings.items()
    }
    rework = {
        harness: [float((row[1] or 0) != 0 or (row[2] or 0) != 0) for row in rows
                if row[1] is not None or row[2] is not None]
        for harness, rows in ratings.items()
    }
    durations = {
        harness: [row[3] for row in rows if row[3] is not None]
        for harness, rows in ratings.items()
    }
    costs = {
        harness: [row[0] for row in conn.execute(
            "SELECT total_cost_usd FROM cost_entries_effective "
            "WHERE agent=? AND type_id=? AND total_cost_usd IS NOT NULL",
            (harness, task_type),
        ).fetchall()]
        for harness in eligible_harnesses
    }

    cycle_values = _discount(cycles, eligible_harnesses, "pr_review_cycles")
    rework_values = _discount(rework, eligible_harnesses, "rework")
    duration_values = _discount(durations, eligible_harnesses, "duration_vs_estimate")
    cost_values = _impute(costs, eligible_harnesses, "total_cost_usd", task_type)

    qualified_ratios = {}
    for harness, rows in ratings.items():
        verdicts = [row[4] for row in rows if row[4] is not None]
        if len(verdicts) >= MIN_VERDICTS_FOR_SUCCESS_RATIO:
            qualified_ratios[harness] = sum(v == 1 for v in verdicts) / len(verdicts)
    if qualified_ratios:
        fleet_ratio = median(qualified_ratios.values())
        success = {}
        for harness in eligible_harnesses:
            verdicts = [
                row[4] for row in ratings.get(harness, []) if row[4] is not None
            ]
            if harness in qualified_ratios:
                success[harness] = qualified_ratios[harness]
            elif not verdicts:
                success[harness] = fleet_ratio
            else:
                weight = min(1.0, len(verdicts) / MIN_VERDICTS_FOR_SUCCESS_RATIO)
                own = sum(v == 1 for v in verdicts) / len(verdicts)
                success[harness] = weight * own + (1.0 - weight) * fleet_ratio
                logger.debug(
                    "target selector discounted cell harness=%s substat=success_ratio "
                    "value=%s (own=%s n=%d fleet=%s)",
                    harness, success[harness], own, len(verdicts), fleet_ratio,
                )
    else:
        logger.debug("target selector degenerate cell substat=success_ratio")
        success = {harness: 1.0 for harness in eligible_harnesses}

    divisor = SCORE_COST_DIVISOR.get(task_type, _DEFAULT_SCORE_COST_DIVISOR)
    raw = {
        "success_deficit": {harness: 1.0 - success[harness] for harness in eligible_harnesses},
        "rework": {
            harness: cycle_values[harness] + rework_values[harness]
            for harness in eligible_harnesses
        },
        "cost_time": {
            harness: cost_values[harness] / divisor + duration_values[harness]
            for harness in eligible_harnesses
        },
    }
    normalized = {
        name: normalize(values)
        for name, values in raw.items()
    }
    return {"raw": raw, "normalized": normalized, "success_ratio": success}


def value_score(
    conn: sqlite3.Connection,
    harness: str,
    task_type: str,
    eligible_harnesses: list[str] | None = None,
) -> float:
    """Return the normalized composite deficit score for one routing cell.

    Lower is better. Read-only. ``eligible_harnesses`` is optional for callers
    inspecting one harness in isolation; routing always supplies the full cell.
    """
    eligible = eligible_harnesses or [harness]
    components = score_components(conn, task_type, eligible)
    score = sum(
        SCORE_WEIGHTS[name] * values[harness]
        for name, values in components["normalized"].items()
    )
    logger.debug(
        "target selector score cell=%s harness=%s score=%s components=%s",
        task_type, harness, score,
        {name: values[harness] for name, values in components["normalized"].items()},
    )
    return score
