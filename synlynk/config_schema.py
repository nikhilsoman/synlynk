"""Minimal, stdlib-only schema validation for .synlynk/config.json and policy.json.

No jsonschema dependency (pyproject.toml declares dependencies=[]). The key
set in both files is small and known, so a hand-rolled type/required/enum
checker covers the real failure modes (wrong type, missing key, bad enum)
without implementing $ref resolution or other full-JSON-Schema machinery.
"""

from __future__ import annotations

_MISSING = object()


def _check_field(data: dict, key: str, spec: dict, path: str, errors: list) -> None:
    value = data.get(key, _MISSING)
    if value is _MISSING:
        if spec.get("required"):
            errors.append(f"{path}{key}: required field is missing")
        return
    expected_type = spec.get("type")
    if expected_type and not isinstance(value, expected_type):
        type_name = getattr(expected_type, "__name__", str(expected_type))
        errors.append(f"{path}{key}: expected type {type_name}, got {type(value).__name__}")
        return
    enum = spec.get("enum")
    if enum and value not in enum:
        errors.append(f"{path}{key}: value {value!r} not in allowed set {enum}")
    minimum = spec.get("minimum")
    if minimum is not None and isinstance(value, (int, float)) and value < minimum:
        errors.append(f"{path}{key}: value {value!r} must be >= {minimum}")
    maximum = spec.get("maximum")
    if maximum is not None and isinstance(value, (int, float)) and value > maximum:
        errors.append(f"{path}{key}: value {value!r} must be <= {maximum}")
    nested = spec.get("fields")
    if nested and isinstance(value, dict):
        validate_fields(value, nested, path=f"{path}{key}.", errors=errors)


def validate_fields(data: dict, schema_fields: dict, *, path: str = "", errors: list = None) -> list:
    errors = errors if errors is not None else []
    for key, spec in schema_fields.items():
        _check_field(data, key, spec, path, errors)
    return errors


def validate(data: dict, schema: dict) -> list:
    """Return a list of human-readable error strings; empty means valid."""
    if not isinstance(data, dict):
        return [f"root: expected a JSON object, got {type(data).__name__}"]
    return validate_fields(data, schema["fields"])


# Stable nested shapes from load_config() schema-v1 defaults and the live
# .synlynk/config.json contract. Harness names under harness_billing vary
# (claude/codex/agy/grok/local and others), so only the object type is fixed.
_BUDGET_FIELDS = {
    "limit_usd": {"type": (int, float), "required": True},
    "limit_requests": {"type": int, "required": True},
}

WORKSPACE_SCHEMA = {
    "fields": {
        "schema_version": {"type": int, "required": True},
        "workspace_id": {"type": str},
        "identity_slug": {"type": str},
        "local_fallback": {"type": str},
        "local_auto_threshold": {"type": (int, float)},
        "org": {"type": str},
        "owner": {"type": str},
        "repo": {"type": str},
        "project_id": {"type": str},
        "project_docs_dir": {"type": str},
        "repo_id": {"type": str},
        "dr_sync_path": {"type": str},
        "mode": {"type": str, "enum": ["solo", "team"]},
        "issue_tracking": {"type": str, "enum": ["github", "state_db_only", "both"]},
        "termination_grace_seconds": {"type": (int, float), "minimum": 0},
        "cleanup_verification_timeout_seconds": {"type": (int, float), "minimum": 0},
        "reconcile_max_age_days": {"type": (int, float), "minimum": 0},
        "maintainer": {
            "type": dict,
            "fields": {
                "nightly_worktree_cleanup_hour": {"type": int, "minimum": 0, "maximum": 23},
                "stale_worktree_ttl_days": {"type": int, "minimum": 1},
                "bookkeeping_noise_files": {"type": list},
            },
        },
        "cycle_sla": {
            "type": dict,
            "fields": {
                "pause_on_quota_exhaustion": {"type": bool},
                "per_stage_hours": {
                    "type": dict,
                    "fields": {
                        "goal": {"type": (int, float), "minimum": 0},
                        "spec": {"type": (int, float), "minimum": 0},
                        "plan": {"type": (int, float), "minimum": 0},
                        "implement": {"type": (int, float), "minimum": 0},
                        "review": {"type": (int, float), "minimum": 0},
                        "merge": {"type": (int, float), "minimum": 0},
                    },
                },
                "breach_action": {
                    "type": str,
                    "enum": ["alert_only", "auto_nudge", "reroute_or_park"],
                },
            },
        },
        "node_health": {
            "type": dict,
            "fields": {
                "warn_free_pct": {"type": (int, float), "minimum": 0, "maximum": 100},
                "cleanup_free_pct": {"type": (int, float), "minimum": 0, "maximum": 100},
                "emergency_free_pct": {"type": (int, float), "minimum": 0, "maximum": 100},
                "daemon_log_max_mb": {"type": (int, float), "minimum": 1},
                "log_retention_days": {"type": int, "minimum": 1},
            },
        },
    }
}

BILLING_SCHEMA = {
    "fields": {
        "schema_version": {"type": int, "required": True},
        "budget": {"type": dict, "required": True, "fields": _BUDGET_FIELDS},
        "harness_billing": {"type": dict, "required": True},
        "payment_models": {"type": dict},
        "capability_sweep": {"type": dict},
    }
}

POLICY_SCHEMA = {
    "fields": {
        "schema_version": {"type": int, "required": True},
        "repo_id": {"type": str, "required": True},
        "capability_policy": {
            "type": dict,
            "fields": {
                "mode": {"type": str, "enum": ["empirical", "heuristic"]},
                "min_sample_size": {"type": int},
            },
        },
        "overrides": {"type": dict},
        "qa_gate_mode": {"type": str, "enum": ["block-only", "merge-restricted-classes"]},
        "roles": {"type": dict},
        "story_classification": {"type": dict},
        "sentinel": {"type": dict},
    }
}
