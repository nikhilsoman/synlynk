import sqlite3
from contextlib import closing

import pytest

from synlynk.cli import main


@pytest.mark.parametrize("to_file", [False, True])
def test_features(tmp_path, monkeypatch, capsys, to_file):
    db = tmp_path / "state.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript("""
            CREATE TABLE goals (goal_id, outcome, status, placement_status,
                arc_version, phase_title, roadmap_priority, deadline);
            CREATE TABLE stories (goal_id, status, gh_issue, archived_at);
            INSERT INTO goals VALUES
                ('g1', 'Ship it', 'done', 'placed', 'v2', 'Core', 1, '2027-01-03'),
                ('g2', 'Explore it', 'active', 'unplaced', NULL, NULL, NULL, NULL),
                ('g3', 'Old goal', 'superseded', 'placed', NULL, NULL, NULL, NULL);
            INSERT INTO stories VALUES ('g1', 'done', 42, NULL),
                ('g1', 'active', 43, NULL), ('g1', 'done', 44, 'archived');
        """)
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db))
    output = tmp_path / "features.md"
    monkeypatch.setattr("synlynk.features.open_pull_requests", lambda: [
        {"number": 90, "title": "Implement #42", "body": "Also #43", "reviewDecision": None},
        {"number": 91, "title": "Other work", "body": "Closes #421", "reviewDecision": None},
    ])
    before = db.read_bytes()
    assert main(["features", "--out", str(output)] if to_file else ["features"]) == 0
    stdout = capsys.readouterr().out
    report = output.read_text() if to_file else stdout
    if to_file:
        assert stdout == ""
    placed, rest = report.split("## Not yet placed")
    assert "## Placed on the roadmap" in placed
    assert "- [x] **Ship it**" in placed
    for value in ("v2", "Core", "priority 1", "2027-01-03", "1 active, 1 done", "#42, #43"):
        assert value in placed
    assert placed.count("PR #90") == 1
    assert "#91" not in placed and "#44" not in report and "Old goal" not in report
    assert "- [ ] **Explore it**" in rest
    assert "## Open pull requests" in rest and "PR #91" in rest
    assert db.read_bytes() == before
