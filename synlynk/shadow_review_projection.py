"""Advisory ``capability_ratings`` projection for settled shadow comparisons.

A shadow review is evidence about a *candidate* reviewer harness, not about
the PR it shadowed. This module turns each verified, settled comparison in
``shadow_reviews`` into exactly one advisory ``capability_ratings`` row so the
upgrade conversation can be had from stored data instead of recollection.

Four properties keep the projection non-binding, and all four are
structural rather than conventional:

1. ``task_type`` is ``shadow-review``, which is deliberately outside
   ``routing.valid_task_types()``. ``routing._sample_count`` keys on
   ``(agent, task_type)``, so a projected row can never be counted toward any
   routable cell's five-sample floor, nor enter ``_score_components``.
2. ``signal_source`` is ``shadow_review``, so any reader that must see only
   binding evidence can filter with :data:`BINDING_EXCLUSION_SQL`.
3. ``pr_number`` is left NULL. Binding cost joins and GOVERNS provenance
   lookups (``governs_gate.pr_governs_linkage_violations``,
   ``db._cross_harness_review_verdict``) key on ``capability_ratings.pr_number``,
   so a shadow row supplies no provenance for the PR it shadowed. The PR stays
   recorded in the row's ``note`` for tracing only.
4. The row carries no reviewer identity. ``verifier_agent`` is NULL and the
   ``note`` holds only :data:`PROJECTED_NOTE_FIELDS`, so a binding reviewer —
   who may be an individual — is never duplicated out of ``shadow_reviews``
   into capability evidence. ``shadow_review_id`` is the join back.

Readers that aggregate ``capability_ratings.quality`` must filter with
:data:`BINDING_EXCLUSION_SQL`: a projected row carries a real score, and both
``daemon``'s ``/capability`` endpoint and ``support_engineer``'s capability-drop
signal would otherwise average and count it as binding evidence.

The advisory floor here (five qualified samples per candidate harness+model)
is a reporting aid. It does not change the binding qualification report in
``shadow_review.upgrade_decision`` (ten reviews, five distinct PRs, 90%
agreement, no false approvals), which remains the only upgrade gate.
"""

from __future__ import annotations

import json
import math
import sqlite3
from statistics import median
from typing import Optional

from synlynk.routing import SAMPLE_SIZE_FLOOR
from synlynk.shadow_review import _job_costs, agrees, is_false_approval
from synlynk.wal_ledger import write_transaction

#: Marks every projected row. Never written by any binding capture path.
SIGNAL_SOURCE = "shadow_review"
#: Outside ``routing.valid_task_types()`` on purpose — see module docstring.
SHADOW_TASK_TYPE = "shadow-review"
SHADOW_DISCIPLINE = "shadow_review"
SHADOW_ROLE = "qa"

#: Qualified samples needed before a candidate's shadow evidence is worth
#: reading. Mirrors ``routing.SAMPLE_SIZE_FLOOR`` but is advisory only.
ADVISORY_SAMPLE_FLOOR = 5

#: Predicate selecting binding rows only. Use in any reader that must not see
#: shadow evidence: ``... WHERE {BINDING_EXCLUSION_SQL} AND ...``.
BINDING_EXCLUSION_SQL = f"COALESCE(signal_source, '') <> '{SIGNAL_SOURCE}'"

_BINDING_VERDICTS = ("APPROVE", "REQUEST_CHANGES")
_MUSE_VERDICTS = ("WOULD-APPROVE", "WOULD-REQUEST-CHANGES", "WOULD-MERGE", "WOULD-NOT-MERGE")

# A comparison is projectable only when the coordinator has finished with it:
# resolved against a verified same-head binding review, settled, cost known,
# nothing awaiting reconciliation, and a private verdict artifact on file.
_SETTLED_COMPARISONS_SQL = f"""
    SELECT id, repository, pr_number, head_sha, candidate_harness, candidate_model,
           implementer_harness, implementer_model, muse_verdict, binding_verdict,
           binding_reviewer, binding_review_id, binding_review_url, binding_job_id,
           job_id, actual_cost_usd, resolved_at
      FROM shadow_reviews
     WHERE status = 'resolved'
       AND resolved_at IS NOT NULL
       AND settled_at IS NOT NULL
       AND needs_reconciliation = 0
       AND actual_cost_usd IS NOT NULL
       AND COALESCE(verdict_artifact_ref, '') <> ''
       AND binding_review_id IS NOT NULL
       AND COALESCE(binding_review_url, '') <> ''
       AND COALESCE(binding_reviewer, '') <> ''
       AND COALESCE(candidate_harness, '') <> ''
       AND COALESCE(candidate_model, '') <> ''
       AND COALESCE(job_id, '') <> ''
       AND muse_verdict IN ({", ".join("'%s'" % v for v in _MUSE_VERDICTS)})
       AND binding_verdict IN ({", ".join("'%s'" % v for v in _BINDING_VERDICTS)})
     ORDER BY id
"""


#: The only comparison fields carried into a projected row. A binding reviewer
#: may be an individual, and the coordinator already records the full
#: comparison (reviewer login, review ID/URL, binding job, head SHA) in
#: ``shadow_reviews``. The projection keeps ``shadow_review_id`` as the join
#: back to that record and nothing else that names a person.
PROJECTED_NOTE_FIELDS = ("shadow_review_id", "pr_number", "agreement",
                         "false_approval", "measured_cost_usd", "resolved_at")


def _projection_note(comparison: dict) -> str:
    """Minimal advisory metrics for one comparison, keyed by its shadow row ID."""
    return json.dumps({field: comparison.get(field) for field in PROJECTED_NOTE_FIELDS},
                      sort_keys=True)


def shadow_story_id(shadow_review_id: int) -> str:
    """Synthetic story key for one shadow comparison.

    Doubles as the projection's idempotency key: re-running finds the existing
    ``(story_id, signal_source)`` pair and inserts nothing.
    """
    return f"shadow-review-{shadow_review_id}"


def _measured_cost(ledger: dict, job_id: str, settled) -> float:
    """Larger of the authoritative settlement and the captured ledger total.

    Muse cost estimates have run far low, so an understated settlement must not
    be able to make a sample look cheap. Only measured spend counts.
    """
    values = [float(settled or 0.0), float(ledger.get(job_id, 0.0) or 0.0)]
    best = max(values)
    return best if math.isfinite(best) and best > 0 else 0.0


def settled_comparisons(conn: sqlite3.Connection) -> list[dict]:
    """Verified, settled shadow comparisons eligible for projection."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")}
    required = {"status", "settled_at", "needs_reconciliation", "actual_cost_usd",
                "verdict_artifact_ref", "candidate_harness", "candidate_model", "repository"}
    if not required <= columns:
        return []
    ledger = _job_costs(conn)
    rows = []
    for row in conn.execute(_SETTLED_COMPARISONS_SQL).fetchall():
        (shadow_id, repository, pr_number, head_sha, harness, model,
         implementer_harness, implementer_model, muse_verdict, binding_verdict,
         binding_reviewer, binding_review_id, binding_review_url, binding_job_id,
         job_id, settled_cost, resolved_at) = row
        rows.append({
            "shadow_review_id": shadow_id,
            "repository": repository,
            "pr_number": pr_number,
            "head_sha": head_sha,
            "candidate_harness": harness,
            "candidate_model": model,
            "implementer_harness": implementer_harness,
            "implementer_model": implementer_model,
            "muse_verdict": muse_verdict,
            "binding_verdict": binding_verdict,
            "binding_reviewer": binding_reviewer,
            "binding_review_id": binding_review_id,
            "binding_review_url": binding_review_url,
            "binding_job_id": binding_job_id,
            "job_id": job_id,
            # Derive rather than trust the stored flags: agreement is a function
            # of the two verdicts, and a stored flag could disagree with them.
            "agreement": int(agrees(muse_verdict, binding_verdict)),
            "false_approval": int(is_false_approval(muse_verdict, binding_verdict)),
            "measured_cost_usd": _measured_cost(ledger, job_id, settled_cost),
            "resolved_at": resolved_at,
        })
    return rows


def project(conn: sqlite3.Connection) -> int:
    """Project every unprojected settled comparison. Returns rows inserted.

    Idempotent: safe to call after every settlement, after a crash, or on a
    schedule. Already-projected comparisons are skipped, never updated, so a
    projected sample is a fixed historical record of what was compared.
    """
    comparisons = settled_comparisons(conn)
    if not comparisons:
        return 0
    inserted = 0
    with write_transaction(conn):
        for comparison in comparisons:
            story_id = shadow_story_id(comparison["shadow_review_id"])
            conn.execute(
                "INSERT OR IGNORE INTO stories (story_id, title, discipline, role, stage,"
                " readiness, source_type, source_ref) VALUES (?, ?, ?, ?, 'done', 'done',"
                " 'shadow_review', ?)",
                (story_id, f"Shadow review of PR #{comparison['pr_number']}",
                 SHADOW_DISCIPLINE, SHADOW_ROLE, comparison["job_id"]),
            )
            result = conn.execute(
                "INSERT INTO capability_ratings (story_id, agent, model_version,"
                " model_at_dispatch, model_at_completion, engg_domain, discipline, role,"
                " stage, phase, signal_source, task_type, quality, quality_auto, correct,"
                " verifier_agent, pr_number, note)"
                " SELECT ?, ?, ?, ?, ?, ?, ?, ?, 'done', 'build', ?, ?, ?, ?, ?, NULL, NULL, ?"
                " WHERE NOT EXISTS (SELECT 1 FROM capability_ratings"
                "                    WHERE story_id = ? AND signal_source = ?)",
                (story_id, comparison["candidate_harness"], comparison["candidate_model"],
                 comparison["candidate_model"], comparison["candidate_model"],
                 SHADOW_DISCIPLINE, SHADOW_DISCIPLINE, SHADOW_ROLE,
                 SIGNAL_SOURCE, SHADOW_TASK_TYPE,
                 10.0 * comparison["agreement"], 10.0 * comparison["agreement"],
                 int(not comparison["false_approval"]),
                 _projection_note(comparison), story_id, SIGNAL_SOURCE),
            )
            inserted += result.rowcount
    return inserted


def projected_samples(conn: sqlite3.Connection, candidate_harness: str,
                      candidate_model: str) -> list[dict]:
    """Projected notes for one candidate harness+model, oldest first."""
    samples = []
    for (note,) in conn.execute(
        "SELECT note FROM capability_ratings"
        " WHERE signal_source = ? AND agent = ? AND model_version = ? ORDER BY id",
        (SIGNAL_SOURCE, candidate_harness, candidate_model),
    ).fetchall():
        try:
            samples.append(json.loads(note or "{}"))
        except ValueError:
            continue
    return samples


def _binding_sample_count(conn: sqlite3.Connection, candidate_harness: str,
                          candidate_model: str, task_type: str) -> int:
    """Binding (non-shadow) review samples for this candidate harness+model."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(capability_ratings)")}
    if not {"task_type", "signal_source"} <= columns:
        return 0
    row = conn.execute(
        "SELECT COUNT(*) FROM capability_ratings"
        f" WHERE agent = ? AND model_version = ? AND task_type = ? AND {BINDING_EXCLUSION_SQL}"
        " AND COALESCE(signal_source, '') NOT IN ('baseline_seed', 'seed')",
        (candidate_harness, candidate_model, task_type),
    ).fetchone()
    return int(row[0]) if row else 0


def advisory_readiness(conn: sqlite3.Connection, candidate_harness: str,
                       candidate_model: str, *,
                       binding_task_type: str = "review") -> dict:
    """Advisory summary of one candidate's projected shadow evidence.

    ``floor_met`` says only that there is enough shadow evidence to be worth
    reading. It is never an upgrade: ``binding_floor_met`` reports the separate,
    binding five-sample bar, and ``advisory_only`` is always true to make the
    distinction impossible to misread at a call site.
    """
    if not candidate_harness or not candidate_model:
        raise ValueError("advisory readiness requires a candidate harness and model")

    samples = projected_samples(conn, candidate_harness, candidate_model)
    qualified = [s for s in samples if float(s.get("measured_cost_usd") or 0.0) > 0]
    costs = [float(s["measured_cost_usd"]) for s in qualified]
    binding_samples = _binding_sample_count(
        conn, candidate_harness, candidate_model, binding_task_type)
    return {
        "candidate_harness": candidate_harness,
        "candidate_model": candidate_model,
        "samples": len(samples),
        "qualified_samples": len(qualified),
        "unqualified_samples": len(samples) - len(qualified),
        "distinct_prs": len({s.get("pr_number") for s in qualified}),
        "agreement": (sum(int(s.get("agreement") or 0) for s in qualified) / len(qualified))
                     if qualified else 0.0,
        "false_approvals": sum(int(s.get("false_approval") or 0) for s in qualified),
        "median_cost_usd": median(costs) if costs else 0.0,
        "total_cost_usd": sum(costs),
        "floor": ADVISORY_SAMPLE_FLOOR,
        "floor_met": len(qualified) >= ADVISORY_SAMPLE_FLOOR,
        "binding_task_type": binding_task_type,
        "binding_samples": binding_samples,
        "binding_floor": SAMPLE_SIZE_FLOOR,
        "binding_floor_met": binding_samples >= SAMPLE_SIZE_FLOOR,
        "advisory_only": True,
    }


def advisory_report(conn: sqlite3.Connection,
                    candidate_harness: Optional[str] = None) -> list[dict]:
    """One advisory summary per projected (harness, model) pair."""
    pairs = conn.execute(
        "SELECT DISTINCT agent, model_version FROM capability_ratings"
        " WHERE signal_source = ?" + (" AND agent = ?" if candidate_harness else "")
        + " ORDER BY agent, model_version",
        (SIGNAL_SOURCE, candidate_harness) if candidate_harness else (SIGNAL_SOURCE,),
    ).fetchall()
    return [advisory_readiness(conn, harness, model) for harness, model in pairs]
