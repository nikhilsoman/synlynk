import sqlite3

from synlynk.migrations.m0057_planning import MIGRATION


def make_db():
    conn = sqlite3.connect(":memory:")
    MIGRATION.up(conn)
    return conn
