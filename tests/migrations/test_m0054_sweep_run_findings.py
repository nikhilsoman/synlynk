import sqlite3

from synlynk.db_schema import SWEEP_RUNS_SCHEMA
from synlynk.migrations.runner import run_pending_migrations


def test_findings_column_is_added_to_an_existing_sweep_runs_table():
    with sqlite3.connect(":memory:") as conn:
        # a sweep_runs table created before the findings column existed
        conn.execute(
            """CREATE TABLE sweep_runs (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                role         TEXT NOT NULL,
                archetype    TEXT,
                sfia_code    TEXT,
                cycle_id     TEXT NOT NULL,
                started_at   TEXT NOT NULL,
                finished_at  TEXT,
                outcome      TEXT NOT NULL,
                effect_count INTEGER NOT NULL DEFAULT 0,
                error        TEXT
            )"""
        )
        conn.execute(
            "INSERT INTO sweep_runs (role, cycle_id, started_at, outcome) "
            "VALUES ('maintainer', 'cycle-old', '1970-01-01T00:00:00+00:00', 'completed')"
        )
        conn.execute("PRAGMA user_version = 53")

        run_pending_migrations(conn)

        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 54
        columns = {row[1] for row in conn.execute("PRAGMA table_info(sweep_runs)")}
        assert "findings" in columns
        # the pre-existing row survives, with no findings recorded
        row = conn.execute("SELECT cycle_id, findings FROM sweep_runs").fetchone()
        assert row == ("cycle-old", None)


def test_fresh_schema_already_carries_the_findings_column():
    with sqlite3.connect(":memory:") as conn:
        for statement in SWEEP_RUNS_SCHEMA:
            conn.execute(statement)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(sweep_runs)")}
        assert "findings" in columns
