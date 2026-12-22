"""Unit tests for Invariant 2: Hard in-flight token circuit breakers & runaway worker killer."""

import os
import time
import sys
import subprocess

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from synlynk.jobs import STATUS_CIRCUIT_BREAKER_TRIPPED
from synlynk.circuit_breaker import evaluate_job_circuit_breaker
from synlynk.dispatch import _start_dispatch_circuit_breaker_watchdog
from synlynk.sentinel import _read_active_sentinel_alerts


def _codex_turn_log(input_tokens, cached_input_tokens, output_tokens, reasoning=0):
    return (
        '{"type":"turn.completed","usage":{'
        f'"input_tokens":{input_tokens},'
        f'"cached_input_tokens":{cached_input_tokens},'
        f'"output_tokens":{output_tokens},'
        f'"reasoning_output_tokens":{reasoning}'
        "}}\n"
    )


def test_zero_file_checkout_states_use_real_git(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    worktree = tmp_path / "worktree"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    (repo / "tracked.txt").write_text("base\n")
    subprocess.run(["git", "-C", str(repo), "add", "tracked.txt"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
    subprocess.run(["git", "-C", str(repo), "branch", "dispatch"], check=True)
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", str(worktree), "dispatch"], check=True)

    from synlynk.circuit_breaker import _worktree_branch_is_stable

    assert _worktree_branch_is_stable(str(worktree), "dispatch") is True
    subprocess.run(["git", "-C", str(worktree), "switch", "-q", "-c", "feature"], check=True)
    assert _worktree_branch_is_stable(str(worktree), "dispatch") is False
    branch_switch_time = time.time()
    monkeypatch.setattr("synlynk.circuit_breaker.time.time", lambda: branch_switch_time + 61)
    assert _worktree_branch_is_stable(str(worktree), "dispatch") is True
    monkeypatch.undo()
    subprocess.run(["git", "-C", str(worktree), "switch", "-q", "--detach"], check=True)
    assert _worktree_branch_is_stable(str(worktree), "dispatch") is False
    detach_time = time.time()
    monkeypatch.setattr("synlynk.circuit_breaker.time.time", lambda: detach_time + 61)
    assert _worktree_branch_is_stable(str(worktree), "dispatch") is True


def test_codex_tool_loop_cache_sum_does_not_trip_fast_tier_when_files_touched(tmp_path, monkeypatch):
    """job-fccc76c4 / job-fda2e4ef: one Codex turn summed ~1.2M input tokens,
    of which ~1.18M were cache reads of a ~50k prompt. When files are touched,
    the live prompt never approached the fast-tier limit (500k billed tokens),
    so the circuit breaker must not trip.
    """
    log_file = tmp_path / "job.log"
    log_file.write_text(_codex_turn_log(1_248_424, 1_181_440, 6_645, 2_141))
    killed = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr("synlynk.dispatch._worktree_files_touched", lambda p, b=None: ["synlynk/core.py"])

    job = {
        "id": "job-fccc76c4",
        "agent": "codex",
        "model_tier": "fast",
        "pid": 4242,
        "log_file": str(log_file),
        "worktree_path": str(tmp_path),
        "status": "running",
    }
    config = {
        "circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 15.00,
            "zero_file_token_threshold": 500_000,
            "tier_overrides": {
                "fast": {"max_job_tokens": 500_000, "max_job_cost_usd": 2.00},
            },
        }
    }
    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )
    assert res.tripped is False
    assert killed == []
    assert job["status"] == "running"
    assert res.total_tokens < 500_000
    assert res.cost_usd < 2.00


def test_codex_cached_cumulative_input_trips_zero_file(tmp_path, monkeypatch):
    """Simulates gh:#1937 / P0-8: A Codex job in a runaway tool loop accumulates
    1.2M raw input tokens (mostly cached). With 0 files touched, evaluating raw
    tokens against zero_file_token_threshold trips the breaker immediately, preventing
    unbounded context replay loops."""
    log_file = tmp_path / "job.log"
    log_file.write_text(_codex_turn_log(1_248_424, 1_181_440, 6_645, 2_141))
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    monkeypatch.setattr("synlynk.dispatch._worktree_files_touched", lambda p, b=None: [])

    job = {
        "id": "job-cache-loop-zero-file",
        "agent": "codex",
        "model_tier": "fast",
        "pid": 4242,
        "log_file": str(log_file),
        "worktree_path": str(tmp_path),
        "status": "running",
    }
    config = {
        "circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 15.00,
            "zero_file_token_threshold": 500_000,
        }
    }
    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )
    assert res.tripped is True
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED
    assert "zero-file runaway" in res.reason.lower()


def test_codex_uncached_cumulative_input_still_trips_zero_file(tmp_path, monkeypatch):
    log_file = tmp_path / "job.log"
    log_file.write_text(_codex_turn_log(600_000, 0, 100))
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    job = {
        "id": "job-real-bloat",
        "agent": "codex",
        "pid": 4243,
        "log_file": str(log_file),
        "worktree_path": str(tmp_path),
        "status": "running",
    }
    res = evaluate_job_circuit_breaker(
        job,
        config={"circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 100.0,
            "zero_file_token_threshold": 500_000,
        }},
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )
    assert res.tripped is True
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED


def test_circuit_breaker_not_tripped_under_limits(tmp_path):
    log_file = tmp_path / "normal_job.log"
    log_file.write_text("Input tokens: 500\nOutput tokens: 100\nDone work.\n")

    job = {
        "id": "job-normal-1",
        "agent": "codex",
        "pid": 12345,
        "log_file": str(log_file),
        "status": "running",
    }

    res = evaluate_job_circuit_breaker(job, config={"circuit_breaker": {"max_job_tokens": 100000, "max_job_cost_usd": 3.00}})
    assert res.tripped is False
    assert res.process_killed is False
    assert job["status"] == "running"


def test_circuit_breaker_trips_on_token_limit_breach(tmp_path, monkeypatch):
    log_file = tmp_path / "runaway_tokens.log"
    # Write token count exceeding 100,000 limit
    log_file.write_text("Input tokens: 120000\nOutput tokens: 15000\n")
    sentinel_file = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_file.parent.mkdir(parents=True, exist_ok=True)

    killed_pids = []
    def fake_kill(pid, sig):
        killed_pids.append((pid, sig))

    monkeypatch.setattr(os, "kill", fake_kill)

    job = {
        "id": "job-token-runaway",
        "agent": "codex",
        "pid": 54321,
        "pid_identity": {"start_time": "test-time"},
        "log_file": str(log_file),
        "status": "running",
    }

    config = {
        "circuit_breaker": {
            "max_job_tokens": 100000,
            "max_job_cost_usd": 5.00,
            "zero_file_token_threshold": 50000,
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(sentinel_file),
        skip_identity_check_for_test=True,
    )

    assert res.tripped is True
    assert res.process_killed is False
    assert job["process_state"] == "cleanup_unverified"
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED
    assert "token" in res.reason.lower() or "runaway" in res.reason.lower()
    assert len(killed_pids) >= 1
    assert killed_pids[0][0] == 54321

    # Verify Sentinel alert generated
    alerts = _read_active_sentinel_alerts(str(sentinel_file))
    cb_alerts = [a for a in alerts if "TOKEN_CIRCUIT_BREAKER_TRIPPED" in a.get("code", "")]
    assert len(cb_alerts) >= 1
    assert "job-token-runaway" in cb_alerts[0]["message"]


def test_circuit_breaker_trips_on_cost_limit_breach(tmp_path, monkeypatch):
    log_file = tmp_path / "expensive_runaway.log"
    # Write token counts that compute to > $2.00 cost
    log_file.write_text("Input tokens: 400000\nOutput tokens: 100000\n")
    sentinel_file = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_file.parent.mkdir(parents=True, exist_ok=True)

    killed_pids = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed_pids.append((pid, sig)))

    job = {
        "id": "job-cost-runaway",
        "agent": "claude",
        "pid": 65432,
        "log_file": str(log_file),
        "status": "running",
    }

    config = {
        "circuit_breaker": {
            "max_job_tokens": 1000000,
            "max_job_cost_usd": 1.50,
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(sentinel_file),
        skip_identity_check_for_test=True,
    )

    assert res.tripped is True
    assert res.process_killed is False
    assert job["process_state"] == "cleanup_unverified"
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED
    assert "cost" in res.reason.lower()


def test_dispatch_watchdog_kills_inflight_cost_runaway_without_daemon(tmp_path, monkeypatch):
    """A bare dispatch enforces the breaker while its child is still running."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".synlynk").mkdir()
    log_file = tmp_path / "inflight.log"
    log_file.write_text("Input tokens: 1000\nOutput tokens: 100\n")

    class FakeProcess:
        pid = 24680

        def __init__(self):
            self.terminated = False

        def poll(self):
            return -9 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def kill(self):
            self.terminated = True

    process = FakeProcess()
    job = {
        "id": "job-watchdog-cost",
        "agent": "claude",
        "pid": process.pid,
        "log_file": str(log_file),
        "status": "running",
    }
    config = {
        "watch_interval_seconds": 0.1,
        "circuit_breaker": {"max_job_tokens": 1_000_000, "max_job_cost_usd": 1.50},
    }

    from synlynk.process_lifecycle import TerminationResult
    monkeypatch.setattr(
        "synlynk.circuit_breaker.capture_termination_domain",
        lambda proc: {
            "version": 1, "kind": "host_process_group", "leader_pid": proc.pid,
            "pgid": proc.pid, "leader_identity": {"start_time": "launch"},
            "dispatcher_pgid": 99,
        },
    )
    monkeypatch.setattr(
        "synlynk.circuit_breaker.terminate_job_domain",
        lambda domain, **kwargs: (
            setattr(process, "terminated", True)
            or TerminationResult(
                "stopped_verified", True, "host_process_group", "forced_stop_verified"
            )
        ),
    )

    _start_dispatch_circuit_breaker_watchdog(process, job, config)
    time.sleep(0.02)
    log_file.write_text("Input tokens: 400000\nOutput tokens: 100000\n")

    deadline = time.time() + 1.0
    while time.time() < deadline and job["status"] != STATUS_CIRCUIT_BREAKER_TRIPPED:
        time.sleep(0.01)

    assert process.terminated is True
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED
    assert job["exit_code"] == -9


def test_kill_process_tree_popen_path_uses_verified_domain(monkeypatch):
    import synlynk.circuit_breaker as circuit_breaker
    from synlynk.process_lifecycle import TerminationResult

    class Process:
        pid = 24680

    domain = {
        "version": 1, "kind": "host_process_group", "leader_pid": 24680,
        "pgid": 24680, "leader_identity": {"start_time": "launch"},
        "dispatcher_pgid": 99,
    }
    seen = []
    monkeypatch.setattr(
        circuit_breaker,
        "capture_termination_domain",
        lambda process: domain,
    )
    monkeypatch.setattr(
        circuit_breaker,
        "terminate_job_domain",
        lambda value, **kwargs: seen.append(value) or TerminationResult(
            "cleanup_unverified", False, "host_process_group", "leader_identity_mismatch"
        ),
    )

    killed, method = circuit_breaker._kill_process_tree(24680, process=Process())

    assert seen == [domain]
    assert killed is False
    assert "leader_identity_mismatch" in method


def test_circuit_breaker_respects_tier_overrides(tmp_path, monkeypatch):
    log_file = tmp_path / "fast_tier.log"
    log_file.write_text("Input tokens: 60000\nOutput tokens: 5000\n")
    sentinel_file = tmp_path / ".synlynk" / "sentinel.md"
    sentinel_file.parent.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(os, "kill", lambda pid, sig: None)

    job = {
        "id": "job-fast-tier",
        "agent": "codex",
        "model_tier": "fast",
        "pid": 77777,
        "log_file": str(log_file),
        "status": "running",
    }

    config = {
        "circuit_breaker": {
            "max_job_tokens": 300000,
            "max_job_cost_usd": 3.00,
            "tier_overrides": {
                "fast": {"max_job_tokens": 50000, "max_job_cost_usd": 0.20},
            }
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(sentinel_file),
        skip_identity_check_for_test=True,
    )

    # Fast tier max is 50,000, job has 65,000 -> must trip
    assert res.tripped is True
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED


def test_circuit_breaker_resolves_log_size_tier_override():
    from synlynk.circuit_breaker import _resolve_circuit_breaker_limits

    job = {"id": "job-tier-log-size", "agent": "codex", "model_tier": "fast"}
    config = {
        "circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 15.00,
            "zero_file_token_threshold": 500_000,
            "tier_overrides": {
                "fast": {
                    "max_job_tokens": 500_000,
                    "max_job_cost_usd": 2.00,
                    "max_log_size_bytes": 10 * 1024 * 1024,
                },
            },
        }
    }
    max_tokens, max_cost, zero_file_threshold, max_log_size_bytes = (
        _resolve_circuit_breaker_limits(job, config)
    )
    assert max_log_size_bytes == 10 * 1024 * 1024

    # No tier override set for this job's tier -> falls back to top-level default
    job_no_override = {"id": "job-default-log-size", "agent": "codex", "model_tier": "pro"}
    _, _, _, default_log_size = _resolve_circuit_breaker_limits(job_no_override, config)
    assert default_log_size == 50 * 1024 * 1024


def test_log_size_runaway_trips_with_zero_extracted_tokens(tmp_path, monkeypatch):
    """Simulates gh:#1937: a long open Codex turn with no turn.completed line
    yet, so extract_tokens() returns 0/0, but the transcript itself has grown
    past the log-size ceiling from repeated tool-loop round trips."""
    log_file = tmp_path / "runaway_no_usage.log"
    # Plain-text padding with no turn.completed JSON line anywhere - simulates
    # the mid-turn blind spot where extract_tokens() can't attribute any usage.
    log_file.write_text("tool call output\n" * 2_000_000)
    assert log_file.stat().st_size >= 10 * 1024 * 1024

    killed_pids = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed_pids.append((pid, sig)))

    job = {
        "id": "job-log-size-runaway",
        "agent": "codex",
        "pid": 99001,
        "log_file": str(log_file),
        "status": "running",
    }
    config = {
        "circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 15.00,
            "zero_file_token_threshold": 500_000,
            "max_log_size_bytes": 10 * 1024 * 1024,
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )

    assert res.tripped is True
    assert res.process_killed is False
    assert job["process_state"] == "cleanup_unverified"
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED
    assert "log size runaway" in res.reason.lower()
    assert "extracted tokens" in res.reason.lower()
    assert len(killed_pids) >= 1


def test_log_size_below_threshold_does_not_trip(tmp_path, monkeypatch):
    log_file = tmp_path / "small_log.log"
    log_file.write_text("tool call output\n" * 100)
    assert log_file.stat().st_size < 10 * 1024 * 1024

    monkeypatch.setattr(os, "kill", lambda pid, sig: None)

    job = {
        "id": "job-small-log",
        "agent": "codex",
        "pid": 99002,
        "log_file": str(log_file),
        "worktree_path": str(tmp_path),
        "status": "running",
    }
    config = {
        "circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 15.00,
            "zero_file_token_threshold": 500_000,
            "max_log_size_bytes": 10 * 1024 * 1024,
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )

    assert res.tripped is False
    assert job["status"] == "running"


def test_cost_check_wins_over_log_size_when_both_trigger(tmp_path, monkeypatch):
    """Order-of-checks regression guard: a log large enough to cross
    max_log_size_bytes AND containing a turn.completed whose usage crosses
    max_job_cost_usd must report the cost reason, not the log-size reason."""
    log_file = tmp_path / "big_and_expensive.log"
    # Pad past the 10MB log-size ceiling, then append a turn.completed whose
    # cost crosses the $1.50 ceiling (400k in + 100k out, same shape as the
    # existing test_circuit_breaker_trips_on_cost_limit_breach fixture).
    padding = "tool call output\n" * 700_000
    log_file.write_text(padding + "Input tokens: 400000\nOutput tokens: 100000\n")
    assert log_file.stat().st_size >= 10 * 1024 * 1024

    killed_pids = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: killed_pids.append((pid, sig)))

    job = {
        "id": "job-cost-and-log-size",
        "agent": "claude",
        "pid": 99003,
        "log_file": str(log_file),
        "status": "running",
    }
    config = {
        "circuit_breaker": {
            "max_job_tokens": 1_000_000,
            "max_job_cost_usd": 1.50,
            "max_log_size_bytes": 10 * 1024 * 1024,
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )

    assert res.tripped is True
    assert "cost" in res.reason.lower()
    assert "log size" not in res.reason.lower()


def test_zero_file_check_still_fires_below_log_size_threshold(tmp_path, monkeypatch):
    """Regression guard: inserting the log-size elif between the token check
    and the zero-file check must not break the existing zero-file path when
    the log itself is small but token count crosses zero_file_threshold."""
    log_file = tmp_path / "zero_file_small_log.log"
    log_file.write_text("Input tokens: 600000\nOutput tokens: 100\n")
    assert log_file.stat().st_size < 10 * 1024 * 1024

    monkeypatch.setattr(os, "kill", lambda pid, sig: None)

    job = {
        "id": "job-zero-file-small-log",
        "agent": "codex",
        "pid": 99004,
        "log_file": str(log_file),
        "worktree_path": str(tmp_path),
        "status": "running",
    }
    config = {
        "circuit_breaker": {
            "max_job_tokens": 5_000_000,
            "max_job_cost_usd": 100.0,
            "zero_file_token_threshold": 500_000,
            "max_log_size_bytes": 10 * 1024 * 1024,
        }
    }

    res = evaluate_job_circuit_breaker(
        job,
        config=config,
        sentinel_path=str(tmp_path / "sentinel.md"),
        skip_identity_check_for_test=True,
    )

    assert res.tripped is True
    assert job["status"] == STATUS_CIRCUIT_BREAKER_TRIPPED
    assert "zero-file" in res.reason.lower()


def test_worktree_observe_logs_projection_and_still_blocks(git_worktree_repo, monkeypatch):
    from synlynk import dispatch_circuit_breaker as cb

    events = []
    monkeypatch.setattr(cb, "_flow_mode", lambda: "observe")
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    monkeypatch.setattr(cb, "_prune", lambda root, apply: {"candidates": ["a", "b"], "removed": []})
    monkeypatch.setattr(cb, "_record", lambda kind, detail: events.append((kind, detail)))
    res = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert res["allowed"] is False
    assert events == [("would_prune", {"candidates": ["a", "b"], "projected_count": 148, "count": 150})]


def test_worktree_config_error_keeps_baseline(git_worktree_repo, monkeypatch):
    from synlynk import dispatch_circuit_breaker as cb

    def fail():
        raise RuntimeError("cfg")

    monkeypatch.setattr(cb, "_flow_mode", fail)
    monkeypatch.setattr(cb, "_record", lambda *args: None)
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    result = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert result["sentinel"] == "PREFLIGHT_BLOCKED"
    assert result["reason"] == "excessive git worktrees: 150 active (>= 150 limit)"


def test_prune_error_uses_mode_read_before_prune(git_worktree_repo, monkeypatch):
    from synlynk import dispatch_circuit_breaker as cb

    modes = iter(["observe", "enforce"])
    events = []

    def fail(root, apply):
        assert apply is False
        raise RuntimeError("db")

    monkeypatch.setattr(cb, "_flow_mode", lambda: next(modes))
    monkeypatch.setattr(cb, "_prune", fail)
    monkeypatch.setattr(cb, "_record", lambda kind, detail: events.append(kind))
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    assert not cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)["allowed"]
    assert events == ["prune_error"]
    assert next(modes) == "enforce"


def test_enforce_worktree_prune_recounts(git_worktree_repo, monkeypatch):
    from synlynk import dispatch_circuit_breaker as cb

    counts = iter([150, 149, 150, 150])

    def prune(root, apply):
        assert apply is True
        return {"candidates": ["a"], "removed": ["a"], "kept": {"b": "dirty"}}

    monkeypatch.setattr(cb, "_flow_mode", lambda: "enforce")
    monkeypatch.setattr(cb, "_prune", prune)
    monkeypatch.setattr(cb, "_record", lambda *a: None)
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: next(counts))
    allowed = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert allowed["allowed"] is True
    assert allowed["worktree_count"] == 149
    blocked = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert blocked["sentinel"] == "PREFLIGHT_BLOCKED"
    assert "pruned 1" in blocked["reason"]
    assert "dirty" in blocked["reason"]


def test_lower_worktree_cap_applies_only_in_enforce_even_without_pruning(git_worktree_repo, monkeypatch):
    from synlynk import dispatch_circuit_breaker as cb
    from synlynk import flow_control

    modes = iter(["observe", "enforce", "enforce"])
    config = {"flow_control": {"worktrees": {"max": 90, "prune_on_preflight": False}}}
    calls = []
    monkeypatch.setattr(flow_control, "_load_config", lambda: config)
    monkeypatch.setattr(cb, "_flow_mode", lambda: next(modes))
    counts = iter([100, 100, 20])
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: next(counts))
    monkeypatch.setattr(cb, "_prune", lambda *a: calls.append(a))
    assert cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)["allowed"]
    result = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert result["sentinel"] == "PREFLIGHT_BLOCKED"
    assert "90 limit" in result["reason"]
    config["flow_control"]["worktrees"]["prune_on_preflight"] = True
    result = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert result["allowed"]
    assert not calls


def test_queued_preflight_failure_is_visible_in_jobs(git_worktree_repo, monkeypatch, capsys):
    import synlynk
    from contextlib import closing
    from synlynk import dispatch_circuit_breaker as cb
    from synlynk.dispatch import _create_job_worktree
    from synlynk.jobs import _dispatch_ready_jobs, cmd_jobs

    with closing(synlynk._get_db()) as conn, conn:
        conn.execute(
            "INSERT INTO daemon_jobs (job_id, agent, task, enqueued_at) VALUES "
            "('job-blocked', 'codex', 'test worktree cap', '2026-12-13T00:00:00')"
        )

    def dispatch(agent, task, *, job_id, **kwargs):
        return _create_job_worktree(job_id, agent)

    monkeypatch.setattr(synlynk, "dispatch_agent", dispatch)
    monkeypatch.setattr(synlynk, "_quota_status_for_agent", lambda *a, **kw: {})
    monkeypatch.setattr(synlynk, "_reconcile_daemon_jobs", lambda *a, **kw: None)
    monkeypatch.setattr(cb, "_measure_free_gb", lambda root: 5)
    assert _dispatch_ready_jobs() == 0
    with closing(synlynk._get_db()) as conn:
        status, reason = conn.execute(
            "SELECT status, blocked_reason FROM daemon_jobs WHERE job_id='job-blocked'"
        ).fetchone()
    assert status == "failed"
    assert reason.startswith("PREFLIGHT_BLOCKED:")
    cmd_jobs(all_jobs=True)
    assert "PREFLIGHT_BLOCKED: Dispatch circuit breaker tripped: low disk space" in capsys.readouterr().out


def test_enforce_prune_ledger_error_returns_named_block(git_worktree_repo, monkeypatch):
    import sqlite3
    from synlynk import dispatch_circuit_breaker as cb

    def unavailable(root, apply):
        raise sqlite3.OperationalError("ledger locked")

    monkeypatch.setattr(cb, "_flow_mode", lambda: "enforce")
    monkeypatch.setattr(cb, "_prune", unavailable)
    monkeypatch.setattr(cb, "_record", lambda *a: None)
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    result = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100)
    assert result["sentinel"] == "PREFLIGHT_BLOCKED"
    assert "ledger locked" in result["reason"]
