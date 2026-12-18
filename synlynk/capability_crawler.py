"""Deterministic planning and evidence receipts for capability crawls.

The planner is intentionally runner-agnostic: local and cloud drivers consume
the same small job specs, while the budget gate keeps calibration spend out of
the normal interactive cost ledger.
"""

from __future__ import annotations

import hashlib
import json
from itertools import product
from typing import Any, Iterable


class CrawlBudgetExceeded(ValueError):
    """Raised when the requested crawl cannot fit inside its hard budget."""


def build_crawl_plan(
    *,
    repositories: Iterable[str],
    harnesses: Iterable[str],
    estimated_cost_per_task: float,
    budget_usd: float,
    tasks_per_pair: int = 1,
) -> dict[str, Any]:
    """Build a bounded, reproducible plan striped across repo/harness pairs."""
    repos = tuple(dict.fromkeys(str(value) for value in repositories if str(value)))
    agents = tuple(dict.fromkeys(str(value) for value in harnesses if str(value)))
    if not repos or not agents:
        raise ValueError("repositories and harnesses must not be empty")
    if estimated_cost_per_task < 0 or budget_usd <= 0:
        raise ValueError("cost must be non-negative and budget must be positive")
    if tasks_per_pair < 1:
        raise ValueError("tasks_per_pair must be positive")

    pair_count = len(repos) * len(agents)
    requested = pair_count * tasks_per_pair
    if estimated_cost_per_task and requested * estimated_cost_per_task > budget_usd:
        affordable = int(budget_usd // estimated_cost_per_task)
        if affordable == 0:
            raise CrawlBudgetExceeded(
                f"requested crawl exceeds crawler budget ${budget_usd:.2f}"
            )
        requested = affordable

    tasks = []
    pairs = list(product(repos, agents)) * tasks_per_pair
    for index in range(requested):
        repo, agent = pairs[index]
        tasks.append({"task_id": f"task-{index + 1:04d}", "repository": repo, "harness": agent})

    payload = {"tasks": tasks, "estimated_cost_usd": round(requested * estimated_cost_per_task, 4)}
    plan_id = "crawl-" + hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:12]
    return {
        "plan_id": plan_id,
        "task_count": requested,
        "estimated_cost_usd": payload["estimated_cost_usd"],
        "budget_usd": round(budget_usd, 4),
        "tasks": tasks,
    }


def make_crawl_receipt(*, plan_id: str, task: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Normalize runner output; only a clean exit is empirical evidence."""
    status = str(result.get("status", "unknown"))
    exit_code = result.get("exit_code")
    return {
        "plan_id": plan_id,
        "task_id": task["task_id"],
        "repository": task["repository"],
        "harness": task["harness"],
        "status": status,
        "exit_code": exit_code,
        "evidence": status == "completed" and exit_code == 0,
    }
