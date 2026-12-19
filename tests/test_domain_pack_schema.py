"""Unit tests for DomainPackV2 schema and validation."""

import json
from pathlib import Path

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


@pytest.mark.parametrize("pack_type", ["industry_core", "domain", "infra_provider", "business_tool"])
def test_pack_type_is_preserved(pack_type):
    data = dict(
        _valid_pack_payload(),
        pack_type=pack_type,
        stacks={"runtime": {"name": "Runtime"}},
        functions={"delivery": {"workflows": {"build": {"tasks": {"check": {}}}}}},
    )
    pack = validate_pack_dict(data)
    assert pack.to_dict()["pack_type"] == pack_type
    assert validate_pack_dict(pack.to_dict()) == pack


@pytest.mark.parametrize("pack_type", ["deployment", None, []])
def test_unknown_pack_type_raises(pack_type):
    with pytest.raises(ValidationError, match="pack_type"):
        validate_pack_dict(dict(_valid_pack_payload(), pack_type=pack_type))


def test_overlay_can_target_its_own_pack():
    owner = "software_technology/mobile_applications"
    data = dict(_valid_pack_payload(), pack_type="domain", overlay_of=owner)
    assert validate_pack_dict(data).overlay_of == owner


@pytest.mark.parametrize("target", ["software_technology/other", "mobile_applications", ""])
def test_overlay_cannot_target_another_pack(target):
    with pytest.raises(ValidationError, match="overlay_of"):
        validate_pack_dict(dict(_valid_pack_payload(), overlay_of=target))


@pytest.mark.parametrize("pack_type", ["infra_provider", "business_tool"])
@pytest.mark.parametrize(
    "fields",
    [
        {"command": "example"},
        {"provides": [{"run": "example"}]},
        {"provides": [{"grants": ["example"]}]},
        {"tools": []},
        {"permissions": []},
        {"provides": [{"verification_command": "example"}]},
        {"provides": [{"toolBinding": "example"}]},
        {"stacks": {"runtime": {"tools": ["example"]}}},
        {"functions": {"deploy": {"workflows": {"release": {"tasks": {
            "verify": {"verification_command": "example"},
        }}}}}},
    ],
)
def test_capability_pack_rejects_executable_fields(pack_type, fields):
    data = dict(_valid_pack_payload(), pack_type=pack_type, stacks={}, functions={})
    data.update(fields)
    with pytest.raises(ValidationError, match="capability"):
        validate_pack_dict(data)


@pytest.mark.parametrize("name", ["mobile_applications", "software_generic"])
def test_shipped_packs_keep_the_legacy_format(name):
    path = Path(__file__).resolve().parents[1] / "synlynk" / "packs" / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    pack = validate_pack_dict(data)
    assert pack.domain == name
    expected_schema = "4.0" if name == "mobile_applications" else "2.0"
    assert pack.schema_version == expected_schema
    assert "pack_type" not in pack.to_dict()
    assert validate_pack_dict(pack.to_dict()) == pack


@pytest.mark.parametrize("version", ["1.0", "v1.0.0", "01.0.0", "1.0.0-01", "1.0.0\n", 1])
def test_invalid_pack_version_raises(version):
    with pytest.raises(ValidationError, match="version.*SemVer"):
        validate_pack_dict(dict(_valid_pack_payload(), version=version))


def test_semver_accepts_prerelease_and_build_metadata():
    version = "1.2.3-rc.1+build.007"
    assert validate_pack_dict(dict(_valid_pack_payload(), version=version)).version == version


@pytest.mark.parametrize("schema_version", ["2.2", "3.0", "3.1"])
def test_unsupported_schema_version_raises(schema_version):
    with pytest.raises(ValidationError, match="schema_version"):
        validate_pack_dict(dict(_valid_pack_payload(), schema_version=schema_version))


def test_supported_schema_preserves_dependency_ranges_and_interfaces():
    data = dict(
        _valid_pack_payload(),
        schema_version="2.1",
        pack_type="domain",
        requires=[{"id": "software_technology/core", "range": ">=1.0.0,<2.0.0"}],
        interfaces={
            "mobile_build": {"owner": "software_technology/mobile_applications", "version": "1.0.0"},
        },
    )
    pack = validate_pack_dict(data)
    assert pack.requires == data["requires"]
    assert pack.interfaces == data["interfaces"]
    assert validate_pack_dict(pack.to_dict()) == pack


@pytest.mark.parametrize(
    "requires",
    [
        {},
        [{"id": "software_technology/core"}],
        [{"id": "software_technology/core", "range": "invalid"}],
        [{"id": "core", "range": "1.0.0"}],
    ],
)
def test_invalid_dependency_raises(requires):
    with pytest.raises(ValidationError, match="requires"):
        validate_pack_dict(dict(_valid_pack_payload(), requires=requires))


@pytest.mark.parametrize(
    "interface",
    [
        {"version": "1.0.0"},
        {"owner": "software_technology/mobile_applications", "version": "1"},
    ],
)
def test_interface_requires_an_explicit_owner_and_semver(interface):
    with pytest.raises(ValidationError, match="interfaces"):
        validate_pack_dict(dict(_valid_pack_payload(), interfaces={"mobile_build": interface}))


def test_validated_metadata_is_independent_of_input():
    owner = "software_technology/mobile_applications"
    data = dict(
        _valid_pack_payload(),
        pack_type="business_tool",
        stacks={},
        functions={},
        requires=[{"id": "software_technology/core", "range": "1.0.0"}],
        interfaces={"build": {"owner": owner, "version": "1.0.0"}},
    )
    pack = validate_pack_dict(data)
    data["requires"][0]["range"] = "invalid"
    data["interfaces"]["build"]["run"] = "example"

    assert pack.requires == [{"id": "software_technology/core", "range": "1.0.0"}]
    assert pack.interfaces == {"build": {"owner": owner, "version": "1.0.0"}}


def test_capability_declaration_names_can_contain_tool():
    data = dict(
        _valid_pack_payload(),
        pack_type="business_tool",
        stacks={"build_tool": {"name": "Build Tool"}},
        functions={},
        interfaces={
            "build_tool": {"owner": "software_technology/mobile_applications", "version": "1.0.0"},
        },
    )
    pack = validate_pack_dict(data)
    assert "build_tool" in pack.stacks
    assert "build_tool" in pack.interfaces
