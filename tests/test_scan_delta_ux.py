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


def test_format_scan_delta_reads_persisted_scan_schema():
    from synlynk.scan import format_scan_delta

    result = format_scan_delta({
        "tests": {"ratio": 0.75},
        "source": [{"typed_pct": 40}, {"typed_pct": 60}],
        "git": {"churn": [{"path": "a.py", "commits": 3}]},
    })

    assert "coverage 75% current" in result
    assert "typed 50%" in result


def test_format_scan_delta_ignores_invalid_typed_values_and_uses_non_none_fallbacks():
    from synlynk.scan import format_scan_delta

    result = format_scan_delta({
        "delta": {"coverage_pct": None, "coverage_delta_pct": 4,
                   "churn_trend": None},
        "typed_pct": None,
        "source": [{"typed_pct": "71"}, {"typed_pct": True}, {"typed_pct": 30}],
        "git": {"churn_trend": None, "trend": "down"},
    })

    assert "coverage +4% since last scan" in result
    assert "typed 30%" in result
    assert "git churn trend: down" in result


def test_format_scan_delta_handles_corrupt_and_missing_files(tmp_path):
    from synlynk.scan import format_scan_delta, load_scan_delta

    missing = tmp_path / "missing.json"
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("not json")

    assert load_scan_delta(str(missing)) == {}
    assert load_scan_delta(str(corrupt)) == {}
    assert format_scan_delta({"source": [{"typed_pct": "bad"}]}) == ""


def test_format_scan_delta_rejects_bool_and_invalid_snapshot_values():
    from synlynk.scan import format_scan_delta

    assert format_scan_delta({"tests": {"ratio": True}, "typed_pct": True}) == ""
    assert format_scan_delta({"tests": {"ratio": "bad"}, "typed_pct": "bad"}) == ""
    assert format_scan_delta({"source": 123}) == ""


def test_format_scan_delta_accepts_scan_delta_container():
    from synlynk.scan import format_scan_delta

    assert "coverage +6% since last scan" in format_scan_delta(
        {"scan_delta": {"coverage_pct": 6}}
    )


def test_persist_scan_delta_compares_real_scan_to_previous_result(tmp_path):
    from synlynk.scan import format_scan_delta, persist_scan_delta

    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "scan-result.json").write_text(json.dumps({
        "tests": {"ratio": 0.40},
        "source": [{"typed_pct": 40}],
        "git": {"churn": [{"path": "a.py", "commits": 2}]},
    }))
    current = {
        "tests": {"ratio": 0.55},
        "source": [{"typed_pct": 60}],
        "git": {"churn": [{"path": "a.py", "commits": 5}]},
    }

    persist_scan_delta(current, str(tmp_path))

    assert current["delta"] == {"coverage_pct": 15, "typed_pct": 20}
    assert current["git"]["churn_trend"] == "up"
    assert "typed 60%" in format_scan_delta(current)


def test_persist_scan_delta_formats_signed_typed_delta_without_mislabeling_coverage(tmp_path):
    from synlynk.scan import format_scan_delta, persist_scan_delta

    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "scan-result.json").write_text(json.dumps({
        "tests": {"ratio": 0.60}, "source": [{"typed_pct": 60}],
        "git": {"churn": []},
    }))
    current = {
        "tests": {"ratio": 0.70}, "source": [{"typed_pct": 50}],
        "git": {"churn": []},
    }

    persist_scan_delta(current, str(tmp_path))

    rendered = format_scan_delta(current)
    assert "coverage +10% since last scan" in rendered
    assert "typed 50%" in rendered
    assert "typed -10%" not in rendered


def test_persist_scan_delta_tolerates_nullable_churn_and_missing_baselines(tmp_path):
    from synlynk.scan import persist_scan_delta

    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "scan-result.json").write_text(json.dumps({
        "git": {"churn": [{"commits": None}, {"commits": "bad"}, {"commits": True}]},
    }))
    current = {
        "tests": {"ratio": 0.5}, "source": [], "git": None,
    }

    assert persist_scan_delta(current, str(tmp_path)) is current
    assert current["git"] is None
    assert "churn_trend" not in current


def test_persist_scan_delta_computes_churn_without_previous_tests(tmp_path):
    from synlynk.scan import persist_scan_delta

    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "scan-result.json").write_text(json.dumps({
        "git": {"churn": [{"commits": 2}]},
    }))
    current = {"git": {"churn": [{"commits": 5}]}}

    persist_scan_delta(current, str(tmp_path))

    assert current["git"]["churn_trend"] == "up"


def test_jobs_summary_separates_scan_delta_when_summary_has_no_newline(project_dir, capsys):
    from synlynk.jobs import cmd_jobs

    (project_dir / ".synlynk" / "scan-result.json").write_text(
        json.dumps({"tests": {"ratio": 0.5}})
    )
    summary_path = project_dir / ".synlynk" / "logs"
    summary_path.mkdir()
    (summary_path / "job-2.summary").write_text("job complete")

    cmd_jobs(summary="job-2")

    assert capsys.readouterr().out == "job complete\nScan delta: coverage 50% current\n"
