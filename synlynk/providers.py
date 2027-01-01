"""Resolve workspace gateway profiles and describe child environment changes."""

import os
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from synlynk.config_schema import (
    _GATEWAY_PROFILE_FIELDS,
    effective_gateway_profile,
    validate_fields,
)

GatewayStatus = Literal["unconfigured", "unsupported", "unauthenticated", "authenticated"]
GatewayFallback = Literal["codex_direct", "fail"]


@dataclass(frozen=True)
class HarnessEnvResolution:
    """Apply clear_env before env_overrides to a copy of the child environment."""

    status: GatewayStatus
    reason: str
    profile_name: str = field(repr=False)
    default_model: str | None = field(repr=False)
    fallback: GatewayFallback
    env_overrides: Mapping[str, str] = field(default_factory=dict, repr=False)
    clear_env: tuple[str, ...] = ()
    validation_failed: bool = False


class GatewayProvider(ABC):
    @abstractmethod
    def resolve_harness_env(self, harness: str) -> HarnessEnvResolution:
        """Resolve a route without changing the process environment."""


@dataclass(frozen=True, repr=False)
class OpenAICompatibleGatewayProvider(GatewayProvider):
    profile_name: str
    default_model: str | None = None
    fallback: GatewayFallback = "codex_direct"
    harnesses: tuple[str, ...] = ()
    base_url: str = ""
    credential: str = ""
    _failure: tuple[GatewayStatus, str] | None = None
    validation_failed: bool = False

    def resolve_harness_env(self, harness: str) -> HarnessEnvResolution:
        identity = (self.profile_name, self.default_model, self.fallback)
        if self._failure:
            status, reason = self._failure
            return HarnessEnvResolution(
                status, reason, *identity, validation_failed=self.validation_failed,
            )
        # A catalog binding alone does not establish direct wire compatibility.
        if harness != "codex" or harness not in self.harnesses:
            return HarnessEnvResolution("unsupported", "Unsupported gateway harness.", *identity)

        overrides = {"OPENAI_BASE_URL": self.base_url}
        if self.credential:
            overrides["OPENAI_API_KEY"] = self.credential
            status, reason = "authenticated", "Gateway Bearer credential resolved."
        else:
            status, reason = "unauthenticated", "Gateway credential reference omitted."
        return HarnessEnvResolution(
            status, reason, *identity, env_overrides=overrides,
            clear_env=("CODEX_API_KEY", "OPENAI_API_KEY"),
        )


def _valid_api_root(url: str) -> bool:
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        return False
    try:
        endpoint = urlsplit(url)
        port = endpoint.port
        return (
            endpoint.scheme in {"http", "https"}
            and bool(endpoint.hostname)
            and endpoint.username is None
            and (port is None or port > 0)
            and not any(char in url for char in "?#\\")
        )
    except ValueError:
        return False


def resolve_gateway_profile(
    config: Mapping[str, object], profile_name: str, *,
    environ: Mapping[str, str] | None = None,
) -> GatewayProvider:
    """Resolve a workspace profile with fixed, redacted diagnostics."""
    profiles = config.get("gateway_profiles", {})
    profile = profiles.get(profile_name) if isinstance(profiles, Mapping) else profiles
    if isinstance(profiles, Mapping) and profile_name not in profiles:
        return OpenAICompatibleGatewayProvider(
            profile_name, _failure=("unconfigured", "Gateway profile is missing."),
        )
    if not isinstance(profile, dict):
        return OpenAICompatibleGatewayProvider(
            profile_name, _failure=("unsupported", "Invalid gateway profile."),
            validation_failed=True,
        )

    model = profile.get("model")
    fallback: GatewayFallback = "fail" if profile.get("fallback") == "fail" else "codex_direct"
    identity = (profile_name, model if isinstance(model, str) else None, fallback)
    unconfigured = ("unconfigured", "Gateway profile is disabled or incomplete.")
    if profile.get("enabled") is False:
        return OpenAICompatibleGatewayProvider(*identity, _failure=unconfigured)
    if any(
        key not in profile or (isinstance(profile[key], str) and not profile[key].strip())
        for key in ("base_url_env", "model")
    ):
        return OpenAICompatibleGatewayProvider(*identity, _failure=unconfigured)
    if validate_fields(profile, _GATEWAY_PROFILE_FIELDS):
        return OpenAICompatibleGatewayProvider(
            *identity, _failure=("unsupported", "Invalid gateway profile."),
            validation_failed=True,
        )

    effective = effective_gateway_profile(profile)
    env = os.environ if environ is None else environ
    url = env.get(effective["base_url_env"], "").strip()
    if url and not _valid_api_root(url):
        return OpenAICompatibleGatewayProvider(
            *identity, _failure=("unsupported", "Invalid gateway base URL."),
            validation_failed=True,
        )
    if effective["provider_type"] != "openai_compatible" or "auth_header" in effective:
        return OpenAICompatibleGatewayProvider(
            *identity, _failure=("unsupported", "Unsupported gateway protocol or auth contract."),
        )
    key_ref = effective.get("api_key_env")
    credential = env.get(key_ref, "") if key_ref else ""
    if not url or (key_ref and not credential.strip()):
        return OpenAICompatibleGatewayProvider(*identity, _failure=unconfigured)
    return OpenAICompatibleGatewayProvider(
        *identity, harnesses=tuple(effective["harnesses"]), base_url=url, credential=credential,
    )
