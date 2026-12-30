import json
from contextlib import closing
from subprocess import CompletedProcess

import pytest

import synlynk
from synlynk import db, gh_shim, policy_cli
from synlynk.capability_probe import resolve_capable_dispatch_harness
from synlynk.native_capture import link_session, linked_session_identity


@pytest.fixture
def review_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    reviews = [
        {"author": {"login": actor}, "submittedAt": "2026-12-30T10:01:00Z"}
        for actor in ("binding-qa", "shadow-qa")
    ]

    def review_response(args, **kwargs):
        assert args == ["gh", "pr", "view", "42", "--json", "reviews"]
        return CompletedProcess(args, 0, stdout=json.dumps({"reviews": reviews}))

    monkeypatch.setattr(db.subprocess, "run", review_response)
    with closing(synlynk._get_db()) as conn:
        yield conn


def _insert_review_job(conn, job_id, purpose, task_type, actor, status, session_id=None):
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at, "
        "started_at, completed_at, purpose, task_type, gh_write_target, "
        "gh_write_expect, gh_write_author, session_id) VALUES "
        "(?, ?, 'review brief', ?, '2026-12-30T10:00:00Z', "
        "'2026-12-30T10:00:00Z', '2026-12-30T10:02:00Z', "
        "?, ?, 'pr:42', 'review_posted', ?, ?)",
        (job_id, actor, status, purpose, task_type, actor, session_id),
    )


def _insert_native_review(conn, session_id, harness, model, output_tokens):
    conn.execute(
        "INSERT INTO sessions (session_id, title, opened_at) "
        "VALUES (?, 'Review', datetime('now'))", (session_id,),
    )
    conn.execute(
        "INSERT INTO cost_entries (session_date, session_id, pr_number, agent_role, "
        "harness, model, cost_source, output_tokens) "
        "VALUES (date('now'), ?, 42, 'qa', ?, ?, 'transcript_derived', ?)",
        (session_id, harness, model, output_tokens),
    )
    link_session(conn, session_id, 42, role="reviewer")


@pytest.mark.parametrize("binding_present", [False, True])
def test_shadow_outcomes_leave_binding_gate_identities_unchanged(review_ledger, binding_present):
    conn = review_ledger

    def verdicts():
        return (
            db._review_job_for_pr(conn, 42),
            db._review_identity_from_native_cost_entry(conn, 42),
            linked_session_identity(conn, 42, "reviewer"),
        )

    if binding_present:
        _insert_review_job(conn, "binding-job", "review", "review", "binding-qa", "completed")
        _insert_native_review(conn, "binding-session", "claude", "binding-model", 10)
        expected = (("binding-job", "binding-qa"), ("claude", "binding-model"),
                    ("claude", "binding-model"))
    else:
        expected = (None, (None, None), None)
    baseline = verdicts()
    assert baseline == expected

    for status in ("completed", "failed", "stale"):
        session_id = f"shadow-session-{status}"
        _insert_native_review(conn, session_id, "muse", "candidate", 100)
        _insert_review_job(conn, f"shadow-{status}", "shadow_review", "shadow-review",
                           "shadow-qa", status, session_id)
        assert verdicts() == baseline, status


def test_shadow_task_type_excludes_job_with_binding_review_purpose(review_ledger):
    _insert_review_job(review_ledger, "malformed-job", "review", "shadow-review",
                       "shadow-qa", "completed")
    assert db._review_job_for_pr(review_ledger, 42) is None


@pytest.fixture
def shadow_job(tmp_path, monkeypatch):
    path = tmp_path / "state.db"
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(path))
    monkeypatch.setenv("SYNLYNK_JOB_ID", "shadow-job")
    monkeypatch.setenv("SYNLYNK_HARNESS_NAME", "codex")
    with synlynk._get_db() as conn:
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at, "
            "purpose, task_type, gh_write_target, gh_write_expect) "
            "VALUES ('shadow-job', 'muse', 'brief', 'completed', datetime('now'), "
            "'shadow_review', 'shadow-review', 'pr:42', 'review_posted')"
        )
    conn.close()
    return path


def test_shadow_job_cannot_merge_with_binding_harness_label(shadow_job, monkeypatch):
    monkeypatch.setattr(gh_shim, "instruction_receipt_merge_refusal", lambda *a, **k: None)
    monkeypatch.setattr(policy_cli, "check_authority", lambda *a, **k: pytest.fail("policy reached"))
    assert policy_cli.cmd_policy_check_merge("qa") == 1


def test_shadow_job_cannot_reach_pr_check_gates(shadow_job, capsys):
    with pytest.raises(SystemExit) as result:
        db.cmd_pr_check(42)
    assert result.value.code == 1
    assert "shadow review jobs" in capsys.readouterr().out


def test_shadow_job_cannot_supply_dispatched_review(shadow_job):
    with synlynk._get_db(read_only=True) as conn:
        assert db._review_job_for_pr(conn, 42) is None
    conn.close()


def test_shadow_job_cannot_use_github_shim(shadow_job):
    assert gh_shim.shadow_harness_refusal(["pr", "review", "42", "--comment"])


def test_shadow_job_cannot_supply_native_review(shadow_job):
    with synlynk._get_db() as conn:
        conn.execute("INSERT INTO sessions (session_id, title, opened_at) VALUES ('s', 'Shadow', datetime('now'))")
        conn.execute("UPDATE daemon_jobs SET session_id='s' WHERE job_id='shadow-job'")
        conn.execute(
            "INSERT INTO cost_entries (session_date, session_id, pr_number, agent_role, harness, model, cost_source) "
            "VALUES (date('now'), 's', 42, 'qa', 'muse', 'candidate', 'transcript_derived')"
        )
        from synlynk.native_capture import link_session
        link_session(conn, "s", 42, role="reviewer")
        assert db._review_identity_from_native_cost_entry(conn, 42) == (None, None)
    conn.close()


def test_review_routing_preserves_explicit_forced_exception():
    assert resolve_capable_dispatch_harness("muse", "brief", task_type="review") != "muse"
    assert resolve_capable_dispatch_harness(
        "muse", "brief", task_type="review", force_agent=True,
    ) == "muse"
