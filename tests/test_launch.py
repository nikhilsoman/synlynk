import sys
import os
import sqlite3
import json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import synlynk
from synlynk.taxonomy import entries_for_tier


def test_cycle_colors_constant_exists():
    assert hasattr(synlynk, 'CYCLE_COLORS')
    assert synlynk.CYCLE_COLORS["dream"] == "#a78bfa"
    assert synlynk.CYCLE_COLORS["sustain"] == "#94a3b8"


def test_cycle_rename_migration_idempotent(tmp_path):
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    synlynk._migrate_db(conn)
    synlynk._migrate_db(conn)  # second run must not raise
    conn.close()


def test_scan_returns_test_ratio(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text("def foo(): pass")
    (tmp_path / "test_app.py").write_text("def test_foo(): pass")
    monkeypatch.chdir(tmp_path)
    result = synlynk.run_workspace_scan(roots=[str(tmp_path)], workspace_name="test")
    assert "test_ratio" in result
    assert isinstance(result["test_ratio"], float)


def test_scan_returns_has_ci_false_when_absent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = synlynk.run_workspace_scan(roots=[str(tmp_path)], workspace_name="test")
    assert result["has_ci"] is False


def test_scan_returns_readme_word_count(tmp_path, monkeypatch):
    (tmp_path / "README.md").write_text("Hello world this is a README with ten words total")
    monkeypatch.chdir(tmp_path)
    result = synlynk.run_workspace_scan(roots=[str(tmp_path)], workspace_name="test")
    assert result["readme_word_count"] >= 9


def test_launch_task_templates_count():
    assert len(synlynk.LAUNCH_TASK_TEMPLATES) == 15


def test_launch_task_templates_have_required_fields():
    required = {"id", "title", "description", "cycle", "agent", "context_mode",
                "prompt_template", "est_hours", "r_tokens", "w_tokens", "tool_calls"}
    for t in synlynk.LAUNCH_TASK_TEMPLATES:
        missing = required - set(t.keys())
        assert not missing, f"Template '{t.get('id')}' missing fields: {missing}"


def test_launch_task_templates_core_ids():
    ids = {t["id"] for t in synlynk.LAUNCH_TASK_TEMPLATES}
    for core_id in ("arch-review", "product-assessment", "lifecycle-setup"):
        assert core_id in ids


def test_launch_tasks_are_limited_to_core_and_tier1_primary_commands(monkeypatch):
    allowed = synlynk.CORE_TEMPLATE_IDS | {
        entry["command"]
        for entry in entries_for_tier(1)
        if entry["prominence"] == "primary"
    }
    monkeypatch.setattr(synlynk, "_template_matches", lambda template, scan: True)
    tasks = synlynk._select_launch_tasks(_minimal_scan())
    assert {task["id"] for task in tasks} <= allowed


def test_auto_launch_config_default_true(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = synlynk.load_config()
    assert config.get("auto_launch_after_wizard") is True


def test_cmd_launch_dry_run_prints_tasks_no_dispatch(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    called = []
    monkeypatch.setattr(synlynk, "dispatch_agent", lambda *a, **kw: called.append(a))
    synlynk.cmd_launch_ftue(dry_run=True, list_mode=False)
    out = capsys.readouterr().out
    assert "arch-review" in out or "architecture" in out.lower()
    assert not called


def test_cmd_launch_dry_run_surfaces_scan_delta(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk" / "scan-result.json").write_text(
        '{"tests": {"ratio": 0.50}, "source": [{"typed_pct": 60}], '
        '"git": {"churn": [{"commits": 5}]}}'
    )

    monkeypatch.setattr(synlynk, "run_workspace_scan", lambda **kwargs: {
        "workspace_name": "delta-ws", "repos": [], "test_ratio": 1.0,
        "tests": {"ratio": 0.58}, "source": [{"typed_pct": 71}],
        "git": {"churn": [{"commits": 3}]},
        "readme_word_count": 100, "has_ci": True, "has_docs": True,
        "has_type_hints": True, "has_orm": False,
    })

    synlynk.cmd_launch_ftue(dry_run=True)

    out = capsys.readouterr().out
    assert "coverage +8% since last scan" in out
    assert "typed 71%" in out
    assert "git churn trend: down" in out


def test_returning_launch_summary_uses_prior_job_and_scan_delta(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    scan_path = tmp_path / ".synlynk" / "scan-result.json"
    scan_path.parent.mkdir(exist_ok=True)
    scan_path.write_text(json.dumps({
        "test_ratio": 0.50,
        "source": [{"typed_pct": 40}],
    }))
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, enqueued_at TEXT)")
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'completed', '2026-12-02T10:00:00')")
    conn.commit()
    conn.close()

    summary = synlynk._returning_launch_summary(
        {"test_ratio": 0.62, "source": [{"typed_pct": 55}]},
        repo_dir=str(tmp_path),
        db_path=str(tmp_path / "state.db"),
    )

    assert summary["last_job"]["status"] == "completed"
    assert summary["coverage_delta"] == 12
    assert summary["typed_delta"] == 15


def test_scan_metrics_use_real_scan_schema_and_preserve_percentage_units():
    import synlynk.launch as launch

    assert launch._scan_metric({"tests": {"ratio": 1.5}}, "coverage") == 150
    assert launch._scan_metric({"source": [{"typed_pct": 1}]}, "typed") == 1
    assert launch._scan_metric({"source": [{"typed_pct": 0.5}]}, "typed") == 0


def test_returning_launch_summary_reads_default_state_db_and_nested_scan_ratio(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    scan_path = tmp_path / ".synlynk" / "scan-result.json"
    scan_path.parent.mkdir()
    scan_path.write_text(json.dumps({"tests": {"ratio": 0.50}, "source": [{"typed_pct": 40}]}))
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, enqueued_at TEXT)")
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'completed', '2026-12-02T10:00:00')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(synlynk, "open_state_db", lambda read_only=True: sqlite3.connect(tmp_path / "state.db"))

    summary = synlynk._returning_launch_summary(
        {"tests": {"ratio": 0.75}, "source": [{"typed_pct": 55}]},
        repo_dir=str(tmp_path),
    )

    assert summary["coverage"] == 75
    assert summary["coverage_delta"] == 25


def test_returning_launch_summary_ignores_non_mapping_prior_scan(tmp_path):
    scan_path = tmp_path / ".synlynk" / "scan-result.json"
    scan_path.parent.mkdir()
    scan_path.write_text("null")
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute("CREATE TABLE daemon_jobs (job_id TEXT, status TEXT, enqueued_at TEXT)")
    conn.execute("INSERT INTO daemon_jobs VALUES ('job-1', 'completed', '2026-12-02T10:00:00')")
    conn.commit()
    conn.close()

    assert synlynk._returning_launch_summary(
        {"tests": {"ratio": 0.75}},
        repo_dir=str(tmp_path),
        db_path=str(tmp_path / "state.db"),
    ) is None


def test_cmd_launch_uses_pkg_summary_and_picker_renders_welcome_card_after_clear(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    import synlynk.wizard as wizard
    summary = {"last_job": {"status": "completed"}, "coverage": 62, "typed": 55,
               "coverage_delta": 12, "typed_delta": 15,
               "next_template": {"title": "Architecture review"}}
    monkeypatch.setattr(wizard, "_wiz_clear", lambda: None)
    monkeypatch.setattr(wizard, "_wiz_read_key", lambda: "q")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(wizard, "_pkg", lambda name: {
        "run_workspace_scan": lambda **kwargs: {"workspace_name": "demo", "repos": [], "harnesses": []},
        "_select_launch_tasks": lambda scan: [],
        "_returning_launch_summary": lambda scan, repo_dir=".": summary,
        "_wiz_read_key": lambda: "q",
    }.get(name, getattr(synlynk, name)))

    synlynk.cmd_launch_ftue()
    out = capsys.readouterr().out
    assert out.index("Welcome back") < out.index("Where do you want to start?")
    assert "Architecture review" in out


def test_cmd_launch_list_prints_only_visible_templates(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    synlynk.cmd_launch_ftue(dry_run=False, list_mode=True)
    out = capsys.readouterr().out
    visible_ids = {tmpl["id"] for tmpl in synlynk._launch_visible_templates()}
    for tmpl in synlynk.LAUNCH_TASK_TEMPLATES:
        if tmpl["id"] in visible_ids:
            assert tmpl["id"] in out
        else:
            assert tmpl["id"] not in out


def test_wizard_calls_cmd_launch_when_auto_launch_true(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    called = []

    def fake_cmd_launch_ftue(**kwargs):
        called.append(kwargs)

    monkeypatch.setattr(synlynk, "cmd_launch_ftue", fake_cmd_launch_ftue)
    monkeypatch.setattr(synlynk, "_wiz_read_key", lambda: "\r")

    scan = {
        "workspace_name": "test-ws", "topology": "single",
        "repos": [{"name": "r", "stack_labels": []}],
        "harnesses": [], "agents": [], "skills": [], "home_harness": "claude",
        "scanned_at": "", "test_ratio": 1.0, "readme_word_count": 0,
        "has_ci": False, "has_docs": False, "has_type_hints": False, "has_orm": False,
    }
    synlynk._wiz_screen_launch(
        workspace={"workspace_name": "test-ws", "home_harness": "claude"},
        scan=scan,
        auto_launch=True,
    )
    assert called, "cmd_launch_ftue should have been called"


def test_wizard_skips_cmd_launch_when_auto_launch_false(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    called = []
    monkeypatch.setattr(synlynk, "cmd_launch_ftue", lambda **kw: called.append(kw))
    monkeypatch.setattr(synlynk, "_wiz_read_key", lambda: "\r")
    synlynk._wiz_screen_launch(
        workspace={"workspace_name": "test-ws", "home_harness": "claude"},
        scan={"workspace_name": "test-ws", "home_harness": "claude"},
        auto_launch=False,
    )
    assert not called


def _minimal_scan(**kwargs):
    """Returns a scan dict with sensible defaults for testing."""
    base = {
        "workspace_name": "test-ws",
        "topology": "single",
        "repos": [{"name": "test-repo", "stack_labels": ["python"]}],
        "test_ratio": 0.5,
        "readme_word_count": 500,
        "has_ci": True,
        "has_docs": True,
        "has_type_hints": True,
        "has_orm": False,
    }
    base.update(kwargs)
    return base


def test_template_matches_core_always_eligible():
    scan = _minimal_scan()
    for t in synlynk.LAUNCH_TASK_TEMPLATES:
        if t["id"] in synlynk.CORE_TEMPLATE_IDS:
            assert synlynk._template_matches(t, scan), f"Core template '{t['id']}' should always match"


def test_template_matches_add_tests_triggered():
    scan = _minimal_scan(test_ratio=0.05)
    tmpl = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "add-tests")
    assert synlynk._template_matches(tmpl, scan)


def test_template_matches_add_tests_not_triggered():
    scan = _minimal_scan(test_ratio=0.5)
    tmpl = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "add-tests")
    assert not synlynk._template_matches(tmpl, scan)


def test_template_matches_setup_ci_triggered():
    scan = _minimal_scan(has_ci=False)
    tmpl = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "setup-ci")
    assert synlynk._template_matches(tmpl, scan)


def test_template_matches_type_safety_python_only():
    scan = _minimal_scan(has_type_hints=False,
                         repos=[{"name": "r", "stack_labels": ["node"]}])
    tmpl = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "type-safety")
    assert not synlynk._template_matches(tmpl, scan)


def test_add_tests_trigger_uses_gap_count():
    """add-tests triggers on gap_count > 5 from deep scan, not just test_ratio."""
    t = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "add-tests")
    scan_deep = {"test_ratio": 0.5, "tests": {"gap_count": 8, "gap_functions": [],
                                               "covered_count": 5, "ratio": 0.5}}
    scan_shallow = {"test_ratio": 0.05, "tests": None}
    assert t["trigger_condition"](scan_deep)
    assert t["trigger_condition"](scan_shallow)


def test_type_safety_trigger_uses_typed_pct():
    """type-safety triggers on avg typed_pct < 40, not just has_type_hints."""
    t = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "type-safety")
    scan_deep = {
        "repos": [{"stack_labels": ["python"]}],
        "has_type_hints": True,
        "source": [{"typed_pct": 20, "path": "app.py", "lines": 100}],
    }
    scan_shallow = {
        "repos": [{"stack_labels": ["python"]}],
        "has_type_hints": False,
        "source": None,
    }
    assert t["trigger_condition"](scan_deep)
    assert t["trigger_condition"](scan_shallow)


def test_reduce_complexity_template_exists():
    """reduce-complexity template exists and triggers on hotspots."""
    t = next((t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "reduce-complexity"), None)
    assert t is not None
    scan = {"complexity": {"hotspots": [
        {"path": "app.py", "fn": "big_fn", "lines": 200, "lineno": 10},
        {"path": "app.py", "fn": "also_big", "lines": 80, "lineno": 100},
        {"path": "app.py", "fn": "and_big", "lines": 60, "lineno": 200},
    ], "todo_counts": {}}}
    assert t["trigger_condition"](scan)


def test_fix_churn_debt_template_exists():
    """fix-churn-debt template exists and triggers on hot files."""
    t = next((t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "fix-churn-debt"), None)
    assert t is not None
    scan = {"git": {"churn": [{"path": "app.py", "commits": 35, "temp": "hot",
                                "last_days_ago": 2}],
                    "total_commits_scanned": 30}}
    assert t["trigger_condition"](scan)


def test_refactor_module_template_exists():
    """refactor-module template exists and triggers on large files."""
    t = next((t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "refactor-module"), None)
    assert t is not None
    scan = {"source": [{"path": "app.py", "lines": 6000, "functions": 200,
                        "classes": 5, "typed_pct": 20, "docstring_pct": 10,
                        "largest_fns": [{"name": "big_fn", "lines": 300, "lineno": 100}]}]}
    assert t["trigger_condition"](scan)


def test_select_tasks_returns_max_5():
    scan = _minimal_scan(
        test_ratio=0.0, has_ci=False, has_docs=False, readme_word_count=10,
        topology="multi", has_orm=True, has_type_hints=False,
        repos=[{"name": "r", "stack_labels": ["python", "react", "django", "next"]}]
    )
    tasks = synlynk._select_launch_tasks(scan)
    assert len(tasks) <= 5


def test_select_tasks_core_always_first():
    scan = _minimal_scan(test_ratio=0.0)
    tasks = synlynk._select_launch_tasks(scan)
    core_ids = synlynk.CORE_TEMPLATE_IDS
    core_positions = [i for i, t in enumerate(tasks) if t["id"] in core_ids]
    non_core_positions = [i for i, t in enumerate(tasks) if t["id"] not in core_ids]
    if core_positions and non_core_positions:
        assert max(core_positions) < min(non_core_positions)


def test_select_tasks_empty_scan_returns_core_3():
    scan = {
        "workspace_name": "x", "topology": "single",
        "repos": [{"name": "r", "stack_labels": []}],
        "test_ratio": 1.0, "readme_word_count": 999, "has_ci": True,
        "has_docs": True, "has_type_hints": True, "has_orm": False,
    }
    tasks = synlynk._select_launch_tasks(scan)
    assert len(tasks) == 3
    assert {t["id"] for t in tasks} == synlynk.CORE_TEMPLATE_IDS


def test_render_prompt_substitutes_all_variables():
    template = {
        "prompt_template": "Review {workspace} ({stack}) topology={topology} date={date} repo={repo_name}",
        "agent": "claude",
    }
    scan = {
        "workspace_name": "myws",
        "repos": [{"name": "myrepo", "stack_labels": ["python", "fastapi"]}],
        "topology": "single",
    }
    result = synlynk._render_prompt(template, scan)
    assert "myws" in result
    assert "python, fastapi" in result
    assert "single" in result
    assert "{workspace}" not in result
    assert "{date}" not in result
    assert "myrepo" in result


def test_render_prompt_missing_variable_uses_empty_string():
    template = {"prompt_template": "Hello {unknown_var} world", "agent": "claude"}
    result = synlynk._render_prompt(template, {})
    assert "{unknown_var}" not in result
    assert "Hello" in result


def test_launch_screen_tasks_skip_returns_none(monkeypatch):
    tasks = synlynk._select_launch_tasks(_minimal_scan())
    scan = _minimal_scan()
    monkeypatch.setattr(synlynk, '_wiz_read_key', lambda: 's')
    result = synlynk._launch_screen_tasks(tasks, scan)
    assert result is None


def test_launch_screen_tasks_does_not_render_scan_delta_after_clear(monkeypatch, capsys, tmp_path):
    task = synlynk._select_launch_tasks(_minimal_scan())[0]
    monkeypatch.setattr(synlynk, '_wiz_read_key', lambda: 's')
    import synlynk.wizard as wizard_module
    monkeypatch.setattr(wizard_module, '_wiz_clear', lambda: print('SCREEN_CLEAR'))
    monkeypatch.chdir(tmp_path)
    (tmp_path / '.synlynk').mkdir()
    (tmp_path / '.synlynk' / 'scan-result.json').write_text('{"tests": {"ratio": 0.5}}')

    synlynk._launch_screen_tasks([task], _minimal_scan())

    out = capsys.readouterr().out
    assert 'Scan delta:' not in out


def test_launch_screen_cycles_returns_on_any_key(monkeypatch, capsys):
    monkeypatch.setattr(synlynk, '_wiz_read_key', lambda: 'x')
    synlynk._launch_screen_cycles()
    out = capsys.readouterr().out
    assert "dream" in out.lower() or "Dream" in out


def test_launch_screen_preview_returns_confirmed_and_prompt(monkeypatch):
    task = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "arch-review")
    scan = _minimal_scan()
    monkeypatch.setattr(synlynk, '_wiz_read_key', lambda: '\r')
    confirmed, prompt = synlynk._launch_screen_preview(task, scan)
    assert confirmed is True
    assert isinstance(prompt, str)
    assert len(prompt) > 10


def test_launch_screen_preview_esc_returns_not_confirmed(monkeypatch):
    task = next(t for t in synlynk.LAUNCH_TASK_TEMPLATES if t["id"] == "arch-review")
    scan = _minimal_scan()
    monkeypatch.setattr(synlynk, '_wiz_read_key', lambda: '\x1b')
    confirmed, prompt = synlynk._launch_screen_preview(task, scan)
    assert confirmed is False
