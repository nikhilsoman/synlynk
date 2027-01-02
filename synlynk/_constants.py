"""Shared constants used across synlynk modules."""

from importlib.metadata import PackageNotFoundError, version as _package_version
import logging
import os
from pathlib import Path
import threading
from typing import Any, Optional


def _load_version() -> str:
    """Read the version from the repository source, or installed metadata."""
    version_file = Path(__file__).resolve().parents[1] / "VERSION"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip()
    try:
        return _package_version("synlynk")
    except PackageNotFoundError:
        raise RuntimeError("synlynk version source VERSION is missing")


VERSION = _load_version()
__version__ = VERSION


_INSTALL_SCRIPT_URL = (
    "https://raw.githubusercontent.com/nikhilsoman/synlynk/main/install.sh"
)

QUOTA_PATTERNS = [
    "rate limit", "quota exceeded", "resource exhausted",
    "billing", "insufficient_quota", "too many requests",
    "RESOURCE_EXHAUSTED",
]

HARNESS_TIMEOUT_PATTERNS = [
    "timeout waiting for response",
]

_ROLE_PERMISSION_DEFAULTS = {
    "pm": ["read:*"],
    "review": ["read:*"],
    "deploy": ["read:*"],
    "implement": ["read:*", "write:src/", "run:tests"],
    "test": ["read:*", "write:src/", "run:tests"],
    "refactor": ["read:*", "write:src/", "run:tests"],
    "css": ["read:*", "write:src/", "write:docs/"],
    "templates": ["read:*", "write:src/", "write:docs/"],
    "content": ["read:*", "write:src/", "write:docs/"],
    "canvas": ["read:*", "write:src/", "run:shell"],
    "js": ["read:*", "write:src/", "run:shell"],
    "infra": ["read:*", "write:src/", "run:shell"],
}

_PERMISSION_TO_TOOL_MAP = {
    "read:*": ["Read", "Glob", "Grep", "LS"],
    "write:src/": ["Edit", "Write", "MultiEdit"],
    "write:docs/": ["Edit", "Write"],
    "run:tests": ["Bash(pytest:*)"],
    "run:shell": ["Bash"],
    "plan:publish": ["PublishPlan"],
}

# Explicit grant required to enable Codex workspace network egress.
_CODEX_NETWORK_PERMISSION = "run:install"

# Measured 2026-10-14 from capability_ratings (14-day AVG(quality), n>=5).
# This is the shared routing source for GitHub-write dispatch and independent
# Local-pilot review selection; consumers must not duplicate this ranking.
GH_WRITE_HARNESS_PRIORITY = ("codex", "grok", "claude", "agy", "muse")

# Known baseline capabilities per agent CLI.
# Roles: "architect" (design/docs), "builder" (implement), "verifier" (test/review),
# "pm" (program management/deploy — Claude-only, per CLAUDE.md role split)
HARNESS_CAPABILITY_BASELINES = {
    "claude": {
        "cli": "claude",
        "instruction_file": "CLAUDE.md",
        "can_gh_write": True,
        "non_interactive_flags": ["--print"],
        "dispatch_flags": {
            "valid_flags": ["--dangerously-skip-permissions", "--model", "--output-format"],
            "invalid_flags": ["--always-approve", "--non-interactive"],
            # Permission bypass is an explicit per-dispatch opt-in. The
            # default path uses the scoped --allowedTools profile.
            "required_flags": [],
        },
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "native",
            "env_vars_required": [],
            "non_interactive_flag": "--print",
        },
        "network_deps": {
            "required_endpoints": [],
            "optional_endpoints": [],
        },
        "panel_auth_check": {
            "probe": ["claude", "auth", "status"],
            "unauthenticated_markers": [
                '"loggedin": false',
                '"authmethod": "none"',
                "not logged in",
                "login required",
                "sign in",
            ],
        },
        "roles": ["architect", "pm"],
        "env_passthrough": [
            "ANTHROPIC_BASE_URL",
            "ANTHROPIC_AUTH_TOKEN",
            "ANTHROPIC_API_KEY",
            "CLAUDE_CONFIG_DIR",
        ],
        "strengths": ["long context", "reasoning", "code review", "planning"],
    },
    "codex": {
        "cli": "codex",
        "instruction_file": "AGENTS.md",
        "can_gh_write": True,
        # 'exec' subcommand + '-' reads prompt from stdin without requiring a TTY.
        # 'codex exec' sets approval:never by default — no bypass flag needed.
        # '-s workspace-write' confines writes to workdir + /tmp while allowing
        # model-generated file edits. Do NOT add --dangerously-bypass-approvals-and-sandbox:
        # it silently overrides -s and runs at danger-full-access (full host access).
        "non_interactive_flags": [
            "exec", "-",
            "-s", "workspace-write",
        ],
        "dispatch_flags": {
            # Codex exec accepts approval_policy through the generic -c/--config
            # override; --ask-for-approval was removed from the CLI.
            # Keep --sandbox as a valid long form of -s used in non_interactive_flags.
            "valid_flags": ["-c", "--model", "--sandbox"],
            "invalid_flags": [
                "--dangerously-bypass-approvals-and-sandbox",
                "--dangerously-skip-permissions",
                "--print",
                "--approval-policy",  # removed from Codex CLI; must not reappear
            ],
            # Sandbox mode is already supplied with its value via non_interactive_flags
            # (-s workspace-write). Do NOT put --sandbox here: required_flags are appended
            # as bare flags with no values by _dispatch_flags_for_agent(), and a bare
            # --sandbox makes codex CLI fail with "a value is required".
            "required_flags": [],
        },
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "native",
            "env_vars_required": [],
            "non_interactive_flag": "--version",
        },
        "network_deps": {
            "required_endpoints": [],
            "optional_endpoints": [],
        },
        "panel_auth_check": {
            "probe": ["codex", "login", "status"],
            "unauthenticated_markers": [
                "not logged in",
                "login required",
                "sign in",
            ],
        },
        "roles": ["builder", "verifier"],
        "env_passthrough": ["OPENAI_BASE_URL", "OPENAI_API_KEY"],
        "strengths": ["code completion", "inline edits", "fast iteration", "pr review", "code inspection"],
    },
    "agy": {
        "cli": "agy",
        "instruction_file": "GEMINI.md",
        "can_gh_write": True,
        "non_interactive_flags": [],
        "prompt_flag": "-p",     # placed last: agy -p "$PROMPT"
        "prompt_via_arg": True,
        "dispatch_flags": {
            "valid_flags": [
                "--print",
                "--model",
                "--add-dir",
                "--sandbox",
                "--dangerously-skip-permissions",
                "--print-timeout",
                "--mode",
            ],
            "invalid_flags": ["--always-approve", "--non-interactive"],
            "required_flags": [],
        },
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "unbuffered",
            "env_vars_required": ["PYTHONUNBUFFERED=1"],
            "non_interactive_flag": "-p",
        },
        "network_deps": {
            "required_endpoints": ["generativelanguage.googleapis.com:443", "oauth2.googleapis.com:443"],
            "optional_endpoints": ["stitch.googleapis.com:443"],
        },
        "auth_check": {
            "probe": ["agy", "--version"],
            "required_paths": ["~/.gemini/antigravity-cli/jetski_state.pbtxt"],
            "unauthenticated_markers": [
                "not signed in",
                "sign in",
                "login",
            ],
        },
        "roles": ["builder", "verifier"],
        "env_passthrough": ["GEMINI_BASE_URL", "GEMINI_API_KEY"],
        "strengths": ["multimodal", "large context", "search-augmented"],
    },
    "grok": {
        "cli": "grok",
        "instruction_file": "GROK.md",
        # Live TC-9 retest passed on 2026-10-04 (gh:#2034) after LIVE-13
        # permission-bypass fixes in PRs #1734/#1735.
        "can_gh_write": True,
        "non_interactive_flags": [],
        "prompt_flag": "--single",  # placed last: grok --single "$PROMPT"
        "prompt_via_arg": True,
        "dispatch_flags": {
            "valid_flags": [
                "--always-approve",
                "--permission-mode",
                "--output-format",
                "--model",
                "--rules",
                "--single",
                "--sandbox",
            ],
            "invalid_flags": ["--yes", "--dangerously-skip-permissions", "--print", "--non-interactive"],
            # Not unconditionally required (gh:#1925 part 1) — added explicitly
            # by _dispatch_flags_for_agent(skip_permissions=True) instead, which
            # dispatch_agent() auto-sets for Grok (see LIVE-13 and
            # docs/superpowers/specs/2026-10-04-grok-failclosed-permission-enforcement-design.md).
            "required_flags": [],
        },
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "native",
            "env_vars_required": [],
            "non_interactive_flag": "--single",
        },
        "network_deps": {
            "required_endpoints": ["cli-chat-proxy.grok.com:443"],
            "optional_endpoints": [],
        },
        "auth_check": {
            "probe": ["grok", "--version"],
            "unauthenticated_markers": [
                "not signed in",
                "sign in",
                "login",
            ],
        },
        "roles": ["builder", "architect"],
        "env_passthrough": [],
        "strengths": ["codebase understanding", "inline edits", "composer model", "fast iteration"],
    },
    "local": {
        "cli": "aider",
        # Local/gateway harnesses run against the repo root, where the shared
        # AGENTS.md is the operative convention file for sharing-drift checks.
        "instruction_file": "AGENTS.md",
        "can_gh_write": False,
        "non_interactive_flags": [],
        "dispatch_flags": {
            "valid_flags": [
                "--no-auto-commits",
                "--yes-always",
                "--openai-api-base",
                "--model",
                "--edit-format",
            ],
            "invalid_flags": ["--dangerously-skip-permissions", "--non-interactive"],
            "required_flags": ["--no-auto-commits", "--yes-always"],
        },
        "prompt_file_flag": "--message-file",
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "native",
            "env_vars_required": [],
            "non_interactive_flag": "--version",
        },
        "network_deps": {
            "required_endpoints": ["127.0.0.1:8000"],
            "optional_endpoints": [],
        },
        "roles": ["builder"],
        "env_passthrough": ["OPENAI_API_KEY"],
        "strengths": ["zero-cost inference", "on-device", "granular tasks"],
    },
    "openrouter": {
        "cli": "synlynk",
        # Gateway dispatch operates on the repo; AGENTS.md declared so the
        # instruction-file sharing check covers it.
        "instruction_file": "AGENTS.md",
        "can_gh_write": False,
        # "gateway dispatch" is the real subcommand (synlynk/cli.py:598-603).
        # --model is appended generically by dispatch_agent() when a model
        # is passed; --prompt is appended by the prompt_flag/prompt_via_arg
        # mechanism below (dispatch.py:4280-4289), carrying the task text.
        "non_interactive_flags": ["gateway", "dispatch"],
        "prompt_flag": "--prompt",
        "prompt_via_arg": True,
        "dispatch_flags": {
            "valid_flags": ["--model", "--config"],
            "invalid_flags": ["--dangerously-skip-permissions", "--always-approve", "--non-interactive"],
            "required_flags": [],
        },
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "native",
            "env_vars_required": [],
            "non_interactive_flag": "--prompt",
        },
        "network_deps": {
            "required_endpoints": ["openrouter.ai:443"],
            "optional_endpoints": [],
        },
        "roles": ["builder"],
        "env_passthrough": ["OPENROUTER_API_KEY"],
        "strengths": ["model-agnostic HTTP dispatch", "BYOK provider aggregation", "no vendor CLI required"],
    },
    "muse": {
        "cli": "muse",
        "instruction_file": "AGENTS.md",
        "can_gh_write": True,
        "non_interactive_flags": ["exec"],
        "prompt_via_arg": True,
        "dispatch_flags": {
            "valid_flags": [
                "--json",
                "--provider",
                "--model",
                "--approval-mode",
                "--workspace",
                "--trust-workspace",
                "--yolo",
            ],
            "invalid_flags": ["--dangerously-skip-permissions", "--always-approve"],
            # Skip-permissions equivalent for Muse is '--approval-mode never'
            # (or '--yolo' to also disable the sandbox).
            "required_flags": ["--json", "--approval-mode"],
        },
        "headless_contract": {
            "requires_pty": False,
            "stdout_flush_method": "native",
            "env_vars_required": [],
            "non_interactive_flag": "exec",
        },
        "network_deps": {
            "required_endpoints": [],
            "optional_endpoints": [],
        },
        "auth_check": {
            "probe": ["muse", "--version"],
            "unauthenticated_markers": [
                "not logged in",
                "login required",
                "missing api key",
            ],
        },
        "roles": ["builder", "verifier"],
        "env_passthrough": ["MUSE_API_KEY", "META_API_KEY"],
        "strengths": ["surgical refactoring", "algorithmic synthesis", "automated unit testing", "high throughput"],
    },
}

# Core fleet = product-supported interactive + dispatch agents.
# local and muse remain dispatchable via experimental/next-gen paths.
CORE_FLEET = frozenset({"claude", "agy", "codex", "grok"})
EXPERIMENTAL_FLEET = frozenset({"local", "muse"})
NEXT_GEN_FLEET = frozenset({"muse"})
EXTENDED_FLEET = frozenset({"local", "muse"})
PROVEN_FRESHNESS_DAYS = 7
MATRIX_LIVE_BUDGET_USD = 10.0
AGENT_BUILDER_ONLY = frozenset({"codex"})
CORE_INSTRUCTION_FILES = {
    "claude": "CLAUDE.md",
    "agy": "GEMINI.md",
    "codex": "AGENTS.md",
    "grok": "GROK.md",
}

AGENT_PANEL_QUERY_TIMEOUT_SECONDS = {
    "codex": 300,
    "grok": 300,
}


def _role_dispatch_story_id(org_role: str) -> str:
    """Deterministic synthetic story_id for role/agent_id-driven dispatches with no real story.

    Pure function — safe to call from both the read path (resolve_dispatch_harness,
    no DB access) and the write path (_write_capability_rating, seeds this ID lazily).
    Never persisted to daemon_jobs.story_id or any other real-story-consuming field.
    """
    return f"__role_dispatch_{org_role}__"


def augment_path_for_harnesses(existing_path: str | None = None) -> str:
    """Ensure standard harness and runtime bin directories are on PATH.

    Prevents 'command not found' (exit code 127) when synlynk daemon or dispatch
    is run under minimal supervisor environments (such as launchd or systemd)
    where interactive shell rc files (~/.zshrc, ~/.bashrc) are not loaded.
    """
    path_str = existing_path if existing_path is not None else os.environ.get("PATH", "")
    parts = [p for p in path_str.split(os.pathsep) if p]
    home = os.path.expanduser("~")

    candidates = [
        os.path.join(home, ".local", "bin"),
        os.path.join(home, ".grok", "bin"),
        os.path.join(home, ".synlynk", "bin"),
        os.path.join(home, ".pyenv", "shims"),
        "/opt/homebrew/bin",
        "/opt/homebrew/sbin",
        "/usr/local/bin",
    ]

    nvm_dir = os.environ.get("NVM_DIR", os.path.join(home, ".nvm"))
    nvm_versions_dir = os.path.join(nvm_dir, "versions", "node")
    if os.path.isdir(nvm_versions_dir):
        try:
            for v in sorted(os.listdir(nvm_versions_dir), reverse=True):
                v_bin = os.path.join(nvm_versions_dir, v, "bin")
                if os.path.isdir(v_bin) and v_bin not in candidates:
                    candidates.append(v_bin)
        except Exception:
            pass

    for candidate in candidates:
        if candidate not in parts and os.path.isdir(candidate):
            parts.append(candidate)

    return os.pathsep.join(parts)


_import_root_logger = logging.getLogger(__name__)
_UNSET = object()
_WARNED_WORKTREE_ROOTS: set[str] = set()
_WARN_LOCK = threading.Lock()


def _default_import_root() -> str:
    import synlynk

    return str(Path(synlynk.__file__).resolve().parent.parent)


def _read_recorded_stable_root() -> Optional[str]:
    """Read a recorded stable import root from ~/.synlynk/stable_root without writing."""
    stable_file = Path(os.path.expanduser("~/.synlynk")) / "stable_root"
    try:
        if not stable_file.is_file():
            return None
        raw = stable_file.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in raw.splitlines():
        candidate = line.strip()
        if candidate and not candidate.startswith("#"):
            return os.path.abspath(os.path.expanduser(candidate))
    return None


def resolve_stable_import_root(fallback: Any = _UNSET) -> Optional[str]:
    """Resolve a worktree-independent synlynk import root.

    Precedence:
    1. Explicit ``SYNLYNK_STABLE_ROOT`` environment override.
    2. Recorded stable install path in ``~/.synlynk/stable_root`` (read-only).
    3. Caller-supplied ``fallback`` (or the running ``synlynk`` package root).
       If the fallback path contains a ``/worktrees/`` segment, log a clear
       warning once and still return it.
    """
    override = (os.environ.get("SYNLYNK_STABLE_ROOT") or "").strip()
    if override:
        override = os.path.abspath(os.path.expanduser(override))
        if (Path(override) / "synlynk" / "__init__.py").is_file():
            return override

    recorded = _read_recorded_stable_root()
    if recorded and (Path(recorded) / "synlynk" / "__init__.py").is_file():
        return recorded

    if fallback is _UNSET:
        resolved: Optional[str] = _default_import_root()
    elif callable(fallback):
        resolved = fallback()
    else:
        resolved = fallback

    if resolved:
        normalized = resolved.replace("\\", "/")
        if "/worktrees/" in normalized:
            with _WARN_LOCK:
                should_warn = normalized not in _WARNED_WORKTREE_ROOTS
                if should_warn:
                    _WARNED_WORKTREE_ROOTS.add(normalized)
            if should_warn:
                _import_root_logger.warning(
                    "Resolved synlynk import root %r is inside an ephemeral worktree "
                    "(/worktrees/); set SYNLYNK_STABLE_ROOT or record a durable path in "
                    "~/.synlynk/stable_root to avoid ModuleNotFoundError after pruning.",
                    resolved,
                )
    return resolved


# Graphify versions whose output schema the graph adapter has been verified against.
SUPPORTED_GRAPHIFY_VERSIONS = ("0.9.67",)

DISPATCH_PASS_ENV_ALLOWLIST = frozenset({"OPENROUTER_API_KEY"})

