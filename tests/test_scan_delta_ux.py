import json


def test_jobs_summary_surfaces_scan_delta(project_dir, capsys):
    from synlynk.jobs import cmd_jobs

    (project_dir / ".synlynk" / "scan-result.json").write_text(json.dumps({
        "delta": {"coverage_pct": 8},
        "typed_pct": 71,
        "git": {"churn_trend": "down"},
    }))
    summary_path = project_dir / ".synlynk" / "logs"
    summary_path.mkdir()
    (summary_path / "job-1.summary").write_text("job complete\n")

    cmd_jobs(summary="job-1")

    out = capsys.readouterr().out
    assert "job complete" in out
    assert "coverage +8% since last scan" in out
    assert "typed 71%" in out
    assert "git churn trend: down" in out
