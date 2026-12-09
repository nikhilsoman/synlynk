"""Human-readable CLI queries for Domain Pack v2 workspaces."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from synlynk.domain_pack_loader import (
    load_builtin_pack,
    load_cached_pack,
    load_domain_pack,
    load_workspace_pack,
)


def _graph_path(workspace_root: str) -> Path:
    return Path(workspace_root) / ".synlynk" / "domaingraph.json"


def _read_graph(workspace_root: str) -> tuple[str, Optional[dict]]:
    path = _graph_path(workspace_root)
    if not path.exists():
        return "missing", None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "invalid", None
    if not isinstance(value, dict):
        return "invalid", None
    pack = value.get("pack")
    if not isinstance(pack, dict):
        return "invalid", None
    if not isinstance(pack.get("domain"), str) or not isinstance(pack.get("version"), str):
        return "invalid", None
    for key in ("code_to_domain_index", "doc_to_domain_index", "task_index"):
        if not isinstance(value.get(key), dict):
            return "invalid", None
    return "compiled", value


def _candidate_ids(workspace_root: str) -> set[str]:
    directories = (
        Path(__file__).parent / "packs",
        Path(os.path.expanduser("~")) / ".synlynk" / "cache" / "packs",
        Path(workspace_root) / ".synlynk" / "packs",
    )
    return {
        path.stem
        for directory in directories
        if directory.is_dir()
        for path in directory.glob("*.json")
    }


def _pack_source(workspace_root: str, domain_id: str) -> str:
    if load_workspace_pack(workspace_root, domain_id) is not None:
        return "workspace"
    if load_cached_pack(domain_id) is not None:
        return "cache"
    return "built-in"


def cmd_domain_list(workspace_root: str = ".") -> int:
    """List valid domain packs using the loader's resolution precedence."""
    graph_state, graph = _read_graph(workspace_root)
    active_pack = graph["pack"] if graph_state == "compiled" and graph else {}
    active = (active_pack.get("domain"), active_pack.get("version"))

    available = []
    for domain_id in sorted(_candidate_ids(workspace_root)):
        pack = load_domain_pack(domain_id, workspace_root)
        if pack is not None:
            available.append((domain_id, pack.version, _pack_source(workspace_root, domain_id)))

    print("DOMAIN PACKS")
    print("ID                       VERSION    SOURCE         STATUS")
    if all((domain_id, version) != active for domain_id, version, _ in available):
        if all(isinstance(value, str) and value for value in active):
            print(f"{active[0]:<24} {active[1]:<10} {'compiled-graph':<14} active")
    for domain_id, version, source in available:
        status = "active" if (domain_id, version) == active else "available"
        print(f"{domain_id:<24} {version:<10} {source:<14} {status}")
    return 0


def cmd_domain_inspect(domain_id: str, workspace_root: str = ".") -> int:
    """Render a domain pack's function/workflow and stack hierarchy."""
    pack = load_domain_pack(domain_id, workspace_root)
    if pack is None:
        print(f"Error: domain pack '{domain_id}' was not found")
        return 1

    print(pack.display_name or pack.domain)
    print(f"Domain: {pack.domain}")
    print(f"Industry: {pack.industry}")
    print(f"Version: {pack.version}")
    print("Stacks:")
    for stack_id, stack in sorted(pack.stacks.items()):
        print(f"  {stack_id}: {stack.name}")
    print("Functions:")
    for function_id, function in sorted(pack.functions.items()):
        print(f"  {function_id}: {function.name}")
        for workflow_id, workflow in sorted(function.workflows.items()):
            print(f"    {workflow_id}: {workflow.name}")
    return 0


def cmd_domain_status(workspace_root: str = ".") -> int:
    """Report the current workspace's compiled Domain-Graph state."""
    path = _graph_path(workspace_root)
    graph_state, graph = _read_graph(workspace_root)
    print("DOMAIN GRAPH STATUS")
    if graph_state == "missing":
        print("State: not compiled")
        print(f"Path: {path}")
        return 0
    if graph_state == "invalid" or graph is None:
        print("State: invalid")
        print(f"Path: {path}")
        return 0

    pack = graph["pack"]
    domain_id = pack.get("domain", "unknown")
    version = pack.get("version", "unknown")
    print("State: compiled")
    print(f"Active pack: {domain_id}@{version}")
    print(f"Built at: {graph.get('built_at', 'unknown')}")
    print(f"Code mappings: {len(graph.get('code_to_domain_index', {}))}")
    print(f"Doc mappings: {len(graph.get('doc_to_domain_index', {}))}")
    print(f"Tasks: {len(graph.get('task_index', {}))}")
    print(f"Path: {path}")
    return 0
