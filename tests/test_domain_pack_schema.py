"""Unit tests for DomainPackV2 schema and validation."""

import pytest
from synlynk.domain_pack_schema import (
    DomainPackV2,
    FunctionDefinition,
    WorkflowDefinition,
    TaskDefinition,
    StackDefinition,
    CompetencyDefinition,
    validate_pack_dict,
    estimate_pack_tokens,
    ValidationError,
)


def _valid_pack_payload():
    return {
        "schema_version": "2.0",
        "industry": "software_technology",
        "domain": "mobile_applications",
        "display_name": "Mobile Applications Engineering",
        "version": "1.0.0",
        "description": "Android & iOS mobile application development pack",
        "stacks": {
            "android_kotlin": {
                "name": "Android Kotlin",
                "ecosystem": "jvm",
                "manifest_patterns": ["build.gradle.kts", "settings.gradle.kts", "libs.versions.toml"],
                "competencies": [
                    {
                        "name": "compose_state_hoisting",
                        "description": "Proper state hoisting in Jetpack Compose",
                        "rules": ["Never pass state holders directly into leaf composables"],
                    }
                ],
                "tools": ["gradle", "adb"],
            }
        },
        "functions": {
            "client_engineering": {
                "name": "Client Engineering",
                "description": "Client application frontend and platform engineering",
                "workflows": {
                    "feature_screen_delivery": {
                        "name": "Feature Screen Delivery",
                        "description": "End-to-end screen delivery workflow",
                        "tasks": {
                            "ui_layout_implementation": {
                                "name": "UI Layout Implementation",
                                "description": "Implement UI composable screen according to spec",
                                "default_role": "implement",
                                "required_stacks": ["android_kotlin"],
                                "verification_command": "./gradlew test",
                            }
                        },
                    }
                },
            }
        },
    }


def test_valid_pack_deserialization():
    data = _valid_pack_payload()
    pack = validate_pack_dict(data)

    assert isinstance(pack, DomainPackV2)
    assert pack.schema_version == "2.0"
    assert pack.industry == "software_technology"
    assert pack.domain == "mobile_applications"
    assert pack.version == "1.0.0"
    assert "android_kotlin" in pack.stacks
    assert "client_engineering" in pack.functions

    stack = pack.stacks["android_kotlin"]
    assert isinstance(stack, StackDefinition)
    assert stack.ecosystem == "jvm"
    assert len(stack.competencies) == 1
    assert stack.competencies[0].name == "compose_state_hoisting"

    func = pack.functions["client_engineering"]
    assert isinstance(func, FunctionDefinition)
    wf = func.workflows["feature_screen_delivery"]
    assert isinstance(wf, WorkflowDefinition)
    task = wf.tasks["ui_layout_implementation"]
    assert isinstance(task, TaskDefinition)
    assert task.default_role == "implement"
    assert task.verification_command == "./gradlew test"


def test_missing_schema_version_raises():
    data = _valid_pack_payload()
    del data["schema_version"]
    with pytest.raises(ValidationError, match="schema_version"):
        validate_pack_dict(data)


def test_invalid_schema_version_raises():
    data = _valid_pack_payload()
    data["schema_version"] = "1.0"
    with pytest.raises(ValidationError, match="schema_version.*2.0"):
        validate_pack_dict(data)


def test_missing_required_fields_raises():
    for req in ["industry", "domain", "version", "stacks", "functions"]:
        data = _valid_pack_payload()
        del data[req]
        with pytest.raises(ValidationError, match=req):
            validate_pack_dict(data)


def test_invalid_stacks_or_functions_type_raises():
    data = _valid_pack_payload()
    data["stacks"] = ["not_a_dict"]
    with pytest.raises(ValidationError, match="Field 'stacks' must be a dict"):
        validate_pack_dict(data)

    data = _valid_pack_payload()
    data["functions"] = "not_a_dict"
    with pytest.raises(ValidationError, match="Field 'functions' must be a dict"):
        validate_pack_dict(data)


def test_estimate_pack_tokens():
    data = _valid_pack_payload()
    pack = validate_pack_dict(data)
    token_est = estimate_pack_tokens(pack)
    assert isinstance(token_est, int)
    assert 50 < token_est < 1000
