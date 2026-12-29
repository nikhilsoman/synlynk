"""Migration 60: add task_type column to capability_ratings and backfill via job linkage.

Fixes the empty-join defect where synlynk/routing.py queried capability_ratings
using task types against the discipline column (which holds story disciplines
like 'backend' / 'testing'). Backfills only from explicit daemon_jobs /
cost_entries.type_id job-id linkage when unambiguous and within the
task_allocation vocabulary; rows that cannot be linked stay NULL.
"""

import sqlite3
from typing import Iterable, Optional

from synlynk.migrations import Migration
from synlynk.routing import valid_task_types


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    if not exists:
        return set()
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _coalesce_nonempty(cols: Iterable[str], prefix: str = "") -> Optional[str]:
    """Build a SQL expression returning the first non-empty column value."""
    exprs = [f"NULLIF({prefix}{col}, '')" for col in cols]
    if not exprs:
        return None
    if len(exprs) == 1:
        return exprs[0]
    return "COALESCE(" + ", ".join(exprs) + ")"


def _collect_valid(rows: list[tuple], vocab: frozenset[str], candidates: set[str]) -> None:
    for (val,) in rows:
        if val is None:
            continue
        cleaned = str(val).strip()
        if cleaned in vocab:
            candidates.add(cleaned)


def _backfill_task_types(conn: sqlite3.Connection, cr_cols: set[str]) -> None:
    vocab = valid_task_types()
    if not vocab:
        return

    dj_cols = _table_columns(conn, "daemon_jobs")
    ce_cols = _table_columns(conn, "cost_entries")
    if not dj_cols and not ce_cols:
        return

    has_cr_job_id = "job_id" in cr_cols
    seed_filter = (
        " AND (signal_source IS NULL OR signal_source NOT IN ('baseline_seed', 'seed'))"
        if "signal_source" in cr_cols
        else ""
    )

    if "story_id" not in cr_cols or "agent" not in cr_cols:
        if not has_cr_job_id:
            return
        pending_rows = conn.execute(
            f"SELECT rowid, NULL, NULL, job_id FROM capability_ratings "
            f"WHERE task_type IS NULL{seed_filter}"
        ).fetchall()
    else:
        cr_select_job = "job_id" if has_cr_job_id else "NULL AS job_id"
        pending_rows = conn.execute(
            f"SELECT rowid, story_id, agent, {cr_select_job} FROM capability_ratings "
            f"WHERE task_type IS NULL{seed_filter}"
        ).fetchall()

    if not pending_rows:
        return

    dj_harness_cols = [c for c in ("actual_harness", "harness", "agent") if c in dj_cols]
    dj_task_cols = [c for c in ("task_type", "type_id") if c in dj_cols]
    ce_harness_cols = [c for c in ("harness", "agent") if c in ce_cols]

    dj_harness_expr = _coalesce_nonempty(dj_harness_cols)
    dj_task_expr = _coalesce_nonempty(dj_task_cols)
    dj_task_prefixed = _coalesce_nonempty(dj_task_cols, prefix="dj.")
    ce_harness_prefixed = _coalesce_nonempty(ce_harness_cols, prefix="ce.")
    ce_effective_filter = (
        " AND COALESCE(ce.estimate_basis, '') != 'superseded_by_transcript'"
        if "estimate_basis" in ce_cols
        else ""
    )

    for rowid, story_id, agent, cr_job_id in pending_rows:
        candidates: set[str] = set()

        if cr_job_id:
            if "job_id" in dj_cols and dj_task_expr:
                _collect_valid(
                    conn.execute(
                        f"SELECT {dj_task_expr} FROM daemon_jobs WHERE job_id = ?",
                        (cr_job_id,),
                    ).fetchall(),
                    vocab,
                    candidates,
                )
            if "job_id" in ce_cols and "type_id" in ce_cols:
                _collect_valid(
                    conn.execute(
                        f"SELECT ce.type_id FROM cost_entries ce "
                        f"WHERE ce.job_id = ?{ce_effective_filter}",
                        (cr_job_id,),
                    ).fetchall(),
                    vocab,
                    candidates,
                )
        elif story_id and agent:
            if "job_id" in ce_cols and "story_id" in ce_cols and ce_harness_prefixed:
                if "job_id" in dj_cols and dj_task_prefixed:
                    select_expr = (
                        f"COALESCE({dj_task_prefixed}, NULLIF(ce.type_id, ''))"
                        if "type_id" in ce_cols
                        else dj_task_prefixed
                    )
                    rows = conn.execute(
                        f"SELECT {select_expr} "
                        f"FROM cost_entries ce "
                        f"LEFT JOIN daemon_jobs dj ON dj.job_id = ce.job_id "
                        f"WHERE ce.job_id IS NOT NULL AND TRIM(ce.job_id) != '' "
                        f"AND ce.story_id = ? AND {ce_harness_prefixed} = ?"
                        f"{ce_effective_filter}",
                        (story_id, agent),
                    ).fetchall()
                    _collect_valid(rows, vocab, candidates)
                elif "type_id" in ce_cols:
                    rows = conn.execute(
                        f"SELECT ce.type_id FROM cost_entries ce "
                        f"WHERE ce.job_id IS NOT NULL AND TRIM(ce.job_id) != '' "
                        f"AND ce.story_id = ? AND {ce_harness_prefixed} = ?"
                        f"{ce_effective_filter}",
                        (story_id, agent),
                    ).fetchall()
                    _collect_valid(rows, vocab, candidates)

            if "job_id" in dj_cols and "story_id" in dj_cols and dj_harness_expr and dj_task_expr:
                rows = conn.execute(
                    f"SELECT {dj_task_expr} FROM daemon_jobs "
                    f"WHERE job_id IS NOT NULL AND TRIM(job_id) != '' "
                    f"AND story_id = ? AND {dj_harness_expr} = ?",
                    (story_id, agent),
                ).fetchall()
                _collect_valid(rows, vocab, candidates)

        if len(candidates) == 1:
            resolved = next(iter(candidates))
            conn.execute(
                "UPDATE capability_ratings SET task_type = ? "
                "WHERE rowid = ? AND task_type IS NULL",
                (resolved, rowid),
            )


def _up(conn: sqlite3.Connection) -> None:
    cr_cols = _table_columns(conn, "capability_ratings")
    if not cr_cols:
        return

    if "task_type" not in cr_cols:
        try:
            conn.execute("ALTER TABLE capability_ratings ADD COLUMN task_type TEXT")
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc).lower():
                raise
        cr_cols.add("task_type")

    if "agent" in cr_cols:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_capability_ratings_agent_task_type "
            "ON capability_ratings(agent, task_type)"
        )

    _backfill_task_types(conn, cr_cols)


MIGRATION = Migration(
    version=60,
    name="capability_ratings_task_type",
    up=_up,
)
