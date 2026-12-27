import json
from pathlib import Path
import subprocess
import sys

from synlynk.planning.stages import REQUIRED_EVIDENCE, STAGES


SCRIPT = Path(__file__).resolve().parents[1] / "bin/synlynk.py"


def test_plan_cli_with_fake_transport(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setenv("SYNLYNK_PLAN_TRANSPORT", "fake")
    tickets = tmp_path / "tickets"
    tickets.mkdir()
    (tickets / "1.json").write_text(json.dumps({
        "body": "# Approved", "userContentEdits": [{"user": {"login": "owner"}, "body": "Option-A"}],
    }))
    monkeypatch.setenv("SYNLYNK_PLAN_FAKE_TICKETS", str(tickets))

    def run(*args, status=0):
        result = subprocess.run([sys.executable, str(SCRIPT), "plan", *args], cwd=tmp_path,
                                capture_output=True, text=True)
        assert result.returncode == status, result.stderr
        return result.stdout + result.stderr

    assert "frame" in run("seal", "p1", "--ticket", "1", status=1)
    evidence = tmp_path / "evidence.json"
    for plan_id in ("p1", "p2"):
        for stage in STAGES[:-1]:
            evidence.write_text(json.dumps(dict.fromkeys(REQUIRED_EVIDENCE[stage], "evidence")))
            run("stage", plan_id, stage, "--evidence", str(evidence))
    run("seal", "p1", "--ticket", "1")
    run("verify", "p1")
    assert "digest" in run("show", "p1")
    run("link", "p1", "p3", "--kind", "overlaps")
    run("reconcile")
    body = tmp_path / "body.md"
    body.write_text("# Approved")
    run("consolidate", "--into", "p2", "--from", "p1", "--body", str(body), "--ticket", "1")
    assert "p2" in run("show", "p1")
    assert "docs_pr" in run("publish", "p2", "--role", "pm")
    with sqlite3.connect(tmp_path / ".synlynk/plan-fake.db") as conn:
        conn.execute("DROP TRIGGER plan_ledger_no_update")
        conn.execute("UPDATE plan_ledger SET payload_json='{}' WHERE plan_id='p1'")
    run("verify", "p1", status=1)
