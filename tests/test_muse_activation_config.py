import json
import pathlib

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
