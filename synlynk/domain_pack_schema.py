"""Domain Pack Framework v2.0 - Typed Dataclass Schema & Validator."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any


class ValidationError(ValueError):
    """Raised when a Domain Pack dictionary fails validation against the v2.0 schema."""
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

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def validate_pack_dict(data: Any) -> DomainPackV2:
    """Validate a raw dictionary against the Domain Pack v2.0 schema and return DomainPackV2."""
    if not isinstance(data, dict):
        raise ValidationError("Pack data must be a dictionary")

    if "schema_version" not in data:
        raise ValidationError("Missing required field: 'schema_version'")
    if str(data["schema_version"]) != "2.0":
        raise ValidationError(f"Invalid schema_version '{data.get('schema_version')}'; expected '2.0'")

    required_fields = ["industry", "domain", "version", "stacks", "functions"]
    for req in required_fields:
        if req not in data:
            raise ValidationError(f"Missing required field: '{req}'")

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
        version=str(data["version"]),
        display_name=str(data.get("display_name", "")),
        description=str(data.get("description", "")),
        stacks=parsed_stacks,
        functions=parsed_functions,
    )


def estimate_pack_tokens(pack: DomainPackV2) -> int:
    """Provide a conservative heuristic token count estimate (~4 chars per token)."""
    serialized = json.dumps(pack.to_dict(), ensure_ascii=False)
    return max(1, len(serialized) // 4)
