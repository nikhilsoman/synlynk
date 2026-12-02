# synlynk/graph_coverage.py
"""In-scope source inventory and coverage of a graph against it."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".rb", ".c", ".h", ".cpp")
EXCLUDE_PREFIXES = (".synlynk/", "node_modules/", "vendor/", "docs/archive/", "website/", "scratch/")
EXCLUDE_RULES = {"suffix_allowlist": SOURCE_SUFFIXES, "path_prefixes": EXCLUDE_PREFIXES}  # Seam for T8/T9 with no caller yet.


class InventoryError(RuntimeError):
    """The in-scope file inventory could not be established (e.g. git failed)."""


@dataclass
class Coverage:
    total: int
    covered: int
    missing: list[str] = field(default_factory=list)
    empty_accounted: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        # Seam for T8/T9 with no caller yet.
        return not self.missing


def _in_scope(path: str) -> bool:
    return path.endswith(SOURCE_SUFFIXES) and not path.startswith(EXCLUDE_PREFIXES)


def _git(repo_root: str, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=repo_root, capture_output=True, text=True)
    if res.returncode != 0:
        raise InventoryError(res.stderr.strip() or f"git {' '.join(args)} failed")
    return res.stdout


def tracked_in_scope_files(repo_root: str) -> list[str]:
    return sorted(p for p in _git(repo_root, "ls-files").splitlines() if _in_scope(p))


def dirty_in_scope_paths(repo_root: str) -> list[str]:
    """Modified, deleted or untracked in-scope files — Graphify reads the working tree."""
    # Seam for T8/T9 with no caller yet.
    paths = []
    for line in _git(repo_root, "status", "--porcelain", "--untracked-files=all").splitlines():
        path = line[3:].split(" -> ")[-1].strip('"')
        if _in_scope(path):
            paths.append(path)
    return sorted(set(paths))


def _is_blank(repo_root: str, rel: str) -> bool:
    try:
        return not (Path(repo_root) / rel).read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return False


def compute_coverage(repo_root: str, nodes: list[dict]) -> Coverage:
    in_scope = tracked_in_scope_files(repo_root)
    seen = {str(n.get("file")) for n in nodes if n.get("file")}
    absent = [p for p in in_scope if p not in seen]
    empty = [p for p in absent if _is_blank(repo_root, p)]
    missing = [p for p in absent if p not in set(empty)]
    return Coverage(len(in_scope), len(in_scope) - len(missing), missing, empty)
