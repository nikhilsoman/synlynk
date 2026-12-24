"""Settings and observe-mode events for pipeline flow control."""

import json
from contextlib import closing
from typing import Any

DEFAULTS = {
    "worktrees.max": 150,
    "worktrees.prune_on_preflight": True,
    "wip.soft": 15,
    "wip.hard": 30,
    "wip.cache_minutes": 5,
    "wip.stale_cache_minutes": 30,
    "review.max_attempts": 3,
    "review.exclusion_days": 7,
    "stale.days": 14,
    "stale.grace_days": 7,
    **{f"{item}.min_observe_days": 7 for item in ("worktrees", "wip", "review", "stale")},
}


def _load_config() -> dict:
    from synlynk import load_config

    return load_config()


def _get_db():
    from synlynk import _get_db

    return _get_db()


def setting(path: str, default: Any = None) -> Any:
    """Read a dotted flow_control key from the live composed configuration."""
    node = _load_config().get("flow_control")
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return DEFAULTS.get(path) if default is None else default
        node = node[part]
    return node


def mode(item: str) -> str:
    value = setting(f"{item}.mode", "observe")
    return value if value in ("observe", "enforce") else "observe"


def record_event_in(conn, item: str, kind: str, detail: dict) -> None:
    """Append an event on the caller's connection without committing. Errors propagate."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS flow_control_events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT DEFAULT CURRENT_TIMESTAMP, "
        "item TEXT, kind TEXT, detail TEXT)"
    )
    conn.execute(
        "INSERT INTO flow_control_events (item, kind, detail) VALUES (?, ?, ?)",
        (item, kind, json.dumps(detail, sort_keys=True)),
    )


def record_event(item: str, kind: str, detail: dict) -> bool:
    """Append an event to state.db, returning False if persistence fails."""
    try:
        conn = _get_db()
        if conn is None:
            return False
        with closing(conn), conn:
            record_event_in(conn, item, kind, detail)
        return True
    except Exception:
        return False
