"""Resolve workspace gateway profiles and describe child environment changes."""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin, urlsplit

if TYPE_CHECKING:
    from synlynk.models import ModelSpec

from synlynk.config_schema import (
    _GATEWAY_PROFILE_FIELDS,
    effective_gateway_profile,
    validate_fields,
)

GatewayStatus = Literal["unconfigured", "unsupported", "unauthenticated", "authenticated"]
GatewayFallback = Literal["codex_direct", "fail"]
SmokeVerdict = Literal["PASS", "WARN", "FAIL"]


@dataclass(frozen=True)
class SmokeResult:
    verdict: SmokeVerdict
    diagnostic: str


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

    def probe_models(self, timeout: float = 5.0) -> list[ModelSpec]:
        """GET <api-root>/models. Unusable results are an empty list.

        Redirects and the response body share one deadline. A malformed
        redirect is an advisory empty result and is not followed.
        The network call runs on a daemon thread so a read stuck inside
        chunk framing cannot hold the caller past that deadline.
        """
        if self._failure or not self.base_url:
            return []
        holder: dict = {}
        worker = threading.Thread(
            target=self._probe_models_within,
            args=(timeout, holder),
            daemon=True,
        )
        worker.start()
        worker.join(timeout if timeout > 0 else 0)
        if worker.is_alive():
            response = holder.get("response")
            if response is not None:
                # close() can block on the thread stuck in read, so it must
                # not run on the caller. A late body is ignored either way.
                threading.Thread(
                    target=_close_response, args=(response,), daemon=True,
                ).start()
            return []
        result = holder.get("result")
        return result if isinstance(result, list) else []

    def smoke_test(self, timeout: float = 30) -> SmokeResult:
        """Check the Codex Responses path with fixed, redacted diagnostics."""
        if self._failure:
            return SmokeResult("FAIL" if self.validation_failed else "WARN", self._failure[1])
        if not self.base_url or not self.default_model:
            return SmokeResult("WARN", "Gateway profile is unconfigured.")

        try:
            with TemporaryDirectory(prefix="synlynk-gateway-") as directory:
                env = os.environ.copy()
                env.pop("CODEX_API_KEY", None)
                env.update(
                    CODEX_HOME=directory,
                    OPENAI_BASE_URL=self.base_url,
                    OPENAI_API_KEY=self.credential,
                )
                result = subprocess.run(
                    ["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                     "--sandbox", "read-only", "-m", self.default_model,
                     "Reply with exactly OK."],
                    cwd=directory, env=env, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, errors="replace", timeout=timeout,
                )
        except subprocess.TimeoutExpired:
            return SmokeResult("WARN", "Gateway smoke test timed out.")
        except (OSError, ValueError):
            return SmokeResult("FAIL", "Could not run the Codex CLI.")
        if result.returncode == 0 and result.stdout.strip() == "OK":
            return SmokeResult("PASS", "Codex gateway responded.")
        if result.returncode != 0 and any(
            reason in result.stderr.lower() for reason in (
                "connection refused", "network is unreachable", "no route to host",
                "failed to lookup address", "could not resolve host", "connection timed out",
            )
        ):
            return SmokeResult("WARN", "Gateway is unreachable.")
        return SmokeResult("FAIL", "Codex gateway smoke test failed.")

    def _probe_models_within(self, timeout: float, holder: dict) -> None:
        try:
            holder["result"] = self._probe_models_blocking(timeout, holder)
        except Exception:
            holder["result"] = []

    def _probe_models_blocking(self, timeout: float, holder: dict) -> list[ModelSpec]:
        from synlynk.models import (
            ContextGeometry,
            ModelSpec,
            _meta_from_mapping,
            is_plausible_model_id,
        )

        url = self.base_url.rstrip("/") + "/models"
        headers = {}
        if self.credential:
            headers["Authorization"] = f"Bearer {self.credential}"
        origin = _origin(url)
        deadline = time.monotonic() + timeout
        for _ in range(5):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return []
            request = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with _open_request(request, remaining) as response:
                    holder["response"] = response
                    raw = _read_bounded(response, deadline)
                    if raw is None:
                        return []
            except urllib.error.HTTPError as exc:
                location = exc.headers.get("Location") if exc.headers else None
                if exc.code not in {301, 302, 303, 307, 308} or not location:
                    return []
                try:
                    target = urljoin(url, location)
                except ValueError:
                    return []
                target_origin = _origin(target)
                if target_origin is None:
                    return []
                if target_origin != origin:
                    headers.pop("Authorization", None)
                url = target
                continue
            except (OSError, TimeoutError, urllib.error.URLError, ValueError, http.client.HTTPException):
                return []
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError, AttributeError):
                return []
            rows = _model_rows(payload)
            if rows is None:
                return []
            specs = []
            seen = set()
            for item in rows:
                if not isinstance(item, dict):
                    continue
                model_id = item.get("id") or item.get("name")
                if not is_plausible_model_id(model_id) or model_id in seen:
                    continue
                seen.add(model_id)
                meta = _meta_from_mapping(item)
                prices = {
                    key: meta[key] for key in (
                        "input_per_mtok", "output_per_mtok", "cache_read_per_mtok",
                        "cache_write_per_mtok", "tool_use_per_mtok",
                    ) if key in meta
                }
                context = None
                if "context_window_tokens" in meta or "max_output_tokens" in meta:
                    context = ContextGeometry(
                        int(meta.get("context_window_tokens") or 0),
                        int(meta.get("max_output_tokens") or 0),
                    )
                specs.append(ModelSpec(
                    model_id, "discovered", self.harnesses[0] if self.harnesses else "codex",
                    context_geometry=context,
                    discovered=True,
                    discovery_source="provider_api",
                    probe_rates=prices or None,
                ))
            return specs
        return []


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _close_response(response):
    """Best-effort close. Must not run on the caller of a timed-out probe."""
    try:
        raw = getattr(getattr(response, "fp", None), "raw", None)
        sock = getattr(raw, "_sock", None)
        shutdown = getattr(sock, "shutdown", None)
        if callable(shutdown):
            shutdown(2)  # SHUT_RDWR, unblocks a peer read without importing socket
    except OSError:
        pass
    try:
        response.close()
    except OSError:
        pass


def _open_request(request, timeout):
    """Open one response and leave redirect policy to the caller."""
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=timeout)


_READ_CHUNK = 8192


def _read_bounded(response, deadline):
    """Read the body in chunks, stopping when the shared deadline has passed.

    Uses single-syscall ``read1`` when available and resets socket timeouts
    (including ``response.fp.raw._sock``) to the remaining budget before each
    read so trickling or stalled peers return promptly at the deadline.
    """
    chunks = []
    reader = getattr(response, "read1", None)
    if not callable(reader):
        reader = response.read
    fp = getattr(response, "fp", None)
    raw = getattr(fp, "raw", None)
    timeout_targets = (
        response,
        fp,
        raw,
        getattr(raw, "_sock", None),
        getattr(response, "_sock", None),
    )
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        for candidate in timeout_targets:
            setter = getattr(candidate, "settimeout", None)
            if not callable(setter):
                continue
            try:
                setter(remaining)
            except (OSError, TypeError):
                continue
        try:
            chunk = reader(_READ_CHUNK)
        except (OSError, TimeoutError, ValueError, http.client.HTTPException):
            return None
        if time.monotonic() >= deadline:
            return None
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _origin(url: str) -> tuple[str, str, int | None] | None:
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            return None
        return (parts.scheme, parts.hostname.lower(), parts.port)
    except ValueError:
        return None


def _model_rows(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        rows = payload.get("data", payload.get("models"))
        if isinstance(rows, list):
            return rows
    return None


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
) -> OpenAICompatibleGatewayProvider:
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
