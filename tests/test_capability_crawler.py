import pytest
from itertools import product

from synlynk.capability_crawler import (
    CrawlBudgetExceeded,
    build_crawl_plan,
    make_crawl_receipt,
)


def test_build_crawl_plan_stripes_repositories_across_harnesses_with_budget_cap():
    plan = build_crawl_plan(
        repositories=["acme/api", "acme/web"],
        harnesses=["codex", "grok"],
        estimated_cost_per_task=0.40,
        budget_usd=1.00,
        tasks_per_pair=2,
    )

    assert plan["task_count"] == 2
    assert plan["estimated_cost_usd"] == 0.80
    assert [(t["repository"], t["harness"]) for t in plan["tasks"]] == [
        ("acme/api", "codex"),
        ("acme/api", "grok"),
    ]


@pytest.mark.parametrize("size", [2, 3])
def test_build_crawl_plan_covers_full_product(size):
    repositories = [f"repo-{i}" for i in range(size)]
    harnesses = [f"harness-{i}" for i in range(size)]
    plan = build_crawl_plan(
        repositories=repositories, harnesses=harnesses,
        estimated_cost_per_task=0.1, budget_usd=10, tasks_per_pair=2,
    )
    pairs = [(task["repository"], task["harness"]) for task in plan["tasks"]]
    assert set(pairs) == set(product(repositories, harnesses))
    assert len(pairs) == size * size * 2


@pytest.mark.parametrize("budget", [0, -1])
def test_build_crawl_plan_rejects_nonpositive_budget_with_zero_estimate(budget):
    with pytest.raises(ValueError, match="budget"):
        build_crawl_plan(repositories=["repo"], harnesses=["codex"],
                         estimated_cost_per_task=0, budget_usd=budget)


def test_build_crawl_plan_rejects_a_plan_that_would_exceed_the_budget():
    with pytest.raises(CrawlBudgetExceeded, match="exceeds crawler budget"):
        build_crawl_plan(
            repositories=["acme/api"],
            harnesses=["codex"],
            estimated_cost_per_task=1.01,
            budget_usd=1.00,
        )


def test_make_crawl_receipt_is_auditable_and_does_not_claim_success_without_results():
    receipt = make_crawl_receipt(
        plan_id="crawl-123",
        task={"task_id": "task-0001", "repository": "acme/api", "harness": "codex"},
        result={"status": "failed", "exit_code": 2},
    )

    assert receipt == {
        "plan_id": "crawl-123",
        "task_id": "task-0001",
        "repository": "acme/api",
        "harness": "codex",
        "status": "failed",
        "exit_code": 2,
        "evidence": False,
    }
    successful = make_crawl_receipt(
        plan_id="crawl-123",
        task={"task_id": "task-0001", "repository": "acme/api", "harness": "codex"},
        result={"status": "completed", "exit_code": 0},
    )
    assert successful["evidence"] is True
    assert successful["task_id"] == "task-0001"
