"""Priority projection coverage for the generated task list (#2413)."""

from __future__ import annotations

import re
import sqlite3

import pytest


@pytest.fixture
def todo_fixture(project_dir, monkeypatch):
    import synlynk

    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE stories (
            story_id TEXT PRIMARY KEY, title TEXT, engg_domain TEXT,
            status TEXT, created_at TEXT, goal_id TEXT, archived_at TEXT
        );
        CREATE TABLE goals (goal_id TEXT, status TEXT, placement_status TEXT, kind TEXT);
        CREATE TABLE goal_contributions (story_id TEXT, goal_id TEXT);
        CREATE TABLE phases (story_id TEXT, arc_version TEXT);
        CREATE VIEW roadmap_phases AS SELECT DISTINCT * FROM phases;
        CREATE TABLE arcs (version TEXT, status TEXT);
        CREATE VIEW roadmap_arcs AS
            SELECT version, CASE WHEN (
                SELECT count(DISTINCT story_id) FROM phases WHERE arc_version = arcs.version
            ) > 0 THEN status END AS status
            FROM arcs;
        INSERT INTO arcs VALUES ('live', 'ready'), ('closed', 'done');
    """)
    monkeypatch.setattr(synlynk, "_get_db", lambda: conn)
    todo = project_dir / "project-docs" / "todo.md"
    monkeypatch.setattr(
        synlynk.db, "_write_generated_project_doc", lambda filename, content: todo.write_text(content)
    )
    yield conn, todo
    conn.close()


def test_todo_order_matches_correlated_query(todo_fixture):
    from synlynk.db import _generate_todo_md

    conn, todo = todo_fixture
    conn.executescript("""
        INSERT INTO goals VALUES ('feature', 'active', 'unresolved', 'feature');
        INSERT INTO goal_contributions VALUES ('contribution', 'feature');
        INSERT INTO phases VALUES ('ready', 'live'), ('ready', 'live'),
            ('claimed', 'live'), ('running', 'live'), ('draft', 'live'),
            ('closed', 'closed'), (NULL, 'live'), ('archived', 'live');
        INSERT INTO stories (story_id, status, created_at, goal_id, archived_at) VALUES
            ('ready', 'ready', '2099-01-01', 'feature', NULL),
            ('claimed', 'claimed', '2099-01-01', NULL, NULL),
            ('running', 'in_progress', '2099-01-02', NULL, NULL),
            ('draft', 'draft', '2099-01-04', 'feature', NULL),
            ('contribution', 'open', '2099-01-05', NULL, NULL),
            ('closed', 'ready', '2099-01-06', NULL, NULL),
            ('archived', 'ready', '2099-01-06', NULL, '2099-01-07');
    """)
    expected = conn.execute("""
        SELECT s.story_id FROM stories s WHERE s.archived_at IS NULL
        ORDER BY CASE
            WHEN EXISTS (
                SELECT 1 FROM roadmap_phases rp
                JOIN roadmap_arcs ra ON ra.version = rp.arc_version
                WHERE rp.story_id = s.story_id
                  AND ra.status IN ('in_progress', 'active', 'ready')
                  AND s.status IN ('in_progress', 'claimed', 'ready')
            ) THEN 0
            WHEN EXISTS (
                SELECT 1 FROM goals g
                WHERE (g.goal_id = s.goal_id OR EXISTS (
                    SELECT 1 FROM goal_contributions gc
                    WHERE gc.story_id = s.story_id AND gc.goal_id = g.goal_id
                ))
                  AND g.status IN ('active', 'in_progress')
                  AND (g.placement_status = 'placed' OR g.kind = 'feature')
            ) THEN 1
            ELSE 2 END, s.created_at DESC, s.story_id ASC
    """).fetchall()

    _generate_todo_md()

    assert re.findall(r"<!-- id:(.*?) -->", todo.read_text()) == [
        story_id for (story_id,) in expected
    ]


def test_todo_bounds_sql_work_for_1000_stories(todo_fixture):
    from synlynk.db import _generate_todo_md

    conn, todo = todo_fixture
    story_ids = [(f"story-{i}",) for i in range(1000)]
    conn.executemany(
        "INSERT INTO stories (story_id, status) VALUES (?, 'ready')", story_ids
    )
    conn.executemany("INSERT INTO phases VALUES (?, 'live')", story_ids)

    # Cap SQLite VM work so the regression is independent of CI machine speed.
    progress_calls = 0

    def over_budget():
        nonlocal progress_calls
        progress_calls += 1
        return progress_calls > 300

    conn.set_progress_handler(over_budget, 1000)
    _generate_todo_md()

    assert todo.read_text().count("<!-- id:") == 1000


def _seed(conn: sqlite3.Connection, story_id: str, title: str, *, status: str = "ready",
          goal_id: str | None = None, created_at: str = "2026-10-19 00:00:00") -> None:
    conn.execute(
        "INSERT INTO stories (story_id, title, status, goal_id, created_at) VALUES (?, ?, ?, ?, ?)",
        (story_id, title, status, goal_id, created_at),
    )


def test_todo_prioritizes_active_roadmap_then_active_goals_and_collapses_legacy(
    tmp_path, monkeypatch
):
    import synlynk
    from synlynk.db import _generate_todo_md

    db_path = tmp_path / "state.db"
    docs = tmp_path / "project-docs"
    docs.mkdir()
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_TEST_ISOLATED_DB", "1")
    monkeypatch.setenv("SYNLYNK_TEST_PROJECT_DIR", "1")
    monkeypatch.setattr(synlynk, "_is_migrated", lambda: False)
    monkeypatch.setattr(synlynk, "_docs_dir", lambda: str(docs))

    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO roadmap_arcs (version, status) VALUES ('v1.0.0-preview', 'in_progress')")
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion) VALUES (?, ?, ?)",
            ("goal-eacab0dc", "Keep state aligned", "Roadmap reflects current sprint"),
        )
        _seed(conn, "story-sprint", "Sprint work")
        _seed(conn, "story-goal", "Goal work", goal_id="goal-eacab0dc")
        _seed(conn, "story-ordinary", "Ordinary work", status="draft")
        _seed(conn, "story-legacy", "Legacy work", created_at="2000-01-01 00:00:00")
        conn.execute(
            "INSERT INTO roadmap_phases (arc_version, phase_title, status, story_id) VALUES (?, ?, ?, ?)",
            ("v1.0.0-preview", "Current phase", "in_progress", "story-sprint"),
        )
        conn.commit()
    finally:
        conn.close()

    _generate_todo_md()
    content = (docs / "todo.md").read_text()
    assert content.index("Sprint work") < content.index("Goal work") < content.index("Ordinary work")
    assert "Legacy work" not in content
    assert "1 legacy story omitted" in content
