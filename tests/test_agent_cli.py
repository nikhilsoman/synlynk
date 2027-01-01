import json
import sqlite3
import subprocess
import re
import os
import stat
import copy
import time
from pathlib import Path

import pytest

from synlynk.agent_cli import SEED_CHARTERS


def _governs_gate_db():
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE goals (goal_id TEXT PRIMARY KEY, phase_id INTEGER, placement_status TEXT);
        CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT);
        CREATE TABLE goal_contributions (story_id TEXT, goal_id TEXT, link_status TEXT);
        CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, story_id TEXT, gh_write_target TEXT);
        CREATE TABLE cost_entries (job_id TEXT, story_id TEXT);
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, pr_number INTEGER);
        CREATE TABLE roadmap_phases (id INTEGER PRIMARY KEY);
        """
    )
    return db


def test_governs_dispatch_preflight_passes_for_linked_story_goal():
    from synlynk.dispatch import _preflight_dispatch

    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', NULL, 'unplaced')")
    db.execute("INSERT INTO roadmap_phases VALUES (1)")
    db.execute("UPDATE goals SET phase_id=1, placement_status='placed' WHERE goal_id='goal-1'")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    assert result["passed"] is True


def _write_governs_mode(tmp_path, mode):
    policy_dir = tmp_path / ".synlynk"
    policy_dir.mkdir(parents=True)
    (policy_dir / "policy.json").write_text(json.dumps({
        "overrides": {
            "governs_authority": {
                "require_linked_goal": True,
                "require_linked_goal_mode": mode,
            }
        }
    }))


def test_governs_dispatch_preflight_observe_does_not_block_unplaced_phase(tmp_path, monkeypatch, capsys):
    """gh:#5020 — observe mode records the missing phase without blocking dispatch."""
    from synlynk.dispatch import _preflight_dispatch

    _write_governs_mode(tmp_path, "observe")
    monkeypatch.chdir(tmp_path)
    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', NULL, 'unplaced')")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    output = capsys.readouterr().out
    assert result["passed"] is True
    assert "OBSERVE MODE — not blocking" in output
    assert "goal has no placed roadmap phase" in output


def test_governs_dispatch_preflight_enforce_linked_goal_does_not_block_unplaced_phase_by_default(tmp_path, monkeypatch, capsys):
    """gh:#5647/§6 — require_linked_goal_mode=enforce no longer implies placement blocking."""
    from synlynk.dispatch import _preflight_dispatch

    _write_governs_mode(tmp_path, "enforce")
    monkeypatch.chdir(tmp_path)
    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', NULL, 'unplaced')")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    output = capsys.readouterr().out
    assert result["passed"] is True
    assert "OBSERVE MODE — not blocking" in output
    assert "goal has no placed roadmap phase" in output


def _write_placement_mode(tmp_path, mode):
    policy_path = tmp_path / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(policy_path.read_text()) if policy_path.exists() else {"overrides": {}}
    data["overrides"].setdefault("governs_authority", {})["require_roadmap_placement_mode"] = mode
    policy_path.write_text(json.dumps(data))


def test_governs_dispatch_preflight_placement_enforce_blocks_unplaced_phase(tmp_path, monkeypatch):
    """gh:#5647/§6 — require_roadmap_placement_mode=enforce blocks explicitly, independent of require_linked_goal_mode."""
    from synlynk.dispatch import _preflight_dispatch

    _write_governs_mode(tmp_path, "enforce")
    _write_placement_mode(tmp_path, "enforce")
    monkeypatch.chdir(tmp_path)
    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', NULL, 'unplaced')")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    assert result["passed"] is False
    assert result["sentinel"] == "GOVERNS_PHASE_MISSING"


def test_governs_dispatch_preflight_observe_still_blocks_a_missing_goal(tmp_path, monkeypatch):
    from synlynk.dispatch import _preflight_dispatch

    _write_governs_mode(tmp_path, "observe")
    monkeypatch.chdir(tmp_path)
    db = _governs_gate_db()
    db.execute("INSERT INTO stories VALUES ('story-1', NULL)")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    assert result["passed"] is False
    assert result["sentinel"] == "GOVERNS_LINKAGE_MISSING"


def test_governs_dispatch_preflight_hard_fails_without_story_goal():
    from synlynk.dispatch import _preflight_dispatch

    db = _governs_gate_db()
    db.execute("INSERT INTO stories VALUES ('story-1', NULL)")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    assert result["passed"] is False
    assert result["sentinel"] == "GOVERNS_LINKAGE_MISSING"


def test_governs_dispatch_preflight_hard_fails_without_story_id():
    from synlynk.dispatch import _preflight_dispatch

    db = _governs_gate_db()
    result = _preflight_dispatch("unknown", [], db_conn=db)
    assert result["passed"] is False
    assert result["sentinel"] == "GOVERNS_LINKAGE_MISSING"


def test_governs_dispatch_preflight_hard_fails_without_db_evidence():
    from synlynk.dispatch import _preflight_dispatch

    result = _preflight_dispatch("unknown", [], story_id="story-1")
    assert result["passed"] is False
    assert result["sentinel"] == "GOVERNS_LINKAGE_MISSING"


def test_governs_pr_check_linkage_passes_for_all_dispatched_jobs():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', 1, 'placed')")
    db.execute("INSERT INTO roadmap_phases VALUES (1)")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.execute("INSERT INTO capability_ratings VALUES (1, 'story-1', 1990)")
    db.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'story-1', 'pr:1990')")
    db.execute("INSERT INTO cost_entries VALUES ('job-1', 'story-1')")
    db.commit()
    assert pr_governs_linkage_violations(db, 1990) == []


def test_governs_pr_check_hard_fails_for_unlinked_dispatched_job():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = _governs_gate_db()
    db.execute("INSERT INTO stories VALUES ('story-1', NULL)")
    db.execute("INSERT INTO capability_ratings VALUES (1, 'story-1', 1990)")
    db.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'story-1', 'pr:1990')")
    db.execute("INSERT INTO cost_entries VALUES ('job-1', 'story-1')")
    db.commit()
    violations = pr_governs_linkage_violations(db, 1990)
    assert {item["job_id"] for item in violations} == {"job-1"}


def test_governs_pr_check_ignores_unrelated_null_target_cost_job():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT, gh_issue TEXT);
        CREATE TABLE daemon_jobs (
            job_id TEXT PRIMARY KEY, story_id TEXT, task TEXT, gh_write_target TEXT
        );
        CREATE TABLE cost_entries (job_id TEXT, story_id TEXT);
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, pr_number INTEGER);
        """
    )
    db.execute("INSERT INTO stories VALUES ('story-historical', NULL, NULL)")
    db.execute(
        "INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
        ("job-historical", "story-historical", "historical maintenance", None),
    )
    db.execute("INSERT INTO cost_entries VALUES ('job-historical', 'story-historical')")
    db.commit()

    assert pr_governs_linkage_violations(db, 1990) == []


def test_governs_pr_check_flags_untagged_job_sharing_pr_story():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT, gh_issue TEXT);
        CREATE TABLE daemon_jobs (
            job_id TEXT PRIMARY KEY, story_id TEXT, task TEXT, gh_write_target TEXT
        );
        CREATE TABLE cost_entries (job_id TEXT, story_id TEXT);
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, pr_number INTEGER);
        """
    )
    db.execute("INSERT INTO stories VALUES ('story-pr-1990', NULL, NULL)")
    db.execute("INSERT INTO capability_ratings VALUES (1, 'story-pr-1990', 1990)")
    db.execute(
        "INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
        ("job-untagged", "story-pr-1990", "implement linked story", None),
    )
    db.execute("INSERT INTO cost_entries VALUES ('job-untagged', 'story-pr-1990')")
    db.commit()

    violations = pr_governs_linkage_violations(db, 1990)
    assert {item["job_id"] for item in violations} == {"job-untagged"}


def test_governs_pr_check_flags_original_gap_two_untagged_job_for_pr_2029():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT);
        CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, story_id TEXT, task TEXT, gh_write_target TEXT);
        CREATE TABLE cost_entries (job_id TEXT, story_id TEXT);
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, pr_number INTEGER);
        """
    )
    db.execute("INSERT INTO stories VALUES ('story-unlinked-2029', NULL)")
    db.execute("INSERT INTO capability_ratings VALUES (1, 'story-unlinked-2029', 2029)")
    db.execute(
        "INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
        ("job-untagged-2029", "story-unlinked-2029", "implement the requested change", None),
    )
    db.execute("INSERT INTO cost_entries VALUES (?, ?)", ("job-untagged-2029", "story-unlinked-2029"))
    db.commit()

    violations = pr_governs_linkage_violations(db, 2029)
    assert {item["job_id"] for item in violations} == {"job-untagged-2029"}


def test_governs_pr_check_flags_job_referencing_linked_issue():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT, gh_issue TEXT);
        CREATE TABLE daemon_jobs (
            job_id TEXT PRIMARY KEY, story_id TEXT, task TEXT, gh_write_target TEXT
        );
        CREATE TABLE cost_entries (job_id TEXT, story_id TEXT);
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, pr_number INTEGER);
        """
    )
    db.execute("INSERT INTO stories VALUES ('story-issue-1990', NULL, '1990')")
    db.execute("INSERT INTO capability_ratings VALUES (1, 'story-issue-1990', 2029)")
    db.execute(
        "INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
        ("job-issue", "story-issue-1990", "implement issue #1990", None),
    )
    db.execute("INSERT INTO cost_entries VALUES ('job-issue', 'story-issue-1990')")
    db.commit()

    violations = pr_governs_linkage_violations(db, 2029)
    assert {item["job_id"] for item in violations} == {"job-issue"}


def test_governs_pr_check_walks_attributable_jobs_and_ignores_other_prs():
    from synlynk.governs_gate import pr_governs_linkage_violations

    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE stories (story_id TEXT PRIMARY KEY, goal_id TEXT);
        CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, story_id TEXT, task TEXT, gh_write_target TEXT);
        CREATE TABLE cost_entries (job_id TEXT, story_id TEXT);
        CREATE VIEW IF NOT EXISTS cost_entries_effective AS SELECT * FROM cost_entries;
        CREATE TABLE capability_ratings (id INTEGER PRIMARY KEY, story_id TEXT, pr_number INTEGER);
        """
    )
    db.execute("INSERT INTO stories VALUES ('story-unlinked', NULL)")
    db.execute("INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
               ("job-target", "story-unlinked", "implement feature", "issue:1990"))
    db.execute("INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
               ("job-pr", "story-unlinked", "implement PR #1990", "issue:1990"))
    db.execute("INSERT INTO daemon_jobs VALUES (?, ?, ?, ?)",
               ("job-other", "story-unlinked", "implement PR #1991", "issue:1991"))
    db.executemany("INSERT INTO cost_entries VALUES (?, ?)", [
        ("job-pr", "story-unlinked"), ("job-other", "story-unlinked"),
    ])
    db.commit()

    violations = pr_governs_linkage_violations(db, 1990)
    assert {item["job_id"] for item in violations} == {"job-pr"}


def _seed_cross_harness_review_case(project_dir, monkeypatch, *, review_harness, review_model):
    import json
    import synlynk
    from synlynk.db import _cross_harness_review_verdict
    from types import SimpleNamespace
    monkeypatch.setattr("synlynk.db.subprocess.run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps({"reviews": [{"author": {"login": "qa-app[bot]"}, "submittedAt": "2026-10-04T00:01:00Z"}]})
    ))

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-impl", "codex", "codex", "implement issue #1991", "done", "2026-10-04T00:00:00", "gpt-5.3-codex", "implementation"),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-review", review_harness, review_harness, "review PR #1991", "done", "2026-10-04T00:00:01", review_model, "review", "pr:1991", "review_posted", "qa-app[bot]", "2026-10-04T00:00:01Z"),
    )
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?, ?)", ("story-1991", "cross-harness review"))
    for job_id, harness, model, story_id in (
        ("job-impl", "codex", "gpt-5.3-codex", "story-1991"),
        ("job-review", review_harness, review_model, None),
    ):
        conn.execute(
            "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("2026-10-04", harness, harness, model, story_id, "test", job_id),
        )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, quality, pr_number) "
        "VALUES (?, ?, ?, ?, ?)",
        ("story-1991", "codex", "gpt-5.3-codex", 1.0, 1991),
    )
    conn.commit()
    ok, message = _cross_harness_review_verdict(conn, 1991)
    conn.close()
    return ok, message


def test_pr_check_cross_harness_review_rejects_same_harness_and_model(project_dir, monkeypatch):
    ok, message = _seed_cross_harness_review_case(
        project_dir, monkeypatch, review_harness="codex", review_model="gpt-5.3-codex"
    )
    assert not ok
    assert "same harness+model" in message


def test_pr_check_cross_harness_review_accepts_different_harness(project_dir, monkeypatch):
    ok, _ = _seed_cross_harness_review_case(
        project_dir, monkeypatch, review_harness="claude", review_model="gpt-5.3-codex"
    )
    assert ok


def test_pr_check_cross_harness_review_accepts_different_model(project_dir, monkeypatch):
    ok, _ = _seed_cross_harness_review_case(
        project_dir, monkeypatch, review_harness="codex", review_model="gpt-5.2-codex"
    )
    assert not ok


def test_review_job_timestamp_treats_legacy_start_as_local(project_dir, monkeypatch):
    import json
    from datetime import timezone, timedelta
    from types import SimpleNamespace
    import synlynk
    import synlynk.db as db
    import synlynk.gh_verify as gh_verify

    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(gh_verify, "_naive_local_tz", lambda: timezone(timedelta(hours=5, minutes=30)))
    monkeypatch.setattr(db.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0,
        # GitHub APIs may expose the same App login with or without the bot suffix.
        stdout=json.dumps({"reviews": [{"author": {"login": "qa-app"}, "submittedAt": "2026-10-07T06:01:00Z"}]}),
    ))
    conn = synlynk._get_db()
    conn.execute(
        """INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at,
             purpose, gh_write_target, gh_write_expect, gh_write_author, started_at, completed_at)
           VALUES ('job-review-old', 'agy', 'review', 'failed', '2026-10-07',
             'review', 'pr:2115', 'review_posted', 'qa-app[bot]',
             '2026-10-07T11:00:00', '2026-10-07T11:30:59')"""
    )
    conn.execute(
        """INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at,
             purpose, gh_write_target, gh_write_expect, gh_write_author, started_at, completed_at)
           VALUES ('job-review-time', 'agy', 'review', 'done', '2026-10-07',
             'review', 'pr:2115', 'review_posted', 'qa-app[bot]',
             '2026-10-07T11:30:00', '2026-10-07T11:32:00')"""
    )
    conn.commit()
    assert db._review_job_for_pr(conn, 2115) == ("job-review-time", "qa-app[bot]")
    conn.close()


def test_pr_check_recovers_implementer_from_linked_issue_without_rating(project_dir, monkeypatch):
    import json
    import synlynk
    import synlynk.db as db
    from types import SimpleNamespace
    monkeypatch.setattr(db.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps({"reviews": [{"author": {"login": "qa-app[bot]"}, "submittedAt": "2026-10-04T00:02:00Z"}]})))

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [1975])
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title) VALUES (?, ?)",
        ("story-issue-1975", "quickstart"),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, story_id, status, enqueued_at, resolved_model, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "job-impl-1975", "codex", "codex", "Implement #1975", "story-issue-1975",
            "done", "2026-10-04T00:00:00", "gpt-5.6-codex", "implementation",
        ),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "job-review-2026", "claude", "claude",
            "Review https://github.com/nikhilsoman/synlynk/pull/2026",
            "done", "2026-10-04T00:00:01", "claude-sonnet-4-6", "review", "pr:2026", "review_posted", "qa-app[bot]", "2026-10-04T00:00:01Z",
        ),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-04", "codex", "codex", "gpt-5.6-codex", "story-issue-1975", "test", "job-impl-1975"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, job_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-04", "claude", "claude", "claude-sonnet-4-6", "test", "job-review-2026"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2026)

    assert ok
    assert "implementation codex / gpt-5.6-codex" in message
    assert "reviewed by claude / claude-sonnet-4-6" in message
    assert conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone()[0] == 0
    conn.close()


def test_pr_check_linked_issue_fallback_fails_closed_when_ambiguous(project_dir, monkeypatch):
    import json
    import synlynk
    import synlynk.db as db

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [1975, 1976])
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title) VALUES (?, ?), (?, ?)",
        ("story-issue-1975", "first linked story", "story-issue-1976", "second linked story"),
    )

    ok, message = db._cross_harness_review_verdict(conn, 2026)

    assert not ok
    assert message == "no implementing job provenance found for PR #2026"
    conn.close()


def test_pr_check_recovers_implementer_from_dispatch_branch_without_cost_entry(project_dir, monkeypatch):
    import json
    import synlynk
    import synlynk.db as db
    from types import SimpleNamespace
    monkeypatch.setattr(db.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps({"reviews": [{"author": {"login": "qa-app[bot]"}, "submittedAt": "2026-10-05T00:02:00Z"}]})))

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [])
    monkeypatch.setattr(db, "_pr_head_branch", lambda _pr: "dispatch/codex/job-impl-2051")
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-impl-2051", "codex", "codex", "implement #2051", "done", "2026-10-05T00:00:00", "gpt-5.3-codex", "implementation"),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-review-2051", "claude", "claude", "review PR #2051", "done", "2026-10-05T00:00:01", "claude-sonnet-4-6", "review", "pr:2051", "review_posted", "qa-app[bot]", "2026-10-05T00:00:01Z"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, job_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-05", "claude", "claude", "claude-sonnet-4-6", "test", "job-review-2051"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2051)

    assert ok
    assert "implementation codex / gpt-5.3-codex" in message
    assert "reviewed by claude / claude-sonnet-4-6" in message
    assert conn.execute("SELECT COUNT(*) FROM cost_entries WHERE job_id=?", ("job-impl-2051",)).fetchone()[0] == 0
    conn.close()


def test_pr_check_branch_fallback_still_fails_closed_without_daemon_job(project_dir, monkeypatch, capsys):
    import json
    import synlynk
    import synlynk.db as db

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [])
    monkeypatch.setattr(db, "_pr_head_branch", lambda _pr: "dispatch/codex/job-missing-2051")
    conn = synlynk._get_db()

    ok, message = db._cross_harness_review_verdict(conn, 2051)

    assert not ok
    assert message == "no implementing job provenance found for PR #2051"
    assert "synlynk cost log --pr <pr-number> --harness <harness>" in capsys.readouterr().err
    conn.close()


def test_pr_check_accepts_native_cost_entry_provenance(project_dir, monkeypatch):
    import json
    import synlynk
    import synlynk.db as db
    from types import SimpleNamespace
    monkeypatch.setattr(db.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps({"reviews": [{"author": {"login": "qa-app[bot]"}, "submittedAt": "2026-10-05T00:02:00Z"}]})))

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [])
    monkeypatch.setattr(db, "_pr_head_branch", lambda _pr: "feat/native-pr-2051")
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-review-native-2051", "claude", "claude", "review PR #2051", "done", "2026-10-05T00:00:01", "claude-sonnet-4-6", "review", "pr:2051", "review_posted", "qa-app[bot]", "2026-10-05T00:00:01Z"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-05", "codex", "codex", "gpt-5.3-codex", "test", 2051),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, job_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-05", "claude", "claude", "claude-sonnet-4-6", "test", "job-review-native-2051"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2051)

    assert ok
    assert "implementation codex / gpt-5.3-codex" in message
    assert "reviewed by claude / claude-sonnet-4-6" in message
    conn.close()


def _enable_cross_harness_policy(project_dir, monkeypatch):
    import json
    import synlynk.db as db

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [])
    monkeypatch.setattr(db, "_pr_head_branch", lambda _pr: "feat/native-review-2113")


def _insert_implementation_job(conn, *, pr_number, job_id="job-impl-2113",
                               harness="codex", model="gpt-5.3-codex"):
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (job_id, harness, harness, f"implement #{pr_number}", "done",
         "2026-10-08T00:00:00", model, "implementation"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, job_id, pr_number) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", harness, harness, model, "test", job_id, pr_number),
    )


def test_pr_check_accepts_native_reviewer_cost_entry(project_dir, monkeypatch):
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113)
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "claude", "claude", "claude-sonnet-4-6", "test", 2113, "qa"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert ok
    assert "implementation codex / gpt-5.3-codex" in message
    assert "reviewed by claude / claude-sonnet-4-6 (native cost record)" in message
    conn.close()


def test_pr_check_native_reviewer_rejects_same_harness_and_model(project_dir, monkeypatch):
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113)
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "codex", "codex", "gpt-5.3-codex", "test", 2113, "qa"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert not ok
    assert "same harness+model" in message
    conn.close()


def test_pr_check_native_reviewer_rejects_same_model_on_same_harness(project_dir, monkeypatch):
    """Same-harness native review is rejected regardless of model."""
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113, harness="codex", model="gpt-5.3-codex")
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "codex", "codex", "gpt-5.2-codex", "test", 2113, "qa"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert not ok
    assert "same harness" in message
    conn.close()


def test_pr_check_native_reviewer_rejects_different_model_on_same_harness(project_dir, monkeypatch):
    """Enforced cross-harness review has no solo-harness carve-out."""
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113, harness="codex", model="gpt-5.3-codex")
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "codex", "codex", "gpt-5.2-codex", "test", 2113, "qa"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert not ok
    assert "same harness" in message
    conn.close()


def test_pr_check_missing_native_reviewer_provenance(project_dir, monkeypatch, capsys):
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113)
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert not ok
    assert message == "no reviewing job provenance found for PR #2113"
    assert "synlynk cost log --pr <pr-number> --harness <harness> --role qa" in capsys.readouterr().err
    conn.close()


def test_pr_check_untagged_native_row_is_not_reviewer_provenance(project_dir, monkeypatch, capsys):
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113)
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "claude", "claude", "claude-sonnet-4-6", "test", 2113),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert not ok
    assert message == "no reviewing job provenance found for PR #2113"
    assert "synlynk cost log --pr <pr-number> --harness <harness> --role qa" in capsys.readouterr().err
    conn.close()


def test_pr_check_qa_native_row_does_not_replace_implementer_identity(project_dir, monkeypatch):
    """A later qa-tagged native row must not be read as the implementer (gh:#2095)."""
    import synlynk
    import synlynk.db as db

    _enable_cross_harness_policy(project_dir, monkeypatch)
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "codex", "codex", "gpt-5.3-codex", "test", 2113, "dev"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "claude", "claude", "claude-sonnet-4-6", "test", 2113, "qa"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert ok
    assert "implementation codex / gpt-5.3-codex (native cost record)" in message
    assert "reviewed by claude / claude-sonnet-4-6 (native cost record)" in message
    conn.close()


def test_pr_check_dispatched_review_still_preferred_over_native_reviewer(project_dir, monkeypatch):
    import json
    import synlynk
    import synlynk.db as db
    from types import SimpleNamespace

    _enable_cross_harness_policy(project_dir, monkeypatch)
    monkeypatch.setattr(db.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0,
        stdout=json.dumps({
            "reviews": [{"author": {"login": "qa-app[bot]"}, "submittedAt": "2026-10-08T00:02:00Z"}]
        }),
    ))
    conn = synlynk._get_db()
    _insert_implementation_job(conn, pr_number=2113)
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, "
        "gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-review-2113", "agy", "agy", "review PR #2113", "done", "2026-10-08T00:00:01",
         "gemini-2.5-pro", "review", "pr:2113", "review_posted", "qa-app[bot]", "2026-10-08T00:00:01Z"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, job_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "agy", "agy", "gemini-2.5-pro", "test", "job-review-2113"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number, agent_role) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-08", "claude", "claude", "claude-sonnet-4-6", "test", 2113, "qa"),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2113)

    assert ok
    assert "reviewed by agy / gemini-2.5-pro (dispatch metadata)" in message
    assert "claude-sonnet-4-6" not in message
    conn.close()


def test_pr_check_rejects_mismatched_native_cost_entry_provenance(project_dir, monkeypatch, capsys):
    import json
    import synlynk
    import synlynk.db as db

    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {"merge_authority": {"cross_harness_review_required": True}}
    }))
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(db, "_pr_closing_issue_numbers", lambda _pr: [])
    monkeypatch.setattr(db, "_pr_head_branch", lambda _pr: "feat/native-pr-2051")
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, cost_source, pr_number) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-10-05", "codex", "codex", "gpt-5.3-codex", "test", 2050),
    )
    conn.commit()

    ok, message = db._cross_harness_review_verdict(conn, 2051)

    assert not ok
    assert message == "no implementing job provenance found for PR #2051"
    assert "synlynk cost log --pr <pr-number> --harness <harness>" in capsys.readouterr().err
    conn.close()


def test_isolate_archived_pytest_modules():
    config = (Path(__file__).parents[1] / "pytest.ini").read_text(encoding="utf-8")

    assert "testpaths = tests" in config
    assert "norecursedirs = docs/archive" in config
    assert "collect_imported_tests = false" in config


def test_fixdispatch_deduplicate_boolean_cli_flag():
    from synlynk.dispatch import _deduplicate_boolean_cli_flags

    flags = _deduplicate_boolean_cli_flags(
        ["--always-approve", "--always-approve", "--allow", "Read", "--allow", "Write"]
    )

    assert flags.count("--always-approve") == 1
    assert flags[-4:] == ["--allow", "Read", "--allow", "Write"]


def test_config_add_grok_to_agent_slots_in_synlynk_and_default_config_templates(tmp_path, monkeypatch):
    import json
    import synlynk
    from synlynk.instructions import _build_templates
    from synlynk.doctor import _hc_agent_profiles

    monkeypatch.chdir(tmp_path)
    # 1. Verify load_config defaults contain all 4 Core Fleet agent slots
    cfg = synlynk.load_config()
    assert "agent_slots" in cfg
    assert cfg["agent_slots"] == {
        "claude": "claude",
        "agy": "agy",
        "codex": "codex",
        "grok": "grok",
    }

    # 2. Verify _build_templates() config.json contains all 4 Core Fleet agent slots
    templates = _build_templates()
    assert "config.json" in templates
    tpl_cfg = json.loads(templates["config.json"])
    assert "agent_slots" in tpl_cfg
    assert tpl_cfg["agent_slots"] == {
        "claude": "claude",
        "agy": "agy",
        "codex": "codex",
        "grok": "grok",
    }

    # 3. Verify doctor agent_profiles check recognizes grok in agent_slots
    (tmp_path / ".agents").mkdir(parents=True, exist_ok=True)
    for agent in ["claude", "agy", "codex", "grok"]:
        (tmp_path / ".agents" / f"{agent}.json").write_text("{}")
    res = _hc_agent_profiles()
    assert res.status == "ok"
    assert "grok" in res.message


def test_codex_harness_baseline_includes_verifier_role_and_can_gh_write():
    from synlynk._constants import HARNESS_CAPABILITY_BASELINES

    codex = HARNESS_CAPABILITY_BASELINES["codex"]
    assert "verifier" in codex["roles"]
    assert codex["can_gh_write"] is True


def test_make_live_selftest_provision_probe_metadata(tmp_path, monkeypatch):
    import synlynk
    from synlynk.selftest import ScenarioContext, _ensure_workspace_scaffold

    source_db = tmp_path / "source-state.db"
    source_conn = sqlite3.connect(source_db)
    synlynk._migrate_db(source_conn)
    source_conn.execute(
        """
        INSERT INTO harness_records (
            harness_name, installed_version, compliance_status,
            active_contract, active_flags, last_probe_at, capability_hash
        ) VALUES ('codex', 'test-version', 'ok', '{}', '{}',
                  '2026-09-07T00:00:00Z', 'test-capability-hash')
        """
    )
    source_conn.commit()
    source_conn.close()

    monkeypatch.setattr(synlynk, "DB_PATH", str(source_db))
    workspace = tmp_path / "scratch"
    ctx = ScenarioContext(
        repo_path=str(workspace), live=True, probe_mode="live",
        state={"workspace_dir": workspace}
    )

    _ensure_workspace_scaffold(ctx)

    scratch_conn = sqlite3.connect(workspace / ".synlynk" / "state.db")
    row = scratch_conn.execute(
        "SELECT harness_name, installed_version, compliance_status, "
        "last_probe_at, capability_hash FROM harness_records "
        "WHERE harness_name='codex'"
    ).fetchone()
    scratch_conn.close()

    assert row == (
        "codex",
        "test-version",
        "ok",
        "2026-09-07T00:00:00Z",
        "test-capability-hash",
    )


def test_test_context_uses_synthetic_probe_metadata_without_running_probe(
    tmp_path, monkeypatch
):
    import sqlite3
    import synlynk.selftest as selftest_mod
    from synlynk.selftest import ScenarioContext, _ensure_workspace_scaffold

    monkeypatch.setattr(
        selftest_mod,
        "cmd_probe",
        lambda **kwargs: (_ for _ in ()).throw(
            AssertionError("synthetic test setup must not run a real probe")
        ),
    )
    workspace = tmp_path / "scratch"
    ctx = ScenarioContext(
        repo_path=str(workspace), live=True, state={"workspace_dir": workspace}
    )

    _ensure_workspace_scaffold(ctx)

    conn = sqlite3.connect(workspace / ".synlynk" / "state.db")
    try:
        rows = conn.execute(
            "SELECT harness_name, installed_version, compliance_status "
            "FROM harness_records ORDER BY harness_name"
        ).fetchall()
    finally:
        conn.close()

    assert rows
    assert all(row[1:] == ("synthetic-test", "ok") for row in rows)


def test_live_selftest_rejects_unknown_probe_mode_without_marking_provisioned(
    tmp_path,
):
    from synlynk.selftest import ScenarioContext, _ensure_workspace_scaffold

    ctx = ScenarioContext(
        repo_path=str(tmp_path / "scratch"),
        live=True,
        probe_mode="fixture",
    )

    with pytest.raises(ValueError, match="unsupported selftest probe mode: 'fixture'"):
        _ensure_workspace_scaffold(ctx)

    assert "probe_metadata_provisioned" not in ctx.state


def test_live_selftest_probes_empty_source_before_copying_metadata(tmp_path, monkeypatch):
    import synlynk
    import synlynk.selftest as selftest_mod
    from synlynk.selftest import ScenarioContext, _ensure_workspace_scaffold

    source_db = tmp_path / "source-state.db"
    source_conn = sqlite3.connect(source_db)
    synlynk._migrate_db(source_conn)
    source_conn.close()
    monkeypatch.setattr(synlynk, "DB_PATH", str(source_db))

    def fake_probe(*, write_fence):
        assert write_fence is False
        conn = synlynk._get_db()
        try:
            conn.execute(
                "INSERT INTO harness_records "
                "(harness_name, installed_version, compliance_status, "
                "active_contract, active_flags, last_probe_at, capability_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("codex", "fresh-version", "ok", "{}", "{}",
                 "2026-09-08T00:00:00Z", "fresh-capability-hash"),
            )
            conn.commit()
        finally:
            conn.close()

    monkeypatch.setattr(selftest_mod, "cmd_probe", fake_probe)
    workspace = tmp_path / "scratch"
    ctx = ScenarioContext(
        repo_path=str(workspace), live=True, probe_mode="live",
        state={"workspace_dir": workspace}
    )

    _ensure_workspace_scaffold(ctx)

    scratch_conn = sqlite3.connect(workspace / ".synlynk" / "state.db")
    row = scratch_conn.execute(
        "SELECT harness_name, installed_version, compliance_status, "
        "last_probe_at, capability_hash FROM harness_records"
    ).fetchone()
    scratch_conn.close()

    assert row == (
        "codex",
        "fresh-version",
        "ok",
        "2026-09-08T00:00:00Z",
        "fresh-capability-hash",
    )


def test_live_selftest_does_not_reprobe_populated_source(tmp_path, monkeypatch):
    import synlynk
    import synlynk.selftest as selftest_mod
    from synlynk.selftest import ScenarioContext, _ensure_workspace_scaffold

    source_db = tmp_path / "source-state.db"
    source_conn = sqlite3.connect(source_db)
    synlynk._migrate_db(source_conn)
    source_conn.execute(
        "INSERT INTO harness_records "
        "(harness_name, installed_version, compliance_status, active_contract, "
        "active_flags, last_probe_at, capability_hash) VALUES "
        "('codex', 'existing-version', 'ok', '{}', '{}', "
        "'2026-09-08T00:00:00Z', 'existing-hash')"
    )
    source_conn.commit()
    source_conn.close()
    monkeypatch.setattr(synlynk, "DB_PATH", str(source_db))
    calls = []
    monkeypatch.setattr(selftest_mod, "cmd_probe", lambda **kwargs: calls.append(kwargs))
    workspace = tmp_path / "scratch"
    ctx = ScenarioContext(
        repo_path=str(workspace), live=True, probe_mode="live",
        state={"workspace_dir": workspace}
    )

    _ensure_workspace_scaffold(ctx)

    assert calls == []


def test_cli_detect_and_warn_on_stale_pipxinstall(tmp_path, monkeypatch, capsys):
    from synlynk import cli

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "synlynk"\n')
    (tmp_path / "VERSION").write_text("0.19.0\n")
    monkeypatch.chdir(tmp_path)

    cli._warn_stale_repo_version("0.18.0")

    warning = capsys.readouterr().err
    assert "installed synlynk 0.18.0 is behind this repository's VERSION 0.19.0" in warning
    assert "pipx install --force" in warning


def test_cli_does_not_warn_when_repo_version_is_not_newer(tmp_path, monkeypatch, capsys):
    from synlynk import cli

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "synlynk"\n')
    (tmp_path / "VERSION").write_text("0.18.0\n")
    monkeypatch.chdir(tmp_path)

    cli._warn_stale_repo_version("0.18.0")

    assert capsys.readouterr().err == ""


def test_claude_harness_alignment_update_baseline():
    from synlynk._constants import HARNESS_CAPABILITY_BASELINES

    claude = HARNESS_CAPABILITY_BASELINES["claude"]
    assert claude["roles"] == ["architect", "pm"]
    assert "builder" not in claude["roles"]


def test_harden_harness_instructions_to_prohibit_direct_todo_edits():
    from synlynk.instructions import (
        _build_templates,
        _build_cursor_mdc,
        _build_copilot_instructions,
        _build_windsurf_rules,
    )

    templates_dict = _build_templates()
    templates = [
        templates_dict["CLAUDE.md"],
        templates_dict["GEMINI.md"],
        templates_dict["AGENTS.md"],
        templates_dict["GROK.md"],
        templates_dict["AI_INSTRUCTIONS.md"],
        _build_cursor_mdc(),
        _build_copilot_instructions(),
        _build_windsurf_rules(),
    ]

    for tmpl in templates:
        assert "[ ] active" not in tmpl
        assert "Update task status in project-docs/todo.md" not in tmpl
        assert "Update task status in `project-docs/todo.md`" not in tmpl
        if "todo.md" in tmpl:
            assert "state.db" in tmpl
            assert "synlynk story done" in tmpl or "synlynk checkpoint" in tmpl


def test_wire_charter_content_into_dispatchexecut(project_dir, tmp_path, monkeypatch):
    import synlynk
    from synlynk import agent_store
    from synlynk.dispatch import exec_command

    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(os.path, "expanduser", lambda path: path.replace("~", str(tmp_path / "fake_home")))
    agent_store.register_agent("pm-primary", [{"kind": "role_slug", "value": "pm"}])
    agent_store.propose_charter_revision(
        "pm-primary",
        "---\nschema_version: 1\nrole: pm\ndescription: test\n"
        "primary_archetype: strategist\nsfia_mapping:\n  sfia_code: PROD\n  sfia_level: 5\n"
        "durability: dispatch-only\ntools: []\ncredentials: []\n---\n\n"
        "## Instructions\n\nCharter injection regression.\n\n"
        "## Authority & Escalation\n\nEscalates per policy.\n\n"
        "## Workflow Ownership\n\nOwns this test.\n",
        actor="test", parent_revision=0,
    )
    monkeypatch.setattr(synlynk, "check_budgets", lambda: None)
    monkeypatch.setattr(synlynk, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(synlynk, "set_state", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(synlynk, "log_telemetry_event", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(synlynk, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(synlynk, "WatchDaemon", None)
    monkeypatch.setattr(synlynk, "update_costs", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "load_config", lambda: {"fenced_commands": []})

    exec_command(["echo", "hi"])
    context_text = (project_dir / ".synlynk" / "context.md").read_text()
    assert "## Role Charter" in context_text
    assert "Charter injection regression." in context_text


def test_implement_1436_leftover_charter_patch_so_exec_gh_shim_refuses_host_auth_and_strips_inherited_tokens(
    project_dir, tmp_path, monkeypatch, capsys
):
    """Hole B: only synlynk exec's child PATH must guard raw gh."""
    import synlynk
    from synlynk.dispatch import exec_command

    monkeypatch.chdir(project_dir)
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_gh = fake_bin / "gh"
    fake_gh.write_text(
        "#!/bin/sh\nprintf 'gh-ran:%s' \"$GH_TOKEN\"\nexit 0\n"
    )
    fake_gh.chmod(stat.S_IRWXU)
    monkeypatch.setenv("PATH", str(fake_bin))
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", raising=False)
    monkeypatch.setattr(synlynk, "generate_context", lambda: None)
    monkeypatch.setattr(synlynk, "check_budgets", lambda: None)
    monkeypatch.setattr(synlynk, "_check_pre_exec_gate", lambda force=False: True)
    monkeypatch.setattr(synlynk, "set_state", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "_check_costs_freshness", lambda: None)
    monkeypatch.setattr(synlynk, "log_telemetry_event", lambda *a, **kw: None)
    monkeypatch.setattr(synlynk, "check_sentinel_patterns", lambda **kw: None)
    monkeypatch.setattr(synlynk, "_check_instruction_drift", lambda: None)
    monkeypatch.setattr(synlynk, "WatchDaemon", None)
    monkeypatch.setattr(synlynk, "update_costs", lambda *a, **kw: None)

    assert exec_command(["gh", "--no-tty"]) == 1
    refused = capsys.readouterr()
    assert "gh-ran" not in refused.out
    assert "synlynk gh --role" in refused.out

    # gh:#5764 (spec 4.2, acceptance (a)): an inherited token is stripped from
    # the interactive child env, so it is refused and never reaches gh.
    monkeypatch.setenv("GH_TOKEN", "app-token")
    assert exec_command(["gh", "--no-tty"]) == 1
    stripped = capsys.readouterr()
    assert "gh-ran" not in stripped.out
    assert "app-token" not in stripped.out + stripped.err

    monkeypatch.delenv("GH_TOKEN")
    monkeypatch.setenv("GITHUB_TOKEN", "github-token")
    assert exec_command(["gh", "--no-tty"]) == 1
    stripped = capsys.readouterr()
    assert "gh-ran" not in stripped.out
    assert "github-token" not in stripped.out + stripped.err

    monkeypatch.delenv("GITHUB_TOKEN")
    # Spec 4.2 acceptance (d): the operator opt-in is read by the parent for
    # this invocation but never propagated, so the child shim still refuses.
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "yes")
    assert exec_command(["gh", "--no-tty"]) == 1
    assert "gh-ran" not in capsys.readouterr().out


def test_implement_1436_leftover_charter_patch_so_exec_non_gh_command_is_unchanged(
    tmp_path, monkeypatch, capsys
):
    import synlynk
    from synlynk.dispatch import exec_command

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    command = tmp_path / "command"
    command.write_text("#!/bin/sh\nprintf 'ok'\n")
    command.chmod(stat.S_IRWXU)
    for name, value in {
        "generate_context": lambda: None,
        "check_budgets": lambda: None,
        "_check_pre_exec_gate": lambda force=False: True,
        "set_state": lambda *a, **kw: None,
        "_check_costs_freshness": lambda: None,
        "log_telemetry_event": lambda *a, **kw: None,
        "check_sentinel_patterns": lambda **kw: None,
        "_check_instruction_drift": lambda: None,
        "update_costs": lambda *a, **kw: None,
    }.items():
        monkeypatch.setattr(synlynk, name, value)
    monkeypatch.setattr(synlynk, "WatchDaemon", None)

    assert exec_command([str(command)]) == 0
    assert "ok" in capsys.readouterr().out


def _quiet_checkpoint(monkeypatch):
    import synlynk

    monkeypatch.setattr(synlynk, "_check_upstream_divergence", lambda: None)
    monkeypatch.setattr(synlynk, "_archive_old_devlog_entries", lambda *args: None)
    monkeypatch.setattr(synlynk, "generate_context", lambda: None)
    monkeypatch.setattr(synlynk, "log_telemetry_event", lambda event: None)
    monkeypatch.setattr(synlynk.WatchDaemon, "_is_running", lambda self: False)
    monkeypatch.setattr(synlynk, "parse_costs_md", lambda: (0.0, 0))


def test_fix_checkpoint_todomd_handling_it_bypass_migrated_archives_and_regenerates(
    project_dir, monkeypatch, daemon_workspace_root
):
    import synlynk

    db_path = project_dir / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    (project_dir / ".synlynk" / ".synlynk_migrated").touch()
    generated_todo = project_dir / ".synlynk" / "project-docs" / "todo.md"
    generated_todo.parent.mkdir(parents=True)
    generated_todo.write_text("# generated\n")
    (project_dir / "project-docs" / "todo.md").write_text(
        "- [x] legacy wrong path <!-- id: story-wrong -->\n"
    )
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO stories (story_id, title, status) VALUES (?, ?, ?)",
        ("story-done", "Finished work", "done"),
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, status) VALUES (?, ?, ?)",
        ("story-open", "Still active", "open"),
    )
    conn.commit()
    conn.close()
    _quiet_checkpoint(monkeypatch)

    synlynk.checkpoint()

    conn = synlynk._get_db()
    rows = conn.execute(
        "SELECT story_id, archived_at FROM stories ORDER BY story_id"
    ).fetchall()
    conn.close()
    assert rows[0][1] is not None
    assert rows[1][1] is None
    assert "Finished work" not in generated_todo.read_text()
    assert "Still active" in generated_todo.read_text()
    tracked = (project_dir / "project-docs" / "todo.md").read_text()
    assert "legacy wrong path" not in tracked
    assert "Still active" in tracked
    assert "source of truth is state.db" in tracked


def test_fix_checkpoint_todomd_handling_it_bypass_pre_migration_backfill_is_idempotent(
    project_dir, monkeypatch, daemon_workspace_root
):
    import synlynk

    db_path = project_dir / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(db_path))
    (project_dir / "project-docs" / "todo.md").write_text(
        "- [x] Finished legacy work <!-- id: story-legacy -->\n"
        "- [ ] Current legacy work <!-- id: story-current -->\n"
    )
    _quiet_checkpoint(monkeypatch)

    synlynk.checkpoint()
    synlynk.checkpoint()

    conn = synlynk._get_db()
    rows = conn.execute(
        "SELECT story_id, status, archived_at FROM stories ORDER BY story_id"
    ).fetchall()
    conn.close()
    assert rows[0][:2] == ("story-current", "open")
    assert rows[0][2] is None
    assert rows[1][:2] == ("story-legacy", "done")
    assert rows[1][2] is not None


def test_fix_checkpoint_todomd_handling_it_bypass_has_no_literal_todo_path():
    import inspect
    import synlynk

    source = inspect.getsource(synlynk.checkpoint)
    assert not re.search(r"todo_path\\s*=", source)


def test_macos_launchd_daemon_service_supervises_foreground_process(
    project_dir, monkeypatch
):
    import synlynk
    import synlynk.daemon as daemon_mod
    import plistlib

    monkeypatch.setenv("HOME", str(project_dir))
    monkeypatch.setattr(daemon_mod, "_repo_common_dir", lambda: str(project_dir))
    monkeypatch.setattr(daemon_mod, "_daemon_package_path", lambda: "/usr/local/lib/synlynk/daemon.py")
    monkeypatch.setattr(daemon_mod, "_daemon_caller_path", lambda: str(project_dir))
    monkeypatch.setattr(synlynk.sys, "platform", "darwin")
    monkeypatch.setattr(synlynk.sys, "executable", "/usr/local/bin/python3")
    monkeypatch.setattr(synlynk.os, "makedirs", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        synlynk.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0),
    )

    launchagents_dir = project_dir / "Library" / "LaunchAgents"
    launchagents_dir.mkdir(parents=True, exist_ok=True)

    synlynk._daemon_install_service(object())

    plist = (launchagents_dir / "com.synlynk.daemon.plist").read_text()
    service = plistlib.loads(plist.encode())
    assert service["KeepAlive"] is True
    assert service["ThrottleInterval"] == 30
    assert service["ProgramArguments"][-2:] == ["daemon", "run"]
    assert "<key>KeepAlive</key>\n    <false/>" not in plist


def test_jobs_all_crashes_typeerror_comparing_offset_naive_and_aware(monkeypatch):
    from synlynk.gh_verify import gh_write_verified

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout='{"reviews":[{"submittedAt":"2026-08-18T11:00:00Z"}]}',
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert gh_write_verified(
        "pr:1038", expect="review_posted", since="2026-08-18T10:00:00"
    ) is True


def test_job_status_daemon_jobs_sqlite_and_jobsjs(project_dir, capsys):
    """A terminal jobs.json event repairs a stale daemon_jobs running row."""
    import synlynk as sl

    job_id = "job-split-brain-1383"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at) "
        "VALUES (?, ?, ?, 'running', ?, ?, ?)",
        (job_id, "codex", "finish the GitHub write", 999999,
         "2026-09-04T10:00:00", "2026-09-04T10:00:00"),
    )
    conn.commit()
    conn.close()
    sl._save_jobs([{
        "id": job_id,
        "agent": "codex",
        "task": "finish the GitHub write",
        "status": "completed",
        "exit_code": 0,
        "started_at": "2026-09-04T10:00:00",
        "ended_at": "2026-09-04T10:01:00",
    }])

    sl.cmd_jobs(all_jobs=True, verify=True)
    out = capsys.readouterr().out

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code, completed_at FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()
    assert row == ("done", 0, "2026-09-04T10:01:00")
    assert job_id in out
    assert "done" in out


test_fix_reconcile_terminal_jobs_across_sqlite = test_job_status_daemon_jobs_sqlite_and_jobsjs


@pytest.mark.skipif(
    not os.environ.get("SYNLYNK_LIVE_GH_WRITE_ISSUE"),
    reason="set SYNLYNK_LIVE_GH_WRITE_ISSUE to run the live GitHub-write integration test",
)
def test_job_status_daemon_jobs_sqlite_and_jobsjs_live_gh_write(project_dir, monkeypatch):
    """A real child gh write is reflected by ``synlynk jobs --all``."""
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    from synlynk.gh_verify import gh_write_verified

    target = int(os.environ["SYNLYNK_LIVE_GH_WRITE_ISSUE"])
    repo = os.environ.get("SYNLYNK_LIVE_GH_WRITE_REPO", "")
    script = project_dir / "live-gh-write"
    repo_arg = f" --repo {repo!r}" if repo else ""
    script.write_text(
        "#!/bin/sh\n"
        f"exec gh issue close {target}{repo_arg} --reason completed --yes\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    baseline = copy.deepcopy(dispatch_mod.HARNESS_CAPABILITY_BASELINES["codex"])
    baseline.update({"cli": str(script), "non_interactive_flags": [], "prompt_file_flag": None,
                     "prompt_via_arg": False, "prompt_flag": None})
    monkeypatch.setitem(dispatch_mod.HARNESS_CAPABILITY_BASELINES, "codex", baseline)
    job = dispatch_mod.dispatch_agent(
        "codex", f"close issue #{target}", force_agent=True,
        requires_gh_write=True, issue=target, role="dev", skip_preflight=True,
        context_mode="none",
    )
    os.waitpid(job["pid"], 0)
    sl._reconcile_jobs()
    sl.cmd_jobs(all_jobs=True)

    assert gh_write_verified(f"issue:{target}", expect="closed") is True
    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, gh_write_verified FROM daemon_jobs WHERE job_id=?",
        (job["id"],),
    ).fetchone()
    conn.close()
    assert row == ("done", "true")


@pytest.mark.parametrize(
    "scenario",
    ["pr_open", "killed_zombie", "timed_out", "review_posted"],
)
def test_job_status_add_realghwrite_endtoend_regr(project_dir, monkeypatch, capsys, scenario):
    """A real child gh write has one truth in every terminalization path (#1414).

    The fake gh binary is an in-process CI substitute for GitHub: writes update a
    durable state file and reads return that state.  The harness and gh commands
    still run as real child processes, so this covers dispatch, child exit, GTV,
    verification, daemon_jobs, jobs.json, and the jobs CLI together.
    """
    import datetime
    import json
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    if scenario == "pr_open":
        # A managed create needs a local branch revision and a base ref for
        # its path check. Fake GitHub below exposes the corresponding refs.
        subprocess.run(["git", "init", "-b", "main"], check=True, capture_output=True)
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "commit", "--allow-empty", "-m", "initial"],
            check=True, capture_output=True,
        )
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)

    state_path = project_dir / "fake-github.json"
    state_path.write_text(json.dumps({"written": False, "state": "OPEN", "reviews": []}))
    fake_bin = project_dir / "fake-bin"
    fake_bin.mkdir()
    fake_gh = fake_bin / "gh"
    fake_gh.write_text(
        "#!/usr/bin/env python3\n"
        "import datetime, json, os, subprocess, sys\n"
        "path = os.environ['SYNLYNK_FAKE_GH_STATE']\n"
        "with open(path) as f: state = json.load(f)\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['repo', 'view']:\n"
        "    print(json.dumps({'nameWithOwner': 'owner/repo', 'defaultBranchRef': {'name': 'main'}}))\n"
        "    raise SystemExit(0)\n"
        "if args[:1] == ['api'] and args[1].startswith('repos/owner/repo/branches/'):\n"
        "    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()\n"
        "    print(json.dumps({'commit': {'sha': head}}))\n"
        "    raise SystemExit(0)\n"
        "if args[:2] == ['pr', 'list']:\n"
        "    print(json.dumps([{'number': 1414}] if state.get('action') == 'create' else []))\n"
        "    raise SystemExit(0)\n"
        "if len(args) >= 2 and args[1] in ('close', 'create', 'review'):\n"
        "    state['written'] = True\n"
        "    state['action'] = args[1]\n"
        "    if args[1] == 'close': state['state'] = 'CLOSED'\n"
        "    elif args[1] == 'create':\n"
        "        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()\n"
        "        state.update(number=1414, state='OPEN', headRefOid=head, files=[],\n"
        "                     headRepository={'nameWithOwner': 'owner/repo'}, headRefName=args[args.index('--head') + 1])\n"
        "    else: state['reviews'] = [{'submittedAt': (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).isoformat(), 'author': {'login': 'test-bot'}}]\n"
        "    with open(path, 'w') as f: json.dump(state, f)\n"
        "    raise SystemExit(0)\n"
        "if len(args) >= 4 and args[1] == 'view':\n"
        "    fields = [f.strip() for f in args[args.index('--json') + 1].split(',')]\n"
        "    out = {f: state[f] for f in fields if f in state}\n"
        "    if not out:\n"
        "        out = {fields[0]: state.get('state')}\n"
        "    print(json.dumps(out))\n"
        "    raise SystemExit(0)\n"
        "raise SystemExit('unsupported fake gh command: ' + repr(args))\n"
    )
    fake_gh.chmod(fake_gh.stat().st_mode | stat.S_IXUSR)

    commands = {
        "pr_open": ["pr", "create", "--title", "#1414 regression"],
        "killed_zombie": ["issue", "close", "1414", "--yes"],
        "timed_out": ["issue", "close", "1414", "--yes"],
        "review_posted": ["pr", "review", "1414", "--approve"],
    }
    harness = project_dir / "fake-harness"
    harness.write_text(
        "#!/usr/bin/env python3\n"
        "import os, subprocess\n"
        f"raise SystemExit(subprocess.run(['gh'] + {commands[scenario]!r}).returncode)\n"
    )
    harness.chmod(harness.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SYNLYNK_FAKE_GH_STATE", str(state_path))
    monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ["PATH"])

    baseline = copy.deepcopy(dispatch_mod.HARNESS_CAPABILITY_BASELINES["codex"])
    baseline.update({
        "cli": str(harness), "non_interactive_flags": [],
        "prompt_file_flag": None, "prompt_via_arg": False, "prompt_flag": None,
        "env_passthrough": ["SYNLYNK_FAKE_GH_STATE"],
    })
    monkeypatch.setitem(dispatch_mod.HARNESS_CAPABILITY_BASELINES, "codex", baseline)
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_bot_login", lambda role: "test-bot")

    target_kind = "pr" if scenario in ("pr_open", "review_posted") else "issue"
    task = "open PR #1414" if scenario == "pr_open" else (
        "post a review on PR #1414" if scenario == "review_posted" else "close issue #1414"
    )
    job = dispatch_mod.dispatch_agent(
        "codex", task, force_agent=True, requires_gh_write=True, issue=1414,
        gh_write_target_kind=target_kind, role="dev", skip_preflight=True,
        context_mode="none",
    )

    # The dispatch return only means the child was started.  Reap the actual child
    # without relying on Python 3.9's os.waitstatus_to_exitcode or an unbounded
    # blocking wait on a loaded CI runner.
    wait_deadline = time.monotonic() + 30
    wait_status = None
    while True:
        try:
            waited_pid, wait_status = os.waitpid(job["pid"], os.WNOHANG)
        except ChildProcessError:
            # dispatch_agent's daemon bookkeeping may reap the child first;
            # the durable fake-GitHub state below remains the source of truth.
            break
        if waited_pid == job["pid"]:
            break
        remaining = wait_deadline - time.monotonic()
        if remaining <= 0:
            pytest.fail(f"child process {job['pid']} did not exit within 30 seconds")
        time.sleep(min(0.05, remaining))
    if wait_status is not None:
        assert os.WIFEXITED(wait_status), f"child process {job['pid']} did not exit cleanly"
        assert os.WEXITSTATUS(wait_status) == 0
    truth = json.loads(state_path.read_text())
    assert truth["written"] is True, f"fake GitHub ground truth did not record {scenario}"
    if scenario == "pr_open":
        assert truth["state"] == "OPEN"
    elif scenario in ("killed_zombie", "timed_out"):
        assert truth["state"] == "CLOSED"
    else:
        assert truth["reviews"] and truth["reviews"][0]["author"]["login"] == "test-bot"

    conn = sl._get_db()
    if scenario == "pr_open":
        effect = conn.execute("SELECT status FROM managed_effects WHERE kind='publish'").fetchone()
        assert effect == ("confirmed",)
    if scenario == "killed_zombie":
        worktree = project_dir / "leaked-worktree"
        (worktree / ".git").mkdir(parents=True)
        monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
        monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *args: str(worktree))
        monkeypatch.setattr(jobs_mod, "_reap_zombie_worktree", lambda *args: True)
        monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *args, **kwargs: {
            "has_activity": False, "remote_has_activity": False,
            "changed_files": [], "remote_files_touched": [],
        })
        conn.execute("UPDATE daemon_jobs SET status='running', pid=? WHERE job_id=?", (999999, job["id"]))
    elif scenario == "timed_out":
        conn.execute("UPDATE daemon_jobs SET status='running', pid=NULL WHERE job_id=?", (job["id"],))
        exit_marker = str(job["log_file"]) + ".exit"
        if os.path.exists(exit_marker):
            os.unlink(exit_marker)
    conn.commit()
    conn.close()

    # The daemon verifies remote effects before the read-only surface renders.
    jobs_mod._reconcile_daemon_jobs(allow_network=True)
    sl.cmd_jobs(all_jobs=True)
    output = capsys.readouterr().out
    assert job["id"] in output
    assert "done" in output

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code, gh_write_verified FROM daemon_jobs WHERE job_id=?",
        (job["id"],),
    ).fetchone()
    conn.close()
    assert row == ("done", 0, "true"), f"daemon_jobs disagrees with GitHub for {scenario}: {row}"
    projection = next(item for item in sl._load_jobs() if item["id"] == job["id"])
    assert projection["status"] == "running"

    # Exercise the #1388 convergence event after each terminal path.  A terminal
    # jobs.json event must repair a deliberately stale SQLite row and remain done.
    projection.update({"status": "completed", "exit_code": 0,
                       "ended_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")})
    sl._save_jobs([projection])
    conn = sl._get_db()
    conn.execute("UPDATE daemon_jobs SET status='running' WHERE job_id=?", (job["id"],))
    conn.commit()
    conn.close()
    jobs_mod._reconcile_daemon_jobs(allow_network=True)
    sl.cmd_jobs(all_jobs=True)
    conn = sl._get_db()
    assert conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (job["id"],)).fetchone()[0] == "done"
    conn.close()
    assert next(item for item in sl._load_jobs() if item["id"] == job["id"])["status"] == "completed"


def test_codex_dispatch_workspacewrite_sandbox_bl_network_permission_adds_override():
    from synlynk.dispatch import _permissions_to_flags

    flags = _permissions_to_flags("codex", ["read:*", "run:install"])

    assert flags[-2:] == ["-c", "sandbox_workspace_write.network_access=true"]


def test_codex_dispatch_workspacewrite_sandbox_bl_without_network_permission_is_safe():
    from synlynk.dispatch import _permissions_to_flags

    flags = _permissions_to_flags("codex", ["read:*"])

    assert flags == ["-s", "read-only"]
    assert "--ask-for-approval" not in flags
    assert "sandbox_workspace_write.network_access=true" not in flags


def test_codex_dispatch_fails_hardcoded_approval_flag_is_not_emitted():
    from synlynk.dispatch import _permissions_to_flags

    flags = _permissions_to_flags("codex", ["read:*"])

    assert flags == ["-s", "read-only"]
    assert "--ask-for-approval" not in flags


def test_codex_dispatch_with_network_permission_does_not_emit_read_only_sandbox():
    from synlynk._constants import _CODEX_NETWORK_PERMISSION
    from synlynk.dispatch import _permissions_to_flags

    flags = _permissions_to_flags("codex", ["read:*", _CODEX_NETWORK_PERMISSION])
    assert "-s" not in flags
    assert "read-only" not in flags
    assert flags == ["-c", "sandbox_workspace_write.network_access=true"]


def test_codex_dispatch_effective_grants_includes_network_permission_on_gh_write():
    from synlynk._constants import _CODEX_NETWORK_PERMISSION
    from synlynk.dispatch import _permissions_to_flags, _resolve_dispatch_permissions

    agent = "codex"
    requires_gh_write = True
    effective_grants = []
    if requires_gh_write:
        if "run:shell" not in effective_grants:
            effective_grants.append("run:shell")
        if agent == "codex" and _CODEX_NETWORK_PERMISSION not in effective_grants:
            effective_grants.append(_CODEX_NETWORK_PERMISSION)

    perms = _resolve_dispatch_permissions(agent, role_list=["builder"], grants=effective_grants)
    assert _CODEX_NETWORK_PERMISSION in perms

    flags = _permissions_to_flags(agent, perms)
    assert flags[-2:] == ["-c", "sandbox_workspace_write.network_access=true"]


def test_codex_dispatch_effective_grants_omits_network_permission_when_gh_write_false():
    from synlynk._constants import _CODEX_NETWORK_PERMISSION
    from synlynk.dispatch import _permissions_to_flags, _resolve_dispatch_permissions

    agent = "codex"
    requires_gh_write = False
    effective_grants = []
    if requires_gh_write:
        if "run:shell" not in effective_grants:
            effective_grants.append("run:shell")
        if agent == "codex" and _CODEX_NETWORK_PERMISSION not in effective_grants:
            effective_grants.append(_CODEX_NETWORK_PERMISSION)

    perms = _resolve_dispatch_permissions(agent, role_list=["builder"], grants=effective_grants)
    assert _CODEX_NETWORK_PERMISSION not in perms

    flags = _permissions_to_flags(agent, perms)
    assert "sandbox_workspace_write.network_access=true" not in flags


def test_execute_the_implementation_plan_at_docssuperpowersplans_codex_requires_gh_write_appends_network_access_flag(
    project_dir, monkeypatch
):
    import synlynk.dispatch as dispatch_mod

    recorded_shell = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_shell.append(cmd[2])
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "fake-token")
    monkeypatch.setattr(dispatch_mod, "_gh_write_allow_host_auth", lambda: True)

    dispatch_mod.dispatch_agent(
        agent="codex",
        task="gh pr review 123 --comment -b test",
        requires_gh_write=True,
        role="qa",
        force_agent=True,
        skip_preflight=True,
        context_mode="none",
    )

    assert len(recorded_shell) == 1
    assert "-c sandbox_workspace_write.network_access=true" in recorded_shell[0]


def test_pm_charter_includes_competitive_sweep_responsibility():
    assert "competitive-intelligence sweep" in SEED_CHARTERS["pm"]
    assert "capability/marketing-gap comparison doc" in SEED_CHARTERS["pm"]


def test_prevent_global_state_db_corruption_from_worktree(tmp_path, monkeypatch):
    import synlynk

    shared = tmp_path / "home" / ".synlynk" / "projects" / "shared" / "state.db"
    isolated = tmp_path / "isolated" / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(shared))
    monkeypatch.setattr(synlynk, "_INITIAL_GIT_WORKTREE", True)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(synlynk, "_resolve_db_path", lambda: str(shared))
    monkeypatch.setattr(synlynk, "_test_isolation_db_path", lambda: str(isolated))

    conn = synlynk._get_db()
    conn.close()
    assert isolated.exists()
    assert not shared.exists()


def test_prevent_global_state_db_corruption_from_non_worktree_keeps_shared_path(tmp_path, monkeypatch):
    import synlynk

    shared = tmp_path / "shared" / "state.db"
    monkeypatch.setattr(synlynk, "DB_PATH", str(shared))
    monkeypatch.setattr(synlynk, "_resolve_db_path", lambda: str(shared))
    monkeypatch.setattr(synlynk, "_INITIAL_GIT_WORKTREE", False)

    conn = synlynk._get_db()
    conn.close()
    assert shared.exists()


def test_prevent_global_state_db_corruption_from_migration_snapshot(tmp_path):
    from synlynk.db import _migrate_db

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE legacy (payload TEXT)")
    conn.execute("INSERT INTO legacy VALUES (?)", ("x" * 8192,))
    conn.commit()

    _migrate_db(conn)
    conn.close()

    snapshots = list(tmp_path.glob("state.db.pre-migration-*.bak"))
    assert len(snapshots) == 1
    assert snapshots[0].stat().st_size >= 4096


def test_live5__migrate_db_copies_the_entire_state_db_only_once(tmp_path):
    from synlynk.db import _migrate_db

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE legacy (payload TEXT)")
    conn.execute("INSERT INTO legacy VALUES (?)", ("x" * 8192,))
    conn.commit()

    _migrate_db(conn)
    before = len(list(tmp_path.glob("state.db.pre-migration-*.bak")))
    _migrate_db(conn)
    after = len(list(tmp_path.glob("state.db.pre-migration-*.bak")))

    assert before == 1
    assert after == before


def test_live5__migrate_db_skips_work_on_already_migrated_connection(tmp_path, monkeypatch):
    from synlynk import db

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE legacy (payload TEXT)")
    conn.execute("INSERT INTO legacy VALUES (?)", ("x" * 8192,))
    conn.commit()

    db._migrate_db(conn)
    conn.close()

    def fail_if_called(_conn):
        raise AssertionError("migration work ran for an already-migrated database")

    monkeypatch.setattr(db, "_run_harness_rename_migration", fail_if_called)
    second_conn = sqlite3.connect(db_path)
    db._migrate_db(second_conn)
    second_conn.close()


def test_live5__harness_rename_is_safe_when_both_reservation_tables_exist():
    from synlynk.db import _run_harness_rename_migration

    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE agent_reservations (id INTEGER PRIMARY KEY, harness TEXT, status TEXT);
        CREATE TABLE harness_reservations (id INTEGER PRIMARY KEY, harness TEXT, status TEXT);
        """
    )

    _run_harness_rename_migration(conn)


def test_live5__harness_quotas_rename_is_safe_when_target_table_exists():
    from synlynk.db import _run_harness_rename_migration

    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE agent_quotas (agent TEXT PRIMARY KEY, quota INTEGER);
        CREATE TABLE harness_quotas (harness TEXT PRIMARY KEY, quota INTEGER);
        INSERT INTO agent_quotas VALUES ('legacy', 1);
        INSERT INTO harness_quotas VALUES ('current', 2);
        """
    )

    _run_harness_rename_migration(conn)

    assert conn.execute("SELECT * FROM agent_quotas").fetchone() == ("legacy", 1)
    assert conn.execute("SELECT * FROM harness_quotas").fetchone() == ("current", 2)


def test_fixevents_subscriptions_table_missing_harness_name_migration(project_dir):
    import synlynk
    from synlynk.db import _run_harness_rename_migration
    from synlynk.events import scan_local_events
    from unittest.mock import MagicMock, patch

    conn = sqlite3.connect(synlynk.DB_PATH)
    conn.execute(
        """
        CREATE TABLE subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_name TEXT NOT NULL,
            event_type TEXT NOT NULL,
            last_seen_event_id INTEGER NOT NULL DEFAULT 0,
            UNIQUE(agent_name, event_type)
        )
        """
    )
    conn.execute(
        "INSERT INTO subscriptions (agent_name, event_type, last_seen_event_id) VALUES (?, ?, ?)",
        ("some-harness-name", "cron_heartbeat", 0),
    )
    conn.commit()
    _run_harness_rename_migration(conn)
    conn.commit()
    conn.close()

    with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="[]")):
        scan_local_events("some-harness-name")


def test_live5__migrate_db_older_schema_creates_one_backup(tmp_path):
    from synlynk.db import _migrate_db

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE old_state (payload TEXT)")
    conn.execute("INSERT INTO old_state VALUES (?)", ("x" * 8192,))
    conn.commit()

    _migrate_db(conn)

    assert len(list(tmp_path.glob("state.db.pre-migration-*.bak"))) == 1


SEED_ROLES = ["dev", "qa", "pm", "architect", "tpm", "designer", "marketing", "synlynk-bot"]


def test_cmd_agent_init_creates_registry_entry_and_charter(project_dir):
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")

    agents = agent_store.list_agents()
    assert len(agents) == 1
    assert agents[0]["agent_id"] == agent_id
    assert {"kind": "role_slug", "value": "dev"} in agents[0]["aliases"]

    content, revision = agent_store.read_charter(agent_id)
    assert revision == 1
    assert content == agent_cli.SEED_CHARTERS["dev"]


def test_cmd_agent_init_rejects_duplicate_role(project_dir, capsys):
    from synlynk import agent_cli

    agent_cli.cmd_agent_init("dev")
    with pytest.raises(SystemExit) as exc_info:
        agent_cli.cmd_agent_init("dev")
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "already has an agent" in captured.err or "already has an agent" in captured.out


def test_cmd_agent_list_empty(project_dir, capsys):
    from synlynk import agent_cli

    agent_cli.cmd_agent_list()
    captured = capsys.readouterr()
    assert "No agents registered" in captured.out


def test_cmd_agent_list_shows_all_agents(project_dir, capsys):
    from synlynk import agent_cli

    agent_cli.cmd_agent_init("dev")
    agent_cli.cmd_agent_init("qa")
    capsys.readouterr()

    agent_cli.cmd_agent_list()
    captured = capsys.readouterr()
    assert "dev" in captured.out
    assert "qa" in captured.out
    assert "active" in captured.out


def test_cmd_agent_show_resolves_by_full_id(project_dir, capsys):
    from synlynk import agent_cli

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    agent_cli.cmd_agent_show(agent_id)
    captured = capsys.readouterr()
    assert agent_id in captured.out
    assert "dev" in captured.out


def test_cmd_agent_show_resolves_by_alias(project_dir, capsys):
    from synlynk import agent_cli

    agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    agent_cli.cmd_agent_show("dev")
    captured = capsys.readouterr()
    assert "dev" in captured.out


def test_cmd_agent_show_unresolvable_exits_1(project_dir, capsys):
    from synlynk import agent_cli

    with pytest.raises(SystemExit) as exc_info:
        agent_cli.cmd_agent_show("nonexistent")
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "No agent found matching" in captured.err or "No agent found matching" in captured.out


def test_cmd_agent_edit_updates_charter(project_dir, tmp_path, capsys):
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    new_content = (
        "---\n"
        "schema_version: 1\n"
        "role: dev\n"
        'description: "Implementation — writes the code, reviews own PRs."\n'
        "durability: dispatch-only\n"
        "tools: []\n"
        "credentials: []\n"
        "---\n\n"
        "## Instructions\n\nUpdated instructions.\n\n"
        "## Authority & Escalation\n\nUpdated escalation.\n\n"
        "## Workflow Ownership\n\nUpdated ownership.\n"
    )
    charter_file = tmp_path / "new_charter.md"
    charter_file.write_text(new_content)

    agent_cli.cmd_agent_edit(agent_id, str(charter_file))

    content, revision = agent_store.read_charter(agent_id)
    assert revision == 2
    assert content == new_content


def test_cmd_agent_edit_stdin(project_dir, monkeypatch, capsys):
    import io
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    new_content = (
        "---\n"
        "schema_version: 1\n"
        "role: dev\n"
        'description: "New charter from stdin."\n'
        "durability: dispatch-only\n"
        "tools: []\n"
        "credentials: []\n"
        "---\n\n"
        "## Instructions\n\nFrom stdin.\n\n"
        "## Authority & Escalation\n\nFrom stdin.\n\n"
        "## Workflow Ownership\n\nFrom stdin.\n"
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(new_content))
    agent_cli.cmd_agent_edit(agent_id, "-")

    content, revision = agent_store.read_charter(agent_id)
    assert content == new_content
    assert revision == 2


def test_cmd_agent_edit_stale_revision_exits_1(project_dir, tmp_path, monkeypatch, capsys):
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    # cmd_agent_edit reads parent_revision fresh from read_charter() immediately
    # before writing, so it never observes a stale cached revision itself. The
    # only way to exercise its RevisionConflictError handling path is to force
    # the underlying store call to raise it directly, simulating a concurrent
    # writer winning the race between our read and our write.
    def _raise_conflict(*args, **kwargs):
        raise agent_store.RevisionConflictError("concurrent edit detected")

    monkeypatch.setattr(agent_store, "propose_charter_revision", _raise_conflict)

    charter_file = tmp_path / "stale.md"
    charter_file.write_text("stale content")

    with pytest.raises(SystemExit) as exc_info:
        agent_cli.cmd_agent_edit(agent_id, str(charter_file))
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "updated by someone else" in captured.err or "updated by someone else" in captured.out


def test_cmd_agent_edit_rejects_invalid_charter_exits_1(project_dir, tmp_path, capsys):
    from synlynk import agent_cli

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    charter_file = tmp_path / "invalid.md"
    charter_file.write_text("not a valid charter, no frontmatter")

    with pytest.raises(SystemExit) as exc_info:
        agent_cli.cmd_agent_edit(agent_id, str(charter_file))
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "failed validation" in captured.err


def test_cmd_agent_sync_routing_populates_dispatch_routing_for_dev(project_dir, capsys):
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    agent_cli.cmd_agent_sync_routing(agent_id)

    content, revision = agent_store.read_charter(agent_id)
    assert revision == 2
    assert "dispatch_routing:" in content
    captured = capsys.readouterr()
    assert "Synced dispatch_routing" in captured.out


def test_cmd_agent_sync_routing_reports_noop_for_role_without_task_allocation(project_dir, capsys):
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("qa")
    capsys.readouterr()

    agent_cli.cmd_agent_sync_routing(agent_id)

    content, revision = agent_store.read_charter(agent_id)
    assert revision == 1
    captured = capsys.readouterr()
    assert "nothing to sync" in captured.out


def test_cmd_agent_disable_sets_flag(project_dir, capsys):
    from synlynk import agent_cli, agent_store

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    agent_cli.cmd_agent_disable(agent_id)

    entry = next(a for a in agent_store.list_agents() if a["agent_id"] == agent_id)
    assert entry["disabled"] is True


def test_cmd_agent_disable_idempotent(project_dir, capsys):
    from synlynk import agent_cli

    agent_id = agent_cli.cmd_agent_init("dev")
    capsys.readouterr()

    agent_cli.cmd_agent_disable(agent_id)
    capsys.readouterr()
    agent_cli.cmd_agent_disable(agent_id)
    captured = capsys.readouterr()
    assert "already disabled" in captured.out


def test_cmd_agent_disable_unresolvable_exits_1(project_dir, capsys):
    from synlynk import agent_cli

    with pytest.raises(SystemExit) as exc_info:
        agent_cli.cmd_agent_disable("nonexistent")
    assert exc_info.value.code == 1


def test_cli_agent_init_route(project_dir, capsys):
    from synlynk.cli import main

    main(["agent", "init", "dev"])
    captured = capsys.readouterr()
    assert "Created agent" in captured.out


def test_cli_agent_init_rejects_unknown_role(project_dir):
    from synlynk.cli import main

    with pytest.raises(SystemExit):
        main(["agent", "init", "not-a-real-role"])


def test_cli_agent_list_route(project_dir, capsys):
    from synlynk.cli import main

    main(["agent", "init", "dev"])
    capsys.readouterr()
    main(["agent", "list"])
    captured = capsys.readouterr()
    assert "dev" in captured.out


def test_cli_agent_show_route(project_dir, capsys):
    from synlynk.cli import main

    main(["agent", "init", "dev"])
    capsys.readouterr()
    main(["agent", "show", "dev"])
    captured = capsys.readouterr()
    assert "dev" in captured.out


def test_cli_agent_disable_route(project_dir, capsys):
    from synlynk.cli import main

    main(["agent", "init", "dev"])
    capsys.readouterr()
    main(["agent", "disable", "dev"])
    captured = capsys.readouterr()
    assert "Disabled agent" in captured.out


def test_cli_agent_edit_requires_charter_flag(project_dir):
    from synlynk.cli import main

    main(["agent", "init", "dev"])
    with pytest.raises(SystemExit):
        main(["agent", "edit", "dev"])


def test_cli_dispatch_as_agent_resolves_alias(project_dir, monkeypatch, capsys):
    from synlynk.cli import main
    import synlynk.dispatch as dispatch_mod

    main(["agent", "init", "dev"])
    capsys.readouterr()

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["agent"] = agent
        captured["agent_id"] = kwargs.get("agent_id")
        return {"id": "job-1", "pid": 1, "agent": agent}

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr("synlynk.dispatch_agent", fake_dispatch_agent)

    main(["dispatch", "codex", "--task", "do work", "--as-agent", "dev"])

    assert captured["agent"] == "codex"
    assert captured["agent_id"] is not None


def test_cli_dispatch_as_agent_unresolvable_exits_1(project_dir):
    from synlynk.cli import main

    with pytest.raises(SystemExit) as exc_info:
        main(["dispatch", "codex", "--task", "do work", "--as-agent", "nonexistent"])
    assert exc_info.value.code == 1


def test_cli_dispatch_without_agent_infers_from_explicit_role(project_dir, capsys):
    from synlynk.cli import main

    main(["dispatch", "--task", "do work", "--role", "qa", "--dry-run"])
    captured = capsys.readouterr()
    assert "→ qa/claude, worktree full" in captured.out
    assert "agent:        claude" in captured.out


def test_cli_dispatch_as_agent_without_explicit_harness(project_dir, monkeypatch, capsys):
    from synlynk.cli import main
    import synlynk.dispatch as dispatch_mod

    main(["agent", "init", "dev"])
    capsys.readouterr()

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured["agent"] = agent
        return {"id": "job-1", "pid": 1, "agent": agent}

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr("synlynk.dispatch_agent", fake_dispatch_agent)

    main(["dispatch", "--task", "do work", "--as-agent", "dev"])

    assert "agent" in captured


def test_cli_dispatch_infers_review_task_type_for_gh_write(project_dir, monkeypatch, capsys):
    from synlynk.cli import main
    import synlynk.dispatch as dispatch_mod

    captured = {}

    def fake_dispatch_agent(agent, task, **kwargs):
        captured.update(kwargs)
        return {"id": "job-1", "pid": 1, "agent": agent}

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr("synlynk.dispatch_agent", fake_dispatch_agent)

    main([
        "dispatch", "codex", "--task", "Post a GitHub PR review for PR #1164",
    ])
    captured_output = capsys.readouterr()

    assert captured["task_type"] == "review"
    assert captured["gh_write_target_kind"] == "pr"
    assert "inferred task_type=review" in captured_output.out


def test_cli_dispatch_explicit_task_type_and_non_review_gh_write_remain_unchanged(
    project_dir, monkeypatch, capsys
):
    from synlynk.cli import main
    import synlynk.dispatch as dispatch_mod

    calls = []

    def fake_dispatch_agent(agent, task, **kwargs):
        calls.append(kwargs)
        return {"id": "job-1", "pid": 1, "agent": agent}

    monkeypatch.setattr(dispatch_mod, "dispatch_agent", fake_dispatch_agent)
    monkeypatch.setattr("synlynk.dispatch_agent", fake_dispatch_agent)

    main([
        "dispatch", "codex", "--task", "review PR #1164", "--task-type", "review",
        "--requires-gh-write",
    ])
    capsys.readouterr()
    main([
        "dispatch", "codex", "--task", "Close issue #99 as duplicate",
        "--requires-gh-write",
    ])
    capsys.readouterr()

    assert calls[0]["task_type"] == "review"
    assert calls[0]["gh_write_target_kind"] == "pr"
    assert calls[1]["task_type"] is None
    assert calls[1]["gh_write_target_kind"] == "issue"


def test_job_status_propen_ghwrite_jobs_hardcode_pr_open_expectation(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod
    import synlynk as sl

    # The stubbed resolver stands in for provisioning, so seed its story too.
    conn = sl._get_db()
    conn.execute("INSERT INTO stories (story_id) VALUES ('story-test')")
    conn.commit()
    conn.close()

    class FakeProc:
        pid = 1379

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "test-gh-token")
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_bot_login", lambda role: "test-bot")
    real_pkg = dispatch_mod._pkg
    monkeypatch.setattr(dispatch_mod, "_pkg", lambda name, default=None: (
        (lambda *a, **kw: "story-test")
        if name == "resolve_or_create_story_id" else real_pkg(name, default)
    ))

    job = dispatch_mod.dispatch_agent(
        "codex", "open a GitHub PR for the completed fix", force_agent=True,
        requires_gh_write=True, role="dev", issue=1375, gh_write_target_kind="pr",
        skip_preflight=True,
    )

    assert job["gh_write_target"] == "pr:1375"
    assert job["gh_write_expect"] == "pr_open"


def test_job_status_killed_zombie_hardcodes_failure_only_when_gh_write_unverified(
    project_dir, monkeypatch, tmp_path
):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-killed-zombie-ghw"
    worktree = tmp_path / "worktree"
    (worktree / ".git").mkdir(parents=True)
    log_path = str(tmp_path / "job.log")
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, gh_write_target, gh_write_expect) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            job_id, "codex", "open PR", "story-zombie", "running", 999999,
            "2026-09-04T00:00:00", "2026-09-04T00:00:01", log_path, 1,
            "pr:1384", "pr_open",
        ),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a: str(worktree))
    monkeypatch.setattr(jobs_mod, "_reap_zombie_worktree", lambda *a: True)
    monkeypatch.setattr(
        sl,
        "_inspect_worktree_git_state",
        lambda *a, **kw: {
            "has_activity": False,
            "remote_has_activity": True,
            "remote_ref": "origin/dispatch/codex/" + job_id,
            "changed_files": [],
            "remote_files_touched": ["synlynk/jobs.py"],
        },
    )
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda target, expect, **kw: True)

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code, gh_write_verified FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()
    assert row == ("done", 0, "true")


def test_job_status_timed_out_is_finalized_before_exit_marker_gh_write_succeeds(
    project_dir, monkeypatch, tmp_path
):
    """A dead PID must not hide a successful GH write during the exit-file race (#1381)."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-timed-out-ghw"
    log_path = str(tmp_path / "job.log")
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, gh_write_target, gh_write_expect) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            job_id, "codex", "open PR", "story-timeout", "running", 999999,
            "2026-09-04T00:00:00", "2026-09-04T00:00:01", log_path, 1,
            "pr:1381", "pr_open",
        ),
    )
    conn.commit()
    conn.close()

    # The harness has died, but its shell wrapper has not written job.log.exit yet.
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda target, expect, **kw: True)

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code, gh_write_verified FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()
    assert row == ("done", 0, "true")


def test_cli_dispatch_dry_run_as_agent_without_explicit_harness_shows_resolved_agent(project_dir, capsys):
    from synlynk.cli import main

    main(["agent", "init", "qa"])  # qa -> "verifier" -> agy (see _ORG_ROLE_TO_BASELINE_ROLE)
    capsys.readouterr()

    main(["dispatch", "--task", "run the test suite", "--as-agent", "qa", "--dry-run"])
    captured = capsys.readouterr()
    assert "agent:        agy" in captured.out


def test_local_pilot_class_with_explicit_local_fails_closed(project_dir, capsys):
    from synlynk.cli import main

    with pytest.raises(SystemExit) as exc_info:
        main([
            "dispatch", "local", "--task", "summarize a focused test",
            "--task-type", "test", "--local-pilot-class", "test_summary",
            "--scope-paths", "tests/test_local_pilot.py", "--dry-run",
        ])

    assert exc_info.value.code == 1
    assert "--local-pilot-class requires auto-routing" in capsys.readouterr().out


def test_local_pilot_dispatch_binds_frontier_fallback_and_marks_pilot_intent(
    project_dir, monkeypatch, capsys
):
    import synlynk
    from synlynk import dispatch as dispatch_mod
    from synlynk.cli import main

    seen = {}

    def fake_resolve(*_args, **_kwargs):
        return "agy"  # pilot admission denied; use the frontier fallback

    def fake_dispatch(agent, task, **kwargs):
        seen.update(agent=agent, **kwargs)
        return {"id": "job-pilot-denied", "pid": 1234, "status": "running"}

    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_agent", fake_resolve)
    monkeypatch.setattr(dispatch_mod, "take_local_pilot_receipt", lambda: None)
    monkeypatch.setattr(synlynk, "dispatch_agent", fake_dispatch)

    main([
        "dispatch", "--task", "summarize focused test output", "--task-type", "test",
        "--local-pilot-class", "test_summary", "--scope-paths", "tests/test_local_pilot.py",
    ])

    capsys.readouterr()
    assert seen["agent"] == "agy"
    assert seen["force_agent"] is True
    assert seen["local_pilot_requested"] is True
    assert seen["local_pilot_receipt"] is None


def test_local_pilot_review_commands_parse_their_factual_review_inputs():
    """Removing the command surface would make review controls unavailable to operators."""
    from synlynk.cli import build_parser

    parser = build_parser()
    status = parser.parse_args(["local", "pilot", "status", "--json"])
    start = parser.parse_args(["local", "pilot", "review-start", "job-1"])
    record = parser.parse_args(
        ["local", "pilot", "record-review", "job-1", "--reviewer", "grok", "--verdict", "accept", "--rationale", "verified"]
    )

    assert (status.command, status.local_action, status.local_pilot_action, status.json_output) == (
        "local", "pilot", "status", True,
    )
    assert (start.local_pilot_action, start.job_id) == ("review-start", "job-1")
    assert (record.local_pilot_action, record.reviewer, record.verdict, record.rationale) == (
        "record-review", "grok", "accept", "verified",
    )


def test_local_pilot_resume_command_requires_the_two_audit_references():
    """Removing either reference would make an untraceable activation possible."""
    from synlynk.cli import build_parser

    parser = build_parser()
    parsed = parser.parse_args([
        "local", "pilot", "resume", "--remediation-ref", "issue-2342",
        "--verification-ref", "review-2349",
    ])

    assert parsed.local_pilot_action == "resume"
    assert parsed.remediation_ref == "issue-2342"
    assert parsed.verification_ref == "review-2349"
    with pytest.raises(SystemExit):
        parser.parse_args(["local", "pilot", "resume", "--remediation-ref", "issue-2342"])


def test_local_pilot_resume_cli_refuses_noninteractive_confirmation(project_dir, monkeypatch):
    """A piped invocation must not create an authorization or alter the disabled config."""
    import sys
    from synlynk.cli import main

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(ValueError, match="interactive terminal"):
        main([
            "local", "pilot", "resume", "--remediation-ref", "issue-2342",
            "--verification-ref", "review-2349",
        ])

    workspace_path = project_dir / ".synlynk" / "workspace.json"
    workspace = json.loads(workspace_path.read_text()) if workspace_path.exists() else {}
    assert workspace.get("local_pilot", {}).get("enabled") is not True


def test_local_pilot_resume_cli_requires_interactive_output(project_dir, monkeypatch):
    """Redirected output prevents the operator from seeing the required approval summary."""
    import sys
    from synlynk.cli import main

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

    with pytest.raises(ValueError, match="interactive terminal"):
        main([
            "local", "pilot", "resume", "--remediation-ref", "issue-2342",
            "--verification-ref", "review-2349",
        ])


def test_local_pilot_resume_cli_displays_status_and_preflight_before_confirmation(project_dir, monkeypatch, capsys):
    """The confirmation must be informed by the exact current state and preflight receipt."""
    import sys
    from synlynk import local_agent
    from synlynk.cli import main

    sequence = []
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(local_agent, "local_pilot_status", lambda: {"state": {"enabled": False}})

    def fake_resume(_root, _conn, _remediation, _verification, confirm, render):
        render({"result": "passed", "requested_share": .2, "requested_max_concurrent": 1})
        sequence.append("preflight")
        confirm("confirm")
        sequence.append("confirm")
        return {"authorization": {"state": "active"}}

    monkeypatch.setattr(local_agent, "resume_local_pilot", fake_resume)
    monkeypatch.setattr("builtins.input", lambda _: sequence.append("input") or "RESUME LOCAL PILOT")

    main([
        "local", "pilot", "resume", "--remediation-ref", "issue-2342",
        "--verification-ref", "review-2349",
    ])

    output = capsys.readouterr().out
    assert "Current Local pilot status" in output
    assert '"result": "passed"' in output
    assert sequence == ["preflight", "input", "confirm"]


def test_local_pilot_status_cli_reports_live_configured_concurrency(project_dir, capsys):
    """Changing the dispatch concurrency cap must change the operator status view."""
    from synlynk.cli import main

    (project_dir / ".agents").mkdir()
    (project_dir / ".agents" / "local.json").write_text(
        '{"max_concurrent": 3, "models": [{"id": "ornith-test", '
        '"qualification": "qualified"}]}'
    )

    main(["local", "pilot", "status", "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert payload["cohorts"]["historical"] == {
        "accepted": 8,
        "cohort": "historical",
        "eligible": 12,
    }
    assert payload["boundaries"] == {"max_concurrent": 3, "share": 0.2}
    assert payload["state"] == {
        "enabled": False,
        "paused": True,
        "reason": "disabled by configuration",
    }
    assert payload["model"] == {"qualified": True, "selected": "ornith-test"}
    assert payload["proposal_35_eligible"] is False


def test_local_pilot_status_cli_keeps_cohort_denominators_and_operational_mismatches_separate(
    project_dir, monkeypatch, capsys
):
    """A status renderer must not merge cohorts or hide a blocked pilot behind secrets."""
    from synlynk import local_agent
    from synlynk.cli import main

    (project_dir / ".agents").mkdir()
    (project_dir / ".agents" / "local.json").write_text(
        '{"endpoint": "http://127.0.0.1:8000", "max_concurrent": 1, '
        '"models": [{"id": "ornith-test", "qualification": "qualified"}]}'
    )
    (project_dir / ".synlynk" / "workspace.json").write_text(
        '{"local_pilot": {"enabled": false, "pause_reason": "preflight disagreement"}}'
    )
    monkeypatch.setattr(
        local_agent,
        "_health_check",
        lambda *args, **kwargs: {"reachable": False, "status": "unauthenticated", "error": "HTTP 401"},
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    main(["local", "pilot", "status", "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert payload["cohorts"]["historical"] == {
        "accepted": 8,
        "cohort": "historical",
        "eligible": 12,
    }
    assert payload["progress"] == {
        "validation": {"accepted": 0, "required": 5},
        "expansion": {"consecutive_accepted": 0, "required": 10},
    }
    assert payload["boundaries"] == {"max_concurrent": 1, "share": 0.2}
    assert payload["state"] == {"enabled": False, "paused": True, "reason": "preflight disagreement"}
    assert payload["model"] == {"qualified": True, "selected": "ornith-test"}
    assert payload["proposal_35_eligible"] is False
    assert payload["operational"] == {
        "credentials": "missing",
        "endpoint": "unauthenticated",
        "model_qualification": "qualified",
        "reservation": {"max_concurrent": 1, "running": 0, "state": "available"},
        "runner": "unavailable",
    }
    assert "HTTP 401" not in json.dumps(payload)

    main(["local", "pilot", "status"])

    text = capsys.readouterr().out
    assert "Historical evidence: 8/12" in text
    assert "Validation: 0/5 accepted" in text
    assert "Expansion: 0/10 consecutive accepted" in text
    assert "Boundary: 20% cap; 1 concurrent" in text
    assert "Pilot: paused (preflight disagreement)" in text
    assert "Qualified Ornith model: ornith-test" in text
    assert "35% proposal eligible: no" in text
    assert "Operational mismatches: credentials=missing; endpoint=unauthenticated; runner=unavailable" in text


def test_local_pilot_operations_runbook_preserves_human_approval_authority():
    """A merge or evidence threshold must never authorize live Local work by itself."""
    runbook = Path("docs/reference/local-harness-pilot-operations.md").read_text()

    assert "#2342" in runbook
    assert "#2349" in runbook
    assert "Design approval" in runbook
    assert "Operational-resume approval" in runbook
    assert "Expansion approval" in runbook
    assert "35% proposal is never automatic" in runbook
    assert "no live work is authorized by code merge alone" in runbook
    assert "only Nikhil's later operational-resume approval authorizes live samples" in runbook


def test_local_pilot_review_start_cli_prints_the_factual_brief(monkeypatch, capsys):
    """The CLI must expose only the factual review brief returned by its handler."""
    from synlynk import local_agent
    from synlynk.cli import main

    brief = {
        "job_id": "job-brief",
        "reviewer": "grok",
        "selection_reason": "selected grok as highest-ranked eligible frontier reviewer",
        "task_intent": "Summarize test output",
        "expected_factual_claims": ["names failures"],
        "local_answer_log_reference": "logs/job-brief.log",
        "automated_receipt_result": "passed",
    }
    monkeypatch.setattr(local_agent, "start_local_pilot_review", lambda job_id: brief)

    main(["local", "pilot", "review-start", "job-brief"])

    assert json.loads(capsys.readouterr().out) == brief


def test_local_pilot_record_review_cli_records_the_handler_result(monkeypatch, capsys):
    """A selected factual verdict must be passed through the public CLI unchanged."""
    from synlynk import local_agent
    from synlynk.cli import main

    recorded = {"job_id": "job-review", "reviewer_harness": "grok", "quality_verdict": "accepted"}
    monkeypatch.setattr(
        local_agent,
        "record_local_pilot_review",
        lambda job_id, reviewer, verdict, rationale: recorded,
    )

    main([
        "local", "pilot", "record-review", "job-review", "--reviewer", "grok",
        "--verdict", "accept", "--rationale", "claims checked",
    ])

    assert json.loads(capsys.readouterr().out) == recorded


def _seed_selected_local_pilot_review(job_id):
    from synlynk import _get_db
    from synlynk.local_pilot_ledger import (
        ensure_local_pilot_ledger,
        record_admission,
        record_safety_outcome,
        start_local_pilot_review,
    )

    conn = _get_db()
    try:
        ensure_local_pilot_ledger(conn)
        record_admission(conn, {
            "job_id": job_id,
            "cohort": "validation",
            "task_class": "test_summary",
            "task_digest": f"digest-{job_id}",
            "receipt": {"author_harness": "codex", "task_intent": "Check facts"},
        })
        record_safety_outcome(conn, job_id, "passed", "contained", {"safe": True})
        start_local_pilot_review(conn, job_id)
    finally:
        conn.close()


def test_local_pilot_record_review_cli_enforces_selected_once_quality_verdict(project_dir, capsys):
    """The public CLI must enforce the real selected-reviewer and one-verdict rules."""
    from synlynk.cli import main

    _seed_selected_local_pilot_review("job-cli-review")
    main([
        "local", "pilot", "record-review", "job-cli-review", "--reviewer", "grok",
        "--verdict", "accept", "--rationale", "claims checked",
    ])
    assert json.loads(capsys.readouterr().out)["quality_verdict"] == "accepted"

    with pytest.raises(ValueError, match="already recorded"):
        main([
            "local", "pilot", "record-review", "job-cli-review", "--reviewer", "grok",
            "--verdict", "reject", "--rationale", "changed mind",
        ])

    _seed_selected_local_pilot_review("job-cli-unselected")
    with pytest.raises(ValueError, match="selected reviewer"):
        main([
            "local", "pilot", "record-review", "job-cli-unselected", "--reviewer", "claude",
            "--verdict", "accept", "--rationale", "claims checked",
        ])


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (("--reviewer", "claude", "--verdict", "accept", "--rationale", "checked"), "selected reviewer"),
        (("--reviewer", "grok", "--verdict", "reject", "--rationale", "changed mind"), "already recorded"),
    ],
)
def test_local_pilot_record_review_cli_refuses_handler_rejections(monkeypatch, arguments, message):
    """Unselected reviewers and duplicate verdicts must remain visible CLI refusals."""
    from synlynk import local_agent
    from synlynk.cli import main

    def refuse(*_args):
        raise ValueError(f"reviewer is not the {message}")

    monkeypatch.setattr(local_agent, "record_local_pilot_review", refuse)

    with pytest.raises(ValueError, match=message):
        main(["local", "pilot", "record-review", "job-review", *arguments])


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (("--reviewer", "grok", "--verdict", "maybe", "--rationale", "checked"), "invalid choice"),
        (("--reviewer", "grok", "--verdict", "accept"), "--rationale"),
    ],
)
def test_local_pilot_record_review_cli_refuses_invalid_or_incomplete_input(capsys, arguments, expected):
    """Parser validation must refuse unsupported verdicts and a missing rationale."""
    from synlynk.cli import main

    with pytest.raises(SystemExit) as exc_info:
        main(["local", "pilot", "record-review", "job-review", *arguments])

    assert exc_info.value.code == 2
    assert expected in capsys.readouterr().err


def test_cli_dispatch_infers_defaults_and_prints_one_line_preview(project_dir, capsys):
    from synlynk.cli import main

    main(["dispatch", "--task", "implement the CLI plumbing for issue #1976", "--dry-run"])
    captured = capsys.readouterr()

    assert "→ dev/codex, worktree full, permissions scoped" in captured.out
    assert "agent:        codex" in captured.out


def test_cli_dispatch_explicit_harness_remains_an_override(project_dir, capsys):
    from synlynk.cli import main

    main(["dispatch", "claude", "--task", "implement a small fix", "--dry-run"])
    captured = capsys.readouterr()

    assert "→ dev/claude, worktree full" in captured.out
    assert "agent:        claude" in captured.out


def _docs_keep_readme_synchronized_readme(
    root,
    version,
    test_count=None,
    extra="",
    stale_commands=False,
    test_wording="collected",
):
    from scripts.generate_command_docs import render_readme_section

    commands_md = root / "docs" / "reference" / "commands.md"
    commands_md.parent.mkdir(parents=True, exist_ok=True)
    from scripts.generate_command_docs import render_reference_doc

    commands_md.write_text(render_reference_doc())
    import json
    website_data_dir = root / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True, exist_ok=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": version}))
    section = (
        "<!-- commands:start -->\n\n- `synlynk init`\n\n<!-- commands:end -->"
        if stale_commands
        else render_readme_section()
    )
    test_badge = ""
    test_prose = ""
    if test_count is not None:
        test_badge = (
            f'  <a href="https://github.com/nikhilsoman/synlynk">'
            f'<img src="https://img.shields.io/badge/tests-{test_count}%20{test_wording}-brightgreen" '
            f'alt="Tests"></a>\n'
        )
        test_prose = f" {test_count} tests {test_wording}."
    (root / "README.md").write_text(
        f"""<p align="center">
{test_badge}  <a href="https://github.com/nikhilsoman/synlynk"><img src="https://img.shields.io/badge/version-{version}-blue" alt="Version"></a>
</p>

**v{version}:** Named release summary covering the README consistency gate.{test_prose}

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/nikhilsoman/synlynk/main/install.sh | sh
python3 bin/synlynk.py --help
```

## Commands

{section}

{extra}
"""
    )


def test_docs_keep_readme_synchronized_during_named_releases_flags_stale_version_and_test_count(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(tmp_path, "0.12.0", test_count=1140)
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=2316
    )
    by_check = {item.check: item.message for item in findings}
    test_count_blob = " ".join(
        item.message for item in findings if item.check == "test_count"
    )
    assert "version" in by_check
    assert "0.12.0" in by_check["version"]
    assert "0.18.0" in by_check["version"]
    assert "test_count" in by_check
    assert "1140" in test_count_blob
    assert "2316" in test_count_blob
    assert "not pass/fail" in test_count_blob or "collect-only" in test_count_blob


def test_docs_keep_readme_synchronized_during_named_releases_handles_planned_vs_shipped_commands(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path,
        "0.18.0",
        extra=(
            "Coming soon: `synlynk teleport` will ship in a later release.\n"
            "Use `synlynk teleport` today for faster clones.\n"
        ),
    )
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=0
    )
    command_findings = [item for item in findings if item.check == "commands"]
    assert command_findings, findings
    assert any("teleport" in item.message for item in command_findings)
    # The planned line must not be the only/extra failure — unmarked shipped claim is.
    assert all("coming soon" not in item.message.lower() for item in command_findings)


def test_docs_keep_readme_synchronized_during_named_releases_ignores_ordinary_prose(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path,
        "0.18.0",
        extra=(
            "synlynk is a Python CLI that turns your terminal into a hybrid workgroup.\n"
            "1. **Install synlynk globally:**\n"
            "If you installed synlynk before 2026-07, here's what's new.\n"
        ),
    )
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=0
    )
    command_findings = [item for item in findings if item.check == "commands"]
    assert command_findings == []
    joined = " ".join(item.message for item in findings)
    assert "is a Python CLI" not in joined
    assert "globally" not in joined
    assert "before" not in joined


def test_docs_keep_readme_synchronized_during_named_releases_normalizes_relative_root(
    tmp_path, monkeypatch
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path,
        "0.18.0",
        extra="See [CONTRIBUTING.md](CONTRIBUTING.md).\n",
    )
    (tmp_path / "CONTRIBUTING.md").write_text("# Contribute\n")
    monkeypatch.chdir(tmp_path)
    findings = validate_readme_for_release(".", "0.18.0", collected_test_count=0)
    assert not any("escapes repo" in item.message for item in findings)
    assert not any("missing path: CONTRIBUTING.md" in item.message for item in findings)


def test_docs_keep_readme_synchronized_during_named_releases_allows_github_relative_routes(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path,
        "0.18.0",
        extra=(
            "See the [Discussions](../../discussions) tab.\n"
            "Do not follow [escaped](../outside.md).\n"
        ),
    )
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=0
    )
    link_messages = [item.message for item in findings if item.check == "links"]
    assert not any("../../discussions" in msg for msg in link_messages)
    assert any("escapes repo root: ../outside.md" in msg for msg in link_messages)


def test_docs_keep_readme_synchronized_during_named_releases_rejects_passing_without_verified_run(
    tmp_path,
):
    from synlynk.release_readme import (
        format_readme_check_report,
        validate_readme_for_release,
    )

    _docs_keep_readme_synchronized_readme(
        tmp_path, "0.18.0", test_count=12, test_wording="passing"
    )
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=12
    )
    test_count_findings = [item for item in findings if item.check == "test_count"]
    assert test_count_findings, findings
    assert len(test_count_findings) == 1
    blob = " ".join(item.message for item in test_count_findings)
    assert "12" in blob
    assert "passing" in blob.lower()
    assert "collect-only" in blob
    report = format_readme_check_report(findings, "0.18.0")
    assert "pytest --collect-only" in report
    assert "passing" in report.lower()
    assert "[x] collected test count" not in report


def test_docs_keep_readme_synchronized_during_named_releases_accepts_collected_wording(
    tmp_path,
):
    from synlynk.release_readme import (
        format_readme_check_report,
        validate_readme_for_release,
    )

    _docs_keep_readme_synchronized_readme(
        tmp_path, "0.18.0", test_count=12, test_wording="collected"
    )
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=12
    )
    assert findings == []
    report = format_readme_check_report(findings, "0.18.0")
    assert "pytest --collect-only" in report
    assert "[x] collected test count" in report


def test_docs_keep_readme_synchronized_during_named_releases_accepts_verified_passing(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path, "0.18.0", test_count=12, test_wording="passing"
    )
    findings = validate_readme_for_release(
        str(tmp_path),
        "0.18.0",
        collected_test_count=12,
        verified_passing_count=12,
    )
    assert not any(item.check == "test_count" for item in findings), findings


def test_docs_keep_readme_synchronized_during_named_releases_rejects_stale_verified_passing(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path, "0.18.0", test_count=12, test_wording="passing"
    )
    findings = validate_readme_for_release(
        str(tmp_path),
        "0.18.0",
        collected_test_count=12,
        verified_passing_count=11,
    )
    blob = " ".join(item.message for item in findings if item.check == "test_count")
    assert "12" in blob
    assert "11" in blob
    assert "passing" in blob.lower()


def test_docs_keep_readme_synchronized_during_named_releases_records_waiver_not_version(
    tmp_path,
):
    from synlynk.release_readme import (
        format_readme_check_report,
        parse_waivers,
        validate_readme_for_release,
    )

    _docs_keep_readme_synchronized_readme(tmp_path, "0.12.0", test_count=1140)
    waivers = parse_waivers(
        ["test_count=collect unavailable in this environment", "version=leave badge"]
    )
    findings = validate_readme_for_release(
        str(tmp_path),
        "0.18.0",
        collected_test_count=2316,
        waivers=waivers,
    )
    assert any(item.check == "version" for item in findings)
    assert not any(item.check == "test_count" for item in findings)
    report = format_readme_check_report(findings, "0.18.0", waivers=waivers)
    assert "collect unavailable in this environment" in report
    assert "[waived]" in report
    assert "version cannot be waived" in report


def test_docs_keep_readme_synchronized_during_named_releases_blocks_release_cut(
    tmp_path, monkeypatch
):
    from synlynk import cmd_release

    (tmp_path / "VERSION").write_text("0.10.0\n")
    monkeypatch.chdir(tmp_path)
    _docs_keep_readme_synchronized_readme(tmp_path, "0.12.0", test_count=1140)
    monkeypatch.setattr("subprocess.check_output", lambda *a, **k: b"")
    with pytest.raises(RuntimeError, match="README is not synchronized"):
        cmd_release(dry_run=False, role="pm")
    assert (tmp_path / "VERSION").read_text().strip() == "0.10.0"


def test_docs_keep_readme_synchronized_during_named_releases_check_docs_flag(
    tmp_path, monkeypatch
):
    from synlynk.cli import build_parser, main

    parser = build_parser()
    args = parser.parse_args(
        ["release", "--check-docs", "--waive", "test_count=manual recount pending"]
    )
    assert args.check_docs is True
    assert args.waive == ["test_count=manual recount pending"]

    (tmp_path / "VERSION").write_text("0.18.0\n")
    monkeypatch.chdir(tmp_path)
    _docs_keep_readme_synchronized_readme(tmp_path, "0.12.0")
    with pytest.raises(SystemExit) as exc:
        main(["release", "--check-docs"])
    assert exc.value.code == 1
    assert (tmp_path / "VERSION").read_text().strip() == "0.18.0"


def test_docs_keep_readme_synchronized_during_named_releases_passes_when_in_sync(
    tmp_path,
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(tmp_path, "0.18.0", test_count=12)
    findings = validate_readme_for_release(
        str(tmp_path), "0.18.0", collected_test_count=12
    )
    assert findings == []


def test_docs_keep_readme_synchronized_during_named_releases_real_readme_patterns(
    tmp_path, monkeypatch
):
    from synlynk.release_readme import validate_readme_for_release

    _docs_keep_readme_synchronized_readme(
        tmp_path,
        "0.18.0",
        test_count=2346,
        extra=(
            "synlynk is a Python CLI that turns your terminal into a hybrid workgroup.\n"
            "1. **Install synlynk globally:**\n"
            "See the [Discussions](../../discussions) tab.\n"
        ),
    )
    monkeypatch.chdir(tmp_path)
    findings = validate_readme_for_release(
        ".", "0.18.0", collected_test_count=9999
    )
    by_check = {}
    for item in findings:
        by_check.setdefault(item.check, []).append(item.message)
    assert by_check.get("version", []) == []
    test_count_blob = " ".join(by_check.get("test_count", []))
    assert "2346" in test_count_blob
    assert "9999" in test_count_blob
    assert "collect-only" in test_count_blob or "collected" in test_count_blob.lower()
    command_blob = " ".join(by_check.get("commands", []))
    assert "is a Python CLI" not in command_blob
    assert "globally" not in command_blob
    link_blob = " ".join(by_check.get("links", []))
    assert "escapes repo" not in link_blob
    assert "../../discussions" not in link_blob


def test_fix_1250_dispatch_job_summaries_silently_report_zero_files_touched(
    git_worktree_repo, monkeypatch, tmp_path
):
    import synlynk as sl
    from synlynk.dispatch import _job_worktree_details, _worktree_files_touched
    from tests.test_agy_dispatch_fix import _dispatch_git_worktree_job, _commit_worktree_files

    path, branch = _job_worktree_details("job-test1250", "codex")
    assert os.path.isabs(path)

    job = _dispatch_git_worktree_job(monkeypatch)
    _commit_worktree_files(job["worktree_path"], {"touched.txt": "content\n"}, "touch file")

    monkeypatch.chdir(tmp_path)
    assert os.path.isabs(job["worktree_path"])
    assert _worktree_files_touched(job["worktree_path"]) == ["touched.txt"]


def test_job_lifecycle_epic_fix_didnt_cover_the_daemon_missing_sentinel_uses_git_truth(
    project_dir, tmp_path, monkeypatch
):
    """Daemon reconciliation preserves the CLI path's failed_unverified result."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    worktree = tmp_path / "daemon-worktree"
    (worktree / ".git").mkdir(parents=True)
    job_id = "daemon-gtv-missing-sentinel"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (job_id, "codex", "task", "running", 99999999, "2026-09-04T00:00:00",
         "2026-09-04T00:00:01", str(tmp_path / "missing.log"), str(worktree),
         "dispatch/codex/" + job_id),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(
        sl, "_inspect_worktree_git_state",
        lambda *args, **kwargs: {
            "has_activity": True, "remote_has_activity": False,
            "changed_files": ["synlynk/jobs.py"],
        },
    )
    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    conn.close()
    assert row == ("failed_unverified", None)


def test_job_lifecycle_epic_fix_didnt_cover_the_daemon_dispatch_isolated_worktree(
    project_dir, monkeypatch
):
    """Daemon dispatch passes its newly-created worktree as subprocess cwd."""
    import synlynk as sl
    captured = {}

    class FakeProc:
        pid = 12345

        def poll(self):
            return None

    def fake_popen(*args, **kwargs):
        captured["cwd"] = kwargs["cwd"]
        return FakeProc()

    monkeypatch.setattr("subprocess.Popen", fake_popen)
    job = sl.dispatch_agent("claude", "daemon isolation task", skip_preflight=True)
    assert captured["cwd"] == job["worktree_path"]

    conn = sl._get_db()
    row = conn.execute(
        "SELECT worktree_path, worktree_branch FROM daemon_jobs WHERE job_id=?",
        (job["id"],),
    ).fetchone()
    conn.close()
    assert row == (job["worktree_path"], job["worktree_branch"])


def test_job_lifecycle_epic_fix_didnt_cover_the_daemon_summary_uses_touched_files(
    project_dir, tmp_path, monkeypatch
):
    """Daemon completion summaries report the real worktree diff."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "daemon-files-touched"
    worktree = tmp_path / "daemon-worktree-files"
    (worktree / ".git").mkdir(parents=True)
    log_path = tmp_path / "daemon-files.log"
    log_path.write_text("Input tokens: 1 Output tokens: 1\n")
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (job_id, "codex", "task", "running", 99999998, "2026-09-04T00:00:00",
         "2026-09-04T00:00:01", str(log_path), str(worktree), "dispatch/codex/" + job_id),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *a, **k: {
        "has_activity": True, "remote_has_activity": False,
        "changed_files": [],
    })
    monkeypatch.setattr(sl, "_worktree_files_touched", lambda path, base_sha=None: ["real-change.py"])
    captured = {}
    monkeypatch.setattr(sl, "_write_job_summary", lambda *args, **kwargs: captured.update({"files": args[8]}) or "")
    jobs_mod._reconcile_daemon_jobs()
    assert captured["files"] == ["real-change.py"]


def test_agy_headless_parity_pass_printtimeout_review(project_dir, monkeypatch):
    import synlynk.dispatch as dispatch_mod

    recorded_shell = []

    def fake_popen(cmd, *args, **kwargs):
        if cmd and cmd[0] == "sh":
            recorded_shell.append(cmd[2])
        return type("DummyProc", (), {"pid": 9999})()

    monkeypatch.setattr(dispatch_mod.subprocess, "Popen", fake_popen)

    dispatch_mod.dispatch_agent(
        agent="agy",
        task="Audit codebase without write access",
        task_type="review",
        skip_preflight=True,
        context_mode="none",
    )

    assert len(recorded_shell) == 1
    assert "--print-timeout 10m0s" in recorded_shell[0]
    assert "--mode plan" in recorded_shell[0]


def test_dispatch_cli_force_harness_and_deprecated_force_agent():
    from synlynk.cli import build_parser

    parser = build_parser()
    args1 = parser.parse_args(["dispatch", "codex", "--task", "test", "--force-harness"])
    assert args1.force_agent is True

    args2 = parser.parse_args(["dispatch", "codex", "--task", "test", "--force-agent"])
    assert args2.force_agent is True


def test_jobs_handoff_cli_to_harness():
    from synlynk.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["jobs", "handoff", "job-12345", "--to-harness", "codex"])
    assert args.to_agent == "codex"


def test_warn_deprecated_harness_flags(capsys):
    from synlynk.cli import _warn_deprecated_harness_flag

    _warn_deprecated_harness_flag(["synlynk", "quota", "--agent", "codex"])
    captured = capsys.readouterr()
    assert "warning: --agent is deprecated, use --harness instead" in captured.err

    _warn_deprecated_harness_flag(["synlynk", "dispatch", "codex", "--task", "t", "--force-agent"])
    captured = capsys.readouterr()
    assert "warning: --force-agent is deprecated, use --force-harness instead" in captured.err

    _warn_deprecated_harness_flag(["synlynk", "jobs", "handoff", "j1", "--to-agent", "codex"])
    captured = capsys.readouterr()
    assert "warning: --to-agent is deprecated, use --to-harness instead" in captured.err


def test_dispatch_and_jobs_handoff_cli_warn_deprecated_flags(monkeypatch, capsys):
    import synlynk
    import synlynk.cli as cli

    monkeypatch.setattr(synlynk, "dispatch_agent", lambda *a, **k: {"id": "j1", "pid": 1234})
    monkeypatch.setattr(synlynk, "_reconcile_jobs", lambda: None)
    cli.main(["dispatch", "codex", "--task", "t", "--force-agent", "--skip-preflight"])
    captured = capsys.readouterr()
    assert "warning: --force-agent is deprecated, use --force-harness instead" in captured.err

    monkeypatch.setattr(synlynk, "cmd_jobs_handoff", lambda *a, **k: None)
    cli.main(["jobs", "handoff", "job-123", "--to-agent", "codex"])
    captured = capsys.readouterr()
    assert "warning: --to-agent is deprecated, use --to-harness instead" in captured.err


def test_harness_config_and_listing_with_harnesses_dir(tmp_path, monkeypatch, capsys):
    import json
    import synlynk
    from synlynk.support_engineer import cmd_harness_list, cmd_agent_list

    monkeypatch.chdir(tmp_path)
    harnesses_dir = tmp_path / ".harnesses"
    harnesses_dir.mkdir()
    (harnesses_dir / "codex.json").write_text(json.dumps({"harness": "codex", "model": "codex-test"}))

    cfg = synlynk._load_agent_config("codex")
    assert cfg["harness"] == "codex"
    assert cfg["model"] == "codex-test"

    dummy_cursor = type("DummyCursor", (), {"fetchone": lambda self: None})()
    dummy_db = type("DummyDB", (), {"execute": lambda self, *a, **k: dummy_cursor, "close": lambda self: None})()
    package_functions = {"_get_db": lambda: dummy_db, "resolve_fleet": lambda: {}}
    monkeypatch.setattr(synlynk.support_engineer, "_pkg", package_functions.__getitem__)
    cmd_harness_list()
    captured = capsys.readouterr()
    assert "codex" in captured.out

    assert cmd_agent_list is cmd_harness_list
    assert synlynk.cmd_harness_add is synlynk.cmd_agent_add
    assert synlynk.cmd_harness_configure is synlynk.cmd_agent_configure


def test_featdoctor_add_tc9_insandbox_ghwrite_cap(monkeypatch):
    import synlynk
    monkeypatch.setattr("shutil.which", lambda bin_name: "/usr/local/bin/claude")
    monkeypatch.setattr(synlynk.probe, "_run_tc6", lambda *a, **k: {"passed": True, "error": "", "output": "ok"})
    res = synlynk._run_tc9("claude")
    assert res["passed"] is True
    assert res["can_gh_write"] is True


def test_manifest_auth_prevent_dropped_oauth_codes_in_manifest_callback_server():
    """gh:#906 — two callback requests landing before wait_for_code() is
    called must both be queued, not have the second one silently dropped."""
    import threading
    from urllib.request import urlopen

    import synlynk.team as team_mod

    port, wait_for_code, shutdown = team_mod._run_manifest_callback_server(
        timeout_seconds=5
    )
    try:
        barrier = threading.Barrier(2)
        results = {}

        def fire(code, key):
            barrier.wait(timeout=5)
            with urlopen(
                f"http://127.0.0.1:{port}/callback?code={code}", timeout=5
            ) as resp:
                results[key] = resp.status

        t1 = threading.Thread(target=fire, args=("code-one", "t1"))
        t2 = threading.Thread(target=fire, args=("code-two", "t2"))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        assert results.get("t1") == 200
        assert results.get("t2") == 200

        first = wait_for_code()
        second = wait_for_code()
        assert {first, second} == {"code-one", "code-two"}
    finally:
        shutdown()


def test_investigate_rootcause_costtoken_bloat_on_jobcf837848_and_add_costratio_sentinel_guard_1073(tmp_path):
    """Investigate issue #1073: Root-cause anomalous cost and token bloat on job-cf837848
    ($5.26 / 7.6M input tokens on issue #1068).
    Verifies Sentinel pattern detection for anomalous token-per-file ratio and cost inflation.
    """
    import synlynk
    from synlynk.sentinel import check_token_bloat, _read_sentinel_alerts

    sentinel_file = tmp_path / "sentinel.md"

    # 1. Verify direct invocation of sentinel check with job-cf837848 metrics
    alerts = synlynk.check_token_bloat(
        in_tokens=7_600_000,
        out_tokens=50_000,
        cost_usd=5.26,
        files_touched=0,
        job_id="job-cf837848",
        agent="codex",
        sentinel_path=str(sentinel_file),
    )

    assert len(alerts) == 2
    alert_codes = [a["code"] for a in alerts]
    assert "TOKEN_BLOAT" in alert_codes
    assert "COST_INFLATION" in alert_codes

    # 2. Verify alert content in sentinel.md
    raw_alerts = sentinel_file.read_text()
    assert "TOKEN_BLOAT" in raw_alerts
    assert "COST_INFLATION" in raw_alerts
    assert "job-cf837848" in raw_alerts
    assert "7,650,000 tokens" in raw_alerts
    assert "0 files touched" in raw_alerts
    assert "$5.26" in raw_alerts

    # 3. Verify ratio check with files touched > 0
    alerts_ratio = check_token_bloat(
        in_tokens=1_200_000,
        out_tokens=10_000,
        cost_usd=1.50,
        files_touched=1,
        job_id="job-ratio-test",
        agent="agy",
        sentinel_path=str(sentinel_file),
    )
    assert any(a["code"] == "TOKEN_BLOAT" and "1,210,000 tok/file" in a["message"] for a in alerts_ratio)


def test_featmarketing_implement_living_docs_sync(tmp_path, monkeypatch):
    from synlynk.marketing import (
        validate_blog_post_frontmatter,
        extract_social_changelog_snippets,
        update_blog_index,
    )
    from synlynk.media import cmd_media_generate, generate_svg_diagram, generate_og_card
    from synlynk.taxonomy import COMMAND_TAXONOMY

    # 1. Frontmatter validation
    blog_file = tmp_path / "164-pr1347-autonomous-growth-engine.md"
    blog_file.write_text("""---
title: "PR #1347 — Autonomous Growth & Marketing Engine"
author: "Agy (Gemini)"
date: "2026-09-02"
pr: "#1347"
version: "0.19.0"
tags: ["growth", "marketing", "automation"]
---

## What This PR Shipped
- Implemented YAML schema validation for blog post frontmatter.
- Integrated automated command docs generation into instructions update.
- Added SVG diagram and OpenGraph preview card generator.
""", encoding="utf-8")

    meta = validate_blog_post_frontmatter(blog_file)
    assert meta["title"] == "PR #1347 — Autonomous Growth & Marketing Engine"
    assert meta["author"] == "Agy (Gemini)"
    assert meta["version"] == "0.19.0"
    assert meta["tags"] == ["growth", "marketing", "automation"]

    # 2. Social snippet extraction
    draft_path = tmp_path / ".synlynk" / "social_drafts.json"
    draft = extract_social_changelog_snippets(blog_file, output_path=draft_path)
    assert draft["pr"] == "#1347"
    assert "#growth" in draft["tweet"]
    assert "### v0.19.0" in draft["changelog"]
    assert draft_path.exists()

    # 3. Media asset generation
    media_dir = tmp_path / "media"
    results = cmd_media_generate(media_type="all", title="Marketing Engine", output=str(media_dir))
    assert "diagram" in results
    assert "og_card" in results

    # 4. Taxonomy & Command Surface verification
    media_entries = [e for e in COMMAND_TAXONOMY if e["command"] == "media generate"]
    assert len(media_entries) == 1
    assert media_entries[0]["governs_stage"] == "sustain"


def test_feat_pm_autonomous_backlog_triaging__story_c70350f9(tmp_path, monkeypatch, capsys):
    from unittest.mock import patch, MagicMock
    import synlynk
    from synlynk.backlog import (
        fetch_open_github_issues,
        is_duplicate_issue,
        synthesize_story_from_issue,
        ingest_backlog,
        triage_backlog,
        auto_promote_backlog,
    )
    from synlynk.db import _migrate_db
    from synlynk.taxonomy import COMMAND_TAXONOMY
    from synlynk.cli import main

    # 1. Verify schema migration creates backlog_items table
    db_file = tmp_path / "test_state.db"
    conn = sqlite3.connect(str(db_file))
    _migrate_db(conn)

    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='backlog_items'")
    assert cursor.fetchone() is not None

    monkeypatch.setattr("synlynk.backlog._get_connection", lambda db_conn=None: conn)

    # 2. Verify issue synthesis (role, tier, criteria, goal mapping)
    issue_mock = {
        "number": 1340,
        "title": "PM Autonomous Backlog Triaging & Story Formation Engine",
        "body": "Operationalize PM backlog triage.\n\n- [ ] Ingest open issues\n- [ ] Synthesize acceptance criteria\n- [ ] Auto-promote to ready stories",
        "labels": [{"name": "role:pm"}],
        "author": {"login": "nikhilsoman"},
    }
    story = synthesize_story_from_issue(issue_mock, db_conn=conn)
    assert story["role"] == "pm"
    assert story["complexity_tier"] in (2, 3)
    assert story["goal_id"] == "goal-6733bbf1"
    assert len(story["acceptance_criteria"]) >= 3
    assert "Ingest open issues" in story["acceptance_criteria"][0]

    # 3. Verify deduplication against state.db and closed PRs
    mock_issues = [
        issue_mock,
        {
            "number": 1341,
            "title": "Ephemeral Swarm Execution Infrastructure Drivers",
            "body": "Fly.io and Kubernetes ephemeral job pods",
            "labels": [{"name": "role:dev"}],
            "author": {"login": "nikhilsoman"},
        },
    ]

    with patch("synlynk.backlog.fetch_open_github_issues", return_value=mock_issues):
        with patch("synlynk.backlog.is_duplicate_issue", return_value=(False, "")):
            # Ingest
            res = ingest_backlog(db_conn=conn)
            assert res["fetched"] == 2
            assert res["ingested"] == 2

            # Duplicate check
            is_dup, _ = is_duplicate_issue(issue_mock, db_conn=conn, check_closed_prs=False)
            assert is_dup is True

    # 4. Verify triage and auto-promotion to state.db stories and goal_contributions
    triaged = triage_backlog(auto_promote=False, db_conn=conn)
    assert len(triaged) == 2
    assert all(t["status"] == "triaged" for t in triaged)

    promoted = auto_promote_backlog(db_conn=conn, min_tier=1)
    assert len(promoted) == 2
    for p in promoted:
        assert p["story_id"].startswith("story-")
        story_in_db = conn.execute(
            "SELECT story_id, title, role, readiness, status FROM stories WHERE story_id = ?",
            (p["story_id"],),
        ).fetchone()
        assert story_in_db is not None
        assert story_in_db[3] == "ready"
        assert story_in_db[4] == "open"

    # 5. Verify CLI subcommands (ingest, triage, auto-promote)
    with patch("synlynk.backlog.fetch_open_github_issues", return_value=[]):
        main(["backlog", "ingest"])
        out = capsys.readouterr().out
        assert "Ingested 0 backlog items" in out

        main(["backlog", "triage"])
        out = capsys.readouterr().out
        assert "No pending backlog items to triage" in out

        main(["backlog", "auto-promote"])
        out = capsys.readouterr().out
        assert "No backlog items eligible for auto-promotion" in out

    # 6. Verify taxonomy registration
    cmds = {e["command"] for e in COMMAND_TAXONOMY}
    assert "backlog ingest" in cmds
    assert "backlog triage" in cmds
    assert "backlog auto-promote" in cmds


def test_featonboarding_implement_zerorisk_dirty_worktree_and_first_win__story_7a81f33f(tmp_path, monkeypatch, capsys):
    """Verify zero-risk onboarding dirty-tree safety guard, streamlined wizard init, and first-win PR remediation."""
    import time
    from unittest.mock import MagicMock
    from synlynk.wizard import guard_dirty_worktree, cmd_wizard_init
    from synlynk.launch import find_top_scan_finding, dispatch_first_win_remediation, prompt_first_win_remediation

    # 1. Verify dirty-tree safety guard creates backup tar.gz and git stash
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True, capture_output=True)
    base_file = tmp_path / "README.md"
    base_file.write_text("# Project\n")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=tmp_path, check=True, capture_output=True)

    # Introduce dirty and untracked changes
    base_file.write_text("# Project - dirty state\n")
    (tmp_path / "dirty.py").write_text("print('dirty')\n")

    guard_res = guard_dirty_worktree(repo_dir=str(tmp_path))
    assert guard_res is not None
    assert guard_res.dirty is True
    assert guard_res.stash_created is True
    assert os.path.exists(guard_res.backup_path)
    assert ".synlynk/backups/init-" in guard_res.backup_path

    # 2. Verify streamlined cmd_wizard_init (<5s, 8 charters, probes, backlog ingest)
    monkeypatch.setattr(
        "synlynk.scan._detect_harnesses_on_path",
        lambda *a, **kw: [{"name": "claude", "cli": "claude", "version": "1.0", "path": "/bin/claude"}]
    )
    monkeypatch.setattr(
        "synlynk.backlog.ingest_backlog",
        lambda *a, **kw: {"ingested": 4, "fetched": 4, "duplicates": 0}
    )

    t0 = time.time()
    init_res = cmd_wizard_init(
        repo_dir=str(tmp_path),
        dry_run=False,
        sync_github=True,
        prompt_remediation=False,
    )
    t_elapsed = time.time() - t0

    assert t_elapsed < 5.0
    assert init_res["elapsed_seconds"] < 5.0
    assert len(init_res["charters_provisioned"]) == len(SEED_CHARTERS)
    assert "dev" in init_res["charters_provisioned"]
    assert "qa" in init_res["charters_provisioned"]
    assert "pm" in init_res["charters_provisioned"]

    # Verify standard charters minted in .synlynk/agents/
    agents_dir = tmp_path / ".synlynk" / "agents"
    assert agents_dir.exists()
    for role in ["dev", "qa", "pm", "architect", "tpm", "designer", "marketing", "synlynk-bot"]:
        cf = agents_dir / f"{role}.md"
        assert cf.exists()
        assert f"role: {role}" in cf.read_text()

    # Verify backlog ingest auto-invoked
    assert init_res["backlog_ingest"]["ingested"] == 4

    # 3. Verify First-Win top finding discovery and PR dispatch
    finding = find_top_scan_finding(repo_dir=str(tmp_path))
    assert finding is not None
    assert "title" in finding
    assert "description" in finding

    mock_dispatch = MagicMock(return_value={"job_id": "job-fw-test"})
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", mock_dispatch)

    remed_res = dispatch_first_win_remediation(finding=finding, repo_dir=str(tmp_path))
    assert remed_res["status"] == "dispatched"
    assert remed_res["job_id"] == "job-fw-test"
    mock_dispatch.assert_called_once()
    _, kw = mock_dispatch.call_args
    assert kw.get("requires_gh_write") is True


def test_vizor_and_daemon_http_servers_have_zero_unauthenticated_access_blocked(
    project_dir, daemon_workspace_root
):
    """gh#355: local HTTP write/read surfaces require X-Synlynk-Token."""
    import inspect
    import json
    from unittest.mock import patch

    import synlynk
    from synlynk.local_http_auth import TOKEN_HEADER, ensure_local_token
    from synlynk.viz import VizorHandler
    from tests.test_synlynk import _invoke_daemon_handler
    from tests.test_viz_serve import _make_handler

    body = json.dumps({"agent": "codex", "task": "billable dispatch"}).encode()
    status, _, _, _ = _invoke_daemon_handler(
        project_dir,
        "POST",
        "/dispatch",
        body=body,
        headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
        authenticate=False,
    )
    assert status == 401
    conn = synlynk._get_db()
    assert conn.execute("SELECT COUNT(*) FROM daemon_jobs").fetchone()[0] == 0
    conn.close()

    status, _, _, _ = _invoke_daemon_handler(
        project_dir,
        "POST",
        "/dispatch",
        body=body,
        headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
    )
    assert status == 200

    os.makedirs(".synlynk/viz-cache", exist_ok=True)
    handler = _make_handler(body, path="/dispatch", authenticate=False)
    with patch.object(VizorHandler, "_handle_dispatch") as mock_dispatch:
        VizorHandler.do_POST(handler)
        mock_dispatch.assert_not_called()
    assert handler.errors == [(401, "unauthorized")]

    handler = _make_handler(body, path="/dispatch")
    with patch.object(
        VizorHandler,
        "_handle_dispatch",
        return_value={"ok": True, "message": "", "job_id": "job-1"},
    ) as mock_dispatch:
        VizorHandler.do_POST(handler)
        mock_dispatch.assert_called_once()
    assert handler.responses == [200]

    from synlynk.local_http_auth import http_token_path

    token = ensure_local_token()
    token_path = http_token_path()
    assert os.path.isfile(token_path)
    assert (os.stat(token_path).st_mode & 0o777) == 0o600
    assert token
    src = inspect.getsource(VizorHandler._send_json_ok)
    assert "Access-Control-Allow-Origin" not in src
    assert TOKEN_HEADER == "X-Synlynk-Token"


def test_daemon_child_main_holds_start_lock_and_mints_http_token_before_server(
    project_dir, monkeypatch, daemon_workspace_root
):
    """gh:#355 + gh:#349: lifetime lock, auth token, then HTTP bind — no deadlock."""
    import synlynk.daemon as daemon_mod
    import synlynk.local_http_auth as http_auth

    constructed = []

    class FakeHTTPServer:
        allow_reuse_address = True

        def __init__(self, server_address, RequestHandlerClass, bind_and_activate=True):
            constructed.append(server_address)
            self.server_address = server_address
            self.RequestHandlerClass = RequestHandlerClass

        def serve_forever(self, poll_interval=0.5):
            return

        def server_close(self):
            return

    monkeypatch.setattr(daemon_mod.http.server, "HTTPServer", FakeHTTPServer)
    monkeypatch.setattr(
        daemon_mod.SynlynkDaemon, "_refresh_github_tokens", lambda self: None
    )
    def _exit_loop(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(daemon_mod.time, "sleep", _exit_loop)
    monkeypatch.setattr(os, "getpid", lambda: 515151)

    with pytest.raises(KeyboardInterrupt):
        daemon_mod._synlynk_daemon_child_main()

    assert constructed == [("127.0.0.1", daemon_mod.SynlynkDaemon.HTTP_PORT)]
    token_path = http_auth.http_token_path()
    assert os.path.isfile(token_path)
    assert (os.stat(token_path).st_mode & 0o777) == 0o600
    lock_path = os.path.join(str(project_dir), ".synlynk", "daemon.pid.lock")
    assert os.path.isfile(lock_path)
    still_exclusive = daemon_mod._try_acquire_daemon_lock(lock_path, blocking=False)
    assert still_exclusive is None


# --- gh:#349 daemon orphan reap + start lock ---------------------------------

def test_orphaned_dispatched_child_process_survives_daemon_crash_alive_pid_is_adopted(
    project_dir, monkeypatch, daemon_workspace_root
):
    """Startup reconcile must adopt a still-alive orphaned job PID (#349)."""
    import subprocess
    import synlynk as sl
    import synlynk.daemon as daemon_mod
    import synlynk.jobs as jobs_mod

    # Real subprocess that outlives the "prior daemon" — sleep briefly so the
    # startup reconcile pass observes it as alive and leaves status='running'.
    orphan = subprocess.Popen(
        [daemon_mod.sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    try:
        conn = sl._get_db()
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, "
            "depends_on, pid, enqueued_at, started_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                "job-orphan-alive",
                "codex",
                "orphaned alive child",
                "running",
                5,
                "[]",
                orphan.pid,
                "2026-09-04T00:00:00",
                "2026-09-04T00:00:01",
            ),
        )
        conn.commit()
        conn.close()

        call_order = []
        monkeypatch.setattr(
            daemon_mod.SynlynkDaemon,
            "_run_loop",
            lambda self: call_order.append("run_loop"),
        )
        monkeypatch.setattr(os, "getpid", lambda: 424242)
        daemon_mod._synlynk_daemon_child_main()

        assert call_order == ["run_loop"]
        conn = sl._get_db()
        row = conn.execute(
            "SELECT status, pid FROM daemon_jobs WHERE job_id=?",
            ("job-orphan-alive",),
        ).fetchone()
        conn.close()
        assert row == ("running", orphan.pid)
        assert jobs_mod._pid_is_alive(orphan.pid) is True
    finally:
        orphan.terminate()
        try:
            orphan.wait(timeout=5)
        except subprocess.TimeoutExpired:
            orphan.kill()
            orphan.wait(timeout=5)


def test_orphaned_dispatched_child_process_survives_daemon_crash_dead_pid_is_reaped(
    project_dir, monkeypatch, daemon_workspace_root
):
    """Startup reconcile must reap a dead orphaned job PID via shared logic (#349)."""
    import synlynk as sl
    import synlynk.daemon as daemon_mod

    dead_pid = 99999999
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, "
        "depends_on, pid, enqueued_at, started_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            "job-orphan-dead",
            "codex",
            "orphaned dead child",
            "running",
            5,
            "[]",
            dead_pid,
            "2026-09-04T00:00:00",
            "2026-09-04T00:00:01",
        ),
    )
    conn.commit()
    conn.close()

    call_order = []
    monkeypatch.setattr(
        daemon_mod.SynlynkDaemon,
        "_run_loop",
        lambda self: call_order.append("run_loop"),
    )
    monkeypatch.setattr(os, "getpid", lambda: 434343)
    daemon_mod._synlynk_daemon_child_main()

    assert call_order == ["run_loop"]
    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id=?",
        ("job-orphan-dead",),
    ).fetchone()
    conn.close()
    # Shared _reconcile_daemon_jobs GTV path: dead PID, no exit marker, no git
    # evidence → timed_out / -9 (same as normal-loop reconcile).
    assert row == ("timed_out", -9)


def test_daemon_start_lock_rejects_concurrent_second_start(
    project_dir, monkeypatch, capsys, daemon_workspace_root
):
    """Exclusive flock serializes concurrent SynlynkDaemon.start() calls (#349)."""
    import threading
    import time as time_mod
    import synlynk.daemon as daemon_mod

    monkeypatch.setattr(daemon_mod.SynlynkDaemon, "_is_running", lambda self: False)
    monkeypatch.setattr(daemon_mod.SynlynkDaemon, "_await_child_pidfile", lambda self, timeout=2.0: None)

    started = []
    barrier = threading.Barrier(2)
    hold_spawn = threading.Event()
    release_spawn = threading.Event()

    def _blocking_reexec(entry_point, logfile, cwd=None):
        # Hold inside the locked critical section (after flock, before release)
        # so a concurrent start() must fail LOCK_NB rather than also spawning.
        started.append((entry_point, logfile))
        hold_spawn.set()
        release_spawn.wait(timeout=5)

    monkeypatch.setattr(daemon_mod, "_daemonize_via_reexec", _blocking_reexec)

    results = []

    def _start():
        barrier.wait(timeout=5)
        daemon_mod.SynlynkDaemon().start()
        results.append("returned")

    t1 = threading.Thread(target=_start)
    t2 = threading.Thread(target=_start)
    t1.start()
    t2.start()

    assert hold_spawn.wait(timeout=5)
    # Give the loser a moment to attempt LOCK_NB and print already-running.
    time_mod.sleep(0.2)
    release_spawn.set()
    t1.join(timeout=5)
    t2.join(timeout=5)

    assert len(started) == 1
    assert started[0][0] == "synlynk.daemon._synlynk_daemon_child_main"
    out = capsys.readouterr().out
    assert "already running" in out
    assert results.count("returned") == 2


def test_daemon_start_recovers_stale_lock_owner(project_dir, monkeypatch, daemon_workspace_root):
    import synlynk.daemon as daemon_mod

    daemon = daemon_mod.SynlynkDaemon()
    monkeypatch.setattr(daemon, "_is_running", lambda: False)
    lock_path = daemon_mod._daemon_lock_path(daemon.pidfile)
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "w") as fh:
        fh.write("99999999\n")

    spawned = []
    monkeypatch.setattr(
        daemon_mod,
        "_daemonize_via_reexec",
        lambda *args, **kwargs: spawned.append(args),
    )
    monkeypatch.setattr(daemon, "_await_child_pidfile", lambda *args, **kwargs: None)
    daemon.start()

    assert spawned == [(daemon._child_entry_point, daemon.logfile)]


def test_daemon_start_preserves_lock_owned_by_live_process(
    project_dir, monkeypatch, capsys, daemon_workspace_root
):
    import synlynk.daemon as daemon_mod

    daemon = daemon_mod.SynlynkDaemon()
    monkeypatch.setattr(daemon, "_is_running", lambda: False)
    owner = daemon_mod._try_acquire_daemon_lock(
        daemon_mod._daemon_lock_path(daemon.pidfile), blocking=False
    )
    assert owner is not None
    try:
        spawned = []
        monkeypatch.setattr(daemon_mod, "_daemonize_via_reexec", lambda *args: spawned.append(args))
        daemon.start()
        assert spawned == []
        assert "already running" in capsys.readouterr().out
    finally:
        daemon_mod._release_daemon_lock(owner)


def test_try_acquire_daemon_lock_is_exclusive(tmp_path):
    """Direct lock-helper coverage: second LOCK_NB fails while first is held (#349)."""
    import synlynk.daemon as daemon_mod

    lock_path = str(tmp_path / ".synlynk" / "daemon.pid.lock")
    first = daemon_mod._try_acquire_daemon_lock(lock_path, blocking=False)
    assert first is not None
    second = daemon_mod._try_acquire_daemon_lock(lock_path, blocking=False)
    assert second is None
    daemon_mod._release_daemon_lock(first)
    third = daemon_mod._try_acquire_daemon_lock(lock_path, blocking=False)
    assert third is not None
    daemon_mod._release_daemon_lock(third)


def test_research_virtualized_vcs_workspace_backends__story_ebdc2894():
    """Verify research spec for virtualized VCS workspace backends (EdenFS, Sapling, sparse checkouts)."""
    spec_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "docs",
        "superpowers",
        "specs",
        "2026-09-04-vcs-virtualization-research.md",
    )
    assert os.path.exists(spec_path), f"Research spec not found at {spec_path}"
    with open(spec_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "EdenFS" in content
    assert "Sapling" in content
    assert "sparse" in content.lower()
    assert "multi-agent" in content.lower()
    assert "#1390" in content
    assert "worktree" in content.lower()


def test_research_oslevel_sandboxing_bubblewrap_rootless_docker_sandbox_exec__story_f6e126fd():
    """Verify research specification on OS-level sandboxing, evaluation matrix, and credential isolation."""
    from pathlib import Path

    spec_path = Path("docs/superpowers/specs/2026-09-04-sandboxing-research.md")
    assert spec_path.exists(), "Research spec docs/superpowers/specs/2026-09-04-sandboxing-research.md must exist"

    content = spec_path.read_text(encoding="utf-8")

    # 1. Metadata and tracking
    assert "#1393" in content
    assert "goal-abecd18c" in content
    assert "story-f6e126fd" in content

    # 2. Key sandboxing technologies evaluated
    assert "Bubblewrap" in content
    assert "bwrap" in content
    assert "sandbox-exec" in content or "Seatbelt" in content
    assert "Rootless Docker" in content or "Podman" in content

    # 3. Evaluation Matrix present
    assert "| Evaluation Dimension |" in content or "| Technology |" in content
    assert "Startup Latency" in content or "Startup" in content
    assert "Filesystem" in content

    # 4. Credential isolation & secret masking mechanisms
    assert "SSH_AUTH_SOCK" in content
    assert ".ssh" in content
    assert ".aws" in content
    assert "tmpfs" in content or "Synthetic" in content

    # 5. Network egress mediation and execution overhead
    assert "unshare-net" in content or "network" in content
    assert "pytest" in content or "Throughput" in content


def test_research_scip_indexers_treesitter_symbol__story_4949989b():
    """Verify research notes on SCIP, Tree-sitter, and Glean code intelligence for context assembly exist and cover required architectural dimensions."""
    spec_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "docs", "superpowers", "specs", "2026-09-04-scip-code-graph-research.md",
    )
    assert os.path.exists(spec_path), f"Spec file not found at {spec_path}"

    content = open(spec_path, encoding="utf-8").read()

    # Verify metadata & reference tracking
    assert "story-4949989b" in content
    assert "#1396" in content
    assert "SCIP" in content
    assert "Tree-sitter" in content
    assert "Glean" in content

    # Verify SCIP deep evaluation
    assert "Sourcegraph Code Intelligence Protocol" in content
    assert "scip-python" in content
    assert "index.scip" in content
    assert "compiler" in content.lower()

    # Verify Tree-sitter AST & symbol graphs
    assert "incremental" in content.lower()
    assert ".scm" in content or "query" in content.lower()
    assert "dirty" in content.lower() or "error" in content.lower()
    assert "repomap" in content.lower() or "pagerank" in content.lower()

    # Verify Glean relational facts
    assert "Angle" in content or "datalog" in content.lower()
    assert "fact" in content.lower()
    assert "subgraph" in content.lower() or "call graph" in content.lower()

    # Verify Synlynk Tri-Tier Architecture & Context Assembly
    assert "Tri-Tier" in content or "tri-tier" in content.lower()
    assert "code_entities" in content
    assert "code_facts" in content
    assert "token" in content.lower()


def test_research_3way_ast_semantic_merge_algorithms_and_speculative_rebase_trees__story_1b212bfd():
    """Verify research spec for 3-way AST semantic merge and speculative rebase trees (#1399)."""
    from synlynk.rebase import (
        SpeculativeRebaseNode,
        BranchInterference,
        compute_branch_interference,
        extract_python_ast_symbols,
        ast_3way_merge_python,
    )

    # 1. Verify research notes document exists and contains required technical sections
    spec_path = os.path.join("docs", "superpowers", "specs", "2026-09-04-speculative-rebase-research.md")
    assert os.path.exists(spec_path), f"Expected research notes spec at {spec_path}"

    with open(spec_path, "r", encoding="utf-8") as f:
        spec_text = f.read()

    assert len(spec_text) > 3000
    assert "#1399" in spec_text
    assert "story-1b212bfd" in spec_text
    assert "3-Way AST Semantic Merge Algorithms" in spec_text
    assert "Speculative Rebase Trees" in spec_text
    assert "Mathematical Foundations" in spec_text
    assert "GumTree" in spec_text
    assert "Branch Interference Analysis" in spec_text
    assert "Pipelined Shadow Execution & Pre-Verification" in spec_text
    assert "Empirical Benchmarks & Complexity Analysis" in spec_text

    # 2. Functional verification of 3-way AST semantic merge (non-conflicting parallel additions)
    base_src = (
        "import sys\n\n"
        "def base_util():\n"
        "    return 'base'\n"
    )
    ours_src = (
        "import sys\n"
        "import json\n\n"
        "def base_util():\n"
        "    return 'base'\n\n"
        "def agent_a_worker(x):\n"
        "    return x * 2\n"
    )
    theirs_src = (
        "import sys\n"
        "import os\n\n"
        "def base_util():\n"
        "    return 'base'\n\n"
        "def agent_b_worker(s):\n"
        "    return s.strip()\n"
    )

    merged_code, meta = ast_3way_merge_python(base_src, ours_src, theirs_src)
    assert meta["resolvable"] is True
    assert meta["conflicts"] == []
    assert "agent_a_worker" in merged_code
    assert "agent_b_worker" in merged_code
    assert "base_util" in merged_code
    assert "json" in merged_code
    assert "os" in merged_code

    # Verify true conflict detection when both agents modify the same function differently
    conflict_ours = "def base_util():\n    return 'changed_by_a'\n"
    conflict_theirs = "def base_util():\n    return 'changed_by_b'\n"
    c_merged, c_meta = ast_3way_merge_python(base_src, conflict_ours, conflict_theirs)
    assert c_merged is None
    assert c_meta["resolvable"] is False
    assert "base_util" in c_meta["conflicts"]

    # 3. Functional verification of pairwise branch interference analysis
    # Disjoint
    interf_disjoint = compute_branch_interference(
        branch_a_name="dispatch/agy/job-1",
        branch_b_name="dispatch/codex/job-2",
        branch_a_files=["synlynk/dispatch.py"],
        branch_b_files=["synlynk/hud.py"],
    )
    assert interf_disjoint.classification == "disjoint"
    assert interf_disjoint.auto_resolvable is True

    # AST-Compatible (files overlap, but separate symbols)
    interf_ast = compute_branch_interference(
        branch_a_name="dispatch/agy/job-1",
        branch_b_name="dispatch/codex/job-2",
        branch_a_files=["synlynk/dispatch.py"],
        branch_b_files=["synlynk/dispatch.py"],
        branch_a_symbols={"synlynk/dispatch.py": ["dispatch_agent"]},
        branch_b_symbols={"synlynk/dispatch.py": ["_preflight_dispatch"]},
    )
    assert interf_ast.classification == "ast_compatible"
    assert interf_ast.auto_resolvable is True

    # Semantic Conflict (same symbol modified)
    interf_conflict = compute_branch_interference(
        branch_a_name="dispatch/agy/job-1",
        branch_b_name="dispatch/codex/job-2",
        branch_a_files=["synlynk/dispatch.py"],
        branch_b_files=["synlynk/dispatch.py"],
        branch_a_symbols={"synlynk/dispatch.py": ["dispatch_agent"]},
        branch_b_symbols={"synlynk/dispatch.py": ["dispatch_agent"]},
    )
    assert interf_conflict.classification == "semantic_conflict"
    assert interf_conflict.auto_resolvable is False
    assert "dispatch_agent" in interf_conflict.conflicting_symbols

    # 4. Verify SpeculativeRebaseNode dataclass representation
    node = SpeculativeRebaseNode(
        node_id="spec-root-1",
        base_sha="commit-001",
        applied_branches=["dispatch/agy/job-1", "dispatch/codex/job-2"],
        status="speculative_merged",
        pre_verified=True,
    )
    assert node.node_id == "spec-root-1"
    assert node.pre_verified is True
    assert len(node.applied_branches) == 2


def test_ast_3way_merge_python_uses_python_38_unparse_fallback(monkeypatch):
    import ast

    from synlynk.rebase import ast_3way_merge_python

    monkeypatch.delattr(ast, "unparse", raising=False)
    merged_code, meta = ast_3way_merge_python(
        "def base():\n    return 1\n",
        "def base():\n    return 1\n\ndef ours(value):\n    return value * 2\n",
        "def base():\n    return 1\n\ndef theirs(value):\n    return value.strip()\n",
    )

    assert meta["resolvable"] is True
    assert ast.parse(merged_code)
    namespace = {}
    exec(compile(ast.parse(merged_code), "<merged>", "exec"), namespace)
    assert namespace["ours"](3) == 6
    assert namespace["theirs"](" value ") == "value"


def test_research_distributed_statedb_synchronization__story_d58e5033():
    """Verify research spec for distributed state.db synchronization and enterprise cost aggregation."""
    from pathlib import Path

    spec_path = Path("docs/superpowers/specs/2026-09-04-distributed-sync-research.md")
    assert spec_path.exists(), f"Expected research spec file {spec_path} to exist"

    content = spec_path.read_text(encoding="utf-8")
    assert len(content) > 2000, "Research notes must be comprehensive"

    # Core issue and story references
    assert "#1402" in content or "closes #1402" in content.lower()
    assert "story-d58e5033" in content

    # Key synchronization protocols investigated
    assert "LiteFS" in content
    assert "CRDT" in content or "Conflict-free Replicated Data Type" in content
    assert "gRPC" in content

    # Key cost aggregation and architectural concepts
    assert "state.db" in content
    assert "cost" in content.lower()
    assert "aggregation" in content.lower()
    assert "tradeoff" in content.lower() or "comparison" in content.lower()
    assert "roadmap" in content.lower() or "phased" in content.lower()


def test_resolve_a_usability_conflict_between_mobile_and_desktop_layouts():
    """Keep the fixed nav single-row while preserving mobile navigation access."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    base = (root / "website/src/_includes/base.njk").read_text(encoding="utf-8")
    css = (root / "website/src/assets/css/main.css").read_text(encoding="utf-8")
    js = (root / "website/src/assets/js/main.js").read_text(encoding="utf-8")

    assert 'class="nav-toggle"' in base
    assert 'aria-controls="primary-nav"' in base
    assert 'id="primary-nav"' in base
    assert ".nav-toggle" in css
    assert ".nav-links.is-open" in css
    assert "flex-wrap: nowrap" in css

    mobile_chunk = css.split("@media (max-width: 768px)", 1)[1]
    assert "flex-wrap: wrap" not in mobile_chunk.split("/* --- Agy", 1)[0]
    assert "display: none" in mobile_chunk
    assert "position: absolute" in mobile_chunk

    assert "function initMobileNav()" in js
    assert "aria-expanded" in js
    assert "is-open" in js


def test_implement_1436_leftover_charter_patch_so_review_fallback_same_identity():
    """Verify #1436 leftover: review_fallback is same-identity only, not the default for qa App approvals."""
    import json
    from pathlib import Path
    from synlynk.policy import DEFAULT_WORKSPACE_POLICY, load_policy
    from synlynk.probe import _PR_REVIEW_SOP, _repair_pr_review_sop
    import synlynk.uxcore as uxcore

    # 1. DEFAULT_WORKSPACE_POLICY default
    assert DEFAULT_WORKSPACE_POLICY["defaults"]["merge_authority"]["review_fallback"] == "same_identity_comment_checklist"

    # 2. repo .synlynk/policy.json
    repo_root = Path(__file__).resolve().parent.parent
    policy_json_path = repo_root / ".synlynk" / "policy.json"
    policy_doc = json.loads(policy_json_path.read_text())
    assert policy_doc["overrides"]["merge_authority"]["review_fallback"] == "same_identity_comment_checklist"

    # 3. load_policy output
    loaded = load_policy(str(repo_root))
    assert loaded["merge_authority"]["review_fallback"] == "same_identity_comment_checklist"

    # 4. synlynk.probe identity note strings
    for sop in (_PR_REVIEW_SOP, _repair_pr_review_sop({"roles": {}})):
        assert "qa APPROVE (`gh pr review --approve`) is the default" in sop
        assert "Fallback (same-identity collision only)" in sop
        assert "Do not tell sessions to skip `--approve` by default" in sop

    # 5. synlynk.uxcore approve_pr strings
    assert "qa APPROVE (`gh pr review --approve`)" in uxcore.approve_pr.__doc__
    assert "same-login collision" in uxcore.approve_pr.__doc__


def test_nonauthoring_qa_of_pr_1465_httpsgithubco_approve_pr_only_falls_back_on_self_approval(tmp_path, monkeypatch):
    """PR #1465: unrelated gh approval errors must not become approvals."""
    import subprocess
    from unittest.mock import patch
    import synlynk.uxcore as uxcore

    monkeypatch.chdir(tmp_path)
    failure = subprocess.CompletedProcess(
        args=["gh", "pr", "review"], returncode=1, stdout="", stderr="network unavailable"
    )
    with patch("subprocess.run", return_value=failure) as mock_run:
        result = uxcore.approve_pr(pr_number=1465)

    assert result.ok is False
    assert "network unavailable" in result.message
    assert len(mock_run.call_args_list) == 1


def test_allow_distinct_qa_app_identities_to_submit_approving_pr_reviews(tmp_path, monkeypatch):
    """Deep-dive issue #1475: distinct QA App identities submit approvals,
    same-identity and credential/permission failures produce actionable fallback,
    unrelated errors fail closed."""
    import subprocess
    from unittest.mock import patch
    import synlynk.uxcore as uxcore
    from synlynk.dispatch import _resolve_dispatch_gh_bot_login

    monkeypatch.chdir(tmp_path)

    # 1. Identity resolution: QA App bot login derives from app slug, not gh api user
    qa_apps_dir = tmp_path / ".synlynk" / "github_apps"
    qa_apps_dir.mkdir(parents=True, exist_ok=True)
    (qa_apps_dir / "qa.json").write_text('{"app_slug": "synlynk-synlynk-qa", "installation_id": 12345}')
    (qa_apps_dir / "qa.token.json").write_text('{"token": "fake-qa-token", "expires_at": 9999999999}')

    bot_login = _resolve_dispatch_gh_bot_login("qa")
    assert bot_login == "synlynk-synlynk-qa[bot]"

    # 2. Distinct identity approval: passes role-scoped token and runs gh pr review --approve
    distinct_author = subprocess.CompletedProcess(
        args=["gh", "pr", "view"], returncode=0,
        stdout='{"author":{"login":"synlynk-synlynk-dev[bot]"}}', stderr="",
    )
    success_review = subprocess.CompletedProcess(args=["gh", "pr", "review"], returncode=0, stdout="", stderr="")
    success_merge = subprocess.CompletedProcess(args=["gh", "pr", "merge"], returncode=0, stdout="Merged", stderr="")

    with patch("synlynk.merge_oracle.require_merge_oracle", return_value={"merge_allowed": True}), \
         patch("synlynk.uxcore.rebase_pr_if_behind", return_value={"attempted": False}), \
         patch("subprocess.run", side_effect=[distinct_author, success_review, success_merge]) as mock_run:
        result = uxcore.approve_pr(pr_number=1475)
        assert result.ok is True
        assert len(mock_run.call_args_list) == 3
        _, review_call, merge_call = mock_run.call_args_list
        assert review_call.args[0] == ["gh", "pr", "review", "1475", "--approve"]
        assert review_call.kwargs.get("env", {}).get("GH_TOKEN") == "fake-qa-token"
        assert merge_call.args[0] == ["gh", "pr", "merge", "1475", "--squash"]
        assert merge_call.kwargs.get("env", {}).get("GH_TOKEN") == "fake-qa-token"

    # 3. Same-identity collision: review fails with self-approval error -> falls back to comment checklist
    self_approve_fail = subprocess.CompletedProcess(
        args=["gh", "pr", "review"],
        returncode=1,
        stdout="",
        stderr="GraphQL: Can not approve your own pull request (approvePullRequest)",
    )
    success_comment = subprocess.CompletedProcess(args=["gh", "pr", "comment"], returncode=0, stdout="", stderr="")
    same_author = subprocess.CompletedProcess(
        args=["gh", "pr", "view"], returncode=0,
        stdout='{"author":{"login":"synlynk-synlynk-qa[bot]"}}', stderr="",
    )
    with patch("synlynk.merge_oracle.require_merge_oracle", return_value={"merge_allowed": True}), \
         patch("synlynk.uxcore.rebase_pr_if_behind", return_value={"attempted": False}), \
         patch("subprocess.run", side_effect=[same_author, success_comment, success_merge]) as mock_run:
        result = uxcore.approve_pr(pr_number=1475)
        assert result.ok is True
        assert len(mock_run.call_args_list) == 3
        view_call, comment_call, merge_call = mock_run.call_args_list
        assert view_call.args[0] == ["gh", "pr", "view", "1475", "--json", "author"]
        assert comment_call.args[0][:4] == ["gh", "pr", "comment", "1475"]
        assert "same-login collision review fallback" in comment_call.args[0][5]
        assert merge_call.args[0] == ["gh", "pr", "merge", "1475", "--squash"]

    # 4. Credential / permission failure: falls back to actionable comment
    integration_fail = subprocess.CompletedProcess(
        args=["gh", "pr", "review"],
        returncode=1,
        stdout="",
        stderr="HTTP 403: Resource not accessible by integration",
    )
    with patch("synlynk.merge_oracle.require_merge_oracle", return_value={"merge_allowed": True}), \
         patch("synlynk.uxcore.rebase_pr_if_behind", return_value={"attempted": False}), \
         patch("subprocess.run", side_effect=[distinct_author, integration_fail, success_comment, success_merge]) as mock_run:
        result = uxcore.approve_pr(pr_number=1475)
        assert result.ok is True
        assert len(mock_run.call_args_list) == 4
        _, review_call, comment_call, merge_call = mock_run.call_args_list
        assert review_call.args[0] == ["gh", "pr", "review", "1475", "--approve"]
        assert comment_call.args[0][:4] == ["gh", "pr", "comment", "1475"]
        assert "credential/permission review fallback" in comment_call.args[0][5]
        assert merge_call.args[0] == ["gh", "pr", "merge", "1475", "--squash"]

    # 5. Unrelated failure (e.g. network failure): fails closed, no comment posted
    network_fail = subprocess.CompletedProcess(
        args=["gh", "pr", "review"],
        returncode=1,
        stdout="",
        stderr="fatal: unable to access 'https://github.com/': Could not resolve host",
    )
    with patch("subprocess.run", side_effect=[distinct_author, network_fail]) as mock_run:
        result = uxcore.approve_pr(pr_number=1475)
        assert result.ok is False
        assert "Could not resolve host" in result.message
        assert len(mock_run.call_args_list) == 2

    # 6. Probe stale SOP repair: legacy #423 text without qa APPROVE default is detected as stale
    from synlynk.probe import _repair_sops_only
    (tmp_path / ".agents").mkdir(exist_ok=True)
    legacy_claude_md = (
        "<!-- synlynk:harness v0.1 verified:2026-01-01T00:00:00Z -->\n"
        "# Harness Instructions (synlynk-managed — do not edit)\n\n"
        "## PR Review Discipline\n"
        "1. Assign a non-authoring agent to review the PR.\n"
        "2. From within the PR's own checked-out worktree/branch, the reviewer must run `synlynk pr check` so it can auto-detect the PR via git/gh context.\n"
        "3. The reviewer alone must merge the PR.\n"
        "4. If the reviewer is unavailable, escalate to the Home Harness.\n\n"
        "**GitHub identity caveat (#423):** All dispatched agents share one GitHub identity (gh under the repo owner), so GitHub cannot verify a different reviewer and gh pr review --approve fails with \"Can not approve your own pull request\". Sanctioned fallback: post a formal COMMENT review with an explicit approve checklist instead of gh pr review --approve.\n\n"
        "<!-- /synlynk:harness -->\n"
    )
    (tmp_path / "CLAUDE.md").write_text(legacy_claude_md)
    _repair_sops_only(dry_run=False, harness_name="claude", cfg={"roles": {"claude": ["pm", "review"]}})
    repaired_claude_md = (tmp_path / "CLAUDE.md").read_text()
    assert "qa APPROVE (`gh pr review --approve`) is the default" in repaired_claude_md
    assert "Do not tell sessions to skip `--approve` by default" in repaired_claude_md
    assert "All dispatched agents share one GitHub identity" not in repaired_claude_md


def test_review_dispatch_child_bypasses_reconciliation(monkeypatch):
    import synlynk.cli as cli

    monkeypatch.setenv("SYNLYNK_SKIP_RECONCILE", "1")

    assert cli._should_skip_reconciliation() is True


def test_detect_drift_between_two_versions_of_a_roadmap_doc():
    """Compare roadmap versions at the synlynk-bot intermediate difficulty."""
    from synlynk.db import detect_roadmap_doc_drift

    old = """# Roadmap

## v0.1.0 — Bootstrap ✅
- [x] Init scaffolding ✅
- [ ] Capability sweep (P1)

## v0.2.0 — Fleet 🚧
- [ ] Dispatch queue (P0)
"""
    new = """# Roadmap

## v0.1.0 — Bootstrap ✅
- [x] Init scaffolding ✅
- [x] Capability sweep (P1) ✅

## v0.2.0 — Fleet ✅ shipped
- [x] Dispatch queue (P0) ✅
- [ ] Worktree hygiene (P1)

## v0.3.0 — Observability
- [ ] Cost ledger (P0)
"""

    identical = detect_roadmap_doc_drift(old, old)
    assert identical["has_drift"] is False
    assert identical["added_arcs"] == []
    assert identical["removed_arcs"] == []
    assert identical["changed_arcs"] == []
    assert identical["added_phases"] == []
    assert identical["removed_phases"] == []
    assert identical["changed_phases"] == []

    report = detect_roadmap_doc_drift(old, new)
    assert report["has_drift"] is True
    assert report["added_arcs"] == ["v0.3.0"]
    assert report["removed_arcs"] == []
    assert any(change["version"] == "v0.2.0" and change["field"] == "status"
               for change in report["changed_arcs"])
    assert any("Capability sweep" in phase for phase in report["changed_phases"])
    assert any("Worktree hygiene" in phase for phase in report["added_phases"])
    assert any("Cost ledger" in phase for phase in report["added_phases"])


def test_quickstart_and_start_are_parser_aliases():
    from synlynk.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["quickstart"]).command == "quickstart"
    assert parser.parse_args(["start"]).command == "start"


def test_quickstart_asks_once_initializes_and_verifies_dispatch(tmp_path, monkeypatch, capsys):
    import synlynk
    import synlynk.instructions as instructions
    from synlynk.coldstart import cmd_quickstart

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        synlynk,
        "discover_agents",
        lambda: [{"name": "codex", "functional": True}],
    )
    init_calls = []
    monkeypatch.setattr(synlynk, "init", lambda **kwargs: init_calls.append(kwargs))
    monkeypatch.setattr(
        synlynk,
        "dispatch_agent",
        lambda *args, **kwargs: {"id": "job-1", "pid": 1234, "status": "running"},
    )
    monkeypatch.setattr(
        instructions,
        "_load_instruction_manifest",
        lambda: {"AGENTS.md": {"tool": "codex", "sha": "abc"}},
    )
    answers = iter(["make the first useful change"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    result = cmd_quickstart()

    assert result["status"] == "verified"
    assert result["manifest"] == ["AGENTS.md"]
    assert init_calls == [{"agents": ["codex"], "non_interactive": True, "quiet": True}]
    output = capsys.readouterr().out
    assert "First dispatch verified: job-1 via codex" in output
    assert "Instruction manifest" in output


def test_pr_check_governs_gate_observe_mode_does_not_block(project_dir, monkeypatch):
    import json
    import synlynk
    from synlynk.db import cmd_pr_check

    monkeypatch.setattr("synlynk.db._is_github_remote", lambda: False)
    (project_dir / ".synlynk" / "policy.json").write_text(json.dumps({
        "overrides": {
            "governs_authority": {"require_linked_goal": True, "require_linked_goal_mode": "observe"},
            "merge_authority": {"cross_harness_review_required": False},
        }
    }))
    monkeypatch.chdir(project_dir)
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, purpose) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("job-unlinked", "codex", "codex", "implement PR #2100", "done", "2026-10-07T00:00:00", "implementation"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-07", "codex", "codex", "gpt-5.3-codex", None, "test", "job-unlinked"),
    )
    conn.commit()
    conn.close()
    cmd_pr_check(pr_number=2100)
    conn = synlynk._get_db()
    row = conn.execute("SELECT gate, mode, verdict FROM policy_gate_events WHERE pr_number=2100 AND gate='governs_authority'").fetchone()
    conn.close()
    assert row == ("governs_authority", "observe", "warn")


def test_pr_check_governs_gate_enforce_mode_still_blocks(project_dir, monkeypatch):
    import json
    import synlynk
    from synlynk.db import cmd_pr_check

    monkeypatch.setattr("synlynk.db._is_github_remote", lambda: False)
    (project_dir / ".synlynk" / "policy.json").write_text(json.dumps({
        "overrides": {
            "governs_authority": {"require_linked_goal": True, "require_linked_goal_mode": "enforce"},
            "merge_authority": {"cross_harness_review_required": False},
        }
    }))
    monkeypatch.chdir(project_dir)
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, purpose) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("job-unlinked2", "codex", "codex", "implement PR #2101", "done", "2026-10-07T00:00:00", "implementation"),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2026-10-07", "codex", "codex", "gpt-5.3-codex", None, "test", "job-unlinked2"),
    )
    conn.commit()
    conn.close()
    with pytest.raises(SystemExit):
        cmd_pr_check(pr_number=2101)
