import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.migrations import runner


@pytest.fixture(autouse=True)
def migration_66_baseline(monkeypatch):
    monkeypatch.setattr(runner, "MIGRATIONS", [
        migration for migration in runner.MIGRATIONS if migration.version <= 66
    ])


@pytest.mark.parametrize("upgrade", [False, True])
def test_shadow_review_evidence_migration(tmp_path, monkeypatch, upgrade):
    with closing(sqlite3.connect(tmp_path / "state.db")) as conn:
        if upgrade:
            with monkeypatch.context() as patch:
                patch.setattr(runner, "MIGRATIONS", [
                    migration for migration in runner.MIGRATIONS if migration.version <= 65
                ])
                _migrate_db(conn)
            assert conn.execute("PRAGMA user_version").fetchone() == (65,)
            conn.execute("""
                INSERT INTO shadow_reviews (pr_number, head_sha, binding_reviewer, binding_verdict)
                VALUES (1, 'abc', 'qa', 'APPROVE')
            """)
            conn.commit()

        _migrate_db(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 66
        rows = conn.execute("""
            SELECT verdict_artifact_ref, binding_review_url, binding_job_id,
                   binding_reviewer, binding_verdict FROM shadow_reviews
        """).fetchall()
        assert rows == ([(None, None, None, "qa", "APPROVE")] if upgrade else [])
        assert conn.execute("SELECT count(*) FROM shadow_review_pause_outbox").fetchone() == (0,)

        before = list(conn.iterdump())
        runner.run_pending_migrations(conn)
        runner.M0066.up(conn)
        assert list(conn.iterdump()) == before
