"""Tests for ordinary `synlynk doctor` gateway readiness (GA T21, story-a121d6d1)."""

from __future__ import annotations

import json
import socket
import subprocess
import urllib.request

import pytest

from synlynk import dispatch, doctor
from synlynk.dispatch import GatewayAttemptEvidence


SENTINEL_PROFILE = "sentinel-profile-alpha"
SENTINEL_MODEL = "sentinel-model-omega"
SENTINEL_URL_ENV = "SENTINEL_GATEWAY_URL_VAR"
SENTINEL_KEY_ENV = "SENTINEL_GATEWAY_KEY_VAR"
SENTINEL_URL = "https://sentinel-host.example.invalid:9443/v1"
SENTINEL_KEY = "sk-sentinel-secret-998877"

ALL_SENTINELS = (
    SENTINEL_PROFILE,
    SENTINEL_MODEL,
    SENTINEL_URL_ENV,
    SENTINEL_KEY_ENV,
    SENTINEL_URL,
    "sentinel-host.example.invalid",
    SENTINEL_KEY,
)


@pytest.fixture
def block_outbound_and_spawns(monkeypatch):
    """Ensure ordinary doctor makes zero outbound network calls or harness spawns."""

    def forbid_network(*args, **kwargs):
        raise AssertionError("ordinary doctor must not perform outbound network calls")

    def forbid_connect(*args, **kwargs):
        raise AssertionError("ordinary doctor must not open sockets")

    def forbid_smoke(*args, **kwargs):
        raise AssertionError("ordinary doctor must not run gateway smoke tests")

    monkeypatch.setattr(urllib.request, "urlopen", forbid_network)
    monkeypatch.setattr(socket, "create_connection", forbid_connect)
    monkeypatch.setattr("synlynk.providers.OpenAICompatibleGatewayProvider.smoke_test", forbid_smoke)
    monkeypatch.setattr("synlynk.providers.OpenAICompatibleGatewayProvider.probe_models", forbid_smoke)


def _write_workspace(tmp_path, payload):
    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir(exist_ok=True)
    (synlynk_dir / "workspace.json").write_text(json.dumps(payload), encoding="utf-8")


def _assert_redacted(check):
    combined = f"{check.message}\n{check.fix}"
    for sentinel in ALL_SENTINELS:
        assert sentinel not in combined, f"sentinel leaked into doctor output: {sentinel!r}"
    assert "live-ready" not in combined.lower()


def test_gateway_readiness_registered_in_health_checks():
    assert doctor._hc_gateway_readiness in doctor.HEALTH_CHECKS


def test_absent_profile_is_informational_and_offline_verified(tmp_path, monkeypatch, block_outbound_and_spawns):
    monkeypatch.chdir(tmp_path)
    _write_workspace(tmp_path, {"schema_version": 1})

    check = doctor._hc_gateway_readiness()
    assert check.name == "gateway_readiness"
    assert check.status == "info"
    assert "Offline-verified, live-unverified" in check.message
    assert "codex_direct" in check.message
    _assert_redacted(check)


@pytest.mark.parametrize("policy", ["codex_direct", "fail"])
def test_disabled_profile_reports_policy_and_offline_verdict(
    tmp_path, monkeypatch, block_outbound_and_spawns, policy
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SENTINEL_URL_ENV, SENTINEL_URL)
    monkeypatch.setenv(SENTINEL_KEY_ENV, SENTINEL_KEY)
    _write_workspace(tmp_path, {
        "schema_version": 1,
        "gateway_profile": SENTINEL_PROFILE,
        "gateway_profiles": {
            SENTINEL_PROFILE: {
                "base_url_env": SENTINEL_URL_ENV,
                "api_key_env": SENTINEL_KEY_ENV,
                "model": SENTINEL_MODEL,
                "enabled": False,
                "fallback": policy,
            }
        },
    })

    check = doctor._hc_gateway_readiness()
    assert check.name == "gateway_readiness"
    assert "Offline-verified, live-unverified" in check.message
    if policy == "codex_direct":
        assert check.status == "info"
        assert "codex_direct" in check.message
        assert "native codex" in check.message.lower()
    else:
        assert check.status == "warn"
        assert "fail" in check.message.lower()
        assert "block" in check.message.lower()
    _assert_redacted(check)


def test_enabled_profile_without_attempt_evidence_separates_policy_and_attempts(
    tmp_path, monkeypatch, block_outbound_and_spawns
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SENTINEL_URL_ENV, SENTINEL_URL)
    monkeypatch.setenv(SENTINEL_KEY_ENV, SENTINEL_KEY)
    _write_workspace(tmp_path, {
        "schema_version": 1,
        "gateway_profile": SENTINEL_PROFILE,
        "gateway_profiles": {
            SENTINEL_PROFILE: {
                "base_url_env": SENTINEL_URL_ENV,
                "api_key_env": SENTINEL_KEY_ENV,
                "model": SENTINEL_MODEL,
                "enabled": True,
                "fallback": "codex_direct",
            }
        },
    })

    check = doctor._hc_gateway_readiness()
    assert check.name == "gateway_readiness"
    # Configuration validity is ok while release verdict stays Offline-verified, live-unverified.
    assert check.status == "ok"
    assert "config=valid" in check.message
    assert "Offline-verified, live-unverified" in check.message
    assert "codex_direct" in check.message
    assert "pre-byte" in check.message.lower()
    assert "no possible side effects" in check.message.lower() or "no side effects" in check.message.lower()
    assert "ambiguous or post-byte" in check.message.lower()
    assert "no native retry" in check.message.lower()
    assert "attempts=none" in check.message.lower()
    _assert_redacted(check)


def test_enabled_profile_with_t19_attempt_evidence_reports_sanitized_counts(
    tmp_path, monkeypatch, block_outbound_and_spawns
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SENTINEL_URL_ENV, SENTINEL_URL)
    monkeypatch.setenv(SENTINEL_KEY_ENV, SENTINEL_KEY)
    _write_workspace(tmp_path, {
        "schema_version": 1,
        "gateway_profile": SENTINEL_PROFILE,
        "gateway_profiles": {
            SENTINEL_PROFILE: {
                "base_url_env": SENTINEL_URL_ENV,
                "api_key_env": SENTINEL_KEY_ENV,
                "model": SENTINEL_MODEL,
                "enabled": True,
                "fallback": "codex_direct",
            }
        },
    })
    (tmp_path / ".synlynk" / "telemetry.json").write_text(json.dumps([
        {
            "type": "dispatch_attempt",
            "job_id": "job-1",
            "attempt_id": "job-1:1",
            "harness": "codex",
            "gateway": SENTINEL_PROFILE,
            "model": SENTINEL_MODEL,
            "provenance": f"gateway={SENTINEL_PROFILE}",
            "outcome": "gateway_pre_byte_failure",
        },
        {
            "type": "dispatch_attempt",
            "job_id": "job-1",
            "attempt_id": "job-1:2",
            "harness": "codex",
            "gateway": "native",
            "model": "native-model",
            "fallback_reason": "gateway_pre_byte_failure",
        },
    ]), encoding="utf-8")

    check = doctor._hc_gateway_readiness()
    assert check.status == "ok"
    assert "Offline-verified, live-unverified" in check.message
    assert "attempts=1 gateway" in check.message.lower()
    assert "1 pre-byte native retry" in check.message.lower()
    _assert_redacted(check)


@pytest.mark.parametrize(("case_name", "env_set", "workspace_payload", "expected_status"), [
    (
        "missing_env_var",
        False,
        {
            "schema_version": 1,
            "gateway_profile": SENTINEL_PROFILE,
            "gateway_profiles": {
                SENTINEL_PROFILE: {
                    "base_url_env": SENTINEL_URL_ENV,
                    "api_key_env": SENTINEL_KEY_ENV,
                    "model": SENTINEL_MODEL,
                    "enabled": True,
                    "fallback": "codex_direct",
                }
            },
        },
        "warn",
    ),
    (
        "missing_selected_profile",
        True,
        {
            "schema_version": 1,
            "gateway_profile": SENTINEL_PROFILE,
            "gateway_profiles": {},
        },
        "fail",
    ),
    (
        "invalid_field_type",
        True,
        {
            "schema_version": 1,
            "gateway_profile": SENTINEL_PROFILE,
            "gateway_profiles": {
                SENTINEL_PROFILE: {
                    "base_url_env": 42,
                    "model": SENTINEL_MODEL,
                    "enabled": True,
                }
            },
        },
        "fail",
    ),
    (
        "unsupported_harness",
        True,
        {
            "schema_version": 1,
            "gateway_profile": SENTINEL_PROFILE,
            "gateway_profiles": {
                SENTINEL_PROFILE: {
                    "base_url_env": SENTINEL_URL_ENV,
                    "model": SENTINEL_MODEL,
                    "harnesses": ["claude"],
                    "enabled": True,
                }
            },
        },
        "fail",
    ),
])
def test_missing_or_invalid_local_inputs_follow_health_severity(
    tmp_path, monkeypatch, block_outbound_and_spawns,
    case_name, env_set, workspace_payload, expected_status,
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(SENTINEL_URL_ENV, raising=False)
    monkeypatch.delenv(SENTINEL_KEY_ENV, raising=False)
    if env_set:
        monkeypatch.setenv(SENTINEL_URL_ENV, SENTINEL_URL)
        monkeypatch.setenv(SENTINEL_KEY_ENV, SENTINEL_KEY)
    _write_workspace(tmp_path, workspace_payload)

    check = doctor._hc_gateway_readiness()
    assert check.status == expected_status, f"{case_name}: got {check}"
    assert "Offline-verified, live-unverified" in check.message
    _assert_redacted(check)


def test_malformed_workspace_json_fails_gateway_readiness(tmp_path, monkeypatch, block_outbound_and_spawns):
    monkeypatch.chdir(tmp_path)
    synlynk_dir = tmp_path / ".synlynk"
    synlynk_dir.mkdir()
    (synlynk_dir / "workspace.json").write_text("{not valid json", encoding="utf-8")

    check = doctor._hc_gateway_readiness()
    assert check.status == "fail"
    assert "Offline-verified, live-unverified" in check.message
    _assert_redacted(check)


@pytest.mark.parametrize(("fallback", "evidence", "cleanup_verified", "expected_eligible", "expected_phrase"), [
    (
        "codex_direct",
        GatewayAttemptEvidence(True, False, False),
        True,
        True,
        "eligible for native retry",
    ),
    (
        "codex_direct",
        GatewayAttemptEvidence(True, None, False),
        True,
        False,
        "no native retry",
    ),
    (
        "codex_direct",
        GatewayAttemptEvidence(True, False, None),
        True,
        False,
        "no native retry",
    ),
    (
        "codex_direct",
        GatewayAttemptEvidence(False, False, False),
        True,
        False,
        "no native retry",
    ),
    (
        "codex_direct",
        GatewayAttemptEvidence(True, False, False),
        False,
        False,
        "no native retry",
    ),
    (
        "codex_direct",
        GatewayAttemptEvidence(True, True, False),
        True,
        False,
        "no native retry",
    ),
    (
        "codex_direct",
        GatewayAttemptEvidence(True, False, True),
        True,
        False,
        "no native retry",
    ),
    (
        "fail",
        GatewayAttemptEvidence(True, False, False),
        True,
        False,
        "no native retry",
    ),
])
def test_fallback_descriptions_match_t19_retry_eligibility(
    fallback, evidence, cleanup_verified, expected_eligible, expected_phrase,
):
    eligible, description = doctor.classify_gateway_retry_eligibility(
        fallback, evidence, cleanup_verified=cleanup_verified,
    )
    assert eligible is expected_eligible
    assert expected_phrase in description.lower()


def test_ordinary_doctor_command_includes_gateway_readiness_and_preserves_exit_contract(
    tmp_path, monkeypatch, capsys, block_outbound_and_spawns
):
    monkeypatch.chdir(tmp_path)
    _write_workspace(tmp_path, {
        "schema_version": 1,
        "gateway_profile": SENTINEL_PROFILE,
        "gateway_profiles": {
            SENTINEL_PROFILE: {
                "base_url_env": 42,
                "model": SENTINEL_MODEL,
            }
        },
    })

    code = doctor.cmd_doctor(checks=[doctor._hc_gateway_readiness])
    out = capsys.readouterr().out
    assert code == 1
    assert "gateway_readiness" in out
    assert "Offline-verified, live-unverified" in out
    for sentinel in ALL_SENTINELS:
        assert sentinel not in out
