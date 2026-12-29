"""Per-label accuracy report, persisted daily run record, and HUD visibility.

Phase 1 steps 3 and 4 of gh:#6171 Approach B. Observe only: nothing in this
module's code paths may change a job label.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from test_eval_trace import conn  # noqa: F401

NOW = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)


def _day(offset):
    return (NOW - timedelta(days=offset)).strftime("%Y-%m-%d")


def _job(conn, job_id, status, *, days_ago=1, branch="feature", kind=None):
    conn.execute(
        """INSERT INTO daemon_jobs
           (job_id, agent, task, status, enqueued_at, completed_at, worktree_branch,
            process_state)
           VALUES (?, 'worker', 'task', ?, ?, ?, ?, 'stopped_verified')""",
        (job_id, status, _day(days_ago + 1), _day(days_ago), branch),
    )
    if kind:
        conn.execute(
            """INSERT INTO job_effect_contract
               (contract_id, job_id, kind, expect, local_change_policy,
                receipt_policy, contract_version, created_at)
               VALUES (?, ?, ?, '{}', 'any', 'any', 1, ?)""",
            (f"contract-{job_id}", job_id, kind, _day(days_ago)),
        )
    conn.commit()


def _read_with_pr(*args, cwd):
    """A merged PR on the branch with one commit, and no posted review."""
    if args[:3] == ("gh", "pr", "list"):
        return '[{"number": 1, "state": "MERGED", "commits": [{}], "reviews": []}]'
    if args[:2] == ("git", "ls-remote"):
        return "abc refs/heads/feature"
    raise AssertionError(args)


def _read_mixed(*args, cwd):
    """No PR for the `opened` branch; a merged PR for every other branch."""
    if args[:3] == ("gh", "pr", "list"):
        if args[args.index("--head") + 1] == "opened":
            return "[]"
        return '[{"number": 1, "state": "MERGED", "commits": [{}], "reviews": []}]'
    if args[:2] == ("git", "ls-remote"):
        return "abc refs/heads/feature"
    raise AssertionError(args)


# --- step 3: per-label false-positive and false-negative rates -----------------


def test_label_report_splits_false_positives_from_false_negatives(conn):
    from synlynk.label_eval import summarize_label_accuracy

    # Claims commits_present=False; a commit exists -> under-claim -> false negative.
    _job(conn, "job-fn", "completed_without_changes")
    # Claims pr_exists=True; no PR exists -> over-claim -> false positive.
    _job(conn, "job-fp", "completed", branch="opened", kind="github_pr_open")

    report = summarize_label_accuracy(conn, ".", read=_read_mixed, window="7d", now=NOW)

    assert report["window"] == "7d"
    assert report["samples"] == 2
    assert report["contradictions"] == 2
    assert report["mismatch_rate"] == 1.0
    assert report["labels"]["completed_without_changes"] == {
        "samples": 1,
        "decided": 1,
        "matches": 0,
        "mismatches": 1,
        "false_positives": 0,
        "false_negatives": 1,
        "false_positive_rate": 0.0,
        "false_negative_rate": 1.0,
    }
    assert report["labels"]["completed"] == {
        "samples": 1,
        "decided": 1,
        "matches": 0,
        "mismatches": 1,
        "false_positives": 1,
        "false_negatives": 0,
        "false_positive_rate": 1.0,
        "false_negative_rate": 0.0,
    }


def test_label_report_rates_use_decided_samples_as_denominator(conn):
    from synlynk.label_eval import summarize_label_accuracy

    _job(conn, "job-decided", "completed_without_changes")
    # No branch at all: every probe is unknown, so the sample is undecided.
    conn.execute(
        """INSERT INTO daemon_jobs
           (job_id, agent, task, status, enqueued_at, completed_at, process_state)
           VALUES ('job-unknown', 'worker', 'task', 'completed_without_changes', ?, ?,
                   'unknown')""",
        (_day(2), _day(1)),
    )
    conn.commit()

    report = summarize_label_accuracy(
        conn, ".", read=_read_with_pr, window="7d", now=NOW
    )

    label = report["labels"]["completed_without_changes"]
    assert label["samples"] == 2
    assert label["decided"] == 1
    assert label["false_negative_rate"] == 1.0
    assert report["decided"] == 1


def test_label_report_ignores_jobs_outside_the_window(conn):
    from synlynk.label_eval import summarize_label_accuracy

    _job(conn, "job-recent", "completed_without_changes", days_ago=2)
    _job(conn, "job-old", "completed_without_changes", days_ago=20)

    week = summarize_label_accuracy(conn, ".", read=_read_with_pr, window="7d", now=NOW)
    month = summarize_label_accuracy(
        conn, ".", read=_read_with_pr, window="28d", now=NOW
    )

    assert week["samples"] == 1
    assert month["samples"] == 2


def test_label_report_rejects_an_unsupported_window(conn):
    from synlynk.label_eval import summarize_label_accuracy

    with pytest.raises(ValueError, match="window"):
        summarize_label_accuracy(conn, ".", read=_read_with_pr, window="90d", now=NOW)


def test_label_report_never_changes_a_job_label(conn):
    from synlynk.label_eval import summarize_label_accuracy

    _job(conn, "job-fn", "completed_without_changes")
    summarize_label_accuracy(conn, ".", read=_read_with_pr, window="7d", now=NOW)

    assert conn.execute("SELECT status FROM daemon_jobs").fetchone()[0] == (
        "completed_without_changes"
    )


def test_formatted_report_keeps_the_existing_headline_and_adds_label_lines(conn):
    from synlynk.label_eval import (
        format_label_accuracy_report,
        format_label_eval_report,
        summarize_label_accuracy,
    )

    _job(conn, "job-fn", "completed_without_changes")
    report = summarize_label_accuracy(
        conn, ".", read=_read_with_pr, window="7d", now=NOW
    )
    lines = format_label_accuracy_report(report).splitlines()

    assert lines[0] == format_label_eval_report(report)
    assert any(
        line.strip().startswith("label=completed_without_changes")
        and "fn_rate=1.000" in line
        for line in lines
    )


# --- step 3: persisted run record for a daily scheduled run --------------------


def test_run_record_is_persisted_once_per_window_and_day(conn):
    from synlynk.label_eval import record_label_eval_run, summarize_label_accuracy

    _job(conn, "job-fn", "completed_without_changes")
    report = summarize_label_accuracy(
        conn, ".", read=_read_with_pr, window="7d", now=NOW
    )

    first_id, created = record_label_eval_run(conn, report)
    second_id, recreated = record_label_eval_run(conn, report)

    assert created is True and recreated is False
    assert first_id == second_id == f"label-eval-run-7d-{NOW.strftime('%Y-%m-%d')}"
    rows = conn.execute(
        'SELECT kind, subject, "window", status, evidence_json FROM eval_finding '
        "WHERE kind = 'label_eval_run'"
    ).fetchall()
    assert len(rows) == 1
    kind, subject, window, status, evidence = rows[0]
    assert (kind, subject, window) == ("label_eval_run", "window:7d", "7d")
    # Recorded, not actionable intake: the TPM sweep reads `open` findings.
    assert status == "acknowledged"
    assert (
        json.loads(evidence)["labels"]["completed_without_changes"]["false_negatives"]
        == 1
    )


def test_daily_run_records_the_report_and_is_idempotent(conn):
    from synlynk.label_eval import latest_label_eval_run, run_daily_label_eval

    _job(conn, "job-fn", "completed_without_changes")

    report, finding_id, created = run_daily_label_eval(
        conn, ".", read=_read_with_pr, window="7d", now=NOW
    )
    _, repeat_id, recreated = run_daily_label_eval(
        conn, ".", read=_read_with_pr, window="7d", now=NOW
    )

    assert created is True and recreated is False and finding_id == repeat_id
    assert report["samples"] == 1
    assert latest_label_eval_run(conn, window="7d")["samples"] == 1
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM eval_finding WHERE kind = 'label_eval_run'"
        ).fetchone()[0]
        == 1
    )


def test_latest_run_is_none_before_any_recorded_run(conn):
    from synlynk.label_eval import latest_label_eval_run

    assert latest_label_eval_run(conn) is None


# --- step 3: the `synlynk eval labels` command ---------------------------------


def test_eval_labels_parser_is_registered():
    from synlynk.cli import build_parser

    args = build_parser().parse_args(["eval", "labels", "--window", "28d", "--record"])
    assert args.command == "eval"
    assert args.eval_cmd == "labels"
    assert args.window == "28d"
    assert args.record is True


def test_eval_labels_command_prints_report_without_recording(conn, capsys):
    from synlynk.label_eval import cmd_eval_labels

    _job(conn, "job-fn", "completed_without_changes")

    assert cmd_eval_labels(conn, ".", read=_read_with_pr, window="7d", now=NOW) == 0

    out = capsys.readouterr().out
    assert "label-eval window=7d samples=1" in out
    assert "label=completed_without_changes" in out
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM eval_finding WHERE kind = 'label_eval_run'"
        ).fetchone()[0]
        == 0
    )


def test_eval_labels_command_records_with_the_record_flag(conn, capsys):
    from synlynk.label_eval import cmd_eval_labels

    _job(conn, "job-fn", "completed_without_changes")

    assert (
        cmd_eval_labels(conn, ".", read=_read_with_pr, window="7d", record=True, now=NOW)
        == 0
    )

    capsys.readouterr()
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM eval_finding WHERE kind = 'label_eval_run'"
        ).fetchone()[0]
        == 1
    )


def test_eval_labels_command_emits_json(conn, capsys):
    from synlynk.label_eval import cmd_eval_labels

    _job(conn, "job-fn", "completed_without_changes")

    assert (
        cmd_eval_labels(
            conn, ".", read=_read_with_pr, window="7d", json_output=True, now=NOW
        )
        == 0
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["window"] == "7d"
    assert payload["labels"]["completed_without_changes"]["false_negatives"] == 1


# --- step 4: mismatch rate and oldest pending_verification in the HUD ----------


def _pending(conn, job_id, days_ago):
    conn.execute(
        """INSERT INTO daemon_jobs (job_id, agent, task, status, enqueued_at)
           VALUES (?, 'worker', 'task', 'pending_verification', ?)""",
        (job_id, _day(days_ago)),
    )
    conn.commit()


def test_oldest_pending_verification_reports_the_oldest_unresolved_job(conn):
    from synlynk.label_eval import oldest_pending_verification

    _pending(conn, "job-new", 2)
    _pending(conn, "job-old", 9)
    _job(conn, "job-done", "completed_without_changes")

    oldest = oldest_pending_verification(conn, now=NOW)

    assert oldest["job_id"] == "job-old"
    assert oldest["since"] == _day(9)
    assert oldest["age_days"] == 9


def test_oldest_pending_verification_is_none_when_none_are_unresolved(conn):
    from synlynk.label_eval import oldest_pending_verification

    _job(conn, "job-done", "completed_without_changes")

    assert oldest_pending_verification(conn, now=NOW) is None


def test_hud_lines_read_the_recorded_run_and_never_probe_github(conn):
    from synlynk.label_eval import format_label_eval_hud, run_daily_label_eval

    _job(conn, "job-fn", "completed_without_changes")
    _pending(conn, "job-old", 9)
    run_daily_label_eval(conn, ".", read=_read_with_pr, window="7d", now=NOW)

    lines = format_label_eval_hud(conn, now=NOW)

    assert any("mismatch_rate=1.000" in line for line in lines)
    assert any("job-old" in line and "9d" in line for line in lines)


def test_hud_lines_say_so_when_no_run_has_been_recorded(conn):
    from synlynk.label_eval import format_label_eval_hud

    lines = format_label_eval_hud(conn, now=NOW)

    assert any("no recorded run" in line for line in lines)
    assert any("synlynk eval labels --record" in line for line in lines)


def test_hud_does_not_write_to_the_database(conn):
    from synlynk.label_eval import format_label_eval_hud, run_daily_label_eval

    _job(conn, "job-fn", "completed_without_changes")
    run_daily_label_eval(conn, ".", read=_read_with_pr, window="7d", now=NOW)
    before = {
        row[0]: conn.execute(f"SELECT COUNT(*) FROM {row[0]}").fetchone()[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%'"
        )
    }

    format_label_eval_hud(conn, now=NOW)

    after = {
        name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        for name in before
    }
    assert before == after


def test_status_shows_mismatch_rate_and_oldest_pending_verification(conn, capsys):
    from synlynk.label_eval import run_daily_label_eval
    from synlynk.status import cmd_status

    _job(conn, "job-fn", "completed_without_changes")
    _pending(conn, "job-old", 9)
    run_daily_label_eval(conn, ".", read=_read_with_pr, window="7d", now=NOW)
    capsys.readouterr()

    output = cmd_status(db_conn=conn, json_output=False)

    assert "mismatch_rate=1.000" in output
    assert "job-old" in output


def test_status_json_carries_the_label_eval_block(conn, capsys):
    from synlynk.label_eval import run_daily_label_eval
    from synlynk.status import cmd_status

    _job(conn, "job-fn", "completed_without_changes")
    _pending(conn, "job-old", 9)
    run_daily_label_eval(conn, ".", read=_read_with_pr, window="7d", now=NOW)
    capsys.readouterr()

    payload = json.loads(
        cmd_status(db_conn=conn, json_output=True)
    )

    assert payload["label_eval"]["last_run"]["mismatch_rate"] == 1.0
    assert payload["label_eval"]["oldest_pending_verification"]["job_id"] == "job-old"


def test_doctor_prints_the_oldest_pending_verification_line(conn, capsys):
    from synlynk.doctor import emit_pending_verification_line

    _pending(conn, "job-old", 9)

    line = emit_pending_verification_line(conn, now=NOW)

    assert "job-old" in line and "9d" in line
    assert line in capsys.readouterr().out


def test_doctor_pending_verification_line_handles_an_empty_queue(conn, capsys):
    from synlynk.doctor import emit_pending_verification_line

    line = emit_pending_verification_line(conn, now=NOW)

    assert line == "pending_verification oldest=none"
    assert line in capsys.readouterr().out
