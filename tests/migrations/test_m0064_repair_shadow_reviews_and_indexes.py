import logging
import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.migrations import runner
from synlynk.migrations.runner import check_migration_drift, run_pending_migrations


PROJECTION_INDEXES = {
    "idx_goals_arc_version",
    "idx_goals_status",
    "idx_goal_contributions_story_id",
    "idx_goal_contributions_goal_id",
    "idx_stories_archived_created",
    "idx_stories_goal_id",
}


@pytest.fixture(autouse=True)
def migration_64_baseline(monkeypatch):
    monkeypatch.setattr(runner, "MIGRATIONS", [
        migration for migration in runner.MIGRATIONS if migration.version <= 64
    ])


def _assert_schema(conn):
    objects = dict(conn.execute("SELECT name, type FROM sqlite_master"))
    assert objects["shadow_reviews"] == "table"
    for name in PROJECTION_INDEXES | {
        "idx_shadow_reviews_pr_sha_job",
        "idx_shadow_reviews_pr_number",
    }:
        assert objects[name] == "index"


def test_fresh_database_has_repaired_schema():
    with closing(sqlite3.connect(":memory:")) as conn:
        _migrate_db(conn)
        _assert_schema(conn)


def test_runner_repairs_database_with_colliding_history(caplog):
    with closing(sqlite3.connect(":memory:")) as conn:
        _migrate_db(conn)
        conn.execute("DROP TABLE shadow_reviews")
        for name in PROJECTION_INDEXES:
            conn.execute(f"DROP INDEX {name}")
        conn.executescript("""
            DELETE FROM migration_history WHERE version > 63;
            UPDATE migration_history SET name = 'terminal_outbox' WHERE version = 44;
            UPDATE migration_history SET name = 'goals_v2_schema' WHERE version = 52;
            PRAGMA user_version = 63;
        """)

        with caplog.at_level(logging.WARNING, logger="synlynk.migrations.runner"):
            run_pending_migrations(conn)

        _assert_schema(conn)
        assert conn.execute("SELECT version, name FROM migration_history WHERE version >= 64").fetchall() == [
            (64, "repair_shadow_reviews_and_indexes")
        ]
        warnings = [record.message for record in caplog.records if record.name == "synlynk.migrations.runner"]
        assert len(warnings) == 2
        assert any(all(term in line for term in ("44", "shadow_reviews", "terminal_outbox")) for line in warnings)
        assert any(all(term in line for term in ("52", "todo_projection_indexes", "goals_v2_schema")) for line in warnings)


def test_repair_preserves_existing_schema_and_data_and_runner_is_repeatable():
    with closing(sqlite3.connect(":memory:")) as conn:
        _migrate_db(conn)
        conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha) VALUES (123, 'abc')")
        conn.executescript("DELETE FROM migration_history WHERE version > 63; PRAGMA user_version = 63;")
        before = [line for line in conn.iterdump() if "migration_history" not in line]
        schema_version = conn.execute("PRAGMA schema_version").fetchone()

        run_pending_migrations(conn)
        assert [line for line in conn.iterdump() if "migration_history" not in line] == before
        assert conn.execute("PRAGMA schema_version").fetchone() == schema_version
        assert conn.execute("PRAGMA user_version").fetchone() == (64,)

        after = list(conn.iterdump())
        run_pending_migrations(conn)
        assert list(conn.iterdump()) == after
        assert conn.execute("PRAGMA schema_version").fetchone() == schema_version


def test_runner_accepts_empty_history(caplog):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("PRAGMA user_version = 64")
        run_pending_migrations(conn)
        assert conn.execute("SELECT * FROM migration_history").fetchall() == []
        assert not caplog.records


def test_drift_warns_about_missing_objects_for_recorded_versions(caplog):
    with closing(sqlite3.connect(":memory:")) as conn:
        _migrate_db(conn)
        conn.execute("DROP TABLE shadow_reviews")
        for name in PROJECTION_INDEXES:
            conn.execute(f"DROP INDEX {name}")
        conn.execute("UPDATE migration_history SET name = 'terminal_outbox' WHERE version = 44")
        conn.execute("UPDATE migration_history SET name = 'goals_v2_schema' WHERE version = 52")

        check_migration_drift(conn)

        for version, names in (
            (44, {"shadow_reviews", "idx_shadow_reviews_pr_sha_job", "idx_shadow_reviews_pr_number"}),
            (52, PROJECTION_INDEXES),
        ):
            assert any(
                record.levelno == logging.WARNING
                and f"Migration {version} missing" in record.message
                and all(name in record.message for name in names)
                for record in caplog.records
            )


def test_drift_is_silent_on_healthy_database(caplog):
    with closing(sqlite3.connect(":memory:")) as conn:
        _migrate_db(conn)
        caplog.clear()
        check_migration_drift(conn)
        assert not caplog.records


def test_drift_skips_indexes_without_required_columns(caplog):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.executescript("""
            CREATE TABLE migration_history (version INTEGER, name TEXT);
            INSERT INTO migration_history VALUES (52, 'todo_projection_indexes');
            CREATE TABLE stories (archived_at TEXT);
        """)
        check_migration_drift(conn)
        assert not caplog.records


def test_drift_does_not_raise_on_closed_connection():
    conn = sqlite3.connect(":memory:")
    conn.close()
    check_migration_drift(conn)
