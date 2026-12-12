"""UX 1.0 field-trial readiness gate: test plan, journey simulator, nudges, release gate."""
from pathlib import Path


def _write_tests(tests_dir: Path, names) -> None:
    for name in names:
        target = tests_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("def test_placeholder():\n    assert True\n", encoding="utf-8")


def _write_journey(base_dir: Path, *, titles=None, index_links=True) -> None:
    from synlynk.ux_trial import JOURNEY_TITLES

    base_dir.mkdir(parents=True, exist_ok=True)
    body = "\n".join(f"<h2>{t}</h2>" for t in (titles if titles is not None else JOURNEY_TITLES))
    (base_dir / "journey-map.html").write_text(
        "<html><head>"
        '<script src="https://cdn.tailwindcss.com"></script>'
        "<style>/* Space Grotesk Plus Jakarta Sans Fira Code */</style>"
        "</head><body>"
        "<p>TUI Vizor Slack</p>"
        "<p>transition: opacity 0.3s</p>"
        "<p>format_message -> payload</p>"
        f"{body}</body></html>",
        encoding="utf-8",
    )
    link = '<a href="journey-map.html">simulator</a>' if index_links else "<p>no link</p>"
    (base_dir / "index.html").write_text(
        "<html><head>"
        '<script src="https://cdn.tailwindcss.com"></script>'
        "<style>/* Space Grotesk Plus Jakarta Sans Fira Code */</style>"
        "</head><body>"
        f"{body}{link}</body></html>",
        encoding="utf-8",
    )


def test_trial_test_plan_passes_when_all_plan_files_present(tmp_path):
    from synlynk.ux_trial import TRIAL_TEST_FILES, check_test_plan

    _write_tests(tmp_path, TRIAL_TEST_FILES)
    check = check_test_plan(repo_root=tmp_path)

    assert check.ok
    assert check.name == "test plan"


def test_trial_test_plan_fails_naming_missing_file(tmp_path):
    from synlynk.ux_trial import TRIAL_TEST_FILES, check_test_plan

    _write_tests(tmp_path, [n for n in TRIAL_TEST_FILES if "journey" not in n])
    check = check_test_plan(repo_root=tmp_path)

    assert not check.ok
    assert "test_ux_journey_map.py" in check.detail


def test_trial_test_plan_fails_when_plan_file_has_no_tests(tmp_path):
    from synlynk.ux_trial import check_test_plan

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_empty.py").write_text("VALUE = 1\n", encoding="utf-8")
    check = check_test_plan(repo_root=tmp_path, plan_files=("tests/test_empty.py",))

    assert not check.ok
    assert "test_empty.py" in check.detail


def test_trial_test_plan_covers_real_repo_tests():
    from synlynk.ux_trial import check_test_plan

    assert check_test_plan().ok


def test_journey_simulator_passes_on_complete_assets(tmp_path):
    from synlynk.ux_trial import check_journey_simulator

    base = tmp_path / "ux-journey-map"
    _write_journey(base)

    assert check_journey_simulator(base_dir=base).ok


def test_journey_simulator_reports_missing_checkout(tmp_path):
    from synlynk.ux_trial import check_journey_simulator

    check = check_journey_simulator(base_dir=tmp_path / "not-checked-out")

    assert not check.ok
    assert "does not exist" in check.detail


def test_journey_simulator_names_missing_journey(tmp_path):
    from synlynk.ux_trial import JOURNEY_TITLES, check_journey_simulator

    base = tmp_path / "ux-journey-map"
    _write_journey(base, titles=[t for t in JOURNEY_TITLES if "Dispatch" not in t])
    check = check_journey_simulator(base_dir=base)

    assert not check.ok
    assert "Dispatch a task" in check.detail


def test_journey_simulator_rejects_index_without_link(tmp_path):
    from synlynk.ux_trial import check_journey_simulator

    base = tmp_path / "ux-journey-map"
    _write_journey(base, index_links=False)

    assert not check_journey_simulator(base_dir=base).ok


def test_nudges_ready_when_enabled(project_dir):
    from synlynk.ux_trial import check_nudges

    assert check_nudges(nudges_config={"enabled": True, "dismissed_ids": []}).ok


def test_nudges_not_ready_when_disabled():
    from synlynk.ux_trial import check_nudges

    check = check_nudges(nudges_config={"enabled": False, "dismissed_ids": []})

    assert not check.ok
    assert "disabled" in check.detail


def test_nudges_tolerates_dismissed_tip_id():
    from synlynk.ux_trial import TUI_TIP_ID, check_nudges

    check = check_nudges(nudges_config={"enabled": True, "dismissed_ids": [TUI_TIP_ID]})

    assert check.ok


def test_nudges_rejects_malformed_config():
    from synlynk.ux_trial import check_nudges

    assert not check_nudges(nudges_config={"enabled": "maybe"}).ok


def test_trial_gate_go_when_all_checks_pass(tmp_path):
    from synlynk.ux_trial import TRIAL_TEST_FILES, trial_gate

    _write_tests(tmp_path, TRIAL_TEST_FILES)
    base = tmp_path / "ux-journey-map"
    _write_journey(base)
    result = trial_gate(
        repo_root=tmp_path,
        journey_dir=base,
        nudges_config={"enabled": True, "dismissed_ids": []},
    )

    assert result.ready
    assert "GO" in result.summary


def test_trial_gate_no_go_names_failing_check(tmp_path):
    from synlynk.ux_trial import TRIAL_TEST_FILES, trial_gate

    _write_tests(tmp_path, TRIAL_TEST_FILES)
    result = trial_gate(
        repo_root=tmp_path,
        journey_dir=tmp_path / "missing-simulator",
        nudges_config={"enabled": True, "dismissed_ids": []},
    )

    assert not result.ready
    assert "journey simulator" in result.summary
    assert any(not check.ok for check in result.checks)
