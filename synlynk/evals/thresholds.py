"""Audited thresholds, floors, and score formula constants for Phase 1 evals.

Defaults match section 5 of docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md.
No eval code flips modes or modifies thresholds automatically.
"""

from __future__ import annotations

# Empirical Capability Assessment Policy floor (spec section 4.2 & 4.3).
CAPABILITY_MIN_MERGED_SAMPLES: int = 5

# Gate promotion / demotion floors & bars (spec section 5).
GATE_MIN_MATURE_VERDICTS: int = 20
GATE_MIN_VERDICT_SPAN_DAYS: float = 14.0
GATE_FOLLOWUP_DAYS: int = 14
GATE_MAX_FALSE_BLOCK_RATE: float = 0.05
GATE_MAX_ESCAPE_RATE: float = 0.02
GATE_DEMOTE_ESCAPE_RATE: float = 0.04  # Strictly above 4% triggers demotion.

# Sweep / role promotion / demotion floors & bars (spec section 5 & Task 3).
ROLE_CYCLE_GRANULARITY: str = "utc_day"
ROLE_MIN_CYCLES: int = 10
ROLE_MIN_PRECISION: float = 0.80
ROLE_MAX_REWORK_RATE: float = 0.10
ROLE_DEMOTE_REVERT_RATE: float = 0.10  # Strictly above 10% triggers demotion.
ROLE_DEFAULT_SPEND_CAP_USD: float | None = None

# Rolling window monitor shift detection (spec section 4.3 & Task 4).
MONITOR_MIN_SAMPLES_PER_WINDOW: int = 5
SHIFT_RELATIVE_BAND: float = 0.25
SHIFT_MIN_ABS_SECONDS: float = 60.0
LOOP_SHARE_SHIFT_BAND: float = 0.15
CHANGE_ATTRIBUTION_LOOKBACK_DAYS: int = 7

# Metric-health floors (spec section 3, 4.2, Task 3).
METRIC_MIN_ROWS: int = 5
METRIC_MIN_NON_NULL_RATE: float = 0.50
METRIC_MIN_NON_ZERO_RATE: float = 0.05
METRIC_MAX_STALENESS_DAYS: float = 14.0

# Audited formula for rsi_evaluations.calculated_score (spec section 4.3 & Task 4):
# accepted proposals minus rework, per dollar, clamped to [0.0, 1.0].
CALCULATED_SCORE_FORMULA: str = (
    "clamp((proposals_accepted - rework_count) / actual_cost_usd, 0.0, 1.0)"
)


def calculate_cycle_score(
    proposals_accepted: int,
    rework_count: int,
    actual_cost_usd: float,
) -> float:
    """Compute ``calculated_score`` in [0.0, 1.0] per ``CALCULATED_SCORE_FORMULA``."""
    net = float(proposals_accepted) - float(rework_count)
    cost = float(actual_cost_usd or 0.0)
    if cost <= 0.0:
        return 1.0 if net > 0.0 else 0.0
    raw = net / cost
    if raw <= 0.0:
        return 0.0
    if raw >= 1.0:
        return 1.0
    return round(raw, 6)
