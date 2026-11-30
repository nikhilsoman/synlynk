"""Per-workspace autonomy and governance discretion controls.

Each control is an integer from 0 (human-led) to 5 (maximum delegated
discretion).  The values are deliberately independent: a workspace may, for
example, allow autonomous GOVERNS triage while keeping review and charter
changes tightly gated.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


SLIDER_NAMES = ("governs", "review", "charter")
DEFAULT_DISCRETION = {name: 3 for name in SLIDER_NAMES}


def _path(workspace_name: str) -> Path:
    return Path.home() / ".synlynk" / "workspaces" / workspace_name / "policy.json"


def _validate(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 5:
        raise ValueError(f"{name} must be an integer from 0 to 5")
    return value


def get_workspace_discretion(workspace_name: str) -> dict[str, int]:
    """Read a workspace's sliders, filling missing or invalid data with defaults."""
    try:
        data = json.loads(_path(workspace_name).read_text(encoding="utf-8"))
        values = data.get("defaults", {}).get("workspace_discretion", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        values = {}
    return {
        name: _validate(name, values[name]) if name in values else DEFAULT_DISCRETION[name]
        for name in SLIDER_NAMES
    }


def set_workspace_discretion(workspace_name: str, **values: Any) -> dict[str, int]:
    """Persist one or more sliders and return the complete resulting profile."""
    unknown = set(values) - set(SLIDER_NAMES)
    if unknown:
        raise ValueError(f"unknown discretion slider: {sorted(unknown)[0]}")
    current = get_workspace_discretion(workspace_name)
    for name, value in values.items():
        current[name] = _validate(name, value)

    path = _path(workspace_name)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {"schema_version": 1}
    data.setdefault("defaults", {})["workspace_discretion"] = current
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return current
