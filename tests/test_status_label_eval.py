import json
import sqlite3
from contextlib import closing

import pytest

from synlynk.db import _migrate_db
from synlynk.label_eval import record_label_eval_run
from synlynk.status import cmd_status


@pytest.mark.parametrize("recorded", [False, True])
@pytest.mark.parametrize("json_output", [False, True])
def test_status_label_eval(tmp_path, monkeypatch, capsys, recorded, json_output):
    monkeypatch.chdir(tmp_path)
    with closing(sqlite3.connect(tmp_path / "state.db")) as conn:
        _migrate_db(conn)
        if recorded:
            for window, date, rate in [
                ("7d", "2026-12-28", 0.125),
                ("28d", "2026-12-29", 0.5),
            ]:
                record_label_eval_run(conn, {
                    "window": window, "generated_at": date, "mismatch_rate": rate,
                })
            conn.executemany(
                """INSERT INTO daemon_jobs
                   (job_id, agent, task, status, enqueued_at, completed_at)
                   VALUES (?, 'worker', 'task', ?, datetime('now', '-10 days'),
                           datetime('now', ?))""",
                [
                    ("old", "pending_verification", "-2 hours"),
                    ("new", "pending_verification", "-1 hour"),
                    ("done", "completed", "-3 hours"),
                ],
            )
        cmd_status(db_conn=conn, json_output=json_output, include_worktree_hint=False)

    output = capsys.readouterr().out
    if json_output:
        label_eval = json.loads(output)["label_eval"]
        if recorded:
            assert label_eval["mismatch_rate"] == 0.125
            assert 7200 <= label_eval["oldest_pending_verification_age_seconds"] <= 7210
        else:
            assert label_eval is None
    elif recorded:
        assert "Label eval:\n  Mismatch rate: 12.5%\n  Oldest pending verification: 2h" in output
    else:
        assert "Label eval: no run recorded" in output


@pytest.mark.parametrize("json_output", [False, True])
def test_status_label_eval_without_eval_finding(tmp_path, monkeypatch, capsys, json_output):
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "state.db"
    with closing(sqlite3.connect(db_path)) as conn:
        _migrate_db(conn)
        conn.execute("DROP TABLE eval_finding")
        conn.commit()

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as conn:
        cmd_status(db_conn=conn, json_output=json_output, include_worktree_hint=False)

    output = capsys.readouterr().out
    if json_output:
        assert json.loads(output)["label_eval"] is None
    else:
        assert "Label eval: no run recorded" in output
