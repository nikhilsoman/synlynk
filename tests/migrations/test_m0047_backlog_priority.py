import sqlite3

from synlynk import db
from synlynk.migrations.runner import run_pending_migrations


def test_migration_skips_database_without_backlog_items():
    from synlynk.migrations.m0047_backlog_priority import MIGRATION

    with sqlite3.connect(":memory:") as conn:
        MIGRATION.up(conn)
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'backlog_items'"
        ).fetchone() is None


def test_v46_database_gains_priority_and_preserves_rows(tmp_path):
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute("CREATE TABLE backlog_items (id INTEGER PRIMARY KEY, title TEXT)")
    conn.execute("INSERT INTO backlog_items VALUES (1, 'existing')")
    conn.execute("PRAGMA user_version = 46")
    conn.commit()

    run_pending_migrations(conn)
    run_pending_migrations(conn)

    assert conn.execute("SELECT title, priority FROM backlog_items").fetchone() == ("existing", 5)
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 47
    conn.execute("UPDATE backlog_items SET priority = 2 WHERE id = 1")
    from synlynk.migrations.runner import MIGRATIONS
    next(m for m in MIGRATIONS if m.version == 47).up(conn)
    assert conn.execute("SELECT priority FROM backlog_items").fetchone() == (2,)
    conn.close()


def test_fresh_database_has_priority_and_migration_can_rerun(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "fresh.db"))
    conn = db._get_db()
    conn.execute("INSERT INTO backlog_items (title) VALUES ('fresh')")
    from synlynk.migrations.runner import MIGRATIONS
    next(m for m in MIGRATIONS if m.version == 47).up(conn)
    run_pending_migrations(conn)
    assert conn.execute("SELECT priority FROM backlog_items WHERE title = 'fresh'").fetchone() == (5,)
    conn.close()
