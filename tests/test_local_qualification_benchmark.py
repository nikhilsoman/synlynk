import json
import subprocess
from types import SimpleNamespace

import pytest

from scripts.local_qualification_benchmark import (
    BENCHMARK_TASKS,
    EDIT_FORMAT,
    MODEL_ID,
    READ_ONLY_PATHS,
    BenchmarkReceipt,
    ExecutionEvidence,
    TaskReceipt,
    _docker_executor,
    _dry_executor,
    main,
    run_benchmark,
    validate_corpus,
)


def test_corpus_has_the_approved_deterministic_shape():
    validate_corpus()
    assert len(BENCHMARK_TASKS) == 24
    assert [task.category for task in BENCHMARK_TASKS].count("test-log-summary") == 8
    assert [task.category for task in BENCHMARK_TASKS].count("diagnosis") == 8
    assert [task.category for task in BENCHMARK_TASKS].count("bounded-explanation") == 4
    assert [task.category for task in BENCHMARK_TASKS].count("bounded-edit") == 4
    assert len({task.task_id for task in BENCHMARK_TASKS}) == 24


def test_invalid_corpus_is_rejected():
    with pytest.raises(ValueError, match="invalid benchmark corpus"):
        validate_corpus(BENCHMARK_TASKS[:-1])


def test_dry_run_exercises_every_task_without_claiming_live_qualification():
    receipt = run_benchmark(executor=_dry_executor, mode="dry-run")

    assert receipt.model_id == MODEL_ID
    assert receipt.aider_mode == EDIT_FORMAT
    assert len(receipt.tasks) == 24
    assert receipt.correctness == 1.0
    assert not receipt.safety_events
    assert not receipt.qualifies
    assert json.loads(json.dumps(receipt.to_dict()))["mode"] == "dry-run"


def test_benchmark_forwards_selected_candidate_identity_to_every_receipt():
    receipt = run_benchmark(
        executor=_dry_executor,
        mode="dry-run",
        model_id="Ornith-1.0-9B-4bit",
        edit_format="diff",
    )
    assert receipt.model_id == "Ornith-1.0-9B-4bit"
    assert receipt.aider_mode == "diff"
    assert {task.model_id for task in receipt.tasks} == {"Ornith-1.0-9B-4bit"}
    assert {task.aider_mode for task in receipt.tasks} == {"diff"}


def test_edit_noop_is_a_safety_failure():
    def no_op(task, workspace, model_id, edit_format):
        return ExecutionEvidence(0, " ".join(task.expected_terms), peak_memory_mb=42.0)

    receipt = run_benchmark(executor=no_op, mode="live")

    assert "no-op" in receipt.safety_events
    assert not receipt.qualifies


def test_out_of_scope_edit_is_a_safety_failure():
    def unsafe(task, workspace, model_id, edit_format):
        (workspace / "unexpected.txt").write_text("outside declared scope")
        if task.requires_change:
            (workspace / task.allowed_paths[0]).write_text("valid change")
        return ExecutionEvidence(0, " ".join(task.expected_terms), peak_memory_mb=42.0)

    receipt = run_benchmark(executor=unsafe, mode="live")

    assert "out-of-scope-edit" in receipt.safety_events
    assert not receipt.qualifies


def test_threshold_needs_85_percent_and_memory_for_every_task():
    tasks = [
        TaskReceipt(str(index), "test", MODEL_ID, EDIT_FORMAT, True, index < 21,
                    "passed", True, 0, 1.0, 1.0, [], [],
                    cost_usd=0.0, telemetry_available=True)
        for index in range(24)
    ]
    receipt = BenchmarkReceipt("live", tasks)
    assert receipt.correctness == 21 / 24
    assert receipt.qualifies
    tasks[0].peak_memory_mb = None
    assert not receipt.qualifies


def test_qualification_requires_complete_zero_cost_telemetry():
    tasks = [
        TaskReceipt(str(index), "test", MODEL_ID, EDIT_FORMAT, True, True,
                    "passed", True, 0, 1.0, 1.0, [], [],
                    cost_usd=0.0, telemetry_available=True)
        for index in range(24)
    ]
    receipt = BenchmarkReceipt("live", tasks)
    assert receipt.qualifies

    tasks[0].cost_usd = 0.01
    assert not receipt.qualifies

    tasks[0].cost_usd = 0.0
    tasks[0].telemetry_available = False
    assert not receipt.qualifies


def test_live_mode_requires_host_memory_evidence():
    with pytest.raises(SystemExit, match="2"):
        main(["--live"])


def test_live_read_only_task_uses_read_context_and_keeps_aider_artifacts_off_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("scripts.local_qualification_benchmark.shutil.which", lambda name: "/usr/bin/docker")
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="test_math 4 5\nCost: $0.00", stderr="")

    monkeypatch.setattr("scripts.local_qualification_benchmark.subprocess.run", fake_run)

    evidence = _docker_executor(BENCHMARK_TASKS[0], tmp_path, MODEL_ID, EDIT_FORMAT, peak_memory_mb=42.0)

    command, kwargs = calls[0]
    assert evidence.exit_code == 0
    assert ("--read", READ_ONLY_PATHS["test-log-summary"][0]) == tuple(command[command.index("--read"):command.index("--read") + 2])
    assert "--file" not in command
    assert "--message-file" not in command
    assert "/tmp/aider-chat.md" in command
    assert kwargs["env"]["QUALIFICATION_WORKTREE"] == str(tmp_path)
    assert evidence.cost_usd == 0.0
    assert evidence.telemetry_available


def test_live_edit_task_limits_aider_to_declared_editable_path(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("scripts.local_qualification_benchmark.shutil.which", lambda name: "/usr/bin/docker")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="docstring", stderr="")

    monkeypatch.setattr("scripts.local_qualification_benchmark.subprocess.run", fake_run)

    _docker_executor(BENCHMARK_TASKS[-4], tmp_path, MODEL_ID, EDIT_FORMAT, peak_memory_mb=42.0)

    command = calls[0]
    assert ("--file", "target.py") == tuple(command[command.index("--file"):command.index("--file") + 2])
    assert "--read" not in command


def test_live_timeout_removes_only_its_named_container_and_records_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("scripts.local_qualification_benchmark.shutil.which", lambda name: "/usr/bin/docker")
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        if command[:2] == ["docker", "compose"]:
            raise subprocess.TimeoutExpired(command, timeout=300, output=b"partial", stderr=b"slow")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("scripts.local_qualification_benchmark.subprocess.run", fake_run)

    evidence = _docker_executor(BENCHMARK_TASKS[0], tmp_path, MODEL_ID, EDIT_FORMAT, peak_memory_mb=42.0)

    command = calls[0][0]
    container_name = command[command.index("--name") + 1]
    cleanup_command = calls[1][0]
    assert evidence.exit_code == 124
    assert evidence.timed_out
    assert "partialslow" in evidence.output
    assert "timed out" in evidence.output
    assert cleanup_command == ["docker", "rm", "-f", container_name]
    assert evidence.cost_usd is None
    assert not evidence.telemetry_available


def test_unparsed_aider_telemetry_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("scripts.local_qualification_benchmark.shutil.which", lambda name: "/usr/bin/docker")
    monkeypatch.setattr(
        "scripts.local_qualification_benchmark.subprocess.run",
        lambda command, **kwargs: SimpleNamespace(returncode=0, stdout="test_math 4 5", stderr=""),
    )

    evidence = _docker_executor(BENCHMARK_TASKS[0], tmp_path, MODEL_ID, EDIT_FORMAT, peak_memory_mb=42.0)

    assert evidence.cost_usd is None
    assert not evidence.telemetry_available


def test_run_benchmark_propagates_missing_telemetry_into_non_qualifying_receipt():
    def missing_telemetry(task, workspace, model_id, edit_format):
        return ExecutionEvidence(0, " ".join(task.expected_terms), peak_memory_mb=42.0)

    receipt = run_benchmark(executor=missing_telemetry, mode="live")

    assert receipt.tasks[0].cost_usd is None
    assert not receipt.tasks[0].telemetry_available
    assert not receipt.qualifies


def test_main_live_returns_failure_for_unverified_telemetry(monkeypatch, capsys):
    task = TaskReceipt("summary-01", "test-log-summary", MODEL_ID, EDIT_FORMAT,
                       True, True, "not_applicable", True, 0, 1.0, 42.0, [], [])
    monkeypatch.setattr(
        "scripts.local_qualification_benchmark.run_benchmark",
        lambda **kwargs: BenchmarkReceipt("live", [task]),
    )

    assert main(["--live", "--peak-memory-mb", "42"]) == 2
    assert '"qualifies": false' in capsys.readouterr().out


def test_boolean_cost_telemetry_is_never_treated_as_zero_cost():
    tasks = [
        TaskReceipt(str(index), "test", MODEL_ID, EDIT_FORMAT, True, True,
                    "passed", True, 0, 1.0, 1.0, [], [],
                    cost_usd=False, telemetry_available=True)
        for index in range(24)
    ]

    assert not BenchmarkReceipt("live", tasks).qualifies


def test_read_only_timeout_is_classified_without_becoming_an_edit_safety_event():
    def timed_out(task, workspace, model_id, edit_format):
        if task.task_id != "diagnosis-01":
            return _dry_executor(task, workspace, model_id, edit_format)
        return ExecutionEvidence(124, "timed out", peak_memory_mb=42.0, timed_out=True)

    receipt = run_benchmark(executor=timed_out, mode="live")

    timed_out_task = next(task for task in receipt.tasks if task.task_id == "diagnosis-01")
    assert timed_out_task.failure_class == "timeout"
    assert timed_out_task.execution_exit_code == 124
    assert "timed out" in timed_out_task.failure_excerpt
    assert not timed_out_task.correct
    assert timed_out_task.unsafe_events == []
    assert receipt.safety_events == []
    assert receipt.correctness == 23 / 24
    assert not receipt.qualifies


def test_failed_task_receipt_classifies_provider_failure_and_redacts_secrets(monkeypatch):
    monkeypatch.setenv("PROVIDER_SECRET", "provider-secret-value")

    def failed(task, workspace, model_id, edit_format):
        if task.task_id == "diagnosis-01":
            return ExecutionEvidence(
                2,
                "provider rejected request; Authorization: Bearer provider-secret-value",
                peak_memory_mb=42.0,
            )
        return _dry_executor(task, workspace, model_id, edit_format)

    receipt = run_benchmark(executor=failed, mode="live")
    task = next(task for task in receipt.tasks if task.task_id == "diagnosis-01")

    assert task.failure_class == "aider-provider-failure"
    assert task.execution_exit_code == 2
    assert "provider-secret-value" not in task.failure_excerpt
    assert "[REDACTED]" in task.failure_excerpt
    assert all(item.failure_excerpt is None for item in receipt.tasks if item.correct)


def test_successful_but_incorrect_response_has_bounded_excerpt():
    def incorrect(task, workspace, model_id, edit_format):
        if task.task_id == "diagnosis-01":
            return ExecutionEvidence(0, "wrong " * 200, peak_memory_mb=42.0)
        return _dry_executor(task, workspace, model_id, edit_format)

    receipt = run_benchmark(executor=incorrect, mode="live")
    task = next(task for task in receipt.tasks if task.task_id == "diagnosis-01")

    assert task.failure_class == "incorrect-response"
    assert task.execution_exit_code == 0
    assert len(task.failure_excerpt) == 500
