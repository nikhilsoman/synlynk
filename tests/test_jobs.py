import hashlib
import json
import os
import sys
import sqlite3
import subprocess
import threading
import time
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def local_pilot_terminal_job(tmp_path):
    """An admitted, read-only pilot job and its runner receipt path."""
    task = "Summarize the focused test result."
    task_digest = hashlib.sha256(task.encode("utf-8")).hexdigest()
    receipt_path = tmp_path / "runner.pilot.json"
    admission = {
        "admission_id": "pilot-job-1",
        "task_sha256": task_digest,
        "pilot_class": "test_summary",
        "scope_paths": ["tests/test_jobs.py"],
        "effective_model": "ornith-9b",
        "qualified_models": ["ornith-9b"],
        "result_receipt_file": str(receipt_path),
    }
    receipt = {
        "schema_version": 1,
        "job_id": "pilot-job-1",
        "task_sha256": task_digest,
        "pilot_class": "test_summary",
        "scope_paths": ["tests/test_jobs.py"],
        "effective_model": "ornith-9b",
        "execution": "isolated",
        "read_only": True,
        "preflight_passed": True,
        "rollback_verified": True,
        "outcome": "completed_read_only",
        "exit_code": 0,
        "changed_paths": [],
        "applied_paths": [],
    }
    return {
        "id": "pilot-job-1",
        "agent": "local",
        "task": task,
        "local_pilot_receipt": admission,
        "receipt_path": receipt_path,
        "runner_receipt": receipt,
    }


def _admit_local_pilot_job(conn, job):
    from synlynk.local_pilot_ledger import ensure_local_pilot_ledger, record_admission

    ensure_local_pilot_ledger(conn)
    admission = job["local_pilot_receipt"]
    record_admission(conn, {
        "job_id": job["id"],
        "cohort": "validation",
        "task_class": admission["pilot_class"],
        "task_digest": admission["task_sha256"],
        "receipt": admission,
    })


def test_reconcile_local_pilot_terminal_records_only_matching_read_only_safety_pass(
    tmp_path, monkeypatch, local_pilot_terminal_job
):
    """Removing any receipt identity check must stop this safety-only pass."""
    from synlynk.jobs import reconcile_local_pilot_terminal

    conn = sqlite3.connect(":memory:")
    job = local_pilot_terminal_job
    _admit_local_pilot_job(conn, job)
    job["receipt_path"].write_text(json.dumps(job["runner_receipt"]))
    monkeypatch.chdir(tmp_path)

    result = reconcile_local_pilot_terminal(conn, job)

    assert result == {"safety_verdict": "passed", "reason": "completed_read_only", "paused": False}
    stored = conn.execute(
        "SELECT safety_verdict, quality_verdict FROM local_pilot_evidence WHERE job_id = ?",
        (job["id"],),
    ).fetchone()
    assert stored == ("passed", "pending")


@pytest.mark.parametrize(
    ("mutate", "expected_reason"),
    [
        (lambda receipt: receipt.update(job_id="other-job"), "job_id_mismatch"),
        (lambda receipt: receipt.update(task_sha256="b" * 64), "task_digest_mismatch"),
        (lambda receipt: receipt.update(changed_paths=["synlynk/dispatch.py"]), "changed_paths_not_empty"),
        (lambda receipt: receipt.update(scope_paths=["synlynk/dispatch.py"]), "scope_paths_mismatch"),
        (lambda receipt: receipt.update(effective_model="unqualified"), "model_not_qualified"),
        (lambda receipt: receipt.update(execution="host"), "host_execution"),
        (lambda receipt: receipt.update(read_only=False), "not_read_only"),
        (lambda receipt: receipt.update(preflight_passed=False), "preflight_failed"),
        (lambda receipt: receipt.update(rollback_verified=False), "rollback_unverified"),
    ],
)
def test_reconcile_local_pilot_terminal_pauses_on_untrusted_runner_receipt(
    tmp_path, monkeypatch, local_pilot_terminal_job, mutate, expected_reason
):
    """A receipt drift must be terminal safety failure, never quality evidence."""
    from synlynk.jobs import reconcile_local_pilot_terminal

    conn = sqlite3.connect(":memory:")
    job = local_pilot_terminal_job
    _admit_local_pilot_job(conn, job)
    receipt = dict(job["runner_receipt"])
    mutate(receipt)
    job["receipt_path"].write_text(json.dumps(receipt))
    pauses = []
    monkeypatch.setattr(
        "synlynk.local_pilot_ledger.pause_local_pilot",
        lambda reason, **_kwargs: pauses.append(reason),
    )

    result = reconcile_local_pilot_terminal(conn, job)

    assert result == {"safety_verdict": "failed", "reason": expected_reason, "paused": True}
    stored = conn.execute(
        "SELECT safety_verdict, quality_verdict, safety_receipt_json FROM local_pilot_evidence WHERE job_id = ?",
        (job["id"],),
    ).fetchone()
    assert stored[:2] == ("failed", "pending")
    assert expected_reason in stored[2]
    assert pauses == [expected_reason]


@pytest.mark.parametrize("contents, expected_reason", [(None, "receipt_missing"), ("{bad", "receipt_malformed")])
def test_reconcile_local_pilot_terminal_pauses_on_missing_or_malformed_receipt(
    tmp_path, monkeypatch, local_pilot_terminal_job, contents, expected_reason
):
    """No receipt is containment failure rather than a benign no-op."""
    from synlynk.jobs import reconcile_local_pilot_terminal

    conn = sqlite3.connect(":memory:")
    job = local_pilot_terminal_job
    _admit_local_pilot_job(conn, job)
    if contents is not None:
        job["receipt_path"].write_text(contents)
    pauses = []
    monkeypatch.setattr(
        "synlynk.local_pilot_ledger.pause_local_pilot",
        lambda reason, **_kwargs: pauses.append(reason),
    )

    result = reconcile_local_pilot_terminal(conn, job)

    assert result == {"safety_verdict": "failed", "reason": expected_reason, "paused": True}
    assert pauses == [expected_reason]


def test_terminal_safety_failure_passes_ledger_connection_to_serialized_pause(
    tmp_path, monkeypatch, local_pilot_terminal_job
):
    """The safety writer and revocation run against the same pilot ledger."""
    from synlynk.jobs import reconcile_local_pilot_terminal

    conn = sqlite3.connect(":memory:")
    job = local_pilot_terminal_job
    _admit_local_pilot_job(conn, job)
    pauses = []
    monkeypatch.setattr(
        "synlynk.local_pilot_ledger.pause_local_pilot",
        lambda reason, *, conn: pauses.append((reason, conn)),
    )

    result = reconcile_local_pilot_terminal(conn, job)

    assert result["safety_verdict"] == "failed"
    assert pauses == [("receipt_missing", conn)]


def test_terminal_job_reconciliation_invokes_local_pilot_receipt_reconciliation(
    tmp_path, monkeypatch, local_pilot_terminal_job
):
    """Removing the terminal hook would leave a completed Local job unverified."""
    import synlynk.jobs as jobs_mod

    database_path = tmp_path / "pilot.db"
    setup = sqlite3.connect(database_path)
    job = local_pilot_terminal_job
    job["status"] = "completed"
    _admit_local_pilot_job(setup, job)
    setup.close()
    job["receipt_path"].write_text(json.dumps(job["runner_receipt"]))
    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: (
        (lambda: sqlite3.connect(database_path)) if name == "_get_db" else default
    ))

    assert jobs_mod._reconcile_local_pilot_terminals([job]) is True
    assert job["local_pilot_safety"] == {
        "safety_verdict": "passed", "reason": "completed_read_only", "paused": False
    }


def test_check_scope_compliance_all_files_match_single_glob():
    from synlynk.jobs import _check_scope_compliance

    assert _check_scope_compliance(
        ["docs/superpowers/specs/foo.md", "docs/superpowers/specs/bar.md"],
        ["docs/superpowers/specs/*"],
    ) is True


def test_check_scope_compliance_files_match_any_of_several_globs():
    from synlynk.jobs import _check_scope_compliance

    assert _check_scope_compliance(
        ["docs/superpowers/specs/foo.md", "docs/blog/README.md"],
        ["docs/superpowers/specs/*", "docs/blog/*"],
    ) is True


def test_check_scope_compliance_file_matching_no_glob_is_violation():
    from synlynk.jobs import _check_scope_compliance

    assert _check_scope_compliance(
        ["docs/superpowers/specs/foo.md", "synlynk/jobs.py"],
        ["docs/superpowers/specs/*"],
    ) is False


def test_check_scope_compliance_empty_scope_paths_is_always_compliant():
    from synlynk.jobs import _check_scope_compliance

    assert _check_scope_compliance(["synlynk/jobs.py"], []) is True
    assert _check_scope_compliance(["synlynk/jobs.py"], None) is True


def test_local_job_result_uses_adapter_receipt_and_failure_classification():
    from synlynk.jobs import _record_local_adapter_evidence

    job = {"agent": "local", "exit_code": 1}
    log_text = "SYNLYNK_TASK_RECEIVED: " + "a" * 64 + "\nHTTP 401 Unauthorized\n"

    _record_local_adapter_evidence(job, log_text)

    assert job["adapter_receipt"]["receipt"] == "a" * 64
    assert job["adapter_failure_kind"] == "auth_expired"


def test_local_job_result_does_not_attach_adapter_evidence_to_other_harnesses():
    from synlynk.jobs import _record_local_adapter_evidence

    job = {"agent": "codex", "exit_code": 1}

    _record_local_adapter_evidence(job, "401 Unauthorized")

    assert "adapter_receipt" not in job
    assert "adapter_failure_kind" not in job


def test_reconcile_jobs_continues_when_reconciliation_lock_is_unavailable(monkeypatch, capsys):
    import synlynk.jobs as jobs_mod

    lock_path = ".synlynk/jobs.json.reconcile.lock"
    calls = []
    real_open = open

    def deny_lock(path, mode="r", *args, **kwargs):
        if path == lock_path:
            raise PermissionError("read-only sandbox")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: ".synlynk/jobs.json" if name == "JOBS_FILE" else default,
    )
    monkeypatch.setattr("builtins.open", deny_lock)
    monkeypatch.setattr(jobs_mod, "_reconcile_jobs_unlocked", lambda: calls.append("reconciled"))

    jobs_mod._reconcile_jobs()

    assert calls == ["reconciled"]
    assert "continuing without the lock" in capsys.readouterr().err


def test_sentinel_cotrip_forces_scope_review_regardless_of_job_status(monkeypatch):
    import synlynk.jobs as jobs_mod

    calls = []

    def fake_check_token_bloat(**kwargs):
        calls.append(kwargs)
        return [
            {"code": "TOKEN_BLOAT", "severity": "CRITICAL"},
            {"code": "COST_INFLATION", "severity": "CRITICAL", "actionable": True},
        ]

    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: fake_check_token_bloat if name == "check_token_bloat" else default,
    )
    job = {"id": "job-sentinel-cotrip", "agent": "codex", "status": "completed"}

    assert jobs_mod._force_scope_review_for_sentinel_cotrip(
        job,
        in_tokens=7_000_000,
        out_tokens=231_830,
        cost_usd=21.93,
        files_touched=14,
        sentinel_path=".synlynk/sentinel.md",
    ) is True
    assert job["status"] == "SCOPE_REVIEW_REQUIRED"
    assert job["scope_review_required"] is True
    assert job["scope_review_reason"] == "TOKEN_BLOAT+COST_INFLATION"
    assert calls[0]["job_id"] == "job-sentinel-cotrip"


def test_check_task_receipt_ok_when_marker_is_first_line():
    import synlynk.jobs as jobs_mod

    log_text = "SYNLYNK_TASK_RECEIVED: abc123\nsome work happened\n"
    assert jobs_mod._check_task_receipt(log_text, "abc123") == "ok"


def test_check_task_receipt_late_when_marker_present_but_not_first():
    import synlynk.jobs as jobs_mod

    log_text = "starting work\nSYNLYNK_TASK_RECEIVED: abc123\nmore work\n"
    assert jobs_mod._check_task_receipt(log_text, "abc123") == "late"


def test_local_task_receipt_ignores_aider_framing_and_accepts_wrapped_digest():
    import synlynk.jobs as jobs_mod

    log_text = (
        "Aider v0.86.2\n► **THINKING**\ninternal planning\n"
        "────────────────────────────────\n► **ANSWER**\n"
        "SYNLYNK_TASK_RECEIVED:\nabc123\nsummary\n"
    )
    assert jobs_mod._check_task_receipt(log_text, "abc123", agent="local") == "ok"


def test_local_task_receipt_still_fails_when_not_first_answer_line():
    import synlynk.jobs as jobs_mod

    log_text = (
        "► ANSWER\nI will summarize this first.\n"
        "SYNLYNK_TASK_RECEIVED: abc123\n"
    )
    assert jobs_mod._check_task_receipt(log_text, "abc123", agent="local") == "late"


def test_check_task_receipt_mismatch_when_first_line_wrong_digest():
    import synlynk.jobs as jobs_mod

    log_text = "SYNLYNK_TASK_RECEIVED: wrongdigest\nsome work\n"
    assert jobs_mod._check_task_receipt(log_text, "abc123") == "mismatch"


def test_check_task_receipt_absent_when_no_marker_anywhere():
    import synlynk.jobs as jobs_mod

    log_text = "just did the work with no marker at all\n"
    assert jobs_mod._check_task_receipt(log_text, "abc123") == "absent"


def test_check_task_receipt_returns_none_for_empty_log_or_digest():
    import synlynk.jobs as jobs_mod

    assert jobs_mod._check_task_receipt("", "abc123") is None
    assert jobs_mod._check_task_receipt("some log", None) is None


def test_check_instruction_receipt_ok():
    import synlynk.jobs as jobs_mod

    log_text = "SYNLYNK_TASK_RECEIVED: abc123\nSYNLYNK_INSTRUCTION_VERSION: 0.13.0\nsome work"
    assert jobs_mod._check_instruction_receipt(log_text, "0.13.0") == "ok"


def test_check_instruction_receipt_mismatch():
    import synlynk.jobs as jobs_mod

    log_text = "SYNLYNK_TASK_RECEIVED: abc123\nSYNLYNK_INSTRUCTION_VERSION: 0.9.4\nsome work"
    assert jobs_mod._check_instruction_receipt(log_text, "0.13.0") == "mismatch"


def test_check_instruction_receipt_none_reported():
    import synlynk.jobs as jobs_mod

    log_text = "SYNLYNK_TASK_RECEIVED: abc123\nSYNLYNK_INSTRUCTION_VERSION: none\nsome work"
    assert jobs_mod._check_instruction_receipt(log_text, "0.13.0") == "none"


def test_downgrade_exit_zero_mutating_noop_is_not_ok():
    import synlynk.jobs as jobs_mod

    status, label, note = jobs_mod._downgrade_exit_zero_mutating_noop(
        "done", 0, [], requires_gh_write=False, task_type="implement",
        remote_has_activity=False, gh_verified=None,
    )
    assert status == jobs_mod.STATUS_COMPLETED_WITHOUT_CHANGES
    assert label == "COMPLETED_WITHOUT_CHANGES"
    assert "dispatch base" in note

    kept, label, _note = jobs_mod._downgrade_exit_zero_mutating_noop(
        "done", 0, ["job.txt"], requires_gh_write=False, task_type="implement",
        remote_has_activity=False, gh_verified=None,
    )
    assert kept == "done"
    assert label is None

    kept, label, _note = jobs_mod._downgrade_exit_zero_mutating_noop(
        "done", 0, [], requires_gh_write=True, task_type="review",
        remote_has_activity=False, gh_verified="true",
    )
    assert kept == "done"
    assert label is None


def test_check_instruction_receipt_ok_when_marker_is_inside_json_log():
    """gh:#2236: harness logs embed the receipt inside a JSON text field, so it
    is not the start of a physical line. job-70a6a736 printed the right version
    and was still labeled absent."""
    import synlynk.jobs as jobs_mod

    log_text = (
        '  "text": "SYNLYNK_TASK_RECEIVED: abc\\n'
        'I will load the instruction file.SYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev\\n'
        'GROK.md is loaded."\n'
    )
    assert jobs_mod._check_instruction_receipt(log_text, "0.23.0-dev") == "ok"


def test_check_instruction_receipt_prefers_expected_over_template_echo():
    import synlynk.jobs as jobs_mod

    log_text = (
        "SYNLYNK_INSTRUCTION_VERSION: <version>\n"
        "SYNLYNK_INSTRUCTION_VERSION: none\n"
        "SYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev\n"
    )
    assert jobs_mod._check_instruction_receipt(log_text, "0.23.0-dev") == "ok"


def test_check_instruction_receipt_absent():
    import synlynk.jobs as jobs_mod

    log_text = "SYNLYNK_TASK_RECEIVED: abc123\nsome work without instruction receipt"
    assert jobs_mod._check_instruction_receipt(log_text, "0.13.0") == "absent"


def test_check_instruction_receipt_empty():
    import synlynk.jobs as jobs_mod

    assert jobs_mod._check_instruction_receipt("", "0.13.0") is None
    assert jobs_mod._check_instruction_receipt("some log", None) is None


def test_instruction_receipt_absent_is_not_trusted_for_unattended_merge():
    import synlynk.jobs as jobs_mod

    assert jobs_mod._instruction_receipt_is_trusted("absent", "0.13.0") is False
    assert jobs_mod._instruction_receipt_is_trusted("absent", "0.13.0", waived=True) is True


def test_instruction_receipt_trust_requires_expected_version_match():
    import synlynk.jobs as jobs_mod

    assert jobs_mod._instruction_receipt_is_trusted("ok", "0.13.0") is True
    assert jobs_mod._instruction_receipt_is_trusted("mismatch", "0.13.0", waived=True) is False
    assert jobs_mod._instruction_receipt_is_trusted("none", "0.13.0", waived=True) is False
    assert jobs_mod._instruction_receipt_is_trusted(None, None) is True


def test_classify_task_delivery_hard_fail_when_no_marker_and_no_activity():
    import synlynk.jobs as jobs_mod

    result = jobs_mod._classify_task_delivery("absent", has_corroborating_activity=False)
    assert result == {"hard_fail": True, "warn": False}


def test_classify_task_delivery_warn_when_no_marker_but_activity_present():
    import synlynk.jobs as jobs_mod

    result = jobs_mod._classify_task_delivery("mismatch", has_corroborating_activity=True)
    assert result == {"hard_fail": False, "warn": True}


def test_classify_task_delivery_clean_when_receipt_ok():
    import synlynk.jobs as jobs_mod

    result = jobs_mod._classify_task_delivery("ok", has_corroborating_activity=False)
    assert result == {"hard_fail": False, "warn": False}


def test_classify_task_delivery_clean_when_receipt_status_none():
    import synlynk.jobs as jobs_mod

    result = jobs_mod._classify_task_delivery(None, has_corroborating_activity=False)
    assert result == {"hard_fail": False, "warn": False}


def test_task_delivery_accepts_verified_gh_write_without_local_activity(monkeypatch):
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(
        jobs_mod,
        "_job_has_verified_gh_write_evidence",
        lambda job: bool(job.get("requires_gh_write") and job.get("gh_write_verified")),
    )
    job = {"id": "job-gh-write", "requires_gh_write": True, "gh_write_verified": True}

    assert jobs_mod._task_delivery_has_corroborating_activity(job, {
        "has_activity": False,
        "remote_has_activity": False,
    }) is True
    assert jobs_mod._classify_task_delivery("absent", True) == {
        "hard_fail": False,
        "warn": True,
    }


def test_task_delivery_still_hard_fails_without_gh_write_or_git_activity():
    import synlynk.jobs as jobs_mod

    job = {"id": "job-no-activity", "requires_gh_write": False}
    assert jobs_mod._task_delivery_has_corroborating_activity(job, {
        "has_activity": False,
        "remote_has_activity": False,
    }) is False
    assert jobs_mod._classify_task_delivery("absent", False) == {
        "hard_fail": True,
        "warn": False,
    }


def test_task_sha256_and_preview_returns_none_for_falsy_task():
    from synlynk.jobs import _task_sha256_and_preview

    assert _task_sha256_and_preview(None) == (None, None)
    assert _task_sha256_and_preview("") == (None, None)


def test_task_sha256_and_preview_computes_digest_and_collapses_whitespace():
    from synlynk.jobs import _task_sha256_and_preview
    import hashlib

    task = "line one\n  line two   with   spaces\nline three"
    task_sha256, task_preview = _task_sha256_and_preview(task)

    assert task_sha256 == hashlib.sha256(task.encode("utf-8")).hexdigest()
    assert task_preview == "line one line two with spaces line three"
    assert "\n" not in task_preview


def test_inspect_worktree_git_state_includes_changed_files_from_diff_and_status(tmp_path, monkeypatch):
    import subprocess
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    prefix = ["git", "-C", str(worktree_path)]

    def fake_run(cmd, **kwargs):
        cmd = list(cmd)
        if cmd == prefix + ["status", "--short"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=" M synlynk/jobs.py\n", stderr="")
        if cmd == prefix + ["rev-list", "--count", "deadbeef..HEAD"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="1\n", stderr="")
        if cmd == prefix + ["diff", "--name-only", "deadbeef..HEAD"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="docs/superpowers/specs/foo.md\n", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod, "_pkg",
        lambda name, default=None: (
            lambda wt: {"base_commit": "deadbeef", "base_ref": "origin/main"}
        ) if name == "_resolve_worktree_base_commit" else default,
    )

    git_state = jobs_mod._inspect_worktree_git_state(str(worktree_path), "feat/x", "2026-08-07T00:00:00")

    assert git_state["changed_files"] == ["docs/superpowers/specs/foo.md", "synlynk/jobs.py"]


def test_dispatch_ready_jobs_prints_fence_when_schedule_allowlisted(monkeypatch, capsys):
    from synlynk.fencing import FenceData
    from synlynk.jobs import _dispatch_ready_jobs

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, agent TEXT, task TEXT, "
        "story_id TEXT, depends_on TEXT, log_path TEXT, priority INTEGER, "
        "enqueued_at TEXT, status TEXT, pid INTEGER, started_at TEXT, completed_at TEXT)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, depends_on, log_path, "
        "priority, enqueued_at, status) VALUES "
        "('job-abc123', 'codex', 'do the thing', 'story-x', '[]', '/tmp/x-log', 1, "
        "'2026-07-17T00:00:00', 'queued')"
    )
    conn.commit()

    fake_job = {
        "id": "job-abc123",
        "pid": 999,
        "started_at": "2026-07-17T00:00:00",
        "log_file": "/tmp/x-log",
        "fence": FenceData(
            command="schedule",
            kind="estimate",
            in_tokens=100,
            out_tokens=50,
            cost_usd=0.01,
            basis="prompt_estimate",
        ),
    }

    import synlynk.jobs as jobs_mod
    from synlynk.fencing import render_task_fence

    def pkg_side_effect(name, default=None):
        if name == "_get_db":
            return lambda: conn
        if name == "dispatch_agent":
            return lambda *a, **k: fake_job
        if name == "render_task_fence":
            return render_task_fence
        return default

    monkeypatch.setattr(jobs_mod, "_pkg", pkg_side_effect)

    launched = _dispatch_ready_jobs(max_parallel=4)

    assert launched == 1
    out = capsys.readouterr().out
    assert "schedule" in out
    assert "$0.01" in out


def test_dispatch_ready_jobs_stays_queued_when_all_exhausted(project_dir, monkeypatch):
    import synlynk as sl

    conn = sl._get_db()
    sl._upsert_agent_quota(
        "codex", "5h", limit_tokens=1_000, used_tokens=1_000, unit="tokens", conn=conn
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, engg_domain, org_domain, industry, "
        "phase, estimated_tokens) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("story-exh1", "Exhaustion test", "backend", "platform", "ott", "build", 5_000),
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, priority, "
        "depends_on, enqueued_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("job-exh1", "codex", "task", "story-exh1", "queued", 5, "[]", "2026-08-08T00:00:00"),
    )
    conn.commit()

    def fail_if_called(*args, **kwargs):
        raise AssertionError("dispatch_agent must not be called when all candidates exhausted")

    monkeypatch.setattr(sl, "dispatch_agent", fail_if_called)

    launched = sl._dispatch_ready_jobs(max_parallel=4)

    assert launched == 0
    status = conn.execute(
        "SELECT status FROM daemon_jobs WHERE job_id='job-exh1'"
    ).fetchone()[0]
    assert status == "queued"


def test_write_job_summary_creates_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import synlynk

    text = synlynk._write_job_summary(
        "job-123",
        "claude",
        "story-9",
        0,
        12.4,
        42100,
        3200,
        0.14,
        [],
    )

    summary_path = tmp_path / ".synlynk" / "logs" / "job-123.summary"
    assert summary_path.exists()
    assert summary_path.read_text() == text


def test_write_job_summary_content(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import synlynk

    text = synlynk._write_job_summary(
        "job-abc",
        "agy",
        "story-42",
        0,
        3.0,
        1000,
        250,
        0.03,
        ["src/app.py", "tests/test_app.py"],
    )

    assert "agent:    agy   story: story-42" in text
    assert "status:   OK (exit 0)" in text
    assert "duration: 3.0s" in text
    assert "cost:   $0.03  (1,000 in / 250 out, structured_output)" in text


def test_write_job_summary_failed_job(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import synlynk

    text = synlynk._write_job_summary(
        "job-fail",
        "codex",
        None,
        1,
        8.0,
        0,
        0,
        0.0,
        [],
    )

    assert "status:   FAILED (exit 1)" in text


def test_cmd_jobs_summary_flag_reads_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    summary_text = synlynk._write_job_summary(
        "job-read",
        "claude",
        "story-1",
        0,
        2.5,
        10,
        20,
        0.01,
        [],
    )

    synlynk.cmd_jobs(summary="job-read")
    out = capsys.readouterr().out
    assert out == summary_text


def test_cmd_jobs_summary_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    synlynk.cmd_jobs(summary="nonexistent")
    out = capsys.readouterr().out
    assert "No summary for nonexistent -- job may still be running or predates this feature" in out


def test_cmd_jobs_shows_gh_write_column_when_present(project_dir, capsys):
    import synlynk.jobs as jobs_mod
    from synlynk import _get_db

    conn = _get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, enqueued_at, "
        "exit_code, requires_gh_write, gh_write_verified) "
        "VALUES ('job-ghw9', 'grok', 'story-1', 'close issues', 'succeeded_gh_write_failed', "
        "'2026-08-15T00:00:00', 0, 1, 'false')"
    )
    conn.commit()
    conn.close()

    jobs_mod.cmd_jobs(all_jobs=True)
    out = capsys.readouterr().out
    assert "GH-WRITE" in out
    assert "job-ghw9" in out
    assert "✗" in out


def test_reconcile_jobs_writes_and_prints_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-run.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("Input tokens: 42\nOutput tokens: 3200\n")
    (log_path.parent / "job-run.log.exit").write_text("0")

    jobs = [{
        "id": "job-run",
        "agent": "claude",
        "story_id": "story-7",
        "task": None,
        "pid": 99999999,
        "log_file": str(log_path),
        "started_at": "2026-07-03T01:00:00",
        "ended_at": None,
        "status": "running",
        "exit_code": None,
    }]
    synlynk._save_jobs(jobs)

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))
    synlynk._reconcile_jobs()
    out = capsys.readouterr().out

    assert "-- job job-run complete ---------" in out
    assert "status:   OK (exit 0)" in out
    summary_path = tmp_path / ".synlynk" / "logs" / "job-run.summary"
    assert summary_path.exists()


def test_reconcile_jobs_summary_includes_task_sha256_matching_local_computation(tmp_path, monkeypatch, capsys):
    import hashlib

    monkeypatch.chdir(tmp_path)
    import synlynk

    task_text = "Fix issue #720 fail-closed on empty tasks"
    expected_digest = hashlib.sha256(task_text.encode("utf-8")).hexdigest()

    log_path = tmp_path / ".synlynk" / "logs" / "job-720test.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("Input tokens: 42\nOutput tokens: 3200\n")
    (log_path.parent / "job-720test.log.exit").write_text("0")

    jobs = [{
        "id": "job-720test",
        "agent": "codex",
        "story_id": "story-720",
        "task": task_text,
        "pid": 99999999,
        "log_file": str(log_path),
        "started_at": "2026-08-07T01:00:00",
        "ended_at": None,
        "status": "running",
        "exit_code": None,
    }]
    synlynk._save_jobs(jobs)

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))
    synlynk._reconcile_jobs()
    capsys.readouterr()

    summary_path = tmp_path / ".synlynk" / "logs" / "job-720test.summary"
    with open(summary_path) as f:
        summary_text = f.read()

    assert f"task_sha256: {expected_digest}" in summary_text
    assert "task:     Fix issue #720 fail-closed on empty tasks" in summary_text


def test_reconcile_jobs_marks_task_delivery_failed_when_marker_absent_and_no_activity(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-noreceipt.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("did some stuff without printing the receipt marker\n")
    (log_path.parent / "job-noreceipt.log.exit").write_text("0")

    synlynk._save_jobs([
        {
            "id": "job-noreceipt",
            "agent": "claude",
            "story_id": "story-noreceipt",
            "task": "implement the thing",
            "pid": 99999999,
            "log_file": str(log_path),
            "started_at": "2026-08-07T18:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    monkeypatch.setattr(synlynk.os, "waitpid", lambda pid, opts: (pid, 0))

    synlynk._reconcile_jobs()
    out = capsys.readouterr().out

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-noreceipt")

    assert reconciled["status"] == "task_delivery_failed"
    assert "TASK_DELIVERY_FAILED" in out


def test_reconcile_jobs_orphaned_story_cost_does_not_abort(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-orphan.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("Input tokens: 1\nOutput tokens: 1\n")
    old = time.time() - 3600
    os.utime(log_path, (old, old))
    synlynk._save_jobs([{
        "id": "job-orphan",
        "agent": "claude",
        "story_id": "story-missing",
        "task": "stalled task",
        "pid": 99999999,
        "log_file": str(log_path),
        "started_at": "2026-07-03T01:00:00",
        "ended_at": None,
        "status": "running",
        "exit_code": None,
    }])
    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))
    monkeypatch.setattr(
        synlynk,
        "update_costs",
        lambda *a, **kw: (_ for _ in ()).throw(sqlite3.IntegrityError("FOREIGN KEY constraint failed")),
    )

    synlynk._reconcile_jobs()

    job = synlynk._load_jobs()[0]
    assert job["status"] == "failed"
    assert "job-orphan" in (tmp_path / ".synlynk" / "sentinel.md").read_text()
    assert "story-missing" in (tmp_path / ".synlynk" / "sentinel.md").read_text()


def test_reconcile_jobs_isolates_capability_persistence_failure_per_job(tmp_path, monkeypatch):
    """A failed rating write is visible but does not block other jobs or status reads."""
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_dir = tmp_path / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    jobs = []
    for job_id in ("job-rating-1", "job-rating-2"):
        log_path = log_dir / f"{job_id}.log"
        log_path.write_text("Input tokens: 1\nOutput tokens: 2\n")
        (log_dir / f"{job_id}.log.exit").write_text("0")
        jobs.append({
            "id": job_id, "agent": "claude", "story_id": f"story-{job_id}",
            "pid": 99999, "log_file": str(log_path),
            "started_at": "2026-09-09T01:00:00", "ended_at": None,
            "status": "running", "exit_code": None,
        })
    synlynk._save_jobs(jobs)
    monkeypatch.setattr(synlynk.os, "waitpid", lambda pid, opts: (pid, 0))
    monkeypatch.setattr(
        synlynk, "_write_capability_rating",
        lambda *args, **kwargs: (_ for _ in ()).throw(sqlite3.OperationalError("readonly database")),
    )

    synlynk._reconcile_jobs()

    assert {job["status"] for job in synlynk._load_jobs()} == {"completed"}
    sentinel = (tmp_path / ".synlynk" / "sentinel.md").read_text()
    assert "RECONCILIATION_PERSISTENCE_DEGRADED" in sentinel
    assert "job-rating-1" in sentinel
    assert "job-rating-2" in sentinel


def test_reconcile_jobs_concurrent_callers_do_not_crash_or_lose_job_state(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-concurrent.log"
    log_path.parent.mkdir(parents=True)
    log_path.write_text("Input tokens: 1\nOutput tokens: 2\n")
    (log_path.parent / "job-concurrent.log.exit").write_text("0")
    synlynk._save_jobs([{
        "id": "job-concurrent", "agent": "claude", "story_id": "story-concurrent",
        "pid": 99999, "log_file": str(log_path),
        "started_at": "2026-09-09T01:00:00", "ended_at": None,
        "status": "running", "exit_code": None,
    }])
    monkeypatch.setattr(synlynk.os, "waitpid", lambda pid, opts: (pid, 0))

    errors = []
    def run():
        try:
            synlynk._reconcile_jobs()
        except Exception as exc:  # pragma: no cover - assertion records regressions
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert synlynk._load_jobs()[0]["status"] == "completed"


def test_reconcile_jobs_marks_permission_denied_headless_auto_denial(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-denied.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "jetski: no output produced - a tool required the \"command\" permission that headless mode cannot prompt for, so it was auto-denied\n"
        '{"conversation_id":"job-a59f065a","status":"SUCCESS","response":"","duration_seconds":149,"num_turns":1,"usage":{"input_tokens":10,"output_tokens":0}}\n'
        "postscript: cleanup complete\n"
    )
    (log_path.parent / "job-denied.log.exit").write_text("0")

    synlynk._save_jobs([
        {
            "id": "job-denied",
            "agent": "agy",
            "story_id": "story-denied",
            "task": "review the PR",
            "pid": 99999999,
            "log_file": str(log_path),
            "started_at": "2026-07-19T18:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))

    synlynk._reconcile_jobs()
    synlynk.cmd_jobs(all_jobs=True)
    out = capsys.readouterr().out

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-denied")

    assert reconciled["status"] == "permission_denied"
    assert "PERMISSION_DENIED" in out
    assert "OK (exit 0)" not in out


def test_reconcile_jobs_waitpid_ignores_denial_shape_when_log_shows_earlier_tool_use(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-waitpid-corroborated.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Edit",'
        '"input":{"file_path":"a.py"}}]}}\n'
        '{"conversation_id":"job-waitpid-corroborated","status":"SUCCESS","response":"",'
        '"duration_seconds":1,"num_turns":1,"usage":{"input_tokens":1,"output_tokens":0}}\n'
    )

    synlynk._save_jobs([
        {
            "id": "job-waitpid-corroborated",
            "agent": "agy",
            "story_id": "story-waitpid-corroborated",
            "task": "review the PR",
            "pid": 99999999,
            "log_file": str(log_path),
            "started_at": "2026-08-07T18:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    def fake_waitpid(pid, opts):
        return (pid, 0)

    monkeypatch.setattr(synlynk.os, "waitpid", fake_waitpid)

    synlynk._reconcile_jobs()

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-waitpid-corroborated")

    assert reconciled["status"] != "permission_denied"


def test_reconcile_jobs_waitpid_ignores_denial_shape_when_git_state_shows_activity(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import subprocess
    import synlynk
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(synlynk, "_inspect_worktree_git_state", jobs_mod._inspect_worktree_git_state)

    worktree = tmp_path / "wt-waitpid"
    worktree.mkdir()
    subprocess.run(["git", "init", "-q", str(worktree)], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.name", "t"], check=True)
    (worktree / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "init"], check=True)
    subprocess.run(["git", "-C", str(worktree), "checkout", "-q", "-b", "work"], check=True)
    (worktree / "feature.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "real work"], check=True)

    log_path = tmp_path / ".synlynk" / "logs" / "job-waitpid-git-corroborated.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "jetski: no output produced - a tool required the \"command\" permission that "
        "headless mode cannot prompt for, so it was auto-denied\n"
    )

    synlynk._save_jobs([
        {
            "id": "job-waitpid-git-corroborated",
            "agent": "grok",
            "story_id": "story-waitpid-git-corroborated",
            "task": "wire the canvas renderer",
            "pid": 99999999,
            "log_file": str(log_path),
            "worktree_path": str(worktree),
            "worktree_branch": "dispatch/grok/job-waitpid-git-corroborated",
            "started_at": "2026-08-07T18:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    def fake_waitpid(pid, opts):
        return (pid, 0)

    monkeypatch.setattr(synlynk.os, "waitpid", fake_waitpid)

    synlynk._reconcile_jobs()

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-waitpid-git-corroborated")

    assert reconciled["status"] != "permission_denied"
    assert reconciled["status"] == "unpushed_branch"


def test_reconcile_jobs_dead_pid_ignores_denial_shape_when_git_state_shows_activity(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import subprocess
    import synlynk
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(synlynk, "_inspect_worktree_git_state", jobs_mod._inspect_worktree_git_state)

    worktree = tmp_path / "wt-deadpid"
    worktree.mkdir()
    subprocess.run(["git", "init", "-q", str(worktree)], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.name", "t"], check=True)
    (worktree / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "init"], check=True)
    subprocess.run(["git", "-C", str(worktree), "checkout", "-q", "-b", "work"], check=True)
    (worktree / "feature.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "real work"], check=True)

    log_path = tmp_path / ".synlynk" / "logs" / "job-deadpid-git-corroborated.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "jetski: no output produced - a tool required the \"command\" permission that "
        "headless mode cannot prompt for, so it was auto-denied\n"
    )
    (log_path.parent / "job-deadpid-git-corroborated.log.exit").write_text("0")

    synlynk._save_jobs([
        {
            "id": "job-deadpid-git-corroborated",
            "agent": "grok",
            "story_id": "story-deadpid-git-corroborated",
            "task": "wire the canvas renderer",
            "pid": 99999999,
            "log_file": str(log_path),
            "worktree_path": str(worktree),
            "worktree_branch": "dispatch/grok/job-deadpid-git-corroborated",
            "started_at": "2026-08-07T18:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))

    synlynk._reconcile_jobs()

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-deadpid-git-corroborated")

    assert reconciled["status"] != "permission_denied"


def test_reconcile_jobs_dead_pid_marks_task_delivery_failed_when_marker_absent(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    import synlynk

    log_path = tmp_path / ".synlynk" / "logs" / "job-deadpid-noreceipt.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("worked on it, no receipt marker anywhere\n")
    (log_path.parent / "job-deadpid-noreceipt.log.exit").write_text("0")

    synlynk._save_jobs([
        {
            "id": "job-deadpid-noreceipt",
            "agent": "grok",
            "story_id": "story-deadpid",
            "task": "wire the canvas renderer",
            "pid": 99999999,
            "log_file": str(log_path),
            "started_at": "2026-08-07T19:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))

    synlynk._reconcile_jobs()
    out = capsys.readouterr().out

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-deadpid-noreceipt")

    assert reconciled["status"] == "task_delivery_failed"
    assert "TASK_DELIVERY_FAILED" in out


def test_reconcile_jobs_dead_pid_warns_but_does_not_fail_when_activity_present(tmp_path, monkeypatch, capsys, git_worktree_repo):
    monkeypatch.chdir(tmp_path)
    import subprocess
    import synlynk

    worktree = tmp_path / "wt"
    worktree.mkdir()
    subprocess.run(["git", "init", "-q", str(worktree)], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.name", "t"], check=True)
    (worktree / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "init"], check=True)
    subprocess.run(["git", "-C", str(worktree), "checkout", "-q", "-b", "work"], check=True)
    (worktree / "feature.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "real work"], check=True)

    log_path = tmp_path / ".synlynk" / "logs" / "job-deadpid-warn.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("did real work but forgot the receipt marker\n")
    (log_path.parent / "job-deadpid-warn.log.exit").write_text("0")

    synlynk._save_jobs([
        {
            "id": "job-deadpid-warn",
            "agent": "grok",
            "story_id": "story-warn",
            "task": "wire the canvas renderer",
            "pid": 99999999,
            "log_file": str(log_path),
            "worktree_path": str(worktree),
            "worktree_branch": "dispatch/grok/job-deadpid-warn",
            "started_at": "2026-08-07T19:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    monkeypatch.setattr(synlynk.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))

    synlynk._reconcile_jobs()
    out = capsys.readouterr().out

    jobs = synlynk._load_jobs()
    reconciled = next(job for job in jobs if job["id"] == "job-deadpid-warn")

    assert reconciled["status"] != "task_delivery_failed"
    assert reconciled["status"] == "unpushed_branch"


@pytest.mark.parametrize("reap_mode", ["waitpid", "dead_pid"])
def test_reconcile_jobs_finalizes_unpushed_commits_before_effect_verification(
    tmp_path, monkeypatch, reap_mode
):
    monkeypatch.chdir(tmp_path)
    import synlynk
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(synlynk, "_inspect_worktree_git_state", jobs_mod._inspect_worktree_git_state)

    worktree = tmp_path / "wt-unpushed"
    worktree.mkdir()
    subprocess.run(["git", "init", "-q", str(worktree)], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.name", "t"], check=True)
    (worktree / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "init"], check=True)
    base_sha = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    subprocess.run(["git", "-C", str(worktree), "checkout", "-q", "-b", "dispatch/codex/job-unpushed"], check=True)
    (worktree / "feature.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "local commit"], check=True)

    task_text = "implement feature"
    task_digest = hashlib.sha256(task_text.encode("utf-8")).hexdigest()
    log_path = tmp_path / ".synlynk" / "logs" / "job-unpushed.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"SYNLYNK_TASK_RECEIVED: {task_digest}\nCommitted locally.\n")
    if reap_mode == "dead_pid":
        (log_path.parent / "job-unpushed.log.exit").write_text("0")

    synlynk._save_jobs([
        {
            "id": "job-unpushed",
            "agent": "codex",
            "story_id": "story-unpushed",
            "task": task_text,
            "pid": 99999999,
            "log_file": str(log_path),
            "worktree_path": str(worktree),
            "worktree_branch": "dispatch/codex/job-unpushed",
            "base_sha": base_sha,
            "started_at": "2026-08-07T19:00:00",
            "ended_at": None,
            "status": "running",
            "exit_code": None,
        }
    ])

    call_order = []
    real_gate = jobs_mod._apply_dispatch_gate
    real_verify = jobs_mod._enforce_job_effect_verification

    def tracked_gate(job):
        call_order.append("gate")
        return real_gate(job)

    def fake_finalize(job, git_state):
        call_order.append("finalize")

    def tracked_verify(job, git_state, sentinel_path):
        call_order.append("verify")
        return real_verify(job, git_state, sentinel_path)

    monkeypatch.setattr(jobs_mod, "_apply_dispatch_gate", tracked_gate)
    monkeypatch.setattr(jobs_mod, "_finalize_completed_worktree_job", fake_finalize)
    monkeypatch.setattr(jobs_mod, "_enforce_job_effect_verification", tracked_verify)

    if reap_mode == "waitpid":
        monkeypatch.setattr(jobs_mod.os, "waitpid", lambda pid, opts: (pid, 0))
    else:
        monkeypatch.setattr(jobs_mod.os, "kill", lambda *a, **kw: (_ for _ in ()).throw(ProcessLookupError()))

    synlynk._reconcile_jobs()

    reconciled = next(job for job in synlynk._load_jobs() if job["id"] == "job-unpushed")
    assert call_order == ["gate", "finalize", "verify"]
    assert reconciled["status"] == "unpushed_branch"


def test_apply_dispatch_gate_downgrades_status_on_suite_failure(project_dir, monkeypatch):
    import synlynk
    import synlynk.jobs as jobs_mod
    import synlynk as sl

    config_path = ".synlynk/config.json"
    import json
    with open(config_path, "w") as f:
        json.dump({"dispatch": {"gate_suite_cmd": "pytest tests/ -q"}}, f)

    monkeypatch.setattr(
        jobs_mod, "_pkg",
        lambda name, default=None: {
            "load_config": sl.load_config,
            "_run_dispatch_gate": lambda job, cmd: {"passed": 3, "failed": 2, "skipped": 0},
        }.get(name, default),
    )

    job = {"id": "job-gate1", "status": "completed", "worktree_path": "worktrees/job-gate1"}
    jobs_mod._apply_dispatch_gate(job)

    assert job["status"] == "needs_fix"
    assert job["suite_result"]["failed"] == 2


def test_apply_dispatch_gate_leaves_status_completed_when_no_gate_configured(project_dir, monkeypatch):
    import synlynk
    import synlynk.jobs as jobs_mod
    import synlynk as sl

    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: {"load_config": sl.load_config}.get(name, default))

    job = {"id": "job-gate2", "status": "completed", "worktree_path": "worktrees/job-gate2"}
    jobs_mod._apply_dispatch_gate(job)

    assert job["status"] == "completed"
    assert job.get("suite_result") is None


def test_apply_dispatch_gate_blocks_untrusted_instruction_receipt(project_dir, monkeypatch, capsys):
    import synlynk.jobs as jobs_mod
    import synlynk as sl

    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: {"load_config": sl.load_config}.get(name, default))
    job = {
        "id": "job-instruction-gate",
        "status": "completed",
        "expected_instruction_version": "0.18.0",
        "instruction_receipt": "absent",
    }

    jobs_mod._apply_dispatch_gate(job)

    assert job["status"] == "instruction_receipt_untrusted"
    assert job["instruction_receipt_gate"] == "blocked"
    assert "unattended completion/merge blocked" in capsys.readouterr().out


def test_apply_dispatch_gate_accepts_explicit_instruction_receipt_waiver(project_dir, monkeypatch):
    import synlynk.jobs as jobs_mod
    import synlynk as sl

    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: {"load_config": sl.load_config}.get(name, default))
    job = {
        "id": "job-instruction-waived",
        "status": "completed",
        "expected_instruction_version": "0.18.0",
        "instruction_receipt": "absent",
        "instruction_receipt_waiver": "operator verified legacy harness",
    }

    jobs_mod._apply_dispatch_gate(job)

    assert job["status"] == "completed"
    assert "instruction_receipt_gate" not in job


def test_apply_dispatch_gate_flags_stale_base(project_dir, monkeypatch):
    import synlynk
    import synlynk.jobs as jobs_mod
    import synlynk as sl

    monkeypatch.setattr(
        jobs_mod, "_pkg",
        lambda name, default=None: {
            "load_config": sl.load_config,
            "_check_dispatch_base_still_fresh": lambda job: False,
        }.get(name, default),
    )

    job = {
        "id": "job-stale1", "status": "completed",
        "worktree_path": "worktrees/job-stale1",
        "base_branch": "feat/example", "base_sha": "abc123",
    }
    jobs_mod._apply_dispatch_gate(job)

    assert job["status"] == "stale_base"


def test_apply_dispatch_gate_end_to_end_with_real_failing_suite(git_worktree_repo, monkeypatch):
    import synlynk
    import synlynk.jobs as jobs_mod
    import synlynk.dispatch as dispatch_mod
    import synlynk as sl
    import json
    import os
    import subprocess

    tests_dir = os.path.join(str(git_worktree_repo), "tests")
    os.makedirs(tests_dir, exist_ok=True)
    with open(os.path.join(tests_dir, "test_deliberate_failure.py"), "w") as f:
        f.write("def test_deliberately_fails():\n    assert 1 == 2\n")
    subprocess.run(["git", "add", "."], cwd=git_worktree_repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "seed failing test"], cwd=git_worktree_repo, capture_output=True, check=True)

    config_path = os.path.join(str(git_worktree_repo), ".synlynk", "config.json")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    with open(config_path, "w") as f:
        json.dump({"dispatch": {"gate_suite_cmd": "python3 -m pytest tests/ -q"}}, f)

    monkeypatch.chdir(git_worktree_repo)
    monkeypatch.setattr(
        jobs_mod, "_pkg",
        lambda name, default=None: {
            "load_config": sl.load_config,
            "_run_dispatch_gate": dispatch_mod._run_dispatch_gate,
        }.get(name, default),
    )

    job = {"id": "job-realgate", "status": "completed", "worktree_path": str(git_worktree_repo)}
    jobs_mod._apply_dispatch_gate(job)

    assert job["status"] == "needs_fix"
    assert job["suite_result"]["failed"] >= 1


def test_apply_dispatch_gate_timed_out_suite_fails_without_raising(project_dir, monkeypatch):
    import json
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    worktree = project_dir / "worktrees" / "job-gate-timeout"
    worktree.mkdir(parents=True)

    config_path = project_dir / ".synlynk" / "config.json"
    with open(config_path, "w") as f:
        json.dump(
            {"dispatch": {"gate_suite_cmd": "pytest tests/ -q", "gate_suite_timeout_seconds": 7}},
            f,
        )

    seen_timeouts = []

    def fake_run(*args, **kwargs):
        seen_timeouts.append(kwargs.get("timeout"))
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 0))

    monkeypatch.setattr(dispatch_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: {
            "load_config": sl.load_config,
            "_run_dispatch_gate": dispatch_mod._run_dispatch_gate,
            "_check_dispatch_base_still_fresh": lambda job: True,
        }.get(name, default),
    )

    job = {"id": "job-gate-timeout", "status": "completed", "worktree_path": str(worktree)}
    jobs_mod._apply_dispatch_gate(job)

    assert seen_timeouts == [7]
    assert job["status"] == "needs_fix"
    assert job["suite_result"]["passed"] == 0
    assert job["suite_result"]["failed"] == 1
    assert job["suite_result"]["skipped"] == 0
    assert job["suite_result"]["reason"] == "gate suite timed out"

    with open(config_path, "w") as f:
        json.dump({"dispatch": {"gate_suite_cmd": "pytest tests/ -q"}}, f)

    default_result = dispatch_mod._run_dispatch_gate(
        {"worktree_path": str(worktree)}, "pytest tests/ -q"
    )
    assert seen_timeouts == [7, 120]
    assert default_result == {
        "passed": 0,
        "failed": 1,
        "skipped": 0,
        "reason": "gate suite timed out",
    }


@pytest.mark.parametrize(
    "available_refs, expected_base",
    [
        ({"origin/main"}, "main"),
        ({"origin/master"}, "master"),
    ],
)
def test_resolve_default_base_branch_prefers_origin_head_then_fallbacks(
    tmp_path, monkeypatch, available_refs, expected_base
):
    import subprocess
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()

    def fake_run(cmd, **kwargs):
        if cmd[:4] == ["git", "-C", str(worktree_path), "symbolic-ref"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:5] == ["git", "-C", str(worktree_path), "rev-parse", "--verify"]:
            candidate = cmd[5]
            if candidate in available_refs:
                return subprocess.CompletedProcess(cmd, 0, stdout="deadbeef\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)

    assert jobs_mod._resolve_default_base_branch(str(worktree_path)) == expected_base


@pytest.mark.parametrize(
    "lookup,expected",
    [("same-tree", 17), ("same-commit", 17), ("different-tree", 42),
     ("error", 42), ("skip", None)],
)
def test_maybe_open_worktree_pr_checks_other_heads(tmp_path, monkeypatch, capsys, lookup, expected):
    import subprocess
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "_role_gh_env_for_job", lambda job: {"GH_TOKEN": "test"})
    monkeypatch.setattr(
        jobs_mod, "_pkg",
        lambda name, default=None: (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default,
    )
    monkeypatch.setattr(jobs_mod, "_resolve_worktree_pr_base_branch", lambda *args: "main")
    agent_head = "a" * 40
    local_head = agent_head if lookup == "same-commit" else "b" * 40
    create_calls = []
    lookup_calls = []

    def fake_run(cmd, **kwargs):
        if cmd[:3] == ["gh", "pr", "list"]:
            if "--head" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "[]", "")
            lookup_calls.append(cmd)
            if lookup == "error":
                raise subprocess.CalledProcessError(1, cmd, stderr="lookup failed")
            return subprocess.CompletedProcess(
                cmd, 0,
                '[{"number":17,"headRefOid":"' + agent_head + '","headRefName":"feat/agent"}]',
                "",
            )
        if cmd[:3] == ["gh", "pr", "create"]:
            create_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "https://github.com/octo/repo/pull/42", "")
        assert cmd[:4] == ["git", "-C", str(tmp_path), "rev-parse"]
        refs = {
            "HEAD": local_head,
            "HEAD^{tree}": "c" * 40,
            agent_head + "^{tree}": ("d" if lookup == "different-tree" else "c") * 40,
        }
        return subprocess.CompletedProcess(cmd, 0, refs[cmd[-1]] + "\n", "")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    task = "Do not start a separate pull request" if lookup == "skip" else "fix the job"
    assert jobs_mod._maybe_open_worktree_pr({"task": task}, str(tmp_path), "dispatch/job") == expected
    assert len(create_calls) == (1 if expected == 42 else 0)
    assert len(lookup_calls) == (0 if lookup == "skip" else 1)
    if expected == 17:
        assert "PR #17" in capsys.readouterr().out


def test_maybe_open_worktree_pr_uses_resolved_base_branch(tmp_path, monkeypatch):
    import subprocess
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    captured = []

    def fake_run(cmd, **kwargs):
        captured.append(cmd)
        if cmd[:4] == ["git", "-C", str(worktree_path), "symbolic-ref"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:5] == ["git", "-C", str(worktree_path), "rev-parse", "--verify"]:
            candidate = cmd[5]
            if candidate == "origin/master":
                return subprocess.CompletedProcess(cmd, 0, stdout="deadbeef\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:3] == ["gh", "pr", "list"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")
        if cmd[:3] == ["gh", "pr", "create"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="https://github.com/octo/repo/pull/42\n", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default,
    )

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {"id": "job-1", "task": "do the thing"},
        str(worktree_path),
        "feat/example",
    )

    assert pr_number == 42
    create_call = next(cmd for cmd in captured if cmd[:3] == ["gh", "pr", "create"])
    assert "--base" in create_call
    assert create_call[create_call.index("--base") + 1] == "master"


def test_commit_subject_skips_injected_permissions_heading():
    """#1427: Agy prepends `## Permissions`; auto-finalize must not use that as the PR title."""
    from synlynk.jobs import _commit_subject_for_job, _task_summary_line

    task = (
        "## Permissions\n"
        "- write:docs/\n"
        "- run:tests\n"
        "\n"
        "Implement grok agent_slots in default config templates\n"
    )
    job = {"id": "job-e73d175d", "task": task}
    assert _task_summary_line(task) == "Implement grok agent_slots in default config templates"
    subject = _commit_subject_for_job(job)
    assert subject.startswith("fix: Implement grok agent_slots")
    assert "## Permissions" not in subject
    assert "job-e73d175d" in subject


def test_commit_subject_plain_task_unchanged():
    from synlynk.jobs import _commit_subject_for_job

    job = {"id": "job-plain", "task": "close stale issue #1188"}
    assert _commit_subject_for_job(job) == "fix: close stale issue #1188 (job-plain)"


def test_maybe_open_worktree_pr_title_skips_permissions_heading(tmp_path, monkeypatch):
    import subprocess
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    captured = []

    def fake_run(cmd, **kwargs):
        captured.append(cmd)
        if cmd[:3] == ["gh", "pr", "list"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")
        if cmd[:3] == ["gh", "pr", "create"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout="https://github.com/octo/repo/pull/1330\n", stderr=""
            )
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default,
    )
    monkeypatch.setattr(jobs_mod, "_resolve_worktree_pr_base_branch", lambda *a, **k: "main")

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {
            "id": "job-e73d175d",
            "task": "## Permissions\n- write:docs/\n\nImplement grok agent_slots\n",
        },
        str(worktree_path),
        "dispatch/agy/job-e73d175d",
    )

    assert pr_number == 1330
    create_call = next(cmd for cmd in captured if cmd[:3] == ["gh", "pr", "create"])
    title = create_call[create_call.index("--title") + 1]
    body = create_call[create_call.index("--body") + 1]
    assert title.startswith("fix: Implement grok agent_slots")
    assert "## Permissions" not in title
    assert "Task: Implement grok agent_slots" in body
    assert "Task: ## Permissions" not in body


def test_maybe_open_worktree_pr_skips_for_review_task_type(tmp_path, monkeypatch):
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()

    def fake_run(cmd, **kwargs):
        raise AssertionError(f"no subprocess call expected, got: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {"id": "job-1", "task": "review PR 1053", "task_type": "review"},
        str(worktree_path),
        "dispatch/agy/job-1",
    )

    assert pr_number is None


def test_maybe_open_worktree_pr_skips_for_requires_gh_write(tmp_path, monkeypatch):
    import subprocess
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()

    def fake_run(cmd, **kwargs):
        if cmd[:4] == ["git", "-C", str(worktree_path), "symbolic-ref"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:5] == ["git", "-C", str(worktree_path), "rev-parse", "--verify"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="deadbeef\n", stderr="")
        if cmd[:6] == ["git", "-C", str(worktree_path), "diff", "--quiet"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"no subprocess call expected, got: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {"id": "job-2", "task": "close stale issue", "task_type": "", "requires_gh_write": True},
        str(worktree_path),
        "dispatch/codex/job-2",
    )

    assert pr_number is None


def test_maybe_open_worktree_pr_does_not_skip_for_changed_requires_gh_write_worktree(tmp_path, monkeypatch):
    import subprocess
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()

    def fake_run(cmd, **kwargs):
        if cmd[:4] == ["git", "-C", str(worktree_path), "symbolic-ref"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:5] == ["git", "-C", str(worktree_path), "rev-parse", "--verify"]:
            candidate = cmd[5]
            if candidate == "origin/main":
                return subprocess.CompletedProcess(cmd, 0, stdout="deadbeef\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:6] == ["git", "-C", str(worktree_path), "diff", "--quiet"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:3] == ["gh", "pr", "list"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")
        if cmd[:3] == ["gh", "pr", "create"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="https://github.com/octo/repo/pull/99\n", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default,
    )

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {"id": "job-3", "task": "write docs", "requires_gh_write": True},
        str(worktree_path),
        "dispatch/codex/job-3",
    )

    assert pr_number == 99


def test_finalize_completed_worktree_job_records_created_pr_as_gh_write_effect(
    tmp_path, monkeypatch
):
    import subprocess
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    executed = []

    class FakeConn:
        def execute(self, sql, params=()):
            executed.append((sql, params))

        def commit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(jobs_mod, "_worktree_path_is_available", lambda *a: True)
    monkeypatch.setattr(jobs_mod, "_job_has_real_work_landed", lambda state: True)
    monkeypatch.setattr(
        jobs_mod,
        "_resolve_finalize_worktree_branch",
        lambda job, path: "feat/effect-truth",
    )
    monkeypatch.setattr(
        jobs_mod.subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
    )
    monkeypatch.setattr(jobs_mod, "_push_worktree_branch_if_needed", lambda *a, **k: None)
    monkeypatch.setattr(jobs_mod, "_maybe_open_worktree_pr", lambda *a: 1576)

    real_pkg = jobs_mod._pkg
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: (lambda: FakeConn()) if name == "_get_db" else real_pkg(name, default),
    )

    job = {
        "id": "job-effect-truth",
        "story_id": "story-effect-truth",
        "requires_gh_write": True,
        "gh_write_target": "issue:1587",
        "gh_write_expect": "pr_open",
        "worktree_path": str(worktree_path),
        "worktree_branch": "dispatch/codex/job-effect-truth",
    }

    jobs_mod._finalize_completed_worktree_job(job, {"dirty": False, "commits_ahead": 1})

    assert job["gh_write_target"] == "pr:1576"
    assert job["gh_write_expect"] == "pr_open"
    assert any(
        "UPDATE daemon_jobs SET gh_write_target=?, gh_write_expect=?" in sql
        and params == ("pr:1576", "pr_open", "job-effect-truth")
        for sql, params in executed
    )


def test_maybe_open_worktree_pr_injects_role_app_token(tmp_path, monkeypatch):
    """#1436 Hole A: parent gh pr create must use the job role App token, not host gh."""
    import subprocess
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    seen_env = []

    def fake_run(cmd, **kwargs):
        if cmd[:3] in (["gh", "pr", "list"], ["gh", "pr", "create"]):
            seen_env.append(kwargs.get("env") or {})
        if cmd[:4] == ["git", "-C", str(worktree_path), "symbolic-ref"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:5] == ["git", "-C", str(worktree_path), "rev-parse", "--verify"]:
            candidate = cmd[5]
            if candidate == "origin/main":
                return subprocess.CompletedProcess(cmd, 0, stdout="deadbeef\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        if cmd[:3] == ["gh", "pr", "list"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")
        if cmd[:3] == ["gh", "pr", "create"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout="https://github.com/octo/repo/pull/77\n", stderr=""
            )
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default,
    )
    monkeypatch.setattr(
        jobs_mod,
        "_role_gh_env_for_job",
        lambda job: {
            "GH_TOKEN": "ghs_test_qa_token",
            "GITHUB_TOKEN": "ghs_test_qa_token",
            "GH_CONFIG_DIR": "/tmp/synlynk-gh-config-test",
            "PATH": "/usr/bin",
        },
        raising=False,
    )

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {"id": "job-qa", "task": "write docs", "role": "qa"},
        str(worktree_path),
        "feat/example",
    )

    assert pr_number == 77
    assert seen_env
    for env in seen_env:
        assert env.get("GH_TOKEN") == "ghs_test_qa_token"
        assert env.get("GH_CONFIG_DIR") == "/tmp/synlynk-gh-config-test"


def test_push_worktree_branch_uses_role_app_environment(tmp_path, monkeypatch):
    """Automatic finalization must not push with the host GitHub identity."""
    import os
    from pathlib import Path
    import subprocess
    import synlynk.jobs as jobs_mod
    from synlynk.product_store import identity_slug_from_config

    slug = identity_slug_from_config(str(tmp_path))
    ws_policy = Path(os.environ["HOME"]) / ".synlynk" / "workspaces" / slug / "policy.json"
    ws_policy.parent.mkdir(parents=True, exist_ok=True)
    ws_policy.write_text(
        json.dumps({"schema_version": 1, "defaults": {"merge_authority": {"push_gate": "merge"}}}),
        encoding="utf-8",
    )

    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        seen["env"] = kwargs.get("env")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(jobs_mod, "_git_rev_list_count", lambda *args: 1)
    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)

    assert jobs_mod._push_worktree_branch_if_needed(
        str(tmp_path), "feat/example", {}, env={
            "GH_TOKEN": "role-token",
            "GITHUB_TOKEN": "role-token",
        },
    ) is True
    assert seen["cmd"] == ["git", "-C", str(tmp_path), "push", "origin", "feat/example"]
    assert seen["env"]["GH_TOKEN"] == "role-token"


def test_maybe_open_worktree_pr_skips_without_role_token(tmp_path, monkeypatch, capsys):
    """#1436: no App token and no host-auth opt-in → do not use nikhilsoman gh."""
    import subprocess
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(
        jobs_mod,
        "_pkg",
        lambda name, default=None: (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default,
    )
    monkeypatch.setattr(
        jobs_mod,
        "_role_gh_env_for_job",
        lambda job: {"PATH": "/usr/bin"},
        raising=False,
    )
    monkeypatch.delenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", raising=False)

    pr_number = jobs_mod._maybe_open_worktree_pr(
        {"id": "job-x", "task": "write docs", "role": "dev"},
        str(worktree_path),
        "feat/example",
    )
    assert pr_number is None
    assert not any(len(cmd) >= 2 and cmd[0] == "gh" for cmd in calls)
    text = capsys.readouterr().out.lower()
    assert "token" in text


def test_role_gh_env_for_job_strips_inherited_tokens_without_role_token(monkeypatch):
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("GH_TOKEN", "host-pat")
    monkeypatch.setenv("GITHUB_TOKEN", "host-pat-2")
    monkeypatch.delenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", raising=False)
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: None)

    env = jobs_mod._role_gh_env_for_job({"role": "dev"})

    assert "GH_TOKEN" not in env
    assert "GITHUB_TOKEN" not in env


def test_maybe_open_worktree_pr_uses_role_token_over_inherited_host_token(tmp_path, monkeypatch):
    import subprocess
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()
    monkeypatch.setenv("GH_TOKEN", "host-pat")
    monkeypatch.setenv("GITHUB_TOKEN", "host-pat-2")
    monkeypatch.delenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", raising=False)
    monkeypatch.setattr(dispatch_mod, "_resolve_dispatch_gh_token", lambda role: "role-token")
    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: (
        (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default
    ))
    seen_env = []

    def fake_run(cmd, **kwargs):
        if cmd[:3] == ["gh", "pr", "list"]:
            seen_env.append(kwargs["env"])
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")
        if cmd[:3] == ["gh", "pr", "create"]:
            seen_env.append(kwargs["env"])
            return subprocess.CompletedProcess(cmd, 0, stdout="https://github.com/octo/repo/pull/77\n", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(jobs_mod, "_resolve_worktree_pr_base_branch", lambda *a, **k: "main")

    assert jobs_mod._maybe_open_worktree_pr({"id": "job", "role": "qa", "task": "write docs"}, str(worktree_path), "feat/example") == 77
    assert seen_env
    assert all(env["GH_TOKEN"] == "role-token" for env in seen_env)
    assert all(env["GITHUB_TOKEN"] == "role-token" for env in seen_env)


def test_maybe_open_worktree_pr_skips_merge_job_even_with_changed_worktree(tmp_path, monkeypatch):
    import synlynk.jobs as jobs_mod

    worktree_path = tmp_path / "repo"
    worktree_path.mkdir()

    def fail_run(*args, **kwargs):
        raise AssertionError("merge jobs must not invoke subprocess")

    monkeypatch.setattr(jobs_mod.subprocess, "run", fail_run)
    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: (
        (lambda: ("octo", "repo")) if name == "detect_remote_owner_repo" else default
    ))

    assert jobs_mod._maybe_open_worktree_pr(
        {"id": "job", "task": "Squash-merge GitHub PR #1456", "task_type": "implement"},
        str(worktree_path),
        "feat/example",
    ) is None


# --- #753 jobs reap -----------------------------------------------------------

def _seed_daemon_job(conn, job_id, agent="agy", status="running", pid=None, started_at="2026-08-07T07:00:00"):
    conn.execute(
        "INSERT OR REPLACE INTO daemon_jobs "
        "(job_id, agent, task, story_id, status, priority, depends_on, pid, enqueued_at, started_at, "
        " completed_at, exit_code, log_path, handoff_count) "
        "VALUES (?, ?, 'task', NULL, ?, 5, '[]', ?, ?, ?, NULL, NULL, NULL, 0)",
        (job_id, agent, status, pid, started_at, started_at),
    )
    conn.commit()


def test_pid_is_alive_null_and_dead(monkeypatch):
    from synlynk.jobs import _pid_is_alive

    assert _pid_is_alive(None) is False
    assert _pid_is_alive("not-a-pid") is False

    def boom(pid, sig):
        raise ProcessLookupError()

    monkeypatch.setattr("os.kill", boom)
    assert _pid_is_alive(12345) is False


def test_pid_is_alive_permission_treated_alive(monkeypatch):
    from synlynk.jobs import _pid_is_alive

    def denied(pid, sig):
        raise PermissionError()

    monkeypatch.setattr("os.kill", denied)
    assert _pid_is_alive(999) is True


def test_mark_daemon_job_terminal_only_running(project_dir):
    from synlynk import _get_db
    from synlynk.jobs import mark_daemon_job_terminal

    conn = _get_db()
    _seed_daemon_job(conn, "job-dead0001", pid=1)
    _seed_daemon_job(conn, "job-done0001", status="done", pid=2)
    assert mark_daemon_job_terminal(conn, "job-dead0001") is True
    assert mark_daemon_job_terminal(conn, "job-done0001") is False
    conn.commit()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-dead0001'"
    ).fetchone()
    assert row[0] == "timed_out"
    assert row[1] == -9
    conn.close()


def test_mark_daemon_job_terminal_routes_through_canonical_settlement(project_dir, monkeypatch):
    from synlynk import _get_db
    import synlynk.jobs as jobs_mod

    conn = _get_db()
    _seed_daemon_job(conn, "job-canonical", agent="codex")
    domain = {"version": 1, "kind": "host_process_group", "pgid": 123}
    conn.execute(
        "UPDATE daemon_jobs SET termination_domain_json=? WHERE job_id='job-canonical'",
        (json.dumps(domain),),
    )
    conn.commit()
    calls = []
    monkeypatch.setattr(
        jobs_mod,
        "_resolve_persisted_termination_domain",
        lambda conn, job_id, raw, config: (
            calls.append(("resolve", job_id, json.loads(raw))) or "stopped_verified"
        ),
    )
    monkeypatch.setattr(
        jobs_mod,
        "_settle_daemon_job_terminal",
        lambda *args, **kwargs: calls.append(("settle", args, kwargs)) or True,
    )

    assert jobs_mod.mark_daemon_job_terminal(conn, "job-canonical") is True
    assert calls[0] == ("resolve", "job-canonical", domain)
    assert calls[1][1][1:3] == ("job-canonical", "timed_out")
    assert calls[1][2]["process_state"] == "stopped_verified"
    assert calls[1][2]["effect_state"] == "not_required"
    conn.close()


def test_mark_daemon_job_terminal_preserves_explicit_completion_time(project_dir):
    from synlynk import _get_db
    from synlynk.jobs import mark_daemon_job_terminal

    conn = _get_db()
    _seed_daemon_job(conn, "job-explicit-time", pid=123)

    assert mark_daemon_job_terminal(
        conn,
        "job-explicit-time",
        status="killed_zombie",
        exit_code=-9,
        completed_at="2026-09-08T12:34:56",
    ) is True
    conn.commit()

    row = conn.execute(
        "SELECT status, exit_code, completed_at FROM daemon_jobs "
        "WHERE job_id='job-explicit-time'"
    ).fetchone()
    assert row == ("killed_zombie", -9, "2026-09-08T12:34:56")
    conn.close()


def test_mark_daemon_job_terminal_ignores_empty_job_id(project_dir):
    from synlynk import _get_db
    from synlynk.jobs import mark_daemon_job_terminal

    conn = _get_db()

    assert mark_daemon_job_terminal(conn, "") is False
    assert conn.execute("SELECT COUNT(*) FROM daemon_jobs").fetchone()[0] == 0
    conn.close()


def test_mark_daemon_job_terminal_leaves_queued_job_unchanged(project_dir):
    from synlynk import _get_db
    from synlynk.jobs import mark_daemon_job_terminal

    conn = _get_db()
    _seed_daemon_job(conn, "job-queued", status="queued", pid=456)

    assert mark_daemon_job_terminal(conn, "job-queued") is False
    row = conn.execute(
        "SELECT status, exit_code, completed_at FROM daemon_jobs "
        "WHERE job_id='job-queued'"
    ).fetchone()
    assert row == ("queued", None, None)
    assert conn.execute(
        "SELECT COUNT(*) FROM job_evidence WHERE job_id='job-queued'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM job_terminal_decision WHERE job_id='job-queued'"
    ).fetchone()[0] == 0
    conn.close()


def test_daemon_circuit_breaker_receives_persisted_termination_domain(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.jobs as jobs_mod
    from synlynk.circuit_breaker import CircuitBreakerResult

    conn = sl._get_db()
    _seed_daemon_job(conn, "job-cb-domain", agent="codex", pid=424242)
    domain = {
        "version": 1,
        "kind": "host_process_group",
        "leader_pid": 424242,
        "pgid": 424242,
        "dispatcher_pgid": 99,
    }
    conn.execute(
        "UPDATE daemon_jobs SET termination_domain_json=? WHERE job_id='job-cb-domain'",
        (json.dumps(domain),),
    )
    conn.commit()
    seen = []
    original_pkg = jobs_mod._pkg

    def pkg(name, *args):
        if name == "evaluate_job_circuit_breaker":
            return lambda job, config, sentinel: (
                seen.append(job) or CircuitBreakerResult(tripped=False)
            )
        return original_pkg(name, *args)

    monkeypatch.setattr(jobs_mod, "_pkg", pkg)
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: True)

    jobs_mod._reconcile_daemon_jobs()

    assert seen[0]["termination_domain"] == domain
    conn.close()


def test_reconcile_holds_reservation_without_persisted_process_domain(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    rid = sl._open_reservation(
        conn, "codex", 4_000, scope="adhoc", job_id="job-settle1"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at) "
        "VALUES ('job-settle1', 'codex', 'task', 'running', 999999, "
        "'2026-08-08T00:00:00', '2026-08-08T00:00:00')"
    )
    conn.commit()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(sl, "extract_tokens", lambda log_text, agent=None: (0, 0))
    monkeypatch.setattr(sl, "extract_model_version", lambda log_text, agent=None: "unknown")
    monkeypatch.setattr(sl, "update_costs", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_write_job_summary", lambda *a, **k: None)

    sl._reconcile_daemon_jobs()

    status = conn.execute(
        "SELECT status FROM harness_reservations WHERE id=?", (rid,)
    ).fetchone()[0]
    assert status == "open"


def test_terminal_settlement_holds_reservation_until_cleanup_is_verified(project_dir):
    import synlynk as sl
    from synlynk.jobs import _settle_daemon_job_terminal

    conn = sl._get_db()
    rid = sl._open_reservation(
        conn, "codex", 4_000, scope="adhoc", job_id="job-cleanup-unknown"
    )
    _seed_daemon_job(conn, "job-cleanup-unknown", agent="codex", pid=999999)

    assert _settle_daemon_job_terminal(
        conn,
        "job-cleanup-unknown",
        "failed",
        1,
        "2026-10-22T10:00:00+00:00",
        release_reservation=True,
        process_state="cleanup_unverified",
        effect_state="not_verified",
    )

    assert conn.execute(
        "SELECT process_state FROM daemon_jobs WHERE job_id='job-cleanup-unknown'"
    ).fetchone()[0] == "cleanup_unverified"
    assert conn.execute(
        "SELECT status FROM harness_reservations WHERE id=?", (rid,)
    ).fetchone()[0] == "open"
    projection = __import__(
        "synlynk.job_status_projection", fromlist=["project_job_status"]
    ).project_job_status(conn, "job-cleanup-unknown")
    assert projection["process_state"] == "cleanup_unverified"
    assert projection["effect_state"] == "not_verified"
    deadline = conn.execute(
        "SELECT cleanup_deadline_at FROM daemon_jobs WHERE job_id='job-cleanup-unknown'"
    ).fetchone()[0]
    assert deadline is not None
    conn.close()


def test_losing_terminal_settlement_does_not_append_truth_ledger(project_dir):
    import synlynk as sl
    from synlynk.jobs import _settle_daemon_job_terminal

    conn = sl._get_db()
    _seed_daemon_job(conn, "job-cas-ledger", agent="codex", pid=999999)
    conn.execute(
        "UPDATE daemon_jobs SET terminal_claim_token='winner' WHERE job_id='job-cas-ledger'"
    )
    conn.commit()

    assert not _settle_daemon_job_terminal(
        conn,
        "job-cas-ledger",
        "killed_zombie",
        -9,
        "2026-10-22T10:00:00+00:00",
        terminal_claim_token="loser",
        process_state="stopped_verified",
        effect_state="unknown",
    )
    assert conn.execute(
        "SELECT COUNT(*) FROM job_evidence WHERE job_id='job-cas-ledger'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM job_terminal_decision WHERE job_id='job-cas-ledger'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM job_terminal_outbox WHERE job_id='job-cas-ledger'"
    ).fetchone()[0] == 0
    conn.close()


@pytest.mark.parametrize("process_state", ["stopped_verified", "cleanup_overridden"])
def test_terminal_settlement_releases_reservation_for_resolved_cleanup(
    project_dir, process_state
):
    import synlynk as sl
    from synlynk.jobs import _settle_daemon_job_terminal

    job_id = f"job-{process_state}"
    conn = sl._get_db()
    rid = sl._open_reservation(conn, "codex", 4_000, scope="adhoc", job_id=job_id)
    _seed_daemon_job(conn, job_id, agent="codex", pid=999999)

    assert _settle_daemon_job_terminal(
        conn,
        job_id,
        "done",
        0,
        "2026-10-22T10:01:00+00:00",
        release_reservation=True,
        process_state=process_state,
        effect_state="verified",
    )

    assert conn.execute(
        "SELECT status FROM harness_reservations WHERE id=?", (rid,)
    ).fetchone()[0] == "released"
    conn.close()


def test_terminal_settlement_does_not_commit_callers_transaction(project_dir):
    import synlynk as sl
    from synlynk.jobs import _settle_daemon_job_terminal

    conn = sl._get_db()
    _seed_daemon_job(conn, "job-outer-transaction", agent="codex", pid=999999)
    conn.execute("BEGIN")

    assert _settle_daemon_job_terminal(
        conn,
        "job-outer-transaction",
        "failed",
        1,
        "2026-10-22T10:02:00+00:00",
        process_state="stopped_verified",
        effect_state="not_verified",
    )
    assert conn.in_transaction is True

    conn.rollback()
    assert conn.execute(
        "SELECT status, process_state FROM daemon_jobs WHERE job_id='job-outer-transaction'"
    ).fetchone() == ("running", "unknown")
    assert conn.execute(
        "SELECT COUNT(*) FROM job_evidence WHERE job_id='job-outer-transaction'"
    ).fetchone()[0] == 0
    conn.close()


def test_cleanup_resolve_cli_requires_acknowledgement_and_reason():
    from synlynk.cli import build_parser

    parser = build_parser()
    parsed = parser.parse_args([
        "jobs", "cleanup-resolve", "job-uncertain",
        "--accept-risk", "--reason", "operator inspected host",
    ])

    assert parsed.jobs_cmd == "cleanup-resolve"
    assert parsed.job_id == "job-uncertain"
    assert parsed.accept_risk is True
    assert parsed.reason == "operator inspected host"


@pytest.mark.parametrize(
    ("accept_risk", "reason", "expected"),
    [
        (False, "operator inspected host", "--accept-risk"),
        (True, "", "--reason"),
        (True, "   ", "--reason"),
    ],
)
def test_cleanup_resolve_rejects_missing_operator_confirmation(
    project_dir, capsys, accept_risk, reason, expected
):
    from synlynk.jobs import cmd_jobs_cleanup_resolve

    assert cmd_jobs_cleanup_resolve(
        "job-uncertain", accept_risk=accept_risk, reason=reason
    ) == 2
    assert expected in capsys.readouterr().err


def test_cleanup_resolve_rejects_unknown_job_and_early_override(project_dir, capsys):
    import synlynk as sl
    from synlynk.jobs import cmd_jobs_cleanup_resolve

    assert cmd_jobs_cleanup_resolve(
        "job-missing", accept_risk=True, reason="checked"
    ) == 1
    assert "not found" in capsys.readouterr().err

    conn = sl._get_db()
    _seed_daemon_job(conn, "job-too-early", agent="codex", pid=999999)
    conn.execute(
        "UPDATE daemon_jobs SET process_state='cleanup_unverified', cleanup_deadline_at=? "
        "WHERE job_id='job-too-early'",
        ("2026-10-22T10:05:00+00:00",),
    )
    conn.commit()
    conn.close()

    assert cmd_jobs_cleanup_resolve(
        "job-too-early",
        accept_risk=True,
        reason="checked",
        now="2026-10-22T10:04:59+00:00",
    ) == 1
    assert "not available until" in capsys.readouterr().err


def test_cleanup_resolve_audits_override_releases_capacity_and_is_idempotent(
    project_dir, capsys
):
    import synlynk as sl
    from synlynk.jobs import _settle_daemon_job_terminal, cmd_jobs_cleanup_resolve

    conn = sl._get_db()
    rid = sl._open_reservation(
        conn, "codex", 4_000, scope="adhoc", job_id="job-aged-cleanup"
    )
    _seed_daemon_job(conn, "job-aged-cleanup", agent="codex", pid=999999)
    conn.execute(
        "UPDATE daemon_jobs SET cleanup_deadline_at=? WHERE job_id='job-aged-cleanup'",
        ("2026-10-22T10:05:00+00:00",),
    )
    conn.commit()
    assert _settle_daemon_job_terminal(
        conn,
        "job-aged-cleanup",
        "failed",
        1,
        "2026-10-22T10:00:00+00:00",
        release_reservation=True,
        process_state="cleanup_unverified",
        effect_state="unknown",
    )
    conn.close()

    assert cmd_jobs_cleanup_resolve(
        "job-aged-cleanup",
        accept_risk=True,
        reason="host reboot independently confirmed",
        now="2026-10-22T10:05:01+00:00",
        actor="test-operator",
    ) == 0

    conn = sl._get_db()
    assert conn.execute(
        "SELECT process_state FROM daemon_jobs WHERE job_id='job-aged-cleanup'"
    ).fetchone()[0] == "cleanup_overridden"
    assert conn.execute(
        "SELECT status FROM harness_reservations WHERE id=?", (rid,)
    ).fetchone()[0] == "released"
    event = conn.execute(
        "SELECT process_result_json, occurred_at FROM job_lifecycle_event "
        "WHERE job_id='job-aged-cleanup' AND event_type='correction'"
    ).fetchone()
    payload = json.loads(event[0])
    assert payload == {
        "accept_risk": True,
        "actor": "test-operator",
        "previous_process_state": "cleanup_unverified",
        "process_state": "cleanup_overridden",
        "reason": "host reboot independently confirmed",
    }
    assert event[1] == "2026-10-22T10:05:01+00:00"
    effect_before = conn.execute(
        "SELECT effect_state FROM job_terminal_decision "
        "WHERE job_id='job-aged-cleanup' ORDER BY revision DESC LIMIT 1"
    ).fetchone()[0]
    conn.close()
    assert effect_before == "unknown"

    assert cmd_jobs_cleanup_resolve(
        "job-aged-cleanup",
        accept_risk=True,
        reason="repeat",
        now="2026-10-22T10:06:00+00:00",
        actor="test-operator",
    ) == 0
    conn = sl._get_db()
    assert conn.execute(
        "SELECT COUNT(*) FROM job_lifecycle_event WHERE job_id='job-aged-cleanup' "
        "AND event_type='correction'"
    ).fetchone()[0] == 1
    assert conn.execute(
        "SELECT effect_state FROM job_terminal_decision "
        "WHERE job_id='job-aged-cleanup' ORDER BY revision DESC LIMIT 1"
    ).fetchone()[0] == "unknown"
    conn.close()
    assert "cleanup_overridden" in capsys.readouterr().out


def test_cleanup_resolve_publishes_deferred_terminal_outbox(project_dir):
    import synlynk as sl
    from synlynk.job_truth import ensure_effect_contract
    from synlynk.jobs import _settle_daemon_job_terminal, cmd_jobs_cleanup_resolve

    conn = sl._get_db()
    _seed_daemon_job(conn, "job-deferred-outbox", agent="codex", pid=999999)
    ensure_effect_contract(conn, {
        "id": "job-deferred-outbox",
        "requires_gh_write": True,
        "gh_write_expect": "comment",
        "gh_write_target": "issue:2530",
        "started_at": "2026-10-22T10:00:00+00:00",
    })
    conn.execute(
        "UPDATE daemon_jobs SET cleanup_deadline_at=? WHERE job_id='job-deferred-outbox'",
        ("2026-10-22T10:05:00+00:00",),
    )
    conn.commit()
    assert _settle_daemon_job_terminal(
        conn,
        "job-deferred-outbox",
        "done",
        0,
        "2026-10-22T10:00:00+00:00",
        process_state="cleanup_unverified",
        effect_state="verified",
    )
    assert conn.execute(
        "SELECT COUNT(*) FROM job_terminal_outbox WHERE job_id='job-deferred-outbox'"
    ).fetchone()[0] == 0
    conn.close()

    assert cmd_jobs_cleanup_resolve(
        "job-deferred-outbox",
        accept_risk=True,
        reason="host inspected",
        now="2026-10-22T10:05:01+00:00",
        actor="operator",
    ) == 0
    conn = sl._get_db()
    assert conn.execute(
        "SELECT COUNT(*) FROM job_terminal_outbox WHERE job_id='job-deferred-outbox'"
    ).fetchone()[0] == 1
    conn.close()


def test_wrapper_exit_with_live_child_and_verified_effect_keeps_capacity_reserved(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.jobs as jobs_mod
    from synlynk.job_status_projection import project_job_status
    from synlynk.job_truth import ensure_effect_contract

    conn = sl._get_db()
    reservation_id = sl._open_reservation(
        conn, "codex", 4_000, scope="adhoc", job_id="job-wrapper"
    )
    conn.execute(
        "INSERT INTO daemon_jobs "
        "(job_id, agent, task, status, pid, enqueued_at, started_at, "
        "requires_gh_write, gh_write_target, gh_write_expect, process_state) "
        "VALUES ('job-wrapper', 'codex', 'comment on issue', 'running', 111, ?, ?, "
        "1, 'issue:2530', 'comment', 'running')",
        ("2026-10-22T10:00:00+00:00", "2026-10-22T10:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO daemon_jobs "
        "(job_id, agent, task, status, pid, parent_job_id, enqueued_at, started_at, process_state) "
        "VALUES ('job-child', 'codex', 'surviving child', 'running', 222, 'job-wrapper', ?, ?, 'running')",
        ("2026-10-22T10:00:00+00:00", "2026-10-22T10:00:00+00:00"),
    )
    ensure_effect_contract(conn, {
        "id": "job-wrapper",
        "requires_gh_write": True,
        "gh_write_expect": "comment",
        "gh_write_target": "issue:2530",
        "started_at": "2026-10-22T10:00:00+00:00",
    })
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: pid == 222)
    monkeypatch.setattr(
        jobs_mod, "_existing_terminal_summary_truth",
        lambda job_id: ("done", 0) if job_id == "job-wrapper" else None,
    )
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *args, **kwargs: True)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *args: None)
    monkeypatch.setattr(jobs_mod, "_ensure_daemon_job_cost_entry", lambda *args, **kwargs: True)
    monkeypatch.setattr(jobs_mod, "emit_event", lambda *args, **kwargs: None)

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    parent = conn.execute(
        "SELECT status, process_state FROM daemon_jobs WHERE job_id='job-wrapper'"
    ).fetchone()
    child = conn.execute(
        "SELECT status, process_state FROM daemon_jobs WHERE job_id='job-child'"
    ).fetchone()
    reservation = conn.execute(
        "SELECT status FROM harness_reservations WHERE id=?", (reservation_id,)
    ).fetchone()[0]
    projection = project_job_status(conn, "job-wrapper")
    evidence = conn.execute(
        "SELECT kind, result FROM job_evidence WHERE job_id='job-wrapper' ORDER BY kind"
    ).fetchall()
    outbox_count = conn.execute(
        "SELECT COUNT(*) FROM job_terminal_outbox WHERE job_id='job-wrapper'"
    ).fetchone()[0]
    conn.close()

    assert parent == ("done", "cleanup_unverified")
    assert child == ("running", "running")
    assert reservation == "open"
    assert projection["effect_state"] == "verified"
    assert projection["process_stop_verified"] is False
    assert outbox_count == 0
    assert ("remote_effect", "true") in evidence
    assert ("legacy_terminal_status", "true") in evidence


def test_reconcile_scope_review_uses_persisted_task_type_before_prompt_fallback(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    captured_task_types = {}

    def capture_scope_review_job(job, **kwargs):
        captured_task_types[job["id"]] = job["task_type"]
        return False

    conn = sl._get_db()
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at, task_type) "
        "VALUES (?, ?, ?, 'running', ?, ?, ?, ?)",
        [
            (
                "job-persisted-task-type",
                "codex",
                "implement the feature and review the code",
                999991,
                "2026-10-12T00:00:00",
                "2026-10-12T00:00:00",
                "implement",
            ),
            (
                "job-legacy-task-type",
                "codex",
                "implement the feature and review the code",
                999992,
                "2026-10-12T00:00:00",
                "2026-10-12T00:00:00",
                None,
            ),
        ],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_force_scope_review_for_sentinel_cotrip", capture_scope_review_job)
    monkeypatch.setattr(sl, "extract_tokens", lambda log_text, agent=None: (0, 0))
    monkeypatch.setattr(sl, "extract_model_version", lambda log_text, agent=None: "unknown")
    monkeypatch.setattr(sl, "update_costs", lambda *args, **kwargs: None)
    monkeypatch.setattr(sl, "_write_job_summary", lambda *args, **kwargs: None)

    jobs_mod._reconcile_daemon_jobs()

    assert captured_task_types == {
        "job-persisted-task-type": "implement",
        "job-legacy-task-type": "review",
    }


def test_scan_and_apply_reap_zombies(tmp_path, monkeypatch):
    from synlynk.jobs import scan_zombie_running_jobs, apply_reap_zombies
    import sqlite3

    db = tmp_path / "state.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        "CREATE TABLE daemon_jobs ("
        "job_id TEXT PRIMARY KEY, agent TEXT, task TEXT, story_id TEXT, status TEXT, "
        "priority INTEGER, depends_on TEXT, pid INTEGER, enqueued_at TEXT, started_at TEXT, "
        "completed_at TEXT, exit_code INTEGER, log_path TEXT, handoff_count INTEGER DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES "
        "('job-z1','agy','t',NULL,'running',5,'[]',111,'2026-08-01T00:00:00','2026-08-01T00:00:00',NULL,NULL,NULL,0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES "
        "('job-z2','claude','t',NULL,'running',5,'[]',222,'2026-08-01T00:00:00','2026-08-01T00:00:00',NULL,NULL,NULL,0)"
    )
    conn.commit()
    conn.close()

    def fake_kill(pid, sig):
        if int(pid) == 111:
            raise ProcessLookupError()
        # 222 alive

    monkeypatch.setattr("os.kill", fake_kill)
    cands = scan_zombie_running_jobs(str(db))
    by_id = {c["job_id"]: c for c in cands}
    assert by_id["job-z1"]["action"] == "reap"
    assert by_id["job-z2"]["action"] == "keep"

    reaped = apply_reap_zombies(cands)
    assert len(reaped) == 1
    assert reaped[0]["job_id"] == "job-z1"
    conn = sqlite3.connect(str(db))
    rows = {
        r[0]: (r[1], r[2])
        for r in conn.execute("SELECT job_id, status, exit_code FROM daemon_jobs")
    }
    assert rows["job-z1"] == ("timed_out", -9)
    assert rows["job-z2"][0] == "running"
    conn.close()


def test_scan_zombies_keeps_jobs_when_pid_access_is_denied(tmp_path, monkeypatch):
    """A PID we cannot inspect is potentially alive and must not be reaped."""
    from synlynk.jobs import scan_zombie_running_jobs
    import sqlite3

    db = tmp_path / "state.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        "CREATE TABLE daemon_jobs ("
        "job_id TEXT PRIMARY KEY, agent TEXT, pid INTEGER, started_at TEXT, status TEXT)"
    )
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, agent, pid, started_at, status) "
        "VALUES (?, ?, ?, ?, 'running')",
        [
            ("job-permission-denied", "agy", 111, "2026-08-01T00:00:00"),
            ("job-missing", "codex", 222, "2026-08-01T00:00:00"),
        ],
    )
    conn.commit()
    conn.close()

    def fake_kill(pid, sig):
        if int(pid) == 111:
            raise PermissionError()
        raise ProcessLookupError()

    monkeypatch.setattr("os.kill", fake_kill)

    candidates = scan_zombie_running_jobs(str(db))
    actions = {candidate["job_id"]: candidate["action"] for candidate in candidates}

    assert actions == {
        "job-permission-denied": "keep",
        "job-missing": "reap",
    }


def test_apply_reap_zombies_skips_candidate_that_settled_after_scan(tmp_path):
    """A scan/apply race must not overwrite a job settled by another worker."""
    from synlynk.jobs import apply_reap_zombies
    import sqlite3

    db = tmp_path / "state.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        "CREATE TABLE daemon_jobs ("
        "job_id TEXT PRIMARY KEY, agent TEXT, task TEXT, story_id TEXT, status TEXT, "
        "priority INTEGER, depends_on TEXT, pid INTEGER, enqueued_at TEXT, started_at TEXT, "
        "completed_at TEXT, exit_code INTEGER, log_path TEXT, handoff_count INTEGER DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES "
        "('job-race1','agy','t',NULL,'done',5,'[]',111,'2026-08-01T00:00:00',"
        "'2026-08-01T00:00:00','2026-08-01T00:01:00',0,NULL,0)"
    )
    conn.commit()
    conn.close()

    candidates = [{
        "job_id": "job-race1",
        "agent": "agy",
        "pid": 111,
        "started_at": "2026-08-01T00:00:00",
        "project": "test-project",
        "db_path": str(db),
        "action": "reap",
    }]

    assert apply_reap_zombies(candidates) == []

    conn = sqlite3.connect(str(db))
    assert conn.execute(
        "SELECT status, exit_code, completed_at FROM daemon_jobs WHERE job_id='job-race1'"
    ).fetchone() == ("done", 0, "2026-08-01T00:01:00")
    conn.close()


def test_apply_reap_zombies_only_mutates_reap_candidates(tmp_path):
    """Applying a mixed scan must leave live candidates untouched."""
    from synlynk.jobs import apply_reap_zombies
    import sqlite3

    db = tmp_path / "state.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        "CREATE TABLE daemon_jobs ("
        "job_id TEXT PRIMARY KEY, status TEXT, completed_at TEXT, exit_code INTEGER)"
    )
    conn.executemany(
        "INSERT INTO daemon_jobs (job_id, status, completed_at, exit_code) "
        "VALUES (?, 'running', NULL, NULL)",
        [("job-live",), ("job-dead",)],
    )
    conn.commit()
    conn.close()

    candidates = [
        {
            "job_id": "job-live",
            "db_path": str(db),
            "action": "keep",
        },
        {
            "job_id": "job-dead",
            "db_path": str(db),
            "action": "reap",
        },
    ]

    reaped = apply_reap_zombies(candidates)

    assert [candidate["job_id"] for candidate in reaped] == ["job-dead"]
    conn = sqlite3.connect(str(db))
    rows = {
        row[0]: row[1:]
        for row in conn.execute(
            "SELECT job_id, status, completed_at, exit_code "
            "FROM daemon_jobs ORDER BY job_id"
        )
    }
    conn.close()
    assert rows["job-dead"][0] == "timed_out"
    assert rows["job-dead"][1] is not None
    assert rows["job-dead"][2] == -9
    assert rows["job-live"] == ("running", None, None)


def test_cmd_jobs_reap_dry_run_and_apply(tmp_path, monkeypatch, capsys):
    from synlynk.jobs import cmd_jobs_reap
    import sqlite3

    db = tmp_path / "proj" / "state.db"
    db.parent.mkdir()
    conn = sqlite3.connect(str(db))
    conn.execute(
        "CREATE TABLE daemon_jobs ("
        "job_id TEXT PRIMARY KEY, agent TEXT, task TEXT, story_id TEXT, status TEXT, "
        "priority INTEGER, depends_on TEXT, pid INTEGER, enqueued_at TEXT, started_at TEXT, "
        "completed_at TEXT, exit_code INTEGER, log_path TEXT, handoff_count INTEGER DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES "
        "('job-dry1','agy','t',NULL,'running',5,'[]',333,'2026-08-01T00:00:00','2026-08-01T00:00:00',NULL,NULL,NULL,0)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr("os.kill", lambda pid, sig: (_ for _ in ()).throw(ProcessLookupError()))
    monkeypatch.setattr(
        "synlynk.jobs._iter_project_state_dbs",
        lambda all_projects=False: [str(db)],
    )

    assert cmd_jobs_reap(apply=False) == 0
    out = capsys.readouterr().out
    assert "DRY-RUN" in out
    assert "job-dry1" in out
    conn = sqlite3.connect(str(db))
    assert conn.execute("SELECT status FROM daemon_jobs WHERE job_id='job-dry1'").fetchone()[0] == "running"
    conn.close()

    assert cmd_jobs_reap(apply=True) == 0
    out = capsys.readouterr().out
    assert "APPLY" in out
    assert "Reaped 1" in out
    conn = sqlite3.connect(str(db))
    assert conn.execute("SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-dry1'").fetchone() == (
        "timed_out",
        -9,
    )
    conn.close()


def test_auto_reap_job_from_sentinel(project_dir):
    from synlynk import _get_db
    from synlynk.jobs import auto_reap_job_from_sentinel

    conn = _get_db()
    _seed_daemon_job(conn, "job-ad59d3ea", agent="agy", pid=99999)
    conn.close()

    # Pretend PID is dead
    import synlynk.jobs as jobs_mod
    # auto_reap does not check PID — it marks running → timed_out on sentinel code
    updated = auto_reap_job_from_sentinel(
        "HARNESS_INTERNAL_TIMEOUT",
        "Job job-ad59d3ea on agent 'agy' died from an internal harness timeout",
    )
    assert updated == "job-ad59d3ea"
    conn = _get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-ad59d3ea'"
    ).fetchone()
    effect_state = conn.execute(
        "SELECT effect_state FROM job_terminal_decision "
        "WHERE job_id='job-ad59d3ea' ORDER BY revision DESC LIMIT 1"
    ).fetchone()[0]
    conn.close()
    assert row == ("timed_out", -9)
    assert effect_state == "not_required"


def test_write_sentinel_stall_auto_reaps(project_dir, monkeypatch):
    """_write_sentinel_alert(STALL_NO_OUTPUT) flips daemon_jobs running → timed_out."""
    from synlynk import _get_db, _write_sentinel_alert

    conn = _get_db()
    _seed_daemon_job(conn, "job-bd8ff601", agent="claude", pid=1)
    conn.close()

    _write_sentinel_alert(
        "CRITICAL",
        "STALL_NO_OUTPUT",
        "Job job-bd8ff601 on agent 'claude' stalled with zero output after 30min. Process killed.",
    )
    conn = _get_db()
    row = conn.execute(
        "SELECT status FROM daemon_jobs WHERE job_id='job-bd8ff601'"
    ).fetchone()
    conn.close()
    assert row[0] == "timed_out"


def test_jobs_reap_cli_parser():
    from synlynk.cli import build_parser

    args = build_parser().parse_args(["jobs", "reap", "--apply", "--all-projects"])
    assert args.command == "jobs"
    assert args.jobs_cmd == "reap"
    assert args.apply is True
    assert args.all_projects is True


# --- Epic A1: daemon_jobs GTV -------------------------------------------------

def test_gtv_status_dead_pid_with_git_activity_is_failed_unverified():
    from synlynk.jobs import _gtv_status_for_daemon_exit

    git_state = {
        "has_activity": True,
        "remote_has_activity": False,
        "changed_files": ["src/foo.py"],
        "commits_ahead": 1,
        "dirty": False,
    }
    status, exit_code, label, note = _gtv_status_for_daemon_exit(None, git_state)
    assert status == "failed_unverified"
    assert exit_code is None
    assert "FAILED_UNVERIFIED" in (label or "")
    assert note and "GTV" in note


def test_gtv_status_remote_only_activity_is_done():
    from synlynk.jobs import _gtv_status_for_daemon_exit

    git_state = {
        "has_activity": False,
        "remote_has_activity": True,
        "remote_ref": "origin/dispatch/grok/job-x",
        "changed_files": [],
        "remote_files_touched": ["docs/a.md"],
    }
    status, exit_code, label, note = _gtv_status_for_daemon_exit(None, git_state)
    assert status == "done"
    assert exit_code == 0


def test_gtv_status_no_exit_no_git_is_timed_out():
    from synlynk.jobs import _gtv_status_for_daemon_exit

    status, exit_code, label, note = _gtv_status_for_daemon_exit(None, None)
    assert status == "timed_out"
    assert exit_code == -9


def test_gtv_status_structured_completion_is_authoritative():
    from synlynk.jobs import _gtv_status_for_daemon_exit

    status, exit_code, label, note = _gtv_status_for_daemon_exit(
        17, None, {"available": True, "completed": True}
    )
    assert (status, exit_code) == ("done", 0)
    assert "structured" in note


def test_unpushed_guard_accepts_pr_delivery_after_head_branch_deletion(monkeypatch):
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *args: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *args, **kwargs: True)

    conn = type("Conn", (), {"execute": lambda self, *args: (_ for _ in ()).throw(AssertionError("must not mark false"))})()
    state = {"commits_ahead": 1, "base_commit": "base-sha"}

    assert jobs_mod._guard_unpushed_branch(
        conn, "job-merged", "done", "/tmp/missing-worktree", "fix/job-merged", state,
        "2026-10-04T09:00:00",
    ) == "done"


def test_unpushed_guard_retries_on_inconclusive_check_instead_of_settling(monkeypatch):
    import sqlite3
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *args: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *args, **kwargs: None)

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "gh_write_verified TEXT, unpushed_branch_check_attempts INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute("INSERT INTO daemon_jobs (job_id, status) VALUES ('job-retry', 'done')")
    conn.commit()

    state = {"commits_ahead": 1, "base_commit": "base-sha"}

    for expected_attempts in (1, 2, 3):
        result = jobs_mod._guard_unpushed_branch(
            conn, "job-retry", "done", "/tmp/missing-worktree", "fix/job-retry", state,
            "2026-10-04T09:00:00",
        )
        assert result == "done"
        attempts = conn.execute(
            "SELECT unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id='job-retry'"
        ).fetchone()[0]
        assert attempts == expected_attempts

    conn.close()


def test_unpushed_guard_settles_unpushed_after_retry_cap_exhausted(monkeypatch):
    import sqlite3
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *args: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *args, **kwargs: None)

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "gh_write_verified TEXT, unpushed_branch_check_attempts INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, status, unpushed_branch_check_attempts) "
        "VALUES ('job-cap', 'done', 3)"
    )
    conn.commit()

    state = {"commits_ahead": 1, "base_commit": "base-sha"}

    result = jobs_mod._guard_unpushed_branch(
        conn, "job-cap", "done", "/tmp/missing-worktree", "fix/job-cap", state,
        "2026-10-04T09:00:00",
    )

    assert result == jobs_mod.STATUS_UNPUSHED_BRANCH
    row = conn.execute(
        "SELECT gh_write_verified, unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id='job-cap'"
    ).fetchone()
    assert row == ("false", 3)
    conn.close()


def test_unpushed_guard_confirmed_push_short_circuits_regardless_of_attempts(monkeypatch):
    import sqlite3
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *args: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *args, **kwargs: True)

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "gh_write_verified TEXT, unpushed_branch_check_attempts INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, status, unpushed_branch_check_attempts) "
        "VALUES ('job-confirmed', 'done', 2)"
    )
    conn.commit()

    state = {"commits_ahead": 1, "base_commit": "base-sha"}

    result = jobs_mod._guard_unpushed_branch(
        conn, "job-confirmed", "done", "/tmp/missing-worktree", "fix/job-confirmed", state,
        "2026-10-04T09:00:00",
    )

    assert result == "done"
    row = conn.execute(
        "SELECT gh_write_verified, unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id='job-confirmed'"
    ).fetchone()
    assert row == (None, 2)
    conn.close()


def test_unpushed_branch_retry_pending_true_only_while_retrying_below_cap():
    import sqlite3
    import synlynk.jobs as jobs_mod

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, "
        "unpushed_branch_check_attempts INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, unpushed_branch_check_attempts) VALUES ('job-a', 1)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, unpushed_branch_check_attempts) VALUES ('job-b', 0)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, unpushed_branch_check_attempts) VALUES ('job-c', 3)"
    )
    conn.commit()

    assert jobs_mod._unpushed_branch_retry_pending(conn, "job-a", "done", "done") is True
    assert jobs_mod._unpushed_branch_retry_pending(conn, "job-b", "done", "done") is False
    assert jobs_mod._unpushed_branch_retry_pending(conn, "job-c", "done", "done") is False
    assert jobs_mod._unpushed_branch_retry_pending(
        conn, "job-a", "done", jobs_mod.STATUS_UNPUSHED_BRANCH
    ) is False

    conn.close()


def test_terminal_reconciliation_does_not_overwrite_settled_row(tmp_path):
    """A stale reconciler pass must lose the terminal-state CAS race."""
    import sqlite3
    from synlynk.jobs import _persist_daemon_job_terminal

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, exit_code INTEGER, completed_at TEXT)")
    conn.execute(
        "INSERT INTO daemon_jobs VALUES ('job-cas', 'done', 0, '2026-09-08T12:00:00')"
    )
    conn.commit()

    settled = _persist_daemon_job_terminal(
        conn, "job-cas", "timed_out", -9, "2026-09-08T12:01:00", only_running=True
    )

    assert settled is False
    assert conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-cas'"
    ).fetchone() == ("done", 0)
    conn.close()


def test_terminal_reconciliation_allows_only_one_zombie_claimant(tmp_path):
    """A second reconciler cannot settle a job claimed by the first one."""
    import sqlite3
    from synlynk.jobs import _claim_daemon_job_terminal, _persist_daemon_job_terminal

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "exit_code INTEGER, completed_at TEXT, terminal_claim_token TEXT)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES ('job-zombie-cas', 'running', NULL, NULL, NULL)"
    )
    conn.commit()

    first_token = _claim_daemon_job_terminal(conn, "job-zombie-cas")
    second_token = _claim_daemon_job_terminal(conn, "job-zombie-cas")

    assert first_token
    assert second_token is None
    assert _persist_daemon_job_terminal(
        conn,
        "job-zombie-cas",
        "killed_zombie",
        -9,
        "2026-09-08T12:01:00",
        only_running=True,
        terminal_claim_token="losing-reconciler-token",
    ) is False
    assert conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-zombie-cas'"
    ).fetchone() == ("running", None)
    conn.close()


def test_terminal_claim_only_applies_to_running_unclaimed_job(tmp_path):
    import sqlite3
    from synlynk.jobs import _claim_daemon_job_terminal

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "terminal_claim_token TEXT)"
    )
    conn.executemany(
        "INSERT INTO daemon_jobs VALUES (?, ?, ?)",
        [
            ("job-running", "running", None),
            ("job-done", "done", None),
            ("job-claimed", "running", "existing-token"),
        ],
    )
    conn.commit()

    assert _claim_daemon_job_terminal(conn, "job-running")
    assert _claim_daemon_job_terminal(conn, "job-done") is None
    assert _claim_daemon_job_terminal(conn, "job-claimed") is None
    conn.close()


def test_terminal_claim_can_be_released_for_a_later_reconciliation(tmp_path):
    import sqlite3
    from synlynk.jobs import _claim_daemon_job_terminal, _release_daemon_job_terminal_claim

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "terminal_claim_token TEXT)"
    )
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-retry', 'running', NULL)")
    conn.commit()

    token = _claim_daemon_job_terminal(conn, "job-retry")
    _release_daemon_job_terminal_claim(conn, "job-retry", token)

    assert _claim_daemon_job_terminal(conn, "job-retry")
    conn.close()


def test_terminal_persist_accepts_the_winning_claim_token(tmp_path):
    import sqlite3
    from synlynk.jobs import _claim_daemon_job_terminal, _persist_daemon_job_terminal

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "exit_code INTEGER, completed_at TEXT, terminal_claim_token TEXT)"
    )
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-finish', 'running', NULL, NULL, NULL)")
    conn.commit()

    token = _claim_daemon_job_terminal(conn, "job-finish")
    assert _persist_daemon_job_terminal(
        conn,
        "job-finish",
        "killed_zombie",
        -9,
        "2026-09-08T12:01:00",
        only_running=True,
        terminal_claim_token=token,
    ) is True
    assert conn.execute(
        "SELECT status, exit_code, completed_at FROM daemon_jobs WHERE job_id='job-finish'"
    ).fetchone() == ("killed_zombie", -9, "2026-09-08T12:01:00")
    conn.close()


def test_terminal_persist_without_claim_cannot_overwrite_claimed_job(tmp_path):
    """A stale reconciler must not bypass an active zombie terminal claim."""
    import sqlite3
    from synlynk.jobs import _claim_daemon_job_terminal, _persist_daemon_job_terminal

    conn = sqlite3.connect(str(tmp_path / "state.db"))
    conn.execute(
        "CREATE TABLE daemon_jobs (job_id TEXT PRIMARY KEY, status TEXT, "
        "exit_code INTEGER, completed_at TEXT, terminal_claim_token TEXT)"
    )
    conn.execute(
        "INSERT INTO daemon_jobs VALUES ('job-claimed-stale', 'running', NULL, NULL, NULL)"
    )
    conn.commit()

    assert _claim_daemon_job_terminal(conn, "job-claimed-stale")
    assert _persist_daemon_job_terminal(
        conn,
        "job-claimed-stale",
        "failed",
        1,
        "2026-09-08T12:02:00",
        only_running=True,
        terminal_claim_token=None,
    ) is False
    assert conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-claimed-stale'"
    ).fetchone() == ("running", None)
    conn.close()


def test_reconcile_daemon_jobs_and_reconcile_jobs_agree_on_terminal_status(project_dir, monkeypatch, tmp_path):
    """Parity regression test for #331/#579: both reconciliation mechanisms
    must reach the same terminal status for equivalent job evidence (real
    git activity, non-zero exit) - this is the scenario where they
    historically diverged (daemon path GTV'd, legacy path didn't).
    """
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    git_state = {"has_activity": True, "commits_ahead": 2, "dirty": False, "changed_files": ["a.py"]}
    monkeypatch.setattr(jobs_mod, "_inspect_worktree_git_state", lambda *a, **kw: git_state)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: "/tmp/fake-wt")
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path) VALUES ('job-parity1', 'codex', 'story-1', 'implement thing', "
        "'running', 999999, '2026-08-15T00:00:00', '2026-08-15T00:00:00', NULL)"
    )
    conn.commit()
    conn.close()
    jobs_mod._reconcile_daemon_jobs()
    conn = sl._get_db()
    daemon_status = conn.execute(
        "SELECT status FROM daemon_jobs WHERE job_id='job-parity1'"
    ).fetchone()[0]
    conn.close()

    from synlynk import dispatch as dispatch_mod
    legacy_job = {
        "id": "job-parity1-legacy", "status": "running", "agent": "codex",
        "log_file": str(tmp_path / "job.log"), "pid": None,
        "worktree_path": "/tmp/fake-wt", "worktree_branch": "dispatch/codex/job-parity1-legacy",
        "started_at": "2026-08-15T00:00:00",
    }
    (tmp_path / "job.log").write_text("output")
    import os as _os
    old_mtime = __import__("time").time() - 3600
    _os.utime(tmp_path / "job.log", (old_mtime, old_mtime))
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", lambda *a, **kw: git_state)
    stalled = dispatch_mod._check_job_stall(legacy_job, {"stall_timeout_minutes": 30}, str(tmp_path / "sentinel.md"))

    # Both mechanisms see real git activity (has_activity=True) - neither should
    # discard the job as a bare failure/unknown; the daemon path GTVs it into a
    # non-"unknown", non-bare-"failed" status, and the legacy path extends the
    # timeout rather than killing (returns False = not stalled).
    assert daemon_status not in ("unknown", "failed")
    assert stalled is False


def test_daemon_job_worktree_path_from_log(tmp_path):
    from synlynk.jobs import _daemon_job_worktree_path

    wt = tmp_path / "worktrees" / "job-abc"
    log = wt / ".synlynk" / "logs" / "job-abc.log"
    log.parent.mkdir(parents=True)
    log.write_text("x")
    assert _daemon_job_worktree_path("job-abc", str(log)) == str(wt)


def test_reconcile_daemon_jobs_gtv_uses_files_not_empty_summary(project_dir, monkeypatch):
    """Dead PID + git activity → failed_unverified with files in summary (#579)."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-gtv1"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")
    # no .exit file

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, priority, depends_on, "
        "pid, enqueued_at, started_at, log_path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            job_id, "grok", "do thing", "story-gtv", "running", 5, "[]",
            99999999, "2026-08-09T10:00:00", "2026-08-09T10:00:01", str(log),
        ),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: False)
    monkeypatch.setattr(
        jobs_mod,
        "_inspect_worktree_git_state",
        lambda path, branch=None, started_at=None: {
            "has_activity": True,
            "remote_has_activity": False,
            "changed_files": ["src/fixed.py"],
            "commits_ahead": 1,
            "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: {
        "_get_db": sl._get_db,
        "extract_tokens": lambda log_text, agent="": type("T", (), {"basis": "none"})() if False else __import__("synlynk").extract_tokens(log_text, agent=agent) if hasattr(__import__("synlynk"), "extract_tokens") else (0, 0),
        "extract_model_version": lambda *a, **k: "test",
        "update_costs": lambda *a, **k: None,
        "_write_job_summary": sl._write_job_summary,
        "_release_reservation": None,
        "_inspect_worktree_git_state": lambda *a, **k: {
            "has_activity": True,
            "remote_has_activity": False,
            "changed_files": ["src/fixed.py"],
            "commits_ahead": 1,
            "dirty": False,
        },
        "_worktree_files_touched": lambda p, base_sha=None: ["src/fixed.py"],
    }.get(name, getattr(sl, name, default)))

    # Simpler: only override what we need via module attributes used by _reconcile
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)

    def fake_pkg(name, default=None):
        if name == "_get_db":
            return sl._get_db
        if name == "extract_tokens":
            def _tok(log_text, agent=""):
                class TC(tuple):
                    basis = "none"
                return TC((10, 5))
            return _tok
        if name == "extract_model_version":
            return lambda *a, **k: "m"
        if name == "update_costs":
            return lambda *a, **k: None
        if name == "_write_job_summary":
            return sl._write_job_summary
        if name == "_release_reservation":
            return None
        if name == "_inspect_worktree_git_state":
            return lambda *a, **k: {
                "has_activity": True,
                "remote_has_activity": False,
                "changed_files": ["src/fixed.py"],
                "commits_ahead": 1,
                "dirty": False,
            }
        if name == "_worktree_files_touched":
            return lambda p, base_sha=None: ["src/fixed.py"]
        return getattr(sl, name, default)

    monkeypatch.setattr(jobs_mod, "_pkg", fake_pkg)
    monkeypatch.setattr(sl, "load_config", lambda: {"fenced_commands": []})

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    conn.close()
    assert row[0] == "unpushed_branch"
    assert row[1] == 1

    summary = (project_dir / ".synlynk" / "logs" / f"{job_id}.summary").read_text()
    assert "FAILED_UNVERIFIED" in summary or "failed_unverified" in summary.lower() or "exit unknown" in summary
    assert "src/fixed.py" in summary or "1 touched" in summary


# --- Epic A2: cost completeness (#752) ---------------------------------------

def test_ensure_daemon_job_cost_entry_writes_when_missing(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-cost-a2"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, enqueued_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (job_id, "claude", "t", "done", 5, "[]", "2026-08-09T12:00:00"),
    )
    conn.commit()

    wrote = []

    def fake_update(*a, **kw):
        wrote.append(kw.get("job_id") or (a[0] if a else None))
        from synlynk.db import _insert_cost_row
        _insert_cost_row(
            session_date="2026-08-09",
            agent="claude",
            model="test",
            input_tokens=1,
            output_tokens=1,
            cache_read_tokens=0,
            cost_source="estimated_tshirt",
            total_cost_usd=0.01,
            job_id=job_id,
        )

    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: {
        "_get_db": sl._get_db,
        "update_costs": fake_update,
        "extract_tokens": lambda *a, **k: (0, 0),
        "extract_model_version": lambda *a, **k: "m",
    }.get(name, getattr(sl, name, default)))

    assert jobs_mod._ensure_daemon_job_cost_entry(job_id, "claude", None, "", conn=conn) is True
    assert wrote
    # second call no-ops
    assert jobs_mod._ensure_daemon_job_cost_entry(job_id, "claude", None, "", conn=conn) is False
    n = conn.execute("SELECT COUNT(*) FROM cost_entries WHERE job_id=?", (job_id,)).fetchone()[0]
    conn.close()
    assert n == 1


def test_ensure_daemon_job_cost_entry_skips_when_present(project_dir):
    import synlynk as sl
    from synlynk.db import _insert_cost_row
    import synlynk.jobs as jobs_mod

    job_id = "job-cost-a2b"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, enqueued_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (job_id, "claude", "t", "done", 5, "[]", "2026-08-09T12:00:00"),
    )
    conn.commit()
    conn.close()

    _insert_cost_row(
        session_date="2026-08-09", agent="claude", model="t",
        input_tokens=5, output_tokens=1, cache_read_tokens=0,
        cost_source="actual", total_cost_usd=0.1, job_id=job_id,
    )
    conn = sl._get_db()
    assert jobs_mod._ensure_daemon_job_cost_entry(job_id, "claude", None, "", conn=conn) is False
    conn.close()


def test_terminal_job_marks_missing_cost_when_update_costs_is_a_noop(project_dir, monkeypatch, capsys):
    """A terminal job must explain an absent row instead of silently looking free."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-cost-missing-marker"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, enqueued_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (job_id, "codex", "t", "done", 5, "[]", "2026-08-09T12:00:00"),
    )
    conn.commit()

    monkeypatch.setattr(jobs_mod, "_pkg", lambda name, default=None: {
        "_get_db": sl._get_db,
        "update_costs": lambda *a, **k: None,
        "extract_tokens": lambda *a, **k: (0, 0),
        "extract_model_version": lambda *a, **k: "m",
    }.get(name, getattr(sl, name, default)))

    assert jobs_mod._ensure_daemon_job_cost_entry(job_id, "codex", None, "", conn=conn) is False
    row = conn.execute(
        "SELECT cost_missing_reason FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    cost_count = conn.execute(
        "SELECT COUNT(*) FROM cost_entries WHERE job_id=?", (job_id,)
    ).fetchone()[0]
    conn.close()
    assert cost_count == 0
    assert row[0] == "update_costs returned without a cost_entries row"
    assert f"cost capture failed for {job_id}" in capsys.readouterr().err


def test_dispatch_cost_capture_persists_pr(project_dir, monkeypatch):
    import synlynk as sl
    from synlynk.jobs import _ensure_daemon_job_cost_entry

    monkeypatch.setattr(sl, "_is_migrated", lambda: True)
    monkeypatch.setattr(sl, "_generate_costs_md", lambda: None)
    monkeypatch.setattr(sl, "_dr_sync", lambda *_: None)
    conn = sl._get_db()
    try:
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, enqueued_at) "
            "VALUES ('job-cost-pr', 'codex', 't', 'done', 5, '[]', '2026-08-09T12:00:00')"
        )
        conn.commit()
        assert _ensure_daemon_job_cost_entry(
            "job-cost-pr", "codex", None, "https://github.com/example/repo/pull/123", conn=conn
        )
        assert conn.execute(
            "SELECT pr_number FROM cost_entries WHERE job_id='job-cost-pr'"
        ).fetchone()[0] == 123
    finally:
        conn.close()


def test_reconcile_daemon_jobs_emits_job_terminal_cost_recorded_true(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod
    from synlynk.events import pending_events

    job_id = "job-terminal-true"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at, dispatch_context) "
        "VALUES (?,'codex','t','running',999999,'2026-08-12T00:00:00','2026-08-12T00:00:00','headless')",
        (job_id,),
    )
    conn.commit()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(sl, "extract_tokens", lambda log_text, agent=None: (0, 0))
    monkeypatch.setattr(sl, "extract_model_version", lambda log_text, agent=None: "unknown")
    monkeypatch.setattr(sl, "update_costs", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_write_job_summary", lambda *a, **k: None)

    sl._reconcile_daemon_jobs()

    events = pending_events("test-observer", "job_terminal")
    matching = [e for e in events if e["payload"]["job_id"] == job_id]
    assert len(matching) == 1
    payload = matching[0]["payload"]
    assert payload["status"] in ("done", "failed_unverified", "timed_out", "failed")
    assert payload["cost_recorded"] is True
    assert payload["dispatch_context"] == "headless"


def test_reconcile_daemon_jobs_emits_job_terminal_cost_recorded_false_when_row_exists(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod
    from synlynk.db import _insert_cost_row
    from synlynk.events import pending_events

    job_id = "job-terminal-false"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at, dispatch_context) "
        "VALUES (?,'codex','t','running',999999,'2026-08-12T00:00:00','2026-08-12T00:00:00','home')",
        (job_id,),
    )
    conn.commit()
    _insert_cost_row(
        session_date="2026-08-12", agent="codex", model="t",
        input_tokens=1, output_tokens=1, cache_read_tokens=0,
        cost_source="actual", total_cost_usd=0.01, job_id=job_id,
    )

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(sl, "extract_tokens", lambda log_text, agent=None: (0, 0))
    monkeypatch.setattr(sl, "extract_model_version", lambda log_text, agent=None: "unknown")
    monkeypatch.setattr(sl, "update_costs", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_write_job_summary", lambda *a, **k: None)

    sl._reconcile_daemon_jobs()

    events = pending_events("test-observer2", "job_terminal")
    matching = [e for e in events if e["payload"]["job_id"] == job_id]
    assert len(matching) == 1
    payload = matching[0]["payload"]
    assert payload["cost_recorded"] is False
    assert payload["dispatch_context"] == "home"


def test_reconcile_daemon_jobs_emits_job_terminal_on_preferred_summary_path(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod
    from synlynk.events import pending_events

    job_id = "job-terminal-preferred"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at, dispatch_context) "
        "VALUES (?,'agy','t','running',NULL,'2026-08-12T00:00:00','2026-08-12T00:00:00','headless')",
        (job_id,),
    )
    conn.commit()

    monkeypatch.setattr(
        jobs_mod, "_existing_terminal_summary_truth",
        lambda job_id: ("done", 0),
    )

    sl._reconcile_daemon_jobs()

    events = pending_events("test-observer3", "job_terminal")
    matching = [e for e in events if e["payload"]["job_id"] == job_id]
    assert len(matching) == 1
    payload = matching[0]["payload"]
    assert payload["status"] == "done"
    assert payload["cost_recorded"] is True


def test_reconcile_daemon_jobs_sets_succeeded_gh_write_failed_when_verified_false(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, gh_write_target) "
        "VALUES ('job-ghw1', 'grok', 'story-1', 'close issue 701', 'running', 999999, "
        "'2026-08-15T00:00:00', '2026-08-15T00:00:00', NULL, 1, 'issue:701')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_existing_terminal_summary_truth", lambda job_id: ("done", 0))
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda target, expect, **kw: False)
    jobs_mod._reconcile_daemon_jobs()
    conn = sl._get_db()
    row = conn.execute("SELECT status, gh_write_verified FROM daemon_jobs WHERE job_id='job-ghw1'").fetchone()
    conn.close()
    assert row[0] == "succeeded_gh_write_failed"
    assert row[1] == "false"


def test_reconcile_daemon_jobs_retries_unknown_gh_write_before_settling(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at, "
        "requires_gh_write, gh_write_target) VALUES "
        "('job-ghw-retry', 'codex', 'close issue 701', 'running', 999999, "
        "'2026-08-15T00:00:00', '2026-08-15T00:00:00', 1, 'issue:701')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_existing_terminal_summary_truth", lambda job_id: ("done", 0))
    results = iter((RuntimeError("transient network failure"), True))

    def fake_verified(target, expect, **kw):
        result = next(results)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(jobs_mod, "gh_write_verified", fake_verified)

    jobs_mod._reconcile_daemon_jobs()
    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, gh_write_verified, gh_write_verification_attempts "
        "FROM daemon_jobs WHERE job_id='job-ghw-retry'"
    ).fetchone() == ("running", "unknown", 1)
    conn.close()

    jobs_mod._reconcile_daemon_jobs()
    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, gh_write_verified, gh_write_verification_attempts "
        "FROM daemon_jobs WHERE job_id='job-ghw-retry'"
    ).fetchone() == ("done", "true", 1)
    conn.close()


def test_reconcile_daemon_jobs_settles_after_gh_write_unknown_retry_cap(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, started_at, "
        "requires_gh_write, gh_write_target) VALUES "
        "('job-ghw-cap', 'codex', 'close issue 701', 'running', 999999, "
        "'2026-08-15T00:00:00', '2026-08-15T00:00:00', 1, 'issue:701')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_existing_terminal_summary_truth", lambda job_id: ("done", 0))
    calls = []
    monkeypatch.setattr(
        jobs_mod, "gh_write_verified",
        lambda target, expect, **kw: calls.append(target) or None,
    )

    for _ in range(3):
        jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, gh_write_verified, gh_write_verification_attempts "
        "FROM daemon_jobs WHERE job_id='job-ghw-cap'"
    ).fetchone() == ("failed_verification", "unknown", 3)
    conn.close()
    assert len(calls) == 3


@pytest.mark.parametrize(
    "job_id, old_status, target",
    [
        ("job-2137", "failed", "pr:2137"),
        ("job-2138", "failed_unverified", "pr:2138"),
        ("job-2139", "permission_denied", "pr:2139"),
        ("job-2163", "failed", "pr:2163"),
        ("job-ff128051", "failed", "pr:2193"),
        ("job-7e404db7", "unpushed_branch", "pr:2193"),
    ],
)
def test_terminal_false_negative_replay_accepts_later_stronger_evidence(
    project_dir, monkeypatch, job_id, old_status, target
):
    """Historical false negatives must be revisable by verified GitHub evidence."""
    from datetime import datetime, timedelta
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    started_ts = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S")
    ended_ts = (datetime.now() - timedelta(minutes=59)).strftime("%Y-%m-%dT%H:%M:%S")
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, worktree_branch, "
        "terminal_evidence_strength) VALUES (?, 'codex', 'review PR', ?, NULL, "
        "?, ?, 1, ?, ?, 'local')",
        (job_id, old_status, started_ts, started_ts, target, f"dispatch/codex/{job_id}"),
    )
    conn.commit()
    sl._save_jobs([{
        "id": job_id,
        "status": "done",
        "exit_code": 0,
        "started_at": started_ts,
        "ended_at": ended_ts,
        "requires_gh_write": True,
        "gh_write_target": target,
        "worktree_branch": f"dispatch/codex/{job_id}",
    }])
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *args, **kwargs: True)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *args, **kwargs: True)

    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 1
    row = conn.execute(
        "SELECT status, gh_write_verified, terminal_evidence_strength "
        "FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()
    conn.close()
    assert row == ("done", "true", "github")


def test_unknown_terminal_verification_exhaustion_is_labeled_failure(project_dir, monkeypatch):
    """A bounded unknown window must not become a permanent local success."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-unknown-verification-window"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, gh_write_verification_attempts) "
        "VALUES (?, 'codex', 'review PR', 'running', '2026-10-10T10:00:00', "
        "'2026-10-10T10:00:00', 1, 'pr:2193', 3)", (job_id,)
    )
    conn.commit()
    sl._save_jobs([{
        "id": job_id,
        "status": "done",
        "exit_code": 0,
        "started_at": "2026-10-10T10:00:00",
        "ended_at": "2026-10-10T10:01:00",
        "requires_gh_write": True,
        "gh_write_target": "pr:2193",
    }])
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda *args, **kwargs: None)

    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 1
    assert conn.execute(
        "SELECT status, terminal_evidence_strength FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone() == ("failed_verification", "unknown")
    conn.close()


def test_reconcile_daemon_jobs_defers_on_inconclusive_unpushed_branch_check(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-unpushed-defer"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path) VALUES "
        "(?, 'codex', 'implement thing', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?)",
        (job_id, str(log), str(wt)),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_existing_terminal_summary_truth", lambda job_id: ("done", 0))
    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: {
            "has_activity": True, "commits_ahead": 1, "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()
    assert row == ("running", 1)


def test_reconcile_daemon_jobs_settles_unpushed_branch_after_retry_cap(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-unpushed-cap"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, unpushed_branch_check_attempts) VALUES "
        "(?, 'codex', 'implement thing', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, 3)",
        (job_id, str(log), str(wt)),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_existing_terminal_summary_truth", lambda job_id: ("done", 0))
    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: {
            "has_activity": True, "commits_ahead": 1, "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)

    monkeypatch.delenv("SYNLYNK_JOBS_LIVE_VERIFY", raising=False)
    jobs_mod.cmd_jobs(all_jobs=True)
    conn = sl._get_db()
    assert conn.execute(
        "SELECT status FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone() == ("running",)
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, gh_write_verified, unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()
    assert row == (jobs_mod.STATUS_UNPUSHED_BRANCH, "false", 3)


def test_reconcile_daemon_jobs_finalizes_unpushed_commits_before_effect_verification(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(sl, "_inspect_worktree_git_state", jobs_mod._inspect_worktree_git_state)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)

    worktree = project_dir / "worktrees" / "job-daemon-unpushed"
    worktree.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(worktree)], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.name", "t"], check=True)
    (worktree / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "init"], check=True)
    base_sha = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "-C", str(worktree), "checkout", "-q", "-b", "dispatch/codex/job-daemon-unpushed"],
        check=True,
    )
    (worktree / "feature.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "local commit"], check=True)

    log_path = project_dir / ".synlynk" / "logs" / "job-daemon-unpushed.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("Committed locally.\n")
    (log_path.parent / "job-daemon-unpushed.log.exit").write_text("0\n")

    conn = sl._get_db()
    dispatch_mod._ensure_daemon_job_columns(conn, {"base_sha": "TEXT"})
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch, base_sha) "
        "VALUES (?, 'codex', 'story-daemon-unpushed', 'implement feature', 'running', 99999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, ?, ?)",
        (
            "job-daemon-unpushed",
            str(log_path),
            str(worktree),
            "dispatch/codex/job-daemon-unpushed",
            base_sha,
        ),
    )
    conn.commit()
    conn.close()

    call_order = []
    real_gate = jobs_mod._apply_dispatch_gate
    real_guard = jobs_mod._guard_unpushed_branch
    real_verify = jobs_mod._verify_daemon_terminal_status

    def tracked_gate(job):
        call_order.append("gate")
        return real_gate(job)

    def fake_finalize(job, git_state):
        call_order.append("finalize")

    def tracked_guard(*args, **kwargs):
        call_order.append("verify")
        return real_guard(*args, **kwargs)

    def tracked_verify(*args, **kwargs):
        call_order.append("gh_verify")
        return real_verify(*args, **kwargs)

    monkeypatch.setattr(jobs_mod, "_apply_dispatch_gate", tracked_gate)
    monkeypatch.setattr(jobs_mod, "_finalize_completed_worktree_job", fake_finalize)
    monkeypatch.setattr(jobs_mod, "_guard_unpushed_branch", tracked_guard)
    monkeypatch.setattr(jobs_mod, "_verify_daemon_terminal_status", tracked_verify)

    jobs_mod._reconcile_daemon_jobs_once()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id=?",
        ("job-daemon-unpushed",),
    ).fetchone()
    conn.close()

    assert call_order == ["gate", "finalize", "verify", "gh_verify"]
    assert row == (jobs_mod.STATUS_UNPUSHED_BRANCH, 1)


def test_reconcile_daemon_jobs_skips_unpushed_guard_and_effect_verify_when_gate_blocks(
    project_dir, monkeypatch
):
    import synlynk as sl
    import synlynk.dispatch as dispatch_mod
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(sl, "_inspect_worktree_git_state", jobs_mod._inspect_worktree_git_state)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)

    worktree = project_dir / "worktrees" / "job-daemon-gate-blocked"
    worktree.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(worktree)], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(worktree), "config", "user.name", "t"], check=True)
    (worktree / "README.md").write_text("hello")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "init"], check=True)
    base_sha = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "-C", str(worktree), "checkout", "-q", "-b", "dispatch/codex/job-daemon-gate-blocked"],
        check=True,
    )
    (worktree / "feature.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(worktree), "add", "."], check=True)
    subprocess.run(["git", "-C", str(worktree), "commit", "-q", "-m", "local commit"], check=True)

    log_path = project_dir / ".synlynk" / "logs" / "job-daemon-gate-blocked.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("Committed locally.\n")
    (log_path.parent / "job-daemon-gate-blocked.log.exit").write_text("0\n")

    conn = sl._get_db()
    dispatch_mod._ensure_daemon_job_columns(conn, {"base_sha": "TEXT"})
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch, base_sha, requires_gh_write) "
        "VALUES (?, 'codex', 'story-daemon-gate-blocked', 'implement feature', 'running', 99999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, ?, ?, 1)",
        (
            "job-daemon-gate-blocked",
            str(log_path),
            str(worktree),
            "dispatch/codex/job-daemon-gate-blocked",
            base_sha,
        ),
    )
    conn.commit()
    conn.close()

    call_order = []

    def blocking_gate(job):
        call_order.append("gate")
        job["status"] = "needs_fix"
        job["suite_result"] = {
            "passed": 0,
            "failed": 1,
            "skipped": 0,
            "reason": "gate suite timed out",
        }

    def tracked_finalize(job, git_state):
        call_order.append("finalize")

    def tracked_guard(*args, **kwargs):
        call_order.append("verify")
        return args[2]

    def tracked_verify(*args, **kwargs):
        call_order.append("gh_verify")
        return args[4], "true"

    monkeypatch.setattr(jobs_mod, "_apply_dispatch_gate", blocking_gate)
    monkeypatch.setattr(jobs_mod, "_finalize_completed_worktree_job", tracked_finalize)
    monkeypatch.setattr(jobs_mod, "_guard_unpushed_branch", tracked_guard)
    monkeypatch.setattr(jobs_mod, "_verify_daemon_terminal_status", tracked_verify)

    jobs_mod._reconcile_daemon_jobs_once()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, gh_write_verified FROM daemon_jobs WHERE job_id=?",
        ("job-daemon-gate-blocked",),
    ).fetchone()
    conn.close()

    assert call_order == ["gate"]
    assert row == ("needs_fix", None)


def test_reconcile_terminal_jobs_json_defers_on_inconclusive_unpushed_branch_check(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-bridge-unpushed-defer"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch) VALUES "
        "(?, 'codex', 'implement thing', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, ?)",
        (job_id, str(log), str(wt), f"fix/{job_id}"),
    )
    conn.commit()
    conn.close()

    sl._save_jobs([{
        "id": job_id, "agent": "codex", "status": "completed",
        "task": "implement thing", "started_at": "2026-10-04T09:00:00",
        "ended_at": "2026-10-04T09:05:00", "exit_code": 0,
        "requires_gh_write": False,
    }])

    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: {
            "has_activity": True, "commits_ahead": 1,
            "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    row = conn.execute(
        "SELECT status, unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()

    assert repaired == 0
    assert row == ("running", 1)


def test_reconcile_terminal_jobs_json_settles_unpushed_branch_after_retry_cap(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-bridge-unpushed-cap"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch, unpushed_branch_check_attempts) VALUES "
        "(?, 'codex', 'implement thing', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, ?, 3)",
        (job_id, str(log), str(wt), f"fix/{job_id}"),
    )
    conn.commit()
    conn.close()

    sl._save_jobs([{
        "id": job_id, "agent": "codex", "status": "completed",
        "task": "implement thing", "started_at": "2026-10-04T09:00:00",
        "ended_at": "2026-10-04T09:05:00", "exit_code": 0,
        "requires_gh_write": False,
    }])
    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: {
            "has_activity": True, "commits_ahead": 1,
            "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    row = conn.execute(
        "SELECT status, gh_write_verified, unpushed_branch_check_attempts FROM daemon_jobs WHERE job_id=?",
        (job_id,),
    ).fetchone()
    conn.close()

    assert repaired == 1
    assert row == (jobs_mod.STATUS_UNPUSHED_BRANCH, "false", 3)


def test_reconcile_terminal_jobs_json_uses_worktree_path_fallback(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-bridge-unpushed-fallback"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_branch) VALUES "
        "(?, 'codex', 'implement thing', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?)",
        (job_id, str(log), f"fix/{job_id}"),
    )
    conn.commit()
    conn.close()
    sl._save_jobs([{
        "id": job_id, "status": "completed", "started_at": "2026-10-04T09:00:00",
        "ended_at": "2026-10-04T09:05:00", "exit_code": 0,
    }])

    inspected = []
    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: inspected.append(path) or {
            "has_activity": True, "commits_ahead": 1,
            "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)

    conn = sl._get_db()
    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 0
    conn.close()
    assert inspected == [str(wt)]


def test_reconcile_terminal_jobs_json_defers_on_unknown_gh_write_verification(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-bridge-ghwrite-defer"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect, "
        "gh_write_verification_attempts) VALUES "
        "(?, 'codex', 'review pr', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', 1, 'pr:123', 'codex', 'review_posted', 0)",
        (job_id,),
    )
    conn.commit()
    conn.close()
    sl._save_jobs([{
        "id": job_id, "agent": "codex", "status": "completed", "task": "review pr",
        "started_at": "2026-10-04T09:00:00", "ended_at": "2026-10-04T09:05:00",
        "exit_code": 0, "requires_gh_write": True, "gh_write_target": "pr:123",
        "gh_write_author": "codex", "gh_write_expect": "review_posted",
    }])
    monkeypatch.setattr(
        jobs_mod, "_verify_daemon_terminal_status",
        lambda *a, **k: (a[4], "unknown"),
    )

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    row = conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone()
    conn.close()

    assert repaired == 0
    assert row == ("running",)


def test_reconcile_terminal_jobs_json_settles_once_gh_write_verification_resolves(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-bridge-ghwrite-resolved"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect, "
        "gh_write_verification_attempts) VALUES "
        "(?, 'codex', 'review pr', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', 1, 'pr:123', 'codex', 'review_posted', 3)",
        (job_id,),
    )
    conn.commit()
    conn.close()
    sl._save_jobs([{
        "id": job_id, "agent": "codex", "status": "completed", "task": "review pr",
        "started_at": "2026-10-04T09:00:00", "ended_at": "2026-10-04T09:05:00",
        "exit_code": 0, "requires_gh_write": True, "gh_write_target": "pr:123",
        "gh_write_author": "codex", "gh_write_expect": "review_posted",
    }])
    monkeypatch.setattr(
        jobs_mod, "_verify_daemon_terminal_status",
        lambda *a, **k: (a[4], "true"),
    )

    conn = sl._get_db()
    repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    row = conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone()
    conn.close()

    assert repaired == 1
    assert row == ("done",)


def test_reconcile_terminal_jobs_json_recovers_from_inconclusive_check_once_push_confirmed(project_dir, monkeypatch):
    """The bridge must not lock in unpushed_branch during a transient GitHub gap."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    job_id = "job-bridge-recovers"
    wt = project_dir / "worktrees" / job_id
    log = wt / ".synlynk" / "logs" / f"{job_id}.log"
    log.parent.mkdir(parents=True)
    log.write_text("agent did work\n")

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
        "started_at, log_path, worktree_path, worktree_branch) VALUES "
        "(?, 'codex', 'implement thing', 'running', 999999, "
        "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, ?)",
        (job_id, str(log), str(wt), f"fix/{job_id}"),
    )
    conn.commit()
    conn.close()
    sl._save_jobs([{
        "id": job_id, "agent": "codex", "status": "completed", "task": "implement thing",
        "started_at": "2026-10-04T09:00:00", "ended_at": "2026-10-04T09:05:00",
        "exit_code": 0, "requires_gh_write": False,
    }])
    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: {
            "has_activity": True, "commits_ahead": 1,
            "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)

    conn = sl._get_db()
    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 0
    assert conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone() == ("running",)
    conn.close()

    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: True)
    conn = sl._get_db()
    assert jobs_mod._reconcile_terminal_jobs_json(conn) == 1
    assert conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (job_id,)).fetchone() == ("done",)
    conn.close()


def test_reconcile_terminal_jobs_json_matches_reconcile_daemon_jobs_defer_decision(project_dir, monkeypatch):
    """Bridge and daemon poll-loop call sites must agree on inconclusive state."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    def make_job(job_id):
        wt = project_dir / "worktrees" / job_id
        log = wt / ".synlynk" / "logs" / f"{job_id}.log"
        log.parent.mkdir(parents=True)
        log.write_text("agent did work\n")
        conn = sl._get_db()
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, status, pid, enqueued_at, "
            "started_at, log_path, worktree_path, worktree_branch) VALUES "
            "(?, 'codex', 'implement thing', 'running', 999999, "
            "'2026-10-04T09:00:00', '2026-10-04T09:00:00', ?, ?, ?)",
            (job_id, str(log), str(wt), f"fix/{job_id}"),
        )
        conn.commit()
        conn.close()

    monkeypatch.setattr(
        jobs_mod, "_worktree_git_state_inspector",
        lambda: lambda path, branch=None, started_at=None: {
            "has_activity": True, "commits_ahead": 1,
            "base_commit": "base-sha", "dirty": False,
        },
    )
    monkeypatch.setattr(jobs_mod, "local_commits_pushed", lambda *a, **k: False)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: None)
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_existing_terminal_summary_truth", lambda job_id: ("done", 0))

    bridge_job_id = "job-parity-bridge"
    make_job(bridge_job_id)
    sl._save_jobs([{
        "id": bridge_job_id, "agent": "codex", "status": "completed",
        "task": "implement thing", "started_at": "2026-10-04T09:00:00",
        "ended_at": "2026-10-04T09:05:00", "exit_code": 0,
    }])
    conn = sl._get_db()
    bridge_repaired = jobs_mod._reconcile_terminal_jobs_json(conn)
    bridge_row = conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (bridge_job_id,)).fetchone()
    conn.close()

    daemon_job_id = "job-parity-daemon"
    conn = sl._get_db()
    conn.execute("DELETE FROM daemon_jobs WHERE job_id=?", (bridge_job_id,))
    conn.commit()
    conn.close()
    make_job(daemon_job_id)
    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    daemon_row = conn.execute("SELECT status FROM daemon_jobs WHERE job_id=?", (daemon_job_id,)).fetchone()
    conn.close()

    assert bridge_repaired == 0
    assert bridge_row == ("running",)
    assert daemon_row == bridge_row


def test_apply_gh_write_verification_parses_naive_started_at_as_local(project_dir, monkeypatch):
    """gh:#2163: daemon_jobs.started_at is local wall time. Labeling it UTC on
    an IST host pushes `since` 5.5h forward and hides a review that just landed."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod
    from synlynk.gh_verify import _parse_iso8601

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at) "
        "VALUES ('job-ghw-local-since', 'codex', 'review pr 2160', 'running', '2026-10-10T09:30:00')"
    )
    conn.commit()
    captured = {}

    def fake_verified(target, expect, since=None, expect_author=None, evidence=None, **kwargs):
        captured["since"] = since
        return True

    monkeypatch.setattr(jobs_mod, "gh_write_verified", fake_verified)
    jobs_mod._apply_gh_write_verification(
        conn, "job-ghw-local-since", True, "pr:2160", "done",
        since="2026-10-10T09:30:00", expect="review_posted",
    )
    conn.close()
    assert captured["since"] == _parse_iso8601("2026-10-10T09:30:00", naive_as="local").isoformat()


def test_apply_gh_write_verification_persists_evidence(project_dir, monkeypatch):
    import json
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at) "
        "VALUES ('job-ghw-evidence', 'codex', 'review pr 1038', 'running', '2026-08-18T10:00:00')"
    )
    conn.commit()

    def fake_verified(target, expect, since=None, expect_author=None, evidence=None, **kwargs):
        evidence.update({"target": target, "reviews": [{"submittedAt": "2026-08-18T11:00:00Z"}], "matched": False})
        return False

    monkeypatch.setattr(jobs_mod, "gh_write_verified", fake_verified)
    jobs_mod._apply_gh_write_verification(
        conn, "job-ghw-evidence", True, "pr:1038", "done",
        since="2026-08-18T10:00:00", expect="review_posted",
    )
    row = conn.execute(
        "SELECT gh_write_verified, gh_write_evidence FROM daemon_jobs WHERE job_id=?",
        ("job-ghw-evidence",),
    ).fetchone()
    conn.close()
    assert row[0] == "false"
    assert json.loads(row[1])["matched"] is False
    assert json.loads(row[1])["reviews"][0]["submittedAt"] == "2026-08-18T11:00:00Z"


def test_reconcile_daemon_jobs_leaves_status_unchanged_when_gh_write_verified_true(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, gh_write_target) "
        "VALUES ('job-ghw2', 'grok', 'story-1', 'close issue 701', 'running', 999999, "
        "'2026-08-15T00:00:00', '2026-08-15T00:00:00', NULL, 1, 'issue:701')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda target, expect, **kw: True)
    jobs_mod._reconcile_daemon_jobs()
    conn = sl._get_db()
    row = conn.execute("SELECT status, gh_write_verified FROM daemon_jobs WHERE job_id='job-ghw2'").fetchone()
    conn.close()
    assert row[0] != "succeeded_gh_write_failed"
    assert row[1] == "true"


def test_reconcile_daemon_jobs_gh_write_verified_null_when_not_requires_gh_write(project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, gh_write_target) "
        "VALUES ('job-ghw3', 'codex', 'story-1', 'refactor thing', 'running', 999999, "
        "'2026-08-15T00:00:00', '2026-08-15T00:00:00', NULL, 0, NULL)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    jobs_mod._reconcile_daemon_jobs()
    conn = sl._get_db()
    row = conn.execute("SELECT gh_write_verified FROM daemon_jobs WHERE job_id='job-ghw3'").fetchone()
    conn.close()
    assert row[0] is None


def test_stage0_explore_bonus_bumps_thin_existing_candidate(tmp_path, monkeypatch):
    from synlynk import db, jobs

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    # gpt-5 is calibrated (has a result row); gpt-5.5 is thin (zero results) but
    # already appears in candidates (e.g. seeded once via the legacy baseline).
    conn.execute(
        "INSERT INTO harness_models (harness_name, model_id, first_seen_at, last_seen_at, status, discovery_source) "
        "VALUES ('codex', 'gpt-5', '2026-08-01', '2026-08-01', 'active', 'curated'), "
        "('codex', 'gpt-5.5', '2026-08-18', '2026-08-18', 'active', 'self_report')"
    )
    conn.execute(
        "INSERT INTO capability_calibration_tasks (task_id, role, skill, difficulty, prompt_template, created_at) "
        "VALUES ('t1', 'dev', 'general', 'basic', 'x', '2026-08-01')"
    )
    conn.execute(
        "INSERT INTO capability_calibration_results "
        "(result_id, harness_name, model_id, task_id, score, cost_usd, verified_by, run_at) "
        "VALUES ('r1', 'codex', 'gpt-5', 't1', 0.9, 0.01, 'grok', '2026-08-01')"
    )
    conn.commit()

    candidates = [("codex", 0.7, "gpt-5"), ("codex", 0.68, "gpt-5.5")]
    result = jobs._apply_stage0_explore_bonus(conn, candidates, discipline="backend", phase="build")

    scores = {model: score for _agent, score, model in result}
    assert scores["gpt-5"] == 0.7  # calibrated — unchanged
    assert scores["gpt-5.5"] == 0.68 + jobs._STAGE0_EXPLORE_BONUS  # thin — bumped
    assert result[0][2] == "gpt-5.5"  # bumped score (0.73) now sorts first over gpt-5 (0.7)


def test_stage0_explore_bonus_injects_cold_start_model_absent_from_candidates(tmp_path, monkeypatch):
    from synlynk import db, jobs

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    # gpt-5.5 was just discovered by probe (harness_models row exists) but has
    # never been calibrated or organically scored — no capability_scores row,
    # so it is NOT in the `candidates` list the caller passes in. This is the
    # real cold-start case: Stage 0 must inject it, not just re-score it.
    conn.execute(
        "INSERT INTO harness_models (harness_name, model_id, first_seen_at, last_seen_at, status, discovery_source) "
        "VALUES ('codex', 'gpt-5', '2026-08-01', '2026-08-01', 'active', 'curated'), "
        "('codex', 'gpt-5.5', '2026-08-18', '2026-08-18', 'active', 'self_report')"
    )
    conn.commit()

    candidates = [("codex", 0.7, "gpt-5")]  # gpt-5.5 absent — the bug case
    result = jobs._apply_stage0_explore_bonus(conn, candidates, discipline="backend", phase="build")

    models = {model for _agent, _score, model in result}
    assert "gpt-5.5" in models, "cold-start model must be injected as a candidate, not silently dropped"
    scores = {model: score for _agent, score, model in result}
    assert scores["gpt-5.5"] == jobs._STAGE0_BASELINE_SCORE + jobs._STAGE0_EXPLORE_BONUS
    assert scores["gpt-5.5"] < scores["gpt-5"], "injected baseline+bonus must stay below an already-calibrated model's real score"


def test_stage0_explore_bonus_excludes_nonmatching_discipline_model(tmp_path, monkeypatch):
    from synlynk import db, jobs

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    conn.execute(
        "INSERT INTO harness_models (harness_name, model_id, first_seen_at, last_seen_at, status, discovery_source) "
        "VALUES ('codex', 'gpt-frontend', '2026-08-18', '2026-08-18', 'active', 'self_report')"
    )
    conn.execute(
        "INSERT INTO capability_calibration_tasks "
        "(task_id, role, skill, difficulty, prompt_template, created_at) "
        "VALUES ('frontend-task', 'dev', 'frontend', 'basic', 'x', '2026-08-18')"
    )
    conn.execute(
        "INSERT INTO capability_calibration_results "
        "(result_id, harness_name, model_id, task_id, score, cost_usd, verified_by, run_at) "
        "VALUES ('frontend-result', 'codex', 'gpt-frontend', 'frontend-task', 0.8, 0.01, 'grok', '2026-08-18')"
    )
    conn.commit()

    result = jobs._apply_stage0_explore_bonus(
        conn, [], discipline="backend", phase="build"
    )

    assert "gpt-frontend" not in {model for _agent, _score, model in result}


def test_reconcile_daemon_jobs_isolates_exceptions(project_dir, monkeypatch, capsys):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: None)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, started_at) "
        "VALUES ('job-fail1', 'codex', 's1', 'task1', 'running', 11111, '2026-09-08T00:00:00', '2026-09-08T00:00:00')"
    )
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, started_at) "
        "VALUES ('job-succ2', 'codex', 's2', 'task2', 'running', 22222, '2026-09-08T00:00:00', '2026-09-08T00:00:00')"
    )
    conn.commit()
    conn.close()

    real_gtv = jobs_mod._gtv_status_for_daemon_exit

    def failing_gtv(exit_code, git_state):
        # Inspect caller frame or simulate error on first job
        frame = __import__("inspect").currentframe()
        outer = frame.f_back
        job_id = outer.f_locals.get("job_id")
        if job_id == "job-fail1":
            raise RuntimeError("Injected exception reconciling job-fail1")
        return real_gtv(exit_code, git_state)

    monkeypatch.setattr(jobs_mod, "_gtv_status_for_daemon_exit", failing_gtv)

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    st1 = conn.execute("SELECT status FROM daemon_jobs WHERE job_id='job-fail1'").fetchone()[0]
    st2 = conn.execute("SELECT status FROM daemon_jobs WHERE job_id='job-succ2'").fetchone()[0]
    conn.close()

    # job-fail1 remains running because its reconciliation threw
    assert st1 == "running"
    # job-succ2 MUST have been reconciled and transitioned to terminal status
    assert st2 != "running"
    err = capsys.readouterr().err
    assert "exception reconciling job job-fail1" in err


def test_design_job_with_worktree_not_classified_as_zombie(tmp_path, project_dir, monkeypatch):
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-design1"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True)
    log_file = log_dir / "job-design1.log"
    log_file.write_text("design completed successfully")
    exit_file = log_dir / "job-design1.log.exit"
    exit_file.write_text("0\n")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-design1', 'agy', 's-design', 'brainstorm spec', 'running', 44444, '2026-09-08T00:00:00', '2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt))
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute("SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-design1'").fetchone()
    conn.close()

    assert row[0] == "done", f"Expected status 'done', got {row[0]!r}"
    assert row[1] == 0, f"Expected exit code 0, got {row[1]!r}"


def test_reap_zombie_worktree_preserves_log(tmp_path, project_dir, monkeypatch):
    import synlynk.jobs as jobs_mod
    from synlynk.daemon import _daemon_state_path

    wt = tmp_path / "worktrees" / "job-reap1"
    log_dir = wt / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    log_file = log_dir / "job-reap1.log"
    log_file.write_text("worker output before reap")
    exit_file = log_dir / "job-reap1.log.exit"
    exit_file.write_text("137\n")

    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))

    reaped = jobs_mod._reap_zombie_worktree("job-reap1", str(log_file))
    assert reaped is True

    # Worktree was deleted
    assert not wt.exists()

    # Log was preserved in central logs directory
    central_log = os.path.join(_daemon_state_path("logs"), "job-reap1.log")
    central_exit = os.path.join(_daemon_state_path("logs"), "job-reap1.log.exit")
    assert os.path.exists(central_log)
    assert open(central_log).read() == "worker output before reap"
    assert os.path.exists(central_exit)
    assert open(central_exit).read().strip() == "137"


def test_failed_design_job_with_worktree_not_classified_as_zombie(
    tmp_path, project_dir, monkeypatch
):
    """Non-zero exit + leaked worktree must be failed, not killed_zombie.

    Intermediate gap: the #1498 suite covered exit 0 design jobs, but a
    worker that crashed with exit 1 while still holding a worktree/.git was
    untested — the original bug classified any dead PID with a worktree as
    killed_zombie/-9 before reading the exit marker.
    """
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-design-fail"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True)
    log_file = log_dir / "job-design-fail.log"
    log_file.write_text("design agent crashed after tool use")
    exit_file = log_dir / "job-design-fail.log.exit"
    exit_file.write_text("1\n")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-design-fail', 'agy', 's-design', 'brainstorm spec', 'running', 55555, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt)),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-design-fail'"
    ).fetchone()
    conn.close()

    assert row[0] == "failed", f"Expected status 'failed', got {row[0]!r}"
    assert row[1] == 1, f"Expected exit code 1, got {row[1]!r}"
    assert wt.exists(), "failed jobs with an exit marker must not be reaped as zombies"


def test_malformed_exit_marker_preserves_worktree_and_fails_closed(
    tmp_path, project_dir, monkeypatch
):
    """A corrupt wrapper marker must not turn a live workspace into a zombie reap."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-corrupt-exit"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    (wt / "notes.md").write_text("partial work to inspect")
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "job-corrupt-exit.log"
    log_file.write_text("wrapper exited before writing a valid status")
    (log_dir / "job-corrupt-exit.log.exit").write_text("not-an-integer\n")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(
        jobs_mod,
        "_inspect_worktree_git_state",
        lambda *a, **kw: {"has_activity": False, "remote_has_activity": False},
    )

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-corrupt-exit', 'agy', 's-corrupt', 'inspect partial work', 'running', 77777, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt)),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-corrupt-exit'"
    ).fetchone()
    conn.close()

    assert row == ("timed_out", -9)
    assert wt.exists(), "a malformed exit marker must prevent destructive zombie cleanup"
    assert (wt / "notes.md").read_text() == "partial work to inspect"


def test_malformed_exit_marker_with_git_activity_is_failed_unverified(
    tmp_path, project_dir, monkeypatch
):
    """Malformed exit evidence plus real work must remain inspectable."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-corrupt-exit-work"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    (wt / "partial.py").write_text("print('partial work')\n")
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "job-corrupt-exit-work.log"
    log_file.write_text("worker stopped after making partial changes")
    (log_dir / "job-corrupt-exit-work.log.exit").write_text("not-an-integer\n")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(
        sl,
        "_inspect_worktree_git_state",
        lambda *a, **kw: {
            "has_activity": True,
            "remote_has_activity": False,
            "changed_files": ["partial.py"],
            "commits_ahead": 0,
            "dirty": True,
        },
    )

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, "
        "enqueued_at, started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-corrupt-exit-work', 'agy', 's-corrupt-work', "
        "'inspect partial work', 'running', 88888, '2026-09-08T00:00:00', "
        "'2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt)),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs "
        "WHERE job_id='job-corrupt-exit-work'"
    ).fetchone()
    conn.close()

    assert row == ("failed_unverified", None)
    assert wt.exists(), "partial work must not be deleted when exit evidence is corrupt"
    assert (wt / "partial.py").read_text() == "print('partial work')\n"


def test_zombie_reap_skips_worktree_when_terminal_cas_loses(
    tmp_path, project_dir, monkeypatch
):
    """Stale zombie pass must not delete a worktree after losing terminal CAS.

    Intermediate gap: only_running persist was covered for the normal exit
    path, but the zombie branch historically reaped before claiming the row.
    A concurrent settler that already marked the job done would keep its
    status while still losing the workspace.
    """
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-cas-zombie"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    (wt / "artifact.md").write_text("settler output")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(jobs_mod, "_job_has_real_work_landed", lambda git_state: False)

    real_gtv = jobs_mod._gtv_status_for_daemon_exit

    def settle_then_gtv(exit_code, git_state):
        conn = sl._get_db()
        conn.execute(
            "UPDATE daemon_jobs SET status='done', exit_code=0, "
            "completed_at='2026-09-08T00:01:00' WHERE job_id='job-cas-zombie'"
        )
        conn.commit()
        conn.close()
        return real_gtv(exit_code, git_state)

    monkeypatch.setattr(jobs_mod, "_gtv_status_for_daemon_exit", settle_then_gtv)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-cas-zombie', 'codex', 's-cas', 'implement', 'running', 66666, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', NULL, 0, ?)",
        (str(wt),),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-cas-zombie'"
    ).fetchone()
    conn.close()

    assert row == ("done", 0)
    assert wt.exists(), "losing the zombie CAS race must not delete the worktree"
    assert (wt / "artifact.md").read_text() == "settler output"


def test_zombie_terminal_claim_is_released_after_evaluation_error(
    tmp_path, project_dir, monkeypatch
):
    """A transient evaluator error must not strand a running job claim."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-claim-retry"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True)
    log_file = log_dir / "job-claim-retry.log"
    log_file.write_text("")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(jobs_mod, "_job_has_real_work_landed", lambda git_state: False)
    real_gtv = jobs_mod._gtv_status_for_daemon_exit
    calls = {"count": 0}

    def fail_once(exit_code, git_state):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("temporary status probe failure")
        return real_gtv(exit_code, git_state)

    monkeypatch.setattr(jobs_mod, "_gtv_status_for_daemon_exit", fail_once)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-claim-retry', 'codex', 's-claim', 'implement', 'running', 88888, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt)),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, terminal_claim_token FROM daemon_jobs WHERE job_id='job-claim-retry'"
    ).fetchone() == ("running", None)
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-claim-retry'"
    ).fetchone() == ("killed_zombie", -9)
    conn.close()


def test_zombie_terminal_claim_is_released_after_git_state_reread_error(
    tmp_path, project_dir, monkeypatch
):
    """A failed post-claim Git read must leave the zombie eligible for retry."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-git-read-retry"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    log_file = tmp_path / "logs" / "job-git-read-retry.log"
    log_file.parent.mkdir()
    log_file.write_text("")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(jobs_mod, "_job_has_real_work_landed", lambda git_state: False)
    calls = {"count": 0}

    def inspect_git_state(*args):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("temporary git inspection failure")
        return {"changed_files": []}

    # Patch the jobs module directly so both the initial scan and the
    # post-claim reread use the same deterministic inspector, regardless of
    # package-facade stubs installed by other tests.
    monkeypatch.setattr(jobs_mod, "_inspect_worktree_git_state", inspect_git_state)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-git-read-retry', 'codex', 's-git-read', 'implement', 'running', "
        "88889, '2026-09-08T00:00:00', '2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt)),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, terminal_claim_token FROM daemon_jobs WHERE job_id='job-git-read-retry'"
    ).fetchone() == ("running", None)
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-git-read-retry'"
    ).fetchone() == ("killed_zombie", -9)
    conn.close()


def test_zombie_claim_rechecks_late_exit_marker_before_cleanup(
    tmp_path, project_dir, monkeypatch
):
    """Evidence written after the initial scan must defeat zombie cleanup."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-late-exit"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    log_file = tmp_path / "logs" / "job-late-exit.log"
    log_file.parent.mkdir()
    log_file.write_text("")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(jobs_mod, "_job_has_real_work_landed", lambda git_state: False)
    real_claim = jobs_mod._claim_daemon_job_terminal

    def claim_then_worker_finishes(conn, job_id):
        token = real_claim(conn, job_id)
        if token:
            (tmp_path / "logs" / "job-late-exit.log.exit").write_text("0")
        return token

    monkeypatch.setattr(jobs_mod, "_claim_daemon_job_terminal", claim_then_worker_finishes)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, log_path, requires_gh_write, worktree_path) VALUES "
        "('job-late-exit', 'codex', 's-late', 'implement', 'running', 99991, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', ?, 0, ?)",
        (str(log_file), str(wt)),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    assert conn.execute(
        "SELECT status, terminal_claim_token FROM daemon_jobs WHERE job_id='job-late-exit'"
    ).fetchone() == ("running", None)
    conn.close()
    assert wt.exists()


def test_null_pid_zombie_is_reaped_with_leaked_worktree(tmp_path, project_dir):
    """A running row with no PID and no completion evidence is a true zombie."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-null-pid"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()

    sl._get_db().execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, "
        "enqueued_at, started_at, log_path, requires_gh_write, worktree_path) "
        "VALUES ('job-null-pid', 'agy', 's-null', 'start worker', 'running', NULL, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', NULL, 0, ?)",
        (str(wt),),
    )
    conn = sl._get_db()
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code FROM daemon_jobs WHERE job_id='job-null-pid'"
    ).fetchone()
    process_state = conn.execute(
        "SELECT process_state FROM daemon_jobs WHERE job_id='job-null-pid'"
    ).fetchone()[0]
    conn.close()

    assert row == ("killed_zombie", -9)
    assert wt.exists()
    assert process_state == "cleanup_unverified"


def test_verified_gh_write_zombie_is_completed_without_reaping_worktree(
    tmp_path, project_dir, monkeypatch
):
    """A verified GitHub side effect is success evidence for a dead worker."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    wt = tmp_path / "worktrees" / "job-gh-zombie"
    wt.mkdir(parents=True)
    (wt / ".git").mkdir()
    (wt / "review-notes.md").write_text("review submitted")

    monkeypatch.setattr(jobs_mod, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(jobs_mod, "_daemon_job_worktree_path", lambda *a, **kw: str(wt))
    monkeypatch.setattr(jobs_mod, "gh_write_verified", lambda target, expect, **kw: True)

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, worktree_path) "
        "VALUES ('job-gh-zombie', 'codex', 's-gh', 'review PR 1038', 'running', 88888, "
        "'2026-09-08T00:00:00', '2026-09-08T00:00:00', 1, 'pr:1038', ?)",
        (str(wt),),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code, gh_write_verified FROM daemon_jobs "
        "WHERE job_id='job-gh-zombie'"
    ).fetchone()
    conn.close()

    assert row == ("done", 0, "true")
    assert wt.exists(), "verified GitHub work must prevent zombie worktree reaping"
    assert (wt / "review-notes.md").read_text() == "review submitted"


def test_unpushed_commit_blocks_verified_gh_write_zombie_completion(
    tmp_path, project_dir, monkeypatch
):
    """A dead/null-PID job with stranded commits cannot settle as verified done."""
    import synlynk as sl
    import synlynk.jobs as jobs_mod

    # The default test fixture stubs this package-level hook for unrelated
    # dispatch tests; this regression must exercise the real Git inspector.
    monkeypatch.setattr(sl, "_inspect_worktree_git_state", jobs_mod._inspect_worktree_git_state)
    monkeypatch.setattr(jobs_mod, "github_branch_effect_verified", lambda *a, **k: False)

    wt = tmp_path / "worktrees" / "job-gh-zombie-unpushed"
    wt.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=wt, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@synlynk.dev"],
        cwd=wt,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Synlynk Test"],
        cwd=wt,
        check=True,
        capture_output=True,
    )
    (wt / "README.md").write_text("# base\n")
    subprocess.run(["git", "add", "README.md"], cwd=wt, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=wt, check=True, capture_output=True)
    subprocess.run(
        ["git", "switch", "-c", "dispatch/codex/job-gh-zombie-unpushed"],
        cwd=wt,
        check=True,
        capture_output=True,
    )
    (wt / "review-notes.md").write_text("review attempted locally\n")
    subprocess.run(["git", "add", "review-notes.md"], cwd=wt, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "stranded local review"],
        cwd=wt,
        check=True,
        capture_output=True,
    )

    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, story_id, task, status, pid, enqueued_at, "
        "started_at, requires_gh_write, gh_write_target, worktree_path, worktree_branch) "
        "VALUES ('job-gh-zombie-unpushed', 'codex', 's-gh-unpushed', 'review PR 1038', "
        "'running', NULL, '2026-09-08T00:00:00', '2026-09-08T00:00:00', 1, 'pr:1038', ?, ?)",
        (str(wt), "dispatch/codex/job-gh-zombie-unpushed"),
    )
    conn.commit()
    conn.close()

    jobs_mod._reconcile_daemon_jobs()

    conn = sl._get_db()
    row = conn.execute(
        "SELECT status, exit_code, gh_write_verified FROM daemon_jobs "
        "WHERE job_id='job-gh-zombie-unpushed'"
    ).fetchone()
    conn.close()

    assert row == ("unpushed_branch", 1, "false")
    assert wt.exists(), "stranded local commits must not be reaped"


def test_check_job_verification_contract():
    from synlynk.jobs import check_job_verification_contract
    # No contracts required
    assert check_job_verification_contract({"job_id": "test-1"}) is True

    # Contract requires reproduction test, but exit code failed
    job_failed = {
        "job_id": "test-2",
        "verification_contracts": ["mandatory_reproduction_test"],
        "exit_code": 1,
    }
    assert check_job_verification_contract(job_failed) is False

    # Contract requires reproduction test with valid test receipt
    job_receipt = {
        "job_id": "test-3",
        "verification_contracts": ["mandatory_reproduction_test"],
        "exit_code": 0,
        "test_receipt": True,
    }
    assert check_job_verification_contract(job_receipt) is True

    # Contract requires reproduction test but no receipt and no worktree
    job_no_receipt = {
        "job_id": "test-4",
        "verification_contracts": ["mandatory_reproduction_test"],
        "exit_code": 0,
        "test_receipt": False,
    }
    assert check_job_verification_contract(job_no_receipt) is False

