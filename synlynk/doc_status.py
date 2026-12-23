"""Parse and validate status metadata at the beginning of Markdown files.

Statuses: proposed = awaiting a decision; future-intent = decided but not yet
started; live-intent = governs current work; retired = no longer applicable;
approved, implemented, superseded, abandoned are the original lifecycle
statuses.
"""

import re
from pathlib import Path

ALLOWED_STATUSES = frozenset(
    {
        "proposed",
        "approved",
        "implemented",
        "superseded",
        "abandoned",
        "live-intent",
        "future-intent",
        "retired",
    }
)
FIELDS = frozenset({"status", "goal", "supersedes", "code_refs"})

_QUOTED = r"""(?:"[^"]*"|'[^']*')"""
_COMMENT = re.compile(rf"{_QUOTED}|(?:^|(?<=\s))(?P<comment>#.*)")
_ITEM = rf"""{_QUOTED}|[^\s,\[\]"'][^,\[\]]*"""
_FLOW_LIST = re.compile(rf"\[\s*(?:(?:{_ITEM})(?:\s*,\s*(?:{_ITEM}))*\s*,?)?\s*\]")
_LIST_ITEM = re.compile(_ITEM)


def _scalar(value: str) -> str:
    if re.fullmatch(_QUOTED, value):
        return value[1:-1]
    return value


def parse(path: str | Path) -> dict[str, str | list[str]]:
    """Read a flat front matter mapping with scalar, flow-list and block-list values.

    Return an empty mapping when the file has no header. Raise ValueError for
    malformed headers.
    """
    fields: dict[str, str | list[str]] = {}
    key = ""
    block_list_allowed = False
    with Path(path).open(encoding="utf-8-sig") as document:
        if document.readline().rstrip() != "---":
            return fields
        for number, line in enumerate(document, start=2):
            if line.rstrip() == "---":
                return fields
            value = _COMMENT.sub(
                lambda match: "" if match.group("comment") else match.group(), line
            ).strip()
            if not value:
                continue

            error = f"Malformed front matter on line {number}"
            if value.startswith("- "):
                if not block_list_allowed:
                    raise ValueError(error)
                previous = fields.get(key)
                if previous == "":
                    previous = fields[key] = []
                if isinstance(previous, list):
                    previous.append(_scalar(value[2:].strip()))
                continue

            key, separator, value = value.partition(":")
            key = key.strip()
            value = value.strip()
            if line[0].isspace() or not separator or not key or key in fields:
                raise ValueError(error)
            block_list_allowed = not value
            if value.startswith("["):
                if not _FLOW_LIST.fullmatch(value):
                    raise ValueError(error)
                fields[key] = [_scalar(item.strip()) for item in _LIST_ITEM.findall(value[1:-1])]
            else:
                fields[key] = [_scalar(value)] if key == "supersedes" and value else _scalar(value)

    raise ValueError("Unterminated front matter")


def validate(path: str | Path) -> list[str]:
    """Return syntax or schema errors for the Markdown file's status header."""
    try:
        fields = parse(path)
    except (OSError, ValueError) as error:
        return [str(error)]

    return validate_fields(fields)


def validate_fields(fields: dict[str, str | list[str]]) -> list[str]:
    """Return schema errors for already parsed front matter."""
    errors = []
    status = fields.get("status")
    if status is None or status == "":
        errors.append("Missing status")
    elif not isinstance(status, str) or status.strip().lower() not in ALLOWED_STATUSES:
        errors.append(f"Invalid status: {status!r}")
    goal = fields.get("goal")
    if goal is not None and (not isinstance(goal, str) or not re.fullmatch(r"goal-[0-9a-f]{8}", goal)):
        errors.append(f"Invalid goal: {goal!r} (expected goal- followed by 8 lowercase hex digits)")
    errors.extend(f"Unknown key: {key[:60]}" for key in sorted(fields.keys() - FIELDS))
    for key in ("supersedes", "code_refs"):
        if key in fields and not isinstance(fields[key], list):
            errors.append(f"{key} must be a list")
    return errors
