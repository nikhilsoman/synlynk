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


def test_muse_gh_write_capability_true_and_review_allowed_by_owner_exception():
    caps = capability_probe.HARNESS_CAPABILITY_PROFILES["muse"]

    assert caps[capability_probe.CAP_GH_WRITE] is True
    # Owner exception 2026-12-23 (gh:#5900): forced review dispatch to muse allowed.
    assert caps[capability_probe.CAP_REVIEW] is True


def test_policy_records_scoped_muse_calibration_override():
    policy = json.loads((ROOT / ".synlynk" / "policy.json").read_text())
    capability_policy = policy["capability_policy"]
    task_allocation = policy["overrides"]["dev_authority"]["task_allocation"]

    assert capability_policy["eligibility"]["muse"]["can_gh_write"] is True
    assert "muse" not in capability_policy["not_yet_calibrated"]
    override = capability_policy["calibration_overrides"]["muse"]
    assert set(override["scope"]) == {"implement", "test", "gh_write"}
    assert override["review_excluded"] is True
    assert "muse" in task_allocation["gh_write"]["fallback"]
    assert "muse" not in task_allocation["review"].get("fallback", [])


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


@pytest.mark.parametrize("task_type", ["review", "pr_review", "pr_merge"])
def test_typed_review_and_merge_work_is_never_auto_routed_to_muse(monkeypatch, task_type):
    monkeypatch.chdir(ROOT)
    chosen = capability_probe.resolve_capable_dispatch_harness(
        "muse", "do the thing", task_type=task_type
    )
    assert chosen != "muse"


@pytest.mark.parametrize("task_type", ["review", "pr_review"])
def test_forced_review_dispatch_to_muse_is_allowed_by_owner_exception(monkeypatch, task_type):
    # Owner exception 2026-12-23 (gh:#5900): an explicit forced dispatch may target
    # muse for review work; only auto-routing keeps excluding it.
    monkeypatch.chdir(ROOT)
    assert capability_probe.resolve_capable_dispatch_harness(
        "muse", "do the thing", task_type=task_type, force_agent=True
    ) == "muse"


def test_forced_pr_merge_dispatch_to_muse_is_still_denied(monkeypatch):
    # The 2026-12-23 owner exception only grants CAP_REVIEW to muse. pr_merge
    # requires the narrower CAP_MERGE_AUTHORITY, which muse's profile withholds,
    # so a forced merge dispatch must still raise rather than silently route to
    # muse the way a forced review/pr_review dispatch now can.
    monkeypatch.chdir(ROOT)
    with pytest.raises(capability_probe.IncompatibleHarnessCapabilityError):
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "do the thing", task_type="pr_merge", force_agent=True
        )


def test_untyped_github_write_work_is_not_auto_routed_to_muse(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "gh pr create --fill"
        )
        != "muse"
    )
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "do the work", requires_gh_write=True
        )
        != "muse"
    )


def test_untyped_ordinary_work_still_routes_to_muse(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "implement the catalog reader and add tests"
        )
        == "muse"
    )


def _write_tmp_policy(tmp_path, capability_policy):
    config_dir = tmp_path / ".synlynk"
    config_dir.mkdir(exist_ok=True)
    (config_dir / "policy.json").write_text(
        json.dumps({"capability_policy": capability_policy})
    )


def test_clearing_the_policy_key_lifts_the_restriction(tmp_path, monkeypatch):
    _write_tmp_policy(tmp_path, {"shadow_only_harnesses": []})
    monkeypatch.chdir(tmp_path)
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "gh pr create --fill"
        )
        == "muse"
    )

    _write_tmp_policy(tmp_path, {"not_yet_calibrated": ["muse"]})
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "gh pr create --fill"
        )
        != "muse"
    )


def test_policy_declares_muse_shadow_only():
    policy = json.loads((ROOT / ".synlynk" / "policy.json").read_text())

    assert policy["capability_policy"]["shadow_only_harnesses"] == ["muse"]


@pytest.mark.parametrize(
    "raw",
    ["[]", "null", "42", '"muse"', "{not json", '{"capability_policy": []}',
     '{"capability_policy": {"shadow_only_harnesses": "muse"}}'],
)
def test_malformed_policy_falls_back_to_the_fail_closed_default(
    tmp_path, monkeypatch, raw
):
    config_dir = tmp_path / ".synlynk"
    config_dir.mkdir()
    (config_dir / "policy.json").write_text(raw)
    monkeypatch.chdir(tmp_path)

    assert capability_probe._shadow_only_harnesses() == frozenset({"muse"})
    assert (
        capability_probe.resolve_capable_dispatch_harness(
            "muse", "gh pr create --fill"
        )
        != "muse"
    )


def test_policy_lookup_walks_up_from_a_nested_directory(tmp_path, monkeypatch):
    _write_tmp_policy(tmp_path, {"shadow_only_harnesses": ["muse", " Grok "]})
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)

    assert capability_probe._shadow_only_harnesses() == frozenset({"muse", "grok"})


def test_no_policy_file_anywhere_uses_the_fail_closed_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert capability_probe._shadow_only_harnesses() == frozenset({"muse"})
