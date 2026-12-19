"""Typed Domain Pack v2 schema and validator."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any


_SUPPORTED_SCHEMA_VERSIONS = ("2.0", "2.1", "4.0")
_CAPABILITY_PACK_TYPES = ("infra_provider", "business_tool")
_PACK_TYPES = ("industry_core", "domain", *_CAPABILITY_PACK_TYPES)
_NODE_TYPES = (
    "concept",
    "practice",
    "pattern",
    "anti_pattern",
    "tool",
    "decision",
    "stage",
    "source",
)
_EDGE_TYPES = (
    "applies_at",
    "requires",
    "conflicts_with",
    "mitigates",
    "implemented_by",
    "decided_by",
    "supersedes",
    "cites",
)
_STAGES = ("orient", "design", "build", "test", "ship", "operate")
_SOURCE_STATUSES = ("verified", "unverified", "expired", "drifted")
_GENUINE_SOURCE_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
_PENDING_SOURCE_HASH = re.compile(r"^pending:[a-z0-9][a-z0-9._:-]*$")
_UNCITED_NODE_TYPES = ("source", "stage")


def is_genuine_source_hash(value: Any) -> bool:
    """Return True if value is a 64-hex lowercase sha256 source digest."""
    return isinstance(value, str) and _GENUINE_SOURCE_HASH.fullmatch(value) is not None


def is_pending_source_hash(value: Any) -> bool:
    """Return True if value is an explicit pending:<reason> source marker."""
    return isinstance(value, str) and _PENDING_SOURCE_HASH.fullmatch(value) is not None


def is_valid_source_content_hash(value: Any) -> bool:
    """Return True if value is either a genuine sha256:<64-hex> or a pending: marker."""
    return is_genuine_source_hash(value) or is_pending_source_hash(value)
_EDGE_TARGET_TYPES = {
    "cites": "source",
    "applies_at": "stage",
    "mitigates": "anti_pattern",
    "implemented_by": "tool",
}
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
class GraphNode:
    """A single node in a Domain Pack v4 grounding graph."""

    id: str
    type: str
    claim: str = ""
    why: str = ""
    applies_when: str = ""
    not_when: str = ""
    tradeoff: str = ""
    stage: str = ""
    stacks: List[str] = field(default_factory=list)
    confidence: float = 1.0
    criticality: float = 1.0
    steps: List[str] = field(default_factory=list)
    verify: Optional[TaskDefinition] = None
    card: Optional[Dict[str, Any]] = None
    title: str = ""
    url: str = ""
    publisher: str = ""
    anchor: str = ""
    applicable_versions: List[str] = field(default_factory=list)
    retrieved: str = ""
    expires: str = ""
    content_hash: str = ""
    status: str = ""


@dataclass
class GraphEdge:
    """A weighted directed edge between two Domain Pack v4 graph nodes."""

    source: str
    target: str
    type: str
    weight: float = 1.0


@dataclass
class GraphDefinition:
    """Container for Domain Pack v4 graph nodes and edges."""

    nodes: Dict[str, GraphNode] = field(default_factory=dict)
    edges: List[GraphEdge] = field(default_factory=list)


@dataclass
class LinkBlock:
    """Stage-grouped secondary references derived from graph citations."""

    stage: str
    links: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ToolCommand:
    """A runnable command template declared by a v4 tool."""

    template: str
    working_directory: str = ""


@dataclass
class ToolDeclaration:
    """A tool declaration in a Domain Pack v4 pack."""

    name: str
    bin: str
    install: str = ""
    version_range: str = ""
    platform: List[str] = field(default_factory=list)
    commands: List[ToolCommand] = field(default_factory=list)
    verify_cmd: str = ""
    expected_exit: int = 0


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
    graph: Optional[GraphDefinition] = None
    link_blocks: List[LinkBlock] = field(default_factory=list)
    tools: Dict[str, ToolDeclaration] = field(default_factory=dict)
    gold_key_ref: Optional[Any] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        for name in (
            "pack_type",
            "overlay_of",
            "requires",
            "interfaces",
            "graph",
            "link_blocks",
            "tools",
            "gold_key_ref",
        ):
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

    def to_v3_dict(self) -> Dict[str, Any]:
        """Export a v2.1-compatible dictionary without v4-only graph fields."""
        data = self.to_dict()
        data["schema_version"] = "2.1"
        for name in ("graph", "link_blocks", "tools", "gold_key_ref"):
            data.pop(name, None)
        return data


DomainPackV4 = DomainPackV2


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


def _require_unit_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field_name} must be a number between 0.0 and 1.0")
    num = float(value)
    if not (0.0 <= num <= 1.0):
        raise ValidationError(f"{field_name} must be between 0.0 and 1.0")
    return num


def _parse_task_definition(t_id: str, t_data: Any, context: str) -> TaskDefinition:
    if not isinstance(t_data, dict):
        raise ValidationError(f"Task '{t_id}' in {context} must be a dict")
    return TaskDefinition(
        name=t_data.get("name", t_id),
        description=t_data.get("description", ""),
        default_role=t_data.get("default_role", "implement"),
        required_stacks=list(t_data.get("required_stacks", [])),
        verification_command=t_data.get("verification_command", ""),
        tools=list(t_data.get("tools", [])),
    )


def _parse_graph_node(node_id: str, raw: Any) -> GraphNode:
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValidationError("Graph node ID must be a non-empty string")
    if not isinstance(raw, dict):
        raise ValidationError(f"Graph node '{node_id}' must be a dictionary")

    node_type = raw.get("type", "")
    if node_type not in _NODE_TYPES:
        raise ValidationError(f"Invalid node type {node_type!r} for node '{node_id}'")

    stage = raw.get("stage", "")
    if stage and stage not in _STAGES:
        raise ValidationError(f"Invalid stage {stage!r} for node '{node_id}'")

    confidence = _require_unit_float(raw.get("confidence", 1.0), f"node '{node_id}' confidence")
    criticality = _require_unit_float(raw.get("criticality", 1.0), f"node '{node_id}' criticality")

    status = raw.get("status", "")
    if node_type == "source":
        title = raw.get("title", "")
        url = raw.get("url", "")
        if not isinstance(title, str) or not title.strip():
            raise ValidationError(f"Source node '{node_id}' requires a non-empty 'title'")
        if not isinstance(url, str) or not url.strip():
            raise ValidationError(f"Source node '{node_id}' requires a non-empty 'url'")
        if status and status not in _SOURCE_STATUSES:
            raise ValidationError(f"Invalid source status {status!r} for node '{node_id}'")
        if "content_hash" in raw:
            content_hash_val = raw.get("content_hash")
            if not is_valid_source_content_hash(content_hash_val):
                raise ValidationError(
                    f"Source node '{node_id}' content_hash must be 'sha256:<64 hex>' or "
                    f"'pending:<marker>', got {content_hash_val!r}"
                )

    verify_raw = raw.get("verify")
    verify_task = (
        _parse_task_definition(f"{node_id}.verify", verify_raw, f"node '{node_id}'")
        if verify_raw is not None
        else None
    )

    card = raw.get("card")
    if card is not None and not isinstance(card, dict):
        raise ValidationError(f"Field 'card' on node '{node_id}' must be a dictionary")

    return GraphNode(
        id=str(raw.get("id", node_id)),
        type=node_type,
        claim=str(raw.get("claim", "")),
        why=str(raw.get("why", "")),
        applies_when=str(raw.get("applies_when", "")),
        not_when=str(raw.get("not_when", "")),
        tradeoff=str(raw.get("tradeoff", "")),
        stage=stage,
        stacks=list(raw.get("stacks", [])),
        confidence=confidence,
        criticality=criticality,
        steps=list(raw.get("steps", [])),
        verify=verify_task,
        card=deepcopy(card) if card is not None else None,
        title=str(raw.get("title", "")),
        url=str(raw.get("url", "")),
        publisher=str(raw.get("publisher", "")),
        anchor=str(raw.get("anchor", "")),
        applicable_versions=list(raw.get("applicable_versions", [])),
        retrieved=str(raw.get("retrieved", "")),
        expires=str(raw.get("expires", "")),
        content_hash=str(raw.get("content_hash", "")),
        status=str(status),
    )


def _parse_graph(raw_graph: Any) -> GraphDefinition:
    if not isinstance(raw_graph, dict):
        raise ValidationError("Field 'graph' must be a dictionary")

    raw_nodes = raw_graph.get("nodes", {})
    if not isinstance(raw_nodes, dict):
        raise ValidationError("Field 'graph.nodes' must be a dict mapping node IDs to definitions")

    parsed_nodes: Dict[str, GraphNode] = {
        node_id: _parse_graph_node(node_id, node_data)
        for node_id, node_data in raw_nodes.items()
    }

    raw_edges = raw_graph.get("edges", [])
    if not isinstance(raw_edges, list):
        raise ValidationError("Field 'graph.edges' must be a list")

    parsed_edges: List[GraphEdge] = []
    cited_nodes: set[str] = set()
    for idx, edge_data in enumerate(raw_edges):
        if not isinstance(edge_data, dict):
            raise ValidationError(f"Graph edge at index {idx} must be a dictionary")
        source = edge_data.get("source")
        target = edge_data.get("target")
        edge_type = edge_data.get("type", "")
        if not isinstance(source, str) or source not in parsed_nodes:
            raise ValidationError(f"Edge at index {idx} references unknown source {source!r}")
        if not isinstance(target, str) or target not in parsed_nodes:
            raise ValidationError(f"Edge at index {idx} references unknown target {target!r}")
        if edge_type not in _EDGE_TYPES:
            raise ValidationError(f"Invalid edge type {edge_type!r} at index {idx}")

        expected_target_type = _EDGE_TARGET_TYPES.get(edge_type)
        if expected_target_type and parsed_nodes[target].type != expected_target_type:
            raise ValidationError(
                f"Edge '{source}' -[{edge_type}]-> '{target}' must target a "
                f"{expected_target_type!r} node"
            )

        weight = _require_unit_float(edge_data.get("weight", 1.0), f"edge[{idx}] weight")
        parsed_edges.append(GraphEdge(source=source, target=target, type=edge_type, weight=weight))
        if edge_type == "cites":
            cited_nodes.add(source)

    for node_id, node in parsed_nodes.items():
        if node.type not in _UNCITED_NODE_TYPES and node_id not in cited_nodes:
            raise ValidationError(
                f"Node '{node_id}' ({node.type}) must have at least one 'cites' edge to a source"
            )

    return GraphDefinition(nodes=parsed_nodes, edges=parsed_edges)


def _parse_link_blocks(
    raw_blocks: Any, nodes: Optional[Dict[str, GraphNode]]
) -> List[LinkBlock]:
    if not isinstance(raw_blocks, list):
        raise ValidationError("Field 'link_blocks' must be a list")

    parsed: List[LinkBlock] = []
    for idx, block in enumerate(raw_blocks):
        if not isinstance(block, dict):
            raise ValidationError(f"link_blocks[{idx}] must be a dictionary")
        stage = block.get("stage", "")
        if stage not in _STAGES:
            raise ValidationError(f"Invalid stage {stage!r} in link_blocks[{idx}]")
        links = block.get("links", [])
        if not isinstance(links, list):
            raise ValidationError(f"link_blocks[{idx}].links must be a list")
        for link in links:
            if not isinstance(link, dict):
                raise ValidationError(f"Each entry in link_blocks[{idx}].links must be a dictionary")
            source_id = link.get("source_id")
            if source_id and nodes:
                if source_id not in nodes or nodes[source_id].type != "source":
                    raise ValidationError(
                        f"link_blocks[{idx}] references unknown source_id {source_id!r}"
                    )
        parsed.append(LinkBlock(stage=stage, links=deepcopy(links)))
    return parsed


def _parse_tools(raw_tools: Any) -> Dict[str, ToolDeclaration]:
    if not isinstance(raw_tools, dict):
        raise ValidationError("Field 'tools' must be a dict")

    parsed: Dict[str, ToolDeclaration] = {}
    for tool_id, tool_data in raw_tools.items():
        if not isinstance(tool_data, dict):
            raise ValidationError(f"Tool '{tool_id}' must be a dictionary")
        bin_name = tool_data.get("bin", "")
        if not isinstance(bin_name, str) or not bin_name.strip():
            raise ValidationError(f"Tool '{tool_id}' requires a non-empty 'bin' field")

        version_range = tool_data.get("version_range", "")
        if version_range:
            if not isinstance(version_range, str) or _VERSION_RANGE.fullmatch(version_range.strip()) is None:
                raise ValidationError(f"Tool '{tool_id}' version_range must be a valid SemVer range")

        raw_platform = tool_data.get("platform", [])
        if isinstance(raw_platform, str):
            platform = [raw_platform] if raw_platform else []
        elif isinstance(raw_platform, list):
            platform = [str(p) for p in raw_platform]
        else:
            raise ValidationError(f"Tool '{tool_id}' platform must be a string or list")

        raw_commands = tool_data.get("commands", [])
        if not isinstance(raw_commands, list):
            raise ValidationError(f"Tool '{tool_id}' commands must be a list")
        commands: List[ToolCommand] = []
        for idx, cmd in enumerate(raw_commands):
            if not isinstance(cmd, dict):
                raise ValidationError(f"Tool '{tool_id}' commands[{idx}] must be a dictionary")
            template = cmd.get("template", "")
            if not isinstance(template, str) or not template.strip():
                raise ValidationError(f"Tool '{tool_id}' commands[{idx}] requires a non-empty 'template'")
            working_dir = cmd.get("working_directory", cmd.get("working_dir", ""))
            commands.append(ToolCommand(template=template, working_directory=str(working_dir)))

        expected_exit = tool_data.get("expected_exit", 0)
        if isinstance(expected_exit, bool) or not isinstance(expected_exit, int):
            raise ValidationError(f"Tool '{tool_id}' expected_exit must be an integer")

        parsed[tool_id] = ToolDeclaration(
            name=str(tool_data.get("name", tool_id)),
            bin=bin_name,
            install=str(tool_data.get("install", "")),
            version_range=version_range,
            platform=platform,
            commands=commands,
            verify_cmd=str(tool_data.get("verify_cmd", "")),
            expected_exit=expected_exit,
        )
    return parsed


def validate_pack_dict(data: Any) -> DomainPackV2:
    """Validate a raw dictionary against the supported Domain Pack v2/v4 schemas."""
    if not isinstance(data, dict):
        raise ValidationError("Pack data must be a dictionary")

    if "schema_version" not in data:
        raise ValidationError("Missing required field: 'schema_version'")
    schema_version = str(data["schema_version"])
    if schema_version not in _SUPPORTED_SCHEMA_VERSIONS:
        raise ValidationError(
            f"Invalid schema_version '{data['schema_version']}' (supported: 2.0, 2.1, 4.0)"
        )

    required_fields = (
        ["industry", "domain", "version"]
        if schema_version == "4.0"
        else ["industry", "domain", "version", "stacks", "functions"]
    )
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

    raw_stacks = data.get("stacks", {}) if schema_version == "4.0" else data["stacks"]
    raw_functions = data.get("functions", {}) if schema_version == "4.0" else data["functions"]
    if not isinstance(raw_stacks, dict):
        raise ValidationError("Field 'stacks' must be a dict")
    if not isinstance(raw_functions, dict):
        raise ValidationError("Field 'functions' must be a dict")

    # Parse stacks
    parsed_stacks: Dict[str, StackDefinition] = {}
    for stack_id, stack_data in raw_stacks.items():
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
    for func_id, func_data in raw_functions.items():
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

            parsed_tasks: Dict[str, TaskDefinition] = {
                t_id: _parse_task_definition(t_id, t_data, f"workflow '{wf_id}'")
                for t_id, t_data in raw_tasks.items()
            }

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

    parsed_graph = _parse_graph(data["graph"]) if "graph" in data else None
    parsed_link_blocks = (
        _parse_link_blocks(data["link_blocks"], parsed_graph.nodes if parsed_graph else None)
        if "link_blocks" in data
        else []
    )
    parsed_tools = _parse_tools(data["tools"]) if "tools" in data else {}
    gold_key_ref = data.get("gold_key_ref")
    if gold_key_ref is not None and not isinstance(gold_key_ref, (dict, str)):
        raise ValidationError("Field 'gold_key_ref' must be a dict or string")

    return DomainPackV2(
        schema_version=schema_version,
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
        graph=parsed_graph,
        link_blocks=parsed_link_blocks,
        tools=parsed_tools,
        gold_key_ref=deepcopy(gold_key_ref) if gold_key_ref is not None else None,
    )


def estimate_pack_tokens(pack: DomainPackV2) -> int:
    """Provide a conservative heuristic token count estimate (~4 chars per token)."""
    serialized = json.dumps(pack.to_dict(), ensure_ascii=False)
    return max(1, len(serialized) // 4)
