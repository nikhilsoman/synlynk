"""Document Sidecar Knowledge Graph for synlynk (v0.32.1).

Extracts and indexes markdown documents across the workspace (specs, plans,
decisions, project-docs, guides) into an AST-aware knowledge graph persisted at
.synlynk/docgraph.json. Provides reverse code-to-doc lookups for sub-3k context packaging.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

DEFAULT_DOCGRAPH_MAX_AGE_DAYS = 7.0
DEFAULT_DOCGRAPH_MAX_COMMITS = 20


@dataclass
class DocumentNode:
    path: str
    title: str
    doc_type: str
    frontmatter: Dict[str, Any] = field(default_factory=dict)
    headers: List[str] = field(default_factory=list)
    links: List[str] = field(default_factory=list)
    code_references: List[str] = field(default_factory=list)
    issues_and_prs: List[int] = field(default_factory=list)
    sha256: str = ""
    line_count: int = 0


@dataclass
class DocGraph:
    schema_version: str = "1.0"
    built_at: str = ""
    built_at_commit: str = ""
    nodes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    edges: List[Dict[str, Any]] = field(default_factory=list)
    reverse_code_index: Dict[str, List[str]] = field(default_factory=dict)
    reverse_doc_index: Dict[str, List[str]] = field(default_factory=dict)
    broken_links: List[Dict[str, Any]] = field(default_factory=list)
    orphaned_specs: List[str] = field(default_factory=list)

    def get_docs_for_code(self, code_path: str) -> List[str]:
        """Return relative document paths referencing the given code file."""
        norm = code_path.strip().lstrip("/")
        return sorted(self.reverse_code_index.get(norm, []))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def parse_yaml_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Parse YAML frontmatter delimited by leading '---'. Returns (dict, body_text)."""
    if not text.startswith("---"):
        return {}, text

    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text

    raw_yaml = parts[1]
    body = parts[2]

    # Try standard yaml if available, otherwise robust line-by-line fallback
    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(raw_yaml)
        if isinstance(parsed, dict):
            return parsed, body
    except Exception:
        pass

    result: Dict[str, Any] = {}
    for line in raw_yaml.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip().strip("\"'")
            if val.startswith("[") and val.endswith("]"):
                items = [item.strip().strip("\"'") for item in val[1:-1].split(",") if item.strip()]
                result[key] = items
            elif val.lower() == "true":
                result[key] = True
            elif val.lower() == "false":
                result[key] = False
            else:
                result[key] = val
    return result, body


def classify_doc_type(rel_path: str, extensions: Optional[Dict[str, List[str]]] = None) -> str:
    """Classify markdown document by directory or filename convention.

    `extensions` (doc_type -> substring list, from a domain pack's
    doc_type_extensions) is checked after the built-in structural buckets and
    before the general_doc fallback, per spec
    docs/superpowers/specs/2026-11-24-maintainer-full-autonomy-design.md §7.
    """
    norm = rel_path.replace("\\", "/").lower()
    base = os.path.basename(norm)

    if "docs/superpowers/specs/" in norm or norm.startswith("specs/"):
        return "spec"
    if "docs/superpowers/plans/" in norm or norm.startswith("plans/"):
        return "plan"
    if "project-docs/decisions/" in norm or "decisions/" in norm:
        return "decision"
    if "project-docs/devlogs/" in norm or "devlogs/" in norm:
        return "devlog"
    if base == "roadmap.md" or "roadmap" in base:
        return "roadmap"
    if base == "todo.md":
        return "todo"
    if base == "costs.md":
        return "costs"
    if base == "memory.md":
        return "memory"
    if base == "readme.md":
        return "readme"
    if base == "changelog.md":
        return "changelog"
    if "guide" in norm or "tutorial" in norm:
        return "guide"
    if "strategy" in norm:
        return "strategy"
    if "blog" in norm:
        return "blog"

    if extensions:
        for doc_type, substrings in extensions.items():
            for substring in substrings:
                if substring.lower() in norm:
                    return doc_type

    return "general_doc"


def extract_document_node(file_path: str, repo_root: str) -> DocumentNode:
    """Analyze a single markdown document and extract structural metadata."""
    abs_path = os.path.abspath(file_path if os.path.isabs(file_path) else os.path.join(repo_root, file_path))
    rel_path = os.path.relpath(abs_path, repo_root).replace("\\", "/")

    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except OSError:
        return DocumentNode(path=rel_path, title="", doc_type=classify_doc_type(rel_path))

    frontmatter, body = parse_yaml_frontmatter(content)
    lines = content.splitlines()

    # Extract title: frontmatter title > first H1 (# Title) > filename
    title = str(frontmatter.get("title") or "")
    headers: List[str] = []
    if not title:
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("# "):
                title = stripped[2:].strip()
                break

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            headers.append(stripped)

    if not title:
        title = Path(rel_path).stem.replace("-", " ").replace("_", " ").title()

    # Extract links: [text](target)
    links: List[str] = []
    for match in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", content):
        target = match.group(2).strip()
        if target and not target.startswith("#"):
            links.append(target)

    # Extract backticked code and file references
    code_refs: Set[str] = set()
    code_ext_pattern = re.compile(r"^[a-zA-Z0-9_\-\./]+\.(py|js|ts|tsx|jsx|json|md|sh|toml|yaml|yml|rs|go|c|h|cpp)$")
    for match in re.finditer(r"`([^`]+)`", content):
        token = match.group(1).strip()
        if code_ext_pattern.match(token) and not token.startswith("http"):
            code_refs.add(token.lstrip("/"))
        elif "/" in token and not token.startswith("http") and not token.startswith("`"):
            code_refs.add(token.lstrip("/"))

    # Extract issue and PR numbers (#1234, gh:#1234, PR #1234)
    issues_and_prs: Set[int] = set()
    for match in re.finditer(r"(?:#|gh:#|PR\s*#)(\d+)", content, re.IGNORECASE):
        try:
            issues_and_prs.add(int(match.group(1)))
        except ValueError:
            pass

    sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
    doc_type = classify_doc_type(rel_path)

    return DocumentNode(
        path=rel_path,
        title=title,
        doc_type=doc_type,
        frontmatter=frontmatter,
        headers=headers,
        links=links,
        code_references=sorted(code_refs),
        issues_and_prs=sorted(issues_and_prs),
        sha256=sha256,
        line_count=len(lines),
    )


_DOC_SKIP_DIRS = {
    ".git",
    ".synlynk",
    ".worktrees",
    "worktrees",
    ".claude",
    ".gemini",
    ".codex",
    ".grok",
    ".superpowers",
    "test_archive",
    "test_context_output",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".nyc_output",
    ".next",
    "out",
    "target",
    "vendor",
    "tmp",
}


def _find_markdown_files(repo_root: str) -> List[str]:
    """Discover all non-ignored markdown files in the repository."""
    md_files: List[str] = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in _DOC_SKIP_DIRS and not d.startswith(".tmp")]
        for f in files:
            if f.endswith(".md"):
                md_files.append(os.path.join(root, f))
    return md_files


def build_docgraph(repo_root: str, output_path: Optional[str] = None) -> DocGraph:
    """Build the full Document Sidecar Knowledge Graph for the workspace."""
    repo_root = os.path.abspath(repo_root)
    files = _find_markdown_files(repo_root)

    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []
    reverse_code_index: Dict[str, List[str]] = {}
    reverse_doc_index: Dict[str, List[str]] = {}
    broken_links: List[Dict[str, Any]] = []

    # 1. Parse all document nodes
    for fpath in files:
        node = extract_document_node(fpath, repo_root)
        nodes[node.path] = asdict(node)

    # 2. Build edges and cross-indices
    for doc_path, data in nodes.items():
        doc_dir = os.path.dirname(os.path.join(repo_root, doc_path))

        # Index code references
        for code_ref in data.get("code_references", []):
            reverse_code_index.setdefault(code_ref, []).append(doc_path)
            edges.append({
                "source": doc_path,
                "target": code_ref,
                "type": "references_code",
            })

        # Index document links
        for link in data.get("links", []):
            if link.startswith("http://") or link.startswith("https://") or link.startswith("mailto:"):
                continue

            clean_link = link.split("#")[0].strip()
            if not clean_link:
                continue

            # Resolve relative link target
            target_abs = os.path.normpath(os.path.join(doc_dir, clean_link))
            target_rel = os.path.relpath(target_abs, repo_root).replace("\\", "/")

            if os.path.exists(target_abs):
                if target_rel in nodes:
                    reverse_doc_index.setdefault(target_rel, []).append(doc_path)
                    edges.append({
                        "source": doc_path,
                        "target": target_rel,
                        "type": "links_to_doc",
                    })
                else:
                    edges.append({
                        "source": doc_path,
                        "target": target_rel,
                        "type": "links_to_file",
                    })
            else:
                broken_links.append({
                    "source": doc_path,
                    "target": link,
                    "resolved_target": target_rel,
                })

    # 3. Identify orphaned specs (specs with no incoming doc links and no parent_goal)
    orphaned_specs: List[str] = []
    for doc_path, data in nodes.items():
        if data.get("doc_type") == "spec":
            incoming = reverse_doc_index.get(doc_path, [])
            parent_goal = data.get("frontmatter", {}).get("parent_goal")
            if not incoming and not parent_goal:
                orphaned_specs.append(doc_path)

    # 4. Resolve HEAD commit if available
    head_sha = ""
    try:
        from synlynk.scan import _read_git_head_commit_direct

        head_sha = _read_git_head_commit_direct(repo_root)
    except Exception:
        pass

    graph = DocGraph(
        schema_version="1.0",
        built_at=datetime.now(timezone.utc).isoformat(),
        built_at_commit=head_sha,
        nodes=nodes,
        edges=edges,
        reverse_code_index=reverse_code_index,
        reverse_doc_index=reverse_doc_index,
        broken_links=broken_links,
        orphaned_specs=sorted(orphaned_specs),
    )

    if output_path is None:
        output_path = os.path.join(repo_root, ".synlynk", "docgraph.json")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(graph.to_dict(), f, indent=2)

    return graph


def _finite_float(value: Any) -> Optional[float]:
    """Return a finite float, or None for non-numeric and non-finite values.

    ``1e999`` decodes to infinity and oversized JSON integers (e.g. ``10**400``)
    raise ``OverflowError`` in ``float()``.
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return number


def docgraph_thresholds(repo_root: str) -> Tuple[float, int]:
    """Age (days) and commit-distance limits from `.synlynk/config.json`."""
    max_age = DEFAULT_DOCGRAPH_MAX_AGE_DAYS
    max_commits = DEFAULT_DOCGRAPH_MAX_COMMITS
    path = os.path.join(repo_root, ".synlynk", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeError):
        return max_age, max_commits
    if not isinstance(data, dict):
        return max_age, max_commits
    if "docgraph_max_age_days" in data:
        parsed = _finite_float(data["docgraph_max_age_days"])
        if parsed is not None:
            max_age = max(0.0, parsed)
    if "docgraph_max_commits" in data:
        parsed = _finite_float(data["docgraph_max_commits"])
        if parsed is not None:
            try:
                max_commits = max(0, int(parsed))
            except (TypeError, ValueError, OverflowError):
                pass
    return max_age, max_commits


def _parse_built_at(value: str) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _head_commit(repo_root: str) -> str:
    try:
        from synlynk.scan import _read_git_head_commit_direct

        return _read_git_head_commit_direct(repo_root) or ""
    except Exception:
        return ""


def _commit_distance(repo_root: str, built: str, head: str) -> Optional[int]:
    if not built or not head:
        return None
    if built == head:
        return 0
    try:
        result = subprocess.run(
            ["git", "rev-list", "--count", f"{built}..{head}"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    try:
        return int(result.stdout.strip())
    except ValueError:
        return None


def assess_docgraph_freshness(repo_root: str, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Compare the sidecar build commit and timestamp with HEAD.

    Stale when either the commit distance or the age exceeds the configured
    threshold. A missing sidecar is a warning, not a silent pass.
    """
    repo_root = os.path.abspath(repo_root)
    max_age, max_commits = docgraph_thresholds(repo_root)
    path = os.path.join(repo_root, ".synlynk", "docgraph.json")
    report: Dict[str, Any] = {
        "status": "warn",
        "detail": "docgraph missing",
        "commit_distance": None,
        "age_days": None,
        "stale": True,
        "max_age_days": max_age,
        "max_commits": max_commits,
    }
    if not os.path.isfile(path):
        return report
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeError):
        report["detail"] = "docgraph unreadable"
        return report
    if not isinstance(payload, dict):
        report["detail"] = "docgraph unreadable"
        return report

    moment = now or datetime.now(timezone.utc)
    built_at = _parse_built_at(str(payload.get("built_at") or ""))
    age_days = None
    if built_at is not None:
        age_days = max(0.0, (moment - built_at).total_seconds() / 86400.0)
    head = _head_commit(repo_root)
    distance = (
        _commit_distance(repo_root, str(payload.get("built_at_commit") or ""), head)
        if head
        else None
    )
    report["age_days"] = age_days
    report["commit_distance"] = distance

    age_stale = age_days is None or age_days > max_age
    # No Git HEAD: commit distance is unavailable, not evidence of staleness.
    commit_stale = bool(head) and (distance is None or distance > max_commits)
    if not age_stale and not commit_stale:
        report["status"] = "ok"
        report["stale"] = False
        if head:
            span = f"{distance} commits"
        else:
            span = "no git HEAD"
        report["detail"] = (
            f"docgraph fresh ({span}, {age_days:.1f} days; "
            f"limits {max_commits} commits / {max_age:g} days)"
        )
        return report

    parts = []
    if head:
        if distance is None:
            parts.append("build commit is not on HEAD")
        else:
            parts.append(f"{distance} commits behind HEAD")
    if age_days is None:
        parts.append("build time missing")
    else:
        parts.append(f"{age_days:.1f} days old")
    report["detail"] = (
        "docgraph stale: " + ", ".join(parts)
        + f" (limits {max_commits} commits / {max_age:g} days)"
    )
    return report


def refresh_docgraph_if_stale(repo_root: str) -> str:
    """Rebuild a stale sidecar. A missing sidecar is flagged and left alone."""
    report = assess_docgraph_freshness(repo_root)
    if report["status"] == "ok":
        return ""
    path = os.path.join(os.path.abspath(repo_root), ".synlynk", "docgraph.json")
    if not os.path.isfile(path):
        return f"docgraph flagged: {report['detail']}"
    try:
        build_docgraph(repo_root)
    except Exception:
        return f"docgraph flagged: {report['detail']}; refresh failed"
    return f"docgraph refreshed: {report['detail']}"
