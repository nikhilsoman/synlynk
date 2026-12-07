import sqlite3

import pytest

from synlynk.db import _migrate_db
from synlynk.governs_engine import GoalResolution, associate_story, resolve_goal_for_story


def _connection(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "state.db"))
    _migrate_db(conn)
    return conn


def _goal(conn, goal_id, outcome, criterion="measurable delivery", status="active", kind="feature"):
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, kind) VALUES (?, ?, ?, ?, ?)",
        (goal_id, outcome, criterion, status, kind),
    )


def test_derived_keyword_ignores_stopwords_and_generic_synlynk_terms(tmp_path):
    conn = _connection(tmp_path)
    _goal(conn, "goal-generic", "Synlynk governs the workspace", "for agents and stories")

    resolution = resolve_goal_for_story(
        conn, title="Work in the Synlynk workspace for governs and agents"
    )

    assert resolution == GoalResolution(None, "unresolved", "unresolved")


def test_derived_keyword_requires_three_meaningful_hits_and_twenty_percent_overlap(tmp_path):
    conn = _connection(tmp_path)
    _goal(conn, "goal-speed", "Fast durable release pipeline", "verified deployment latency")

    two_hits = resolve_goal_for_story(conn, title="Improve durable release documentation")
    enough_hits = resolve_goal_for_story(
        conn, title="Make the durable release pipeline reliable today"
    )

    assert two_hits == GoalResolution(None, "unresolved", "unresolved")
    assert enough_hits == GoalResolution("goal-speed", "derived_keyword", "inferred")


@pytest.mark.parametrize("status", ["done", "shipped", "archived", "cancelled"])
def test_resolve_goal_excludes_terminal_goals_and_rejects_explicit_attach(tmp_path, status):
    conn = _connection(tmp_path)
    _goal(conn, "goal-terminal", "Durable release pipeline", status=status)
    conn.execute(
        "INSERT INTO goal_aliases (goal_id, pattern, product_id) VALUES (?, ?, '')",
        ("goal-terminal", "release alias"),
    )
    conn.execute("INSERT INTO stories (story_id, title) VALUES ('story-1', 'Work')")

    assert resolve_goal_for_story(conn, title="release alias") == GoalResolution(
        None, "unresolved", "unresolved"
    )
    assert resolve_goal_for_story(conn, title="durable release pipeline") == GoalResolution(
        None, "unresolved", "unresolved"
    )
    with pytest.raises(RuntimeError, match="terminal goal"):
        associate_story(conn, "story-1", explicit_goal="goal-terminal", emit=False)
    assert associate_story(
        conn,
        "story-1",
        explicit_goal="goal-terminal",
        allow_terminal=True,
        emit=False,
    ).goal_id == "goal-terminal"
