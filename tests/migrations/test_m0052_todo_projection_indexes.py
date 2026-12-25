import sqlite3

from synlynk.migrations.runner import run_pending_migrations


def test_todo_indexes_support_partial_legacy_schema():
    with sqlite3.connect(":memory:") as conn:
        conn.executescript("""
            CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT);
            INSERT INTO stories VALUES ('story-1', 'goal-1');
            PRAGMA user_version = 51;
        """)

        run_pending_migrations(conn)

        # later migrations may bump the version further; m0052 must have applied
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 52
        assert conn.execute("SELECT * FROM stories").fetchall() == [("story-1", "goal-1")]
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(stories)")}
        assert "idx_stories_goal_id" in indexes
        assert "idx_stories_archived_created" not in indexes
