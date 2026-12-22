import os
import sys
import json
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ""))


def test_sweep_cli_requires_story():
    from synlynk.cli import build_parser

    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["capability", "sweep"])
    args = parser.parse_args(["capability", "sweep", "--story", "story-1"])
    assert args.story == "story-1"


def test_estimate_sweep_cost_multiplies_agents_models_skills(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from synlynk.capability_sweep import _estimate_sweep_cost

    discovered = {
        "codex": ["gpt-5-codex"],
        "agy": ["gemini-2.5-pro"],
    }
    skills = ["PROG", "TEST"]

    cost = _estimate_sweep_cost(discovered, skills)

    assert cost > 0
    assert isinstance(cost, float)


def test_estimate_sweep_cost_scales_with_more_models():
    from synlynk.capability_sweep import _estimate_sweep_cost

    small = _estimate_sweep_cost({"codex": ["gpt-5-codex"]}, ["PROG"])
    large = _estimate_sweep_cost({"codex": ["gpt-5-codex", "gpt-5.4-mini"]}, ["PROG"])

    assert large > small


def test_fallback_models_for_muse_uses_tracked_rate_table():
    from synlynk.capability_sweep import _fallback_models_for_harness

    models = _fallback_models_for_harness("muse")

    assert models
    assert all(model.startswith("muse-") for model in models)


def test_model_prefixes_cover_muse_and_grok():
    from synlynk.capability_sweep import _model_prefixes_for_harness

    assert _model_prefixes_for_harness("muse") == ("muse-",)
    assert _model_prefixes_for_harness("grok") == ("grok-",)


def test_discover_models_selects_muse_catalog_models(monkeypatch):
    from synlynk import capability_sweep
    from synlynk import db

    monkeypatch.setattr(
        capability_sweep,
        "HARNESS_CAPABILITY_BASELINES",
        {"muse": {"cli": "muse"}},
    )
    monkeypatch.setattr(
        db,
        "get_active_harness_models",
        lambda conn, harness: [
            {"model_id": "other-model"},
            {"model_id": "muse-spark-1.3"},
        ],
    )

    assert capability_sweep._discover_models(conn=object()) == {"muse": ["muse-spark-1.3"]}


def test_sweep_aborts_when_estimate_exceeds_cap(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    from synlynk.capability_sweep import cmd_capability_sweep
    import pytest

    monkeypatch.setattr(
        "synlynk.capability_sweep._discover_models",
        lambda: {"codex": [f"model-{i}" for i in range(50)]},
    )

    with pytest.raises(SystemExit) as exc_info:
        cmd_capability_sweep(cost_cap_override=0.01)

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "exceeds cap" in captured.out.lower() or "exceeds cap" in captured.err.lower()


def test_sweep_exits_nonzero_when_running_cap_stops_it(monkeypatch, capsys):
    from synlynk import capability_sweep

    monkeypatch.setattr(capability_sweep, "_discover_models", lambda: {"codex": ["model"]})
    monkeypatch.setattr(capability_sweep, "_estimate_sweep_cost", lambda *_: 0.1)
    monkeypatch.setattr(capability_sweep, "_run_sweep", lambda *a, **kw: False)
    with pytest.raises(SystemExit) as exc:
        capability_sweep.cmd_capability_sweep(cost_cap_override=1.0, story_id="story-1")
    assert exc.value.code != 0
    assert "incomplete" in capsys.readouterr().err.lower()


def test_await_uses_reconciled_failure_instead_of_dispatch_snapshot(monkeypatch):
    from synlynk import capability_sweep, jobs

    monkeypatch.setattr(jobs, "_reconcile_jobs", lambda: None)
    monkeypatch.setattr(jobs, "_load_jobs", lambda: [{
        "id": "job-1", "status": "task_delivery_failed", "exit_code": 0,
    }])
    result = capability_sweep._await_calibration_job({
        "job_id": "job-1", "status": "running", "output": "some output", "cost_usd": 0.1,
    })
    assert result["status"] == "task_delivery_failed"


@pytest.mark.parametrize("status", ["task_delivery_failed", "failed_noop_denied", "running", "timeout"])
def test_sweep_does_not_score_failed_or_unsettled_executor(monkeypatch, tmp_path, status):
    from synlynk import capability_sweep

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", lambda *a, **k: {
        "job_id": "job-1", "status": status, "exit_code": 0, "output": "code"
    })
    monkeypatch.setattr(capability_sweep, "_verify_calibration_result", lambda *a, **k: pytest.fail("scored failed job"))
    with pytest.raises(RuntimeError, match="job-1"):
        capability_sweep._run_sweep({"codex": ["model"]}, ["PROG"], story_id="story-1")


def test_sweep_does_not_dispatch_verifier_after_executor_exhausts_cap(monkeypatch):
    from synlynk import capability_sweep

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", lambda *a, **k: {
        "job_id": "job-1", "status": "completed", "exit_code": 0, "cost_usd": 1.0,
    })
    monkeypatch.setattr(capability_sweep, "_verify_calibration_result", lambda *a, **k: pytest.fail("over-cap verifier dispatched"))
    assert capability_sweep._run_sweep({"codex": ["model"]}, ["PROG"], cost_cap=1.0, story_id="story-1") is False


def test_seed_from_baseline_only_when_ledger_empty(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    import synlynk as sl
    from synlynk.capability_sweep import _seed_capability_ledger_from_baseline

    baseline_path = os.path.join(os.path.dirname(sl.__file__), "capability_baseline.json")
    with open(baseline_path) as f:
        baseline = json.load(f)
    assert isinstance(baseline, list)
    assert len(baseline) > 0
    for row in baseline:
        assert row["signal_source"] == "baseline_seed"
        assert row["sample_count"] in (3, 4, 5)

    conn = sl._get_db()
    before = conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone()[0]
    _seed_capability_ledger_from_baseline(conn)
    after = conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone()[0]
    assert after > before

    _seed_capability_ledger_from_baseline(conn)
    after_second = conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone()[0]
    assert after_second == after
    conn.close()


def test_baseline_seed_routes_default_tagged_story(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    import synlynk as sl
    from synlynk.capability_sweep import _seed_capability_ledger_from_baseline
    from synlynk.jobs import _capability_candidates_for_story

    conn = sl._get_db()
    _seed_capability_ledger_from_baseline(conn)

    candidates = _capability_candidates_for_story(conn, "backend", "platform", "unknown", "build")
    conn.close()

    assert candidates, "seeded baseline rows must be visible to real cold-start routing"
    agents_seen = {row[0] for row in candidates}
    assert "codex" in agents_seen or "grok" in agents_seen


def test_capability_baseline_json_ships_inside_package():
    import synlynk.capability_sweep as cs_module

    baseline_path = os.path.join(os.path.dirname(cs_module.__file__), "capability_baseline.json")
    assert os.path.exists(baseline_path), (
        "capability_baseline.json must live inside the synlynk/ package directory "
        "so it is included in package-data and ships with pip/pipx installs"
    )
    with open(baseline_path) as f:
        rows = json.load(f)
    assert isinstance(rows, list) and len(rows) > 0


def test_run_sweep_writes_baseline_seed_rows_with_independent_verifier(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    import synlynk as sl
    from synlynk.capability_sweep import _run_sweep

    calls = []

    def fake_dispatch(agent, task, **kwargs):
        assert kwargs["story_id"] == "story-1"
        calls.append((agent, task))
        return {"exit_code": 0, "output": "task complete", "agent": agent}

    def fake_verify(verifier_agent, executor_agent, model, skill, executor_output, story_id=None):
        assert verifier_agent != executor_agent
        assert story_id == "story-1"
        return {"quality": 8.0, "correct": True, "quality_verified": True}

    monkeypatch.setattr("synlynk.capability_sweep._dispatch_calibration_task", fake_dispatch)
    monkeypatch.setattr("synlynk.capability_sweep._verify_calibration_result", fake_verify)

    discovered = {"codex": ["gpt-5-codex"], "agy": ["gemini-2.5-pro"]}
    _run_sweep(discovered, ["PROG"], story_id="story-1")

    conn = sl._get_db()
    rows = conn.execute(
        "SELECT agent, signal_source, quality FROM capability_ratings WHERE signal_source='baseline_seed'"
    ).fetchall()
    conn.close()

    assert len(rows) >= 2
    for agent, signal_source, quality in rows:
        assert signal_source == "baseline_seed"
        assert quality == 8.0


def test_pick_verifier_harness_is_not_executor(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    from synlynk.capability_sweep import _pick_verifier_harness

    verifier = _pick_verifier_harness(
        executor_harness="codex", available_harnesses=["codex", "agy", "grok"]
    )
    assert verifier != "codex"
    assert verifier in ("agy", "grok")


def test_pick_verifier_harness_grok_selects_codex():
    from synlynk.capability_sweep import _pick_verifier_harness

    available = ["claude", "codex", "agy", "grok"]
    verifier = _pick_verifier_harness("grok", available)
    assert verifier == "codex"


def test_pick_verifier_harness_respects_env_override(monkeypatch):
    from synlynk.capability_sweep import _pick_verifier_harness

    available = ["claude", "codex", "agy", "grok"]
    monkeypatch.setenv("SYNLYNK_VERIFIER_HARNESS", "agy")
    verifier = _pick_verifier_harness("codex", available)
    assert verifier == "agy"



def test_verify_calibration_result_marks_verified_on_valid_meta(monkeypatch):
    from synlynk import capability_sweep

    monkeypatch.setattr(
        capability_sweep, "_dispatch_calibration_task",
        lambda verifier, task, **kwargs: {
            "output": "# synlynk-meta\nquality=7\ncorrect=true\n"
        },
    )

    verdict = capability_sweep._verify_calibration_result(
        "codex", "agy", "gemini-2.5-pro", "PROG", {"output": "some code"}
    )

    assert verdict == {"quality": 7.0, "correct": True, "quality_verified": True, "cost_usd": 0.0}


def test_verify_calibration_result_falls_back_and_warns_on_unparseable_output(monkeypatch, capsys):
    from synlynk import capability_sweep

    monkeypatch.setattr(
        capability_sweep, "_dispatch_calibration_task",
        lambda verifier, task, **kwargs: {"output": "I reviewed it, looks fine."},
    )

    verdict = capability_sweep._verify_calibration_result(
        "codex", "agy", "gemini-2.5-pro", "PROG", {"output": "some code"}
    )

    assert verdict == {"quality": 5.0, "correct": True, "quality_verified": False, "cost_usd": 0.0}
    captured = capsys.readouterr()
    assert "WARNING" in captured.err
    assert "codex" in captured.err
    assert "agy" in captured.err
    assert "I reviewed it, looks fine." in captured.err


def test_calibration_pool_has_all_role_difficulty_combinations(tmp_path, monkeypatch):
    from synlynk import db
    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    roles = ("pm", "architect", "tpm", "dev", "designer", "qa", "marketing", "synlynk-bot")
    difficulties = ("basic", "intermediate", "advanced")
    rows = conn.execute("SELECT role, difficulty FROM capability_calibration_tasks").fetchall()
    present = {(r, d) for r, d in rows}
    missing = [(r, d) for r in roles for d in difficulties if (r, d) not in present]
    assert not missing, f"missing calibration tasks for: {missing}"


def test_sweep_for_harness_model_writes_calibration_result(tmp_path, monkeypatch):
    from synlynk import db, capability_sweep

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: conn)
    monkeypatch.setattr(
        capability_sweep, "_dispatch_calibration_task",
        lambda agent, task, **kwargs: {"output": "example output"},
    )
    monkeypatch.setattr(
        capability_sweep, "_verify_calibration_result",
        lambda verifier_agent, executor_agent, model, skill, executor_output: {
            "quality": 8.0, "correct": True, "quality_verified": True,
        },
    )
    monkeypatch.setattr(capability_sweep, "_pick_verifier_agent", lambda executor, available: "codex")

    capability_sweep.cmd_capability_sweep_for_harness_model("agy", "gemini-3-pro")

    rows = conn.execute(
        "SELECT harness_name, model_id, score FROM capability_calibration_results WHERE harness_name='agy'"
    ).fetchall()
    assert len(rows) >= 1
    assert all(r[2] == 0.8 for r in rows)  # quality 8.0 normalized to a 0-1 score


def test_sweep_for_harness_model_dispatches_selected_model(tmp_path, monkeypatch):
    from synlynk import db, capability_sweep

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: conn)
    calls = []

    def fake_dispatch(agent, task, **kwargs):
        calls.append((agent, kwargs))
        return {"output": "example output"}

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", fake_dispatch)
    monkeypatch.setattr(
        capability_sweep,
        "_verify_calibration_result",
        lambda *args: {"quality": 8.0, "correct": True, "quality_verified": True},
    )
    monkeypatch.setattr(capability_sweep, "_pick_verifier_agent", lambda *args: "codex")

    capability_sweep.cmd_capability_sweep_for_harness_model("agy", "gemini-specific")

    assert calls
    agent, kwargs = calls[0]
    assert agent == "agy"
    assert kwargs["model"] == "gemini-specific"
    assert kwargs["db_conn"] is conn


def test_sweep_for_harness_model_persists_quality_verified_false_on_fallback(tmp_path, monkeypatch):
    from synlynk import db, capability_sweep

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: conn)
    monkeypatch.setattr(
        capability_sweep, "_dispatch_calibration_task",
        lambda agent, task, **kwargs: {"output": "example output"},
    )
    monkeypatch.setattr(
        capability_sweep, "_verify_calibration_result",
        lambda verifier_agent, executor_agent, model, skill, executor_output: {
            "quality": 5.0, "correct": True, "quality_verified": False,
        },
    )
    monkeypatch.setattr(capability_sweep, "_pick_verifier_agent", lambda executor, available: "codex")

    capability_sweep.cmd_capability_sweep_for_harness_model("agy", "gemini-3-pro")

    rows = conn.execute(
        "SELECT quality_verified FROM capability_calibration_results WHERE harness_name='agy'"
    ).fetchall()
    assert len(rows) >= 1
    assert all(r[0] == 0 for r in rows)


def test_run_sweep_persists_quality_verified_true_on_real_verdict(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    import synlynk as sl
    from synlynk.capability_sweep import _run_sweep

    monkeypatch.setattr(
        "synlynk.capability_sweep._dispatch_calibration_task",
        lambda agent, task, **kwargs: {"exit_code": 0, "output": "task complete", "agent": agent},
    )
    monkeypatch.setattr(
        "synlynk.capability_sweep._verify_calibration_result",
        lambda verifier_agent, executor_agent, model, skill, executor_output: {
            "quality": 8.0, "correct": True, "quality_verified": True,
        },
    )

    discovered = {"codex": ["gpt-5-codex"], "agy": ["gemini-2.5-pro"]}
    _run_sweep(discovered, ["PROG"])

    conn = sl._get_db()
    rows = conn.execute(
        "SELECT quality_verified FROM capability_ratings WHERE signal_source='baseline_seed'"
    ).fetchall()
    conn.close()

    assert len(rows) >= 2
    assert all(r[0] == 1 for r in rows)


def test_dispatch_calibration_task_passes_model_to_dispatch_agent(monkeypatch):
    from synlynk import capability_sweep

    calls = []

    def fake_dispatch(agent, task, **kwargs):
        calls.append((agent, task, kwargs))
        return {"output": "ok"}

    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", fake_dispatch)
    monkeypatch.setattr("synlynk.governs_gate.story_governs_linkage", lambda conn, story_id: {"linked": True})
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: object())

    capability_sweep._dispatch_calibration_task(
        "agy", "calibrate", model="gemini-specific", story_id="story-1"
    )

    assert calls == [
        (
            "agy",
            "calibrate",
            {"model": "gemini-specific", "story_id": "story-1", "pin_harness": True, "_startup_failover": False},
        )
    ]


def test_calibration_dispatch_rejects_missing_story_without_dispatch(monkeypatch):
    from synlynk import capability_sweep

    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *a, **kw: pytest.fail("dispatched"))
    with pytest.raises(RuntimeError, match="GOVERNS story"):
        capability_sweep._dispatch_calibration_task("codex", "calibrate")


def test_calibration_dispatch_keeps_preflight_and_permissions(monkeypatch):
    from synlynk import capability_sweep

    monkeypatch.setattr("synlynk.governs_gate.story_governs_linkage", lambda conn, story_id: {"linked": True})
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: object())
    calls = []
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *a, **kw: calls.append(kw) or {"output": "ok"})
    capability_sweep._dispatch_calibration_task("grok", "calibrate", story_id="story-1")
    assert calls[0]["story_id"] == "story-1"
    assert not calls[0].get("skip_preflight", False)
    assert not calls[0].get("skip_permissions", False)


def test_calibration_dispatch_rejects_unlinked_story(monkeypatch):
    import sqlite3
    from synlynk import capability_sweep

    conn = sqlite3.connect(":memory:")
    conn.execute("create table stories (story_id text, goal_id text)")
    conn.execute("insert into stories values ('story-1', NULL)")
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *a, **kw: pytest.fail("dispatched"))
    with pytest.raises(RuntimeError, match="GOVERNS story"):
        capability_sweep._dispatch_calibration_task("codex", "calibrate", story_id="story-1", db_conn=conn)


@pytest.mark.parametrize("flag", ["force_agent", "skip_preflight", "skip_permissions"])
def test_calibration_dispatch_rejects_preflight_bypasses(monkeypatch, flag):
    from synlynk import capability_sweep

    monkeypatch.setattr("synlynk.governs_gate.story_governs_linkage", lambda conn, story_id: {"linked": True})
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: object())
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *a, **kw: pytest.fail("dispatched"))
    with pytest.raises(RuntimeError, match="cannot bypass"):
        capability_sweep._dispatch_calibration_task("codex", "calibrate", story_id="story-1", **{flag: True})


def test_calibration_verifier_receives_story(monkeypatch):
    from synlynk import capability_sweep

    calls = []
    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", lambda *a, **kw: calls.append(kw) or {"output": ""})
    capability_sweep._verify_calibration_result("agy", "codex", "model", "PROG", {"output": "ok"}, story_id="story-1")
    assert calls[0]["story_id"] == "story-1"


def test_calibration_rejects_rerouted_output(monkeypatch):
    from synlynk import capability_sweep

    monkeypatch.setattr("synlynk.governs_gate.story_governs_linkage", lambda conn, story_id: {"linked": True})
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: object())
    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *a, **kw: {"agent": "agy", "output": "ok"})
    with pytest.raises(RuntimeError, match="not requested harness"):
        capability_sweep._dispatch_calibration_task("codex", "calibrate", story_id="story-1")


def test_dispatch_calibration_task_awaits_async_job_and_captures_output(tmp_path, monkeypatch):
    """Issue #2350: dispatch_agent returns an async job with pid and log_file, but NO 'output' key.
    _dispatch_calibration_task must await the job and populate 'output' from the log file.
    """
    from synlynk import capability_sweep

    log_file = tmp_path / "job-123.log"
    log_file.write_text("def hello():\n    return 'world'\n", encoding="utf-8")

    # Real dispatch_agent return: status running, pid, log_file, NO 'output'
    raw_job = {
        "job_id": "job-123",
        "agent": "codex",
        "status": "running",
        "pid": 11111,
        "log_file": str(log_file),
    }

    monkeypatch.setattr("synlynk.dispatch.dispatch_agent", lambda *a, **kw: dict(raw_job))
    monkeypatch.setattr("synlynk.governs_gate.story_governs_linkage", lambda conn, story_id: {"linked": True})
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: object())
    # Mock PID check so process appears immediately finished
    monkeypatch.setattr("os.kill", lambda pid, sig: None if sig != 0 else (_ for _ in ()).throw(ProcessLookupError()))

    reconciled = []
    monkeypatch.setattr("synlynk.jobs._reconcile_jobs", lambda: reconciled.append(True))

    result = capability_sweep._dispatch_calibration_task("codex", "write a hello function", story_id="story-1")

    assert "output" in result, "dispatch_calibration_task must populate 'output' key"
    assert "def hello():" in result["output"]
    assert reconciled, "_reconcile_jobs must be called after job process exits"


def test_verify_calibration_result_captures_real_verifier_meta_from_log(tmp_path, monkeypatch):
    """Issue #2350: When executor and verifier run, verifier must receive executor's output,
    and verifier's '# synlynk-meta' block in log file must be parsed into quality_verified=True.
    """
    from synlynk import capability_sweep

    executor_log = tmp_path / "executor.log"
    executor_log.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    verifier_log = tmp_path / "verifier.log"
    verifier_log.write_text(
        "The implementation is correct.\n\n# synlynk-meta\nquality=9.2\ncorrect=true\n",
        encoding="utf-8",
    )

    dispatched_tasks = []

    def fake_dispatch_task(harness, task, **kwargs):
        dispatched_tasks.append((harness, task))
        if "Review this" in task:
            return {
                "job_id": "job-verifier",
                "output": verifier_log.read_text(encoding="utf-8"),
                "status": "completed",
                "exit_code": 0,
            }
        return {
            "job_id": "job-executor",
            "output": executor_log.read_text(encoding="utf-8"),
            "status": "completed",
        }

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", fake_dispatch_task)

    executor_output = {"job_id": "job-executor", "output": executor_log.read_text(encoding="utf-8")}
    verdict = capability_sweep._verify_calibration_result(
        verifier_harness="claude",
        executor_harness="codex",
        model="gpt-5-codex",
        skill="PROG",
        executor_output=executor_output,
    )

    assert verdict["quality_verified"] is True
    assert verdict["quality"] == 9.2
    assert verdict["correct"] is True
    # Ensure the verifier task prompt actually contained the executor output!
    assert any("def add(a, b):" in t[1] for t in dispatched_tasks)


def test_await_calibration_job_handles_timeout(tmp_path, monkeypatch):
    import signal
    from synlynk import capability_sweep

    log_file = tmp_path / "timeout.log"
    log_file.write_text("partial output before hang", encoding="utf-8")

    job = {
        "job_id": "job-timeout",
        "agent": "grok",
        "status": "running",
        "pid": 55555,
        "log_file": str(log_file),
    }

    killed_signals = []

    def fake_kill(pid, sig):
        if sig != 0:
            killed_signals.append((pid, sig))
        return None

    monkeypatch.setattr("os.kill", fake_kill)
    cur_time = [100.0]
    monkeypatch.setattr("time.time", lambda: cur_time[0])

    def fake_sleep(secs):
        cur_time[0] += 200.0

    monkeypatch.setattr("time.sleep", fake_sleep)

    result = capability_sweep._await_calibration_job(job, timeout_s=10)

    assert result["status"] == "timeout"
    assert result["output"] == "partial output before hang"
    assert any(sig == signal.SIGTERM for _, sig in killed_signals)


def test_await_calibration_job_uses_recorded_base_sha_not_live_merge_base(tmp_path):
    """gh:#2567 — dispatching a calibration job from a feature branch ahead of
    origin/main must not leak that branch's own prior commits into the job's
    reconstructed output. The job's own recorded base_sha (its real fork point)
    must be used as the diff base, not a live merge-base recompute against
    origin/main/main, which resolves to the wrong (earlier) commit in this case.
    """
    import subprocess

    from synlynk import capability_sweep

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
    (repo / "base.txt").write_text("base\n")
    subprocess.run(["git", "add", "base.txt"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "base commit"], cwd=repo, check=True, capture_output=True)

    # Simulate the dispatching process's own feature branch, ahead of main with
    # its own unrelated, already-committed work (e.g. the #2553 work in the real
    # incident).
    subprocess.run(["git", "checkout", "-b", "parent-feature"], cwd=repo, check=True, capture_output=True)
    (repo / "parent_change.txt").write_text("parent feature work\n")
    subprocess.run(["git", "add", "parent_change.txt"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "parent feature change"], cwd=repo, check=True, capture_output=True)
    parent_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()

    # The calibration job's own worktree, forked from the parent feature branch
    # (not from main) — mirrors how a nested dispatch worktree is actually created.
    job_dir = tmp_path / "job-worktree"
    subprocess.run(
        ["git", "worktree", "add", str(job_dir), "-b", "dispatch/job-xyz", "parent-feature"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    (job_dir / "job_change.txt").write_text("the job's own work\n")
    subprocess.run(["git", "add", "job_change.txt"], cwd=job_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "job's own change"], cwd=job_dir, check=True, capture_output=True)

    job = {
        "job_id": "job-xyz",
        "status": "completed",
        "pid": None,
        "log_file": None,
        "worktree_path": str(job_dir),
        "base_sha": parent_sha,
    }

    result = capability_sweep._await_calibration_job(job, timeout_s=10)

    assert "job_change.txt" in result["output"]
    assert "parent_change.txt" not in result["output"], (
        "reconstructed output must not leak the dispatching branch's own prior "
        "commits (gh:#2567)"
    )


def test_run_sweep_passes_model_to_dispatch_calibration_task(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    from synlynk.capability_sweep import _run_sweep

    dispatched_calls = []

    def fake_dispatch(harness, task, **kwargs):
        dispatched_calls.append((harness, task, kwargs))
        return {"output": "ok", "status": "completed"}

    monkeypatch.setattr("synlynk.capability_sweep._dispatch_calibration_task", fake_dispatch)
    monkeypatch.setattr(
        "synlynk.capability_sweep._verify_calibration_result",
        lambda *args, **kwargs: {"quality": 9.0, "correct": True, "quality_verified": True},
    )

    discovered = {"codex": ["gpt-5-codex", "gpt-5.4-mini"]}
    _run_sweep(discovered, ["PROG"])

    assert len(dispatched_calls) == 2
    assert dispatched_calls[0][2].get("model") == "gpt-5-codex"
    assert dispatched_calls[1][2].get("model") == "gpt-5.4-mini"


def test_run_sweep_enforces_running_cost_cap_across_combinations(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    from synlynk.capability_sweep import _run_sweep

    dispatched_calls = []

    def fake_dispatch(harness, task, **kwargs):
        dispatched_calls.append((harness, kwargs["model"]))
        return {"output": "ok", "cost_usd": 0.60, "status": "completed"}

    monkeypatch.setattr("synlynk.capability_sweep._dispatch_calibration_task", fake_dispatch)
    monkeypatch.setattr(
        "synlynk.capability_sweep._verify_calibration_result",
        lambda *args, **kwargs: {"quality": 9.0, "correct": True, "quality_verified": True},
    )

    _run_sweep(
        {"grok": ["grok-build"], "muse": ["muse-spark-1.3"]},
        ["PROG", "TEST"],
        cost_cap=1.0,
    )

    assert len(dispatched_calls) == 2


def test_run_sweep_checks_cap_before_dispatch_and_includes_verifier_cost(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    from synlynk import capability_sweep

    calls = []

    def fake_dispatch(harness, task, **kwargs):
        calls.append(harness)
        return {"output": "ok", "cost_usd": 0.40}

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", fake_dispatch)
    monkeypatch.setattr(
        capability_sweep,
        "_verify_calibration_result",
        lambda *args: {"quality": 8.0, "correct": True, "quality_verified": True, "cost_usd": 0.40},
    )

    capability_sweep._run_sweep({"grok": ["grok-build"]}, ["PROG", "TEST"], cost_cap=0.80)

    assert calls == ["grok"]


def test_run_sweep_zero_cap_dispatches_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs(".synlynk", exist_ok=True)
    from synlynk import capability_sweep

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", lambda *a, **k: pytest.fail("dispatched"))
    capability_sweep._run_sweep({"grok": ["grok-build"]}, ["PROG"], cost_cap=0.0)


def test_extract_task_cost_reads_reconciled_cost_entry(tmp_path, monkeypatch):
    from synlynk import capability_sweep

    class Conn:
        def execute(self, query, params):
            assert "cost_entries_effective" in query
            assert params == ("job-1",)
            return self

        def fetchone(self):
            return (1.25,)

        def close(self):
            pass

    monkeypatch.setattr(capability_sweep, "_get_db", lambda: Conn())
    monkeypatch.setattr("synlynk.jobs._reconcile_jobs", lambda: None)
    monkeypatch.setattr("synlynk.jobs._read_job_log", lambda path: "result")

    result = capability_sweep._await_calibration_job({"job_id": "job-1"})

    assert result["cost_usd"] == 1.25


def test_harness_model_sweep_treats_none_cap_as_unlimited(tmp_path, monkeypatch):
    from synlynk import db, capability_sweep

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    monkeypatch.setattr(capability_sweep, "_get_db", lambda: conn)
    monkeypatch.setattr("synlynk.load_config", lambda: {"capability_sweep": {"cost_cap_usd": None}})
    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", lambda *a, **k: {"output": "ok", "cost_usd": 0.1})
    monkeypatch.setattr(capability_sweep, "_verify_calibration_result", lambda *a: {"quality": 8.0, "quality_verified": True, "cost_usd": 0.1})
    monkeypatch.setattr(capability_sweep, "_pick_verifier_agent", lambda *a: "codex")

    capability_sweep.cmd_capability_sweep_for_harness_model("agy", "gemini-specific", conn=conn)


def test_harness_model_sweep_does_not_score_failed_executor(tmp_path, monkeypatch):
    from synlynk import db, capability_sweep

    monkeypatch.setenv("SYNLYNK_STATE_DB_PATH", str(tmp_path / "state.db"))
    conn = db._get_db()
    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", lambda *a, **k: {
        "job_id": "job-failed", "status": "task_delivery_failed", "exit_code": 0,
    })
    monkeypatch.setattr(capability_sweep, "_verify_calibration_result", lambda *a, **k: pytest.fail("scored failed job"))
    with pytest.raises(RuntimeError, match="job-failed"):
        capability_sweep.cmd_capability_sweep_for_harness_model("agy", "model", conn=conn)


def test_cmd_capability_sweep_filters_by_harness(tmp_path, monkeypatch):
    from synlynk import capability_sweep

    swept = []
    monkeypatch.setattr(
        capability_sweep, "_discover_models",
        lambda: {"codex": ["gpt-5-codex"], "claude": ["claude-sonnet-5"], "agy": ["gemini-pro"]},
    )
    monkeypatch.setattr(
        capability_sweep, "_run_sweep",
        lambda discovered, skills, **kwargs: swept.append((discovered, kwargs["cost_cap"])),
    )
    monkeypatch.setattr(
        "synlynk.capability_watch.mark_capability_sweep_run",
        lambda db: None,
    )

    capability_sweep.cmd_capability_sweep(harness="codex")

    assert len(swept) == 1
    assert list(swept[0][0].keys()) == ["codex"]
    assert swept[0][1] == 10.0


def test_discover_models_prefers_active_db_models_over_fallback(tmp_path, monkeypatch):
    import synlynk as sl
    from synlynk import capability_sweep

    conn = sl._get_db()
    # Insert an active model for codex
    conn.execute(
        "INSERT OR REPLACE INTO harness_models "
        "(harness_name, model_id, first_seen_at, last_seen_at, status, provider, discovered_at) "
        "VALUES ('codex', 'gpt-5.6-terra', '2026-10-18', '2026-10-18', 'active', 'native', '2026-10-18')"
    )
    conn.commit()

    discovered = capability_sweep._discover_models(conn=conn)
    assert "codex" in discovered
    assert "gpt-5.6-terra" in discovered["codex"]
    # Legacy hardcoded fallback should NOT be chosen when active models exist in DB
    assert "gpt-5-codex" not in discovered["codex"]


def test_verify_calibration_result_passes_qa_role_and_non_gh_write(monkeypatch):
    from synlynk import capability_sweep

    captured_kwargs = {}

    def fake_dispatch(harness, task, **kwargs):
        captured_kwargs.update(kwargs)
        return {"output": "# synlynk-meta\nquality=8.5\ncorrect=true"}

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", fake_dispatch)

    res = capability_sweep._verify_calibration_result(
        "claude", "codex", "gpt-5.6-terra", "PROG",
        {"output": "Output mentioning gh pr review in log text"}
    )

    assert res["quality"] == 8.5
    assert res["quality_verified"] is True
    assert captured_kwargs.get("role") == "qa"
    assert captured_kwargs.get("requires_gh_write") is False


def test_extract_verifier_meta_handles_json_structured_output():
    import json
    from synlynk.costs import extract_verifier_meta

    payload = json.dumps({"result": "Analysis done.\n# synlynk-meta\nquality=9.2\ncorrect=true"})
    meta = extract_verifier_meta(payload)
    assert meta is not None
    assert meta["quality"] == 9.2
    assert meta["correct"] is True


def test_extract_verifier_meta_colon_and_bullets():
    from synlynk.costs import extract_verifier_meta

    text = """
    Here is my assessment:
    # synlynk-meta
    - quality: 8.7
    * correct: true
    """
    meta = extract_verifier_meta(text)
    assert meta is not None
    assert meta["quality"] == 8.7
    assert meta["correct"] is True


def test_extract_log_text_unpacks_json_result():
    import json
    from synlynk.capability_sweep import _extract_log_text

    payload = json.dumps({"result": "Hello from model", "cost": 0.05})
    assert _extract_log_text(payload) == "Hello from model"


def test_verify_calibration_prompt_instructs_no_filesystem_check(monkeypatch):
    from synlynk import capability_sweep

    captured_task = {}

    def fake_dispatch(harness, task, **kwargs):
        captured_task["task"] = task
        return {"output": "# synlynk-meta\nquality=9.0\ncorrect=true"}

    monkeypatch.setattr(capability_sweep, "_dispatch_calibration_task", fake_dispatch)

    res = capability_sweep._verify_calibration_result(
        "claude", "codex", "gpt-5.6-terra", "PROG",
        {"output": "Some code diff"}
    )
    assert res["quality"] == 9.0
    assert "DO NOT inspect your local filesystem" in captured_task["task"]
    assert "isolated worktree" in captured_task["task"]








