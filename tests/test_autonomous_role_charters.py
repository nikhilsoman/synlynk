"""Tests for autonomous workspace agent role charters, wake-cycle SOPs, and policy inheritance."""
import json
import os
from pathlib import Path
import pytest

from synlynk.charters import DEFAULT_ROLE_CHARTERS, load_charter, validate_charter
from synlynk.policy import load_policy

ROLES = ["pm", "architect", "tpm", "dev", "designer", "qa", "maintainer"]


def test_all_canonical_charters_exist_and_validate():
    """Verify each canonical role charter loads and passes validation."""
    for role in ROLES:
        charter = load_charter(role)
        assert charter is not None, f"Charter for {role} failed to load"
        assert charter.role == role
        assert charter.mandate, f"Charter for {role} missing mandate"
        assert validate_charter(charter), f"Charter for {role} failed validation"


def test_charter_wake_cycle_sops_contain_governs_primitives():
    """Verify each role's wake_cycle_sop defines its autonomous GOVERNS stage."""
    pm_charter = load_charter("pm")
    pm_sop_text = " ".join(pm_charter.wake_cycle_sop).lower()
    assert "goal list" in pm_sop_text
    assert "brainstorm" in pm_sop_text
    assert "agenda" in pm_sop_text
    assert "gh issue create" in pm_sop_text
    assert "the configured owner" in pm_sop_text
    assert "/approve" in pm_sop_text
    assert "/modify" in pm_sop_text
    assert "/reject" in pm_sop_text
    assert "/hold" in pm_sop_text
    assert "not on the issue being closed" in pm_sop_text

    architect_charter = load_charter("architect")
    arch_sop_text = " ".join(architect_charter.wake_cycle_sop).lower()
    assert "spec" in arch_sop_text
    assert "plan" in arch_sop_text
    assert "gh issue create" in arch_sop_text
    assert "closed" in arch_sop_text

    tpm_charter = load_charter("tpm")
    tpm_sop_text = " ".join(tpm_charter.wake_cycle_sop).lower()
    assert "plan" in tpm_sop_text
    assert "story create" in tpm_sop_text
    assert "ready" in tpm_sop_text

    dev_charter = load_charter("dev")
    dev_sop_text = " ".join(dev_charter.wake_cycle_sop).lower()
    assert "worktree" in dev_sop_text
    assert "tdd" in dev_sop_text
    assert "pr create" in dev_sop_text

    qa_charter = load_charter("qa")
    qa_sop_text = " ".join(qa_charter.wake_cycle_sop).lower()
    assert "synlynk pr check" in qa_sop_text
    assert "merge" in qa_sop_text

    maintainer_charter = load_charter("maintainer")
    maint_sop_text = " ".join(maintainer_charter.wake_cycle_sop).lower()
    assert "worktree clean" in maint_sop_text
    assert "sentinel" in maint_sop_text


def test_policy_inheritance_schema():
    """Verify policy.json provisions for Team/Enterprise policy inheritance."""
    repo_root = Path(__file__).resolve().parent.parent
    policy = load_policy(str(repo_root))
    assert "policy_inheritance" in policy, "policy.json missing policy_inheritance block"
    inheritance = policy["policy_inheritance"]
    assert inheritance.get("mode") in ("standalone", "inherited")
    assert "immutable_enterprise_rules" in inheritance
    assert "merge_authority.can_merge" in inheritance["immutable_enterprise_rules"]
    assert "merge_authority.require_non_authoring_review" in inheritance["immutable_enterprise_rules"]


def test_charters_are_domain_agnostic():
    """Verify core charters remain strictly domain/industry agnostic."""
    prohibited_domain_keywords = ["hipaa", "pci-dss", "finra", "healthcare", "ecommerce", "banking"]
    for role in ROLES:
        charter = load_charter(role)
        full_text = f"{charter.mandate} {' '.join(charter.wake_cycle_sop)}".lower()
        for kw in prohibited_domain_keywords:
            assert kw not in full_text, f"Charter for {role} contains domain-specific keyword {kw!r}"


def test_pm_tpm_maintainer_charter_surfaces_consistent():
    """Verify PM, TPM, and MAINTAINER charters stay consistent across json, DEFAULT_ROLE_CHARTERS, and SEED_CHARTERS."""
    from synlynk.agent_cli import SEED_CHARTERS
    from synlynk.charter_schema import validate_charter as validate_seed_charter

    repo_root = Path(__file__).resolve().parent.parent

    # PM
    pm_json = json.loads((repo_root / ".synlynk" / "charters" / "pm.json").read_text(encoding="utf-8"))
    pm_default = DEFAULT_ROLE_CHARTERS["pm"]
    pm_seed = validate_seed_charter(SEED_CHARTERS["pm"])

    expected_pm_mandate = (
        "PM owns new work: create, product-market fit, analysis, fit and placement in the product, "
        "customer/user-oriented planning, market intel, cost-benefit analysis, growth/acquisition thinking, "
        "and reporting and continuous monitoring of business success factors. Intake: interactive sessions, "
        "GitHub issues tagged with the PM role, tracking of internal product metrics and external "
        "industry/domain news, and Domain Pack creation requests. Output: groomed, GOVERNS-linked stories "
        "ready for the TPM. Other roles (architect, designer, marketing, support) route new-work items to PM. "
        "PM also keeps portfolio goal alignment and the human governance gates."
    )
    assert pm_json["mandate"] == expected_pm_mandate
    assert pm_default["mandate"] == expected_pm_mandate
    assert "PM owns new work:" in SEED_CHARTERS["pm"]

    for surface in (pm_json, pm_default, pm_seed):
        assert "recommend_spec_approval" in surface["autonomous_authorities"]
        assert "approve_spec" not in surface["autonomous_authorities"]
    assert "approve_spec" not in SEED_CHARTERS["pm"]

    assert pm_json["wake_cycle_sop"] == pm_default["wake_cycle_sop"]
    assert "nikhilsoman" not in " ".join(pm_json["wake_cycle_sop"])
    assert "the configured owner" in pm_json["wake_cycle_sop"][3]

    # TPM
    tpm_json = json.loads((repo_root / ".synlynk" / "charters" / "tpm.json").read_text(encoding="utf-8"))
    tpm_default = DEFAULT_ROLE_CHARTERS["tpm"]
    tpm_seed = validate_seed_charter(SEED_CHARTERS["tpm"])

    expected_tpm_mandate = (
        "TPM is always the sole dispatcher, including review and merge dispatch. It fills every eligible lane "
        "(capacity-aware, quota-aware, event-driven) from the groomed queue produced by PM and MAINTAINER, "
        "never from raw intake. The autonomous tick is an interim stand-in and does not dispatch in the target "
        "state. It reports lane occupancy and starvation signals back to PM and MAINTAINER. It also keeps "
        "work-graph flow, task decomposition, milestone proposal packaging and release ceremony triggers, "
        "without implementing code."
    )
    assert tpm_json["mandate"] == expected_tpm_mandate
    assert tpm_default["mandate"] == expected_tpm_mandate
    assert "TPM is always the sole dispatcher" in SEED_CHARTERS["tpm"]

    for surface in (tpm_json, tpm_default, tpm_seed):
        assert surface["autonomy_level"] == "L2_GATED"
        assert "dispatch_review" in surface["autonomous_authorities"]
        assert "dispatch_merge" in surface["autonomous_authorities"]
        assert "Never dispatch from raw intake; only from the groomed queue." in surface["boundaries"]

    for surface in (tpm_json, tpm_default):
        coord = surface["coordination_pattern"]
        assert "groomed queue" in coord["intake_and_mining"].lower()
        assert coord["lane_controller"] == "capacity-aware, quota-aware, event-driven; the interim tick does not dispatch in the target state"
        assert coord["starvation_reporting"] == "report lane occupancy and starvation to PM and MAINTAINER"

    # MAINTAINER
    maint_json = json.loads((repo_root / ".synlynk" / "charters" / "maintainer.json").read_text(encoding="utf-8"))
    maint_default = DEFAULT_ROLE_CHARTERS["maintainer"]
    maint_seed = validate_seed_charter(SEED_CHARTERS["maintainer"])

    assert maint_json["mandate"] == maint_default["mandate"]
    assert "MAINTAINER owns old work: break-fix, bugs, tech debt and sustain." in maint_json["mandate"]
    assert "MAINTAINER owns old work: break-fix, bugs, tech debt and sustain." in SEED_CHARTERS["maintainer"]
    assert "sweep_runs" in maint_json["mandate"]
    assert "sweep_runs" in SEED_CHARTERS["maintainer"]

    for surface in (maint_json, maint_default, maint_seed):
        assert "release_cut" not in surface["autonomous_authorities"]
        assert "main_alignment" in surface["autonomous_authorities"]
        assert "branch_cleanup" in surface["autonomous_authorities"]
        assert "install_upgrade" in surface["autonomous_authorities"]
        assert "fleet_upgrade" in surface["autonomous_authorities"]
        assert "drift_reporting" in surface["autonomous_authorities"]
        assert len(surface["boundaries"]) >= 7
        assert any("local merged branches and zero-diff worktrees only" in b.lower() for b in surface["boundaries"])

    assert len(maint_json["wake_cycle_sop"]) == 12
    assert maint_json["wake_cycle_sop"][-1] == (
        "12. Sustain Grooming: groom tickets from synlynk report, bugs and tech debt into GOVERNS-linked stories for the TPM."
    )
    assert maint_seed["capability_grants"] == maint_json["capability_grants"]
    assert int(maint_seed["sfia_mapping"]["sfia_level"]) == 4
