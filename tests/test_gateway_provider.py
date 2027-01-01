import os

import pytest


def resolve(env=None, harness="codex", **fields):
    from synlynk.providers import resolve_gateway_profile

    profile = {"base_url_env": "TEST_ROOT", "model": "test-model", **fields}
    config = {"gateway_profiles": {"test": profile}}
    return resolve_gateway_profile(config, "test", environ=env or {}).resolve_harness_env(harness)


def test_missing_profile():
    from synlynk.providers import resolve_gateway_profile

    assert resolve_gateway_profile({}, "test").resolve_harness_env("codex").status == "unconfigured"


@pytest.mark.parametrize("fields", [{"enabled": False}, {"model": " "}, {"api_key_env": "TEST_KEY"}])
def test_unconfigured_profile(fields):
    assert resolve({"TEST_ROOT": " "}, **fields).status == "unconfigured"


def test_blank_referenced_credential():
    assert resolve({"TEST_ROOT": "https://192.0.2.1/v1", "TEST_KEY": " "},
                   api_key_env="TEST_KEY").status == "unconfigured"


@pytest.mark.parametrize("root", [
    "relative", "https:///v1", "ftp://192.0.2.1", "https://marker@192.0.2.1",
    "https://192.0.2.1?", "https://192.0.2.1#", "https://192.0.2.1:bad",
])
def test_malformed_url_has_safe_validation_failure(root):
    result = resolve({"TEST_ROOT": root})
    assert result.status == "unsupported"
    assert result.validation_failed
    assert root not in result.reason


@pytest.mark.parametrize(("harness", "fields"), [
    ("codex", {"provider_type": "unknown"}),
    ("codex", {"auth_header": "unknown"}),
    ("grok", {"harnesses": ["grok"]}),
    ("claude", {"harnesses": ["claude"]}),
    ("codex", {"harnesses": []}),
])
def test_unsupported_contract(harness, fields):
    result = resolve({"TEST_ROOT": "https://192.0.2.1/v1"}, harness=harness, **fields)
    assert result.status == "unsupported"
    assert not result.env_overrides


def test_intentionally_omitted_credential_clears_inherited_auth():
    result = resolve({"TEST_ROOT": "https://192.0.2.1/v1"})
    assert result.status == "unauthenticated"
    assert result.env_overrides == {"OPENAI_BASE_URL": "https://192.0.2.1/v1"}
    assert {"OPENAI_API_KEY", "CODEX_API_KEY"} <= set(result.clear_env)


def test_authenticated_codex_handoff_is_redacted_and_does_not_mutate_environment(monkeypatch):
    from synlynk.providers import GatewayProvider, resolve_gateway_profile

    root = "https://192.0.2.1/v1"
    marker = "credential-" + "marker"
    monkeypatch.setenv("TEST_ROOT", root)
    monkeypatch.setenv("TEST_KEY", marker)
    before = dict(os.environ)
    provider = resolve_gateway_profile({"gateway_profiles": {"test": {
        "base_url_env": "TEST_ROOT", "api_key_env": "TEST_KEY",
        "model": "test-model", "fallback": "fail",
    }}}, "test")
    assert isinstance(provider, GatewayProvider)
    result = provider.resolve_harness_env("codex")
    assert result.status == "authenticated"
    assert (result.profile_name, result.default_model, result.fallback) == ("test", "test-model", "fail")
    assert result.env_overrides == {"OPENAI_BASE_URL": root, "OPENAI_API_KEY": marker}
    assert "CODEX_API_KEY" in result.clear_env
    assert dict(os.environ) == before
    for diagnostic in (repr(provider), repr(result), result.reason):
        assert marker not in diagnostic
        assert root not in diagnostic
