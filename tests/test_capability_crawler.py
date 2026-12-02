import pytest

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
        ("acme/web", "grok"),
    ]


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
        task={"repository": "acme/api", "harness": "codex"},
        result={"status": "failed", "exit_code": 2},
    )

    assert receipt == {
        "plan_id": "crawl-123",
        "repository": "acme/api",
        "harness": "codex",
        "status": "failed",
        "exit_code": 2,
        "evidence": False,
    }
