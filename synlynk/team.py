"""synlynk team: onboarding (join), team digest, consensus (decide), identity keys."""

from __future__ import annotations

import hashlib
import html
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

from synlynk import github_app_auth
from synlynk._lazy import pkg as _pkg
from synlynk._constants import (
    HARNESS_CAPABILITY_BASELINES,
    AGENT_PANEL_QUERY_TIMEOUT_SECONDS,
)
from synlynk.policy import load_policy


_BOLD = "\033[1m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_CYAN = "\033[36m"
_DIM = "\033[2m"
_RESET = "\033[0m"

_LAST_PANEL_RUNS: dict[str, dict] = {}
_PANEL_IDENTITY_ENV_KEYS = (
    "HOME",
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    "GH_CONFIG_DIR",
    "XDG_CONFIG_HOME",
)


def _panel_execution_identity(agent: str, cli: str) -> dict:
    """Return non-secret identity details for a panel subprocess."""
    env = {}
    for key in _PANEL_IDENTITY_ENV_KEYS:
        value = os.environ.get(key)
        if value:
            env[key] = os.path.abspath(os.path.expanduser(value)) if key != "HOME" else os.path.abspath(os.path.expanduser(value))
    return {
        "agent": agent,
        "cli": cli,
        "executable": shutil.which(cli) or cli,
        "cwd": os.path.abspath(os.getcwd()),
        "env": env,
    }


def _panel_text(value: str | bytes, limit: int = 1200) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    value = (value or "").strip()
    return value if len(value) <= limit else value[:limit] + "..."


def _panel_failure(agent: str, identity: dict, reason: str, **details) -> dict:
    result = {
        "ok": False,
        "agent": agent,
        "reason": reason,
        "identity": identity,
    }
    result.update(details)
    _LAST_PANEL_RUNS[agent] = result
    return result


def _resolve_panel_model(agent: str, requested: str | None) -> str:
    if requested:
        return requested
    if agent == "claude":
        config_dir = os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")
        settings_path = Path(os.path.expanduser(config_dir)) / "settings.json"
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            if settings.get("model"):
                return str(settings["model"])
        except (OSError, ValueError, TypeError):
            pass
    return "default"


def _panel_preflight(agent: str, cfg: dict, identity: dict) -> dict:
    """Run auth and version probes using the panel subprocess identity."""
    auth_check = cfg.get("panel_auth_check") or cfg.get("auth_check") or {}
    probe = auth_check.get("probe")
    if not probe:
        return _panel_failure(
            agent, identity, "no authoritative auth probe configured for harness"
        )
    required_paths = [
        os.path.abspath(os.path.expanduser(path))
        for path in auth_check.get("required_paths", [])
        if path
    ]
    missing_paths = [path for path in required_paths if not os.path.exists(path)]
    if missing_paths:
        return _panel_failure(
            agent,
            identity,
            "required auth state is missing",
            required_paths=required_paths,
            missing_paths=missing_paths,
            returncode=None,
            stdout="",
            stderr="",
            coverage="probe-only",
        )
    try:
        auth_result = subprocess.run(
            probe,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except FileNotFoundError:
        return _panel_failure(
            agent, identity, "auth probe executable is unavailable",
            command=probe, returncode=None, stdout="", stderr="",
            coverage="probe-only",
        )
    except subprocess.TimeoutExpired as exc:
        return _panel_failure(
            agent, identity, "auth probe timed out",
            command=probe, returncode=None, stdout=_panel_text(exc.stdout or ""),
            stderr=_panel_text(exc.stderr or ""), timed_out=True,
            coverage="probe-only",
        )
    auth_stdout = getattr(auth_result, "stdout", "") or ""
    auth_stderr = getattr(auth_result, "stderr", "") or ""
    auth_returncode = getattr(auth_result, "returncode", 0)
    auth_text = "\n".join(part for part in [auth_stdout, auth_stderr] if part)
    lower_auth_text = auth_text.lower()
    markers = [str(marker).lower() for marker in auth_check.get("unauthenticated_markers", [])]
    matched = next((marker for marker in markers if marker in lower_auth_text), None)
    if auth_returncode != 0 or matched:
        return _panel_failure(
            agent, identity,
            "auth probe reported an unavailable or unauthenticated harness",
            command=probe,
            returncode=auth_returncode,
            stdout=_panel_text(auth_stdout),
            stderr=_panel_text(auth_stderr),
            matched_marker=matched,
            coverage="probe-only",
        )

    try:
        version_result = subprocess.run(
            [cfg["cli"], "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return _panel_failure(
            agent, identity, "version probe failed",
            command=[cfg["cli"], "--version"], returncode=None,
            stdout=_panel_text(getattr(exc, "stdout", "")),
            stderr=_panel_text(getattr(exc, "stderr", "")),
            timed_out=isinstance(exc, subprocess.TimeoutExpired),
            coverage="probe-only",
        )
    version_returncode = getattr(version_result, "returncode", 0)
    version_stdout = getattr(version_result, "stdout", "") or ""
    version_stderr = getattr(version_result, "stderr", "") or ""
    if version_returncode != 0:
        return _panel_failure(
            agent, identity, "version probe returned a non-zero exit",
            command=[cfg["cli"], "--version"],
            returncode=version_returncode,
            stdout=_panel_text(version_stdout),
            stderr=_panel_text(version_stderr),
            coverage="probe-only",
        )
    return {
        "ok": True,
        "agent": agent,
        "identity": identity,
        "version": _panel_text(
            ((version_stdout or version_stderr).splitlines() or ["<empty>"])[0],
            240,
        ),
        "model": "default",
        "coverage": "probe-only",
        "auth": {
            "command": probe,
            "returncode": auth_returncode,
        },
    }


def get_username() -> str:
    """Resolves current user's GitHub login via gh CLI, falling back to git config."""
    try:
        result = subprocess.run(
            ["gh", "api", "user", "--jq", ".login"],
            capture_output=True, text=True
        )
        login = result.stdout.strip()
        if login and result.returncode == 0:
            return login
    except Exception:
        pass
    try:
        result = subprocess.run(
            ["git", "config", "user.name"],
            capture_output=True, text=True
        )
        name = result.stdout.strip()
        return name.lower().replace(" ", "") if name else "unknown"
    except Exception:
        return "unknown"


def get_mode() -> str:
    """Returns 'single' or 'team' from <docs_dir>/.synlynk_config.json."""
    config_path = os.path.join(_pkg("_docs_dir")(), ".synlynk_config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path) as f:
                return json.load(f).get("mode", "single")
        except (json.JSONDecodeError, IOError):
            pass
    return "single"


def _ensure_identity_key() -> str:
    key_dir = os.path.expanduser("~/.synlynk")
    key_path = os.path.join(key_dir, "identity.key")
    if not os.path.exists(key_path):
        os.makedirs(key_dir, exist_ok=True)
        try:
            subprocess.run(
                ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", key_path, "-C", "synlynk-identity"],
                capture_output=True
            )
        except (FileNotFoundError, OSError):
            pass
    return key_path


def _role_slug(role: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", role.lower()).strip("-")
    return slug or "role"


def _role_app_dir() -> Path:
    from synlynk.product_store import resolve_github_apps_dir
    return resolve_github_apps_dir(".")


def _write_role_app_paths(role: str) -> tuple[Path, Path, Path]:
    from synlynk.product_store import write_apps_dir_for_init
    configured = (
        (Path(".synlynk") / "workspace.json").is_file()
        or (Path(".synlynk") / "config.json").is_file()
    )
    if configured:
        app_dir = write_apps_dir_for_init(".")
    else:
        app_dir = Path(".synlynk") / "github_apps"
    slug = _role_slug(role)
    return app_dir, app_dir / f"{slug}.json", app_dir / f"{slug}.pem"


def _role_app_paths(role: str) -> tuple[Path, Path, Path]:
    slug = _role_slug(role)
    app_dir = _role_app_dir()
    return app_dir, app_dir / f"{slug}.json", app_dir / f"{slug}.pem"


def _resolve_project_slug() -> str:
    load_config = _pkg("load_config")
    if load_config is not None:
        identity_slug = load_config().get("identity_slug")
        if identity_slug:
            return _role_slug(identity_slug)
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            git_common_dir = os.path.abspath(result.stdout.strip())
            repo_root = os.path.dirname(git_common_dir)
            return _role_slug(os.path.basename(repo_root))
    except Exception:
        pass
    return _role_slug(os.path.basename(os.getcwd()))


def _truncate_app_name(project_slug: str, role_slug: str, max_len: int = 34) -> str:
    prefix = "synlynk-"
    suffix = f"-{role_slug}"
    available = max_len - len(prefix) - len(suffix)
    if available < 1:
        return f"{prefix}{role_slug}"[:max_len]
    trimmed_project = project_slug[:available]
    return f"{prefix}{trimmed_project}{suffix}"


def _resolve_repo_owner(cwd=None) -> tuple[str, str]:
    """Resolve the current repository owner, falling back to a user scope."""
    owner_login = ""
    try:
        repo_result = subprocess.run(
            ["gh", "repo", "view", "--json", "owner", "--jq", ".owner.login"],
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
        )
        owner_login = repo_result.stdout.strip()
        if repo_result.returncode != 0 or not owner_login:
            raise RuntimeError(repo_result.stderr.strip() or "could not resolve repository owner")
        type_result = subprocess.run(
            ["gh", "api", f"users/{owner_login}", "--jq", ".type"],
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
        )
        if type_result.returncode != 0:
            raise RuntimeError(type_result.stderr.strip() or "could not classify repository owner")
        owner_type = type_result.stdout.strip()
        if owner_type == "Organization":
            return "org", owner_login
        return "user", owner_login
    except Exception as exc:
        print(f"  warning: could not resolve repository owner; using personal GitHub App scope ({exc})")
        return "user", owner_login


def _build_app_manifest_url(
    project,
    role: str,
    redirect_url: str,
    owner_type: str = "user",
    owner_login: str = "",
    app_name: str | None = None,
) -> str:
    project_slug = _role_slug(project) if project else _resolve_project_slug()
    role_slug = _role_slug(role)
    app_name = app_name or _truncate_app_name(project_slug, role_slug)
    manifest = {
        "name": app_name,
        "url": "https://synlynk.com",
        "hook_attributes": {
            "url": f"https://synlynk.com/github-apps/{project_slug}/{role_slug}/webhook",
        },
        "redirect_url": redirect_url,
        "public": False,
        "default_events": [],
        "default_permissions": {
            "metadata": "read",
            "contents": "write",
            "issues": "write",
            "pull_requests": "write",
        },
    }
    merge_roles = load_policy(repo_path=os.getcwd()).get("merge_authority", {}).get(
        "can_merge", ["qa"]
    )
    if role in merge_roles:
        manifest["default_permissions"]["administration"] = "write"
        manifest["default_permissions"]["actions"] = "write"
    manifest_json = json.dumps(manifest)
    escaped_manifest = html.escape(manifest_json, quote=True)
    form_action = (
        f"https://github.com/organizations/{owner_login}/settings/apps/new"
        if owner_type == "org" and owner_login
        else "https://github.com/settings/apps/new"
    )
    form_html = (
        "<!doctype html><html><body>"
        f'<form id="ghform" action="{form_action}" method="post">'
        f'<input type="hidden" name="manifest" value="{escaped_manifest}">'
        "</form>"
        '<script>document.getElementById("ghform").submit();</script>'
        "</body></html>"
    )
    forms_dir = Path(".synlynk") / "manifest_forms"
    forms_dir.mkdir(parents=True, exist_ok=True)
    form_path = forms_dir / f"{role_slug}.html"
    form_path.write_text(form_html)
    return form_path.resolve().as_uri()


def _run_manifest_callback_server(timeout_seconds=180):
    """Start a loopback server and return its port, waiter, and shutdown callback.

    Uses an unbounded queue.Queue rather than an Event+list pair so that two
    callback requests arriving concurrently (e.g. a duplicated browser tab,
    or GitHub retrying the redirect) each enqueue their code independently.
    The previous `if code and not code_ready.is_set()` check-then-set was not
    atomic across threads (HTTPServer handles each request on its own
    thread), so a second request landing between the check and the set could
    have its code silently dropped instead of queued.
    """
    codes: "queue.Queue[str]" = queue.Queue()

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - required by BaseHTTPRequestHandler
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_error(404)
                return
            code = parse_qs(parsed.query).get("code", [""])[0].strip()
            if code:
                codes.put(code)
            body = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<title>Synlynk GitHub App</title></head><body>"
                "<p>GitHub App setup complete. You can close this tab and "
                "return to the terminal.</p></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    # ThreadingHTTPServer (not plain HTTPServer) so two callback requests
    # arriving back-to-back (e.g. a duplicated browser tab) are each
    # dispatched to their own handler thread instead of being serialized
    # behind a single request loop.
    server = ThreadingHTTPServer(("127.0.0.1", 0), CallbackHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def wait_for_code():
        try:
            return codes.get(timeout=timeout_seconds)
        except queue.Empty:
            return None

    def shutdown():
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)

    return server.server_port, wait_for_code, shutdown


def _github_auth_token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return ""


def _extract_manifest_code(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.scheme and parsed.query:
        code = parse_qs(parsed.query).get("code", [""])[0]
        if code:
            return code.strip()
    if "code=" in value:
        parsed_qs = parse_qs(value.split("?", 1)[-1])
        code = parsed_qs.get("code", [""])[0]
        if code:
            return code.strip()
    return value


def _exchange_manifest_code(code: str) -> dict:
    token = _github_auth_token()
    url = f"https://api.github.com/app-manifests/{code}/conversions"
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=b"", method="POST", headers=headers)
    with urlopen(request) as response:
        payload = response.read().decode("utf-8")
    return json.loads(payload)


def _write_role_app_config(role: str, conversion: dict) -> dict:
    app_dir, json_path, pem_path = _role_app_paths(role)
    app_dir.mkdir(parents=True, exist_ok=True)

    pem = (
        conversion.get("pem")
        or conversion.get("private_key")
        or conversion.get("private_key_pem")
        or ""
    )
    pem_path.write_text(pem)
    try:
        os.chmod(pem_path, 0o600)
    except OSError:
        pass

    config = {
        "role": role,
        "app_id": conversion.get("id"),
        "client_id": conversion.get("client_id"),
        "app_slug": conversion.get("slug") or conversion.get("name") or _role_slug(role),
        "installation_id": conversion.get("installation_id"),
        "private_key_path": str(pem_path),
    }
    json_path.write_text(json.dumps(config, indent=2) + "\n")
    try:
        os.chmod(json_path, 0o600)
    except OSError:
        pass
    return config


def _confirm_installation(app_slug: str, json_path: Path) -> dict:
    from synlynk.github_app_auth import _sign_jwt

    with open(json_path) as f:
        config = json.load(f)

    print(f"  → Install the App now: https://github.com/apps/{app_slug}/installations/new")
    input("  Press Enter once you've installed it on the org... ")

    app_id = config["app_id"]
    private_key_path = config["private_key_path"]
    jwt = _sign_jwt(app_id, private_key_path)

    request = Request(
        "https://api.github.com/app/installations",
        method="GET",
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": f"Bearer {jwt}",
        },
    )
    with urlopen(request) as response:
        payload = json.loads(response.read().decode("utf-8"))

    installations = payload if isinstance(payload, list) else payload.get("installations", [])
    installation = None
    for item in installations:
        if not isinstance(item, dict):
            continue
        if item.get("app_slug") == app_slug or item.get("slug") == app_slug or item.get("name") == app_slug:
            installation = item
            break
    if installation is None and installations:
        first = installations[0]
        if isinstance(first, dict):
            installation = first
    if installation is None or "id" not in installation:
        raise RuntimeError(f"no installation found for {app_slug}")

    config["installation_id"] = installation["id"]
    with open(json_path, "w") as f:
        json.dump(config, f, indent=2)
        f.write("\n")
    return installation


def _sign_capability_rating(data: dict) -> str:
    import json as _json
    import tempfile as _tmp

    key_path = _ensure_identity_key()
    if not os.path.exists(key_path):
        return ""
    canonical = _json.dumps(data, sort_keys=True).encode()
    msg_file = None
    sig_file = None
    try:
        with _tmp.NamedTemporaryFile(mode="wb", suffix=".rating", delete=False) as f:
            f.write(canonical)
            msg_file = f.name
        sig_file = msg_file + ".sig"
        subprocess.run(
            ["ssh-keygen", "-Y", "sign", "-f", key_path, "-n", "synlynk-rating", msg_file],
            capture_output=True
        )
        if os.path.exists(sig_file):
            with open(sig_file) as fh:
                return fh.read().strip()
    except Exception:
        pass
    finally:
        if msg_file:
            try:
                os.unlink(msg_file)
            except Exception:
                pass
        if sig_file and os.path.exists(sig_file):
            try:
                os.unlink(sig_file)
            except Exception:
                pass
    return ""


def _panel_query_timeout(agent: str, timeout: int | None = None) -> int:
    if timeout is not None:
        return timeout
    return AGENT_PANEL_QUERY_TIMEOUT_SECONDS.get(agent, 120)


def _run_agent_sync(
    agent: str,
    prompt: str,
    timeout: int | None = None,
    model: str | None = None,
) -> str:
    """Run an agent synchronously after auth/version preflight.

    The public return contract remains stdout-or-empty for existing callers;
    structured diagnostics are retained in ``_LAST_PANEL_RUNS`` for decide.
    """
    import tempfile as _tmp

    baselines = HARNESS_CAPABILITY_BASELINES
    if agent not in baselines:
        print(f"  ⚠ Unknown agent '{agent}' — skipping")
        return ""

    agent_cfg = baselines[agent]
    cli = agent_cfg["cli"]
    flags = list(agent_cfg["non_interactive_flags"])
    prompt_via_arg = agent_cfg.get("prompt_via_arg", False)
    prompt_flag = agent_cfg.get("prompt_flag")
    effective_timeout = _panel_query_timeout(agent, timeout)
    identity = _panel_execution_identity(agent, cli)

    preflight = _panel_preflight(agent, agent_cfg, identity)
    if not preflight["ok"]:
        print(
            f"  ⚠ Agent '{agent}' preflight failed: {preflight['reason']} "
            f"(returncode={preflight.get('returncode')!r}, "
            f"stderr={preflight.get('stderr') or '<empty>'})"
        )
        return ""

    resolved_model = _resolve_panel_model(agent, model)
    if model and "--model" in agent_cfg.get("dispatch_flags", {}).get("valid_flags", []):
        flags.extend(["--model", model])
    preflight["model"] = resolved_model
    preflight["requested_model"] = model
    preflight["coverage"] = "invocation"
    _LAST_PANEL_RUNS[agent] = preflight

    prompt_file = None
    started = time.time()
    attempted = False
    stdout = ""
    try:
        with _tmp.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as pf:
            pf.write(prompt)
            prompt_file = pf.name

        attempted = True
        if prompt_via_arg:
            if prompt_flag:
                cmd = [cli] + flags + [prompt_flag, prompt]
            else:
                cmd = [cli] + flags + [prompt]
            result = subprocess.run(
                cmd,
                capture_output=True, text=True, timeout=effective_timeout
            )
        else:
            with open(prompt_file) as stdin_file:
                result = subprocess.run(
                    [cli] + flags,
                    stdin=stdin_file, capture_output=True,
                    text=True, timeout=effective_timeout
                )
        stdout = (getattr(result, "stdout", "") or "").strip()
        stderr = (getattr(result, "stderr", "") or "").strip()
        returncode = getattr(result, "returncode", 0)
        preflight.update({
            "returncode": returncode,
            "stdout": _panel_text(stdout),
            "stderr": _panel_text(stderr),
        })
        if returncode != 0 or not stdout:
            preflight["ok"] = False
            preflight["reason"] = (
                "headless command returned a non-zero exit"
                if returncode != 0 else "headless command returned empty stdout"
            )
            print(
                f"  ⚠ Agent '{agent}' failed: {preflight['reason']} "
                f"(returncode={returncode!r}, stderr={stderr or '<empty>'})"
            )
            return ""
        return stdout
    except subprocess.TimeoutExpired as e:
        preflight.update({
            "ok": False,
            "reason": "headless command timed out",
            "returncode": None,
            "stdout": _panel_text(e.stdout or ""),
            "stderr": _panel_text(e.stderr or ""),
            "timed_out": True,
        })
        print(f"  ⚠ Agent '{agent}' failed: headless command timed out")
        return ""
    except (FileNotFoundError, OSError) as e:
        preflight.update({
            "ok": False,
            "reason": "headless command could not be started",
            "returncode": None,
            "stderr": str(e),
        })
        print(f"  ⚠ Agent '{agent}' failed: {e}")
        return ""
    finally:
        if attempted:
            duration = time.time() - started
            extract = _pkg("extract_tokens")
            counts = extract(stdout, agent=agent) if extract else (0, 0)
            in_tokens, out_tokens = counts
            update = _pkg("update_costs")
            if update:
                update(f"{agent} decide panel", in_tokens, out_tokens, duration,
                       cache_read_tokens=getattr(counts, "cache_read_tokens", 0),
                       model_version=resolved_model, agent=agent,
                       basis=getattr(counts, "basis", "none"))
            telemetry = _pkg("log_telemetry_event")
            if telemetry:
                telemetry({"type": "exec", "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "command": f"{agent} decide panel", "duration": duration,
                           "exit_code": preflight.get("returncode"),
                           "in_tokens": in_tokens, "out_tokens": out_tokens})
        if prompt_file:
            try:
                os.unlink(prompt_file)
            except Exception:
                pass


def _audit_metrics() -> dict:
    """Collect explainable local architecture signals for the advisory brief."""
    from pathlib import Path
    py_files = list(Path("synlynk").glob("*.py")) if Path("synlynk").is_dir() else []
    test_files = list(Path("tests").glob("test_*.py")) if Path("tests").is_dir() else []
    return {
        "Codebase Modularity": {"python_modules": len(py_files), "test_modules": len(test_files)},
        "AI-Readiness": {"configured_harnesses": list(HARNESS_CAPABILITY_BASELINES)},
        "Tech Debt": {"todo_markers": sum(p.read_text(errors="ignore").count("TODO") for p in py_files)},
        "Cost Efficiency": {"telemetry_file": ".synlynk/telemetry.json"},
    }


def _cmd_decide_audit(panel: list, model: str | None = None) -> str:
    from synlynk.decision_paths import normalize_decision_text

    metrics = _audit_metrics()
    metrics["Cost Efficiency"]["panel_size"] = len(panel)
    inputs = {}
    for member in panel:
        prompt = (
            "Audit modularity, AI-readiness, technical debt, and cost efficiency. "
            "Return evidence and recommendations."
        )
        if model:
            inputs[member] = normalize_decision_text(
                _pkg("_run_agent_sync")(member, prompt, model=model)
            )
        else:
            inputs[member] = normalize_decision_text(
                _pkg("_run_agent_sync")(member, prompt)
            )
    if any(not value for value in inputs.values()):
        print("Error: one or more audit panel members failed preflight or execution")
        sys.exit(1)
    today = time.strftime("%Y-%m-%d")
    docs_dir = _pkg("_synlynk_project_docs_dir")() if _pkg("_is_migrated")() else _pkg("_docs_dir")()
    output_dir = Path(docs_dir) / "decisions"
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{today}-executive-architecture-audit.md"
    lines = ["# Executive Architecture Audit", "", f"Date: {today}", "", "## Executive Recommendation", "", "Prioritize the highest-risk debt items while preserving the existing state.db and policy gates.", "", "## Evidence"]
    for dimension, data in metrics.items():
        lines += [f"### {dimension}", ""] + [f"- **{key}:** {value}" for key, value in data.items()]
    lines += ["", "## Harness Advisory Inputs", ""]
    for member, text in inputs.items():
        lines += [f"### {member}", "", text, ""]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  {_GREEN}✓{_RESET} Executive brief written: {path}")
    return str(path)


def cmd_decide(
    topic: str,
    panel: list,
    record: bool = False,
    audit: bool = False,
    model: str | None = None,
    arc: str | None = None,
    phase: str | None = None,
    priority: int | None = None,
    goal_id: str | None = None,
) -> None:
    """Convene a multi-agent panel on topic and optionally record the Decision."""
    check_budgets = _pkg("check_budgets")
    if check_budgets and check_budgets() is False:
        load_config = _pkg("load_config")
        if load_config and load_config().get("budget", {}).get("hard_stop", False):
            print("Error: budget limit reached; refusing to convene panel")
            sys.exit(1)
    if audit:
        _cmd_decide_audit(panel, model=model)
        return
    print(f"\n  {_CYAN}▶{_RESET} Convening panel on: {topic}")
    print(f"  Panel: {', '.join(panel)}\n")

    panel_prompt = (
        f"You are part of a decision panel. Topic: \"{topic}\"\n\n"
        f"Provide your analysis and recommendation in 200-400 words. "
        f"State your position clearly in the final paragraph."
    )

    inputs = {}
    failures = []
    for member in panel:
        print(f"  {_CYAN}▶{_RESET} Querying {member}...")
        _LAST_PANEL_RUNS.pop(member, None)
        if model:
            output = _pkg("_run_agent_sync")(member, panel_prompt, model=model)
        else:
            output = _pkg("_run_agent_sync")(member, panel_prompt)
        if output:
            run = _LAST_PANEL_RUNS.get(member, {})
            metadata = []
            if run.get("model"):
                metadata.append(f"model={run['model']}")
            if run.get("version"):
                metadata.append(f"version={run['version']}")
            if metadata:
                output = f"[{'; '.join(metadata)}]\n\n{output}"
            inputs[member] = output
            print(f"  {_GREEN}✓{_RESET} {member} responded ({len(output.split())} words)")
        else:
            failure = _LAST_PANEL_RUNS.get(member) or {
                "reason": "returned no output without diagnostics"
            }
            failures.append((member, failure))
            print(f"  ⚠ {member} unavailable: {failure.get('reason', 'unknown failure')}")

    if failures:
        print("Error: required panel member unavailable — refusing to synthesize")
        for member, failure in failures:
            print(
                f"  - {member}: returncode={failure.get('returncode')!r}; "
                f"stdout={failure.get('stdout') or '<empty>'}; "
                f"stderr={failure.get('stderr') or '<empty>'}; "
                f"timed_out={failure.get('timed_out', False)!r}; "
                f"identity={json.dumps(failure.get('identity', {}), sort_keys=True)}"
            )
        sys.exit(1)

    synthesis_parts = [
        f"The following are inputs from a decision panel on: \"{topic}\"\n"
    ]
    for member, text in inputs.items():
        synthesis_parts.append(f"### {member}\n{text}\n")
    synthesis_parts.append(
        "Synthesize these into a single decision. In the final paragraph, "
        "state the decision clearly starting with \"Decision:\"."
    )
    synthesis_prompt = "\n".join(synthesis_parts)

    print(f"\n  {_CYAN}▶{_RESET} Synthesizing...")
    if model:
        synthesis = _pkg("_run_agent_sync")(panel[0], synthesis_prompt, model=model)
    else:
        synthesis = _pkg("_run_agent_sync")(panel[0], synthesis_prompt)
    if not synthesis:
        print("Error: panel synthesis failed — no decision was recorded")
        sys.exit(1)

    decision_text = ""
    for line in synthesis.split("\n"):
        if line.strip().lower().startswith("decision:"):
            decision_text = line.strip()
            break
    if not decision_text:
        lines = [l.strip() for l in synthesis.split("\n") if l.strip()]
        decision_text = lines[-1] if lines else synthesis

    sep = "─" * 50
    print(f"\n{sep}\nSYNTHESIS\n\n{synthesis}\n{sep}\n")

    if not record:
        print("  (Use --record to save this as a Decision record)")
        return

    _pkg("_check_upstream_divergence")()

    decision_id = "dec-" + hashlib.md5(
        f"{topic}{time.time()}".encode()
    ).hexdigest()[:8]

    today = time.strftime("%Y-%m-%d")

    record_slug = _pkg("cmd_decision_record")(
        decision_id, topic, today, panel, inputs, synthesis, decision_text,
        goal_id=goal_id, arc=arc, phase=phase, priority=priority
    )

    print(f"  {_GREEN}✓{_RESET} Decision recorded: {today}-{record_slug}")


def _build_team_digest() -> dict:
    """Reads devlogs + SQLite to build a team status digest.
    SQLite section silently skipped if state.db absent."""
    members = []
    docs_root = _pkg("_synlynk_project_docs_dir")() if _pkg("_is_migrated")() else _pkg("_docs_dir")()
    devlogs_dir = os.path.join(docs_root, "devlogs")
    if os.path.exists(devlogs_dir):
        for fname in sorted(os.listdir(devlogs_dir)):
            if fname.endswith(".md") and fname != "README.md":
                fpath = os.path.join(devlogs_dir, fname)
                user = fname[:-3]
                last_active = _pkg("_get_last_devlog_date")(fpath) or "unknown"
                shipped = 0
                try:
                    with open(fpath) as fh:
                        for line in fh:
                            if re.match(r'^## \d{4}-\d{2}-\d{2}', line):
                                shipped += 1
                except IOError:
                    pass
                members.append({
                    "user": user,
                    "last_active": last_active,
                    "stories_shipped": shipped,
                })

    in_progress = []
    recently_completed = []

    try:
        conn = _pkg("_get_db")()
        stories = conn.execute(
            "SELECT story_id, title, estimated_tokens FROM stories ORDER BY created_at DESC LIMIT 20"
        ).fetchall()

        telemetry = []
        tel_path = ".synlynk/telemetry.json"
        if os.path.exists(tel_path):
            try:
                with open(tel_path) as f:
                    telemetry = json.load(f)
            except (json.JSONDecodeError, IOError):
                pass

        def _actual_tokens_for_story(sid):
            total = sum(
                e.get("in_tokens", 0) + e.get("out_tokens", 0)
                for e in telemetry
                if e.get("story_id") == sid
            )
            return total if total > 0 else None

        for story_id, title, est_tokens in stories:
            actual = _actual_tokens_for_story(story_id)
            has_rating = conn.execute(
                "SELECT id FROM capability_ratings WHERE story_id=? AND correct=1 LIMIT 1",
                (story_id,)
            ).fetchone()
            entry = {
                "story_id": story_id,
                "title": title,
                "estimated_tokens": est_tokens,
                "actual_tokens": actual,
            }
            if has_rating:
                recently_completed.append(entry)
            else:
                in_progress.append(entry)
        conn.close()
    except Exception:
        pass

    top_todo = None
    todo_path = os.path.join(_pkg("_docs_dir")(), "todo.md")
    if os.path.exists(todo_path):
        with open(todo_path) as f:
            for line in f:
                if re.match(r'\s*-\s*\[\s*\]', line):
                    top_todo = re.sub(r'\s*-\s*\[\s*\]\s*', '', line).strip()
                    top_todo = re.sub(r'<!--.*?-->', '', top_todo).strip()
                    break

    return {
        "members": members,
        "in_progress": in_progress[:5],
        "recently_completed": recently_completed[:3],
        "top_todo": top_todo,
    }


def cmd_join(invite: str = None) -> None:
    """Onboards the current user to an existing synlynk project."""
    docs_dir = _pkg("_docs_dir")()
    if not os.path.exists(docs_dir):
        print("Error: project not initialized — run 'synlynk init' first")
        sys.exit(1)

    username = _pkg("get_username")()
    if not username:
        print("Error: git config user.name not set — run: git config user.name 'Your Name'")
        sys.exit(1)

    if invite:
        from synlynk.wave6 import accept_membership
        accept_membership(invite)

    print(f"  {_GREEN}▶{_RESET} Joining project as @{username} (membership receipt pending verification)...")

    arch_context = ""
    try:
        _pkg("cmd_scan")(no_tui=True)
        ctx_path = ".synlynk/context.md"
        if os.path.exists(ctx_path):
            arch_context = open(ctx_path).read()[:2000]
    except Exception:
        pass

    git_summary = ""
    try:
        git_summary = subprocess.check_output(
            ["git", "log", "--oneline", "-20"], stderr=subprocess.DEVNULL
        ).decode().strip()
    except subprocess.CalledProcessError:
        pass

    _pkg("_generate_ai_context_files")(arch_context, git_summary)
    print(f"  {_GREEN}✓{_RESET} Updated CLAUDE.md, GEMINI.md, AGENTS.md")

    _pkg("_seed_devlog")(username)
    print(f"  {_GREEN}✓{_RESET} Seeded devlog at {docs_dir}/devlogs/{username}.md")

    config_path = os.path.join(docs_dir, ".synlynk_config.json")
    try:
        cfg = {}
        if os.path.exists(config_path):
            with open(config_path) as f:
                cfg = json.load(f)
        cfg["mode"] = "team"
        with open(config_path, "w") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass

    print(f"  {_GREEN}✓{_RESET} Joined project as @{username}\n")

    digest = _build_team_digest()

    n = len(digest["members"])
    print(f"TEAM ({n} member{'s' if n != 1 else ''})")
    for m in digest["members"]:
        flag = ("· joined now"
                if m["user"] == username and m["stories_shipped"] <= 1
                else f"· {m['stories_shipped']} entries")
        print(f"  @{m['user']:<12} · last active {m['last_active']}  {flag}")

    if digest["in_progress"]:
        print("\nIN PROGRESS")
        for s in digest["in_progress"]:
            est = (f"~{s['estimated_tokens']:,} tokens est"
                   if s["estimated_tokens"] else "no budget set")
            print(f"  {s['story_id']}  {(s['title'] or '')[:40]}   {est}")

    if digest["top_todo"]:
        print(f"\nRECOMMENDED FIRST TASK\n  → {digest['top_todo']}")
    print()


def cmd_team_status() -> None:
    """Prints a full team digest: members, stories, budget, top todo."""
    project_name = os.path.basename(os.path.abspath("."))
    mode = _pkg("get_mode")()
    print(f"\nTEAM STATUS · {project_name} · {mode} mode\n")

    digest = _build_team_digest()

    print(f"MEMBERS ({len(digest['members'])})")
    for m in digest["members"]:
        last = m["last_active"]
        if last == time.strftime("%Y-%m-%d"):
            last = "today"
        print(f"  @{m['user']:<12} · last active {last:<14} · {m['stories_shipped']} entries")

    if digest["in_progress"]:
        print("\nIN-PROGRESS STORIES")
        for s in digest["in_progress"]:
            est = (f"~{s['estimated_tokens']:,} est"
                   if s["estimated_tokens"] else "no budget set")
            act = (f"· {s['actual_tokens']:,} actual so far"
                   if s["actual_tokens"] else "")
            print(f"  {s['story_id']}  {(s['title'] or '')[:40]}   {est} {act}")
    else:
        print("\nIN-PROGRESS STORIES\n  No in-progress stories")

    if digest["recently_completed"]:
        print("\nRECENTLY COMPLETED (last 7 days)")
        for s in digest["recently_completed"]:
            est = s["estimated_tokens"]
            act = s["actual_tokens"]
            if est and act:
                delta_pct = round((act - est) / est * 100)
                sign = "+" if delta_pct >= 0 else ""
                delta_str = f"{est:,} est · {act:,} actual ({sign}{delta_pct}%)"
            elif act:
                delta_str = f"{act:,} actual"
            else:
                delta_str = "no data"
            print(f"  {s['story_id']:<14} {(s['title'] or '')[:38]:<40} {delta_str}")

    if digest["top_todo"]:
        print(f"\nTOP TODO\n  → {digest['top_todo']}")
    print()


def cmd_identity_init() -> None:
    key_path = _ensure_identity_key()
    pub_path = key_path + ".pub"
    print(f"  identity key: {key_path}")
    if os.path.exists(pub_path):
        with open(pub_path) as fh:
            pub = fh.read().strip()
        print(f"  Public key: {pub}")
    else:
        print("  (public key file not found)")


class IdentityAlreadyProvisioned(RuntimeError):
    """A product/type App already exists; never mint a second App."""


class UnknownType(RuntimeError):
    """The requested specialist has not been created in the product registry."""


def ensure_type_for_identity_init(type_id: str, pack_id: str = "software-product") -> None:
    from synlynk.product_store import identity_slug_from_config, types_yaml_path
    from synlynk.types_registry import load_types, seed_canonical_types
    slug = identity_slug_from_config(".")
    configured = (
        (Path(".synlynk") / "workspace.json").is_file()
        or (Path(".synlynk") / "config.json").is_file()
    )
    if not configured:
        return
    types = load_types(slug)
    if not types and not types_yaml_path(slug).exists():
        seed_canonical_types(slug, pack_id)
        types = load_types(slug)
    if type_id not in types:
        raise UnknownType(f"unknown type {type_id!r}; run synlynk type create {type_id} --kind <kind>")


def cmd_identity_init_role(role: str, project=None, pack_id: str = "software-product") -> None:
    ensure_type_for_identity_init(role, pack_id)
    from synlynk.product_store import migrate_repo_apps_if_needed
    migrate_repo_apps_if_needed(".")
    app_dir, json_path, pem_path = _write_role_app_paths(role)
    if json_path.exists():
        try:
            existing = json.loads(json_path.read_text())
        except (json.JSONDecodeError, OSError):
            existing = {}
        if existing.get("installation_id") and existing.get("private_key_path"):
            raise IdentityAlreadyProvisioned(
                f"role '{role}' already has App material for this product; "
                "add this clone to the existing GitHub installation instead of minting a second App"
            )
        if (
            existing.get("app_id")
            and existing.get("client_id")
            and existing.get("app_slug")
            and existing.get("private_key_path")
            and os.path.exists(existing["private_key_path"])
        ):
            print(f"  role '{role}' has an App already created ({existing['app_slug']}) — resuming at install confirmation")
            _confirm_installation(existing["app_slug"], json_path)
            with open(json_path) as fh:
                refreshed_config = json.load(fh)
            github_app_auth.refresh_installation_token(role, refreshed_config)
            print(f"  role '{role}' provisioned at {json_path}")
            from synlynk.identity_roles import load_declared_roles, write_declared_roles
            declared = load_declared_roles()
            if role not in declared:
                write_declared_roles(declared + [role])
                print(f"  ✓ added '{role}' to .synlynk/roles.yaml")
            return

    owner_type, owner_login = _resolve_repo_owner()
    port, wait_for_code, shutdown_callback = _run_manifest_callback_server()
    conversion = None
    code = ""
    max_attempts = 3
    try:
        redirect_url = f"http://127.0.0.1:{port}/callback"
        app_name = None
        for attempt in range(1, max_attempts + 1):
            manifest_url = _build_app_manifest_url(
                project, role, redirect_url, owner_type, owner_login, app_name=app_name
            )
            print(f"  Open this GitHub App manifest form for '{role}':")
            print(f"  {manifest_url}")
            try:
                webbrowser.open(manifest_url)
            except Exception:
                pass
            code = wait_for_code()
            if not code:
                code = _extract_manifest_code(input("Paste the manifest callback URL or code: "))
            if not code:
                raise RuntimeError("no manifest code provided")
            try:
                conversion = _exchange_manifest_code(code)
                break
            except HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    body = str(exc)
                if exc.code != 422:
                    raise
                try:
                    details = json.loads(body)
                    errors = details.get("errors", [])
                    error_text = "; ".join(
                        error if isinstance(error, str) else json.dumps(error)
                        for error in errors
                    ) or details.get("message", body)
                except (TypeError, ValueError, json.JSONDecodeError):
                    error_text = body
                if attempt == max_attempts:
                    raise RuntimeError(
                        "GitHub rejected the app name after 3 attempts; "
                        "pick a different role or project name manually. "
                        f"GitHub error: {error_text}"
                    ) from exc
                suffix = f"-{attempt + 1}"
                base_name = _truncate_app_name(
                    _role_slug(project) if project else _resolve_project_slug(), _role_slug(role)
                )
                app_name = f"{base_name[:34 - len(suffix)]}{suffix}"
                print(
                    "  GitHub says the app name is already taken "
                    f"({error_text}). Generating a new manifest with suffix '{suffix}'; "
                    "open and submit the new form."
                )
    finally:
        shutdown_callback()
    if conversion is None:
        raise RuntimeError("no manifest conversion received")
    conversion.setdefault("slug", conversion.get("name", _role_slug(role)))
    conversion["private_key_path"] = str(pem_path.resolve())
    config = _write_role_app_config(role, conversion)
    _confirm_installation(config["app_slug"], json_path)
    with open(json_path) as fh:
        refreshed_config = json.load(fh)
    github_app_auth.refresh_installation_token(role, refreshed_config)
    print(f"  role '{role}' provisioned at {json_path}")

    from synlynk.identity_roles import load_declared_roles, write_declared_roles

    declared = load_declared_roles()
    if role not in declared:
        write_declared_roles(declared + [role])
        print(f"  ✓ added '{role}' to .synlynk/roles.yaml")


def cmd_identity_list() -> None:
    """List every declared role's GitHub App identity provisioning status."""
    from synlynk.identity_roles import load_declared_roles

    roles = load_declared_roles()
    print(f"\n  {'role':<14}  {'app_slug':<24}  status")
    print(f"  {'─' * 14}  {'─' * 24}  {'─' * 20}")
    for role in roles:
        from synlynk.product_store import resolve_github_apps_dir
        json_path = resolve_github_apps_dir(".") / f"{role}.json"
        if not os.path.exists(json_path):
            print(f"  {role:<14}  {'—':<24}  not provisioned")
            continue
        with open(json_path) as fh:
            config = json.load(fh)
        slug = config.get("app_slug", "—")
        status = "provisioned" if config.get("installation_id") else "pending installation"
        print(f"  {role:<14}  {slug:<24}  {status}")
    print()


def cmd_identity_revoke(role: str, actor: str) -> None:
    """Revoke a role's local GitHub App credential material and disable its agent record.

    Does NOT delete or suspend the GitHub App installation itself — that
    requires the App owner's authenticated web session, which an
    installation token cannot grant itself. Prints the manual follow-up step.
    """
    from synlynk.product_store import resolve_github_apps_dir
    from synlynk.identity_roles import load_declared_roles, write_declared_roles
    from synlynk import agent_store

    apps_dir = resolve_github_apps_dir(".")
    json_path = apps_dir / f"{role}.json"
    pem_path = apps_dir / f"{role}.pem"
    app_slug = None
    if json_path.exists():
        try:
            app_slug = json.loads(json_path.read_text()).get("app_slug")
        except (json.JSONDecodeError, OSError):
            pass
        json_path.unlink()
    if pem_path.exists():
        pem_path.unlink()

    declared = load_declared_roles()
    if role in declared:
        write_declared_roles([r for r in declared if r != role])

    agent_store.set_agent_disabled(role, actor=actor)

    print(f"  revoked local credential material for role '{role}'")
    if app_slug:
        print(f"  manual step required: suspend or delete the GitHub App '{app_slug}' "
              f"at https://github.com/settings/apps/{app_slug} (installation tokens cannot "
              f"self-revoke)")
    else:
        print("  no GitHub App was provisioned for this role locally")

