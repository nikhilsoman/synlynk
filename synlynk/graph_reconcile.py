# synlynk/graph_reconcile.py
"""Compare the incrementally refreshed graph with a clean full rebuild."""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

NODE_ATTRS = ("source_file", "source_location", "label")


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
        value = value.replace(root, "")
    return value


def _edge_key(edge: dict, roots: Iterable[str]) -> tuple[str, ...]:
    src = _strip(str(edge["source"]), roots)
    tgt = _strip(str(edge["target"]), roots)
    rel = str(edge.get("relation", ""))
    if edge.get("source_location") is not None:
        return (src, tgt, rel, _strip(str(edge["source_location"]), roots))
    return (src, tgt, rel)


def _index(doc: dict, roots: Iterable[str]) -> tuple[dict[str, tuple[str, ...]], set[tuple[str, ...]]]:
    root_list = tuple(roots)
    nodes = {
        _strip(str(n["id"]), root_list): tuple(
            _strip("" if n.get(a) is None else str(n.get(a)), root_list) for a in NODE_ATTRS
        )
        for n in doc.get("nodes", [])
    }
    edges = {_edge_key(e, root_list) for e in doc.get("links", doc.get("edges", []))}
    return nodes, edges


def diff_graphs(incremental: dict, full: dict, roots: Iterable[str] = ()) -> GraphDiff:
    """Compare ``incremental`` against ``full`` across node/edge presence and consumer attributes."""
    inc_n, inc_e = _index(incremental, roots)
    full_n, full_e = _index(full, roots)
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


def reconcile(repo_root: str) -> GraphDiff:
    """Refresh incrementally, then rebuild in a scratch copy with no cache and diff."""
    from synlynk.graph_schema import resolve_graph_path
    from synlynk.scan import _run_graphify_extract

    if not _run_graphify_extract(repo_root):
        raise RuntimeError("incremental refresh failed")
    incremental = json.loads(Path(resolve_graph_path(repo_root)).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        clean_root = Path(tmp) / "clean"
        shutil.copytree(repo_root, clean_root, ignore=shutil.ignore_patterns(".synlynk", ".git"))
        (clean_root / ".git").symlink_to((Path(repo_root) / ".git").resolve())
        if not _run_graphify_extract(str(clean_root)):
            raise RuntimeError("clean rebuild failed")
        full = json.loads(Path(resolve_graph_path(str(clean_root))).read_text(encoding="utf-8"))
        roots = tuple(
            sorted(
                set(_root_prefixes(Path(repo_root)) + _root_prefixes(clean_root)),
                key=len,
                reverse=True,
            )
        )
    return diff_graphs(incremental, full, roots=roots)
