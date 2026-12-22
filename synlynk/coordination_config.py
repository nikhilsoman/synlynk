"""Pilot defaults for work coordination settings."""

from typing import Any

DEFAULTS = {
    "heartbeat_seconds": 60,
    "lease_seconds": 300,
    "park_deadline_hours": 24,
    "reconcile_deadline_hours": 4,
    "epic": "gh:#5821",
    "alert_owner": "owner",
    "admission.mode": "enforce",
    "reservations.mode": "observe",
    "overlap.mode": "observe",
}


def get(key: str) -> Any:
    """Read a dotted coordination key from the composed workspace config."""
    from synlynk import load_config

    node = load_config().get("coordination")
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return DEFAULTS.get(key)
        node = node[part]
    return node
