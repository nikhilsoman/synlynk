"""Runner for versioned migrations numbered 16 and above.

Versions 1-15 are applied by synlynk.db._run_legacy_migration_and_repairs
before this runner is ever called — see synlynk/migrations/__init__.py.
"""
import logging
import sqlite3
from datetime import datetime, timezone

from synlynk.migrations import Migration
from synlynk.migrations.m0016_cost_entries_pr_number import MIGRATION as M0016
from synlynk.migrations.m0017_daemon_job_purpose import MIGRATION as M0017
from synlynk.migrations.m0018_job_provenance_attestations import MIGRATION as M0018
from synlynk.migrations.m0019_policy_gate_events import MIGRATION as M0019
from synlynk.migrations.m0020_quota_snapshots import MIGRATION as M0020
from synlynk.migrations.m0021_harness_model_catalog import MIGRATION as M0021
from synlynk.migrations.m0022_subscriptions_harness_name import MIGRATION as M0022
from synlynk.migrations.m0023_cleanse_execution_log_models import MIGRATION as M0023
from synlynk.migrations.m0024_local_pilot_ledger import MIGRATION as M0024
from synlynk.migrations.m0025_local_pilot_review_selection import MIGRATION as M0025
from synlynk.migrations.m0026_local_pilot_resume_authorization import MIGRATION as M0026
from synlynk.migrations.m0027_local_pilot_resume_lifecycle_serialization import MIGRATION as M0027
from synlynk.migrations.m0028_deprecate_execution_log_models import MIGRATION as M0028
from synlynk.migrations.m0029_roadmap_arcs_milestone_eligibility import MIGRATION as M0029
from synlynk.migrations.m0030_github_sync_map import MIGRATION as M0030
from synlynk.migrations.m0031_quota_burn_rate_weights import MIGRATION as M0031
from synlynk.migrations.m0032_approval_tickets_constituent_stories import MIGRATION as M0032
from synlynk.migrations.m0033_stories_proposal_order import MIGRATION as M0033
from synlynk.migrations.m0034_approval_tickets_theme import MIGRATION as M0034
from synlynk.migrations.m0035_routing_rotation_state import MIGRATION as M0035
from synlynk.migrations.m0036_requested_harness_attribution import MIGRATION as M0036
from synlynk.migrations.m0037_goals_arc_phase_uid import MIGRATION as M0037
from synlynk.migrations.m0038_github_sync_map_uid_cutover import MIGRATION as M0038
from synlynk.migrations.m0039_exploration_spend_cap import MIGRATION as M0039
from synlynk.migrations.m0040_exploration_spend_tracking import MIGRATION as M0040
from synlynk.migrations.m0041_native_session_capture import MIGRATION as M0041
from synlynk.migrations.m0042_release_packaging import MIGRATION as M0042
from synlynk.migrations.m0043_roadmap_arc_relabel import MIGRATION as M0043
from synlynk.migrations.m0044_shadow_reviews import MIGRATION as M0044
from synlynk.migrations.m0045_review_attempts import MIGRATION as M0045
from synlynk.migrations.m0046_release_approvals import MIGRATION as M0046
from synlynk.migrations.m0047_backlog_priority import MIGRATION as M0047
from synlynk.migrations.m0048_terminal_outbox import MIGRATION as M0048
from synlynk.migrations.m0049_coordinator_ledger import MIGRATION as M0049
from synlynk.migrations.m0050_attempt_fencing import MIGRATION as M0050
from synlynk.migrations.m0051_write_reservations import MIGRATION as M0051
from synlynk.migrations.m0052_todo_projection_indexes import INDEXES_BY_TABLE
from synlynk.migrations.m0052_todo_projection_indexes import MIGRATION as M0052
from synlynk.migrations.m0053_sweep_runs import MIGRATION as M0053
from synlynk.migrations.m0054_eval_trace_tables import MIGRATION as M0054
from synlynk.migrations.m0055_sweep_run_findings import MIGRATION as M0055
from synlynk.migrations.m0056_sweep_eligibility import MIGRATION as M0056
from synlynk.migrations.m0057_planning import MIGRATION as M0057
from synlynk.migrations.m0058_roadmap_arc_releases import MIGRATION as M0058
from synlynk.migrations.m0059_review_attempts_fallback_pending import MIGRATION as M0059
from synlynk.migrations.m0060_capability_ratings_task_type import MIGRATION as M0060
from synlynk.migrations.m0061_daemon_jobs_reconcile_skipped import MIGRATION as M0061
from synlynk.migrations.m0062_repair_cost_entries_pr_number import MIGRATION as M0062
from synlynk.migrations.m0063_gateway_dimension import MIGRATION as M0063
from synlynk.migrations.m0064_repair_shadow_reviews_and_indexes import MIGRATION as M0064
from synlynk.migrations.m0065_shadow_review_runs import MIGRATION as M0065
from synlynk.migrations.m0066_shadow_review_evidence import MIGRATION as M0066
from synlynk.migrations.m0067_eval_framework import MIGRATION as M0067
from synlynk.migrations.m0068_routing_observe_log import MIGRATION as M0068
from synlynk.wal_ledger import write_transaction

logger = logging.getLogger(__name__)

# Static, explicitly-imported registry. Append future Migration entries here
# in ascending version order — no dynamic directory scanning.
MIGRATIONS: list[Migration] = [
    M0016, M0017, M0018, M0019, M0020, M0021, M0022, M0023,
    M0024, M0025, M0026, M0027, M0028, M0029, M0030, M0031,
    M0032, M0033, M0034, M0035, M0036, M0037, M0038, M0039, M0040, M0041,
    M0042, M0043, M0044, M0045, M0046, M0047, M0048, M0049, M0050, M0051, M0052,
    M0053, M0054, M0055, M0056, M0057, M0058, M0059, M0060, M0061, M0062, M0063, M0064,
    M0065,
    M0066,
    M0067,
    M0068,
]


def _ensure_migration_history_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS migration_history (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )"""
    )


# Each entry is (SQLite object type, name, prerequisite table, required columns).
_EXPECTED_OBJECTS = {
    M0044.version: (
        ("table", "shadow_reviews", None, ()),
        ("index", "idx_shadow_reviews_pr_sha_job", None, ()),
        ("index", "idx_shadow_reviews_pr_number", None, ()),
    ),
    M0052.version: tuple(
        ("index", name, table, columns)
        for table, indexes in INDEXES_BY_TABLE.items()
        for name, columns in indexes
    ),
}


def check_migration_drift(conn: sqlite3.Connection) -> None:
    """Warn about recorded migrations with mismatched names or missing objects."""
    try:
        recorded_names = {
            row[0]: row[1]
            for row in conn.execute("SELECT version, name FROM migration_history")
        }
        for migration in MIGRATIONS:
            recorded_name = recorded_names.get(migration.version)
            if recorded_name is not None and recorded_name != migration.name:
                logger.warning(
                    "Migration %d name mismatch: code=%r, recorded=%r",
                    migration.version, migration.name, recorded_name,
                )

        expected_versions = _EXPECTED_OBJECTS.keys() & recorded_names.keys()
        if not expected_versions:
            return
        objects = {
            (row[0], row[1]) for row in conn.execute("SELECT type, name FROM main.sqlite_master")
        }
        columns_by_table = {}
        for version in sorted(expected_versions):
            missing = []
            for kind, name, table, required_columns in _EXPECTED_OBJECTS[version]:
                if (kind, name) in objects:
                    continue
                if table is not None:
                    if table not in columns_by_table:
                        columns_by_table[table] = {
                            row[1] for row in conn.execute(f"PRAGMA main.table_info({table})")
                        }
                    if not columns_by_table[table].issuperset(required_columns):
                        continue
                missing.append(name)
            if missing:
                logger.warning("Migration %d missing schema objects: %s", version, ", ".join(missing))
    except Exception:
        # This diagnostic must not prevent database startup.
        pass


def run_pending_migrations(conn: sqlite3.Connection) -> None:
    _ensure_migration_history_table(conn)
    conn.commit()

    current_version = conn.execute("PRAGMA user_version").fetchone()[0]
    pending = sorted(
        (m for m in MIGRATIONS if m.version > current_version),
        key=lambda m: m.version,
    )
    for migration in pending:
        # These migrations avoid executescript, so their schema changes,
        # version markers, and history entries can be committed atomically.
        # Earlier migrations predate this contract and may use executescript.
        if migration.version in {
            M0024.version, M0026.version, M0049.version, M0050.version, M0051.version,
            M0052.version, M0059.version, M0061.version, M0062.version, M0063.version,
            M0064.version, M0065.version, M0066.version, M0067.version, M0068.version,
        }:
            with write_transaction(conn):
                migration.up(conn)
                conn.execute(f"PRAGMA user_version = {migration.version}")
                conn.execute(
                    "INSERT OR REPLACE INTO migration_history (version, name, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.name, datetime.now(timezone.utc).isoformat()),
                )
            continue

        migration.up(conn)
        conn.execute(f"PRAGMA user_version = {migration.version}")
        conn.execute(
            "INSERT OR REPLACE INTO migration_history (version, name, applied_at) VALUES (?, ?, ?)",
            (migration.version, migration.name, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()

    check_migration_drift(conn)
