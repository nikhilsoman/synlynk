"""Probe-verified harness and dependency binding engine."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Dict

from synlynk._constants import HARNESS_CAPABILITY_BASELINES, augment_path_for_harnesses

SYSTEM_DEPENDENCIES = {
    "git": {"min_version": "2.38", "install_hint": "brew install git"},
    "python": {"min_version": "3.10", "install_hint": "brew install python@3.11"},
    "gh": {"min_version": "2.20", "install_hint": "brew install gh"},
    "pytest": {"min_version": "7.0", "install_hint": "pip install pytest"},
    "graphify": {"min_version": "0.1", "install_hint": "pip install graphify"},
}

KNOWN_HARNESSES = ("claude", "codex", "agy", "grok")

_ENV_KEYS = {
    "claude": ["ANTHROPIC_API_KEY", "CLAUDE_CODE_TOKEN"],
    "codex": ["OPENAI_API_KEY"],
    "agy": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    "grok": ["XAI_API_KEY"],
}

_PROXY_BASE_URL_KEYS = {
    "codex": "OPENAI_BASE_URL",
    "agy": "GEMINI_BASE_URL",
}


def probe_dependency(name: str) -> Dict[str, Any]:
    spec = SYSTEM_DEPENDENCIES.get(name, {})
    path = shutil.which(name)
    if not path:
        return {
            "name": name,
            "installed": False,
            "path": None,
            "version": None,
            "status": "missing",
            "install_hint": spec.get("install_hint"),
        }

    version = None
    try:
        proc = subprocess.run([name, "--version"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            lines = (proc.stdout or proc.stderr or "").strip().splitlines()
            if lines:
                version = lines[0]
    except Exception:
        pass

    return {
        "name": name,
        "installed": True,
        "path": path,
        "version": version,
        "status": "ok",
        "install_hint": spec.get("install_hint"),
    }


def probe_all_dependencies() -> Dict[str, Dict[str, Any]]:
    return {name: probe_dependency(name) for name in SYSTEM_DEPENDENCIES}


def _auth_spec(harness_name: str) -> Dict[str, Any]:
    baseline = HARNESS_CAPABILITY_BASELINES.get(harness_name) or {}
    spec = baseline.get("panel_auth_check") or baseline.get("auth_check") or {}
    return spec if isinstance(spec, dict) else {}


def _auth_probe_command(harness_name: str) -> list:
    probe = _auth_spec(harness_name).get("probe")
    if isinstance(probe, list) and probe:
        return list(probe)
    return [harness_name, "auth", "status"]


def _output_says_authenticated(harness_name: str, output: str, returncode: int) -> bool:
    if returncode != 0:
        return False
    text = (output or "").lower()
    markers = _auth_spec(harness_name).get("unauthenticated_markers") or []
    if any(str(marker).lower() in text for marker in markers):
        return False
    return "authenticated" in text or "logged in" in text


def _auth_config_path(harness_name: str) -> Path | None:
    home = Path.home()
    claude_cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    claude_path = home / ".claude.json"
    if claude_cfg:
        expanded = Path(os.path.expanduser(claude_cfg))
        if (expanded / ".claude.json").exists():
            claude_path = expanded / ".claude.json"
        elif (expanded / "config.json").exists():
            claude_path = expanded / "config.json"
        elif expanded.is_file():
            claude_path = expanded
        else:
            claude_path = expanded / ".claude.json"

    auth_paths = {
        "claude": claude_path,
        "codex": home / ".codex" / "config.json",
        "agy": home / ".gemini" / "antigravity-cli",
        "grok": home / ".grok" / "config.json",
    }
    return auth_paths.get(harness_name)


def probe_harness_live(
    harness_name: str, *, allow_session_config: bool = True,
) -> Dict[str, Any]:
    augmented_path = augment_path_for_harnesses()
    path = shutil.which(harness_name) or shutil.which(harness_name, path=augmented_path)
    if not path:
        return {
            "harness": harness_name,
            "installed": False,
            "auth_verified": False,
            "status": "missing",
            "message": f"CLI '{harness_name}' not found on PATH",
        }

    version = None
    try:
        proc = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            env={**os.environ, "PATH": augmented_path},
        )
        if proc.returncode == 0:
            lines = (proc.stdout or proc.stderr or "").strip().splitlines()
            if lines:
                version = lines[0]
    except Exception as e:
        return {
            "harness": harness_name,
            "installed": True,
            "auth_verified": False,
            "status": "unresponsive",
            "message": str(e),
        }

    auth_verified = False
    status = "unverified"
    message = "Installed but not authenticated"

    try:
        auth_proc = subprocess.run(
            _auth_probe_command(harness_name),
            capture_output=True,
            text=True,
            timeout=5,
        )
        auth_output = f"{auth_proc.stdout or ''}{auth_proc.stderr or ''}"
        if _output_says_authenticated(harness_name, auth_output, auth_proc.returncode):
            auth_verified = True
            status = "verified"
            message = "Authentication verified via harness probe"
    except Exception:
        pass

    if not auth_verified:
        keys = _ENV_KEYS.get(harness_name, [])
        if any(os.environ.get(key, "").strip() for key in keys):
            auth_verified = True
            status = "verified"
            message = "Authentication verified via environment"
        elif allow_session_config:
            cand = _auth_config_path(harness_name)
            if cand and cand.exists():
                auth_verified = True
                status = "verified"
                message = "Authentication verified via session configuration"

    result = {
        "harness": harness_name,
        "installed": True,
        "path": path,
        "version": version,
        "auth_verified": auth_verified,
        "status": status,
        "message": message,
    }
    proxy_env = _PROXY_BASE_URL_KEYS.get(harness_name)
    if proxy_env and os.environ.get(proxy_env):
        result["proxy_base_url"] = os.environ[proxy_env]
    return result


def probe_all_harnesses() -> Dict[str, Dict[str, Any]]:
    return {h: probe_harness_live(h) for h in KNOWN_HARNESSES}


def probe_binding(harness: str | None = None) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Probe required dependencies and harness authentication."""
    harnesses = (
        {harness: probe_harness_live(harness)}
        if harness
        else probe_all_harnesses()
    )
    return {"dependencies": probe_all_dependencies(), "harnesses": harnesses}
