from contextlib import closing

from synlynk import db
from synlynk.migrations.runner import run_pending_migrations


def test_fresh_database_applies_release_approvals_migration(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))

    with closing(db._get_db()) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 46
        columns = {
            row[1]: (row[2], row[3], row[5])
            for row in conn.execute("PRAGMA table_info(release_approvals)")
        }
        assert columns == {
            "approval_comment_id": ("INTEGER", 0, 1),
            "version": ("TEXT", 1, 0),
            "commit_sha": ("TEXT", 1, 0),
            "manifest_digest": ("TEXT", 1, 0),
            "event": ("TEXT", 1, 0),
            "at": ("TEXT", 1, 0),
        }


def test_release_approvals_migration_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))

    with closing(db._get_db()) as conn:
        approval = (123, "0.41.1", "a" * 40, "b" * 64, "approved", "2026-12-15T00:00:00Z")
        conn.execute("INSERT INTO release_approvals VALUES (?, ?, ?, ?, ?, ?)", approval)
        conn.commit()
        history_query = "SELECT name, applied_at FROM migration_history WHERE version = 46"
        history = conn.execute(history_query).fetchall()
        assert [row[0] for row in history] == ["release_approvals"]

        run_pending_migrations(conn)

        assert [tuple(row) for row in conn.execute("SELECT * FROM release_approvals")] == [
            approval
        ]
        assert conn.execute(history_query).fetchall() == history
