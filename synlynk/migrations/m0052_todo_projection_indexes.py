"""Index the story and goal relationships used to render todo.md."""

from synlynk.migrations import Migration


def _up(conn):
    # The migration runner also supports ledger-only and legacy databases
    # that lack some or all of the application projection columns.
    indexes_by_table = {
        "goals": (
            ("idx_goals_arc_version", ("arc_version",)),
            ("idx_goals_status", ("status",)),
        ),
        "goal_contributions": (
            ("idx_goal_contributions_story_id", ("story_id",)),
            ("idx_goal_contributions_goal_id", ("goal_id",)),
        ),
        "stories": (
            ("idx_stories_archived_created", ("archived_at", "created_at")),
            ("idx_stories_goal_id", ("goal_id",)),
        ),
    }
    for table, indexes in indexes_by_table.items():
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, required in indexes:
            if columns.issuperset(required):
                conn.execute(
                    f"CREATE INDEX IF NOT EXISTS {name} ON {table}({', '.join(required)})"
                )


MIGRATION = Migration(version=52, name="todo_projection_indexes", up=_up)
