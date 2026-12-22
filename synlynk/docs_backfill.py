"""Propose status headers for legacy documents using local evidence."""

import codecs
import re
from pathlib import Path

from synlynk import doc_status
from synlynk.docs_index import SCAN_DIRS

_SUPERSEDES = re.compile(r"^\s*(?:[-*]\s+)?\*{0,2}Supersedes(?:\*{0,2}:|\s+)(.*)", re.I)
_MARKDOWN_PATH = re.compile(r"[\w./-]+\.md\b")
_REFERENCE = re.compile(r"#\d{4,}\b|\bv\d+\.\d+\.\d+\b", re.I)
_SHIPPED = re.compile(r"\b(?:merged|shipped)\b", re.I)
_UNCERTAIN = re.compile(r"\b(?:not|never|if|once|when|until|pending|will|would)\b", re.I)


def _implementation_evidence(body: str) -> str | None:
    for line in body.splitlines():
        reference = _REFERENCE.search(line)
        shipped = _SHIPPED.search(line)
        if reference and shipped and not _UNCERTAIN.search(line):
            return f"{reference.group()} marked {shipped.group().lower()}"
    return None


def cmd_docs_backfill(root: Path, *, apply: bool = False) -> int:
    """Report every headerless document and optionally write high-confidence headers."""
    root = root.resolve()
    candidates = {}
    superseded = {}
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
                continue
            closing = next(index for index, line in enumerate(lines[1:], 1) if line.rstrip() == "---")
            lines = lines[closing + 1:]
        else:
            candidates[name] = (data, _implementation_evidence(body))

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
    for name, (data, evidence) in candidates.items():
        if name in superseded:
            status, reason = "superseded", f"Superseded by {superseded[name]}"
        elif evidence:
            status, reason = "implemented", evidence
        else:
            status, reason = "unlabelled", "No clear evidence"
        confidence = "low" if status == "unlabelled" else "high"
        print(f"{name}\t{status}\t{reason}\t{confidence}")
        if apply and confidence == "high":
            bom = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
            newline = b"\r\n" if data.partition(b"\n")[0].endswith(b"\r") else b"\n"
            header = newline.join((b"---", f"status: {status}".encode("ascii"), b"---", b"", b""))
            known[name].write_bytes(bom + header + data[len(bom):])
    return 0
