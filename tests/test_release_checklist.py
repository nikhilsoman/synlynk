def test_release_checklist_marks_roadmap_arc_shipped(tmp_path, monkeypatch):
    import synlynk.release_publish as synlynk_init

    sync_calls = []
    monkeypatch.setattr(
        synlynk_init,
        "_try_sync_arc_by_version",
        lambda version: sync_calls.append(version),
    )

    import sqlite3

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE roadmap_arcs (id INTEGER PRIMARY KEY, version TEXT UNIQUE, title TEXT, "
        "status TEXT, target_date TEXT, notes TEXT)"
    )
    conn.execute(
        "CREATE TABLE goals (goal_id TEXT, arc_version TEXT, placement_status TEXT, status TEXT)"
    )
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES (1, 'v1.0.0', 'First', 'planned', NULL, NULL)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(synlynk_init, "_get_db", lambda: sqlite3.connect(db_path))

    synlynk_init._mark_roadmap_arc_shipped("v1.0.0")

    conn = sqlite3.connect(db_path)
    status = conn.execute(
        "SELECT status FROM roadmap_arcs WHERE version='v1.0.0'"
    ).fetchone()[0]
    conn.close()
    assert status == "shipped"
    assert sync_calls == ["v1.0.0"]


def test_release_checklist_resolves_relabelled_arc_by_release_anchor(tmp_path, monkeypatch):
    import sqlite3
    import synlynk.release_publish as synlynk_init

    sync_calls = []
    monkeypatch.setattr(
        synlynk_init,
        "_try_sync_arc_by_version",
        lambda version: sync_calls.append(version),
    )
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE roadmap_arcs (version TEXT, release_anchor TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE goals (goal_id TEXT, arc_version TEXT, placement_status TEXT, status TEXT)"
    )
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES ('arc-7', 'v1.2.4', 'in_progress')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(synlynk_init, "_get_db", lambda: sqlite3.connect(db_path))

    synlynk_init._mark_roadmap_arc_shipped("1.2.4")

    conn = sqlite3.connect(db_path)
    assert conn.execute(
        "SELECT status FROM roadmap_arcs WHERE version='arc-7'"
    ).fetchone() == ("shipped",)
    conn.close()
    assert sync_calls == ["arc-7"]


def test_closeout_does_not_mark_incomplete_goals_shipped(project_dir, monkeypatch):
    import pytest
    import synlynk.release_publish as synlynk
    monkeypatch.setattr(synlynk, "_try_sync_arc_by_version", lambda *args: None)
    conn = synlynk._get_db()
    conn.executemany(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
        "arc_release_anchor, placement_status) VALUES (?, ?, 'criterion', ?, 'arc-7', 'v1.2.4', 'placed')",
        [("goal-a", "Active", "active"), ("goal-b", "Planned", "planned")],
    )
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="incomplete"):
        synlynk._mark_roadmap_arc_shipped("1.2.4")
    conn = synlynk._get_db()
    rows = conn.execute("SELECT status FROM goals WHERE arc_version='arc-7' ORDER BY goal_id").fetchall()
    conn.close()
    assert rows == [("active",), ("planned",)]


def test_closeout_syncs_eligible_view_arc_after_closing_database(project_dir, monkeypatch):
    import sqlite3
    import pytest
    import synlynk.release_publish as synlynk

    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
        "arc_release_anchor, placement_status) "
        "VALUES ('goal-a', 'Done', 'criterion', 'shipped', 'arc-7', 'v1.2.4', 'placed')"
    )
    conn.commit()
    assert conn.execute("SELECT type FROM sqlite_master WHERE name='roadmap_arcs'").fetchone() == ("view",)
    monkeypatch.setattr(synlynk, "_get_db", lambda: conn)
    synced = []

    def sync(arc_version):
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            conn.execute("SELECT 1")
        synced.append(arc_version)

    monkeypatch.setattr(synlynk, "_try_sync_arc_by_version", sync)
    assert synlynk._mark_roadmap_arc_shipped("1.2.4")
    assert synced == ["arc-7"]


def test_release_dry_run_does_not_mark_roadmap_arc_shipped(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    import synlynk.release_publish as synlynk_init
    import synlynk.release_marketing as release_marketing
    import synlynk.release_readme as release_readme

    mark_calls = []
    sync_calls = []
    monkeypatch.setattr(
        synlynk_init, "_mark_roadmap_arc_shipped", lambda version: mark_calls.append(version)
    )
    monkeypatch.setattr(
        synlynk_init, "_try_sync_arc_by_version", lambda version: sync_calls.append(version)
    )
    monkeypatch.setattr(release_readme, "validate_readme_for_release", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        release_marketing,
        "execute_release_ceremony",
        lambda **kwargs: SimpleNamespace(
            ok=True, errors=[], website_updated=False, docs_updated=[]
        ),
    )
    monkeypatch.setattr(synlynk_init.subprocess, "check_output", lambda *args, **kwargs: b"")
    (tmp_path / "VERSION").write_text("1.0.0\n")
    monkeypatch.chdir(tmp_path)

    synlynk_init.cmd_release(dry_run=True, role="pm")

    assert mark_calls == []
    assert sync_calls == []
    assert "[ ] Roadmap row would be marked shipped and Milestone closed — 1.0.1" in capsys.readouterr().out


def test_release_closeout_matches_arc_by_release_anchor(tmp_path, monkeypatch):
    import sqlite3
    import synlynk.release_publish as synlynk_init

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE roadmap_arcs (version TEXT, release_anchor TEXT, status TEXT)"
    )
    conn.execute(
        "CREATE TABLE goals (goal_id TEXT, arc_version TEXT, placement_status TEXT, status TEXT)"
    )
    conn.execute(
        "INSERT INTO roadmap_arcs VALUES ('arc-7', '1.0.0', 'in_progress')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(synlynk_init, "_get_db", lambda: sqlite3.connect(db_path))
    monkeypatch.setattr(synlynk_init, "_try_sync_arc_by_version", lambda version: None)

    synlynk_init._mark_roadmap_arc_shipped("1.0.0")

    conn = sqlite3.connect(db_path)
    status = conn.execute(
        "SELECT status FROM roadmap_arcs WHERE version='arc-7'"
    ).fetchone()[0]
    conn.close()
    assert status == "shipped"
