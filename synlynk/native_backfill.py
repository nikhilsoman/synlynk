"""Backfill: replace estimated_manual native rows with transcript-derived truth (gh:#5503)."""
import json
from dataclasses import dataclass, field

from synlynk import pricing


@dataclass
class RepriceChange:
    row_id: int
    model: str
    new_cost: float


@dataclass
class Skipped:
    row_id: int
    model: str


@dataclass
class RepricePlan:
    changes: list = field(default_factory=list)
    skipped: list = field(default_factory=list)


def plan_reprice(conn) -> RepricePlan:
    plan = RepricePlan()
    rows = conn.execute(
        "SELECT id, model, COALESCE(input_tokens,0), COALESCE(output_tokens,0), COALESCE(cache_read_tokens,0), turn_usage_json "
        "FROM cost_entries WHERE cost_source='transcript_derived' AND estimate_basis LIKE 'unpriced%' ORDER BY id"
    ).fetchall()
    for rid, model, inp, out, cr, blob in rows:
        usage = json.loads(blob or "{}")
        cc = usage.get("cache_creation_total", 0) if isinstance(usage, dict) else 0
        cost = pricing.price_usd(model, inp, out, cr, cc)
        if cost is None:
            plan.skipped.append(Skipped(rid, model))
        else:
            plan.changes.append(RepriceChange(rid, model, cost))
    return plan


def apply_reprice(conn) -> RepricePlan:
    plan = plan_reprice(conn)
    with conn:
        for c in plan.changes:
            conn.execute(
                "UPDATE cost_entries SET total_cost_usd=?, api_equivalent_usd=?, estimate_basis='transcript_priced' WHERE id=?",
                (c.new_cost, c.new_cost, c.row_id),
            )
    return plan


@dataclass
class Change:
    row_id: int
    session_date: str
    old_basis: object
    action: str   # 'supersede' | 'relabel_unverified'


def plan_backfill(conn) -> list:
    derived_days = {r[0] for r in conn.execute(
        "SELECT DISTINCT substr(session_date,1,10) FROM cost_entries WHERE cost_source='transcript_derived'")}
    out = []
    for rid, day, basis in conn.execute(
        "SELECT id, substr(session_date,1,10), estimate_basis FROM cost_entries "
        "WHERE cost_source='estimated_manual' AND harness='claude' AND job_id IS NULL "
        "AND COALESCE(estimate_basis,'') NOT IN ('superseded_by_transcript','unverified_estimate') ORDER BY id"):
        out.append(Change(rid, day, basis, "supersede" if day in derived_days else "relabel_unverified"))
    return out


def apply_backfill(conn) -> list:
    plan = plan_backfill(conn)
    with conn:
        for c in plan:
            new = "superseded_by_transcript" if c.action == "supersede" else "unverified_estimate"
            conn.execute("UPDATE cost_entries SET estimate_basis=? WHERE id=?", (new, c.row_id))
    return plan
