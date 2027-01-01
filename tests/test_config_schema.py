from synlynk.config_schema import validate, WORKSPACE_SCHEMA, BILLING_SCHEMA, POLICY_SCHEMA


def test_workspace_schema_accepts_valid_document():
    doc = {"schema_version": 1, "workspace_id": "ws-1", "local_fallback": "agy"}
    assert validate(doc, WORKSPACE_SCHEMA) == []


def test_workspace_schema_rejects_missing_schema_version():
    doc = {"workspace_id": "ws-1"}
    errors = validate(doc, WORKSPACE_SCHEMA)
    assert any("schema_version" in e for e in errors)


def test_billing_schema_accepts_valid_document():
    doc = {
        "schema_version": 1,
        "budget": {"limit_usd": 10.0, "limit_requests": 100},
        "harness_billing": {},
    }
    assert validate(doc, BILLING_SCHEMA) == []


def test_billing_schema_rejects_wrong_budget_type():
    doc = {"schema_version": 1, "budget": "not-a-dict", "harness_billing": {}}
    errors = validate(doc, BILLING_SCHEMA)
    assert any("budget" in e for e in errors)


def test_policy_schema_accepts_migrated_fields():
    doc = {
        "schema_version": 1,
        "repo_id": "synlynk",
        "qa_gate_mode": "block-only",
        "roles": {"claude": ["pm", "review"]},
        "story_classification": {"method": "heuristic"},
        "sentinel": {"dedup_window_seconds": 86400},
    }
    assert validate(doc, POLICY_SCHEMA) == []


def test_policy_schema_rejects_bad_qa_gate_mode_type():
    doc = {"schema_version": 1, "repo_id": "synlynk", "qa_gate_mode": 123}
    errors = validate(doc, POLICY_SCHEMA)
    assert any("qa_gate_mode" in e for e in errors)


def _minimal_profile():
    return {"base_url_env": "GATEWAY_BASE_URL", "model": "alias-small"}


def test_workspace_schema_accepts_absent_gateway_profiles():
    assert validate({"schema_version": 1}, WORKSPACE_SCHEMA) == []
    assert validate({"schema_version": 1, "gateway_profiles": {}}, WORKSPACE_SCHEMA) == []


def test_workspace_schema_accepts_minimal_gateway_profile():
    doc = {"schema_version": 1, "gateway_profiles": {"primary": _minimal_profile()}}
    assert validate(doc, WORKSPACE_SCHEMA) == []
    from synlynk.config_schema import effective_gateway_profile

    effective = effective_gateway_profile(_minimal_profile())
    assert effective["provider_type"] == "openai_compatible"
    assert effective["harnesses"] == ["codex"]
    assert effective["enabled"] is True
    assert effective["fallback"] == "codex_direct"
    assert effective["base_url_env"] == "GATEWAY_BASE_URL"
    assert effective["model"] == "alias-small"


def test_workspace_schema_accepts_fully_populated_gateway_profile():
    profile = {
        "base_url_env": "GATEWAY_BASE_URL",
        "model": "alias-large",
        "api_key_env": "GATEWAY_API_KEY",
        "provider_type": "openai_compatible",
        "harnesses": ["codex", "claude"],
        "enabled": False,
        "fallback": "fail",
    }
    doc = {"schema_version": 1, "gateway_profiles": {"primary": profile}}
    assert validate(doc, WORKSPACE_SCHEMA) == []
    from synlynk.config_schema import effective_gateway_profile

    effective = effective_gateway_profile(profile)
    assert effective["harnesses"] == ["codex", "claude"]
    assert effective["enabled"] is False
    assert effective["fallback"] == "fail"
    assert effective["api_key_env"] == "GATEWAY_API_KEY"


def test_effective_gateway_profile_keeps_explicit_empty_harness_list():
    from synlynk.config_schema import effective_gateway_profile

    profile = {**_minimal_profile(), "harnesses": []}
    assert validate(
        {"schema_version": 1, "gateway_profiles": {"primary": profile}},
        WORKSPACE_SCHEMA,
    ) == []
    assert effective_gateway_profile(profile)["harnesses"] == []


def test_workspace_schema_rejects_gateway_profile_wrong_types():
    doc = {
        "schema_version": 1,
        "gateway_profiles": {
            "primary": {
                "base_url_env": 1,
                "model": ["alias"],
                "api_key_env": False,
                "provider_type": 2,
                "harnesses": "codex",
                "enabled": "yes",
                "fallback": 3,
            }
        },
    }
    errors = validate(doc, WORKSPACE_SCHEMA)
    for field in (
        "base_url_env",
        "model",
        "api_key_env",
        "provider_type",
        "harnesses",
        "enabled",
        "fallback",
    ):
        assert any(field in e for e in errors), errors

    item_doc = {
        "schema_version": 1,
        "gateway_profiles": {
            "primary": {**_minimal_profile(), "harnesses": ["codex", 1]},
        },
    }
    item_errors = validate(item_doc, WORKSPACE_SCHEMA)
    assert any("harnesses" in e for e in item_errors)

    map_errors = validate({"schema_version": 1, "gateway_profiles": ["primary"]}, WORKSPACE_SCHEMA)
    assert any("gateway_profiles" in e for e in map_errors)

    not_object = validate(
        {"schema_version": 1, "gateway_profiles": {"primary": "profile"}},
        WORKSPACE_SCHEMA,
    )
    assert any("primary" in e for e in not_object)


def test_workspace_schema_rejects_blank_required_gateway_strings():
    doc = {
        "schema_version": 1,
        "gateway_profiles": {
            "primary": {
                "base_url_env": "  ",
                "model": "",
                "api_key_env": " ",
            }
        },
    }
    errors = validate(doc, WORKSPACE_SCHEMA)
    assert any("base_url_env" in e for e in errors)
    assert any("model" in e for e in errors)
    assert any("api_key_env" in e for e in errors)


def test_workspace_schema_rejects_missing_required_gateway_fields():
    errors = validate(
        {"schema_version": 1, "gateway_profiles": {"primary": {}}},
        WORKSPACE_SCHEMA,
    )
    assert any("base_url_env" in e and "required" in e for e in errors)
    assert any("model" in e and "required" in e for e in errors)


def test_workspace_schema_rejects_invalid_gateway_fallback():
    doc = {
        "schema_version": 1,
        "gateway_profiles": {
            "primary": {**_minimal_profile(), "fallback": "retry"},
        },
    }
    errors = validate(doc, WORKSPACE_SCHEMA)
    assert any("fallback" in e for e in errors)
    assert validate(
        {
            "schema_version": 1,
            "gateway_profiles": {
                "primary": {**_minimal_profile(), "fallback": "codex_direct"},
            },
        },
        WORKSPACE_SCHEMA,
    ) == []
    assert validate(
        {
            "schema_version": 1,
            "gateway_profiles": {
                "primary": {**_minimal_profile(), "fallback": "fail"},
            },
        },
        WORKSPACE_SCHEMA,
    ) == []
