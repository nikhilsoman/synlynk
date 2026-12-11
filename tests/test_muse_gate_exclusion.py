"""Gate exclusion for shadow-harness (muse) reviews (P5.4).

A Muse review must never satisfy the cross-harness gate: Muse jobs are
shadow-only until the policy upgrade decision. Shadow jobs are dispatched
with purpose='shadow_review', so _review_job_for_pr (purpose='review' only)
never matches them.

Fixture style follows tests/test_agent_cli.py::_seed_cross_harness_review_case
(project_dir + monkeypatch + synlynk._get_db); the plan's conn/make_pr
fixtures do not exist in this repo, so seeding is done explicitly here.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import synlynk
import synlynk.db as db

PR_NUMBER = 1991
IMPL_HARNESS = "codex"
IMPL_MODEL = "gpt-6.1-terra"
MUSE_MODEL = "muse-spark-1.3"


def _mock_gh_reviews(monkeypatch):
    import subprocess

    real_run = subprocess.run
    canned = SimpleNamespace(
        returncode=0,
        stdout=json.dumps({"reviews": [{"author": {"login": "qa-app[bot]"}, "submittedAt": "2026-10-04T00:01:00Z"}]}),
    )

    def fake_run(cmd, *a, **k):
        # The trusted-policy read shells out to real git; only gh is canned.
        if isinstance(cmd, (list, tuple)) and cmd and cmd[0] == "git":
            return real_run(cmd, *a, **k)
        return canned

    monkeypatch.setattr("synlynk.db.subprocess.run", fake_run)


def _write_policy(project_dir, extra_merge_authority=None):
    merge_authority = {"cross_harness_review_required": True}
    if extra_merge_authority:
        merge_authority.update(extra_merge_authority)
    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({"overrides": {"merge_authority": merge_authority}}))


def _publish_policy_to_origin_main(directory):
    """Commit the directory's policy.json and point refs/remotes/origin/main at it.

    The shadow-review upgrade is only honoured when it is on the trusted ref, so
    tests that expect an upgrade must put the policy there, not just on disk.
    """
    import subprocess

    def git(*args):
        subprocess.run(["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       check=True, capture_output=True)

    git("init", "-q")
    git("add", "-f", ".synlynk/policy.json")
    git("commit", "-q", "-m", "policy")
    git("update-ref", "refs/remotes/origin/main", "HEAD")


def _seed_case(project_dir, monkeypatch, *, review_harness, review_model,
               reviewer_purpose="review", extra_shadow=None, write_policy=True):
    """Seed impl + review jobs and return an open connection (caller closes)."""
    _mock_gh_reviews(monkeypatch)
    if write_policy:
        _write_policy(project_dir)
    monkeypatch.chdir(project_dir)
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-impl", IMPL_HARNESS, IMPL_HARNESS, "implement issue #1991", "done",
         "2026-10-04T00:00:00", IMPL_MODEL, "implementation"),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, "
        "gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-review", review_harness, review_harness, "review PR #1991", "done",
         "2026-10-04T00:00:01", review_model, reviewer_purpose,
         f"pr:{PR_NUMBER}", "review_posted", "qa-app[bot]", "2026-10-04T00:00:01Z"),
    )
    if extra_shadow is not None:
        shadow_harness, shadow_model = extra_shadow
        # Stand-in purpose: 'shadow_review' (dispatched by P5.2, migration m0044)
        # is not yet in the daemon_jobs purpose CHECK, so 'other' — also not
        # 'review' — exercises the same purpose='review' exclusion filter.
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, "
            "gh_write_target, gh_write_expect, gh_write_author, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("job-shadow", shadow_harness, shadow_harness, "shadow-review PR #1991", "done",
             "2026-10-04T00:00:01", shadow_model, "other",
             f"pr:{PR_NUMBER}", "review_posted", "qa-app[bot]", "2026-10-04T00:00:01Z"),
        )
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?, ?)", ("story-1991", "cross-harness review"))
    for job_id, harness, model, story_id in (
        ("job-impl", IMPL_HARNESS, IMPL_MODEL, "story-1991"),
        ("job-review", review_harness, review_model, None),
    ):
        conn.execute(
            "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("2026-10-04", harness, harness, model, story_id, "test", job_id),
        )
    if extra_shadow is not None:
        shadow_harness, shadow_model = extra_shadow
        conn.execute(
            "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("2026-10-04", shadow_harness, shadow_harness, shadow_model, None, "test", "job-shadow"),
        )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, quality, pr_number) "
        "VALUES (?, ?, ?, ?, ?)",
        ("story-1991", IMPL_HARNESS, IMPL_MODEL, 1.0, PR_NUMBER),
    )
    conn.commit()
    return conn


def test_pr_whose_only_review_is_from_muse_fails_the_cross_harness_gate(project_dir, monkeypatch):
    conn = _seed_case(project_dir, monkeypatch, review_harness="muse", review_model=MUSE_MODEL)
    try:
        ok, reason = db._cross_harness_review_verdict(conn, PR_NUMBER)
    finally:
        conn.close()
    assert ok is False
    assert "shadow" in reason.lower()


def test_muse_review_job_with_purpose_shadow_review_is_not_seen_as_a_review_job(project_dir, monkeypatch):
    # _review_job_for_pr selects purpose='review' only; shadow jobs use purpose='shadow_review'.
    # 'shadow_review' is not yet in the daemon_jobs purpose CHECK (P5.2 migration
    # m0044, parallel slice), so 'other' stands in: also not 'review', so it
    # exercises the same exclusion filter.
    conn = _seed_case(project_dir, monkeypatch, review_harness="muse", review_model=MUSE_MODEL,
                      reviewer_purpose="other")
    try:
        assert db._review_job_for_pr(conn, PR_NUMBER) is None
    finally:
        conn.close()


def test_binding_reviewer_still_passes_when_a_shadow_review_also_exists(project_dir, monkeypatch):
    conn = _seed_case(project_dir, monkeypatch, review_harness="claude", review_model="claude-sonnet-5",
                      extra_shadow=("muse", MUSE_MODEL))
    try:
        ok, _ = db._cross_harness_review_verdict(conn, PR_NUMBER)
    finally:
        conn.close()
    assert ok is True


def test_pr_check_merge_gate_blocks_pr_whose_only_approved_review_is_muse(project_dir, monkeypatch):
    # Verdict-level regression only (calls _cross_harness_review_verdict directly).
    # The real cmd_pr_check path, in every gate mode, is covered by
    # test_pr_check_blocks_a_muse_only_review_in_every_gate_mode below.
    import synlynk.db as db_module
    from types import SimpleNamespace as _NS

    monkeypatch.setattr(
        "synlynk.db.subprocess.run",
        lambda *a, **k: _NS(
            returncode=0,
            stdout=json.dumps(
                {"reviews": [{"author": {"login": "qa-app[bot]"},
                              "state": "APPROVED",
                              "submittedAt": "2026-10-04T00:01:00Z"}]}
            ),
        ),
    )
    _write_policy(project_dir)
    monkeypatch.chdir(project_dir)
    conn = synlynk._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-impl", IMPL_HARNESS, IMPL_HARNESS, "implement issue #1991", "done",
         "2026-10-04T00:00:00", IMPL_MODEL, "implementation"),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, harness, task, status, enqueued_at, resolved_model, purpose, "
        "gh_write_target, gh_write_expect, gh_write_author, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-review", "muse", "muse", "review PR #1991", "done",
         "2026-10-04T00:00:01", MUSE_MODEL, "review",
         f"pr:{PR_NUMBER}", "review_posted", "qa-app[bot]", "2026-10-04T00:00:01Z"),
    )
    conn.execute("INSERT INTO stories (story_id, title) VALUES (?, ?)", ("story-1991", "cross-harness review"))
    for job_id, harness, model, story_id in (
        ("job-impl", IMPL_HARNESS, IMPL_MODEL, "story-1991"),
        ("job-review", "muse", MUSE_MODEL, None),
    ):
        conn.execute(
            "INSERT INTO cost_entries (session_date, agent, harness, model, story_id, cost_source, job_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("2026-10-04", harness, harness, model, story_id, "test", job_id),
        )
    conn.execute(
        "INSERT INTO capability_ratings (story_id, agent, model_version, quality, pr_number) "
        "VALUES (?, ?, ?, ?, ?)",
        ("story-1991", IMPL_HARNESS, IMPL_MODEL, 1.0, PR_NUMBER),
    )
    conn.commit()
    try:
        ok, reason = db_module._cross_harness_review_verdict(conn, PR_NUMBER)
    finally:
        conn.close()
    assert ok is False
    assert "shadow" in reason.lower()


def test_policy_check_merge_blocks_shadow_harness_without_pr_context(tmp_path, monkeypatch, capsys):
    # cmd_policy_check_merge takes no PR number, but the calling harness identity
    # is in the environment: a Muse job must never clear the merge check.
    from synlynk.policy_cli import cmd_policy_check_merge

    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("SYNLYNK_HARNESS_NAME", "muse")
    monkeypatch.delenv("SYNLYNK_EXPECTED_INSTRUCTION_VERSION", raising=False)
    monkeypatch.delenv("SYNLYNK_JOB_LOG", raising=False)
    exit_code = cmd_policy_check_merge(role="qa")
    assert exit_code == 1
    assert "shadow" in capsys.readouterr().out.lower()


def test_policy_check_merge_unaffected_for_binding_harness(tmp_path, monkeypatch, capsys):
    from synlynk.policy_cli import cmd_policy_check_merge

    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("SYNLYNK_HARNESS_NAME", "codex")
    monkeypatch.delenv("SYNLYNK_EXPECTED_INSTRUCTION_VERSION", raising=False)
    monkeypatch.delenv("SYNLYNK_JOB_LOG", raising=False)
    exit_code = cmd_policy_check_merge(role="qa")
    assert exit_code == 0
    assert "cleared to merge" in capsys.readouterr().out


def test_upgraded_shadow_review_policy_lets_muse_satisfy_the_gate(project_dir, monkeypatch):
    # overrides.merge_authority.shadow_review.upgraded defaults to False (covered
    # by the first test); once the upgrade decision sets it, a Muse review counts
    # as binding. This is the policy side of the merge-blocking path: the pr-check
    # merge gate calls _cross_harness_review_verdict, so a False verdict blocks merge.
    _write_policy(project_dir, extra_merge_authority={"shadow_review": {"upgraded": True}})
    _publish_policy_to_origin_main(project_dir)
    conn = _seed_case(project_dir, monkeypatch, review_harness="muse", review_model=MUSE_MODEL,
                      write_policy=False)
    try:
        assert db._shadow_review_upgraded("muse") is True
        ok, _ = db._cross_harness_review_verdict(conn, PR_NUMBER)
    finally:
        conn.close()
    assert ok is True


# ---- #5830 re-review: exclusion must hold through the real pr-check path, any mode ----

import pytest


def _pr_check_with_policy(project_dir, monkeypatch, merge_authority, *, review_harness, review_model,
                          publish=False):
    from synlynk.db import cmd_pr_check

    monkeypatch.setattr("synlynk.db._is_github_remote", lambda: False)
    _mock_gh_reviews(monkeypatch)
    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({
        "overrides": {
            "merge_authority": merge_authority,
            "governs_authority": {"require_linked_goal": True, "require_linked_goal_mode": "observe"},
        }
    }))
    if publish:
        _publish_policy_to_origin_main(project_dir)
    conn = _seed_case(project_dir, monkeypatch, review_harness=review_harness,
                      review_model=review_model, write_policy=False)
    conn.close()
    cmd_pr_check(pr_number=PR_NUMBER)


@pytest.mark.parametrize("merge_authority", [
    {"cross_harness_review_required": True, "cross_harness_review_required_mode": "enforce"},
    {"cross_harness_review_required": True, "cross_harness_review_required_mode": "observe"},
    {"cross_harness_review_required": False},
])
def test_pr_check_blocks_a_muse_only_review_in_every_gate_mode(
        project_dir, monkeypatch, capsys, merge_authority):
    with pytest.raises(SystemExit) as exc:
        _pr_check_with_policy(project_dir, monkeypatch, merge_authority,
                              review_harness="muse", review_model=MUSE_MODEL)
    assert exc.value.code == 1
    assert "shadow-only" in capsys.readouterr().out.lower()


def test_pr_check_does_not_block_a_binding_reviewer_via_the_shadow_rule(project_dir, monkeypatch, capsys):
    # Positive control: the shadow block must not fire for a non-shadow reviewer.
    try:
        _pr_check_with_policy(
            project_dir, monkeypatch,
            {"cross_harness_review_required": True, "cross_harness_review_required_mode": "observe"},
            review_harness="claude", review_model="claude-sonnet-5")
    except SystemExit:
        pass
    assert "shadow-only" not in capsys.readouterr().out.lower()


def test_pr_check_lets_an_upgraded_muse_review_past_the_shadow_rule(project_dir, monkeypatch, capsys):
    try:
        _pr_check_with_policy(
            project_dir, monkeypatch,
            {"cross_harness_review_required": True, "cross_harness_review_required_mode": "observe",
             "shadow_review": {"upgraded": True}},
            review_harness="muse", review_model=MUSE_MODEL, publish=True)
    except SystemExit:
        pass
    assert "shadow-only" not in capsys.readouterr().out.lower()


def test_shadow_only_review_block_is_independent_of_the_required_flag(project_dir, monkeypatch):
    conn = _seed_case(project_dir, monkeypatch, review_harness="muse", review_model=MUSE_MODEL,
                      write_policy=False)
    (project_dir / ".synlynk" / "policy.json").write_text(
        json.dumps({"overrides": {"merge_authority": {"cross_harness_review_required": False}}}))
    try:
        assert "shadow-only" in (db._shadow_only_review_block(conn, PR_NUMBER) or "")
        ok, reason = db._cross_harness_review_verdict(conn, PR_NUMBER)
    finally:
        conn.close()
    assert ok is False and "shadow" in reason.lower()


def test_pr_check_blocks_a_shadow_only_review_before_any_docs_only_merge(
        project_dir, monkeypatch, capsys):
    """The shadow block must run before the docs-only qa auto-merge path, not after it."""
    from synlynk.db import cmd_pr_check

    merge_calls = []
    monkeypatch.setattr("synlynk.db._is_github_remote", lambda: True)
    monkeypatch.setattr("synlynk.db.detect_remote_owner_repo", lambda: ("o", "r"))
    monkeypatch.setattr("synlynk.db.qa_gate_verdict",
                        lambda *a, **k: {"verdict": "green", "reason": "ci green"})
    monkeypatch.setattr("synlynk.db._qa_gate_mode", lambda: "merge-restricted-classes")
    monkeypatch.setattr("synlynk.db._gh_pr_changed_files", lambda _n: ["docs/readme.md"])
    monkeypatch.setattr("synlynk.merge_oracle.require_merge_oracle",
                        lambda **k: merge_calls.append("oracle") or {"merge_allowed": True})
    monkeypatch.setattr("synlynk.policy_cli.cmd_policy_check_merge", lambda role=None: 0)
    real_run = db.subprocess.run

    def fake_run(cmd, *a, **k):
        if isinstance(cmd, list) and cmd[:3] == ["gh", "pr", "merge"]:
            merge_calls.append("merge")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr("synlynk.db.subprocess.run", fake_run)
    policy_path = project_dir / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(json.dumps({"overrides": {"merge_authority": {
        "cross_harness_review_required": True,
        "cross_harness_review_required_mode": "observe"},
        "governs_authority": {"require_linked_goal": True, "require_linked_goal_mode": "observe"}}}))
    _seed_case(project_dir, monkeypatch, review_harness="muse", review_model=MUSE_MODEL,
               write_policy=False).close()
    with pytest.raises(SystemExit) as exc:
        cmd_pr_check(pr_number=PR_NUMBER)
    assert exc.value.code == 1
    assert "shadow-only" in capsys.readouterr().out.lower()
    assert merge_calls == []


# ---- #5830 round 4: the upgrade flag must come from the trusted ref, not the worktree ----

def test_worktree_edit_cannot_self_upgrade_a_shadow_harness(project_dir, monkeypatch):
    """origin/main says not upgraded; the caller's own checkout says upgraded -> still blocked."""
    _write_policy(project_dir, extra_merge_authority={"shadow_review": {"upgraded": False}})
    _publish_policy_to_origin_main(project_dir)
    _write_policy(project_dir, extra_merge_authority={"shadow_review": {"upgraded": True}})  # worktree edit
    conn = _seed_case(project_dir, monkeypatch, review_harness="muse", review_model=MUSE_MODEL,
                      write_policy=False)
    try:
        assert db._shadow_review_upgraded("muse") is False
        assert "shadow-only" in (db._shadow_only_review_block(conn, PR_NUMBER) or "")
        ok, _ = db._cross_harness_review_verdict(conn, PR_NUMBER)
    finally:
        conn.close()
    assert ok is False


def test_upgrade_flag_fails_closed_without_a_trusted_ref(project_dir, monkeypatch):
    """No git repo / no origin/main: an on-disk upgraded=true is ignored."""
    _write_policy(project_dir, extra_merge_authority={"shadow_review": {"upgraded": True}})
    monkeypatch.chdir(project_dir)
    assert db._shadow_review_upgraded("muse") is False
