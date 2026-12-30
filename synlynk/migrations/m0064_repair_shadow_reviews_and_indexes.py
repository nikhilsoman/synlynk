"""Restore schema objects skipped by the migration 44 and 52 collisions."""

import sqlite3

from synlynk.migrations import Migration
from synlynk.migrations.m0044_shadow_reviews import _up as create_shadow_reviews
from synlynk.migrations.m0052_todo_projection_indexes import _up as create_projection_indexes


def _up(conn: sqlite3.Connection) -> None:
    create_shadow_reviews(conn)
    create_projection_indexes(conn)


MIGRATION = Migration(version=64, name="repair_shadow_reviews_and_indexes", up=_up)
