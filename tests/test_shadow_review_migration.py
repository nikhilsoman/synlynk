import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.migrations import runner


@pytest.mark.parametrize("upgrade", [False, True])
def test_shadow_run_schema(tmp_path, monkeypatch, upgrade):
    with closing(sqlite3.connect(tmp_path / "state.db")) as conn:
        if upgrade:
            with monkeypatch.context() as patch:
                patch.setattr(runner, "MIGRATIONS", [
                    migration for migration in runner.MIGRATIONS if migration.version <= 64
                ])
                _migrate_db(conn)
            conn.execute("INSERT INTO shadow_reviews (pr_number, head_sha) VALUES (1, 'old')")
            conn.commit()
        _migrate_db(conn)
        assert {"repository", "binding_review_id", "sweep_id", "status",
                "reserved_usd", "actual_cost_usd", "started_at", "finished_at",
                "settled_at", "candidate_model"} <= {
            row[1] for row in conn.execute("PRAGMA table_info(shadow_reviews)")
        }
        assert "idx_shadow_reviews_pr_sha_job" in {
            row[1] for row in conn.execute("PRAGMA index_list(shadow_reviews)")
        }
        if upgrade:
            assert conn.execute("SELECT head_sha FROM shadow_reviews").fetchone() == ("old",)
        sql = """INSERT INTO shadow_reviews
                 (repository, pr_number, head_sha, candidate_model, status)
                 VALUES ('org/repo', 1, 'new', 'model', ?)"""
        conn.execute(sql, ("reserved",))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql, ("resolved",))
        conn.execute("UPDATE shadow_reviews SET status = 'stale' WHERE head_sha = 'new'")
        conn.execute(sql, ("resolved",))
