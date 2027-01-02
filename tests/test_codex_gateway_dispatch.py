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
