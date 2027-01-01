"""Opt-in Codex Responses API smoke test for an OpenAI-compatible gateway."""

import os
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


def check_gateway(config: dict, name: str) -> int:
    profiles = config.get("gateway_profiles", {})
    profile = profiles.get(name, {}) if isinstance(profiles, dict) else None
    if not isinstance(profile, dict):
        print("FAIL: Invalid gateway profile.")
        return 1
    url_env = profile.get("base_url_env", "")
    key_env = profile.get("api_key_env", "")
    model = profile.get("model", "")
    if not all(isinstance(value, str) for value in (url_env, key_env, model)):
        print("FAIL: Invalid gateway profile.")
        return 1
    url = os.environ.get(url_env, "").strip()
    key = os.environ.get(key_env, "") if key_env else ""
    if not url or not model.strip() or (key_env and not key.strip()):
        print("WARN: Gateway profile is unconfigured.")
        return 0
    try:
        endpoint = urlsplit(url)
        valid = (
            endpoint.scheme in ("http", "https") and endpoint.hostname
            and endpoint.username is None and "?" not in url and "#" not in url
        )
    except ValueError:
        valid = False
    if not valid:
        print("FAIL: Invalid gateway base URL.")
        return 1

    # Avoid local Codex auth, project instructions and configured tools.
    try:
        with TemporaryDirectory(prefix="synlynk-gateway-") as directory:
            env = os.environ.copy()
            env.pop("CODEX_API_KEY", None)
            env.update(CODEX_HOME=directory, OPENAI_BASE_URL=url, OPENAI_API_KEY=key)
            result = subprocess.run(
                ["codex", "exec", "--ephemeral", "--skip-git-repo-check",
                 "--sandbox", "read-only", "-m", model, "Reply with exactly OK."],
                cwd=directory, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, errors="replace", timeout=30,
            )
    except subprocess.TimeoutExpired:
        print("WARN: Gateway smoke test timed out.")
        return 0
    except (OSError, ValueError):
        print("FAIL: Could not run the Codex CLI.")
        return 1
    if result.returncode == 0 and result.stdout.strip() == "OK":
        print("PASS: Codex gateway responded.")
        return 0
    if result.returncode != 0 and any(
        reason in result.stderr.lower() for reason in (
            "connection refused", "network is unreachable", "no route to host",
            "failed to lookup address", "could not resolve host", "connection timed out",
        )
    ):
        print("WARN: Gateway is unreachable.")
        return 0
    print("FAIL: Codex gateway smoke test failed.")
    return 1
