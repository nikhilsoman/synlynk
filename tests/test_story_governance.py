"""Tests for synlynk.story_governance.verify_story_four_point_attribution.

Covers the four attribution coordinates (Goal, Epic, Milestone, Arc),
the goal_contributions and roadmap_phases fallbacks, and the
story_not_found error path. Uses an isolated in-memory SQLite database
with the minimal schema the verifier queries.
"""

from __future__ import annotations

import sqlite3

import pytest

from synlynk.story_governance import verify_story_four_point_attribution


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.execute(
        """CREATE TABLE stories (
            story_id TEXT PRIMARY KEY,
            title TEXT,
            goal_id TEXT,
            phase TEXT,
            engg_domain TEXT,
            gh_issue TEXT
        )"""
    )
    c.execute(
        """CREATE TABLE goal_contributions (
            goal_id TEXT NOT NULL,
            story_id TEXT NOT NULL,
            link_status TEXT NOT NULL DEFAULT 'linked'
        )"""
    )
    c.execute(
        """CREATE TABLE roadmap_phases (
            arc_version TEXT,
            phase_title TEXT,
            story_id TEXT
        )"""
    )
    yield c
    c.close()


def add_story(conn, story_id, title=None, goal_id=None, phase=None,
              engg_domain=None, gh_issue=None):
    conn.execute(
        """INSERT INTO stories (story_id, title, goal_id, phase, engg_domain, gh_issue)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (story_id, title, goal_id, phase, engg_domain, gh_issue),
    )
    conn.commit()


def test_unknown_story_returns_not_found(conn):
    res = verify_story_four_point_attribution(conn, "story-nope")
    assert res["valid"] is False
    assert res["story_id"] == "story-nope"
    assert res["deficiencies"] == ["story_not_found"]


def test_empty_story_id_returns_not_found(conn):
    res = verify_story_four_point_attribution(conn, "")
    assert res["valid"] is False
    assert res["deficiencies"] == ["story_not_found"]


def test_fully_attributed_story_is_valid(conn):
    add_story(
        conn,
        "story-valid",
        title="Do the thing (#2458) [v0.25.6]",
        goal_id="goal-1",
        phase="build",
        engg_domain="governance",
    )
    res = verify_story_four_point_attribution(conn, "story-valid")
    assert res["valid"] is True
    assert res["deficiencies"] == []
    assert res["goal_id"] == "goal-1"


def test_goal_resolved_via_linked_contribution(conn):
    add_story(
        conn,
        "story-fallback-goal",
        title="Work (#99) v1.2.3",
        goal_id=None,
        phase="build",
        engg_domain="backend",
    )
    conn.execute(
        "INSERT INTO goal_contributions (goal_id, story_id, link_status)"
        " VALUES ('goal-9', 'story-fallback-goal', 'linked')"
    )
    conn.commit()
    res = verify_story_four_point_attribution(conn, "story-fallback-goal")
    assert res["valid"] is True
    assert res["goal_id"] == "goal-9"
    assert "missing_goal" not in res["deficiencies"]


def test_non_linked_contribution_does_not_satisfy_goal(conn):
    add_story(
        conn,
        "story-skipped",
        title="Work (#99) v1.2.3",
        goal_id=None,
        phase="build",
        engg_domain="backend",
    )
    conn.execute(
        "INSERT INTO goal_contributions (goal_id, story_id, link_status)"
        " VALUES ('goal-9', 'story-skipped', 'skipped')"
    )
    conn.commit()
    res = verify_story_four_point_attribution(conn, "story-skipped")
    assert res["valid"] is False
    assert "missing_goal" in res["deficiencies"]


def test_missing_goal_deficiency(conn):
    add_story(
        conn,
        "story-no-goal",
        title="Work (#99) v1.2.3",
        goal_id=None,
        phase="build",
        engg_domain="backend",
    )
    res = verify_story_four_point_attribution(conn, "story-no-goal")
    assert res["valid"] is False
    assert "missing_goal" in res["deficiencies"]


def test_epic_via_epic_slug_in_title(conn):
    add_story(
        conn,
        "story-epic-slug",
        title="Ship epic-job-truth work v2.0.0",
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
    )
    res = verify_story_four_point_attribution(conn, "story-epic-slug")
    assert "missing_epic" not in res["deficiencies"]
    assert res["valid"] is True


def test_epic_via_gh_issue_reference(conn):
    add_story(
        conn,
        "story-epic-issue",
        title="Plain title v2.0.0",
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
        gh_issue="gh:#1234",
    )
    res = verify_story_four_point_attribution(conn, "story-epic-issue")
    assert "missing_epic" not in res["deficiencies"]


def test_epic_and_milestone_via_roadmap_phase_linkage(conn):
    add_story(
        conn,
        "story-phase-linked",
        title="Plain title with no markers",
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
    )
    conn.execute(
        "INSERT INTO roadmap_phases (arc_version, phase_title, story_id)"
        " VALUES ('v1.0.0', 'Phase One', 'story-phase-linked')"
    )
    conn.commit()
    res = verify_story_four_point_attribution(conn, "story-phase-linked")
    assert "missing_epic" not in res["deficiencies"]
    assert "missing_milestone" not in res["deficiencies"]
    assert res["valid"] is True


def test_missing_epic_deficiency(conn):
    add_story(
        conn,
        "story-no-epic",
        title="Plain title v1.2.3",
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
    )
    res = verify_story_four_point_attribution(conn, "story-no-epic")
    assert res["valid"] is False
    assert "missing_epic" in res["deficiencies"]


def test_milestone_via_milestone_marker(conn):
    add_story(
        conn,
        "story-milestone-marker",
        title="Work (#42) milestone:ga-v1",
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
    )
    res = verify_story_four_point_attribution(conn, "story-milestone-marker")
    assert "missing_milestone" not in res["deficiencies"]


def test_missing_milestone_when_phase_arc_version_null(conn):
    add_story(
        conn,
        "story-null-arc",
        title="Plain title",
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
    )
    conn.execute(
        "INSERT INTO roadmap_phases (arc_version, phase_title, story_id)"
        " VALUES (NULL, 'Phase One', 'story-null-arc')"
    )
    conn.commit()
    res = verify_story_four_point_attribution(conn, "story-null-arc")
    # Phase row satisfies the epic coordinate but a NULL arc_version
    # cannot satisfy the milestone coordinate.
    assert "missing_epic" not in res["deficiencies"]
    assert "missing_milestone" in res["deficiencies"]
    assert res["valid"] is False


def test_missing_arc_when_domain_and_phase_empty(conn):
    add_story(
        conn,
        "story-no-arc",
        title="Work (#42) v1.2.3",
        goal_id="goal-1",
        phase=None,
        engg_domain=None,
    )
    res = verify_story_four_point_attribution(conn, "story-no-arc")
    assert res["valid"] is False
    assert res["deficiencies"] == ["missing_arc"]


def test_arc_satisfied_by_domain_only(conn):
    add_story(
        conn,
        "story-domain-only",
        title="Work (#42) v1.2.3",
        goal_id="goal-1",
        phase=None,
        engg_domain="backend",
    )
    res = verify_story_four_point_attribution(conn, "story-domain-only")
    assert "missing_arc" not in res["deficiencies"]
    assert res["valid"] is True


def test_arc_satisfied_by_phase_only(conn):
    add_story(
        conn,
        "story-phase-only",
        title="Work (#42) v1.2.3",
        goal_id="goal-1",
        phase="build",
        engg_domain=None,
    )
    res = verify_story_four_point_attribution(conn, "story-phase-only")
    assert "missing_arc" not in res["deficiencies"]
    assert res["valid"] is True


def test_all_deficiencies_reported_together(conn):
    add_story(conn, "story-bare", title="bare", goal_id=None)
    res = verify_story_four_point_attribution(conn, "story-bare")
    assert res["valid"] is False
    assert res["deficiencies"] == [
        "missing_goal",
        "missing_epic",
        "missing_milestone",
        "missing_arc",
    ]


def test_null_title_and_gh_issue_do_not_crash(conn):
    add_story(
        conn,
        "story-nulls",
        title=None,
        goal_id="goal-1",
        phase="build",
        engg_domain="backend",
        gh_issue=None,
    )
    res = verify_story_four_point_attribution(conn, "story-nulls")
    assert res["valid"] is False
    assert "missing_epic" in res["deficiencies"]
    assert "missing_milestone" in res["deficiencies"]
