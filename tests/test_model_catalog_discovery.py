"""Discovery-pass coverage for harness model catalog refresh."""

import json

from synlynk.models import (
    ModelSpec,
    RateCard,
    probe_cli_harness,
)


CLAUDE_LISTING = json.dumps({
    "models": [
        {
            "id": "priced-high",
            "rates": {"input_per_1k": 0.004, "output_per_1k": 0.02},
            "context_window_tokens": 200000,
        },
        {
            "id": "claude-sonnet-4-6",
            "input_per_mtok": 3.0,
            "output_per_mtok": 15.0,
            "cache_read_per_mtok": 0.3,
            "cache_write_per_mtok": 3.75,
            "tool_use_per_mtok": 0.5,
        },
    ]
})


def _conn():
    from synlynk import _get_db

    return _get_db()


def _only(monkeypatch, *names):
    import synlynk._constants as constants

    monkeypatch.setattr(
        constants,
        "HARNESS_CAPABILITY_BASELINES",
        {name: {} for name in names},
    )


def _row(conn, harness, model_id, provider="native"):
    found = conn.execute(
        "SELECT * FROM harness_models WHERE harness_name=? AND model_id=? AND provider=?",
        (harness, model_id, provider),
    ).fetchone()
    assert found is not None
    columns = [item[0] for item in conn.execute("SELECT * FROM harness_models LIMIT 0").description]
    return dict(zip(columns, found))


def test_cli_probe_parses_rates_effort_and_leaves_unencoded_tier_null(monkeypatch):
    class Result:
        stdout = CLAUDE_LISTING
        stderr = "noise that must not break json"

    monkeypatch.setattr("synlynk.models.shutil.which", lambda exe: "/usr/bin/claude" if exe == "claude" else None)
    monkeypatch.setattr("synlynk.models.subprocess.run", lambda cmd, **kwargs: Result())

    specs = probe_cli_harness("claude")
    by_id = {spec.model_id: spec for spec in specs}
    assert set(by_id) == {"priced-high", "claude-sonnet-4-6"}
    assert by_id["priced-high"].probe_rates["input_per_mtok"] == 4.0
    assert by_id["priced-high"].probe_rates["output_per_mtok"] == 20.0
    assert by_id["priced-high"].probe_rates["context_window_tokens"] == 200000
    assert "complexity_tier" not in by_id["claude-sonnet-4-6"].probe_rates

    _only(monkeypatch, "claude")
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = {row["model_id"]: row for row in run_model_catalog_discovery(conn)}
    priced = rows["priced-high"]
    assert priced["discovery_source"] == "cli:claude"
    assert priced["rate_source"] == "cli_probe"
    assert priced["rate_input_per_mtok"] == 4.0
    assert priced["rate_output_per_mtok"] == 20.0
    assert priced["complexity_tier"] == "high"
    assert priced["max_effort_level"] == "high"
    assert priced["context_window_tokens"] == 200000
    plain = rows["claude-sonnet-4-6"]
    assert plain["complexity_tier"] is None
    assert plain["max_effort_level"] is None
    assert plain["rate_tool_use_per_mtok"] == 0.5
    assert plain["rate_cache_write_per_mtok"] == 3.75
    stored = _row(conn, "claude", "priced-high")
    assert stored["status"] == "active"
    assert stored["provider"] == "native"
    conn.close()


def test_agy_suffix_sets_tier_and_curated_fallback_does_not(monkeypatch):
    _only(monkeypatch, "agy")

    def fake_probe(harness, executable=None, timeout=5.0):
        assert harness == "agy"
        return [
            ModelSpec("gemini-3.8-flash-low", "discovered", "agy", discovered=True, discovery_source="cli:agy"),
            ModelSpec("claude-opus-4-6-thinking", "discovered", "agy", discovered=True, discovery_source="cli:agy"),
            ModelSpec("agy-session-only", "discovered", "agy", discovered=True, discovery_source="cli:agy"),
        ]

    monkeypatch.setattr("synlynk.models.probe_cli_harness", fake_probe)
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = {row["model_id"]: row for row in run_model_catalog_discovery(conn)}
    assert rows["gemini-3.8-flash-low"]["complexity_tier"] == "low"
    assert rows["gemini-3.8-flash-low"]["max_effort_level"] == "low"
    assert rows["claude-opus-4-6-thinking"]["complexity_tier"] is None
    assert rows["claude-opus-4-6-thinking"]["max_effort_level"] is None
    assert "gemini-3.8-flash-high" not in rows

    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *args, **kwargs: [])
    fallback = {row["model_id"]: row for row in run_model_catalog_discovery(conn)}
    curated = fallback["gemini-3.8-flash-high"]
    assert curated["discovery_source"] == "curated_fallback"
    assert curated["rate_source"] == "curated_fallback"
    assert curated["complexity_tier"] is None
    assert curated["max_effort_level"] is None
    assert curated["context_window_tokens"] == 1_000_000
    assert _row(conn, "agy", "agy-session-only")["status"] == "stale"
    assert _row(conn, "agy", "gemini-3.8-flash-low")["status"] == "active"
    assert _row(conn, "agy", "gemini-3.8-flash-low")["discovery_source"] == "curated_fallback"
    conn.close()


def test_catalog_rate_card_used_when_probe_omits_prices(monkeypatch):
    _only(monkeypatch, "claude")
    priced = ModelSpec(
        "claude-haiku-4-5-20251001",
        "claude-5",
        "claude",
        rates=RateCard(input_per_1k=0.003, output_per_1k=0.015, cache_read_per_1k=0.0003),
    )
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", (priced,))
    monkeypatch.setattr(
        "synlynk.models.probe_cli_harness",
        lambda *args, **kwargs: [
            ModelSpec(
                "claude-haiku-4-5-20251001",
                "discovered",
                "claude",
                discovered=True,
                discovery_source="cli:claude",
            )
        ],
    )
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    row = run_model_catalog_discovery(conn)[0]
    assert row["rate_source"] == "curated_fallback"
    assert row["rate_input_per_mtok"] == 3.0
    assert row["rate_output_per_mtok"] == 15.0
    assert row["rate_cache_read_per_mtok"] == 0.3
    assert row["rate_cache_write_per_mtok"] is None
    assert row["complexity_tier"] is None
    conn.close()


def test_codex_reads_config_file_and_falls_back_when_absent(monkeypatch, tmp_path):
    _only(monkeypatch, "codex")
    codex_home = tmp_path / "codex"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text('model = "gpt-5.4-mini"\n')
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = run_model_catalog_discovery(conn)
    assert len(rows) == 1
    assert rows[0]["model_id"] == "gpt-5.4-mini"
    assert rows[0]["discovery_source"] == "config_file"
    assert rows[0]["rate_source"] is None
    assert rows[0]["complexity_tier"] is None
    assert rows[0]["max_effort_level"] is None

    (codex_home / "config.toml").unlink()
    fallback = run_model_catalog_discovery(conn)
    assert {row["model_id"] for row in fallback} == {"gpt-5.6-luna", "gpt-6.1-terra", "gpt-6.2-sol"}
    assert fallback[0]["discovery_source"] == "curated_fallback"
    assert _row(conn, "codex", "gpt-5.4-mini")["status"] == "stale"
    assert _row(conn, "codex", "gpt-5.6-luna")["status"] == "active"
    conn.close()


def test_catalog_recovery_uses_declarative_project_models_when_probe_is_empty(monkeypatch, tmp_path):
    """An empty probe must recover the project's catalog, not only builtins."""
    catalog_dir = tmp_path / ".synlynk"
    catalog_dir.mkdir()
    (catalog_dir / "models.json").write_text(json.dumps({
        "schema_version": 1,
        "tiers": {"fast": {"claude": "claude-project-fast"}},
        "models": [{
            "model_id": "claude-project-fast",
            "family": "claude-project",
            "harness": "claude",
            "context_window": 123456,
        }],
    }))
    monkeypatch.chdir(tmp_path)
    _only(monkeypatch, "claude")
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *args, **kwargs: [])

    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = run_model_catalog_discovery(conn)

    assert [row["model_id"] for row in rows] == ["claude-project-fast"]
    assert rows[0]["discovery_source"] == "curated_fallback"
    assert rows[0]["context_window_tokens"] == 123456
    assert _row(conn, "claude", "claude-project-fast")["status"] == "active"
    conn.close()


def test_catalog_recovery_keeps_builtin_models_when_only_tier_mapping_exists(monkeypatch):
    from synlynk import models

    monkeypatch.setattr(models, "load_model_catalog", lambda: {
        "models": [], "tiers": {"fast": {"muse": "muse-spark-1.3"}},
    })

    assert {row["model_id"] for row in models._curated_rows("muse")} == {
        "muse-spark-1.2", "muse-spark-1.3",
    }


def test_local_runtime_hit_skips_curated_fallback(monkeypatch):
    _only(monkeypatch, "local")
    monkeypatch.setattr(
        "synlynk.models.probe_local_runtimes",
        lambda timeout=1.5: [
            ModelSpec(
                "qwen-live",
                "discovered",
                "local",
                locality="on_device_local",
                discovered=True,
                discovery_source="ollama:/api/tags",
            )
        ],
    )
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = run_model_catalog_discovery(conn)
    assert [row["model_id"] for row in rows] == ["qwen-live"]
    assert rows[0]["discovery_source"] == "ollama:/api/tags"
    assert rows[0]["complexity_tier"] is None
    assert "qwen2.5" not in {row["model_id"] for row in rows}
    conn.close()


def test_stale_marking_ignores_unscanned_harness_and_gateway_rows(monkeypatch):
    _only(monkeypatch, "claude")
    monkeypatch.setattr(
        "synlynk.models.probe_cli_harness",
        lambda *args, **kwargs: [
            ModelSpec("claude-sonnet-5", "discovered", "claude", discovered=True, discovery_source="cli:claude")
        ],
    )
    from synlynk.db import upsert_harness_model
    from synlynk.models import run_model_catalog_discovery

    conn = _conn()
    upsert_harness_model(conn, "claude", "gone-model", provider="native", discovery_source="cli:claude")
    upsert_harness_model(conn, "muse", "muse-spark", provider="native", discovery_source="curated")
    upsert_harness_model(conn, "claude", "via-router", provider="openrouter", discovery_source="provider_api")
    run_model_catalog_discovery(conn)
    assert _row(conn, "claude", "gone-model")["status"] == "stale"
    assert _row(conn, "claude", "claude-sonnet-5")["status"] == "active"
    assert _row(conn, "muse", "muse-spark")["status"] == "active"
    assert _row(conn, "claude", "via-router", provider="openrouter")["status"] == "active"
    conn.close()


def test_empty_gateway_list_does_not_probe_or_stale(monkeypatch):
    _only(monkeypatch, "claude")
    calls = []
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        "synlynk.models.probe_gateway_provider",
        lambda provider: calls.append(provider) or [],
    )
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.db import upsert_harness_model
    from synlynk.models import CONFIGURED_GATEWAY_PROVIDERS, run_model_catalog_discovery

    assert CONFIGURED_GATEWAY_PROVIDERS == ()
    conn = _conn()
    upsert_harness_model(conn, "openrouter", "some-model", provider="openrouter", discovery_source="provider_api")
    rows = run_model_catalog_discovery(conn)
    assert rows == []
    assert calls == []
    assert _row(conn, "openrouter", "some-model", provider="openrouter")["status"] == "active"
    conn.close()


def test_configured_gateway_without_adapter_is_still_a_noop(monkeypatch):
    _only(monkeypatch, "claude")
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *args, **kwargs: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    monkeypatch.setattr("synlynk.models.CONFIGURED_GATEWAY_PROVIDERS", ("openrouter",))
    monkeypatch.setattr("synlynk.models.probe_gateway_provider", lambda provider: [])
    from synlynk.db import upsert_harness_model
    from synlynk.models import run_model_catalog_discovery

    conn = _conn()
    upsert_harness_model(conn, "claude", "kept", provider="openrouter")
    run_model_catalog_discovery(conn)
    assert _row(conn, "claude", "kept", provider="openrouter")["status"] == "active"
    conn.close()


def test_cmd_models_discover_uses_catalog_discovery(monkeypatch, capsys):
    seen = {}

    def fake(conn):
        seen["called"] = True
        return [{"harness_name": "grok", "model_id": "grok-4.7", "discovery_source": "cli:grok"}]

    monkeypatch.setattr("synlynk.models.run_model_catalog_discovery", fake)
    from synlynk.models import cmd_models_discover

    rows = cmd_models_discover(json_output=True)
    payload = json.loads(capsys.readouterr().out)
    assert seen["called"] is True
    assert rows == payload
    assert payload[0]["model_id"] == "grok-4.7"


def _gateway_env(monkeypatch, mapping):
    for key, value in mapping.items():
        monkeypatch.setenv(key, value)


def _gateway_workspace(monkeypatch, profiles):
    import synlynk

    monkeypatch.setattr(synlynk, "load_workspace", lambda: {"gateway_profiles": profiles})


class _GatewayBody:
    def __init__(self, payload: bytes):
        self._payload = payload
        self._offset = 0

    def read(self, size=-1):
        if size is None or size < 0:
            size = len(self._payload) - self._offset
        chunk = self._payload[self._offset:self._offset + size]
        self._offset += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _mock_gateway_transport(monkeypatch, handler):
    import synlynk.providers as providers

    def fake_open(request, timeout):
        return handler(request, timeout)

    monkeypatch.setattr(providers, "_open_request", fake_open)


def _gateway_ok_body(model_ids):
    data = [{"id": model_id} for model_id in model_ids]
    return _GatewayBody(json.dumps({"data": data}).encode())


def test_gateway_discovery_defaults_to_codex_only(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    _mock_gateway_transport(monkeypatch, lambda request, timeout: _gateway_ok_body(["gw-a"]))
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    conn = _conn()
    from synlynk.models import iter_configured_gateway_providers, run_model_catalog_discovery

    assert tuple(iter_configured_gateway_providers()) == ("gw",)
    rows = [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"]
    assert [(row["harness_name"], row["model_id"]) for row in rows] == [("codex", "gw-a")]
    assert rows[0]["discovery_source"] == "provider_api"
    stored = _row(conn, "codex", "gw-a", provider="gw")
    assert stored["discovery_source"] == "provider_api"
    assert stored["rate_source"] is None
    conn.close()


def test_gateway_discovery_explicit_harness_scoping(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {
        "gw": {"base_url_env": "GW_ROOT", "model": "gw-model", "harnesses": ["grok"]},
    })
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    _mock_gateway_transport(monkeypatch, lambda request, timeout: _gateway_ok_body(["gw-b"]))
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"]
    assert [(row["harness_name"], row["model_id"]) for row in rows] == [("grok", "gw-b")]
    conn.close()


def test_gateway_same_model_id_across_providers(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {
        "gw1": {"base_url_env": "GW1_ROOT", "model": "m"},
        "gw2": {"base_url_env": "GW2_ROOT", "model": "m"},
    })
    _gateway_env(monkeypatch, {"GW1_ROOT": "https://192.0.2.10/v1", "GW2_ROOT": "https://192.0.2.11/v1"})

    def handler(request, timeout):
        return _gateway_ok_body(["shared-model"])

    _mock_gateway_transport(monkeypatch, handler)
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    run_model_catalog_discovery(conn)
    assert _row(conn, "codex", "shared-model", provider="gw1")["status"] == "active"
    assert _row(conn, "codex", "shared-model", provider="gw2")["status"] == "active"
    conn.close()


def test_gateway_refresh_and_scoped_staling(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    from synlynk.db import upsert_harness_model

    conn = _conn()
    upsert_harness_model(conn, "codex", "old-model", provider="gw", discovery_source="provider_api")
    upsert_harness_model(conn, "codex", "other-harness-model", provider="gw", discovery_source="provider_api")
    # Move the second row to another harness so staling stays scoped.
    conn.execute(
        "UPDATE harness_models SET harness_name='grok' WHERE harness_name='codex' AND model_id='other-harness-model'"
    )
    _mock_gateway_transport(monkeypatch, lambda request, timeout: _gateway_ok_body(["new-model"]))
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.models import run_model_catalog_discovery

    rows = [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"]
    assert [row["model_id"] for row in rows] == ["new-model"]
    assert _row(conn, "codex", "new-model", provider="gw")["status"] == "active"
    assert _row(conn, "codex", "old-model", provider="gw")["status"] == "stale"
    assert _row(conn, "grok", "other-harness-model", provider="gw")["status"] == "active"
    conn.close()


def test_gateway_empty_probe_preserves_rows_and_freshness(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    from synlynk.db import upsert_harness_model

    conn = _conn()
    upsert_harness_model(conn, "codex", "kept", provider="gw", discovery_source="provider_api")
    before = _row(conn, "codex", "kept", provider="gw")
    _mock_gateway_transport(monkeypatch, lambda request, timeout: _gateway_ok_body([]))
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.models import run_model_catalog_discovery

    rows = [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"]
    assert rows == []
    after = _row(conn, "codex", "kept", provider="gw")
    assert after["status"] == "active"
    assert after == before
    conn.close()


def test_gateway_malformed_probe_preserves_rows(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    from synlynk.db import upsert_harness_model

    conn = _conn()
    upsert_harness_model(conn, "codex", "kept", provider="gw", discovery_source="provider_api")
    before = _row(conn, "codex", "kept", provider="gw")
    _mock_gateway_transport(
        monkeypatch, lambda request, timeout: _GatewayBody(b"not-json")
    )
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.models import run_model_catalog_discovery

    assert [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"] == []
    assert _row(conn, "codex", "kept", provider="gw") == before
    conn.close()


def test_gateway_unreachable_probe_preserves_rows(monkeypatch):
    import urllib.error

    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    from synlynk.db import upsert_harness_model

    conn = _conn()
    upsert_harness_model(conn, "codex", "kept", provider="gw", discovery_source="provider_api")
    before = _row(conn, "codex", "kept", provider="gw")

    def handler(request, timeout):
        raise urllib.error.URLError("connection refused")

    _mock_gateway_transport(monkeypatch, handler)
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.models import run_model_catalog_discovery

    assert [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"] == []
    assert _row(conn, "codex", "kept", provider="gw") == before
    conn.close()


def test_gateway_unconfigured_profile_preserves_rows(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {
        "gw": {"base_url_env": "GW_ROOT", "model": "gw-model", "api_key_env": "GW_KEY"},
    })
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    from synlynk.db import upsert_harness_model

    conn = _conn()
    upsert_harness_model(conn, "codex", "kept", provider="gw", discovery_source="provider_api")
    before = _row(conn, "codex", "kept", provider="gw")
    calls = []
    _mock_gateway_transport(
        monkeypatch,
        lambda request, timeout: calls.append(request) or _gateway_ok_body(["should-not-appear"]),
    )
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.models import run_model_catalog_discovery

    assert [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"] == []
    assert calls == []
    assert _row(conn, "codex", "kept", provider="gw") == before
    conn.close()


def test_gateway_priced_row_rediscovered_without_prices_clears_rates(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    from synlynk.db import upsert_harness_model

    conn = _conn()
    upsert_harness_model(
        conn, "codex", "priced-gw", provider="gw", discovery_source="provider_api",
        rate_input_per_mtok=1.5, rate_output_per_mtok=2.5, rate_source="provider_api",
    )
    _mock_gateway_transport(monkeypatch, lambda request, timeout: _gateway_ok_body(["priced-gw"]))
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    from synlynk.models import run_model_catalog_discovery

    rows = [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"]
    assert rows[0]["rate_source"] is None
    stored = _row(conn, "codex", "priced-gw", provider="gw")
    assert stored["rate_input_per_mtok"] is None
    assert stored["rate_output_per_mtok"] is None
    assert stored["rate_source"] is None
    conn.close()


def test_gateway_reports_prices_with_provider_rate_source(monkeypatch):
    _only(monkeypatch, "codex")
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    payload = _GatewayBody(json.dumps({"data": [{
        "id": "priced-gw",
        "pricing": {"input_per_mtok": 1.5, "output_per_mtok": 3.0},
    }]}).encode())
    _mock_gateway_transport(monkeypatch, lambda request, timeout: payload)
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", ())
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    rows = [row for row in run_model_catalog_discovery(conn) if row.get("provider") == "gw"]
    assert rows[0]["rate_source"] == "provider_api"
    stored = _row(conn, "codex", "priced-gw", provider="gw")
    assert stored["rate_input_per_mtok"] == 1.5
    assert stored["rate_output_per_mtok"] == 3.0
    assert stored["rate_source"] == "provider_api"
    conn.close()


def test_gateway_id_matching_priced_native_model_keeps_null_rates(monkeypatch):
    _only(monkeypatch, "codex")
    priced = ModelSpec(
        "gpt-6.1-terra", "gpt-6", "codex",
        rates=RateCard(input_per_1k=0.003, output_per_1k=0.015),
    )
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", (priced,))
    _gateway_workspace(monkeypatch, {"gw": {"base_url_env": "GW_ROOT", "model": "gw-model"}})
    _gateway_env(monkeypatch, {"GW_ROOT": "https://192.0.2.1/v1"})
    _mock_gateway_transport(monkeypatch, lambda request, timeout: _gateway_ok_body(["gpt-6.1-terra"]))
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    conn = _conn()
    from synlynk.models import run_model_catalog_discovery

    run_model_catalog_discovery(conn)
    stored = _row(conn, "codex", "gpt-6.1-terra", provider="gw")
    assert stored["discovery_source"] == "provider_api"
    assert stored["rate_input_per_mtok"] is None
    assert stored["rate_source"] is None
    conn.close()


def test_gateway_profile_named_native_is_reserved_and_preserves_native_rows(monkeypatch):
    _only(monkeypatch, "codex")
    native_priced = ModelSpec(
        "gpt-6.1-terra", "gpt-6", "codex",
        rates=RateCard(input_per_1k=0.003, output_per_1k=0.015),
    )
    native_absent = ModelSpec(
        "gpt-6.2-sol", "gpt-6", "codex",
        rates=RateCard(input_per_1k=0.005, output_per_1k=0.025),
    )
    monkeypatch.setattr("synlynk.models.BUILTIN_MODEL_CATALOG", (native_priced, native_absent))
    _gateway_workspace(monkeypatch, {
        "native": {"base_url_env": "GW_ROOT", "model": "gw-model"},
        "Native": {"base_url_env": "GW_ROOT", "model": "gw-model"},
        " native ": {"base_url_env": "GW_ROOT", "model": "gw-model"},
        "gw": {"base_url_env": "GW2_ROOT", "model": "gw-model"},
    })
    _gateway_env(monkeypatch, {
        "GW_ROOT": "https://192.0.2.1/v1",
        "GW2_ROOT": "https://192.0.2.2/v1",
    })
    requested_urls = []

    def handler(request, timeout):
        requested_urls.append(request.full_url)
        return _gateway_ok_body(["gpt-6.1-terra", "gateway-only-model"])

    _mock_gateway_transport(monkeypatch, handler)
    monkeypatch.setattr("synlynk.models.probe_cli_harness", lambda *a, **k: [])
    conn = _conn()
    from synlynk.models import (
        iter_configured_gateway_providers,
        probe_gateway_provider,
        run_model_catalog_discovery,
    )

    assert iter_configured_gateway_providers() == ("gw",)
    assert probe_gateway_provider("native") == []
    assert requested_urls == []

    rows = run_model_catalog_discovery(conn)
    assert requested_urls == ["https://192.0.2.2/v1/models"]

    kept_matching = _row(conn, "codex", "gpt-6.1-terra", provider="native")
    assert kept_matching["status"] == "active"
    assert kept_matching["discovery_source"] == "curated_fallback"
    assert kept_matching["rate_source"] == "curated_fallback"
    assert kept_matching["rate_input_per_mtok"] == 3.0
    assert kept_matching["rate_output_per_mtok"] == 15.0

    kept_absent = _row(conn, "codex", "gpt-6.2-sol", provider="native")
    assert kept_absent["status"] == "active"
    assert kept_absent["discovery_source"] == "curated_fallback"

    gateway_only_as_native = conn.execute(
        "SELECT 1 FROM harness_models WHERE harness_name='codex' AND model_id='gateway-only-model' AND provider='native'"
    ).fetchone()
    assert gateway_only_as_native is None

    gw_row = _row(conn, "codex", "gateway-only-model", provider="gw")
    assert gw_row["status"] == "active"
    assert gw_row["discovery_source"] == "provider_api"
    assert any(r["provider"] == "gw" and r["model_id"] == "gateway-only-model" for r in rows)
    conn.close()
