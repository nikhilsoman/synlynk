# synlynk/graph_reconcile.py
"""Compare the incrementally refreshed graph with a clean full rebuild."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from synlynk.graph_schema import (
    Graph,
    GraphSchemaError,
    load_graph,
    normalize_graph,
    resolve_graph_path,
)

NODE_ATTRS = ("file", "line", "source_file", "source_location", "label")


@dataclass
class GraphDiff:
    """Structural and attribute diff between incremental and clean graphs."""

    missing_nodes: list[str] = field(default_factory=list)
    extra_nodes: list[str] = field(default_factory=list)
    changed_nodes: list[str] = field(default_factory=list)
    missing_edges: list[tuple] = field(default_factory=list)
    extra_edges: list[tuple] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not (
            self.missing_nodes
            or self.extra_nodes
            or self.changed_nodes
            or self.missing_edges
            or self.extra_edges
        )


def _strip(value: str, roots: Iterable[str]) -> str:
    for root in roots:
        if root and value.startswith(root):
            return value[len(root) :]
    return value


def _edge_key(edge: dict[str, Any], roots: Iterable[str]) -> tuple[str, ...]:
    if not isinstance(edge, dict) or edge.get("source") is None or edge.get("target") is None:
        raise GraphSchemaError("graph edge missing required 'source' or 'target'")
    src = _strip(str(edge["source"]), roots)
    tgt = _strip(str(edge["target"]), roots)
    rel = str(edge.get("relation", ""))
    if edge.get("source_location") is not None:
        return (src, tgt, rel, _strip(str(edge["source_location"]), roots))
    return (src, tgt, rel)


def _index(graph: Graph, roots: Iterable[str]) -> tuple[dict[str, tuple[str, ...]], set[tuple[str, ...]]]:
    root_list = tuple(sorted((r for r in roots if r), key=len, reverse=True))
    nodes: dict[str, tuple[str, ...]] = {}
    for n in graph.nodes:
        if not isinstance(n, dict) or not n.get("id"):
            raise GraphSchemaError("graph node missing required 'id'")
        node_id = _strip(str(n["id"]), root_list)
        nodes[node_id] = tuple(
            _strip("" if n.get(a) is None else str(n.get(a)), root_list) for a in NODE_ATTRS
        )
    edges = {_edge_key(e, root_list) for e in graph.edges}
    return nodes, edges


def _as_graph(doc: Graph | dict[str, Any]) -> Graph:
    if isinstance(doc, Graph):
        return doc
    return normalize_graph(doc, strict=True)


def diff_graphs(
    incremental: Graph | dict[str, Any],
    full: Graph | dict[str, Any],
    roots: Iterable[str] = (),
) -> GraphDiff:
    """Compare ``incremental`` against ``full`` across node/edge presence and consumer attributes.

    Accepts normalized ``Graph`` objects or raw graph dicts (normalized via
    ``synlynk.graph_schema.normalize_graph``). Raises ``GraphSchemaError`` if
    either input is malformed or contains nodes missing ``id``.
    """
    inc_n, inc_e = _index(_as_graph(incremental), roots)
    full_n, full_e = _index(_as_graph(full), roots)
    return GraphDiff(
        missing_nodes=sorted(set(full_n) - set(inc_n)),
        extra_nodes=sorted(set(inc_n) - set(full_n)),
        changed_nodes=sorted(k for k in set(inc_n) & set(full_n) if inc_n[k] != full_n[k]),
        missing_edges=sorted(full_e - inc_e),
        extra_edges=sorted(inc_e - full_e),
    )


def _root_prefixes(path: Path) -> list[str]:
    raw = str(path).rstrip("/") + "/"
    resolved = str(path.resolve()).rstrip("/") + "/"
    return [resolved, raw] if resolved != raw else [raw]


def _load_reconcile_graph(repo_root: str, label: str) -> Graph:
    try:
        return load_graph(resolve_graph_path(repo_root), strict=True)
    except GraphSchemaError as exc:
        raise GraphSchemaError(f"{label} graph invalid: {exc}") from exc
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise GraphSchemaError(f"{label} graph unreadable: {exc}") from exc


def reconcile(repo_root: str) -> GraphDiff:
    """Refresh incrementally, then rebuild in a scratch copy with no cache and diff.

    Fails closed by raising ``RuntimeError`` if extraction fails, or
    ``GraphSchemaError`` if either resolved graph is missing, unreadable,
    corrupt JSON, or malformed (such as a node missing ``id``).
    """
    from synlynk.scan import _run_graphify_extract

    if not _run_graphify_extract(repo_root):
        raise RuntimeError("incremental refresh failed")
    incremental = _load_reconcile_graph(repo_root, "incremental")
    with tempfile.TemporaryDirectory() as tmp:
        clean_root = Path(tmp) / "clean"
        shutil.copytree(repo_root, clean_root, ignore=shutil.ignore_patterns(".synlynk", ".git"))
        (clean_root / ".git").symlink_to((Path(repo_root) / ".git").resolve())
        if not _run_graphify_extract(str(clean_root)):
            raise RuntimeError("clean rebuild failed")
        full = _load_reconcile_graph(str(clean_root), "clean rebuild")
        roots = tuple(
            sorted(
                set(_root_prefixes(Path(repo_root)) + _root_prefixes(clean_root)),
                key=len,
                reverse=True,
            )
        )
    return diff_graphs(incremental, full, roots=roots)
