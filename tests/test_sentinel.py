import subprocess
import sys
from datetime import datetime, timezone
from unittest.mock import patch

from synlynk.sentinel import _extract_verified_by_ci


def test_sla_alert_identity_tracks_goal_and_stage(tmp_path):
    from synlynk.sentinel import _iter_sentinel_alerts, _write_sentinel_alert

    path = str(tmp_path / "sentinel.md")
    for goal, stage, hours in [
        ("goal-a", "review", 25), ("goal-a", "review", 26),
        ("goal-b", "review", 26), ("goal-a", "merge", 26),
    ]:
        _write_sentinel_alert(
            "WARN", "CYCLE_SLA_BREACHED",
            f"Goal {goal} breached {stage} SLA ({hours}.0h > 24.0h)", path,
        )
    alerts = _iter_sentinel_alerts(path, active_only=False)
    assert len(alerts) == 3
    assert [alert["occurrences"] for alert in alerts] == [2, 1, 1]
    assert "(26.0h > 24.0h)" in alerts[0]["message"]


def test_sentinel_write_compacts_at_configured_limit(tmp_path, monkeypatch):
    from synlynk.sentinel import _write_sentinel_alert

    monkeypatch.setattr("synlynk.load_config", lambda: {"sentinel": {"max_lines": 5}})
    path = tmp_path / "sentinel.md"
    path.write_text("# Sentinel Alerts\n" + "malformed row\n" * 10)
    _write_sentinel_alert("WARN", "EXAMPLE", "new alert", str(path))
    assert "malformed row" not in path.read_text()
    assert "new alert" in path.read_text()


def test_sentinel_cap_keeps_updated_alert_and_other_codes_match_full_message(tmp_path, monkeypatch):
    from synlynk.sentinel import _format_sentinel_alert, _iter_sentinel_alerts, _write_sentinel_alert

    monkeypatch.setattr("synlynk.load_config", lambda: {"sentinel": {"max_lines": 4}})
    path = tmp_path / "sentinel.md"
    now = datetime.now(timezone.utc)
    path.write_text("# Sentinel Alerts\n" + "".join(
        _format_sentinel_alert("WARN", "EXAMPLE", f"count={count}", 1, now, now)
        for count in range(3)
    ))
    _write_sentinel_alert("WARN", "EXAMPLE", "count=0", str(path))
    assert len(path.read_text().splitlines()) == 4
    alerts = _iter_sentinel_alerts(str(path), active_only=False)
    assert [(alert["message"], alert["occurrences"]) for alert in alerts] == [
        ("count=2", 1), ("count=0", 2),
    ]


def test_sentinel_write_compacts_large_sla_fixture(tmp_path, monkeypatch):
    from synlynk.sentinel import (
        _format_sentinel_alert,
        _iter_sentinel_alerts,
        _write_sentinel_alert,
    )

    path = tmp_path / "sentinel.md"
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr("synlynk.sentinel.datetime", FixedDateTime)
    monkeypatch.setattr("synlynk.load_config", lambda: {"sentinel": {"max_lines": 5}})
    code = "CYCLE_SLA_BREACHED"
    path.write_text("# Sentinel Alerts\n" + "".join(
        _format_sentinel_alert(
            "WARN", code, f"Goal goal-a breached review SLA ({hours}.0h > 24.0h)",
            1, now, now,
        )
        for hours in range(25, 20025)
    ))
    result = _write_sentinel_alert(
        "WARN", code, "Goal goal-a breached review SLA (20025.0h > 24.0h)", str(path),
    )
    assert result["occurrences"] == 20001
    alerts = _iter_sentinel_alerts(str(path), active_only=False)
    assert len(alerts) == 1
    assert alerts[0]["occurrences"] == 20001


def _run_result(stdout="", stderr="", returncode=0):
    return type("Result", (), {"returncode": returncode, "stdout": stdout, "stderr": stderr})()


def _pr_checks_output(rows):
    """Build tab-separated `gh pr checks` stdout from (name, status) pairs."""
    lines = []
    for name, status in rows:
        lines.append("\t".join([name, status, "1m0s", "https://example.com/check"]))
    return "\n".join(lines) + "\n"


def _patch_gh(pr_checks_stdout, pr_checks_returncode=1, run_list_stdout=""):
    def _fake_run(cmd, **_kwargs):
        if len(cmd) >= 3 and cmd[:3] == ["gh", "pr", "checks"]:
            return _run_result(stdout=pr_checks_stdout, returncode=pr_checks_returncode)
        if len(cmd) >= 3 and cmd[:3] == ["gh", "run", "list"]:
            return _run_result(stdout=run_list_stdout, returncode=0)
        return _run_result(returncode=1)

    return patch("synlynk.sentinel.subprocess.run", side_effect=_fake_run)


def test_extract_verified_by_ci_ignores_pending_qa_gate_when_tests_pass():
    stdout = _pr_checks_output([
        ("test (3.8)", "pass"),
        ("test (3.10)", "pass"),
        ("test (3.12)", "pass"),
        ("qa-gate", "pending"),
    ])
    with _patch_gh(stdout, pr_checks_returncode=1):
        assert _extract_verified_by_ci(worktree_branch="feat/qa-gate-ci-workflow") is True


def test_extract_verified_by_ci_false_when_a_test_job_fails():
    stdout = _pr_checks_output([
        ("test (3.8)", "pass"),
        ("test (3.10)", "fail"),
        ("test (3.12)", "pass"),
        ("qa-gate", "pending"),
    ])
    with _patch_gh(stdout, pr_checks_returncode=1):
        assert _extract_verified_by_ci(worktree_branch="feat/qa-gate-ci-workflow") is False


def test_extract_verified_by_ci_none_when_a_test_job_is_pending():
    stdout = _pr_checks_output([
        ("test (3.8)", "pass"),
        ("test (3.10)", "pending"),
        ("test (3.12)", "pass"),
    ])
    with _patch_gh(stdout, pr_checks_returncode=1):
        assert _extract_verified_by_ci(worktree_branch="feat/qa-gate-ci-workflow") is None


def test_extract_verified_by_ci_uses_pr_number_not_job_branch():
    """#1432: gh pr checks <number> works from a dispatch/ job branch."""
    stdout = _pr_checks_output([
        ("test (3.8)", "pass"),
        ("test (3.10)", "pass"),
        ("test (3.12)", "pass"),
    ])
    seen = []

    def _fake_run(cmd, **_kwargs):
        seen.append(cmd)
        if len(cmd) >= 4 and cmd[:3] == ["gh", "pr", "checks"] and cmd[3] == "1430":
            return _run_result(stdout=stdout, returncode=0)
        return _run_result(returncode=1)

    with patch("synlynk.sentinel.subprocess.run", side_effect=_fake_run):
        assert _extract_verified_by_ci(
            worktree_branch="dispatch/codex/job-2614fd19",
            pr_number=1430,
        ) is True
    assert any(cmd[:4] == ["gh", "pr", "checks", "1430"] for cmd in seen)


def test_extract_verified_by_ci_falls_through_when_no_test_lines():
    stdout = _pr_checks_output([
        ("qa-gate", "pending"),
        ("lint", "pass"),
    ])
    with _patch_gh(stdout, pr_checks_returncode=1, run_list_stdout=""):
        assert _extract_verified_by_ci(worktree_branch="feat/qa-gate-ci-workflow") is None


def test_check_token_bloat_triggers_on_zero_files_with_high_tokens(tmp_path):
    from synlynk.sentinel import check_token_bloat

    sentinel_file = tmp_path / "sentinel.md"
    alerts = check_token_bloat(
        in_tokens=7_600_000,
        out_tokens=50_000,
        cost_usd=5.26,
        files_touched=0,
        job_id="job-cf837848",
        agent="codex",
        sentinel_path=str(sentinel_file),
    )

    assert len(alerts) == 2
    codes = {a["code"]: a for a in alerts}
    assert "TOKEN_BLOAT" in codes
    assert codes["TOKEN_BLOAT"]["severity"] == "CRITICAL"
    assert "7,650,000 tokens" in codes["TOKEN_BLOAT"]["message"]
    assert "0 files touched" in codes["TOKEN_BLOAT"]["message"]

    assert "COST_INFLATION" in codes
    assert codes["COST_INFLATION"]["severity"] == "CRITICAL"
    assert codes["COST_INFLATION"]["actionable"] is True
    assert "$5.26" in codes["COST_INFLATION"]["message"]

    content = sentinel_file.read_text()
    assert "TOKEN_BLOAT" in content
    assert "COST_INFLATION" in content
    assert "job-cf837848" in content


def test_codex_cache_subset_does_not_trip_token_bloat(tmp_path):
    """job-54fa8a6a reported 1.6M input tokens, 1.56M of them cache reads.

    The uncached remainder is under the zero-file threshold, so this is not
    TOKEN_BLOAT. Callers that do not pass cache_read_tokens still alert.
    """
    from synlynk.sentinel import check_token_bloat

    alerts = check_token_bloat(
        in_tokens=1_631_802,
        out_tokens=9_154,
        cost_usd=0.35,
        files_touched=0,
        job_id="job-54fa8a6a",
        agent="codex",
        cache_read_tokens=1_560_832,
        sentinel_path=str(tmp_path / "sentinel.md"),
    )
    assert alerts == []


def test_issue_1531_cached_input_inflation_is_actionable(tmp_path):
    """The observed multi-million-token shape must raise a critical signal."""
    from synlynk.sentinel import check_token_bloat

    alerts = check_token_bloat(
        in_tokens=4_375_124,
        out_tokens=14_459,
        cost_usd=13.42,
        files_touched=1,
        job_id="job-a4196776",
        agent="codex",
        sentinel_path=str(tmp_path / "sentinel.md"),
    )

    codes = {alert["code"]: alert for alert in alerts}
    assert codes["TOKEN_BLOAT"]["severity"] == "CRITICAL"
    assert "4,389,583 tokens" in codes["TOKEN_BLOAT"]["message"]
    assert codes["COST_INFLATION"]["severity"] == "CRITICAL"


def test_active_job_circuit_breaker_terminates_zero_file_job(tmp_path, monkeypatch):
    from synlynk.sentinel import enforce_job_circuit_breaker
    from synlynk.process_lifecycle import TerminationResult

    class Process:
        pid = 321
        terminated = False

        def terminate(self):
            self.terminated = True

    process = Process()
    job = {"id": "job-runaway", "in_tokens": 500_000, "out_tokens": 1, "files_touched": 0}
    monkeypatch.setattr("synlynk.sentinel.process_identity_check", lambda pid, expected: "safe to kill")
    monkeypatch.setattr(
        "synlynk.sentinel.capture_termination_domain",
        lambda proc: {"version": 1, "kind": "host_process_group"},
    )
    monkeypatch.setattr(
        "synlynk.sentinel.terminate_job_domain",
        lambda domain: (
            process.terminate()
            or TerminationResult(
                "stopped_verified", True, "host_process_group", "graceful_stop_verified"
            )
        ),
    )
    assert enforce_job_circuit_breaker(job, process, sentinel_path=str(tmp_path / "sentinel.md"))
    assert process.terminated
    assert job["status"] == "stalled_aborted"


def test_process_identity_check_rejects_recycled_pid_and_accepts_matching_process():
    from synlynk.sentinel import capture_process_identity, process_identity_check

    short_lived = subprocess.Popen([sys.executable, "-c", "pass"])
    pid = short_lived.pid
    expected = capture_process_identity(pid)
    if expected is None:
        short_lived.wait(timeout=5)
        import pytest
        pytest.skip("the host does not expose process identity metadata")
    short_lived.wait(timeout=5)
    assert process_identity_check(pid, expected) == "do not kill"

    live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        live_identity = capture_process_identity(live.pid)
        assert live_identity
        assert process_identity_check(live.pid, live_identity) == "safe to kill"
        mismatched = dict(live_identity)
        mismatched["start_time"] = "a different process start time"
        assert process_identity_check(live.pid, mismatched) == "do not kill"
    finally:
        live.terminate()
        live.wait(timeout=5)


def test_circuit_breaker_skips_kill_when_pid_identity_fails(tmp_path, monkeypatch):
    from synlynk.sentinel import enforce_job_circuit_breaker

    job = {
        "id": "job-recycled-pid",
        "pid": 321,
        "pid_identity": {"start_time": "original process"},
        "in_tokens": 500_000,
        "files_touched": 0,
    }
    monkeypatch.setattr("synlynk.sentinel.process_identity_check", lambda pid, expected: "do not kill")
    with patch("synlynk.sentinel.os.kill") as kill:
        assert enforce_job_circuit_breaker(job, sentinel_path=str(tmp_path / "sentinel.md"))
    kill.assert_not_called()
    assert "PID recycled, skipped kill" in job["circuit_breaker_reason"]


def test_sentinel_retains_actionable_alert_when_cleanup_unverified(tmp_path, monkeypatch):
    import synlynk.sentinel as sentinel
    from synlynk.process_lifecycle import TerminationResult

    sentinel_path = tmp_path / "sentinel.md"
    monkeypatch.setattr(
        sentinel,
        "terminate_job_domain",
        lambda domain, **kwargs: TerminationResult(
            "cleanup_unverified", True, "host_process_group", "inspection_error"
        ),
    )
    job = {
        "id": "job-orphan", "in_tokens": 500_000, "out_tokens": 1,
        "files_touched": 0,
        "termination_domain": {"version": 1, "kind": "host_process_group"},
    }

    assert sentinel.enforce_job_circuit_breaker(
        job, sentinel_path=str(sentinel_path)
    )
    assert job["process_state"] == "cleanup_unverified"
    alerts = sentinel._read_active_sentinel_alerts(str(sentinel_path))
    assert any(alert["code"] == "CLEANUP_UNVERIFIED" for alert in alerts)


def test_check_token_bloat_triggers_on_high_token_per_file_ratio(tmp_path):
    from synlynk.sentinel import check_token_bloat

    sentinel_file = tmp_path / "sentinel.md"
    alerts = check_token_bloat(
        in_tokens=2_100_000,
        out_tokens=10_000,
        cost_usd=2.50,
        files_touched=2,
        job_id="job-test",
        agent="agy",
        sentinel_path=str(sentinel_file),
    )

    assert len(alerts) == 1
    assert alerts[0]["code"] == "TOKEN_BLOAT"
    assert alerts[0]["severity"] == "CRITICAL"
    assert "1,055,000 tok/file" in alerts[0]["message"]

    content = sentinel_file.read_text()
    assert "TOKEN_BLOAT" in content
    assert "COST_INFLATION" not in content


def test_check_token_bloat_does_not_trigger_on_normal_usage(tmp_path):
    from synlynk.sentinel import check_token_bloat

    sentinel_file = tmp_path / "sentinel.md"
    alerts = check_token_bloat(
        in_tokens=50_000,
        out_tokens=2_000,
        cost_usd=0.20,
        files_touched=3,
        job_id="job-normal",
        agent="grok",
        sentinel_path=str(sentinel_file),
    )

    assert len(alerts) == 0
    assert not sentinel_file.exists()


def test_review_token_bloat_uses_volume_baseline_instead_of_zero_files(tmp_path):
    from synlynk.sentinel import check_token_bloat

    sentinel_file = tmp_path / "sentinel.md"
    assert check_token_bloat(
        in_tokens=499_999,
        out_tokens=0,
        files_touched=0,
        task_type="review",
        sentinel_path=str(sentinel_file),
    ) == []
    alerts = check_token_bloat(
        in_tokens=500_000,
        out_tokens=0,
        files_touched=0,
        task_type="review",
        job_id="job-review",
        sentinel_path=str(sentinel_file),
    )

    assert len(alerts) == 1
    assert alerts[0]["code"] == "TOKEN_BLOAT"
    assert "0 files touched" not in alerts[0]["message"]
    assert "review token baseline" in alerts[0]["message"]


def test_check_token_bloat_warn_cost_inflation(tmp_path):
    from synlynk.sentinel import check_token_bloat

    sentinel_file = tmp_path / "sentinel.md"
    alerts = check_token_bloat(
        in_tokens=100_000,
        out_tokens=5_000,
        cost_usd=3.50,
        files_touched=5,
        job_id="job-warn-cost",
        agent="claude",
        sentinel_path=str(sentinel_file),
    )

    assert len(alerts) == 1
    assert alerts[0]["code"] == "COST_INFLATION"
    assert alerts[0]["severity"] == "WARN"
    assert "$3.50" in alerts[0]["message"]


def test_check_token_bloat_scans_telemetry_file(tmp_path, monkeypatch):
    import json
    from synlynk.sentinel import check_token_bloat

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir(parents=True, exist_ok=True)
    telemetry_file = tmp_path / ".synlynk" / "telemetry.json"
    telemetry_data = [
        {"type": "exec", "in_tokens": 10_000, "out_tokens": 1_000, "cost_usd": 0.05, "files_touched": 2},
        {"type": "job_terminal", "job_id": "job-cf837848", "in_tokens": 7_600_000, "out_tokens": 50_000, "cost_usd": 5.26, "files_touched": 0, "agent": "codex"},
    ]
    telemetry_file.write_text(json.dumps(telemetry_data))

    sentinel_file = tmp_path / ".synlynk" / "sentinel.md"
    alerts = check_token_bloat(sentinel_path=str(sentinel_file))

    assert len(alerts) == 2
    content = sentinel_file.read_text()
    assert "TOKEN_BLOAT" in content
    assert "COST_INFLATION" in content
    assert "job-cf837848" in content


def test_sentinel_write_deduplicates_recent_alerts(tmp_path):
    from synlynk.sentinel import _read_sentinel_alerts, _write_sentinel_alert

    sentinel_file = tmp_path / "sentinel.md"
    first = _write_sentinel_alert("WARNING", "REPEAT", "same finding", str(sentinel_file))
    second = _write_sentinel_alert("WARN", "REPEAT", "same finding", str(sentinel_file))

    assert first["status"] == "written"
    assert second["status"] == "deduplicated"
    assert second["occurrences"] == 2
    stored = sentinel_file.read_text()
    assert "occurrences: 2" in stored
    assert "first seen:" in stored
    assert "last seen:" in stored
    assert len(_read_sentinel_alerts(sentinel_path=str(sentinel_file))) == 1


def test_sentinel_written_alert_expires_after_configured_ttl(tmp_path):
    from datetime import timedelta
    from synlynk.sentinel import _iter_sentinel_alerts, _write_sentinel_alert

    path = tmp_path / "sentinel.md"
    _write_sentinel_alert("WARN", "EXPIRING", "fresh finding", str(path))
    written = _iter_sentinel_alerts(str(path), active_only=False)[0]
    assert written["last_seen_dt"] is not None

    policy = {"active_ttl_seconds": {"WARN": 1}}
    before_expiry = written["last_seen_dt"] + timedelta(milliseconds=500)
    after_expiry = written["last_seen_dt"] + timedelta(seconds=2)
    assert _iter_sentinel_alerts(
        str(path), active_only=True, now=before_expiry, policy=policy,
    )
    assert not _iter_sentinel_alerts(
        str(path), active_only=True, now=after_expiry, policy=policy,
    )


def test_sentinel_first_write_migrates_duplicate_legacy_rows(tmp_path):
    from synlynk.sentinel import _read_sentinel_alerts, _write_sentinel_alert

    path = tmp_path / "sentinel.md"
    path.write_text(
        "# Sentinel Alerts\n"
        "- [WARN] [2026-09-01 10:00] FLATLINE: same subject\n"
        "- [WARN] [2026-09-02 10:00] FLATLINE: same subject\n"
        "- [CRITICAL] [2026-09-02 11:00] TOKEN_BLOAT: another subject\n"
    )
    _write_sentinel_alert("INFO", "NEW_PATTERN", "new subject", str(path))

    content = path.read_text()
    assert content.count("FLATLINE:") == 1
    assert "occurrences: 2" in content
    assert len(_read_sentinel_alerts(sentinel_path=str(path))) == 3


def test_sentinel_rollup_groups_distinct_subjects_by_pattern():
    from synlynk.sentinel import _summarize_sentinel_alerts

    lines = [
        "- [WARN] [2026-09-01 10:00] FLATLINE: agent a failed",
        "- [WARN] [2026-09-01 10:01] FLATLINE: agent b failed",
        "- [WARN] [2026-09-01 10:02] FLATLINE: agent c failed",
    ]
    summary = _summarize_sentinel_alerts(lines)
    assert len(summary) == 1
    assert "FLATLINE" in summary[0]
    assert "3 active occurrence(s)" in summary[0]
    assert "3 subject(s)" in summary[0]


def test_sentinel_rollup_keeps_severity_classes_separate():
    from synlynk.sentinel import _summarize_sentinel_alerts

    lines = [
        "- [WARN] [2026-09-01 10:00] SHARED_CODE: same finding",
        "- [CRITICAL] [2026-09-01 10:01] SHARED_CODE: same finding",
    ]
    summary = _summarize_sentinel_alerts(lines)
    assert len(summary) == 2
    assert any(line.startswith("- [WARN]") for line in summary)
    assert any(line.startswith("- [CRITICAL]") for line in summary)


def test_sentinel_expiry_applies_to_active_reads_but_preserves_history(tmp_path):
    from synlynk.sentinel import _iter_sentinel_alerts, _read_sentinel_alerts

    sentinel_file = tmp_path / "sentinel.md"
    sentinel_file.write_text(
        "# Sentinel Alerts\n"
        "- [CRITICAL] [2020-01-01 00:00] OLD: expired\n"
        "- [CRITICAL] [2099-01-01 00:00] NEW: future\n"
    )

    assert len(_read_sentinel_alerts(sentinel_path=str(sentinel_file))) == 1
    assert len(_iter_sentinel_alerts(str(sentinel_file), active_only=False)) == 2


def test_sentinel_parser_accepts_legacy_and_normalizes_warning():
    from synlynk.sentinel import _parse_sentinel_alert

    canonical = _parse_sentinel_alert("- [WARNING] [2026-09-08 10:00] STALL: waiting")
    legacy = _parse_sentinel_alert("- [2026-09-08 10:00] STALL: waiting")
    assert canonical["severity"] == "WARN"
    assert canonical["original_severity"] == "WARNING"
    assert legacy["legacy"] is True
    assert legacy["severity"] == "INFO"


def test_sentinel_write_deduplicates_within_window_but_keeps_distinct_jobs(tmp_path):
    from synlynk.sentinel import _read_sentinel_alerts, _write_sentinel_alert

    path = tmp_path / "nested" / "sentinel.md"
    first = _write_sentinel_alert("CRITICAL", "TOKEN_BLOAT", "Job job-a consumed too many tokens", str(path))
    duplicate = _write_sentinel_alert("CRITICAL", "TOKEN_BLOAT", "Job job-a consumed too many tokens", str(path))
    _write_sentinel_alert("CRITICAL", "TOKEN_BLOAT", "Job job-b consumed too many tokens", str(path))
    assert first["status"] == "written"
    assert duplicate["status"] == "deduplicated"
    assert len(_read_sentinel_alerts(sentinel_path=str(path))) == 2


def test_sentinel_write_starts_new_occurrence_after_dedup_window(tmp_path, monkeypatch):
    from synlynk.sentinel import _iter_sentinel_alerts, _write_sentinel_alert

    path = tmp_path / "sentinel.md"
    path.write_text(
        "# Sentinel Alerts\n"
        "- [WARN] [2020-01-01 00:00:00 UTC] RECURRING: same finding "
        "[occurrences: 7; first seen: 2019-12-31 00:00:00 UTC; "
        "last seen: 2020-01-01 00:00:00 UTC]\n"
    )
    monkeypatch.setattr(
        "synlynk.sentinel._sentinel_policy",
        lambda: {"dedup_window_seconds": 60, "active_ttl_seconds": {"WARN": 30}},
    )

    result = _write_sentinel_alert("WARN", "RECURRING", "same finding", str(path))
    alert = _iter_sentinel_alerts(str(path), active_only=False)[0]

    assert result["status"] == "deduplicated"
    assert result["occurrences"] == 1
    assert alert["occurrences"] == 1
    assert alert["first_seen_dt"] == alert["last_seen_dt"]


def test_sentinel_expiry_boundary_and_legacy_are_fail_safe(tmp_path):
    from datetime import datetime, timezone
    from synlynk.sentinel import _alert_is_active, _iter_sentinel_alerts

    path = tmp_path / "sentinel.md"
    path.write_text(
        "# Sentinel Alerts\n"
        "- [CRITICAL] [2026-09-07 10:00] OLD: expired\n"
        "- [CRITICAL] [2026-09-08 09:00] NEW: fresh\n"
        "- [CRITICAL] LEGACY: no timestamp\n"
        "malformed historical note\n"
    )
    now = datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc)
    alerts = _iter_sentinel_alerts(
        str(path), active_only=True, now=now,
        policy={"active_ttl_seconds": {"CRITICAL": 24 * 60 * 60}},
    )
    assert [alert["code"] for alert in alerts] == ["NEW", "LEGACY"]
    exact = _iter_sentinel_alerts(str(path))[0]
    assert _alert_is_active(exact, now=now, expiry_seconds=24 * 60 * 60) is False


def test_sentinel_clear_preserves_malformed_history(tmp_path):
    from synlynk.sentinel import _clear_sentinel_alerts

    path = tmp_path / "sentinel.md"
    path.write_text("# Sentinel Alerts\nmalformed historical note\n- [WARN] [2026-09-08 10:00] STALL: old\n")
    assert _clear_sentinel_alerts(code="STALL", sentinel_file=str(path)) == 1
    assert "malformed historical note" in path.read_text()


def test_compact_sentinel_alerts_prunes_aged_and_consolidates_duplicates(tmp_path):
    from datetime import datetime, timezone
    from synlynk.sentinel import compact_sentinel_alerts

    now = datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc)
    path = tmp_path / "sentinel.md"
    path.write_text(
        "# Sentinel Alerts\n"
        "- [CRITICAL] [2026-09-01 10:00:00 UTC] STALE_ALERT: very old alert from 55 days ago\n"
        "- [WARN] [2026-10-25 08:00:00 UTC] TOKEN_BLOAT: High tokens consumed [occurrences: 1; first seen: 2026-10-25 08:00:00 UTC; last seen: 2026-10-25 08:00:00 UTC]\n"
        "- [WARN] [2026-10-25 18:00:00 UTC] TOKEN_BLOAT: High tokens consumed [occurrences: 2; first seen: 2026-10-25 18:00:00 UTC; last seen: 2026-10-25 18:00:00 UTC]\n"
        "usage: synlynk [-h] [--version] {help,init,...}\n"
        "Traceback (most recent call last):\n"
        "- [INFO] [2026-10-26 10:00:00 UTC] DISPATCH_NOTICE: Normal notice\n"
    )

    stats = compact_sentinel_alerts(str(path), max_age_days=30, now=now)
    assert stats["pruned"] == 1
    assert stats["consolidated"] == 1
    assert stats["sanitized"] == 2
    assert stats["remaining"] == 2

    content = path.read_text()
    assert "# Sentinel Alerts" in content
    assert "STALE_ALERT" not in content
    assert "usage: synlynk" not in content
    assert "Traceback" not in content
    assert "TOKEN_BLOAT" in content
    assert "[occurrences: 3;" in content
    assert "DISPATCH_NOTICE" in content
