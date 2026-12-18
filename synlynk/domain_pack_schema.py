"""Typed Domain Pack v2 schema and validator."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any


_SUPPORTED_SCHEMA_VERSIONS = ("2.0", "2.1")
_CAPABILITY_PACK_TYPES = ("infra_provider", "business_tool")
_PACK_TYPES = ("industry_core", "domain", *_CAPABILITY_PACK_TYPES)
_PACK_ID = re.compile(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-]+")

_NUMBER = r"(?:0|[1-9][0-9]*)"
_PRERELEASE_ID = rf"(?:{_NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
_BUILD_ID = r"[0-9A-Za-z-]+"
_SEMVER = (
    rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
    rf"(?:-{_PRERELEASE_ID}(?:\.{_PRERELEASE_ID})*)?"
    rf"(?:\+{_BUILD_ID}(?:\.{_BUILD_ID})*)?"
)
_COMPARATOR = rf"(?:(?:<=|>=|<|>|=|\^|~)[ \t]*)?{_SEMVER}"
_VERSION_RANGE = re.compile(rf"(?:\*|{_COMPARATOR}(?:(?:\s*,\s*|\s+){_COMPARATOR})*)")
_EXECUTABLE_FIELD = re.compile(
    r"(?:^|_)(?:commands?|cmd|argv|tools?|permissions?|executables?|exec|"
    r"execute|run|invoke|shell|scripts?|mcp|entrypoints?|entry_points?|grants?)(?:_|$)"
)
_NAMED_DEFINITION_MAPS = {
    ("interfaces",),
    ("stacks",),
    ("functions",),
    ("functions", None, "workflows"),
    ("functions", None, "workflows", None, "tasks"),
}


class ValidationError(ValueError):
    """Raised when a Domain Pack dictionary fails schema validation."""
    pass


@dataclass
class CompetencyDefinition:
    name: str
    description: str = ""
    rules: List[str] = field(default_factory=list)
    anti_patterns: List[str] = field(default_factory=list)


@dataclass
class StackDefinition:
    name: str
    ecosystem: str = ""
    manifest_patterns: List[str] = field(default_factory=list)
    competencies: List[CompetencyDefinition] = field(default_factory=list)
    tools: List[str] = field(default_factory=list)


@dataclass
class TaskDefinition:
    name: str
    description: str = ""
    default_role: str = "implement"
    required_stacks: List[str] = field(default_factory=list)
    verification_command: str = ""
    tools: List[str] = field(default_factory=list)


@dataclass
class WorkflowDefinition:
    name: str
    description: str = ""
    tasks: Dict[str, TaskDefinition] = field(default_factory=dict)


@dataclass
class FunctionDefinition:
    name: str
    description: str = ""
    workflows: Dict[str, WorkflowDefinition] = field(default_factory=dict)


@dataclass
class DomainPackV2:
    schema_version: str
    industry: str
    domain: str
    version: str
    display_name: str = ""
    description: str = ""
    stacks: Dict[str, StackDefinition] = field(default_factory=dict)
    functions: Dict[str, FunctionDefinition] = field(default_factory=dict)
    pack_type: Optional[str] = None
    overlay_of: Optional[str] = None
    requires: List[Dict[str, str]] = field(default_factory=list)
    interfaces: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        for name in ("pack_type", "overlay_of", "requires", "interfaces"):
            if not data[name]:
                del data[name]
        if self.pack_type in _CAPABILITY_PACK_TYPES:
            # The shared stack/task dataclasses emit empty execution fields.
            for stack in data["stacks"].values():
                del stack["tools"]
            for function in data["functions"].values():
                for workflow in function["workflows"].values():
                    for task in workflow["tasks"].values():
                        del task["tools"]
                        del task["verification_command"]
        return data


def _require_semver(value: Any, field_name: str) -> None:
    if not isinstance(value, str) or re.fullmatch(_SEMVER, value) is None:
        raise ValidationError(f"{field_name} must be a valid SemVer version")


def _validate_requires(requires: Any) -> None:
    if not isinstance(requires, list):
        raise ValidationError("Field 'requires' must be a list")
    for dependency in requires:
        if not isinstance(dependency, dict) or dependency.keys() != {"id", "range"}:
            raise ValidationError("Each 'requires' entry must contain an id and a range")
        pack_id, version_range = dependency["id"], dependency["range"]
        if not isinstance(pack_id, str) or _PACK_ID.fullmatch(pack_id) is None:
            raise ValidationError("Each 'requires' id must be a namespaced pack ID")
        if not isinstance(version_range, str) or _VERSION_RANGE.fullmatch(version_range.strip()) is None:
            raise ValidationError("Each 'requires' range must be a valid SemVer range")


def _validate_interfaces(interfaces: Any) -> None:
    if not isinstance(interfaces, dict):
        raise ValidationError("Field 'interfaces' must map names to interface definitions")
    for name, interface in interfaces.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(interface, dict):
            raise ValidationError("Each 'interfaces' entry must have a name and a definition")
        owner = interface.get("owner")
        if not isinstance(owner, str) or _PACK_ID.fullmatch(owner) is None:
            raise ValidationError(f"interfaces.{name}.owner must be a namespaced pack ID")
        _require_semver(interface.get("version"), f"interfaces.{name}.version")


def _validate_inert_capability(value: Any, path: tuple[Optional[str], ...] = ()) -> None:
    if isinstance(value, dict):
        named_definitions = path in _NAMED_DEFINITION_MAPS
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValidationError("Field names in a capability pack must be strings")
            if not named_definitions:
                words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
                normalized = re.sub(r"[^a-z0-9]+", "_", words.lower())
                if _EXECUTABLE_FIELD.search(normalized):
                    raise ValidationError(f"Field {key!r} is forbidden in an inert capability pack")
            _validate_inert_capability(child, (*path, None if named_definitions else key))
    elif isinstance(value, list):
        for child in value:
            _validate_inert_capability(child, (*path, None))


def validate_pack_dict(data: Any) -> DomainPackV2:
    """Validate a raw dictionary against the supported Domain Pack v2 schemas."""
    if not isinstance(data, dict):
        raise ValidationError("Pack data must be a dictionary")

    if "schema_version" not in data:
        raise ValidationError("Missing required field: 'schema_version'")
    if str(data["schema_version"]) not in _SUPPORTED_SCHEMA_VERSIONS:
        raise ValidationError(
            f"Invalid schema_version '{data['schema_version']}' (supported: 2.0 to 2.1)"
        )

    required_fields = ["industry", "domain", "version", "stacks", "functions"]
    for req in required_fields:
        if req not in data:
            raise ValidationError(f"Missing required field: '{req}'")

    _require_semver(data["version"], "Pack version")
    pack_type = data.get("pack_type")
    if "pack_type" in data and pack_type not in _PACK_TYPES:
        raise ValidationError(f"Invalid pack_type {pack_type!r}")

    overlay_of = data.get("overlay_of")
    if "overlay_of" in data:
        owner = f"{data['industry']}/{data['domain']}"
        if overlay_of != owner or _PACK_ID.fullmatch(owner) is None:
            raise ValidationError(f"overlay_of must be the owning pack ID {owner!r}")

    requires = data.get("requires", [])
    interfaces = data.get("interfaces", {})
    _validate_requires(requires)
    _validate_interfaces(interfaces)
    if pack_type in _CAPABILITY_PACK_TYPES:
        _validate_inert_capability(data)

    if not isinstance(data["stacks"], dict):
        raise ValidationError("Field 'stacks' must be a dict")
    if not isinstance(data["functions"], dict):
        raise ValidationError("Field 'functions' must be a dict")

    # Parse stacks
    parsed_stacks: Dict[str, StackDefinition] = {}
    for stack_id, stack_data in data["stacks"].items():
        if not isinstance(stack_data, dict):
            raise ValidationError(f"Stack '{stack_id}' must be a dictionary")
        name = stack_data.get("name", stack_id)
        ecosystem = stack_data.get("ecosystem", "")
        manifest_patterns = list(stack_data.get("manifest_patterns", []))
        tools = list(stack_data.get("tools", []))

        competencies: List[CompetencyDefinition] = []
        for c in stack_data.get("competencies", []):
            if isinstance(c, dict):
                competencies.append(
                    CompetencyDefinition(
                        name=c.get("name", ""),
                        description=c.get("description", ""),
                        rules=list(c.get("rules", [])),
                        anti_patterns=list(c.get("anti_patterns", [])),
                    )
                )

        parsed_stacks[stack_id] = StackDefinition(
            name=name,
            ecosystem=ecosystem,
            manifest_patterns=manifest_patterns,
            competencies=competencies,
            tools=tools,
        )

    # Parse functions -> workflows -> tasks
    parsed_functions: Dict[str, FunctionDefinition] = {}
    for func_id, func_data in data["functions"].items():
        if not isinstance(func_data, dict):
            raise ValidationError(f"Function '{func_id}' must be a dictionary")
        f_name = func_data.get("name", func_id)
        f_desc = func_data.get("description", "")
        raw_workflows = func_data.get("workflows", {})
        if not isinstance(raw_workflows, dict):
            raise ValidationError(f"Workflows in function '{func_id}' must be a dict")

        parsed_workflows: Dict[str, WorkflowDefinition] = {}
        for wf_id, wf_data in raw_workflows.items():
            if not isinstance(wf_data, dict):
                raise ValidationError(f"Workflow '{wf_id}' in function '{func_id}' must be a dict")
            w_name = wf_data.get("name", wf_id)
            w_desc = wf_data.get("description", "")
            raw_tasks = wf_data.get("tasks", {})
            if not isinstance(raw_tasks, dict):
                raise ValidationError(f"Tasks in workflow '{wf_id}' must be a dict")

            parsed_tasks: Dict[str, TaskDefinition] = {}
            for t_id, t_data in raw_tasks.items():
                if not isinstance(t_data, dict):
                    raise ValidationError(f"Task '{t_id}' in workflow '{wf_id}' must be a dict")
                parsed_tasks[t_id] = TaskDefinition(
                    name=t_data.get("name", t_id),
                    description=t_data.get("description", ""),
                    default_role=t_data.get("default_role", "implement"),
                    required_stacks=list(t_data.get("required_stacks", [])),
                    verification_command=t_data.get("verification_command", ""),
                    tools=list(t_data.get("tools", [])),
                )

            parsed_workflows[wf_id] = WorkflowDefinition(
                name=w_name,
                description=w_desc,
                tasks=parsed_tasks,
            )

        parsed_functions[func_id] = FunctionDefinition(
            name=f_name,
            description=f_desc,
            workflows=parsed_workflows,
        )

    return DomainPackV2(
        schema_version=str(data["schema_version"]),
        industry=str(data["industry"]),
        domain=str(data["domain"]),
        version=data["version"],
        display_name=str(data.get("display_name", "")),
        description=str(data.get("description", "")),
        stacks=parsed_stacks,
        functions=parsed_functions,
        pack_type=pack_type,
        overlay_of=overlay_of,
        requires=deepcopy(requires),
        interfaces=deepcopy(interfaces),
    )


def estimate_pack_tokens(pack: DomainPackV2) -> int:
    """Provide a conservative heuristic token count estimate (~4 chars per token)."""
    serialized = json.dumps(pack.to_dict(), ensure_ascii=False)
    return max(1, len(serialized) // 4)
