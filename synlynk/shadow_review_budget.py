"""Atomic admission and recovery for pinned Muse shadow-review attempts.

Only trusted coordinators may supply the authenticated role and attest to
pre-spawn failure, process termination, or authoritative cost settlement.
"""

import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from synlynk.shadow_review import (
    MAX_CONSECUTIVE_FAILURES,
    PER_JOB_CAP,
    WEEKLY_CAP,
    _job_costs,
    _shadow_charges,
    shadow_week_spend as week_spend,
)
from synlynk.wal_ledger import write_transaction


class AdmissionDenied(RuntimeError):
    """The requested run cannot acquire a reservation."""


@dataclass(frozen=True)
class BudgetSettings:
    owner_role: str = "qa"
    per_job: float = PER_JOB_CAP
    per_day: float = 6.0
    per_sweep: float = 6.0
    trailing_week: float = WEEKLY_CAP


def _authorize(role, settings):
    if not role or role != settings.owner_role:
        raise PermissionError(f"Shadow review admission requires role {settings.owner_role}")


def _utc(now):
    if now is None:
        return datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Shadow review timestamps require a time zone")
    return now.astimezone(timezone.utc)


def _insert_sweep(conn, repository, revisions):
    sweep_id = uuid4().hex
    conn.execute("INSERT INTO shadow_review_sweeps VALUES (?, ?, ?)",
                 (sweep_id, repository, json.dumps(revisions)))
    return sweep_id


def create_sweep(conn, repository, revisions, *, authorized_role, settings=BudgetSettings()):
    """Persist one immutable manifest for an explicitly pinned batch."""
    _authorize(authorized_role, settings)
    revisions = tuple(revisions)
    if not repository or not revisions or any(pr <= 0 or not sha for pr, sha in revisions):
        raise ValueError("A sweep requires a repository and pinned revisions")
    with write_transaction(conn):
        return _insert_sweep(conn, repository.lower(), revisions)


def reserve(conn, *, repository, pr_number, head_sha, candidate_model,
            authorized_role, sweep_id=None, retry_of=None, estimate=None,
            implementer_harness=None, implementer_model=None, binding_review_id=None,
            settings=BudgetSettings(), now=None):
    """Allocate a fresh job ID and reserve the full per-job limit before spawn."""
    _authorize(authorized_role, settings)
    if not repository or pr_number <= 0 or not head_sha or not candidate_model:
        raise ValueError("Reservation requires a repository, pinned revision, and candidate model")
    repository = repository.lower()
    limits = (settings.per_job, settings.per_day, settings.per_sweep, settings.trailing_week)
    if any(not math.isfinite(value) or value <= 0 for value in limits):
        raise ValueError("Shadow budget limits must be finite and positive")
    if estimate is not None and (not math.isfinite(estimate) or not 0 < estimate <= settings.per_job):
        raise AdmissionDenied("Estimate exceeds the permitted per-job range")

    identity = (repository, pr_number, head_sha, candidate_model)
    with write_transaction(conn):
        now = _utc(now)
        if conn.execute("""
            SELECT 1 FROM shadow_review_pause
            UNION ALL SELECT 1 FROM shadow_reviews WHERE needs_reconciliation = 1
            LIMIT 1
        """).fetchone():
            raise AdmissionDenied("Shadow review admission is paused")
        previous = conn.execute("""
            SELECT job_id, sweep_id, status FROM shadow_reviews
            WHERE repository = ? AND pr_number = ? AND head_sha = ?
              AND candidate_model = ? AND status IS NOT NULL
            ORDER BY id DESC LIMIT 1
        """, identity).fetchone()
        if previous:
            prior_job, prior_sweep, status = previous
            if status not in {"stale", "failed", "prespawn_failed"}:
                raise AdmissionDenied("An active or successful sample already exists")
            if retry_of != prior_job or sweep_id not in (None, prior_sweep):
                raise AdmissionDenied("Retry must identify the last attempt and retain its sweep")
            sweep_id = prior_sweep
        elif retry_of is not None:
            raise AdmissionDenied("Retry has no matching previous attempt")
        if sweep_id is None:
            sweep_id = _insert_sweep(conn, repository, [(pr_number, head_sha)])
        else:
            manifest = conn.execute(
                "SELECT revisions FROM shadow_review_sweeps WHERE id = ? AND repository = ?",
                (sweep_id, repository),
            ).fetchone()
            if not manifest or [pr_number, head_sha] not in json.loads(manifest[0]):
                raise AdmissionDenied("Pinned revision is outside this sweep")

        day = sweep = week = 0.0
        cutoff = now - timedelta(days=7)
        for when, origin_sweep, charge in _shadow_charges(conn):
            if when.date() == now.date():
                day += charge
            if origin_sweep == sweep_id:
                sweep += charge
            if when >= cutoff:
                week += charge
        for window, spend, limit in (
            ("UTC day", day, settings.per_day),
            ("sweep", sweep, settings.per_sweep),
            ("trailing week", week, settings.trailing_week),
        ):
            if spend + settings.per_job > limit:
                raise AdmissionDenied(f"Shadow review {window} budget exhausted")

        job_id = f"job-{uuid4().hex}"
        conn.execute("""
            INSERT INTO shadow_reviews (
                repository, pr_number, head_sha, candidate_model, candidate_harness,
                job_id, sweep_id, status, reserved_usd, created_at,
                implementer_harness, implementer_model, binding_review_id
            ) VALUES (?, ?, ?, ?, 'muse', ?, ?, 'reserved', ?, ?, ?, ?, ?)
        """, (*identity, job_id, sweep_id, settings.per_job, now.isoformat(),
              implementer_harness, implementer_model, binding_review_id))
    return job_id


def mark_running(conn, job_id, *, now=None):
    """Claim a reservation before crossing the spawn boundary."""
    with write_transaction(conn):
        result = conn.execute("""
            UPDATE shadow_reviews SET status = 'running', started_at = ?
            WHERE job_id = ? AND status = 'reserved' AND needs_reconciliation = 0
        """, (_utc(now).isoformat(), job_id))
        if result.rowcount != 1:
            raise ValueError("Job has no claimable shadow reservation")


def recover(conn, job_id, *, outcome, terminated=False, verified_prespawn=False,
            actual_cost=None, known_cost=0.0, reason=None, now=None):
    """Reconcile by durable job ID, preserving capacity until evidence is complete.

    Pass actual_cost only for an authoritative final settlement. A terminated
    worker with incomplete usage still requires reconciliation.
    """
    if outcome not in {"prespawn_failed", "failed", "stale", "verdict_recorded"}:
        raise ValueError("Invalid shadow attempt outcome")
    for value in (known_cost, actual_cost):
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValueError("Shadow costs must be finite and nonnegative")

    with write_transaction(conn):
        row = conn.execute("""
            SELECT status, reserved_usd, settled_at, known_cost_usd, started_at
            FROM shadow_reviews WHERE job_id = ? AND status IS NOT NULL
        """, (job_id,)).fetchone()
        if row is None:
            raise LookupError(job_id)
        status, reserved, settled, previous_known, started = row
        if settled:
            return
        if outcome == "prespawn_failed" and not verified_prespawn:
            raise ValueError("Pre-spawn failure requires explicit verification")
        observed = max(previous_known, known_cost, _job_costs(conn).get(job_id, 0.0))
        if outcome == "prespawn_failed":
            if started is not None or observed or actual_cost:
                raise ValueError("Cannot verify pre-spawn failure after claim or spend")
            actual_cost = 0.0
        elif not terminated:
            observed = max(observed, actual_cost or 0.0)
            actual_cost = None

        timestamp = _utc(now).isoformat()
        uncertain = actual_cost is None
        conn.execute("""
            UPDATE shadow_reviews SET status = ?, actual_cost_usd = ?, known_cost_usd = ?,
                needs_reconciliation = ?, failure_reason = ?,
                finished_at = COALESCE(finished_at, ?), settled_at = ? WHERE job_id = ?
        """, (status if uncertain else outcome, actual_cost, observed, uncertain,
              reason or ("process or cost unverified" if uncertain else outcome),
              timestamp if terminated or verified_prespawn else None,
              None if uncertain else timestamp, job_id))

        recent = conn.execute("""
            SELECT status FROM shadow_reviews
            WHERE status IN ('failed', 'verdict_recorded', 'resolved')
            ORDER BY id DESC LIMIT ?
        """, (MAX_CONSECUTIVE_FAILURES,)).fetchall()
        if max(observed, actual_cost or 0.0) > reserved:
            _pause(conn, "per-job budget breached")
        elif [row[0] for row in recent] == ["failed"] * MAX_CONSECUTIVE_FAILURES:
            _pause(conn, "consecutive Muse failures")


def _pause(conn, reason):
    dedup_key = f"shadow-review-pause:{reason}"
    conn.execute("""
        INSERT INTO shadow_review_pause_outbox (dedup_key, reason, payload)
        VALUES (?, ?, ?)
        ON CONFLICT(dedup_key) DO NOTHING
    """, (dedup_key, reason, json.dumps({"reason": reason})))
    conn.execute("""
        INSERT INTO shadow_review_pause (id, reason, outbox_key) VALUES (1, ?, ?)
        ON CONFLICT(id) DO UPDATE SET outbox_key = excluded.outbox_key
        WHERE shadow_review_pause.reason = excluded.reason
            AND shadow_review_pause.outbox_key IS NULL
    """, (reason, dedup_key))
