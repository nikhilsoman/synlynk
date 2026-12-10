"""Shadow-mode review bookkeeping for harnesses not yet trusted as binding reviewers.

A shadow review records what an untrusted harness (today: muse) *would* have
decided on a PR, alongside the binding reviewer's verdict. Shadow signals
never feed routing; they only inform the upgrade decision once enough
evidence accumulates.
"""
from __future__ import annotations

import re
import statistics
from typing import Optional

SHADOW_PREFIX = "SHADOW (muse):"
VERDICTS = ("WOULD-APPROVE", "WOULD-REQUEST-CHANGES", "WOULD-MERGE", "WOULD-NOT-MERGE")
_VERDICT_RE = re.compile(r"^VERDICT:\s*(WOULD-APPROVE|WOULD-REQUEST-CHANGES|WOULD-MERGE|WOULD-NOT-MERGE)\s*$",
                         re.MULTILINE)

MIN_REVIEWS = 10
MIN_DISTINCT_PRS = 5
MIN_AGREEMENT = 0.90
MAX_MEDIAN_COST = 3.0
PER_JOB_CAP = 3.0
WEEKLY_CAP = 25.0
MAX_CONSECUTIVE_FAILURES = 2


def parse_shadow_verdict(body: str) -> Optional[str]:
    match = _VERDICT_RE.search(body or "")
    return match.group(1) if match else None


def agrees(muse: str, binding: str) -> bool:
    return (muse, binding) in {
        ("WOULD-APPROVE", "APPROVE"),
        ("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES"),
    }


def is_false_approval(muse: str, binding: str) -> bool:
    return muse == "WOULD-APPROVE" and binding == "REQUEST_CHANGES"


def upgrade_decision(rows: list, cap_hit: bool = False) -> dict:
    """rows: resolved shadow reviews (dicts with pr_number, agreement, false_approval, cost_usd, resolved_at)."""
    ordered = sorted(rows, key=lambda r: r["resolved_at"])
    reset_at = None
    for r in ordered:
        if r["false_approval"]:
            reset_at = r["resolved_at"]
    window = [r for r in ordered if reset_at is None or r["resolved_at"] > reset_at]
    distinct = len({r["pr_number"] for r in window})
    agreement = (sum(r["agreement"] for r in window) / len(window)) if window else 0.0
    median_cost = statistics.median(r["cost_usd"] for r in window) if window else 0.0
    eligible = (len(window) >= MIN_REVIEWS and distinct >= MIN_DISTINCT_PRS
                and agreement >= MIN_AGREEMENT and median_cost <= MAX_MEDIAN_COST)
    status = "eligible" if eligible else ("insufficient evidence" if cap_hit else "not yet")
    return {"eligible": eligible, "status": status, "reviews": len(window), "distinct_prs": distinct,
            "agreement": agreement, "median_cost": median_cost, "window_reset_at": reset_at}


def shadow_budget_ok(week_spend: float, job_estimate: float, consecutive_failures: int) -> bool:
    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
        return False
    if job_estimate > PER_JOB_CAP:
        return False
    return week_spend + job_estimate <= WEEKLY_CAP
