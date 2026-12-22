"""Propose status headers for legacy documents using local evidence."""

import codecs
import re
from pathlib import Path

from synlynk import doc_status
from synlynk.docs_index import SCAN_DIRS

_SUPERSEDES = re.compile(r"^\s*(?:[-*]\s+)?\*{0,2}Supersedes(?:\*{0,2}:|\s+)(.*)", re.I)
_MARKDOWN_PATH = re.compile(r"[\w./-]+\.md\b")
_REFERENCE = re.compile(r"#\d+\b|\bv\d+\.\d+\.\d+\b", re.I)
_SHIPPED = re.compile(r"\b(?:merged|shipped)\b", re.I)
_UNCERTAIN = re.compile(r"\b(?:not|never|if|once|when|until|pending|will|would)\b", re.I)


def _implementation_evidence(body: str) -> str | None:
    lines = body.splitlines()
    if any(re.search(r"\b(?:proposal|proposed|draft|not approved|pending review)\b", line, re.I) for line in lines[:12]):
        return None
    for line in lines[:30]:
        line = line.strip().replace("**", "").replace("__", "")
        if re.match(r"^status\s*:", line, re.I):
            continue
        if not re.match(r"^(?:shipped\b|implemented\b|delivered\b)", line, re.I):
            continue
        reference = _REFERENCE.search(line)
        if reference and not _UNCERTAIN.search(line):
            return f"Implementation reference {reference.group()}"
    return None


def _explicit_status(body: str) -> str | None:
    mapping = {"approved": "approved", "accepted": "approved", "proposed": "proposed", "proposal": "proposed", "draft": "proposed", "in review": "proposed", "plan only": "proposed", "pending": "proposed", "implemented": "implemented", "shipped": "implemented", "merged": "implemented", "done": "implemented", "superseded": "superseded", "abandoned": "abandoned", "dropped": "abandoned"}
    for line in body.splitlines()[:8]:
        line = re.sub(r"[*_`]", "", line).strip()
        match = re.match(r"^status\s*:\s*(.*)$", line, re.I)
        if match:
            value = match.group(1).strip().lower()
            for phrase in sorted(mapping, key=len, reverse=True):
                if re.match(rf"{re.escape(phrase)}(?!\w)", value):
                    return mapping[phrase]
            return None
    return None


def cmd_docs_backfill(root: Path, *, apply: bool = False, min_confidence: str = "high") -> int:
    """Report every headerless document and optionally write high-confidence headers."""
    root = root.resolve()
    candidates = {}
    superseded = {}
    malformed = []
    paths = sorted(path for directory in SCAN_DIRS for path in (root / directory).rglob("*.md"))
    known = {
        path.relative_to(root): path
        for path in paths
        if path.is_file() and path.resolve() == path
    }
    for name, path in known.items():
        data = path.read_bytes()
        body = data.decode("utf-8-sig", errors="replace")
        lines = body.splitlines()
        references = []
        if lines and lines[0].rstrip() == "---":
            try:
                references.extend(doc_status.parse(path).get("supersedes") or [])
            except ValueError:
                malformed.append(name)
                continue
            closing = next(index for index, line in enumerate(lines[1:], 1) if line.rstrip() == "---")
            lines = lines[closing + 1:]
        else:
            candidates[name] = (data, _explicit_status(body), _implementation_evidence(body))

        for line in lines:
            match = _SUPERSEDES.match(line)
            if match:
                references.extend(_MARKDOWN_PATH.findall(match.group(1)))
        for reference in references:
            for location in (root / reference, path.parent / reference):
                target = location.resolve()
                if target.is_relative_to(root):
                    relative = target.relative_to(root)
                    if relative in known and relative != name:
                        superseded.setdefault(relative, name)
                        break

    print("Apply" if apply else "Dry run")
    print("File\tProposed status\tReason\tConfidence")
    for name in malformed:
        print(f"{name}\tnone\tskipped: malformed front matter\tlow")
    for name, (data, explicit, evidence) in candidates.items():
        if explicit:
            status, reason, confidence = explicit, "Explicit Status line", "high"
        elif name in superseded:
            status, reason, confidence = "superseded", f"Superseded by {superseded[name]}", "high"
        elif evidence:
            status, reason, confidence = "implemented", evidence, "medium"
        else:
            status, reason, confidence = "none", "No clear evidence", "low"
        print(f"{name}\t{status}\t{reason}\t{confidence}")
        if apply and status != "none" and ("low", "medium", "high").index(confidence) >= ("low", "medium", "high").index(min_confidence):
            bom = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
            newline = b"\r\n" if data.partition(b"\n")[0].endswith(b"\r") else b"\n"
            header = newline.join((b"---", f"status: {status}".encode("ascii"), b"---", b"", b""))
            known[name].write_bytes(bom + header + data[len(bom):])
    return 0
