import pytest

import synlynk
from synlynk import db, gh_shim, policy_cli
from synlynk.capability_probe import resolve_capable_dispatch_harness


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
