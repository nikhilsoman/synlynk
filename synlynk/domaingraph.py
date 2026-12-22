"""Compile the workspace Domain-Graph and expose cross-index queries.

The compiler is deliberately offline and deterministic.  A domain pack supplies
the semantic vocabulary, while workspace manifests, source files, the optional
Graphify AST graph, and markdown documents supply the local coordinates.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from synlynk.domain_pack_composition import ComposedPack
from synlynk.domain_pack_schema import DomainPackV2, StackDefinition
from synlynk.docgraph import build_docgraph


_SKIP_DIRS = {
    ".git", ".synlynk", ".venv", "venv", "env", "node_modules", "build",
    "dist", "target", "__pycache__", "worktrees", ".pytest_cache",
}


def _normalise(path: str) -> str:
    return str(path).replace("\\", "/").lstrip("./")


def _workspace_files(root: Path) -> Iterable[Path]:
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        for filename in sorted(files):
            yield Path(directory) / filename


def _workspace_dirs(root: Path) -> Iterable[Path]:
    for directory, dirs, _files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        for dirname in dirs:
            yield Path(directory) / dirname


def _matches(path: str, pattern: str) -> bool:
    path = _normalise(path)
    pattern = _normalise(pattern)
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(Path(path).name, pattern)


def _active_stacks(root: Path, pack: DomainPackV2) -> Dict[str, List[str]]:
    """Return stack ids and the manifest markers that activated each stack."""
    entries = [
        _normalise(str(path.relative_to(root)))
        for path in (*_workspace_files(root), *_workspace_dirs(root))
    ]
    active: Dict[str, List[str]] = {}
    for stack_id, stack in pack.stacks.items():
        matches = sorted({
            path for path in entries
            if any(_matches(path, pattern) for pattern in stack.manifest_patterns)
        })
        if matches:
            active[stack_id] = matches
    return active


def _code_extensions(stack: StackDefinition) -> Set[str]:
    target = f"{stack.ecosystem} {stack.name}".lower()
    extensions: Set[str] = set()
    mapping = {
        "python": {".py"},
        "typescript": {".ts", ".tsx"},
        "javascript": {".js", ".jsx"},
        "kotlin": {".kt", ".kts"},
        "jvm": {".kt", ".kts"},
        "swift": {".swift"},
        "apple": {".swift"},
        "rust": {".rs"},
        "go": {".go"},
        "terraform": {".tf"},
    }
    for key, values in mapping.items():
        if key in target:
            extensions.update(values)
    return extensions


def _first_function(pack: DomainPackV2, stack_id: str) -> str:
    for function_id, function in pack.functions.items():
        for workflow in function.workflows.values():
            for task in workflow.tasks.values():
                if not task.required_stacks or stack_id in task.required_stacks:
                    return function_id
    return next(iter(pack.functions), "")


def _task_metadata(pack: DomainPackV2) -> tuple[Dict[str, Dict[str, Any]], Dict[str, List[str]]]:
    tasks: Dict[str, Dict[str, Any]] = {}
    tools: Dict[str, List[str]] = {}
    for function_id, function in pack.functions.items():
        for workflow_id, workflow in function.workflows.items():
            for task_id, task in workflow.tasks.items():
                task_tools = list(task.tools)
                for stack_id in task.required_stacks:
                    stack = pack.stacks.get(stack_id)
                    if stack:
                        task_tools.extend(stack.tools)
                unique_tools = sorted(set(task_tools))
                tasks[task_id] = {
                    "function": function_id,
                    "workflow": workflow_id,
                    "tools": unique_tools,
                }
                tools[task_id] = unique_tools
    return tasks, tools


def _input_mtimes(root: Path, pack: DomainPackV2, active: Dict[str, List[str]]) -> Dict[str, int]:
    paths: Set[str] = {str(root / path) for values in active.values() for path in values}
    pack_candidates = [
        root / ".synlynk" / "packs" / f"{pack.domain}.json",
        Path(__file__).parent / "packs" / f"{pack.domain}.json",
    ]
    for candidate in pack_candidates:
        if candidate.exists():
            paths.add(str(candidate))
            break
    mtimes: Dict[str, int] = {}
    for raw_path in sorted(paths):
        try:
            mtimes[_normalise(os.path.relpath(raw_path, root))] = Path(raw_path).stat().st_mtime_ns
        except OSError:
            continue
    return mtimes


def _load_fresh(path: Path, mtimes: Dict[str, int]) -> Optional[dict]:
    try:
        graph = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if graph.get("input_mtimes") == mtimes:
        return graph
    return None


def _add_reverse(index: Dict[str, List[str]], key: str, value: str) -> None:
    if not key:
        return
    index.setdefault(key, []).append(value)


def _build_code_index(root: Path, pack: DomainPackV2, active: Dict[str, List[str]]) -> Dict[str, dict]:
    result: Dict[str, dict] = {}
    all_files = list(_workspace_files(root))
    for stack_id, manifest_paths in active.items():
        stack = pack.stacks[stack_id]
        extensions = _code_extensions(stack)
        candidates = list(dict.fromkeys([
            *[
                path for path in all_files
                if path.suffix.lower() in extensions or any(_matches(str(path.relative_to(root)), p) for p in stack.manifest_patterns)
            ],
            *[root / manifest_path for manifest_path in manifest_paths],
        ]))
        matched_by = "manifest:" + ",".join(manifest_paths)
        function_id = _first_function(pack, stack_id)
        for path in candidates:
            relative = _normalise(str(path.relative_to(root)))
            result.setdefault(relative, {
                "industry": pack.industry,
                "domain": pack.domain,
                "stack": stack_id,
                "function": function_id,
                "matched_by": matched_by,
            })

    from synlynk.graph_schema import load_repo_graph

    ast_graph = load_repo_graph(str(root))
    for node in ast_graph.nodes if ast_graph else []:
        if not node.get("file"):
            continue
        relative = _normalise(str(node["file"]))
        metadata = result.get(relative)
        if metadata and node.get("id"):
            result[str(node["id"])] = dict(metadata, file=relative)
    return result


def compile_domain_graph(workspace_root: str, pack: DomainPackV2 | ComposedPack) -> dict:
    """Compile or load a fresh ``.synlynk/domaingraph.json`` sidecar."""
    from synlynk.domain_pack_activation import resolve

    active = resolve(workspace_root)
    if active.managed:
        return active.generation["graph"] if active.generation else {}
    return _compile_domain_graph(workspace_root, pack)


def compile_candidate_graph(workspace_root: str, pack: ComposedPack) -> dict:
    """Compile a staged composition without reading or publishing active sidecars."""
    with tempfile.TemporaryDirectory() as temp:
        return _compile_domain_graph(workspace_root, pack, draft_docgraph=Path(temp) / "docgraph.json")


def _compile_domain_graph(
    workspace_root: str, pack: DomainPackV2 | ComposedPack, *, draft_docgraph: Path | None = None,
) -> dict:
    root = Path(workspace_root).resolve()
    output = root / ".synlynk" / "domaingraph.json"
    composition = pack if isinstance(pack, ComposedPack) else None
    resolved = composition.pack if composition is not None else pack
    active = _active_stacks(root, resolved)
    if composition is None:
        mtimes = _input_mtimes(root, resolved, active)
        fresh = _load_fresh(output, mtimes)
        if fresh is not None:
            from synlynk.graph_generation import graph_provenance

            return dict(fresh, graph=graph_provenance(str(root)))

    pack = resolved
    code_index = _build_code_index(root, pack, active)
    doc_graph = build_docgraph(str(root), output_path=draft_docgraph)
    task_index, task_tools = _task_metadata(pack)
    doc_index: Dict[str, dict] = {}
    domain_to_code: Dict[str, List[str]] = {}
    domain_to_doc: Dict[str, List[str]] = {}

    for code_path, metadata in code_index.items():
        for key in (metadata["domain"], metadata["stack"], metadata["function"]):
            _add_reverse(domain_to_code, key, code_path)

    first_function = next(iter(pack.functions.items()), ("", None))
    function_id, function = first_function
    workflow_id = next(iter(function.workflows), "") if function else ""
    workflow = function.workflows.get(workflow_id) if function else None
    task_ids = sorted(workflow.tasks) if workflow else []
    for doc_path in sorted(doc_graph.nodes):
        referenced = set(doc_graph.nodes[doc_path].get("code_references", []))
        matched_code = sorted(
            code_path for code_path in code_index
            if code_path in referenced or code_path in {str(item).split("::", 1)[0] for item in referenced}
        )
        doc_index[doc_path] = {
            "industry": pack.industry,
            "domain": pack.domain,
            "function": function_id,
            "workflow": workflow_id,
            "tasks": task_ids,
            "matched_code": matched_code,
        }
        for key in [pack.domain, function_id, workflow_id, *task_ids]:
            _add_reverse(domain_to_doc, key, doc_path)

    graph = {
        "schema_version": "1.0",
        "pack": {"industry": pack.industry, "domain": pack.domain, "version": pack.version},
        "code_to_domain_index": code_index,
        "doc_to_domain_index": doc_index,
        "domain_to_code_index": {key: sorted(set(values)) for key, values in domain_to_code.items()},
        "domain_to_doc_index": {key: sorted(set(values)) for key, values in domain_to_doc.items()},
        "task_index": task_index,
        "task_tools_index": task_tools,
    }
    if composition is None:
        graph["built_at"] = datetime.now(timezone.utc).isoformat()
        graph["input_mtimes"] = mtimes
    else:
        from synlynk.pack import _with_domain_guidance

        graph["composition_sha256"] = hashlib.sha256(composition.to_bytes()).hexdigest()
        graph = _with_domain_guidance(graph, pack)
        for task_id, metadata in task_index.items():
            task = graph["task_index"][task_id]
            tools = list(task["tools"])
            for stack_id in task["required_stacks"]:
                if stack_id in pack.stacks:
                    tools.extend(pack.stacks[stack_id].tools)
            task.update(
                function=metadata["function"], workflow=metadata["workflow"],
                tools=list(dict.fromkeys(tools)),
            )
    if draft_docgraph is not None:
        return graph
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(graph, indent=2, sort_keys=True), encoding="utf-8")
    from synlynk.graph_generation import graph_provenance

    return dict(graph, graph=graph_provenance(str(root)))


def query_code_domain(graph: dict, file_path: str) -> Optional[dict]:
    """Return domain metadata for an absolute or relative code path/symbol."""
    index = graph.get("code_to_domain_index", {})
    normalized = _normalise(file_path)
    if normalized in index:
        return index[normalized]
    for key, value in index.items():
        normalized_key = _normalise(key)
        if normalized_key == normalized or normalized.endswith("/" + normalized_key):
            return value
    return None


def query_domain_tools(graph: dict, task_id: str) -> List[str]:
    """Return task and required-stack tools from a compiled graph."""
    return list(graph.get("task_tools_index", {}).get(task_id, []))
