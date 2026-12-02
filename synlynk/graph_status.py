# synlynk/graph_status.py
"""current / stale / partial / unavailable — the only vocabulary consumers may use."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from synlynk.graph_coverage import Coverage, InventoryError, compute_coverage
from synlynk.graph_schema import GraphSchemaError, load_graph, resolve_graph_path


class GraphStatus(str, Enum):
    CURRENT = "current"
    STALE = "stale"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


@dataclass
class GraphEvaluation:
    """Graph evaluation summary.

    An UNAVAILABLE result reports stale=False, partial=False, coverage=None and must
    not be read as reassurance.
    """
    status: GraphStatus
    reasons: list[str] = field(default_factory=list)
    coverage: Coverage | None = None
    built_at_commit: str = ""
    stale: bool = False
    partial: bool = False


def _unavailable(reason: str) -> GraphEvaluation:
    return GraphEvaluation(GraphStatus.UNAVAILABLE, [reason])


def _generation_manifest(graph_path: str) -> dict:
    manifest = Path(graph_path).with_name("generation.json")
    try:
        return json.loads(manifest.read_text()) if manifest.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def evaluate_graph(repo_root: str, head: str) -> GraphEvaluation:
    try:
        path = resolve_graph_path(repo_root)
        if not os.path.isfile(path):
            return _unavailable("graph file missing")
        graph = load_graph(path)
    except GraphSchemaError as exc:
        return _unavailable(str(exc))
    try:
        coverage = compute_coverage(repo_root, graph.nodes)
    except InventoryError as exc:
        return _unavailable(f"inventory failed: {exc}")
    if coverage.total == 0:
        return _unavailable("no in-scope source files")
    manifest = _generation_manifest(path)
    reasons = list(graph.problems)
    partial = bool(graph.problems) or bool(coverage.missing) or bool(manifest.get("extraction_errors"))
    if coverage.missing:
        reasons.append(f"{len(coverage.missing)} of {coverage.total} in-scope files missing from graph")
    reasons += [f"extraction error: {e}" for e in manifest.get("extraction_errors", [])]
    stamp = str(manifest.get("commit") or graph.built_at_commit)
    stale = (not head) or stamp != head or manifest.get("worktree_clean") is False
    if stale:
        why = "built from a dirty worktree" if manifest.get("worktree_clean") is False else \
            f"built at {stamp or 'unknown'}, head {head or 'unknown'}"
        reasons.append(why)
    status = GraphStatus.STALE if stale else GraphStatus.PARTIAL if partial else GraphStatus.CURRENT
    return GraphEvaluation(status, reasons, coverage, stamp, stale, partial)
