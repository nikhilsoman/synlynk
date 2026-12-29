import json
from pathlib import Path

from synlynk.charters import DEFAULT_ROLE_CHARTERS, load_charter, validate_charter
from synlynk.config_schema import WORKSPACE_SCHEMA, validate


def test_workspace_schema_defines_and_validates_node_health_keys():
    for key in ("maintainer", "cycle_sla", "node_health"):
        assert key in WORKSPACE_SCHEMA["fields"]

    valid = {
        "schema_version": 1,
        "maintainer": {
            "nightly_worktree_cleanup_hour": 2,
            "stale_worktree_ttl_days": 7,
            "bookkeeping_noise_files": ["GEMINI.md", "CLAUDE.md"],
        },
        "cycle_sla": {
            "pause_on_quota_exhaustion": True,
            "per_stage_hours": {
                "goal": 24,
                "spec": 24,
                "plan": 24,
                "implement": 24,
                "review": 24,
                "merge": 24,
            },
            "breach_action": "auto_nudge",
        },
        "node_health": {
            "warn_free_pct": 20,
            "cleanup_free_pct": 15,
            "emergency_free_pct": 10,
            "daemon_log_max_mb": 20,
            "log_retention_days": 14,
        },
    }
    assert validate(valid, WORKSPACE_SCHEMA) == []

    invalid = {
        "schema_version": 1,
        "cycle_sla": {"breach_action": "invalid_mode"},
        "node_health": {"warn_free_pct": "not-an-int"},
    }
    errors = validate(invalid, WORKSPACE_SCHEMA)
    assert len(errors) >= 2


def test_workspace_schema_validates_breach_action_enum_and_bounds():
    for action in ("alert_only", "auto_nudge", "reroute_or_park"):
        doc = {
            "schema_version": 1,
            "cycle_sla": {"breach_action": action},
        }
        assert validate(doc, WORKSPACE_SCHEMA) == []

    bad_bounds = {
        "schema_version": 1,
        "maintainer": {
            "nightly_worktree_cleanup_hour": 25,
            "stale_worktree_ttl_days": -1,
            "bookkeeping_noise_files": "GEMINI.md",
        },
        "cycle_sla": {
            "pause_on_quota_exhaustion": "true",
            "per_stage_hours": {"implement": -5},
        },
        "node_health": {
            "warn_free_pct": 105,
            "cleanup_free_pct": -1,
            "emergency_free_pct": 101,
            "daemon_log_max_mb": 0,
            "log_retention_days": 0,
        },
    }
    errors = validate(bad_bounds, WORKSPACE_SCHEMA)
    assert any("nightly_worktree_cleanup_hour" in e for e in errors)
    assert any("stale_worktree_ttl_days" in e for e in errors)
    assert any("bookkeeping_noise_files" in e for e in errors)
    assert any("pause_on_quota_exhaustion" in e for e in errors)
    assert any("per_stage_hours.implement" in e for e in errors)
    assert any("warn_free_pct" in e for e in errors)
    assert any("cleanup_free_pct" in e for e in errors)
    assert any("emergency_free_pct" in e for e in errors)
    assert any("daemon_log_max_mb" in e for e in errors)
    assert any("log_retention_days" in e for e in errors)


def test_maintainer_charter_aligned_with_node_health_and_sla_extensions():
    repo_root = Path(__file__).resolve().parent.parent
    charter_path = repo_root / ".synlynk" / "charters" / "maintainer.json"
    file_charter = json.loads(charter_path.read_text(encoding="utf-8"))
    default_charter = DEFAULT_ROLE_CHARTERS["maintainer"]

    expected_authorities = {
        "worktree_cleanup",
        "policy_sync",
        "sentinel_triage",
        "nightly_worktree_hygiene",
        "cycle_sla_enforcement",
        "node_disk_health",
        "main_alignment",
        "branch_cleanup",
        "install_upgrade",
        "fleet_upgrade",
        "drift_reporting",
    }
    assert expected_authorities.issubset(set(file_charter["autonomous_authorities"]))
    assert expected_authorities.issubset(set(default_charter["autonomous_authorities"]))
    assert "release_cut" not in file_charter["autonomous_authorities"]
    assert "release_cut" not in default_charter["autonomous_authorities"]
    assert file_charter["autonomous_authorities"] == default_charter["autonomous_authorities"]
    assert file_charter["wake_cycle_sop"] == default_charter["wake_cycle_sop"]
    assert file_charter["mandate"] == default_charter["mandate"]
    assert file_charter["escalation_triggers"] == default_charter["escalation_triggers"]
    assert file_charter["boundaries"] == default_charter["boundaries"]
    assert file_charter["capability_grants"] == default_charter["capability_grants"]
    assert file_charter["primary_archetype"] == default_charter["primary_archetype"] == "custodian"
    assert file_charter["sfia_mapping"] == default_charter["sfia_mapping"]
    assert "harness_bindings" not in default_charter

    sop_text = " ".join(file_charter["wake_cycle_sop"]).lower()
    assert "worktree clean" in sop_text
    assert "sentinel" in sop_text
    assert "quarantine" in sop_text or "hygiene" in sop_text
    assert "cycle sla" in sop_text
    assert "disk" in sop_text or "node health" in sop_text
    assert "sustain grooming" in sop_text

    loaded = load_charter("maintainer")
    assert validate_charter(loaded)
