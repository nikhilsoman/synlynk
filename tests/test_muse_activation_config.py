import json
import pathlib

import pytest

from synlynk import _constants, capability_probe
from synlynk.harness_manifest import discover_and_validate


ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_muse_billing_entry_is_subscription_8_dollars():
    billing = json.loads((ROOT / ".synlynk" / "billing.json").read_text())

    muse = billing["harness_billing"]["muse"]

    assert muse["payment_mode"] == "subscription"
    assert muse["monthly_base_fee_usd"] == 8.0
    assert muse["projected_monthly_tokens"] == 10_000_000
    assert muse["allow_extra_usage"] is False


def test_muse_billing_entry_passes_manifest_preflight(tmp_path, monkeypatch):
    billing = (ROOT / ".synlynk" / "billing.json").read_text()
    config_dir = tmp_path / ".synlynk"
    config_dir.mkdir()
    (config_dir / "billing.json").write_text(billing)
    monkeypatch.chdir(tmp_path)

    manifest = discover_and_validate("muse")

    assert manifest["harness"] == "muse"


def test_muse_baseline_allows_gh_write_and_verifier_role():
    base = _constants.HARNESS_CAPABILITY_BASELINES["muse"]

    assert base["can_gh_write"] is True
    assert base["roles"] == ["builder", "verifier"]


def test_muse_is_last_in_gh_write_priority():
    assert _constants.GH_WRITE_HARNESS_PRIORITY[-1] == "muse"
    assert _constants.GH_WRITE_HARNESS_PRIORITY[:4] == (
        "codex",
        "grok",
        "claude",
        "agy",
    )


def test_muse_gh_write_capability_true_but_review_not_binding():
    caps = capability_probe.HARNESS_CAPABILITY_PROFILES["muse"]

    assert caps[capability_probe.CAP_GH_WRITE] is True
    assert caps[capability_probe.CAP_REVIEW] is False


def test_policy_marks_muse_gh_write_eligible_but_uncalibrated():
    policy = json.loads((ROOT / ".synlynk" / "policy.json").read_text())
    capability_policy = policy["capability_policy"]
    task_allocation = policy["overrides"]["dev_authority"]["task_allocation"]

    assert capability_policy["eligibility"]["muse"]["can_gh_write"] is True
    assert "muse" in capability_policy["not_yet_calibrated"]
    assert "muse" in task_allocation["gh_write"]["fallback"]
    assert "muse" not in task_allocation["review"].get("fallback", [])


MERGE_TASKS = [
    ("pr_merge", "Merge PR 5826 with squash"),
    ("gh_write", "gh pr merge 5826 --squash"),
    (None, "please merge pull request 5826 once CI is green"),
    # Phrasings found by the second independent review of #5826.
    (None, "merge the PR 5826"),
    (None, "merge the pull request"),
    (None, "merge this PR when CI is green"),
    ("gh_write", "squash and merge PR 5826"),
    (None, "squash and merge it"),
    (None, "land the PR 5826"),
    (None, "land PR 5826"),
    (None, "Merge PRs 5826 and 5827"),
    # Phrasings found by the third independent review of #5826. A phrase list
    # is never complete, so the gate fails closed on merge/approve intent.
    (None, "merge #5826"),
    (None, "please merge it"),
    (None, "go ahead and merge"),
    (None, "rebase and merge"),
    (None, "close and merge"),
    (None, "enable auto merge"),
    (None, "enable auto-merge"),
    (None, "auto-merge"),
    (None, "merge when CI is green"),
    (None, "the PR should be merged"),
    (None, "get this PR merged"),
    (None, "merging the PR"),
    (None, "merge of the PR 5826"),
    (None, "merge the pull-request"),
    (None, "Land #5826"),
    (None, "land the change"),
    (None, "perform a squash merge"),
    (None, "perform a squash-merge"),
    # Binding review/approval is also review-authority work.
    (None, "review PR 5826"),
    (None, "gh pr review --approve"),
    (None, "approve the PR 5826"),
    (None, "approve pull request #12"),
    (None, "request changes on PR 5826"),
]


@pytest.mark.parametrize("task_type,task", MERGE_TASKS)
def test_merge_work_requires_review_capability(task_type, task):
    required = capability_probe.infer_task_required_capabilities(
        task, task_type=task_type
    )

    assert capability_probe.CAP_REVIEW in required


@pytest.mark.parametrize("task_type,task", MERGE_TASKS)
def test_muse_is_never_selected_for_merge_work(task_type, task):
    # Muse is shadow/advisory-only for review and merge (owner decision
    # 2026-12-10). It must not win a merge by being gh_write-capable.
    chosen = capability_probe.resolve_capable_dispatch_harness(
        "muse", task, task_type=task_type
    )
    assert chosen != "muse"

    with pytest.raises(capability_probe.IncompatibleHarnessCapabilityError):
        capability_probe.resolve_capable_dispatch_harness(
            "muse", task, task_type=task_type, force_agent=True
        )


def test_muse_still_handles_ordinary_gh_write_work():
    # The merge guard must not undo activation: Muse stays at par for
    # non-merge GitHub writes such as opening a PR.
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "gh pr create --fill", task_type="gh_write", force_agent=True
        )
        == "muse"
    )
    assert capability_probe.CAP_REVIEW not in (
        capability_probe.infer_task_required_capabilities(
            "gh pr create --fill", task_type="gh_write"
        )
    )


@pytest.mark.parametrize("task_type,task", MERGE_TASKS)
def test_gate_covers_everything_dispatch_treats_as_merge_or_review(task_type, task):
    # Whatever dispatch will verify as a merged PR or a posted review must be
    # gated on review capability. The gate may be broader (fail closed) but
    # never narrower, or the two classifiers can drift apart again.
    from synlynk import dispatch

    if task_type in (None, "gh_write"):
        expected = dispatch._gh_write_expectation(task, task_type)
        if expected in {"merged", "review_posted"}:
            assert capability_probe.CAP_REVIEW in (
                capability_probe.infer_task_required_capabilities(
                    task, task_type=task_type
                )
            )


@pytest.mark.parametrize("task_type,task", MERGE_TASKS)
def test_strict_merge_regex_is_inside_the_gate(task_type, task):
    # MERGE_TASK_RE (dispatch's delivery-effect classifier) is a subset of the
    # authority gate: anything it matches must be gated.
    if capability_probe.MERGE_TASK_RE.search(task):
        assert capability_probe.AUTHORITY_ACTION_RE.search(task)


@pytest.mark.parametrize(
    "task",
    [
        "gh pr create --fill",
        "open a PR for the catalog fix",
        "write a test for the catalog reader",
        "the merge conflict in models.py needs resolving",
        "fix the merge conflict",
        "implement the approved spec for the catalog reader",
        "build the landing page",
        "comment on PR 12",
        "review the diff of this function and simplify it",
        "implement the catalog reader, then open a pull request",
    ],
)
def test_ordinary_work_is_not_treated_as_a_merge(task):
    assert not capability_probe.AUTHORITY_ACTION_RE.search(task)
    assert capability_probe.CAP_REVIEW not in (
        capability_probe.infer_task_required_capabilities(task, task_type="gh_write")
    )
