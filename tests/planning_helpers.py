import sqlite3

from synlynk.migrations.m0057_planning import MIGRATION


def make_db():
    conn = sqlite3.connect(":memory:")
    MIGRATION.up(conn)
    return conn


def make_sweep_db():
    from synlynk.db_schema import _DB_SCHEMA

    conn = make_db()
    conn.executescript(_DB_SCHEMA)
    conn.execute("CREATE TABLE jobs(id INTEGER)")
    conn.execute("ALTER TABLE stories ADD COLUMN goal_id TEXT")
    conn.execute("ALTER TABLE stories ADD COLUMN status TEXT")
    conn.execute("INSERT INTO stories(story_id, gh_issue, goal_id) VALUES('parent', '6078', 'goal-test')")
    conn.commit()
    return conn
