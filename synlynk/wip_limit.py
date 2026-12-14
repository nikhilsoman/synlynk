"""Count open dispatch PRs and decide whether there is room for new work."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from time import time as _now

from synlynk import flow_control

_EXCLUDED_LABELS = {"parked", "held", "release", "keep-open"}
_gh_runner = subprocess.run


def count_open_dispatch_prs(prs) -> int:
    count = 0
    for pr in prs:
        author = pr.get("user") or pr.get("author") or {}
        login = (author.get("login") or "").removeprefix("app/").removesuffix("[bot]")
        if not login.startswith("synlynk-synlynk-") or pr.get("draft", pr.get("isDraft")):
            continue
        if not any(label["name"].lower() in _EXCLUDED_LABELS for label in pr.get("labels", [])):
            count += 1
    return count


def decide(count: int, task_type: str | None, *, soft: int = 15, hard: int = 30) -> str:
    if task_type != "implement":
        return "allow"
    if count >= hard:
        return "refuse"
    return "defer" if count >= soft else "allow"


def _cached_count():
    try:
        conn = flow_control._get_db()
        if conn is None:
            return None
        with closing(conn):
            return conn.execute(
                "SELECT pr_count, fetched_at FROM flow_control_wip_cache WHERE id = 1"
            ).fetchone()
    except (OSError, RuntimeError, sqlite3.Error):
        return None


def _store_count(count: int, fetched_at: float) -> None:
    try:
        conn = flow_control._get_db()
        if conn is None:
            return
        with closing(conn), conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS flow_control_wip_cache ("
                "id INTEGER PRIMARY KEY, pr_count INTEGER NOT NULL, fetched_at REAL NOT NULL)"
            )
            conn.execute(
                "INSERT INTO flow_control_wip_cache VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET pr_count = excluded.pr_count, "
                "fetched_at = excluded.fetched_at "
                "WHERE excluded.fetched_at >= flow_control_wip_cache.fetched_at",
                (count, fetched_at),
            )
    except (OSError, RuntimeError, sqlite3.Error):
        pass


def current_count(*, gh_runner=None) -> int | None:
    """Return the cached or live count, or warn and fail open during an outage."""
    cached = _cached_count()
    fetched_at = _now()
    if cached and 0 <= fetched_at - cached[1] < 60 * flow_control.setting("wip.cache_minutes"):
        return cached[0]

    try:
        result = (gh_runner or _gh_runner)(
            [
                "synlynk", "gh", "--role", "qa", "--", "api", "--paginate", "--slurp",
                "repos/nikhilsoman/synlynk/pulls?state=open&per_page=100",
            ],
            check=True, capture_output=True, text=True, timeout=20,
        )
        pages = json.loads(result.stdout)
        if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
            raise ValueError("Unexpected GitHub pagination payload")
        count = count_open_dispatch_prs(pr for page in pages for pr in page)
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError, KeyError, TypeError):
        if cached and 0 <= _now() - cached[1] < 60 * flow_control.setting("wip.stale_cache_minutes"):
            return cached[0]
        print("Warning: dispatch PR WIP count unavailable; allowing dispatch.", file=sys.stderr)
        return None

    _store_count(count, fetched_at)
    return count


def preflight_block_reason(task_type: str | None, override_wip: str | None) -> str | None:
    """Apply the hard limit only. Soft deferral belongs to sweep and wake."""
    if override_wip is not None:
        reason = override_wip.strip()
        if not reason:
            return "--override-wip requires a non-empty reason"
        if not flow_control.record_event("wip", "override", {"reason": reason}):
            return "Could not record the --override-wip audit event"
        return None

    if task_type != "implement":
        return None
    hard = flow_control.setting("wip.hard")
    count = current_count()
    if count is None or decide(count, task_type, hard=hard) != "refuse":
        return None
    if flow_control.mode("wip") == "observe":
        flow_control.record_event("wip", "would_refuse", {
            "count": count, "hard": hard, "task_type": task_type,
        })
        return None
    return f"Dispatch PR WIP limit reached ({count} open, hard limit {hard})"
