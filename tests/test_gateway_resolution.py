"""Tests for gateway resolution and target keys (gh:#6184 T2)."""

import sqlite3

from synlynk.gateway import (
    gateway_from_discovery_source,
    resolve_gateway,
    resolve_target_key,
    target_key,
)
from synlynk.models import EntitlementTier, ModelSpec


def test_gateway_from_discovery_source_maps_local_and_gateway_sources():
    assert gateway_from_discovery_source("ollama:/api/tags") == "ollama"
    assert gateway_from_discovery_source("ollama") == "ollama"
    assert gateway_from_discovery_source("omlx:/v1/models") == "omlx"
    assert gateway_from_discovery_source("omlx:/api/models") == "omlx"
    assert gateway_from_discovery_source("omlx:filesystem") == "omlx"
    assert gateway_from_discovery_source("vllm") == "vllm"
    assert gateway_from_discovery_source("vllm:http://localhost:8000/models") == "vllm:localhost:8000"
    assert gateway_from_discovery_source("openrouter:api") == "openrouter"
    assert (
        gateway_from_discovery_source("openai_gateway:http://dgx-spark.local:8000/v1/models")
        == "openai_compatible:dgx-spark.local:8000"
    )
    assert (
        gateway_from_discovery_source("local_ai:http://127.0.0.1:8080/v1/models")
        == "openai_compatible:127.0.0.1:8080"
    )
    assert (
        gateway_from_discovery_source("openai_compatible:http://user:secret@studio.local:9000/v1")
        == "openai_compatible:studio.local:9000"
    )
    assert (
        gateway_from_discovery_source("openai_compatible:my-box.local")
        == "openai_compatible:my-box.local"
    )
    assert gateway_from_discovery_source("cli:codex") is None
    assert gateway_from_discovery_source("curated_fallback") is None
    assert gateway_from_discovery_source("config_file") is None
    assert gateway_from_discovery_source(None) is None


def test_resolve_gateway_defaults_vendor_harnesses_to_native():
    for harness in ("claude", "codex", "agy", "grok", "muse"):
        assert resolve_gateway(harness, "some-model", {}) == "native"
        # Unrelated local runtime env vars must not hijack vendor CLI harnesses.
        assert resolve_gateway(
            harness,
            "some-model",
            {"OLLAMA_HOST": "http://127.0.0.1:11434", "OMLX_BASE_URL": "http://127.0.0.1:8000"},
        ) == "native"


def test_resolve_gateway_vendor_proxy_base_url():
    assert (
        resolve_gateway("codex", "gpt-6.2-sol", {"OPENAI_BASE_URL": "http://dgx-spark.local:8000/v1"})
        == "openai_compatible:dgx-spark.local:8000"
    )
    assert (
        resolve_gateway("codex", "gpt-6.2-sol", {"OPENAI_BASE_URL": "https://openrouter.ai/api/v1"})
        == "openrouter"
    )
    assert (
        resolve_gateway("codex", "gpt-6.2-sol", {"OPENAI_BASE_URL": "https://api.openai.com/v1"})
        == "native"
    )


def test_resolve_gateway_openrouter_harness():
    assert resolve_gateway("openrouter", "deepseek/deepseek-r1", {}) == "openrouter"


def test_resolve_gateway_derives_local_gateways_from_modelspec_and_env():
    ollama_spec = ModelSpec(
        "qwen2.5",
        "qwen2-5",
        "local",
        locality="on_device_local",
        entitlement_tier=EntitlementTier.ZERO_COST_LOCAL,
        discovered=True,
        discovery_source="ollama:/api/tags",
    )
    omlx_spec = ModelSpec(
        "qwen2.5",
        "qwen2-5",
        "local",
        locality="on_device_local",
        entitlement_tier=EntitlementTier.ZERO_COST_LOCAL,
        discovered=True,
        discovery_source="omlx:/v1/models",
    )
    dgx_spec = ModelSpec(
        "qwen2.5",
        "qwen2-5",
        "local",
        locality="on_device_local",
        entitlement_tier=EntitlementTier.ZERO_COST_LOCAL,
        discovered=True,
        discovery_source="openai_gateway:http://dgx-spark.local:8000/v1/models",
    )

    assert resolve_gateway("local", ollama_spec, {}) == "ollama"
    assert resolve_gateway("local", omlx_spec, {}) == "omlx"
    assert resolve_gateway("local", dgx_spec, {}) == "openai_compatible:dgx-spark.local:8000"

    assert resolve_gateway("local", "qwen2.5", {"OLLAMA_HOST": "http://127.0.0.1:11434"}) == "ollama"
    assert resolve_gateway("local", "qwen2.5", {"OMLX_BASE_URL": "http://127.0.0.1:8000"}) == "omlx"
    assert resolve_gateway("local", "qwen2.5", {"VLLM_BASE_URL": "http://localhost:8000"}) == "vllm"
    assert (
        resolve_gateway("local", "qwen2.5", {"SYNLYNK_LOCAL_AI_URL": "http://127.0.0.1:8080/v1"})
        == "openai_compatible:127.0.0.1:8080"
    )
    assert (
        resolve_gateway("local", "qwen2.5", {"SYNLYNK_DISCOVERY_SOURCE": "omlx:filesystem"})
        == "omlx"
    )
    assert resolve_gateway("local", "qwen2.5", {}) == "native"


def test_resolve_gateway_reads_discovery_source_from_db_when_conn_provided():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE models (model_id TEXT PRIMARY KEY, harness_binding TEXT, discovery_source TEXT)"
    )
    conn.execute(
        "INSERT INTO models (model_id, harness_binding, discovery_source) "
        "VALUES ('deepseek-r1', 'local', 'ollama:/api/tags')"
    )
    conn.commit()

    assert resolve_gateway("local", "deepseek-r1", {}, conn=conn) == "ollama"
    conn.close()


def test_two_vllm_endpoints_serving_one_model_have_distinct_target_keys():
    key_a = resolve_target_key("local", {
        "model_id": "qwen2.5",
        "discovery_source": "vllm:http://host-a.local:8000/models",
    }, {})
    key_b = resolve_target_key("local", {
        "model_id": "qwen2.5",
        "discovery_source": "vllm:http://host-b.local:8000/models",
    }, {})
    assert key_a != key_b
    assert key_a == ("local", "vllm:host-a.local:8000", "qwen2.5")
    assert key_b == ("local", "vllm:host-b.local:8000", "qwen2.5")


def test_two_gateways_serving_one_model_yield_two_distinct_target_keys():
    ollama_spec = ModelSpec(
        "qwen2.5",
        "qwen2-5",
        "local",
        locality="on_device_local",
        entitlement_tier=EntitlementTier.ZERO_COST_LOCAL,
        discovered=True,
        discovery_source="ollama:/api/tags",
    )
    omlx_spec = ModelSpec(
        "qwen2.5",
        "qwen2-5",
        "local",
        locality="on_device_local",
        entitlement_tier=EntitlementTier.ZERO_COST_LOCAL,
        discovered=True,
        discovery_source="omlx:/v1/models",
    )
    key_ollama = resolve_target_key("local", ollama_spec, {})
    key_omlx = resolve_target_key("local", omlx_spec, {})
    assert key_ollama == ("local", "ollama", "qwen2.5")
    assert key_omlx == ("local", "omlx", "qwen2.5")
    assert key_ollama != key_omlx

    # Same model across two OpenAI-compatible hosts
    key_host_a = resolve_target_key("local", "deepseek-r1", {"OPENAI_BASE_URL": "http://dgx-a.local:8000/v1"})
    key_host_b = resolve_target_key("local", "deepseek-r1", {"OPENAI_BASE_URL": "http://dgx-b.local:8000/v1"})
    assert key_host_a == ("local", "openai_compatible:dgx-a.local:8000", "deepseek-r1")
    assert key_host_b == ("local", "openai_compatible:dgx-b.local:8000", "deepseek-r1")
    assert key_host_a != key_host_b

    # Same model via native harness vs OpenRouter gateway
    key_native = target_key("claude", resolve_gateway("claude", "claude-sonnet-5", {}), "claude-sonnet-5")
    key_openrouter = target_key("openrouter", resolve_gateway("openrouter", "claude-sonnet-5", {}), "claude-sonnet-5")
    assert key_native == ("claude", "native", "claude-sonnet-5")
    assert key_openrouter == ("openrouter", "openrouter", "claude-sonnet-5")
    assert key_native != key_openrouter


def test_explicit_gateway_profile_yields_profile_identity():
    assert (
        resolve_gateway("codex", "alias-small", {}, gateway_profile="primary")
        == "primary"
    )
    assert resolve_target_key(
        "codex", "alias-small", {}, gateway_profile="primary"
    ) == ("codex", "primary", "alias-small")


def test_gateway_profile_identity_beats_shared_api_root():
    shared_env = {"OPENAI_BASE_URL": "http://gateway.local:8000/v1"}
    key_a = resolve_target_key(
        "codex", "alias-small", shared_env, gateway_profile="primary"
    )
    key_b = resolve_target_key(
        "codex", "alias-small", shared_env, gateway_profile="secondary"
    )
    assert key_a == ("codex", "primary", "alias-small")
    assert key_b == ("codex", "secondary", "alias-small")
    assert key_a != key_b


def test_provider_carrying_profile_name_beats_endpoint_heuristic():
    env = {"OPENAI_BASE_URL": "http://gateway.local:8000/v1"}
    assert (
        resolve_gateway(
            "codex", {"model_id": "alias-small", "provider": "primary"}, env
        )
        == "primary"
    )
    assert resolve_target_key(
        "codex", {"model_id": "alias-small", "provider": "primary"}, env
    ) == ("codex", "primary", "alias-small")


def test_profile_identity_preserved_for_native_catalog_model():
    # ``gpt-6.2-sol`` ships in the native Codex catalog; explicit profile
    # provenance must still attribute telemetry to the workspace profile.
    assert (
        resolve_gateway(
            "codex", {"model_id": "gpt-6.2-sol", "provider": "primary"}, {}
        )
        == "primary"
    )
    assert resolve_target_key(
        "codex", {"model_id": "gpt-6.2-sol", "provider": "primary"}, {}
    ) == ("codex", "primary", "gpt-6.2-sol")


def test_model_mapping_gateway_profile_key_beats_endpoint_heuristic():
    env = {"OPENAI_BASE_URL": "http://gateway.local:8000/v1"}
    assert (
        resolve_gateway(
            "codex", {"model_id": "alias-small", "gateway_profile": "primary"}, env
        )
        == "primary"
    )
