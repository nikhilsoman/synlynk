"""Sweep-role charter contract (plan item S3).

A sweep role (pm, tpm, maintainer) drives an autonomous cycle, and the sweep
code reads the role's archetype plus its SFIA category and level rather than
any domain vocabulary. The charter loader therefore has to reject a sweep-role
charter that does not declare them, with error text that names the missing
field.

Spec: docs/superpowers/specs/2026-12-25-sweeps-operational-design.md
Plan: docs/superpowers/plans/2026-12-25-sweeps-operational.md (S3)
"""
import pytest

from synlynk.charter_schema import (
    SWEEP_ROLES,
    CharterValidationError,
    validate_charter,
)


def _charter(role: str, extra_frontmatter: str = "") -> str:
    return (
        "---\n"
        "schema_version: 1\n"
        f"role: {role}\n"
        f"description: {role} charter\n"
        "durability: durable\n"
        "tools: []\n"
        "credentials: []\n"
        f"{extra_frontmatter}"
        "---\n"
        "\n"
        "## Instructions\n"
        "Run the sweep.\n"
        "\n"
        "## Authority & Escalation\n"
        "Escalate to human authority.\n"
        "\n"
        "## Workflow Ownership\n"
        "Owns its sweep cycle.\n"
    )


_VALID_SFIA = {
    "pm": "primary_archetype: strategist\nsfia_mapping:\n  sfia_code: PROD\n  sfia_level: 5\n",
    "tpm": "primary_archetype: orchestrator\nsfia_mapping:\n  sfia_code: PGMG\n  sfia_level: 4\n",
    "maintainer": "primary_archetype: custodian\nsfia_mapping:\n  sfia_code: ITOP\n  sfia_level: 3\n",
}


def test_sweep_roles_cover_pm_tpm_and_maintainer():
    assert set(SWEEP_ROLES) == {"pm", "tpm", "maintainer"}


@pytest.mark.parametrize("role", ["pm", "tpm", "maintainer"])
def test_sweep_role_charter_missing_archetype_and_sfia_is_rejected(role):
    with pytest.raises(CharterValidationError) as exc_info:
        validate_charter(_charter(role))
    joined = "; ".join(exc_info.value.errors)
    assert f"sweep role {role!r}" in joined
    assert "primary_archetype" in joined
    assert "sfia_mapping" in joined


@pytest.mark.parametrize("role", ["pm", "tpm", "maintainer"])
def test_sweep_role_charter_with_archetype_and_sfia_passes(role):
    parsed = validate_charter(_charter(role, _VALID_SFIA[role]))
    assert parsed["primary_archetype"] in ("strategist", "orchestrator", "custodian")
    assert parsed["sfia_mapping"]["sfia_code"] in ("PROD", "PGMG", "ITOP")


def test_sweep_role_charter_missing_only_sfia_names_sfia_not_archetype():
    content = _charter("tpm", "primary_archetype: orchestrator\n")
    with pytest.raises(CharterValidationError) as exc_info:
        validate_charter(content)
    joined = "; ".join(exc_info.value.errors)
    assert "sfia_mapping" in joined
    assert "primary_archetype" not in joined


def test_sweep_role_charter_missing_only_archetype_names_archetype_not_sfia():
    content = _charter("pm", "sfia_mapping:\n  sfia_code: PROD\n  sfia_level: 5\n")
    with pytest.raises(CharterValidationError) as exc_info:
        validate_charter(content)
    joined = "; ".join(exc_info.value.errors)
    assert "primary_archetype" in joined
    assert "sfia_mapping" not in joined


def test_sweep_role_charter_missing_sfia_level_is_rejected():
    content = _charter(
        "maintainer", "primary_archetype: custodian\nsfia_mapping:\n  sfia_code: ITOP\n"
    )
    with pytest.raises(CharterValidationError) as exc_info:
        validate_charter(content)
    assert "sfia_level" in "; ".join(exc_info.value.errors)


def test_sweep_role_charter_missing_sfia_code_is_rejected():
    content = _charter("pm", "primary_archetype: strategist\nsfia_mapping:\n  sfia_level: 5\n")
    with pytest.raises(CharterValidationError) as exc_info:
        validate_charter(content)
    joined = "; ".join(exc_info.value.errors)
    assert "sfia_code" in joined
    assert "sfia_category" in joined


def test_sweep_role_charter_unknown_sfia_code_without_category_is_rejected():
    content = _charter(
        "pm", "primary_archetype: strategist\nsfia_mapping:\n  sfia_code: ZZZZ\n  sfia_level: 5\n"
    )
    with pytest.raises(CharterValidationError) as exc_info:
        validate_charter(content)
    joined = "; ".join(exc_info.value.errors)
    assert "ZZZZ" in joined
    assert "sfia_category" in joined


def test_sweep_role_charter_unknown_sfia_code_with_explicit_category_passes():
    content = _charter(
        "pm",
        "primary_archetype: strategist\nsfia_mapping:\n"
        "  sfia_code: ZZZZ\n"
        '  sfia_category: "Strategy and Architecture"\n'
        "  sfia_level: 5\n",
    )
    parsed = validate_charter(content)
    assert parsed["sfia_mapping"]["sfia_category"] == "Strategy and Architecture"


def test_non_sweep_role_charter_without_archetype_or_sfia_still_passes():
    parsed = validate_charter(_charter("dev"))
    assert parsed["role"] == "dev"
    assert "primary_archetype" not in parsed


def test_seed_charters_for_sweep_roles_satisfy_the_contract():
    from synlynk.agent_cli import SEED_CHARTERS

    for role in SWEEP_ROLES:
        parsed = validate_charter(SEED_CHARTERS[role])
        assert parsed["primary_archetype"]
        assert parsed["sfia_mapping"]["sfia_code"]
        assert parsed["sfia_mapping"]["sfia_level"]
