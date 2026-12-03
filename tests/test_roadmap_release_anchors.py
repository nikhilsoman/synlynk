"""Regression coverage for supported roadmap release-anchor workflows (gh:#5691)."""


def test_generate_roadmap_md_displays_arc_identity_and_release_anchor(
    project_dir, monkeypatch
):
    from synlynk import _get_db
    from synlynk.db import _generate_roadmap_md

    rendered = {}
    monkeypatch.setattr(
        "synlynk.db._write_generated_project_doc",
        lambda filename, content: rendered.update(filename=filename, content=content),
    )
    conn = _get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, arc_uid, "
        "arc_release_anchor, placement_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "goal-release",
            "Release framework",
            "Ship the framework",
            "active",
            "arc-7",
            "arc-uid-release",
            "0.41.0",
            "placed",
        ),
    )
    conn.commit()
    conn.close()

    _generate_roadmap_md()

    assert rendered["filename"] == "roadmap.md"
    assert (
        "## arc-7 — Release framework [in_progress] "
        "(release: 0.41.0; uid: arc-uid-release)"
    ) in rendered["content"]


def test_cmd_roadmap_add_sets_release_anchor_and_preserves_goal_link(project_dir):
    from synlynk import _get_db
    from synlynk.db import cmd_roadmap_add

    conn = _get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status) VALUES (?, ?, ?, ?)",
        ("goal-release", "Release framework", "Ship it", "active"),
    )
    conn.commit()
    conn.close()

    cmd_roadmap_add(
        version="arc-7",
        title="Release framework",
        release_anchor="0.41.0",
        goal_id="goal-release",
        role="pm",
    )

    conn = _get_db()
    row = conn.execute(
        "SELECT goal_id, version, release_anchor FROM roadmap_arcs WHERE version=?",
        ("arc-7",),
    ).fetchone()
    conn.close()
    assert row == ("goal-release", "arc-7", "0.41.0")


def test_anchor_update_preserves_individual_goal_statuses(project_dir, monkeypatch):
    from synlynk import _get_db
    from synlynk.db import cmd_roadmap_update

    monkeypatch.setattr("synlynk.db._try_sync_arc_by_version", lambda *args: None)
    conn = _get_db()
    conn.executemany(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
        "arc_release_anchor, placement_status) VALUES (?, ?, 'criterion', ?, 'arc-7', 'v1', 'placed')",
        [("goal-a", "Active", "active"), ("goal-b", "Planned", "planned")],
    )
    conn.commit()
    conn.close()
    cmd_roadmap_update(arc="arc-7", release_anchor="v2")
    conn = _get_db()
    rows = conn.execute(
        "SELECT goal_id, status, arc_release_anchor FROM goals WHERE arc_version='arc-7' ORDER BY goal_id"
    ).fetchall()
    conn.close()
    assert rows == [("goal-a", "active", "v2"), ("goal-b", "planned", "v2")]
