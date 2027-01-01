"""Write helpers for the continuous-eval Phase 1 trace tables.

Observe-only by construction. These helpers may write to `eval_stage_event`
and `eval_finding` and nothing else — the operational sources a collector
reads from stay read-only, per section 7 of
docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md.
Graders, reports and promotion recommendations perform no writes at all, and
recording a finding neither files a ticket nor changes scope.

Schema lives in synlynk/migrations/m0053_eval_trace_tables.py.
"""

import json
import sqlite3
import uuid
from datetime import datetime, timezone

# Section 7 write boundary. Any Phase 1 eval path that writes outside this
# set is a defect, not a configuration choice.
EVAL_WRITE_ALLOWLIST: tuple[str, ...] = ("eval_stage_event", "eval_finding")

# Section 4.1 stage vocabulary, in trajectory order.
EVAL_STAGES: tuple[str, ...] = (
    "story_created",
    "dispatched",
    "job_started",
    "job_terminal",
    "pr_opened",
    "review_requested",
    "review_posted",
    "changes_requested",
    "ci_green",
    "update_branch",
    "merged",
    "cleaned_up",
    "released",
)

# Existing tables and the GitHub read a collector is allowed to join against.
EVAL_SOURCES: tuple[str, ...] = (
    "stories",
    "daemon_jobs",
    "job_terminal_decision",
    "review_attempts",
    "cost_entries",
    "policy_gate_events",
    "flow_control_events",
    "github",
)

# `daemon`, `human` and `unknown` stand alone; `sweep:` and `interactive:`
# carry a role or harness suffix. `unknown` counts against the autonomy
# metric's confidence rather than being silently dropped.
EVAL_INITIATORS: tuple[str, ...] = ("daemon", "human", "unknown")
EVAL_INITIATOR_PREFIXES: tuple[str, ...] = ("sweep:", "interactive:")

# Rolling windows the monitor layer reports over (section 4.3).
EVAL_WINDOWS: tuple[str, ...] = ("7d", "28d")

EVAL_FINDING_STATUSES: tuple[str, ...] = (
    "open",
    "acknowledged",
    "resolved",
    "dismissed",
)


def _require(field: str, value: str, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ValueError(
            f"invalid {field} {value!r}; expected one of {', '.join(allowed)}"
        )
    return value


def _require_initiator(value: str) -> str:
    if value in EVAL_INITIATORS:
        return value
    for prefix in EVAL_INITIATOR_PREFIXES:
        if value.startswith(prefix) and len(value) > len(prefix):
            return value
    raise ValueError(
        f"invalid initiator {value!r}; expected one of "
        f"{', '.join(EVAL_INITIATORS)} or a {'/'.join(EVAL_INITIATOR_PREFIXES)} "
        "value with a suffix"
    )


def _encode(attrs) -> str | None:
    """Stable JSON so a re-collected row compares equal to the stored one."""
    if attrs is None:
        return None
    return json.dumps(attrs, sort_keys=True)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_stage_event(
    conn: sqlite3.Connection,
    *,
    story_id: str,
    stage: str,
    ts: str,
    source: str,
    pr_number: int | None = None,
    job_id: str | None = None,
    initiator: str = "unknown",
    attrs=None,
) -> bool:
    """Record one story-trajectory stage event.

    Idempotent on (story_id, stage, ts, source) so `eval collect` can be
    re-run or rebuilt from sources without duplicating history. Returns True
    when a new row was written, False when the event was already recorded.
    """
    _require("stage", stage, EVAL_STAGES)
    _require("source", source, EVAL_SOURCES)
    _require_initiator(initiator)

    cursor = conn.execute(
        """INSERT OR IGNORE INTO eval_stage_event (
            story_id, pr_number, job_id, stage, ts, source, initiator, attrs_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (story_id, pr_number, job_id, stage, ts, source, initiator, _encode(attrs)),
    )
    conn.commit()
    return cursor.rowcount == 1


def record_finding(
    conn: sqlite3.Connection,
    *,
    kind: str,
    subject: str,
    window: str,
    evidence=None,
    status: str = "open",
    finding_id: str | None = None,
    created_at: str | None = None,
) -> str:
    """Record a monitor finding and return its id.

    A finding is attributable intake for the TPM sweep to read. It creates no
    ticket, edits no roadmap and changes no scope.
    """
    _require("window", window, EVAL_WINDOWS)
    _require("status", status, EVAL_FINDING_STATUSES)

    finding_id = finding_id or f"finding-{uuid.uuid4().hex[:8]}"
    conn.execute(
        """INSERT INTO eval_finding (
            id, kind, subject, "window", evidence_json, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            finding_id,
            kind,
            subject,
            window,
            _encode(evidence),
            status,
            created_at or _now(),
        ),
    )
    conn.commit()
    return finding_id


def set_finding_status(conn: sqlite3.Connection, finding_id: str, status: str) -> bool:
    """Move one finding's status. Returns False when no such finding exists."""
    _require("status", status, EVAL_FINDING_STATUSES)
    cursor = conn.execute(
        "UPDATE eval_finding SET status = ? WHERE id = ?", (status, finding_id)
    )
    conn.commit()
    return cursor.rowcount == 1
