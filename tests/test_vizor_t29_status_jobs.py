import io
import sqlite3
import time
from contextlib import nullcontext

import pytest

from synlynk.hud import CYCLES
from synlynk.viz import data
from synlynk.viz.server import VizorHandler


@pytest.fixture
def sources(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE lane_registry (node_id, identity_id, access_route, harness,
            cost_cap, cost_window, last_heartbeat);
        CREATE TABLE sessions (session_id, node_id, identity_id, status, role, weekly_spend);
        CREATE TABLE daemon_jobs (job_id, agent, harness, role, status, session_id,
            task_type, purpose, story_id, enqueued_at, completed_at, exit_code,
            handoff_count, task, worktree_path, log_path, dispatch_context);
        INSERT INTO sessions VALUES ('sess-1', 'lane-1', 'synthetic', 'open', 'dev', 2.5);
    """)
    db.execute("INSERT INTO lane_registry VALUES (?, ?, ?, ?, ?, ?, ?)",
               ("lane-1", "synthetic", "manual-pull", "codex", 10, "weekly", time.time() - 60))
    for i in range(25):
        db.execute("INSERT INTO daemon_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            f"job-{i:02}", "builder", "codex", "dev", "running", "sess-1",
            "test", "implementation", "story-1", f"2027-01-02T00:{i:02}:00Z",
            None, None, 0, "synthetic private task", "/home/sample/work", "/tmp/sample.log",
            "example.invalid",
        ))
    monkeypatch.setattr(data, "_pilot_db", lambda workspace: nullcontext(db), raising=False)
    monkeypatch.setattr(data, "_load_ecosystem", lambda workspace: {
        "fleet": {"attached": 1, "total": 2, "dispatch_mode": "daily-grind"},
        "agents": {"codex": {}, "local": {}},
        "cycle_capability": {"codex": {"goal": "full", "open": "partial", "legacy": "full"}},
        "sentinels_active": 2,
        "worktrees": {"local": 3, "stale_hint": 1},
        "gh_host_auth_audit": ["example.invalid", "synthetic-secret"],
    }, raising=False)
    yield db
    db.close()


def test_fleet(sources):
    view = data.status_view()
    assert view.summary == (1, 2, "daily-grind", 2, 3, 1)
    assert len(view.harnesses) == 2
    assert view.harnesses[0][-len(CYCLES):] == ("full", "partial", *("none",) * 5)
    lane, session, state, route, harness, role, age, spend, cap = view.sessions[0]
    assert (lane, session, state, route, harness, role) == (
        "lane-1", "sess-1", "open", "manual-pull", "codex", "dev",
    )
    assert 59 <= age <= 65
    assert (spend, cap) == (2.5, 10)


def test_jobs(sources):
    rows = data.jobs_view("lane-1", "codex", "builder", "running").rows
    assert [row[0] for row in rows] == [f"job-{i:02}" for i in range(24, 4, -1)]
    for field in ("lane", "harness", "agent", "status"):
        assert not data.jobs_view(**{field: "unknown"}).rows
    assert len(data.jobs_view(limit=1).rows) == 1
    assert not data.jobs_view(agent="' OR 1=1 --").rows
    sources.execute("DROP TABLE lane_registry")
    assert data.jobs_view(lane="central-direct", limit=1).rows[0][2] == "central-direct"


def page(path):
    handler = VizorHandler.__new__(VizorHandler)
    handler.path = path
    handler.headers = {}
    handler.wfile = io.BytesIO()
    handler.send_response = lambda status: None
    handler.send_header = lambda *args: None
    handler.end_headers = lambda: None
    handler.do_GET()
    return handler.wfile.getvalue().decode()


def test_boundary_and_empty_states(sources, monkeypatch):
    status = page("/status.html")
    jobs = page("/jobs.html?lane=lane-1")
    assert all(cycle.title() in status for cycle in CYCLES)
    assert "job-24" in jobs
    for forbidden in ("worktree_path", "log_path", "dispatch_context", "gh_host_auth_audit",
                      "synthetic private task", "example.invalid", "synthetic-secret",
                      "/home/sample", "/tmp/sample.log", "legacy"):
        assert forbidden not in status + jobs
    monkeypatch.setattr(data, "_load_ecosystem", lambda workspace: {})
    sources.execute("DROP TABLE lane_registry")
    sources.execute("DELETE FROM daemon_jobs")
    assert "synlynk status --json" in page("/status.html")
    assert "lane_registry" in page("/status.html")
    assert "synlynk dispatch" in page("/jobs.html")
