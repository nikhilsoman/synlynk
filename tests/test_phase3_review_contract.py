from pathlib import Path


ROOT = Path(__file__).parents[1]
SPEC = (ROOT / "docs/superpowers/specs/2026-11-17-harness-parity-phase3-mechanics-design.md").read_text()
PLAN = (ROOT / "docs/superpowers/plans/2026-11-17-harness-parity-phase3-mechanics.md").read_text()


def test_phase2_calibration_overlay_is_preserved_in_spec_and_plan():
    for document in (SPEC, PLAN):
        assert "25-task" in document
        assert "round-robin" in document
        assert "sparse-cell" in document
        assert "fold" in document and "back" in document
        assert "canaried overlay" in document
        assert "PM-approved" in document


def test_muse_rate_is_verified_and_mcp_failures_are_validation_failures():
    assert "placeholder" not in SPEC.lower()
    assert "verified billing source" in SPEC.lower()
    assert "last_validation.passed: false" in PLAN
    assert "mcp" in PLAN.lower()
    assert "failure" in PLAN.lower()


def test_local_reroute_plan_names_production_paths_and_executable_regressions():
    assert "cmd_dispatch" in PLAN
    assert "_infer_dispatch_defaults" in PLAN
    assert "synlynk jobs" in PLAN
    assert "synlynk status" in PLAN
    assert "tests/test_dispatch_local_reroute.py" in PLAN
    assert "tests/test_infer_dispatch_defaults_routing.py" in PLAN
    assert "test_" in PLAN[PLAN.index("## Task 10") : PLAN.index("## Task 12")]


def test_rejection_site_audit_requires_same_pr_remediation():
    section = PLAN[PLAN.index("## Task 12") :]
    assert "last_validation.passed: false" in section
    assert "same-PR" in section
    assert "must be fixed" in section
