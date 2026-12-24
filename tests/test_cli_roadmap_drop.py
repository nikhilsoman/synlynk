import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import synlynk

CLI = Path(__file__).resolve().parents[1] / "bin" / "synlynk.py"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(db))
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db))
    conn = synlynk._get_db()
    conn.execute("INSERT INTO goals (goal_id, outcome, criterion, arc_version, placement_status) VALUES ('G', 'outcome', 'criterion', 'v', 'placed')")
    conn.commit()
    conn.close()
    (tmp_path / ".synlynk").mkdir(exist_ok=True)
    (tmp_path / ".synlynk" / "policy.json").write_text(json.dumps({"overrides": {"roadmap_authority": {"can_edit_roadmap": ["pm", "architect"]}}}))
    return db


def run(*args, companion=False):
    env = os.environ.copy()
    env["SYNLYNK_SKIP_RECONCILE"] = "1"
    env["SYNLYNK_COMPANION"] = "1" if companion else "0"
    return subprocess.run([sys.executable, str(CLI), *args], env=env, capture_output=True, text=True)


def test_drop_dry_run_and_required_reason(workspace):
    result = run("roadmap", "drop", "--arc", "v", "--reason", "r", "--dry-run")
    assert result.returncode == 0, result.stderr
    import sqlite3
    with sqlite3.connect(workspace) as conn:
        assert conn.execute("SELECT placement_status FROM goals WHERE goal_id='G'").fetchone()[0] == "placed"
    assert run("roadmap", "drop", "--arc", "v").returncode != 0


@pytest.mark.parametrize("command", [["roadmap", "drop", "--arc", "v", "--reason", "r", "--dry-run"], ["goal", "place", "G", "--post-launch", "--reason", "r"]])
@pytest.mark.parametrize("role", ["pm", "architect", "dev"])
def test_role_gate(workspace, command, role):
    result = run(*command, "--role", role)
    assert (result.returncode == 0) == (role != "dev"), result.stderr


@pytest.mark.parametrize("command", [["roadmap", "drop", "--arc", "v", "--reason", "r"], ["goal", "place", "G", "--post-launch", "--reason", "r"]])
def test_companion_gate(workspace, command):
    result = run(*command, companion=True)
    assert result.returncode != 0
    assert "companion" in result.stderr.lower()
