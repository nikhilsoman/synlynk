import json
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from synlynk import flow_control
from synlynk.cli import main


NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)
OLD = NOW - timedelta(days=25)
BOT = "synlynk-synlynk-pm[bot]"


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    config = {}
    monkeypatch.setattr(flow_control, "_load_config", lambda: {"flow_control": {"stale": config}})
    return config


def classify(*, landed=False, mode="enforce", **overrides):
    from synlynk import pr_staleness as stale

    pr = dict(labels=[], files=["docs/a.md"], last_activity=OLD, conflicts=True,
              approved_on_head=False, stale_notice_at=None, roadmap_placement=True)
    pr.update(overrides)
    return stale.classify(pr, now=NOW, main_contains_change=landed, mode=mode)


@pytest.mark.parametrize(("fields", "landed", "mode", "expected"), [
    *[({"labels": [label]}, "abc1234", "enforce", "skip")
      for label in ("release", "parked", "held", "keep-open", "security")],
    *[({"files": [path]}, "abc1234", "enforce", "skip")
      for path in (".synlynk/policy.json", "VERSION", "pyproject.toml", ".github/workflows/ci.yml")],
    ({"approved_on_head": True}, "abc1234", "enforce", "skip"),
    ({"last_activity": NOW - timedelta(days=3)}, False, "enforce", "skip"),
    ({}, False, "enforce", "notice"),
    ({"stale_notice_at": NOW - timedelta(days=8)}, False, "enforce", "close"),
    ({"stale_notice_at": NOW - timedelta(days=6)}, False, "enforce", "skip"),
    ({"conflicts": False}, "abc1234", "enforce", "close_superseded"),
    ({}, "abc1234", "observe", "observe_log"),
    ({"conflicts": None}, "abc1234", "enforce", "skip"),
    ({}, None, "enforce", "skip"),
    ({"roadmap_placement": None}, "abc1234", "enforce", "skip"),
    ({"conflicts": False}, False, "enforce", "skip"),
    ({"roadmap_placement": False, "conflicts": False}, False, "enforce", "skip"),
])
def test_classification(fields, landed, mode, expected):
    assert classify(landed=landed, mode=mode, **fields) == expected


def test_settings_override_thresholds(settings):
    settings.update(days=30, grace_days=10)
    assert classify() == "skip"
    assert classify(last_activity=NOW - timedelta(days=31),
                    stale_notice_at=NOW - timedelta(days=8)) == "skip"


def test_activity_ignores_own_notice_and_keeps_human_comment():
    from synlynk import pr_staleness as stale

    recent = NOW - timedelta(days=1)
    events = [
        {"kind": "commit", "at": OLD},
        {"kind": "review", "at": OLD + timedelta(days=2)},
        {"kind": "comment", "at": NOW, "login": BOT, "body": stale.NOTICE_MARKER},
    ]
    assert stale.last_activity(events, BOT) == OLD + timedelta(days=2)
    events.append({"kind": "comment", "at": recent, "login": "human", "body": stale.NOTICE_MARKER})
    assert stale.last_activity(events, BOT) == recent


def test_renewed_activity_resets_notice(monkeypatch):
    from synlynk import pr_staleness as stale

    current = dict(number=17, labels=["stale"], files=["docs/a.md"], conflicts=True,
                   approved_on_head=False, roadmap_placement=True, head="a" * 40,
                   last_activity=OLD + timedelta(days=2), stale_notice_at=OLD)
    calls = []
    monkeypatch.setattr(stale, "_gh_runner", lambda args, **kwargs: calls.append(args[5:]))
    assert stale.classify(current, now=NOW, main_contains_change=False, mode="enforce") == "notice"
    stale.apply("notice", current, repo="owner/repo")
    assert [call[:2] for call in calls] == [["pr", "edit"], ["pr", "edit"], ["pr", "comment"]]
    assert "--remove-label" in calls[0]
    assert "--add-label" in calls[1]
    current["stale_notice_at"] = NOW
    assert stale.classify(current, now=NOW, main_contains_change=False, mode="enforce") == "skip"
    assert stale.classify(current, now=NOW + timedelta(days=7), main_contains_change=False,
                          mode="enforce") == "close"


@pytest.mark.parametrize("action", ["close", "close_superseded"])
def test_close_names_reason_and_keeps_branch(monkeypatch, action):
    from synlynk import pr_staleness as stale

    calls = []
    monkeypatch.setattr(stale, "_gh_runner", lambda args, **kwargs: calls.append(args))
    stale.apply(action, {"number": 17}, landing_sha="abc1234", repo="owner/repo")
    assert len(calls) == 1
    assert calls[0][:8] == ["synlynk", "gh", "--role", "pm", "--", "pr", "close", "17"]
    assert "--delete-branch" not in calls[0]
    assert ("superseded" if action == "close_superseded" else "conflict") in calls[0][-1].lower()
    if action == "close_superseded":
        assert stale.landing_sha_for_comment("abc1234") in calls[0][-1]


def test_supersession_finds_other_landing_commit(tmp_path):
    from synlynk import pr_staleness as stale

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True)

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    target = tmp_path / "file"
    target.write_text("old\n")
    git("add", "file")
    git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    target.write_text("new\n")
    patch = git("diff")
    assert stale.main_contains_change(patch, tmp_path) is False
    git("commit", "-qam", "landed independently")
    landing = git("rev-parse", "HEAD").strip()
    (tmp_path / "unrelated").write_text("another change\n")
    git("add", "unrelated")
    git("commit", "-qm", "later commit")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    target.write_text("dirty worktree\n")
    assert stale.main_contains_change(patch, tmp_path) == landing
    assert target.read_text() == "dirty worktree\n"
    assert stale.main_contains_change(None, tmp_path) is None


def test_incomplete_diff_cannot_prove_supersession(tmp_path):
    from synlynk import pr_staleness as stale

    patch = (
        "diff --git a/file b/file\n"
        "new file mode 100644\n--- /dev/null\n+++ b/file\n@@ -0,0 +1 @@\n+new\n"
    )
    assert stale.main_contains_change(patch, tmp_path, expected_files=2) is None


def test_missing_main_commit_is_fetched_without_updating_refs(monkeypatch):
    from synlynk import pr_staleness as stale

    calls = []

    def git(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 1 if len(calls) == 1 else 0)

    monkeypatch.setattr(stale, "_git_runner", git)
    assert stale._ensure_main_commit("a" * 40)
    assert "--no-write-fetch-head" in calls[1]
    assert "--refmap=" in calls[1]
    assert calls[1][-2:] == ["origin", "a" * 40]


def test_first_notice_creates_missing_stale_label(monkeypatch):
    from synlynk import pr_staleness as stale

    calls = []

    def runner(args, **kwargs):
        call = args[5:]
        calls.append(call)
        if call[0] == "api":
            raise subprocess.CalledProcessError(1, args, stderr="gh: Not Found (HTTP 404)")
        return subprocess.CompletedProcess(args, 0, "")

    monkeypatch.setattr(stale, "_gh_runner", runner)
    stale.apply("notice", {"number": 17, "head": "a" * 40, "labels": []}, repo="owner/repo")
    assert [call[:2] for call in calls[1:]] == [
        ["label", "create"], ["pr", "edit"], ["pr", "comment"],
    ]
    assert "--add-label" in calls[2]
    assert stale.NOTICE_MARKER in calls[3][-1]


def test_roadmap_placement_uses_dispatch_story_and_linked_issue(monkeypatch, tmp_path):
    from synlynk import pr_staleness as stale

    db = tmp_path / "roadmap.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE stories (story_id, gh_issue, goal_id);
            CREATE TABLE goals (goal_id);
            CREATE TABLE roadmap_phases (story_id);
            CREATE TABLE goal_contributions (story_id, goal_id);
            CREATE TABLE daemon_jobs (story_id, worktree_branch);
            INSERT INTO stories VALUES ('story-a', '7', 'g1');
            INSERT INTO goals VALUES ('g1');
            INSERT INTO daemon_jobs VALUES ('story-a', 'dispatch/codex/job-01');
        """)
    monkeypatch.setattr(flow_control, "_get_db", lambda: sqlite3.connect(db))
    references = []
    monkeypatch.setattr(stale, "_gh_runner", lambda args, **kwargs: subprocess.CompletedProcess(
        args, 0, json.dumps({"closingIssuesReferences": references}),
    ))
    pr = {"number": 17, "dispatch_branch": "dispatch/codex/job-01"}
    assert stale._roadmap_placement("owner/repo", pr) is True
    pr["dispatch_branch"] = None
    assert stale._roadmap_placement("owner/repo", pr) is False
    references.append({"number": 7, "url": "https://github.com/other/project/issues/7"})
    assert stale._roadmap_placement("owner/repo", pr) is False
    references.append({"number": 7, "url": "https://github.com/owner/repo/issues/7"})
    assert stale._roadmap_placement("owner/repo", pr) is True
    monkeypatch.setattr(flow_control, "_get_db", lambda: None)
    assert stale._roadmap_placement("owner/repo", pr) is None


@pytest.mark.parametrize(("enforce", "dry_run", "advance_main", "expected_write"), [
    (False, False, False, ["comment"]),
    (True, True, False, []),
    (True, False, False, ["close"]),
    (True, False, True, []),
])
@pytest.mark.parametrize("backdated_push", [False, True])
def test_real_pr_stale_command(monkeypatch, tmp_path, settings, enforce, dry_run, advance_main,
                               expected_write, backdated_push):
    from synlynk import pr_staleness as stale

    if enforce:
        settings["mode"] = "enforce"
    db = tmp_path / "flow.db"
    monkeypatch.setattr(flow_control, "_get_db", lambda: sqlite3.connect(db))
    monkeypatch.setattr(stale, "_current_repo_slug", lambda: "owner/repo")
    monkeypatch.setattr(stale, "_roadmap_placement", lambda *args: True)
    monkeypatch.setattr(stale, "_ensure_main_commit", lambda sha: True)
    monkeypatch.setattr(stale, "_now", lambda: NOW)
    monkeypatch.setattr(stale, "main_contains_change", lambda *args, **kwargs: "abc1234")
    head = "a" * 40
    pull = dict(number=17, state="open", mergeable=True, title="Update docs",
                updated_at=(NOW if backdated_push else OLD).isoformat(),
                changed_files=1, created_at=OLD.isoformat(),
                head={"sha": head}, base={"ref": "main", "sha": "b" * 40}, labels=[])
    responses = {
        "pulls?state=open&per_page=100": [[pull]],
        "pulls/17": pull,
        "pulls/17/files?per_page=100": [[{"filename": "docs/a.md", "status": "modified", "patch": "@@"}]],
        **{f"{path}?per_page=100": [[]] for path in
           ("pulls/17/commits", "pulls/17/reviews", "pulls/17/comments", "issues/17/comments")},
        "branches/main": {"commit": {"sha": "b" * 40}},
    }
    writes = []

    def runner(args, **kwargs):
        assert args[:5] == ["synlynk", "gh", "--role", "pm", "--"]
        if args[5] == "api":
            return subprocess.CompletedProcess(args, 0, json.dumps(responses[args[-1].split("repos/owner/repo/")[1]]))
        if args[5:7] == ["pr", "diff"]:
            if advance_main:
                responses["branches/main"] = {"commit": {"sha": "c" * 40}}
            return subprocess.CompletedProcess(args, 0, "diff")
        writes.append(args[6])
        return subprocess.CompletedProcess(args, 0, "")

    monkeypatch.setattr(stale, "_gh_runner", runner)
    assert main(["pr", "stale", *(["--dry-run"] if dry_run else [])]) in (0, None)
    assert writes == ([] if backdated_push else expected_write)
    if not backdated_push and (not enforce or dry_run):
        with sqlite3.connect(db) as conn:
            item, kind, detail = conn.execute("SELECT item, kind, detail FROM flow_control_events").fetchone()
        assert (item, kind) == ("stale", "observe_log")
        assert json.loads(detail)["would_do"] == "close_superseded"
