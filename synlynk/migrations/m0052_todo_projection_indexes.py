"""Index the story and goal relationships used to render todo.md."""

from synlynk.migrations import Migration


def _up(conn):
    for ddl in (
        "CREATE INDEX IF NOT EXISTS idx_goals_arc_version ON goals(arc_version)",
        "CREATE INDEX IF NOT EXISTS idx_goal_contributions_story_id ON goal_contributions(story_id)",
        "CREATE INDEX IF NOT EXISTS idx_goal_contributions_goal_id ON goal_contributions(goal_id)",
        "CREATE INDEX IF NOT EXISTS idx_goals_status ON goals(status)",
        "CREATE INDEX IF NOT EXISTS idx_stories_archived_created ON stories(archived_at, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_stories_goal_id ON stories(goal_id)",
    ):
        conn.execute(ddl)


MIGRATION = Migration(version=52, name="todo_projection_indexes", up=_up)
