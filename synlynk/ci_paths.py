"""Changed-path classification and test selection for CI.

A changeset is bookkeeping-only when every changed file is in the exempt
set from the v0.25.5 CI stabilization spec. ``docs/superpowers/**`` and
``README.md`` are intentionally not exempt: specs govern architecture, and
the README test-count gate has to run when that file changes.
"""
from __future__ import annotations

import re
from pathlib import Path

_SPEC_PLAN_PREFIXES = ("docs/superpowers/specs/", "docs/superpowers/plans/")
_SPEC_PLAN_REFERENCE = re.compile(
    r"""docs/superpowers/(?:specs|plans)\b|["']docs["']\s*[/,]\s*"""
    r"""["']superpowers["']\s*[/,]\s*(?:["'](?:specs|plans)["']|[a-zA-Z_]\w*)"""
)

# Closed exempt set. Anything else, including other markdown, runs the suite.
_EXEMPT_EXACT = frozenset(
    {
        "CHANGELOG.md",
        ".gitattributes",
        ".gitignore",
        "roadmap.md",
        "todo.md",
        ".synlynk/config.json",
    }
)

_EXEMPT_PREFIXES = (
    "project-docs/",
    "docs/blog/",
    "docs/brainstorm/",
)


def is_bookkeeping_path(path: str) -> bool:
    """Return whether one repo-relative path is exempt bookkeeping."""
    normalized = str(path).strip().replace("\\", "/")
    if not normalized or normalized in {".", "/"}:
        return False
    if normalized in _EXEMPT_EXACT:
        return True
    return any(normalized.startswith(prefix) for prefix in _EXEMPT_PREFIXES)


def is_bookkeeping_only(changed_files) -> bool:
    """Return whether every changed path is bookkeeping.

    An empty list is not bookkeeping-only: a missing diff must run the suite.
    """
    files = [str(path) for path in changed_files if str(path).strip()]
    if not files:
        return False
    return all(is_bookkeeping_path(path) for path in files)


def spec_plan_test_paths(repo_root: Path) -> list[str]:
    """Find test sources referencing the spec/plan trees.

    Include fixture paths and prose references conservatively. Reads can go
    through application code, so looking for file I/O in tests would miss
    consumers.
    """
    return [
        path.relative_to(repo_root).as_posix()
        for path in sorted((repo_root / "tests").rglob("test_*.py"))
        if _SPEC_PLAN_REFERENCE.search(path.read_text(encoding="utf-8"))
    ]


def select_test_paths(changed_files, repo_root: Path = Path(".")) -> list[str]:
    """Select the spec/plan tests for a spec/plan-only diff."""
    files = list(changed_files)
    if files and all(path.startswith(_SPEC_PLAN_PREFIXES) for path in files):
        return spec_plan_test_paths(repo_root) or ["tests/"]
    return ["tests/"]
