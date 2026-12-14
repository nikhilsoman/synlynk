# synlynk/graph_schema.py
"""The only module that knows Graphify's JSON shape.

Consumers call ``load_repo_graph`` and get normalized nodes (``file``, ``line``)
and edges (``relation``). Graphify graphs carry no schema version, so safety is
structural validation here plus the pinned extractor version recorded in the
generation manifest (see ``synlynk._constants.SUPPORTED_GRAPHIFY_VERSIONS``).
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ADAPTER_VERSION = 1
CALL_RELATIONS = frozenset({"calls"})
INFERRED_RELATIONS = frozenset({"indirect_call", "references"})
KNOWN_RELATIONS = frozenset(
    {"calls", "contains", "imports", "imports_from", "rationale_for", "references", "indirect_call"}
)


class GraphSchemaError(ValueError):
    """The file is not a usable Graphify graph."""


@dataclass
class Graph:
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    built_at_commit: str = ""
    problems: list[str] = field(default_factory=list)


def _line_number(location: Any) -> int | None:
    text = str(location or "").lstrip("Ll")
    return int(text) if text.isdigit() else None


def normalize_graph(data: Any, *, strict: bool = False) -> Graph:
    """Validate and normalize a raw Graphify or legacy graph payload.

    When ``strict=True``, malformed node or edge entries (such as a node missing
    ``id`` or an edge missing ``source``/``target``) raise ``GraphSchemaError``
    instead of being skipped.
    """
    if not isinstance(data, dict):
        raise GraphSchemaError("graph document is not an object")
    raw_nodes = data.get("nodes")
    raw_edges = data["edges"] if "edges" in data else data.get("links")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise GraphSchemaError("graph needs list-valued 'nodes' and 'links'/'edges'")
    nodes: list[dict[str, Any]] = []
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            if strict:
                raise GraphSchemaError("graph node is not an object")
            continue
        if not raw.get("id"):
            if strict:
                raise GraphSchemaError("graph node missing required 'id'")
            continue
        node = dict(raw)
        if not node.get("file") and node.get("source_file"):
            node["file"] = str(node["source_file"])
        if node.get("line") is None:
            node["line"] = _line_number(node.get("source_location"))
        nodes.append(node)
    edges: list[dict[str, Any]] = []
    for raw in raw_edges:
        if not isinstance(raw, dict):
            if strict:
                raise GraphSchemaError("graph edge is not an object")
            continue
        if strict and (raw.get("source") is None or raw.get("target") is None):
            raise GraphSchemaError("graph edge missing required 'source' or 'target'")
        edge = dict(raw)
        if not edge.get("relation") and edge.get("kind"):
            edge["relation"] = edge["kind"]  # legacy fixtures/graphs
        edges.append(edge)
    ids = {str(n["id"]) for n in nodes}
    dangling = sum(
        1 for e in edges if str(e.get("source")) not in ids or str(e.get("target")) not in ids
    )
    problems = [f"{dangling} edge(s) reference missing nodes"] if dangling else []
    return Graph(nodes, edges, str(data.get("built_at_commit") or ""), problems)


def load_graph(path: str | Path, *, strict: bool = False) -> Graph:
    """Load and normalize a graph JSON file, raising GraphSchemaError on failure."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8", errors="ignore"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GraphSchemaError(f"cannot read graph: {exc}") from exc
    return normalize_graph(data, strict=strict)


def resolve_artifact_path(repo_root: str, name: str) -> str:
    """Resolve an artifact after verifying the whole current generation."""
    if not name or Path(name).name != name or name in {".", ".."}:
        raise GraphSchemaError("artifact name must be a plain filename")
    pointer = Path(repo_root, ".synlynk", "graph", "current.json")
    if not pointer.exists():
        raise GraphSchemaError("published generation pointer is missing")
    try:
        pointer_doc = json.loads(pointer.read_text(encoding="utf-8"))
        if not isinstance(pointer_doc, dict):
            raise GraphSchemaError("pointer document is not an object")
        gen = pointer_doc.get("generation")
        if not isinstance(gen, str) or not gen or "/" in gen or ".." in gen:
            raise GraphSchemaError("pointer missing valid generation id")
        gdir = Path(repo_root, ".synlynk", "graph", "generations", gen)
        manifest = json.loads((gdir / "generation.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise GraphSchemaError("generation manifest is not an object")
        artifacts = manifest.get("artifacts")
        if not isinstance(artifacts, dict):
            raise GraphSchemaError("generation manifest missing artifacts")
        for artifact_name, expected in artifacts.items():
            if (
                not isinstance(artifact_name, str)
                or not artifact_name
                or Path(artifact_name).name != artifact_name
                or artifact_name in {".", ".."}
            ):
                raise GraphSchemaError("generation manifest contains an invalid artifact name")
            artifact = gdir / artifact_name
            try:
                digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
            except OSError as exc:
                raise GraphSchemaError(f"published {artifact_name} unreadable: {exc}") from exc
            if not isinstance(expected, str) or expected != digest:
                raise GraphSchemaError(
                    f"published {artifact_name} hash does not match its manifest"
                )
    except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
        if isinstance(exc, GraphSchemaError):
            raise
        raise GraphSchemaError(f"published generation unreadable: {exc}") from exc
    if name not in artifacts:
        raise GraphSchemaError(f"published {name} hash does not match its manifest")
    return str(gdir / name)


def resolve_graph_path(repo_root: str) -> str:
    """The published, hash-verified graph. Fails closed once a pointer exists.

    No pointer  -> legacy .synlynk/graphify-out/graph.json (pre-migration repos only).
    Pointer     -> that generation, or GraphSchemaError (never a silent legacy fallback).
    """
    pointer = Path(repo_root, ".synlynk", "graph", "current.json")
    if not pointer.exists():
        return os.path.join(repo_root, ".synlynk", "graphify-out", "graph.json")
    return resolve_artifact_path(repo_root, "graph.json")


repo_graph_path = resolve_graph_path  # T3 name kept until all callers move


def load_repo_graph(repo_root: str) -> Graph | None:
    """Consumer entry point: the repo's graph, or None when missing/corrupt."""
    try:
        return load_graph(repo_graph_path(repo_root))
    except GraphSchemaError:
        return None


def edges_with_relation(graph: Graph, relations: frozenset[str]) -> list[dict[str, Any]]:
    """Return all normalized edges whose relation is in ``relations``."""
    return [e for e in graph.edges if e.get("relation") in relations]
