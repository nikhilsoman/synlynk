"""Observe-only terminal label report for jobs and doctor."""

from test_eval_trace import conn  # noqa: F401


def _job(conn, status="completed_without_changes"):
    conn.execute(
        """INSERT INTO daemon_jobs
           (job_id, agent, task, status, enqueued_at, completed_at, worktree_branch,
            process_state)
           VALUES ('job-1', 'worker', 'task', ?, datetime('now', '-2 days'),
                   datetime('now', '-1 day'),
                   'feature', 'stopped_verified')""",
        (status,),
    )
    conn.commit()


def _read(*args, cwd):
    if args[:3] == ("gh", "pr", "list"):
        return '[{"number": 1, "state": "MERGED", "commits": [{}]}]'
    if args[:2] == ("git", "ls-remote"):
        return "abc refs/heads/feature"
    raise AssertionError(args)


def test_jobs_label_eval_prints_rate_without_writing_status(conn, capsys):
    from synlynk.label_eval import cmd_jobs_label_eval

    _job(conn)
    assert cmd_jobs_label_eval(conn, ".", read=_read, window="7d") == 0
    assert (
        capsys.readouterr().out.strip()
        == "label-eval window=7d samples=1 contradictions=1 mismatch_rate=1.000"
    )
    assert conn.execute("SELECT status FROM daemon_jobs").fetchone()[0] == (
        "completed_without_changes"
    )


def test_doctor_label_eval_line_matches_jobs_report(conn, capsys):
    from synlynk.doctor import emit_label_eval_line

    _job(conn, status="completed")
    line = emit_label_eval_line(conn, ".", read=_read, window="7d")
    assert line == "label-eval window=7d samples=1 contradictions=0 mismatch_rate=0.000"
    assert line in capsys.readouterr().out


def test_jobs_parser_registers_label_eval():
    from synlynk.cli import build_parser

    args = build_parser().parse_args(["jobs", "label-eval"])
    assert args.command == "jobs"
    assert args.jobs_cmd == "label-eval"
