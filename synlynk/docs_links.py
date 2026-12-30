"""Observe unresolved Markdown destinations and plan inputs."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path, PureWindowsPath
import re
from urllib.parse import unquote


CATEGORIES = ("relative link", "Inputs path", "absolute path")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_DESTINATION = r'(?:<([^>]+)>|((?:\\.|[^\s()\\]|\([^\s()]*\))+))'
_LINK = re.compile(r'(?<!\\)(?<!!)\!?\[[^\]]*\]\(\s*' + _DESTINATION
                   + r'''(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)''')
_REFERENCE = re.compile(r"^ {0,3}\[[^\]]+\]:\s*" + _DESTINATION)
_INPUTS = re.compile(r"^\s*(?:#{1,6}\s+)?(?:\*\*)?Inputs\b:?(?:\*\*)?:?\s*(.*)$")
_BULLET = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+(.*)$")
_PATH = re.compile(r"`([^`]+)`|<([^>]+)>|([^\s,]+)")
_EXTENSION = re.compile(r"[^./\\]\.[a-zA-Z0-9]+(?:[?#].*)?$")
_WORKTREE = re.compile(r"(?:^|/)(?:\.?worktrees|[^/]+-wt)(?:/|$)", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    category: str
    file: str
    line: int
    target: str


def _documents(root):
    for directory in ("docs", "project-docs"):
        for folder, subdirs, files in os.walk(root / directory):
            parent = Path(folder)
            subdirs[:] = sorted(
                name for name in subdirs if parent / name != root / "docs/book"
            )
            for name in sorted(files):
                if name.lower().endswith(".md"):
                    yield parent / name


def _destinations(lines, plan, skip_images):
    fence = None
    in_inputs = False
    for number, line in enumerate(lines, 1):
        marker = _FENCE.match(line)
        if fence:
            if (marker and marker[1][0] == fence[0]
                    and len(marker[1]) >= len(fence) and not marker[2].strip()):
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        reference = _REFERENCE.match(line)
        links = [reference] if reference else _LINK.finditer(line)
        for link in links:
            if skip_images and link[0].startswith("!"):
                continue
            yield number, "relative link", link[1] or link[2]
        if not plan:
            continue
        heading = _INPUTS.match(line)
        bullet = _BULLET.match(line) if in_inputs else None
        if heading:
            in_inputs = True
            candidates = heading[1].strip()
        elif bullet:
            candidates = bullet[1]
        else:
            if line.strip():
                in_inputs = False
            continue
        if not candidates or candidates.startswith("["):
            continue
        # A list item may have trailing prose. Inline Inputs may list paths.
        tokens = list(_PATH.finditer(candidates.split(" - ", 1)[0]))
        for token in tokens[:1] if bullet else tokens:
            target = next(part for part in token.groups() if part is not None)
            if token[1] or token[2] or _EXTENSION.search(target):
                yield number, "Inputs path", target


def _category(root, base, category, target):
    if re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", target, re.IGNORECASE):
        if not PureWindowsPath(target).drive or target.startswith(("//", "#")):
            return None
    path = unquote(re.split(r"[?#]", target, maxsplit=1)[0])
    path = re.sub(r"\\([ ()])", r"\1", path)
    if Path(path).is_absolute() or PureWindowsPath(path).is_absolute():
        # Non-worktree absolute site-root links are intentionally ignored.
        return "absolute path" if _WORKTREE.search(path.replace("\\", "/")) else None
    try:
        resolved = (base / path).resolve()
        if resolved.is_relative_to(root) and resolved.exists():
            return None
    except (OSError, RuntimeError, ValueError):
        pass
    return category


def scan(root: Path) -> list[Finding]:
    root = root.resolve()
    findings = []
    for document in _documents(root):
        if document.is_symlink():
            continue
        relative = document.relative_to(root)
        try:
            lines = document.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        plan = "plans" in relative.parts[:-1]
        skip_images = relative.parts[:2] == ("docs", "blog")
        for line, kind, target in _destinations(lines, plan, skip_images):
            base = root if kind == "Inputs path" else document.parent
            category = _category(root, base, kind, target)
            if category:
                findings.append(Finding(category, relative.as_posix(), line, target))
    return findings


def counts(findings):
    totals = dict.fromkeys(CATEGORIES, 0)
    for finding in findings:
        totals[finding.category] += 1
    return totals


def format_counts(totals):
    return ", ".join(f"{category}={total}" for category, total in totals.items())


def cmd_docs_links(root: Path, *, json_output: bool = False) -> int:
    findings = scan(root)
    totals = counts(findings)
    if json_output:
        print(json.dumps({"counts": totals, "findings": [asdict(item) for item in findings]}))
    else:
        print(f"Docs links (observe only): {format_counts(totals)}")
        for item in findings[:20]:
            print(f"  {item.file}:{item.line}: {item.category}: {item.target}")
    return 0
