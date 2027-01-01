import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.migrations import runner
from synlynk.target_selector import ensure_observe_table


def test_upgrade_to_m0068(monkeypatch):
    migrations = [migration for migration in runner.MIGRATIONS if migration.version <= 68]
    with closing(sqlite3.connect(":memory:")) as conn:
        monkeypatch.setattr(runner, "MIGRATIONS", migrations[:-1])
        _migrate_db(conn)
        assert conn.execute("PRAGMA user_version").fetchone() == (67,)
        monkeypatch.setattr(runner, "MIGRATIONS", migrations)
        runner.run_pending_migrations(conn)

        assert conn.execute("PRAGMA user_version").fetchone() == (68,)
        assert conn.execute(
            "SELECT name FROM migration_history WHERE version = 68"
        ).fetchone() == ("routing_observe_log",)
        assert [row[2] for row in conn.execute(
            "PRAGMA index_info(idx_routing_observe_log_task_time)"
        )] == ["task_type", "observed_at"]
        conn.execute("""
            INSERT INTO routing_observe_log
                (task_type, eligible_harnesses, would_route_to, actual_pick, match)
            VALUES ('test', '["codex"]', 'codex', 'codex', 1)
        """)
        assert conn.execute(
            "SELECT observed_at IS NOT NULL FROM routing_observe_log"
        ).fetchone() == (1,)


@pytest.mark.parametrize("create_schema", [runner.M0068.up, ensure_observe_table])
def test_observe_schema_respects_caller_rollback(create_schema):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("BEGIN")
        create_schema(conn)
        conn.rollback()

        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE name = 'routing_observe_log'"
        ).fetchone() is None
