"""Tests for Autonomous Post-Release SOP Engine."""

import json
import sqlite3
import subprocess
import pytest
from synlynk.release_sop import (
    get_current_repo_version,
    extract_release_notes,
    create_and_push_git_tag,
    publish_github_release,
    mark_milestone_shipped_in_db,
    execute_post_release_sop,
)
from synlynk.tpm_sweep import check_and_trigger_post_release, _release_commit_exists


def test_get_current_repo_version(tmp_path):
    vfile = tmp_path / "VERSION"
    vfile.write_text("0.33.0\n", encoding="utf-8")
    assert get_current_repo_version(str(tmp_path)) == "0.33.0"


def test_get_current_repo_version_returns_none_when_missing(tmp_path):
    assert get_current_repo_version(str(tmp_path)) is None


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


@pytest.mark.parametrize("version_contents", [None, "\n"])
def test_execute_post_release_sop_rejects_missing_or_empty_repo_version(tmp_path, version_contents):
    if version_contents is not None:
        (tmp_path / "VERSION").write_text(version_contents, encoding="utf-8")

    with pytest.raises(ValueError, match="version"):
        execute_post_release_sop(
            repo_root=str(tmp_path),
            dry_run=True,
            skip_marketing=True,
        )


def test_check_and_trigger_post_release_all_done(tmp_path, monkeypatch):
    (tmp_path / "VERSION").write_text("0.32.9\n", encoding="utf-8")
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
    def mock_execute_sop(version=None, repo_root=".", dry_run=False, *, candidate=None):
        called.append(version)
        return {"success": True}

    # Simulate unlocked publication gate to retain unit coverage of post-gate trigger wiring.
    monkeypatch.setattr("synlynk.release_sop.assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr("synlynk.release_sop.execute_post_release_sop", mock_execute_sop)

    res = check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path))
    assert res is not None
    assert res["release_version"] == "v0.33.0"
    assert called == ["v0.33.0"]
    conn.close()


def test_check_and_trigger_post_release_supersedes_stale_ticket(tmp_path, monkeypatch):
    (tmp_path / "VERSION").write_text("0.33.0\n", encoding="utf-8")
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute(
        "CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)"
    )
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) "
        "VALUES ('v0.32.9', 'release_proposal', 'approved', ?)",
        (json.dumps(["story-1"]),),
    )
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.commit()

    def fail_if_called(**kwargs):
        pytest.fail("stale release ticket triggered the post-release SOP")

    monkeypatch.setattr("synlynk.release_sop.execute_post_release_sop", fail_if_called)

    assert check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path)) is None
    status = conn.execute("SELECT status FROM approval_tickets").fetchone()[0]
    assert status == "superseded"
    conn.close()


def test_check_and_trigger_post_release_equal_version_remains_active(tmp_path, monkeypatch):
    (tmp_path / "VERSION").write_text("0.33.0\n", encoding="utf-8")
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute("CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)")
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute("INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) VALUES ('v0.33.0', 'release_proposal', 'approved', ?)", (json.dumps(["story-1"]),))
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.commit()
    called = []
    monkeypatch.setattr("synlynk.release_sop.assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr("synlynk.release_sop.execute_post_release_sop", lambda **kwargs: called.append(kwargs) or {"success": True})
    assert check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path)) is not None
    assert called[0]["version"] == "v0.33.0"


@pytest.mark.parametrize("release_version", [None, "", "arc-N"])
def test_check_and_trigger_post_release_ignores_invalid_release_versions(tmp_path, release_version, monkeypatch):
    (tmp_path / "VERSION").write_text("0.33.0\n", encoding="utf-8")
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute("CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)")
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute("INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) VALUES (?, 'release_proposal', 'approved', ?)", (release_version, json.dumps(["story-1"])))
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.commit()
    monkeypatch.setattr("synlynk.release_sop.execute_post_release_sop", lambda **kwargs: pytest.fail("invalid release version was executed"))
    assert check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path)) is None


@pytest.mark.parametrize("version,subject", [
    ("0.40.0", "chore(release): bump VERSION to 0.40.0 [skip ci]"),
    ("0.37.0", "chore(release): prepare v0.37.0"),
    ("0.28.2", "chore(release): cut named release v0.28.2"),
])
def test_release_commit_exists_matches_repository_release_subjects(tmp_path, version, subject):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", subject], check=True)
    assert _release_commit_exists(version, str(tmp_path)) is True


@pytest.mark.parametrize("subject", [
    "chore(release): v0.33.0-rc1",
    "chore(release): v0.33.0.1",
    "chore(release): prepare v0.33.1 (from v0.33.0)",
])
def test_release_commit_exists_rejects_non_exact_version_references(tmp_path, subject):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", subject], check=True)
    assert _release_commit_exists("0.33.0", str(tmp_path)) is False


def test_check_and_trigger_post_release_skips_existing_release_commit(tmp_path, monkeypatch):
    (tmp_path / "VERSION").write_text("0.33.0\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "user.name=Test User",
            "-c",
            "user.email=test@example.com",
            "commit",
            "--allow-empty",
            "-qm",
            "chore(release): v0.33.1 [Already shipped]",
        ],
        check=True,
    )
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute(
        "CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)"
    )
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) "
        "VALUES ('v0.33.1', 'release_proposal', 'approved', ?)",
        (json.dumps(["story-1"]),),
    )
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.commit()

    def fail_if_called(**kwargs):
        pytest.fail("shipped release triggered the post-release SOP again")

    monkeypatch.setattr("synlynk.release_sop.assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr("synlynk.release_sop.execute_post_release_sop", fail_if_called)

    assert check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path)) is None
    status = conn.execute("SELECT status FROM approval_tickets").fetchone()[0]
    assert status == "shipped"
    conn.close()

def test_create_and_push_git_tag_refuses_when_head_already_tagged(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    import synlynk.release_sop as release_sop
    from synlynk.release_sop import create_and_push_git_tag

    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[:2] == ["git", "tag"] and "--points-at" in args:
            return subprocess_mod.CompletedProcess(args, 0, stdout="v1.2.0\n", stderr="")
        if args[:3] == ["git", "rev-parse", "-q"]:
            return subprocess_mod.CompletedProcess(args, 1, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=True)
    assert ok is False
    assert "v1.2.0" in msg
    assert "gh:#5618" in msg


def test_create_and_push_git_tag_embeds_provenance_marker(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    import synlynk.release_sop as release_sop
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
        if args[:2] == ["git", "push"] or args[:4] == ["git", "-c", "push.default=upstream", "push"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=True)
    assert ok is True
    assert len(tag_create_calls) == 1
    tag_msg_index = tag_create_calls[0].index("-m") + 1
    assert "synlynk-release: abc1234" in tag_create_calls[0][tag_msg_index]


def test_reconcile_latest_release_fetches_all_pages(monkeypatch):
    import json
    import subprocess
    from synlynk.release_sop import reconcile_latest_release

    pages = [[{"tag_name": f"v1.0.{i}", "draft": False, "prerelease": False} for i in range(100)],
             [{"tag_name": "v9.0.0", "draft": False, "prerelease": False}]]
    edits = []

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "edit"]:
            edits.append(args[3])
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if args[-1].endswith("/releases/latest"):
            return subprocess.CompletedProcess(args, 0, stdout='{"tag_name": "v1.0.99"}', stderr="")
        data = pages if "--paginate" in args and "--slurp" in args else pages[:1]
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(data), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ok, msg = reconcile_latest_release()
    assert ok, msg
    assert edits == ["v9.0.0"]


def test_reconcile_latest_release_handles_unexpected_response_shape(monkeypatch):
    import subprocess
    from synlynk.release_sop import reconcile_latest_release

    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, stdout='[{"tag_name":"v1.0.0"}]', stderr=""))
    ok, message = reconcile_latest_release()
    assert not ok
    assert message


def test_reconcile_latest_release_promotes_when_latest_is_missing(monkeypatch):
    import subprocess
    from synlynk.release_sop import reconcile_latest_release

    calls = []
    def fake_run(args, **kwargs):
        calls.append(args)
        if args[-1].endswith('/releases/latest'):
            return subprocess.CompletedProcess(args, 1, stdout='', stderr='gh: Not Found (HTTP 404)')
        if args[:3] == ['gh', 'release', 'edit']:
            return subprocess.CompletedProcess(args, 0, stdout='', stderr='')
        return subprocess.CompletedProcess(args, 0, stdout='[[{"tag_name":"v1.0.0"}]]', stderr='')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    ok, message = reconcile_latest_release()
    assert ok, message
    assert calls[-1] == ['gh', 'release', 'edit', 'v1.0.0', '--latest']


def test_reconcile_latest_release_does_not_promote_on_other_lookup_errors(monkeypatch):
    import subprocess
    from synlynk.release_sop import reconcile_latest_release

    calls = []
    def fake_run(args, **kwargs):
        calls.append(args)
        if args[-1].endswith('/releases/latest'):
            return subprocess.CompletedProcess(args, 1, stdout='', stderr='gh: Forbidden (HTTP 403)')
        return subprocess.CompletedProcess(args, 0, stdout='[[{"tag_name":"v1.0.0"}]]', stderr='')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    ok, message = reconcile_latest_release()
    assert not ok
    assert 'HTTP 403' in message
    assert len(calls) == 2


@pytest.mark.parametrize("object_type,peeled,message", [
    ("tag", "stale", "synlynk-release: stale"),
    ("commit", "head", "synlynk-release: head"),
    ("tag", "head", "missing provenance"),
])
def test_existing_release_tag_must_have_valid_provenance(monkeypatch, object_type, peeled, message):
    import subprocess
    import synlynk.release_sop as sop

    monkeypatch.setattr(sop, "assert_release_publication_enabled", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(sop.policy, "load_policy", lambda root: {})

    def run(args, **kwargs):
        if args[:3] == ["git", "tag", "--points-at"]:
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if args[:3] == ["git", "rev-parse", "-q"]:
            return subprocess.CompletedProcess(args, 0, stdout="tag-object\n", stderr="")
        if args == ["git", "rev-parse", "HEAD"]:
            return subprocess.CompletedProcess(args, 0, stdout="head\n", stderr="")
        if args[:2] == ["git", "for-each-ref"]:
            return subprocess.CompletedProcess(args, 0, stdout=f"{object_type}\n{peeled}\n{message}\n", stderr="")
        raise AssertionError(f"unexpected Git mutation: {args}")

    monkeypatch.setattr(subprocess, "run", run)
    ok, message = create_and_push_git_tag("1.3.0")
    assert not ok
    assert "provenance" in message


def test_publish_recognizes_release_created_before_response_was_lost(monkeypatch):
    import subprocess
    import synlynk.gh_role as gh_role
    import synlynk.release_sop as sop

    monkeypatch.setattr(sop, "assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr(sop.policy, "load_policy", lambda root: {})

    def run(args, **kwargs):
        if args[:3] == ["gh", "release", "create"]:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="already exists")
        if args[:3] == ["gh", "release", "view"]:
            return subprocess.CompletedProcess(
                args, 0, stdout='{"tagName":"v1.3.0","url":"https://example.test/release","isDraft":false}', stderr="",
            )
        raise AssertionError(args)

    monkeypatch.setattr(gh_role, "run_gh_as_role", lambda role, args, **kw: run(["gh", *args], **kw))
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sop, "reconcile_latest_release", lambda **kw: (True, "ok"))
    assert sop.publish_github_release("1.3.0", "notes") == (True, "https://example.test/release")


def test_reconcile_latest_release_promotes_max_semver(monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import reconcile_latest_release

    list_output = (
        '[[{"tag_name":"v0.40.0","draft":false,"prerelease":false},'
        '{"tag_name":"v0.39.7","draft":false,"prerelease":false}]]'
    )
    edit_calls = []

    def fake_run(args, **kwargs):
        if args[-1].endswith("/releases/latest"):
            return subprocess_mod.CompletedProcess(args, 0, stdout='{"tag_name":"v0.39.7"}', stderr="")
        if args[:2] == ["gh", "api"]:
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

    list_output = '[[{"tag_name":"v0.40.0","draft":false,"prerelease":false}]]'

    def fake_run(args, **kwargs):
        if args[-1].endswith("/releases/latest"):
            return subprocess_mod.CompletedProcess(args, 0, stdout='{"tag_name":"v0.40.0"}', stderr="")
        if args[:2] == ["gh", "api"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = reconcile_latest_release(repo_root=".")
    assert ok is True
    assert "already latest" in msg


def test_publish_github_release_calls_reconcile_on_success(monkeypatch):
    import synlynk.release_sop as release_sop

    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda *a, **k: None)
    monkeypatch.setattr(release_sop, "run_gh_as_role", None, raising=False)
    monkeypatch.setattr(release_sop.policy, "load_policy", lambda root: {})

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


def test_assert_release_publication_enabled_raises_without_side_effects(monkeypatch):
    import builtins
    import socket
    import subprocess as subprocess_mod
    import urllib.request
    import synlynk.release_sop as release_sop

    side_effects = []
    monkeypatch.setattr(subprocess_mod, "run", lambda *a, **k: side_effects.append(("run", a)))
    monkeypatch.setattr(subprocess_mod, "check_output", lambda *a, **k: side_effects.append(("check_output", a)))
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: side_effects.append(("sqlite", a)))
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: side_effects.append(("socket", a)))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: side_effects.append(("urlopen", a)))

    real_open = builtins.open
    monkeypatch.setattr(builtins, "open", lambda *a, **k: side_effects.append(("open", a)))
    try:
        assert hasattr(release_sop, "ReleasePublicationBlocked"), "ReleasePublicationBlocked missing"
        assert hasattr(release_sop, "assert_release_publication_enabled"), "assert_release_publication_enabled missing"
        assert issubclass(release_sop.ReleasePublicationBlocked, RuntimeError)
        with pytest.raises(release_sop.ReleasePublicationBlocked, match="#5706") as exc_info:
            release_sop.assert_release_publication_enabled()
        assert "disabled" in str(exc_info.value).lower()
        assert "release coordinator" in str(exc_info.value).lower()
        assert side_effects == []
    finally:
        monkeypatch.setattr(builtins, "open", real_open)


def test_create_and_push_git_tag_blocked_before_git_calls(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    import synlynk.release_sop as release_sop

    git_calls = []
    monkeypatch.setattr(
        subprocess_mod,
        "run",
        lambda *a, **k: git_calls.append(a) or subprocess_mod.CompletedProcess(a, 0, stdout="", stderr=""),
    )

    exc_cls = getattr(release_sop, "ReleasePublicationBlocked", RuntimeError)
    for push_flag in (True, False):
        with pytest.raises(exc_cls, match="#5706") as exc_info:
            create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=push_flag)
        assert isinstance(exc_info.value, release_sop.ReleasePublicationBlocked)
    assert git_calls == []


def test_publish_github_release_blocked_before_network_or_gh_calls(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    import synlynk.gh_role as gh_role
    import synlynk.release_sop as release_sop

    calls = []
    monkeypatch.setattr(
        gh_role,
        "run_gh_as_role",
        lambda *a, **k: calls.append(("run_gh_as_role", a)) or subprocess_mod.CompletedProcess(a, 0, stdout="", stderr=""),
    )
    monkeypatch.setattr(
        subprocess_mod,
        "run",
        lambda *a, **k: calls.append(("subprocess.run", a)) or subprocess_mod.CompletedProcess(a, 0, stdout="", stderr=""),
    )
    monkeypatch.setattr(
        release_sop,
        "reconcile_latest_release",
        lambda *a, **k: calls.append(("reconcile", a)) or (True, "ok"),
    )

    exc_cls = getattr(release_sop, "ReleasePublicationBlocked", RuntimeError)
    with pytest.raises(exc_cls, match="#5706") as exc_info:
        publish_github_release("1.3.0", notes="Release notes", repo_root=str(tmp_path), dry_run=False)
    assert isinstance(exc_info.value, release_sop.ReleasePublicationBlocked)
    assert calls == []


def test_execute_post_release_sop_blocked_before_any_side_effect(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    import synlynk.release_marketing as release_marketing
    import synlynk.release_sop as release_sop

    (tmp_path / "VERSION").write_text("0.33.0\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [v0.33.0]\n- Item\n", encoding="utf-8")

    side_effects = []
    monkeypatch.setattr(
        release_marketing,
        "execute_release_ceremony",
        lambda **kwargs: side_effects.append(("ceremony", kwargs)),
    )
    monkeypatch.setattr(
        release_sop,
        "create_and_push_git_tag",
        lambda *a, **k: side_effects.append(("git_tag", a)) or (True, "ok"),
    )
    monkeypatch.setattr(
        release_sop,
        "publish_github_release",
        lambda *a, **k: side_effects.append(("gh_release", a)) or (True, "ok"),
    )
    monkeypatch.setattr(
        release_sop,
        "mark_milestone_shipped_in_db",
        lambda *a, **k: side_effects.append(("db_closeout", a)) or 1,
    )
    monkeypatch.setattr(
        subprocess_mod,
        "run",
        lambda *a, **k: side_effects.append(("subprocess.run", a)),
    )
    monkeypatch.setattr(
        subprocess_mod,
        "check_output",
        lambda *a, **k: side_effects.append(("subprocess.check_output", a)) or b"",
    )

    exc_cls = getattr(release_sop, "ReleasePublicationBlocked", RuntimeError)
    with pytest.raises(exc_cls, match="#5706") as exc_info:
        execute_post_release_sop(version="0.33.0", repo_root=str(tmp_path), dry_run=False)
    assert isinstance(exc_info.value, release_sop.ReleasePublicationBlocked)

    with pytest.raises(exc_cls, match="#5706") as exc_info_skip:
        execute_post_release_sop(
            version="0.33.0",
            repo_root=str(tmp_path),
            dry_run=False,
            skip_git=True,
            skip_gh=True,
            skip_marketing=True,
        )
    assert isinstance(exc_info_skip.value, release_sop.ReleasePublicationBlocked)
    assert side_effects == []


def test_check_and_trigger_post_release_blocked_never_calls_publisher(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    import synlynk.release_sop as release_sop

    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute(
        "CREATE TABLE approval_tickets (id INTEGER PRIMARY KEY, story_id TEXT, action TEXT, status TEXT, constituent_story_ids TEXT)"
    )
    conn.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY, status TEXT)")
    conn.execute(
        "INSERT INTO approval_tickets (story_id, action, status, constituent_story_ids) "
        "VALUES ('v0.33.0', 'release_proposal', 'approved', ?)",
        (json.dumps(["story-1", "story-2"]),),
    )
    conn.execute("INSERT INTO stories VALUES ('story-1', 'done')")
    conn.execute("INSERT INTO stories VALUES ('story-2', 'merged')")
    conn.commit()

    called = []
    monkeypatch.setattr(
        release_sop,
        "execute_post_release_sop",
        lambda *a, **k: called.append(("execute_post_release_sop", a, k)) or {"success": True},
    )
    monkeypatch.setattr(
        release_sop,
        "create_and_push_git_tag",
        lambda *a, **k: called.append(("create_and_push_git_tag", a, k)) or (True, "ok"),
    )
    monkeypatch.setattr(
        release_sop,
        "publish_github_release",
        lambda *a, **k: called.append(("publish_github_release", a, k)) or (True, "ok"),
    )
    def fake_run(*args, **kwargs):
        called.append(("subprocess.run", args, kwargs))
        return subprocess_mod.CompletedProcess(
            args[0], 0, stdout="", stderr=""
        )

    monkeypatch.setattr(subprocess_mod, "run", fake_run)

    try:
        res = check_and_trigger_post_release(conn=conn, repo_root=str(tmp_path))
        assert called == []
        assert res is not None
        assert res["release_version"] == "v0.33.0"
        assert res["blocked"] is True
        assert res["status"] == "blocked"
        assert "#5706" in res["reason"]
    finally:
        conn.close()
