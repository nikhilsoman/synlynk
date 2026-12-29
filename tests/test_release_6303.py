"""TDD for gh:#6303 option A: pre-flight incomplete-goals gate + goal move.

Covers:
1. `request_release_approval` and release collateral prep fail closed with
   goal ids when the arc has incomplete placed goals.
2. Supported `goal move` path re-arcs a phase-less goal with an event log.
"""

from __future__ import annotations

import subprocess

import pytest

import synlynk
from synlynk import db


def _git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


@pytest.fixture
def approval_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "remote", "add", "origin", "https://github.com/example/synlynk.git")
    changelog = "## [v1.2.3]\n\n- Release notes\n"
    (tmp_path / "VERSION").write_text("1.2.3\n")
    (tmp_path / "CHANGELOG.md").write_text(changelog)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "-c", "user.name=Tester", "-c", "user.email=test@example.com",
         "commit", "-qm", "Prepare release (#42)")
    sha = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", sha)
    return tmp_path


def _seed_arc_goal(*, arc="v1.2.3", goal_id="goal-a", status="active",
                   phase_title=None, placement="placed"):
    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
            "phase_title, placement_status) VALUES (?, 'Outcome', 'criterion', ?, ?, ?, ?)",
            (goal_id, status, arc, phase_title, placement),
        )
        conn.commit()
    finally:
        conn.close()


def _no_gh(monkeypatch):
    import synlynk.release_approval_request as req

    monkeypatch.setattr(req, "_role_gh", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("must fail before any GitHub call")))
    monkeypatch.setattr(req, "_ci_status", lambda *a, **k: "success")


def test_request_approval_refuses_incomplete_arc_goals(approval_repo, monkeypatch):
    from synlynk.release_approval_request import request_release_approval

    _seed_arc_goal(goal_id="goal-a", status="active")
    _seed_arc_goal(goal_id="goal-b", status="planned")
    _no_gh(monkeypatch)
    with pytest.raises(RuntimeError, match="goal-a.*goal-b|goal-b.*goal-a"):
        request_release_approval(approval_repo, "1.2.3", "tpm")


def test_request_approval_passes_when_arc_goals_done(approval_repo, monkeypatch):
    import synlynk.release_approval_request as req

    _seed_arc_goal(goal_id="goal-a", status="done")
    calls = []
    monkeypatch.setattr(req, "_role_gh", lambda *a, **k: calls.append(a) or "{}")
    monkeypatch.setattr(req, "_ci_status", lambda *a, **k: "success")
    monkeypatch.setattr(req, "_constituent_pr_count", lambda *a, **k: 0)
    monkeypatch.setattr(
        "synlynk.release_readme.validate_readme_for_release", lambda *a, **k: [])
    monkeypatch.setattr(
        "synlynk.release_authority.validate_release_authority",
        lambda *a, **k: ("1.2.3", []),
    )

    def fake_role_gh(root, role, *args):
        calls.append(args)
        if args[:2] == ("issue", "create"):
            return "https://github.com/example/synlynk/issues/9"
        if len(args) >= 1 and args[0] == "api":
            import json as _json

            if "/status" in args[-1]:
                return _json.dumps({"state": "success"})
            if "/check-runs" in args[-1]:
                return _json.dumps([{"check_runs": []}])
            if "issues?" in args[-1]:
                return _json.dumps([[]])
            if args[-1].endswith("/labels/release-approval"):
                return _json.dumps({"name": "release-approval"})
            return _json.dumps([[]])
        return ""

    monkeypatch.setattr(req, "_role_gh", fake_role_gh)
    url = req.request_release_approval(approval_repo, "1.2.3", "tpm")
    assert url.endswith("/issues/9")


def test_prepare_release_refuses_incomplete_arc_goals(tmp_path, monkeypatch):
    import synlynk.release_publish as rp

    monkeypatch.chdir(tmp_path)
    _seed_arc_goal(arc="v9.9.9", goal_id="goal-x", status="active")
    with pytest.raises(RuntimeError, match="goal-x"):
        rp._prepare_release(str(tmp_path), "9.9.9", "9.9.9", {},
                            dry_run=True, check_docs=False, pr_mode=False)


def test_goal_move_rearcs_phaseless_goal_with_event(tmp_path, monkeypatch):
    import json

    from synlynk.policy import AuthorityResult

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr(db, "_try_sync_arc_by_version", lambda *a, **k: None)
    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
            "placement_status) VALUES ('goal-6b44e21c', 'Ship', 'Done', 'active', 'v0.41.6', 'placed')")
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
            "placement_status) VALUES ('anchor', 'Anchor', 'Done', 'active', 'v0.41.7', 'placed')")
        conn.commit()
    finally:
        conn.close()
    assert db.cmd_goal_move("goal-6b44e21c", "v0.41.7", "deferred to next arc") == 0
    conn = synlynk._get_db()
    try:
        row = conn.execute(
            "SELECT arc_version, placement_status FROM goals WHERE goal_id='goal-6b44e21c'").fetchone()
        assert row == ("v0.41.7", "placed")
        events = conn.execute(
            "SELECT item, kind, detail FROM flow_control_events").fetchall()
    finally:
        conn.close()
    assert len(events) == 1
    assert events[0][0] == "roadmap"
    detail = json.loads(events[0][2])
    assert detail["goal_id"] == "goal-6b44e21c"
    assert detail["to_arc"] == "v0.41.7"


def test_goal_move_refuses_phased_goal(tmp_path, monkeypatch):
    from synlynk.policy import AuthorityResult

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    _seed_arc_goal(goal_id="goal-phased", status="active", phase_title="Phase 1")
    _seed_arc_goal(arc="v0.41.7", goal_id="anchor2", status="active")
    with pytest.raises(ValueError, match="phase"):
        db.cmd_goal_move("goal-phased", "v0.41.7", "try move")
    conn = synlynk._get_db()
    try:
        assert conn.execute(
            "SELECT arc_version FROM goals WHERE goal_id='goal-phased'").fetchone() == ("v1.2.3",)
    finally:
        conn.close()


def test_goal_move_validates_inputs(tmp_path, monkeypatch):
    from synlynk.policy import AuthorityResult

    monkeypatch.chdir(tmp_path)

    def _auth(*a, **kw):
        if kw.get("role", "pm") == "dev":
            return AuthorityResult(allowed=False, reason="not authorized")
        return AuthorityResult(allowed=True, reason="ok")

    monkeypatch.setattr("synlynk.policy.check_authority", _auth)
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    _seed_arc_goal(goal_id="goal-lone", status="active")
    with pytest.raises(ValueError, match="Target arc"):
        db.cmd_goal_move("goal-lone", "v9.9.9-missing", "reason")
    with pytest.raises(ValueError, match="Unknown goal"):
        db.cmd_goal_move("goal-missing", "v1.2.3", "reason")
    with pytest.raises(ValueError, match="reason"):
        db.cmd_goal_move("goal-lone", "v1.2.3", "  ")
    with pytest.raises(RuntimeError, match="not authorized"):
        db.cmd_goal_move("goal-lone", "v1.2.3", "reason", role="dev")


def test_roadmap_reassign_accepts_goal_id(tmp_path, monkeypatch, capsys):
    from synlynk.cli import main
    from synlynk.policy import AuthorityResult

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "synlynk.policy.check_authority", lambda *a, **kw: AuthorityResult(allowed=True, reason="ok"))
    monkeypatch.setattr(db, "_generate_roadmap_md", lambda: None)
    monkeypatch.setattr(db, "_try_sync_arc_by_version", lambda *a, **k: None)
    conn = synlynk._get_db()
    try:
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
            "placement_status) VALUES ('goal-lone', 'Ship', 'Done', 'active', 'v1.2.3', 'placed')")
        conn.execute(
            "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
            "placement_status) VALUES ('anchor3', 'Anchor', 'Done', 'active', 'v1.2.4', 'placed')")
        conn.commit()
    finally:
        conn.close()
    assert main(["roadmap", "reassign", "--goal-id", "goal-lone",
                 "--target-arc", "v1.2.4", "--reason", "deferred"]) == 0
    conn = synlynk._get_db()
    try:
        assert conn.execute(
            "SELECT arc_version FROM goals WHERE goal_id='goal-lone'").fetchone() == ("v1.2.4",)
    finally:
        conn.close()
    assert "goal-lone" in capsys.readouterr().out


def test_preflight_and_closeout_share_incomplete_goals_predicate(tmp_path, monkeypatch):
    """Both gates must consult one shared incomplete-goals predicate (gh:#6303 review)."""
    import synlynk.release_publish as rp

    monkeypatch.chdir(tmp_path)
    _seed_arc_goal(arc="v2.0.0", goal_id="goal-done", status="done")
    monkeypatch.setattr(rp, "_incomplete_arc_goal_ids", lambda conn, arc: ["goal-shared"])
    with pytest.raises(RuntimeError, match="goal-shared"):
        rp._assert_no_incomplete_arc_goals("2.0.0")
    with pytest.raises(RuntimeError, match="goal-shared"):
        rp._validate_release_closeout("2.0.0")


def test_incomplete_goals_lookup_error_refuses_release(tmp_path, monkeypatch):
    """A lookup that errors must refuse the release, never pass (fail closed)."""
    import sqlite3

    import synlynk.release_publish as rp

    monkeypatch.chdir(tmp_path)
    _seed_arc_goal(arc="v2.0.1", goal_id="goal-done", status="done")

    class _FailingConn:
        def execute(self, *args, **kwargs):
            raise sqlite3.OperationalError("boom")

        def close(self):
            pass

    monkeypatch.setattr(rp, "_get_db", lambda: _FailingConn())
    with pytest.raises(RuntimeError, match="refused"):
        rp._assert_no_incomplete_arc_goals("2.0.1")
    with pytest.raises(RuntimeError, match="refused"):
        rp._validate_release_closeout("2.0.1")


def test_closeout_refusal_lists_goal_ids(tmp_path, monkeypatch):
    """Publish closeout refusal must list the blocking goal ids."""
    import synlynk.release_publish as rp

    monkeypatch.chdir(tmp_path)
    _seed_arc_goal(arc="v3.0.0", goal_id="goal-a", status="active")
    _seed_arc_goal(arc="v3.0.0", goal_id="goal-b", status="planned")
    with pytest.raises(RuntimeError, match="goal-a.*goal-b|goal-b.*goal-a"):
        rp._validate_release_closeout("3.0.0")
