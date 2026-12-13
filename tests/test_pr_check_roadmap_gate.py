from __future__ import annotations

import json

import pytest


@pytest.mark.parametrize("own_unplaced", [False, True])
def test_no_id_decision_scopes_drift_to_its_topic(tmp_path, monkeypatch, own_unplaced):
    import synlynk
    from synlynk.pr_check import check_pr_roadmap_gate

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    path = tmp_path / "project-docs/decisions/2026-12-12-own-topic.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"topic": "Own topic"}))
    conn = synlynk._get_db()
    try:
        for suffix, topic, placement in [("own", "Own topic", "unplaced" if own_unplaced else "placed"),
                                         ("other", "Other topic", "unplaced")]:
            conn.execute("INSERT INTO goals (goal_id, outcome, criterion, placement_status) VALUES (?, 'outcome', 'criterion', ?)", (f"goal-{suffix}", placement))
            conn.execute("INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) VALUES (?, ?, '2026-12-12', 'pm', 'approved', '', '', '', ?)", (f"dec-{suffix}", topic, f"goal-{suffix}"))
        result = check_pr_roadmap_gate(conn, repo_root=str(tmp_path), changed_files=[str(path.relative_to(tmp_path))])
    finally:
        conn.close()
    assert result["passed"] is not own_unplaced
    assert {f["decision_id"] for f in result["findings"]} == ({"dec-own"} if own_unplaced else set())


def test_no_id_unresolved_decision_fails_closed(tmp_path, monkeypatch):
    import synlynk
    from synlynk.pr_check import check_pr_roadmap_gate

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    path = tmp_path / "project-docs/decisions/unknown.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Unknown decision\n")
    conn = synlynk._get_db()
    try:
        result = check_pr_roadmap_gate(conn, repo_root=str(tmp_path), changed_files=[str(path.relative_to(tmp_path))])
    finally:
        conn.close()
    assert result["passed"] is False
    assert "unknown.md" in result["message"]


def test_no_id_filename_resolves_and_another_unresolved_file_blocks(tmp_path, monkeypatch):
    import synlynk
    from synlynk.pr_check import check_pr_roadmap_gate

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    directory = tmp_path / "project-docs/decisions"
    directory.mkdir(parents=True)
    (directory / "2026-12-12-own-topic.md").write_text("# Decision\n")
    (directory / "unknown.md").write_text("# Decision\n")
    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text) VALUES ('dec-own', 'Own topic', '2026-12-12', 'pm', 'approved', '', '', '')")
        path = "project-docs/decisions/2026-12-12-own-topic.md"
        assert check_pr_roadmap_gate(conn, str(tmp_path), changed_files=[path])["passed"] is True
        result = check_pr_roadmap_gate(conn, str(tmp_path), changed_files=[path, "project-docs/decisions/unknown.md"])
    finally:
        conn.close()
    assert result["passed"] is False
    assert "unknown.md" in result["message"]


def test_cited_id_scopes_out_unrelated_drift(tmp_path, monkeypatch):
    import synlynk
    from synlynk.pr_check import check_pr_roadmap_gate

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    conn = synlynk._get_db()
    try:
        conn.execute("INSERT INTO goals (goal_id, outcome, criterion, placement_status) VALUES ('goal-other', 'outcome', 'criterion', 'unplaced')")
        conn.execute("INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) VALUES ('dec-other', 'Other', '2026-12-12', 'pm', 'approved', '', '', '', 'goal-other')")
        result = check_pr_roadmap_gate(conn, str(tmp_path), changed_files=["project-docs/decisions/dec-own.md"])
    finally:
        conn.close()
    assert result["passed"] is True
    assert result["findings"] == []


def test_roadmap_gate_not_triggered_when_no_decisions_changed(tmp_path, monkeypatch):
    import synlynk

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    from synlynk.pr_check import check_pr_roadmap_gate

    conn = synlynk._get_db()
    try:
        result = check_pr_roadmap_gate(
            conn,
            changed_files=["synlynk/db.py", "README.md"],
        )
    finally:
        conn.close()

    assert result["passed"] is True
    assert result["triggered"] is False
    assert "decision records" in result["message"].lower()


def test_roadmap_gate_triggered_and_fails_on_drift(tmp_path, monkeypatch):
    import synlynk

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    from synlynk.pr_check import check_pr_roadmap_gate

    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, placement_status) "
            "VALUES ('goal-gate-1', 'ship W', 'W ships', 'unplaced')"
        )
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
            "VALUES ('dec-gate-1', 'topic', '2026-11-13', 'pm', 'approved', 'in', 'syn', 'text', 'goal-gate-1')"
        )
        conn.commit()

        result = check_pr_roadmap_gate(
            conn,
            changed_files=["project-docs/decisions/dec-gate-1.md"],
        )
    finally:
        conn.close()

    assert result["triggered"] is True
    assert result["passed"] is False
    assert "dec-gate-1" in result["message"]
    assert len(result["findings"]) == 1


def test_roadmap_gate_triggers_for_json_decision_records(tmp_path, monkeypatch):
    import synlynk

    db_path = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db_path))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))

    from synlynk.pr_check import check_pr_roadmap_gate

    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, placement_status) "
            "VALUES ('goal-json-1', 'ship JSON', 'JSON ships', 'unplaced')"
        )
        conn.execute(
            "INSERT INTO decisions (decision_id, topic, date, panel, status, inputs, synthesis, decision_text, goal_id) "
            "VALUES ('dec-json-1', 'topic', '2026-11-13', 'pm', 'approved', 'in', 'syn', 'text', 'goal-json-1')"
        )
        conn.commit()

        result = check_pr_roadmap_gate(
            conn,
            changed_files=["project-docs/decisions/dec-json-1.json"],
        )
    finally:
        conn.close()

    assert result["triggered"] is True
    assert result["passed"] is False
    assert "dec-json-1" in result["message"]
