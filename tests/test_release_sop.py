"""Tests for Autonomous Post-Release SOP Engine."""

import json
import sqlite3
import pytest
from synlynk.release_sop import (
    get_current_repo_version,
    extract_release_notes,
    create_and_push_git_tag,
    publish_github_release,
    mark_milestone_shipped_in_db,
    execute_post_release_sop,
)
from synlynk.tpm_sweep import check_and_trigger_post_release


def test_get_current_repo_version(tmp_path):
    vfile = tmp_path / "VERSION"
    vfile.write_text("0.33.0\n", encoding="utf-8")
    assert get_current_repo_version(str(tmp_path)) == "0.33.0"


def test_extract_release_notes_from_changelog(tmp_path):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n## [v0.32.5] - 2026-11-15\n\n### Added\n- Feature A\n- Feature B\n\n## [v0.32.4] - 2026-11-14\n\n### Fixed\n- Bug 1\n",
        encoding="utf-8",
    )
    notes = extract_release_notes("0.32.5", repo_root=str(tmp_path))
    assert "## [v0.32.5]" in notes
    assert "Feature A" in notes
    assert "Feature B" in notes
    assert "## [v0.32.4]" not in notes


def test_create_and_push_git_tag_dry_run():
    ok, msg = create_and_push_git_tag("0.33.0", dry_run=True)
    assert ok is True
    assert "[DRY-RUN]" in msg
    assert "v0.33.0" in msg


def test_publish_github_release_dry_run():
    ok, msg = publish_github_release("0.33.0", notes="Some notes", dry_run=True)
    assert ok is True
    assert "[DRY-RUN]" in msg


def test_mark_milestone_shipped_in_db(tmp_path):
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute(
        "CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, shipped_at TIMESTAMP)"
    )
    conn.execute(
        "CREATE TABLE roadmap_phases (version TEXT, status TEXT)"
    )
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, status) VALUES ('v0.33.0', 'release_proposal', 'approved')"
    )
    conn.execute(
        "INSERT INTO roadmap_phases (version, status) VALUES ('v0.33.0', 'in_progress')"
    )
    conn.commit()

    count = mark_milestone_shipped_in_db("v0.33.0", conn=conn)
    assert count == 1

    ticket = conn.execute("SELECT status FROM approval_tickets WHERE story_id='v0.33.0'").fetchone()
    assert ticket[0] == "shipped"

    phase = conn.execute("SELECT status FROM roadmap_phases WHERE version='v0.33.0'").fetchone()
    assert phase[0] == "shipped"
    conn.close()


def test_execute_post_release_sop_dry_run(tmp_path):
    res = execute_post_release_sop(
        version="0.33.0",
        repo_root=str(tmp_path),
        dry_run=True,
        skip_marketing=True,
    )
    assert res["success"] is True
    assert res["version"] == "0.33.0"
    assert res["steps"]["git_tag"]["ok"] is True
    assert res["steps"]["gh_release"]["ok"] is True
    assert res["steps"]["db_closeout"]["ok"] is True


def test_check_and_trigger_post_release_all_done(tmp_path, monkeypatch):
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute(
        "CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)"
    )
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)"
    )
    stories = ["story-1", "story-2"]
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) "
        "VALUES ('v0.33.0', 'release_proposal', 'approved', ?)",
        (json.dumps(stories),),
    )
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.execute("INSERT INTO stories VALUES ('story-2', 'merged')")
    conn.commit()

    called = []
    def mock_execute_sop(version=None, repo_root=".", dry_run=False):
        called.append(version)
        return {"success": True}

    monkeypatch.setattr("synlynk.release_sop.execute_post_release_sop", mock_execute_sop)

    res = check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path))
    assert res is not None
    assert res["release_version"] == "v0.33.0"
    assert called == ["v0.33.0"]
    conn.close()


def test_create_and_push_git_tag_refuses_when_head_already_tagged(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import create_and_push_git_tag

    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[:2] == ["git", "tag"] and "--points-at" in args:
            return subprocess_mod.CompletedProcess(args, 0, stdout="v1.2.0\n", stderr="")
        if args[:3] == ["git", "rev-parse", "-q"]:
            return subprocess_mod.CompletedProcess(args, 1, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=True)
    assert ok is False
    assert "v1.2.0" in msg
    assert "gh:#5618" in msg


def test_create_and_push_git_tag_embeds_provenance_marker(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import create_and_push_git_tag

    tag_create_calls = []

    def fake_run(args, **kwargs):
        if args[:2] == ["git", "tag"] and "--points-at" in args:
            return subprocess_mod.CompletedProcess(args, 0, stdout="\n", stderr="")
        if args[:3] == ["git", "rev-parse", "-q"]:
            return subprocess_mod.CompletedProcess(args, 1, stdout="", stderr="")
        if args[:2] == ["git", "rev-parse"] and args[2] == "HEAD":
            return subprocess_mod.CompletedProcess(args, 0, stdout="abc1234\n", stderr="")
        if args[:2] == ["git", "tag"] and "-a" in args:
            tag_create_calls.append(args)
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        if args[:2] == ["git", "push"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=True)
    assert ok is True
    assert len(tag_create_calls) == 1
    tag_msg_index = tag_create_calls[0].index("-m") + 1
    assert "synlynk-release: abc1234" in tag_create_calls[0][tag_msg_index]


def test_reconcile_latest_release_promotes_max_semver(monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import reconcile_latest_release

    list_output = (
        '[{"tagName":"v0.40.0","isLatest":false,"isDraft":false,"isPrerelease":false},'
        '{"tagName":"v0.39.7","isLatest":true,"isDraft":false,"isPrerelease":false}]'
    )
    edit_calls = []

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "list"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout=list_output, stderr="")
        if args[:3] == ["gh", "release", "edit"]:
            edit_calls.append(args)
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = reconcile_latest_release(repo_root=".")
    assert ok is True
    assert "v0.40.0" in msg
    assert edit_calls == [["gh", "release", "edit", "v0.40.0", "--latest"]]


def test_reconcile_latest_release_noop_when_already_correct(monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import reconcile_latest_release

    list_output = '[{"tagName":"v0.40.0","isLatest":true,"isDraft":false,"isPrerelease":false}]'

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "list"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = reconcile_latest_release(repo_root=".")
    assert ok is True
    assert "already latest" in msg


def test_publish_github_release_calls_reconcile_on_success(monkeypatch):
    import synlynk.release_sop as release_sop

    monkeypatch.setattr(release_sop, "run_gh_as_role", None, raising=False)

    reconcile_calls = []
    monkeypatch.setattr(
        release_sop, "reconcile_latest_release",
        lambda repo_root=".": reconcile_calls.append(repo_root) or (True, "ok"),
    )

    import subprocess as subprocess_mod

    def fake_run(args, **kwargs):
        if args[:2] == ["gh", "release"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout="https://x/y\n", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)

    def fake_gh_role_import(*a, **k):
        raise ImportError("no gh_role in test")

    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "synlynk.gh_role":
            raise ImportError("no gh_role in test")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    ok, msg = release_sop.publish_github_release("1.3.0", notes="notes", repo_root=".")
    assert ok is True
    assert reconcile_calls == ["."]


def test_check_and_trigger_post_release_pending_stories(tmp_path):
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute(
        "CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)"
    )
    conn.execute(
        "CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)"
    )
    stories = ["story-1", "story-2"]
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) "
        "VALUES ('v0.33.0', 'release_proposal', 'approved', ?)",
        (json.dumps(stories),),
    )
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.execute("INSERT INTO stories VALUES ('story-2', 'in_progress')")
    conn.commit()

    res = check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path))
    assert res is None
    conn.close()
