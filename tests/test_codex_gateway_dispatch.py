import sqlite3

import pytest

from synlynk import dispatch


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setenv("TEST_GATEWAY_ROOT", "https://192.0.2.1/v1")
    monkeypatch.delenv("TEST_GATEWAY_KEY", raising=False)
    profile = {"base_url_env": "TEST_GATEWAY_ROOT", "model": "shared", "enabled": True}
    return {"gateway_profile": "second",
            "gateway_profiles": {"first": dict(profile), "second": dict(profile)}}


def test_gateway_model_is_scoped_to_selected_profile(config):
    from synlynk.models import get_dispatch_catalog_model

    with sqlite3.connect(":memory:") as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE harness_models (harness_name, provider, model_id, status, discovery_source, discovered_at)"
        )
        conn.executemany(
            "INSERT INTO harness_models VALUES (?, ?, 'shared', 'active', 'provider_api', 0)",
            [("codex", "native"), ("codex", "first"), ("codex", "second"), ("claude", "second")],
        )
        harness, model, resolution = dispatch._resolve_dispatch_gateway(config, "codex", None)
        row = get_dispatch_catalog_model(conn, harness, resolution.profile_name, model)
        assert (row["harness_name"], row["provider"], row["model_id"]) == ("codex", "second", "shared")


@pytest.mark.parametrize(("requested", "expected"), [(None, "shared"), ("explicit", "explicit")])
def test_gateway_explicit_model_precedes_profile_default(config, requested, expected):
    harness, model, resolution = dispatch._resolve_dispatch_gateway(config, "codex", requested)
    assert (harness, model, resolution.status) == ("codex", expected, "unauthenticated")


@pytest.mark.parametrize("policy", ["codex_direct", "fail"])
@pytest.mark.parametrize(("harness", "fields"), [
    ("codex", {"base_url_env": 42}),
    ("codex", {"api_key_env": "TEST_GATEWAY_KEY"}),
    ("claude", {"harnesses": ["claude"]}),
])
def test_unusable_gateway_obeys_policy(config, harness, fields, policy):
    config["gateway_profiles"]["second"].update(fields, fallback=policy)
    if policy == "fail":
        with pytest.raises(RuntimeError, match=r"^Gateway dispatch unavailable: (unsupported|unconfigured)\.$"):
            dispatch._resolve_dispatch_gateway(config, harness, "gateway-only")
    else:
        assert dispatch._resolve_dispatch_gateway(config, harness, "gateway-only") == ("codex", None, None)


@pytest.mark.parametrize("policy", ["codex_direct", "fail"])
def test_disabled_profile_rolls_back(config, policy):
    config["gateway_profiles"]["second"].update(enabled=False, fallback=policy)
    if policy == "fail":
        with pytest.raises(RuntimeError, match=r"^Gateway dispatch unavailable: unconfigured\.$"):
            dispatch._resolve_dispatch_gateway(config, "codex", None)
    else:
        assert dispatch._resolve_dispatch_gateway(config, "codex", None) == ("codex", None, None)


def test_dispatch_without_profile_keeps_native_route(config):
    del config["gateway_profile"]
    assert dispatch._resolve_dispatch_gateway(config, "codex", "native-model") == (
        "codex", "native-model", None,
    )


@pytest.fixture
def child_environments(project_dir, monkeypatch, config):
    from types import SimpleNamespace

    import synlynk

    monkeypatch.setattr(dispatch, "_CODEX_GATEWAY_LAUNCH_ENABLED", True)
    monkeypatch.setattr("synlynk.models.valid_harness_model_ids", lambda *a, **kw: ["shared"])
    original_load = synlynk.load_config
    monkeypatch.setattr(synlynk, "load_config", lambda *a, **kw: {
        **original_load(*a, **kw), **config,
    })
    original_build = dispatch._build_subprocess_env

    def build(*args, **kwargs):
        env, shim = original_build(*args, **kwargs)
        env.update(OPENAI_API_KEY="native-key", CODEX_API_KEY="native-codex", TEST_SETTING="keep")
        return env, shim

    monkeypatch.setattr(dispatch, "_build_subprocess_env", build)
    children = []
    real_popen = dispatch.subprocess.Popen

    def popen(cmd, *args, **kwargs):
        if not (isinstance(cmd, list) and cmd[:2] == ["sh", "-c"] and kwargs.get("start_new_session")):
            return real_popen(cmd, *args, **kwargs)
        children.append(kwargs["env"])
        return SimpleNamespace(pid=8888)

    monkeypatch.setattr(dispatch.subprocess, "Popen", popen)
    return children


@pytest.fixture
def gateway_attempts(child_environments, config, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace

    config["gateway_profiles"]["second"]["api_key_env"] = "TEST_GATEWAY_KEY"
    monkeypatch.setenv("TEST_GATEWAY_KEY", "gateway-key")
    resolve = dispatch._resolve_dispatch_gateway

    def resolve_with_extra(*args):
        harness, model, resolution = resolve(*args)
        return harness, model, replace(
            resolution, env_overrides={**resolution.env_overrides, "TEST_GATEWAY_EXTRA": "extra"},
        )

    monkeypatch.setattr(dispatch, "_resolve_dispatch_gateway", resolve_with_extra)
    popen = dispatch.subprocess.Popen
    events = []
    native_exit = 1

    def spawn(cmd, *args, **kwargs):
        count = len(child_environments)
        child = popen(cmd, *args, **kwargs)
        if len(child_environments) != count:
            events.append(("spawn", cmd, kwargs["env"]))
            exit_code = 1 if count == 0 else native_exit
            child.poll = lambda: exit_code
            child.stdout = ""
            child.stderr = "gateway-key at https://192.0.2.1/v1: HTTP 503"
            child.wait = lambda **kwargs: events.append(("reap",)) or exit_code
        return child

    monkeypatch.setattr(dispatch.subprocess, "Popen", spawn)

    def evidence(result, *, cleanup=True, retry_exit=1):
        nonlocal native_exit
        native_exit = retry_exit
        monkeypatch.setattr(
            dispatch, "_gateway_attempt_evidence",
            lambda proc: dispatch.GatewayAttemptEvidence(*result),
        )

        def stop(domain):
            events.append(("stop",))
            return SimpleNamespace(process_state="stopped_verified" if cleanup else "cleanup_unverified")

        monkeypatch.setattr(dispatch, "terminate_job_domain", stop)

    return events, evidence


def test_gateway_and_native_attempts_have_distinct_telemetry(gateway_attempts, project_dir, monkeypatch):
    import json

    _, evidence = gateway_attempts
    evidence((True, False, False), retry_exit=0)
    resolve_model = dispatch.resolve_dispatch_model

    def select(*args, **kwargs):
        route = resolve_model(*args, **kwargs)
        return {**route, "resolved_model": "shared"}

    monkeypatch.setattr(dispatch, "resolve_dispatch_model", select)
    job = dispatch.dispatch_agent("codex", "test attribution", model="shared", skip_preflight=True)
    telemetry = json.loads((project_dir / ".synlynk/telemetry.json").read_text())
    attempts = [event for event in telemetry if event["type"] == "dispatch_attempt"]
    gateway, native = attempts
    assert gateway["job_id"] == native["job_id"] == job["id"]
    assert gateway["attempt_id"] != native["attempt_id"]
    assert gateway["provenance"] == "gateway=second"
    assert "provenance" not in native
    assert native["fallback_reason"] == "gateway_pre_byte_failure"
    for dimension in ("cost", "capability", "quota"):
        assert gateway["accounting"][dimension] == ["codex", "second", "shared"]
        assert native["accounting"][dimension] == ["codex", "native", "shared"]
    assert list(job["accounting_route"]) == native["accounting"]["cost"]


@pytest.mark.parametrize("retry", [False, True])
def test_completion_accounts_to_the_route_that_produced_usage(
    gateway_attempts, project_dir, monkeypatch, retry,
):
    import synlynk
    from synlynk.jobs import _write_capability_rating
    from synlynk.quota import refresh_agent_quotas_from_telemetry

    _, evidence = gateway_attempts
    evidence((True, False, False) if retry else (False, None, None), retry_exit=0)
    monkeypatch.setattr(synlynk, "_is_migrated", lambda: True)
    monkeypatch.setattr(synlynk, "_generate_costs_md", lambda: None)
    monkeypatch.setattr(synlynk, "_dr_sync", lambda *_: None)
    with synlynk._get_db() as conn:
        conn.execute("INSERT INTO stories (story_id, title) VALUES ('story-usage', 'Usage')")
    job = dispatch.dispatch_agent("codex", "test usage", model="shared", skip_preflight=True)
    job["story_id"] = "story-usage"
    harness, gateway, model = job["accounting_route"]
    assert (harness, gateway) == ("codex", "native" if retry else "second")

    log = '{"type":"turn.completed","usage":{"input_tokens":70,"output_tokens":12}}'
    synlynk.update_costs(
        "codex job", 70, 12, 1, agent="codex", model_version="wrong-model",
        basis="structured_output", job_id=job["id"],
    )
    _write_capability_rating(job, log)
    refresh_agent_quotas_from_telemetry()
    with synlynk._get_db() as conn:
        costs = conn.execute(
            "SELECT harness, gateway, model, input_tokens, output_tokens FROM cost_entries"
        ).fetchall()
        ratings = conn.execute(
            "SELECT agent, gateway, model_version FROM capability_ratings"
        ).fetchall()
        quotas = conn.execute(
            "SELECT harness, gateway, model, used_tokens FROM harness_quotas "
            "WHERE quota_type='5h' AND unit='tokens'"
        ).fetchall()
    assert [tuple(row) for row in costs] == [(harness, gateway, model, 70, 12)]
    assert [tuple(row) for row in ratings] == [(harness, gateway, model)]
    assert [tuple(row) for row in quotas] == [(harness, gateway, model, 82)]


def test_gateway_diagnostics_redact_profile_material(gateway_attempts, project_dir, capsys, caplog):
    from pathlib import Path

    events, _ = gateway_attempts
    job = dispatch.dispatch_agent("codex", "test diagnostics", skip_preflight=True)
    assert "codex_usage.py" in events[0][1][-1]
    captured = capsys.readouterr()
    log = Path(job["log_file"])
    diagnostics = (
        captured.out, captured.err, caplog.text, log.read_text() if log.exists() else "",
        (project_dir / ".synlynk/telemetry.json").read_text(),
    )
    for output in diagnostics:
        assert "gateway-key" not in output
        assert "https://192.0.2.1/v1" not in output


def test_gateway_usage_projection_preserves_usage_and_exit_code():
    import json
    import subprocess
    import sys

    usage = {"input_tokens": 70, "output_tokens": 12, "cached_input_tokens": 20}
    event = {"type": "turn.completed", "usage": {**usage, "private": "synthetic-secret"}}
    code = (
        f"import sys; print({json.dumps(event)!r}); "
        "print('synthetic-diagnostic', file=sys.stderr); sys.exit(7)"
    )
    result = subprocess.run(
        [sys.executable, "-m", "synlynk.harness_adapters.codex_usage", sys.executable, "-c", code],
        capture_output=True, text=True,
    )
    assert result.returncode == 7
    assert json.loads(result.stdout) == {"type": "turn.completed", "usage": usage}
    assert result.stderr == ""


def test_pre_byte_gateway_failure_reaps_before_single_native_retry(gateway_attempts, monkeypatch):
    events, evidence = gateway_attempts
    evidence((True, False, False))
    resolve_model = dispatch.resolve_dispatch_model

    def select(*args, **kwargs):
        route = resolve_model(*args, **kwargs)
        if kwargs["model"] is None:
            route["resolved_model"] = "native-model"
        return route

    monkeypatch.setattr(dispatch, "resolve_dispatch_model", select)
    job = dispatch.dispatch_agent("codex", "test retry", skip_preflight=True)
    assert [event[0] for event in events[:4]] == ["spawn", "stop", "reap", "spawn"]
    assert sum(event[0] == "spawn" for event in events) == 2
    _, command, native = events[3]
    assert "--model native-model" in command[-1]
    assert "OPENAI_BASE_URL" not in native
    assert "TEST_GATEWAY_EXTRA" not in native
    assert native["OPENAI_API_KEY"] == "native-key"
    assert native["CODEX_API_KEY"] == "native-codex"
    assert native["TEST_SETTING"] == "keep"
    assert job["status"] == "failed"
    assert job["reason"] == "native_retry_failed"


def test_unknown_byte_failure_never_retries(gateway_attempts):
    events, _ = gateway_attempts
    job = dispatch.dispatch_agent("codex", "test unknown", skip_preflight=True)
    assert sum(event[0] == "spawn" for event in events) == 1
    assert job["status"] == "failed"
    assert job["reason"] == "gateway_attempt_failed"


@pytest.mark.parametrize(("observations", "policy", "cleanup"), [
    ((True, True, False), "codex_direct", True),
    ((True, False, True), "codex_direct", True),
    ((True, False, None), "codex_direct", True),
    ((False, False, False), "codex_direct", True),
    ((True, False, False), "fail", True),
    ((True, False, False), "codex_direct", False),
])
def test_unsafe_gateway_failure_never_retries(gateway_attempts, config, observations, policy, cleanup):
    events, evidence = gateway_attempts
    evidence(observations, cleanup=cleanup)
    config["gateway_profiles"]["second"]["fallback"] = policy
    job = dispatch.dispatch_agent("codex", "test unsafe", skip_preflight=True)
    assert sum(event[0] == "spawn" for event in events) == 1
    assert job["status"] == "failed"
    assert job["reason"] == "gateway_attempt_failed"


def test_unauthenticated_gateway_clears_inherited_auth(child_environments):
    dispatch.dispatch_agent("codex", "test gateway", skip_preflight=True)
    child, = child_environments
    assert child["OPENAI_BASE_URL"] == "https://192.0.2.1/v1"
    assert "OPENAI_API_KEY" not in child
    assert "CODEX_API_KEY" not in child


def test_native_child_excludes_all_gateway_keys(child_environments, config, monkeypatch):
    from dataclasses import replace

    config["gateway_profiles"]["second"]["api_key_env"] = "TEST_GATEWAY_KEY"
    monkeypatch.setenv("TEST_GATEWAY_KEY", "gateway-key")
    original_resolve = dispatch._resolve_dispatch_gateway

    def resolve(*args):
        harness, model, resolution = original_resolve(*args)
        if resolution is not None:
            resolution = replace(
                resolution, env_overrides={**resolution.env_overrides, "TEST_GATEWAY_EXTRA": "extra"},
            )
        return harness, model, resolution

    monkeypatch.setattr(dispatch, "_resolve_dispatch_gateway", resolve)
    dispatch.dispatch_agent("codex", "test gateway", skip_preflight=True)
    config["gateway_profiles"]["second"]["enabled"] = False
    dispatch.dispatch_agent("codex", "test native", skip_preflight=True)

    gateway, native = child_environments
    assert gateway["OPENAI_BASE_URL"] == "https://192.0.2.1/v1"
    assert gateway["OPENAI_API_KEY"] == "gateway-key"
    assert gateway["TEST_GATEWAY_EXTRA"] == "extra"
    assert "OPENAI_BASE_URL" not in native
    assert "TEST_GATEWAY_EXTRA" not in native
    assert native["OPENAI_API_KEY"] == "native-key"
    assert native["CODEX_API_KEY"] == "native-codex"
    assert native["TEST_SETTING"] == "keep"
