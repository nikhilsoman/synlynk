# synlynk/graph_generation.py
"""Immutable graph generations: manifest, fingerprint, whole-build lock, atomic pointer."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from synlynk.graph_coverage import (
    EXCLUDE_RULES,
    compute_coverage,
    dirty_in_scope_paths,
    tracked_in_scope_files,
)
from synlynk.graph_schema import ADAPTER_VERSION, load_graph

MANIFEST_NAME = "generation.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _head(repo_root: str) -> str:
    res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else ""


def _file_hashes(repo_root: str) -> dict[str, str]:
    root = Path(repo_root)
    return {
        rel: _sha256(root / rel)
        for rel in tracked_in_scope_files(repo_root)
        if (root / rel).is_file()
    }


def fingerprint(repo_root: str) -> str:
    """HEAD + in-scope file hashes + dirty list. Equal before and after extraction => inputs were stable."""
    root = Path(repo_root)
    dirty = {
        rel: (_sha256(root / rel) if (root / rel).is_file() else None)
        for rel in dirty_in_scope_paths(repo_root)
    }
    payload = [_head(repo_root), _file_hashes(repo_root), dirty]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def build_manifest(
    repo_root: str,
    graph_path: str | Path,
    *,
    extractor: str,
    release_id: str,
    errors: list[str] | None = None,
) -> dict:
    """Build a generation manifest binding snapshot, cleanliness, coverage, and artifact hashes."""
    gpath = Path(graph_path)
    graph = load_graph(gpath)
    coverage = compute_coverage(repo_root, graph.nodes)
    return {
        "schema": 1,
        "adapter_version": ADAPTER_VERSION,
        "extractor": extractor,
        "release_id": release_id,
        "commit": _head(repo_root),
        "worktree_clean": not dirty_in_scope_paths(repo_root),
        "fingerprint": fingerprint(repo_root),
        "include_rules": "git-tracked source files",
        "exclude_rules": {k: list(v) for k, v in EXCLUDE_RULES.items()},
        "files": _file_hashes(repo_root),
        "coverage": {
            "total": coverage.total,
            "covered": coverage.covered,
            "missing": coverage.missing,
            "empty_accounted": coverage.empty_accounted,
        },
        "extraction_errors": list(errors or []),
        "artifacts": {"graph.json": _sha256(gpath)},
    }


def generation_id(manifest: dict) -> str:
    """Content-addressed generation id combining commit prefix and manifest digest."""
    digest = hashlib.sha256(
        json.dumps(
            [
                manifest["commit"],
                manifest["files"],
                manifest["extractor"],
                manifest["adapter_version"],
                manifest["artifacts"],
                manifest["worktree_clean"],
                manifest["fingerprint"],
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return f"{manifest['commit'][:12]}-{digest[:8]}"
