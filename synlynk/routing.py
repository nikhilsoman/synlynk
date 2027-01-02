"""Live capability-based routing for agent="auto" dispatches.

Ranks eligible harnesses (the primary + fallback list already configured in
policy.json's overrides.dev_authority.task_allocation[task_type]) using
capability_ratings/cost_entries once a harness has >=SAMPLE_SIZE_FLOOR
samples for the task type; round-robins across the eligible set below that
floor instead of defaulting to one hardcoded harness.

See docs/superpowers/specs/2026-11-18-harness-routing-manifest-mechanics-design.md
Section 2.
"""
import logging
import sqlite3
import json
from pathlib import Path
from typing import Optional

from synlynk.gateway import (
    gateway_from_discovery_source,
    resolve_gateway,
    resolve_target_key,
    target_key,
)
from synlynk.target_selector import (
    EXPLORATION_SPEND_CAP_USD,
    MIN_VERDICTS_FOR_SUCCESS_RATIO,
    SAMPLE_SIZE_FLOOR,
    SCORE_COST_DIVISOR,
    SCORE_WEIGHTS,
    _DEFAULT_SCORE_COST_DIVISOR,
    is_calibrated as _selector_is_calibrated,
    normalize as _normalize_values,
    sample_count as _selector_sample_count,
    score_components as _selector_score_components,
    value_score as _selector_value_score,
)

# Exact keys of overrides.dev_authority.task_allocation in .synlynk/policy.json.
TASK_ALLOCATION_VOCABULARY = frozenset({
    "calibration",
    "implement",
    "test",
    "css",
    "templates",
    "content",
    "subpages",
    "canvas",
    "js",
    "infra",
    "refactor",
    "cli-plumbing",
    "review",
    "gh_write",
    "pm",
    "brainstorm",
    "architecture-review",
    "deploy",
})


def valid_task_types(policy_path: Optional[str] = None) -> frozenset[str]:
    """Return the allowed task_type vocabulary from policy.json's task_allocation."""
    candidates = []
    if policy_path is not None:
        candidates.append(Path(policy_path))
    else:
        candidates.append(Path(".synlynk/policy.json"))
        candidates.append(Path(__file__).resolve().parent.parent / ".synlynk" / "policy.json")

    for candidate in candidates:
        try:
            policy = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            continue
        if not isinstance(policy, dict):
            continue
        allocation = (
            (policy.get("overrides") or {})
            .get("dev_authority", {})
            .get("task_allocation")
        )
        if not isinstance(allocation, dict) or not allocation:
            allocation = (policy.get("dev_authority") or {}).get("task_allocation")
        if isinstance(allocation, dict) and allocation:
            return frozenset(str(key) for key in allocation.keys() if key)
    return TASK_ALLOCATION_VOCABULARY
SUB_FLOOR_GUARDED_TASK_TYPES = frozenset({"deploy", "infra", "architecture-review"})


def sub_floor_exploration_mode(policy_path: str = ".synlynk/policy.json") -> str:
    """Return the blast-radius guard mode, defaulting closed to ``observe``.

    The mode follows the existing policy gate convention: invalid, missing, or
    malformed policy values are non-blocking until an operator explicitly
    opts into enforcement.
    """
    try:
        with open(policy_path, encoding="utf-8") as handle:
            policy = json.load(handle)
        mode = (policy.get("overrides") or {}).get("sub_floor_exploration_mode")
        return mode if mode in ("observe", "enforce") else "observe"
    except (OSError, TypeError, ValueError):
        return "observe"


logger = logging.getLogger(__name__)


def muse_eligible(task_type: str, policy_path: str = ".synlynk/policy.json") -> bool:
    """Return whether policy permits Muse as a binding candidate for a task."""
    if task_type not in {"implement", "test", "gh_write"}:
        return False
    try:
        with open(policy_path, encoding="utf-8") as handle:
            policy = json.load(handle)
        allocation = policy["overrides"]["dev_authority"]["task_allocation"][task_type]
        candidates = [allocation.get("harness"), *allocation.get("fallback", [])]
        if "muse" not in candidates:
            return False
        if task_type == "gh_write":
            return bool(policy["capability_policy"]["eligibility"]["muse"]["can_gh_write"])
        return True
    except (OSError, KeyError, TypeError, ValueError):
        return False


def _sample_count(conn: sqlite3.Connection, harness: str, task_type: str) -> int:
    """Delegate to the pure selector (quota-aware scheduler T3, gh:#6184)."""
    return _selector_sample_count(conn, harness, task_type)


class LiveQueryRouter:
    """Selects one harness from an eligible set for a task type."""

    def __init__(self):
        self.last_selection = {
            "harness": None,
            "task_type": None,
            "sub_floor": False,
        }

    def select(self, eligible_harnesses: list[str], task_type: str, db_conn: sqlite3.Connection) -> str:
        if not eligible_harnesses:
            raise ValueError("eligible_harnesses must be non-empty")
        if len(eligible_harnesses) == 1:
            self.last_selection = {
                "harness": eligible_harnesses[0],
                "task_type": task_type,
                "sub_floor": False,
            }
            return eligible_harnesses[0]

        samples = {h: self._sample_count(db_conn, h, task_type) for h in eligible_harnesses}
        below_floor = [
            h for h in eligible_harnesses
            if not is_calibrated(h, task_type, db_conn)
        ]
        if below_floor:
            picked = self._round_robin(db_conn, task_type, below_floor)
            self.last_selection = {
                "harness": picked,
                "task_type": task_type,
                "sub_floor": True,
            }
            return picked

        scored = [
            (self._score(db_conn, h, task_type, eligible_harnesses), -samples[h], h)
            for h in eligible_harnesses
        ]
        scored.sort()  # lowest score first, then higher sample_count (more negative), then alphabetical
        picked = scored[0][2]
        self.last_selection = {
            "harness": picked,
            "task_type": task_type,
            "sub_floor": False,
        }
        return picked

    def _sample_count(self, conn: sqlite3.Connection, harness: str, task_type: str) -> int:
        return _sample_count(conn, harness, task_type)

    def _score(
        self,
        conn: sqlite3.Connection,
        harness: str,
        task_type: str,
        eligible_harnesses: Optional[list[str]] = None,
    ) -> float:
        """Return the normalized composite deficit score for one routing cell.

        Lower is better. Delegates to the pure selector (quota-aware scheduler
        T3, gh:#6184); ``eligible_harnesses`` is optional for callers
        inspecting one harness in isolation; routing always supplies the full
        cell.
        """
        return _selector_value_score(conn, harness, task_type, eligible_harnesses)

    def _score_components(
        self,
        conn: sqlite3.Connection,
        task_type: str,
        eligible_harnesses: list[str],
    ) -> dict:
        """Delegate to the pure selector (quota-aware scheduler T3, gh:#6184)."""
        return _selector_score_components(conn, task_type, eligible_harnesses)

    @staticmethod
    def _normalize(values: dict[str, float]) -> dict[str, float]:
        """Delegate to the pure selector (quota-aware scheduler T3, gh:#6184)."""
        return _normalize_values(values)

    def _round_robin(self, conn: sqlite3.Connection, task_type: str, eligible_harnesses: list[str]) -> str:
        eligible_harnesses = [
            harness for harness in eligible_harnesses
            if self._exploration_spend(conn, harness, task_type) < EXPLORATION_SPEND_CAP_USD
        ]
        if not eligible_harnesses:
            raise ValueError(
                f"exploration spend cap reached for every sub-floor harness in {task_type!r}"
            )
        row = conn.execute(
            "SELECT cursor FROM routing_rotation_state WHERE task_type=?", (task_type,)
        ).fetchone()
        cursor = row[0] if row else 0
        picked = eligible_harnesses[cursor % len(eligible_harnesses)]
        if getattr(self, "_persist_rotation", True):
            spend = self._exploration_spend(conn, picked, task_type)
            state_cols = {row[1] for row in conn.execute("PRAGMA table_info(routing_rotation_state)")}
            try:
                if "exploration_spend_usd" in state_cols:
                    conn.execute(
                        "INSERT INTO routing_rotation_state "
                        "(task_type, cursor, exploration_spend_usd, updated_at) "
                        "VALUES (?, ?, ?, datetime('now')) "
                        "ON CONFLICT(task_type) DO UPDATE SET cursor=excluded.cursor, "
                        "exploration_spend_usd=excluded.exploration_spend_usd, "
                        "updated_at=excluded.updated_at",
                        (task_type, cursor + 1, spend),
                    )
                else:
                    conn.execute(
                        "INSERT INTO routing_rotation_state (task_type, cursor, updated_at) "
                        "VALUES (?, ?, datetime('now')) "
                        "ON CONFLICT(task_type) DO UPDATE SET cursor=excluded.cursor, updated_at=excluded.updated_at",
                        (task_type, cursor + 1),
                    )
                conn.commit()
            except sqlite3.OperationalError as exc:
                if "readonly" not in str(exc).lower():
                    raise
        return picked

    @staticmethod
    def _exploration_spend(conn: sqlite3.Connection, harness: str, task_type: str) -> float:
        row = conn.execute(
            "SELECT COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective "
            "WHERE agent=? AND type_id=? AND total_cost_usd IS NOT NULL",
            (harness, task_type),
        ).fetchone()
        return float(row[0] or 0.0) if row else 0.0


def is_calibrated(harness: str, task_type: str, conn: sqlite3.Connection) -> bool:
    """Return whether a harness has enough measured samples for one task cell."""
    return _selector_is_calibrated(conn, harness, task_type)
