"""Registry-driven OpenRouter dispatch, gateway resolution, and connectivity probes."""

import json
import os
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any, Optional


GATEWAY_TIMEOUT_SECONDS = 30
NATIVE_GATEWAY = "native"

_DIRECT_DISCOVERY_GATEWAYS = ("ollama", "omlx", "vllm", "openrouter", "native")
_OPENAI_COMPATIBLE_PREFIXES = ("openai_compatible:", "openai_gateway:", "local_ai:")
_VENDOR_HARNESSES = frozenset({"claude", "codex", "agy", "grok", "muse"})
_LOCAL_HARNESSES = frozenset({"local", "aider", "synlynk", "gateway", ""})
_VENDOR_PROXY_ENV_KEYS = {
    "codex": "OPENAI_BASE_URL",
    "claude": "ANTHROPIC_BASE_URL",
    "agy": "GEMINI_BASE_URL",
}
_VENDOR_NATIVE_HOSTS = frozenset({
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "api.x.ai",
})


def _extract_host(raw: str) -> str:
    """Return lowercased ``host[:port]`` from a URL or host string without credentials."""
    candidate = raw.strip()
    if not candidate:
        return ""
    if "://" not in candidate:
        candidate = f"//{candidate}"
    parsed = urllib.parse.urlsplit(candidate)
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return ""
    try:
        port = parsed.port
    except ValueError:
        port = None
    return f"{host}:{port}" if port is not None else host


def _gateway_from_endpoint(endpoint: str) -> str:
    """Map an OpenAI-compatible or gateway endpoint URL to a gateway identifier."""
    host = _extract_host(endpoint)
    if host and ("openrouter.ai" == host or host.endswith(".openrouter.ai") or host.startswith("openrouter.ai:")):
        return "openrouter"
    return f"openai_compatible:{host}" if host else "openai_compatible"


def gateway_from_discovery_source(discovery_source: Optional[str]) -> Optional[str]:
    """Derive a gateway identifier from a model ``discovery_source`` string.

    Returns ``None`` for non-gateway discovery metadata such as ``cli:*``,
    ``config_file``, or ``curated_fallback``.
    """
    if not isinstance(discovery_source, str):
        return None
    src = discovery_source.strip()
    if not src:
        return None
    lower = src.lower()

    if lower.startswith("vllm:"):
        host = _extract_host(src.split(":", 1)[1])
        return f"vllm:{host}" if host else "vllm"

    for prefix in _DIRECT_DISCOVERY_GATEWAYS:
        if lower == prefix or lower.startswith(f"{prefix}:"):
            return prefix

    if lower == "openai_compatible":
        return "openai_compatible"

    for prefix in _OPENAI_COMPATIBLE_PREFIXES:
        if lower.startswith(prefix):
            return _gateway_from_endpoint(src.split(":", 1)[1])

    return None


def _extract_model_meta(model: Any) -> tuple[str, Optional[str], Optional[str]]:
    """Return ``(model_id, discovery_source, provider)`` from a model name, dict, or ModelSpec."""
    if model is None:
        return "", None, None
    if isinstance(model, str):
        return model.strip(), None, None
    if isinstance(model, Mapping):
        model_id = str(model.get("model_id") or model.get("model") or "").strip()
        return model_id, model.get("discovery_source"), model.get("provider")
    model_id = str(getattr(model, "model_id", "") or "").strip()
    return (
        model_id,
        getattr(model, "discovery_source", None),
        getattr(model, "provider", None),
    )


def _extract_profile_name(model: Any) -> Optional[str]:
    """Return explicit workspace profile provenance carried by a model value."""
    candidates: list[Any] = []
    if isinstance(model, Mapping):
        for key in ("gateway_profile", "profile_name", "gateway_profile_name"):
            candidates.append(model.get(key))
    else:
        for key in ("gateway_profile", "profile_name", "gateway_profile_name"):
            try:
                candidates.append(getattr(model, key, None))
            except Exception:
                candidates.append(None)
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return None


def _lookup_db_discovery(
    conn: sqlite3.Connection,
    harness_norm: str,
    model_id: str,
) -> tuple[Optional[str], Optional[str]]:
    """Look up ``(discovery_source, provider)`` for a model in ``harness_models`` or ``models``."""
    try:
        has_hm = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harness_models'"
        ).fetchone()
        if has_hm:
            hm_cols = {row[1] for row in conn.execute("PRAGMA table_info(harness_models)").fetchall()}
            provider_expr = "provider" if "provider" in hm_cols else "NULL"
            status_order = "CASE WHEN status='active' THEN 0 ELSE 1 END, " if "status" in hm_cols else ""
            if harness_norm:
                row = conn.execute(
                    f"SELECT discovery_source, {provider_expr} FROM harness_models "
                    f"WHERE lower(harness_name) = ? AND model_id = ? "
                    f"ORDER BY {status_order}rowid DESC LIMIT 1",
                    (harness_norm, model_id),
                ).fetchone()
                if row:
                    return row[0], row[1]
            row = conn.execute(
                f"SELECT discovery_source, {provider_expr} FROM harness_models "
                f"WHERE model_id = ? ORDER BY {status_order}rowid DESC LIMIT 1",
                (model_id,),
            ).fetchone()
            if row:
                return row[0], row[1]

        has_models = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='models'"
        ).fetchone()
        if has_models:
            if harness_norm:
                row = conn.execute(
                    "SELECT discovery_source FROM models "
                    "WHERE lower(harness_binding) = ? AND model_id = ? LIMIT 1",
                    (harness_norm, model_id),
                ).fetchone()
                if row:
                    return row[0], None
            row = conn.execute(
                "SELECT discovery_source FROM models WHERE model_id = ? LIMIT 1",
                (model_id,),
            ).fetchone()
            if row:
                return row[0], None
    except sqlite3.Error:
        return None, None
    return None, None


def _env_value(environ: Mapping[str, str], key: str) -> str:
    raw = environ.get(key)
    return raw.strip() if isinstance(raw, str) else ""


def resolve_gateway(
    harness: Optional[str],
    model: Any = None,
    env: Optional[Mapping[str, str]] = None,
    *,
    discovery_source: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    gateway_profile: Optional[str] = None,
    profile_name: Optional[str] = None,
) -> str:
    """Resolve the gateway identifier for a ``(harness, model, env)`` target.

    Derives local and OpenAI-compatible gateways from ``discovery_source`` (either
    passed directly, carried on a ``ModelSpec``/mapping, via ``SYNLYNK_DISCOVERY_SOURCE``,
    or stored in ``harness_models``/``models`` when ``conn`` is provided), falling back
    to harness-scoped environment signals and ``'native'`` by default.

    Explicit workspace profile provenance (``gateway_profile``/``profile_name``,
    a ``gateway_profile``/``profile_name`` key on a model mapping, or
    ``SYNLYNK_GATEWAY_PROFILE``) wins ahead of endpoint heuristics so telemetry
    keeps the ``(harness, profile_name, model)`` identity even when profiles
    share one API root or a model also exists in the native catalog.
    """
    harness_norm = (harness or "").strip().lower()
    environ: Mapping[str, str] = os.environ if env is None else env
    model_id, model_source, model_provider = _extract_model_meta(model)

    explicit_profile = (
        (gateway_profile or "").strip()
        or (profile_name or "").strip()
        or (_extract_profile_name(model) or "")
        or _env_value(environ, "SYNLYNK_GATEWAY_PROFILE")
    )
    if explicit_profile:
        return explicit_profile

    effective_source = (
        (discovery_source or "").strip()
        or (model_source or "").strip()
        or _env_value(environ, "SYNLYNK_DISCOVERY_SOURCE")
        or _env_value(environ, "DISCOVERY_SOURCE")
        or _env_value(environ, "discovery_source")
    )
    effective_provider_raw = (model_provider or "").strip()

    if not effective_source and conn is not None and model_id:
        db_source, db_provider = _lookup_db_discovery(conn, harness_norm, model_id)
        if db_source:
            effective_source = str(db_source).strip()
        if not effective_provider_raw and db_provider:
            effective_provider_raw = str(db_provider).strip()
    effective_provider = effective_provider_raw.lower()

    derived = gateway_from_discovery_source(effective_source)
    if derived is not None:
        return derived

    if effective_provider and effective_provider != NATIVE_GATEWAY:
        if effective_provider == "openrouter":
            return "openrouter"
        provider_derived = gateway_from_discovery_source(effective_provider)
        if provider_derived is not None:
            return provider_derived
        return effective_provider_raw

    explicit_gateway = _env_value(environ, "SYNLYNK_GATEWAY")
    if explicit_gateway:
        return explicit_gateway

    if harness_norm == "openrouter":
        return "openrouter"

    if harness_norm in _VENDOR_HARNESSES:
        proxy_key = _VENDOR_PROXY_ENV_KEYS.get(harness_norm)
        if proxy_key:
            proxy_url = _env_value(environ, proxy_key)
            if proxy_url:
                host = _extract_host(proxy_url)
                hostname = host.split(":", 1)[0] if host else ""
                if hostname not in _VENDOR_NATIVE_HOSTS:
                    return _gateway_from_endpoint(proxy_url)
        return NATIVE_GATEWAY

    if harness_norm in _LOCAL_HARNESSES:
        if _env_value(environ, "VLLM_BASE_URL"):
            return "vllm"
        if _env_value(environ, "OLLAMA_HOST"):
            return "ollama"
        if _env_value(environ, "OMLX_BASE_URL") or _env_value(environ, "OMLX_MODELS_DIR"):
            return "omlx"
        endpoint_url = _env_value(environ, "OPENAI_BASE_URL") or _env_value(
            environ, "SYNLYNK_LOCAL_AI_URL"
        )
        if endpoint_url:
            return _gateway_from_endpoint(endpoint_url)
        if _env_value(environ, "OPENROUTER_BASE_URL"):
            return "openrouter"

    return NATIVE_GATEWAY


def target_key(
    harness: Optional[str],
    gateway: Optional[str],
    model: Optional[str],
) -> tuple[str, str, str]:
    """Build the canonical ``(harness, gateway, model)`` routing target key."""
    return (
        (harness or "").strip(),
        (gateway or "").strip() or NATIVE_GATEWAY,
        (model or "").strip(),
    )


def resolve_target_key(
    harness: Optional[str],
    model: Any = None,
    env: Optional[Mapping[str, str]] = None,
    *,
    discovery_source: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    gateway_profile: Optional[str] = None,
    profile_name: Optional[str] = None,
) -> tuple[str, str, str]:
    """Resolve the canonical ``(harness, gateway, model)`` target key."""
    model_id, _, _ = _extract_model_meta(model)
    gateway = resolve_gateway(
        harness,
        model,
        env,
        discovery_source=discovery_source,
        conn=conn,
        gateway_profile=gateway_profile,
        profile_name=profile_name,
    )
    return target_key(harness, gateway, model_id)


def _read_gateway_config(config_path: str) -> dict:
    """Return the ``gateways`` mapping from a registry file.

    Missing, malformed, or unreadable registries are treated as having no
    configured gateways so the command remains safe to run in any checkout.
    """
    try:
        with open(config_path, "r", encoding="utf-8") as registry_file:
            payload = json.load(registry_file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}

    gateways = payload.get("gateways", {})
    return gateways if isinstance(gateways, dict) else {}


def _probe_gateway(name: str, cfg: dict) -> int:
    """Probe one gateway, returning zero on success and one on failure."""
    if not cfg.get("enabled", False):
        print(f"  - {name}: disabled (skipped)")
        return 0

    api_key_env = cfg.get("api_key_env", "")
    api_key = os.environ.get(api_key_env) if api_key_env else None
    if not api_key:
        print(f"  ✗ {name}: {api_key_env} not set in environment")
        return 1

    base_url = cfg.get("base_url")
    if not base_url:
        print(f"  ✗ {name}: base_url is not configured")
        return 1

    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/models",
        method="GET",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as exc:
        print(f"  ✗ {name}: unreachable — {exc}")
        return 1

    models = payload.get("data", []) if isinstance(payload, dict) else []
    model_ids = [model.get("id", "?") for model in models[:5]]
    print(f"  ✓ {name}: reachable ({len(models)} models available)")
    if model_ids:
        print(f"    top models: {', '.join(model_ids)}")
    if not cfg.get("dispatch_active", False):
        print(f"  ⚠ {name}: dispatch integration not yet active (enable with 'synlynk configure openrouter')")
    return 0


def cmd_gateway_probe(gateway: str = None, config_path: str = ".synlynk/registry.json") -> int:
    """Probe one named gateway or every configured gateway."""
    gateways = _read_gateway_config(config_path)
    if not gateways:
        print("  No gateways configured in registry.json")
        return 0

    if gateway is not None and gateway not in gateways:
        print(f"  ✗ Unknown gateway: {gateway!r}. Available: {list(gateways)}")
        return 1

    targets = {gateway: gateways[gateway]} if gateway else gateways
    exit_code = 0
    for name, cfg in targets.items():
        result = _probe_gateway(name, cfg)
        if result != 0:
            exit_code = result
    return exit_code


def dispatch_openrouter(
    model: str,
    messages: list,
    config_path: str = ".synlynk/registry.json",
    timeout: int = GATEWAY_TIMEOUT_SECONDS,
) -> dict:
    """Send a chat completion through OpenRouter, trying configured models in order.

    The requested model is always attempted first. Distinct IDs in the gateway
    ``models`` list follow it and act as the fallback chain.
    """
    gateways = _read_gateway_config(config_path)
    cfg = gateways.get("openrouter", {})
    if not cfg.get("enabled", False):
        raise RuntimeError("OpenRouter gateway is disabled")
    if not cfg.get("dispatch_active", False):
        raise RuntimeError("OpenRouter dispatch is not active; use 'synlynk gateway probe' to check connectivity")

    api_key_env = cfg.get("api_key_env", "")
    api_key = os.environ.get(api_key_env) if api_key_env else None
    if not api_key:
        raise RuntimeError(f"{api_key_env or 'OpenRouter API key'} not set in environment")
    base_url = cfg.get("base_url")
    if not base_url:
        raise RuntimeError("OpenRouter base_url is not configured")
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty JSON array")

    models = [model]
    for fallback in cfg.get("models", []):
        if isinstance(fallback, str) and fallback and fallback not in models:
            models.append(fallback)

    errors = []
    for candidate in models:
        payload = json.dumps({"model": candidate, "messages": messages}).encode("utf-8")
        request = urllib.request.Request(
            f"{base_url.rstrip('/')}/chat/completions",
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://synlynk.com",
                "X-Title": "synlynk",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
            if not isinstance(result, dict):
                raise ValueError("OpenRouter returned a non-object response")
            return result
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
            errors.append(f"{candidate}: {exc}")

    raise RuntimeError("OpenRouter dispatch failed for all configured models: " + "; ".join(errors))


def cmd_gateway_dispatch(
    model: str,
    prompt: str,
    config_path: str = ".synlynk/registry.json",
) -> int:
    """Dispatch a user prompt to OpenRouter and print the JSON response."""
    try:
        response = dispatch_openrouter(
            model,
            [{"role": "user", "content": prompt}],
            config_path=config_path,
        )
    except (RuntimeError, ValueError) as exc:
        print(f"  ✗ openrouter: {exc}")
        return 1
    print(json.dumps(response, indent=2))
    return 0


def cmd_configure_openrouter(
    key: str = None,
    models: str = None,
    base_url: str = None,
    disable: bool = False,
    probe: bool = False,
    config_path: str = ".synlynk/registry.json",
) -> int:
    """Configure OpenRouter BYOK model gateway settings."""
    from synlynk.registry import configure_openrouter

    parsed_models = None
    if isinstance(models, str) and models.strip():
        parsed_models = [m.strip() for m in models.split(",") if m.strip()]

    if key:
        os.environ["OPENROUTER_API_KEY"] = key
        env_path = ".env"
        if os.path.exists(env_path):
            try:
                lines = []
                replaced = False
                with open(env_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("OPENROUTER_API_KEY="):
                            lines.append(f"OPENROUTER_API_KEY={key}\n")
                            replaced = True
                        else:
                            lines.append(line)
                if not replaced:
                    lines.append(f"OPENROUTER_API_KEY={key}\n")
                with open(env_path, "w", encoding="utf-8") as f:
                    f.writelines(lines)
            except OSError:
                pass

    registry = configure_openrouter(
        api_key=key,
        models=parsed_models,
        base_url=base_url,
        disable=disable,
        config_path=config_path,
    )

    cfg = registry.get("gateways", {}).get("openrouter", {})
    enabled = cfg.get("enabled", False)
    dispatch_active = cfg.get("dispatch_active", False)
    active_models = cfg.get("models", [])
    active_base_url = cfg.get("base_url", "https://openrouter.ai/api/v1")
    api_key_env = cfg.get("api_key_env", "OPENROUTER_API_KEY")
    has_key = bool(os.environ.get(api_key_env))

    status_str = "enabled, dispatch active" if (enabled and dispatch_active) else ("disabled" if not enabled else "enabled (dispatch inactive)")
    print(f"  ✓ OpenRouter gateway configured ({config_path})")
    print(f"    Status: {status_str}")
    print(f"    Base URL: {active_base_url}")
    print(f"    Models: {', '.join(active_models) if active_models else 'none'}")
    print(f"    Key ({api_key_env}): {'set' if has_key else 'not set in environment'}")

    if probe:
        print("\n  Probing gateway connectivity...")
        return cmd_gateway_probe(gateway="openrouter", config_path=config_path)
    return 0
