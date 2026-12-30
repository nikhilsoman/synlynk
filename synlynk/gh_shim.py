"""Shared ``gh`` guard for interactive and dispatched harness sessions.

The harness markers are set by supported agent CLIs or by synlynk when it
starts a child: ``SYNLYNK_HARNESS``, ``CLAUDECODE``, ``CURSOR_AGENT``,
``CODEX_SANDBOX``, ``GROK_BUILD``, ``ANTIGRAVITY``, and ``GEMINI_CLI``.
``CI`` and ``GITHUB_ACTIONS`` deliberately do not count; CI jobs must keep
using their real or test ``gh`` binary.
"""

from __future__ import annotations

import os
import hashlib
import re
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
from typing import Mapping, Optional


HARNESS_ENV_KEYS = (
    "SYNLYNK_HARNESS",
    "CLAUDECODE",
    "CURSOR_AGENT",
    "CODEX_SANDBOX",
    "GROK_BUILD",
    "ANTIGRAVITY",
    "GEMINI_CLI",
)
KNOWN_ROLES = (
    "dev", "qa", "pm", "architect", "tpm", "designer", "marketing", "synlynk-bot",
)
REFUSAL = "synlynk gh refused: use synlynk gh --role <role> -- …; host identity is not used"

# Global flags that consume the following argument. Everything else that
# starts with "-" is treated as a boolean flag so `gh pr merge` and
# `gh pr review --approve` are recognized with repo/host overrides present.
_GH_GLOBAL_WITH_VALUE = {"--repo", "-R", "--hostname", "--jq"}


def _is_harness_session(env: Optional[Mapping[str, str]] = None) -> bool:
    """Return whether any supported harness marker is set to a non-empty value."""
    values = env if env is not None else os.environ
    return any(values.get(key, "") for key in HARNESS_ENV_KEYS)


def _truthy(value: str) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


def _repo_slug(env: Mapping[str, str]) -> str:
    """Return the repository targeted by a host-auth call, when discoverable."""
    args = list(env.get("SYNLYNK_GH_CALL_ARGS", "").split("\0")) if env.get("SYNLYNK_GH_CALL_ARGS") else []
    if "--repo" in args:
        index = args.index("--repo")
        if index + 1 < len(args):
            return args[index + 1]
    try:
        remote = subprocess.run(
            ["git", "-C", os.getcwd(), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        remote = ""
    if remote:
        remote = remote.removesuffix(".git")
        if remote.startswith("git@github.com:"):
            return remote.split(":", 1)[1]
        if "github.com/" in remote:
            return remote.split("github.com/", 1)[1]
    return "unknown"


def record_host_auth_gh_call(args: list, *, env: Optional[Mapping[str, str]] = None) -> None:
    """Record an invocation that is proceeding with the host GitHub identity."""
    values = env if env is not None else os.environ
    try:
        from synlynk.sentinel import log_telemetry_event

        log_telemetry_event({
            "type": "gh_host_auth",
            "actor": values.get("GITHUB_ACTOR") or values.get("USER") or values.get("LOGNAME") or "unknown",
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "repo": _repo_slug({**values, "SYNLYNK_GH_CALL_ARGS": "\0".join(str(item) for item in args)}),
            "gh_call": "gh " + shlex.join([str(item) for item in args]),
            "args": [str(item) for item in args],
        })
    except Exception:
        # Auditing must never prevent the explicitly opted-in command from running.
        pass


def _real_gh_path(env: Mapping[str, str], shim_dir: str) -> Optional[str]:
    """Find ``gh`` after removing this shim directory from PATH."""
    entries = env.get("PATH", "").split(os.pathsep)
    shim_real = os.path.realpath(shim_dir)
    real_path = os.pathsep.join(
        entry for entry in entries if os.path.realpath(entry or os.curdir) != shim_real
    )
    return shutil.which("gh", path=real_path)


def write_shim(path: str) -> str:
    """Write an executable wrapper at *path* and return the path."""
    shim_dir = os.path.dirname(os.path.realpath(path))
    package_root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    script = (
        f"#!{sys.executable}\n"
        "import os\n"
        "import sys\n"
        "os.environ.setdefault('SYNLYNK_ALLOW_CWD_FALLBACK', '1')\n"
        "os.environ.setdefault('SYNLYNK_FAST_CLI', '1')\n"
        f"sys.path.insert(0, {package_root!r})\n"
        "from synlynk.gh_shim import main\n"
        "raise SystemExit(main(shim_dir=os.path.dirname(os.path.realpath(__file__))))\n"
    )
    os.makedirs(shim_dir, mode=0o700, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(script)
    os.chmod(path, stat.S_IRWXU)
    return path


def install_shim() -> str:
    shim_dir = os.path.expanduser("~/.synlynk/gh-shim")
    write_shim(os.path.join(shim_dir, "gh"))
    return shim_dir


def shim_env(role: Optional[str] = None) -> str:
    """Print exports for ``eval "$(synlynk gh --shim-env)"``.

    When ``role`` is set, also export ``SYNLYNK_GH_ROLE`` so git's
    ``credential.helper`` invocation of the shim can resolve a role token
    (gh:#5242). ``--shim-env`` previously dropped ``--role``.
    """
    lines = [f'export PATH="{install_shim()}:$PATH"']
    if role:
        lines.append(f"export SYNLYNK_GH_ROLE={shlex.quote(role)}")
    return "\n".join(lines)


def _gh_positionals(args: list) -> tuple:
    """Return (positional commands, raw tokens) from a gh argv."""
    positionals = []
    tokens = [str(item) for item in args]
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            positionals.extend(tokens[index + 1:])
            break
        if token in _GH_GLOBAL_WITH_VALUE:
            index += 2
            continue
        if token.startswith("-"):
            index += 1
            continue
        positionals.append(token)
        index += 1
    return positionals, tokens


def _gh_action_requires_trusted_receipt(args: list) -> bool:
    """True for the unattended merge/approve actions the receipt gate names."""
    positionals, tokens = _gh_positionals(args)
    if len(positionals) < 2 or positionals[0] != "pr":
        return False
    if positionals[1] == "merge":
        return True
    if positionals[1] != "review":
        return False
    return any(
        token == "--approve"
        or (token.startswith("-") and not token.startswith("--") and "a" in token[1:])
        for token in tokens
    )


_SHADOW_FALLBACK = frozenset({"muse"})

# GraphQL mutations that merge a PR or submit a binding review. `gh api graphql`
# carries these inside the query text, so the REST path checks below miss them.
_GRAPHQL_MERGE_RE = re.compile(
    r"\b(mergePullRequest|enablePullRequestAutoMerge|mergeBranch)\b", re.IGNORECASE)
_GRAPHQL_REVIEW_MUTATION_RE = re.compile(
    r"\b(addPullRequestReview|submitPullRequestReview)\b", re.IGNORECASE)
_BINDING_EVENT_RE = re.compile(r"\b(approve|request[_-]?changes)\b", re.IGNORECASE)


def _shadow_harnesses() -> frozenset:
    """Shadow-only harness names from ``capability_policy.shadow_only_harnesses``.

    Same single source of truth the dispatch router reads. Any import or lookup
    failure falls back to the built-in default so the refusal fails closed.
    The policy lookup walks up from the current directory, so it is only as
    reliable as the cwd the shim runs in.
    """
    try:
        from synlynk.capability_probe import _shadow_only_harnesses

        return frozenset(_shadow_only_harnesses())
    except Exception:
        return _SHADOW_FALLBACK


def _shadow_review_upgrade_lifts_binding_review(env: Mapping[str, str]) -> bool:
    """Return whether policy.json marks the shadow harness review as binding.

    Deliberately NOT read from the environment: a shadow harness controls its own
    shell env and could self-upgrade with ``VAR=1 gh pr review --approve``. Only
    ``overrides.merge_authority.shadow_review.upgraded`` in policy.json counts.
    """
    harness = (env.get("SYNLYNK_HARNESS_NAME") or "").strip().lower()
    try:
        from synlynk.db import _shadow_review_upgraded

        return bool(_shadow_review_upgraded(harness))
    except Exception:
        return False


def _is_input_flag(token: str) -> bool:
    """True for ``--input`` in separated or ``--input=FILE`` form."""
    return token == "--input" or token.startswith("--input=")


def _tokens_include_short_flag(tokens: list, letter: str) -> bool:
    """Return whether any combined single-dash flag includes *letter* (case-sensitive)."""
    for token in tokens:
        if token.startswith("-") and not token.startswith("--") and token != "-":
            if letter in token[1:]:
                return True
    return False


def shadow_harness_refusal(args: list, env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Refuse binding review/merge calls from shadow harnesses (P5.3).

    When the coordinator ledger identifies ``SYNLYNK_JOB_ID`` as a typed
    shadow review job, the shim refuses every GitHub command.

    A job with ``SYNLYNK_HARNESS_NAME`` in the shadow set (``muse`` by default,
    from ``capability_policy.shadow_only_harnesses``) is refused approve,
    request-changes and merge through the shim: only ``COMMENT`` reviews are
    allowed. ``overrides.merge_authority.shadow_review.upgraded`` in policy.json
    lifts the refusal for approve/request-changes only; merge stays refused
    until a separate, later upgrade.

    Limits (this is a convention check, not a sandbox): the identity comes from
    ``SYNLYNK_HARNESS_NAME`` in the job's own environment, so a job that unsets
    or changes it is not recognised, and a job that calls ``gh`` by absolute path
    never reaches the shim. A missing identity is allowed on purpose, because
    failing closed would break every human and non-harness caller. The binding
    controls are role-token scope, branch protection and the cross-harness
    review gate, not this function.
    """
    values = env if env is not None else os.environ
    if values.get("SYNLYNK_JOB_ID"):
        from synlynk.db import shadow_job_context

        if shadow_job_context(values):
            return "synlynk gh refused: typed shadow review jobs cannot use GitHub"
    harness = (values.get("SYNLYNK_HARNESS_NAME") or "").strip().lower()
    if harness not in _shadow_harnesses():
        return None
    message = (
        f"synlynk gh refused: {harness} is a shadow harness; post a COMMENT "
        f'review prefixed "SHADOW ({harness}):" instead'
    )
    positionals, tokens = _gh_positionals(args)
    if not positionals:
        return None
    lowered = [token.lower() for token in tokens]
    if positionals[0] == "pr":
        if len(positionals) >= 2 and positionals[1] == "merge":
            return message
        if len(positionals) >= 2 and positionals[1] == "review":
            is_approve = "--approve" in lowered or _tokens_include_short_flag(tokens, "a")
            is_request_changes = (
                "--request-changes" in lowered or _tokens_include_short_flag(tokens, "r")
            )
            if is_approve or is_request_changes:
                if _shadow_review_upgrade_lifts_binding_review(values):
                    return None
                return message
            return None
        return None
    if positionals[0] == "api":
        if "graphql" in lowered:
            joined = "\n".join(tokens)
            # A query or variables read from a file or stdin cannot be inspected.
            if any(_is_input_flag(t) or re.search(r"(^|=)@", t) for t in tokens):
                return message
            if _GRAPHQL_MERGE_RE.search(joined):
                return message
            if _GRAPHQL_REVIEW_MUTATION_RE.search(joined) and _BINDING_EVENT_RE.search(joined):
                if _shadow_review_upgrade_lifts_binding_review(values):
                    return None
                return message
            return None
        is_merge_endpoint = any(
            re.search(r"pulls/\d+/merge\b", token, re.IGNORECASE) for token in tokens
        )
        if is_merge_endpoint:
            return message
        has_reviews_endpoint = any("/reviews" in token.lower() for token in tokens)
        has_binding_event = any(
            re.search(r"event\s*=\s*(approve|request[_-]?changes)\b", token, re.IGNORECASE)
            for token in tokens
        )
        if has_reviews_endpoint and any(
            _is_input_flag(t) or re.search(r"(^|=)@", t) for t in tokens
        ):
            return message  # event may come from a file or stdin we cannot read
        if has_reviews_endpoint and has_binding_event:
            if _shadow_review_upgrade_lifts_binding_review(values):
                return None
            return message
        return None
    return None


def _read_instruction_receipt_text(env: Mapping[str, str]) -> str:
    """Read the live receipt file and job log, whichever the child has written."""
    chunks = []
    for key in ("SYNLYNK_INSTRUCTION_RECEIPT_FILE", "SYNLYNK_JOB_LOG"):
        path = (env.get(key) or "").strip()
        if not path:
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                chunks.append(handle.read())
        except OSError:
            continue
    return "\n".join(chunks)


def instruction_receipt_merge_refusal(args: list, env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Refuse merge/approve while this job's instruction receipt is untrusted.

    ``synlynk jobs`` already downgrades a finished job and prints
    "unattended completion/merge blocked", but that runs after the job's own
    shell can call ``gh pr merge``. This is the check that runs first.
    Jobs with no expected instruction version keep the legacy allow path.
    """
    if not _gh_action_requires_trusted_receipt(args):
        return None
    values = env if env is not None else os.environ
    expected = (values.get("SYNLYNK_EXPECTED_INSTRUCTION_VERSION") or "").strip()
    if not expected:
        return None
    from synlynk.jobs import _check_instruction_receipt, _instruction_receipt_is_trusted

    text = _read_instruction_receipt_text(values)
    status = _check_instruction_receipt(text, expected)
    if status is None:
        status = "absent"
    waived = bool((values.get("SYNLYNK_INSTRUCTION_RECEIPT_WAIVER") or "").strip())
    if _instruction_receipt_is_trusted(status, expected, waived=waived):
        return None
    return (
        "synlynk gh refused: instruction receipt is untrusted "
        f"(status={status!r}, expected={expected!r}) "
        "— unattended completion/merge blocked"
    )


def coordination_write_refusal(args: list, env: Mapping[str, str]) -> Optional[str]:
    """Require the current running token at managed GitHub write entry points."""
    db = env.get("SYNLYNK_COORDINATION_DB")
    attempt = env.get("SYNLYNK_ATTEMPT_ID")
    token = env.get("SYNLYNK_ATTEMPT_TOKEN")
    if not any((db, attempt, token, env.get("SYNLYNK_ATTEMPT_REQUEST"))):
        return None
    commands, tokens = _gh_positionals(args)
    writes = {
        "pr": {"create", "new", "edit", "close", "reopen", "merge", "review", "comment", "update-branch",
               "ready", "lock", "unlock", "revert"},
        "issue": {"create", "edit", "close", "reopen", "comment", "delete", "transfer", "lock",
                  "unlock", "pin", "unpin"},
        "release": {"create", "edit", "delete", "upload", "delete-asset"},
    }
    protected = len(commands) >= 2 and commands[1] in writes.get(commands[0], ())
    if commands and commands[0] == "api":
        protected = any(
            t in ("-f", "-F", "--field", "--raw-field", "-X", "--method")
            or t.startswith(("--field=", "--raw-field=", "--method=", "-X"))
            or _is_input_flag(t)
            for t in tokens
        )
    if not protected:
        return None
    if db and attempt and token:
        from synlynk.coordinator import check_protected_write

        try:
            with closing(sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True)) as conn:
                if check_protected_write(conn, attempt, token):
                    return None
        except (sqlite3.Error, ValueError):
            pass
    return "synlynk gh refused: coordination attempt is stale or unavailable"


def _managed_pr_command(args, env, binary):
    """Run coordinated PR writes through the ledger, returning None for other commands."""
    commands, tokens = _gh_positionals(args)
    if (not env.get("SYNLYNK_COORDINATION_DB") or len(commands) < 2
            or commands[0] != "pr" or commands[1] not in ("create", "new", "merge")):
        return None
    refusal = (instruction_receipt_merge_refusal(args, env=env)
               or coordination_write_refusal(args, env)
               or shadow_harness_refusal(args, env=env))
    if refusal or not (env.get("GH_TOKEN") or env.get("GITHUB_TOKEN")):
        print(refusal or REFUSAL, file=sys.stderr)
        return 1
    from synlynk.effects_journal import Refused, run_managed_pr

    def gh(command, *, capture_output):
        return subprocess.run(
            [binary, *command], env=env, capture_output=capture_output, text=True, check=False,
        )

    try:
        database = Path(env["SYNLYNK_COORDINATION_DB"]).as_uri() + "?mode=rw"
        # gh permits a global repo option before the command as well.
        index = 0
        while tokens[index] in ("--repo", "-R") or tokens[index].startswith(("--repo=", "-R=")):
            index += 1 if "=" in tokens[index] else 2
        if tokens[index:index + 2] != commands[:2]:
            raise Refused("Unsupported options before the managed PR command")
        managed_args = [*commands[:2], *tokens[:index], *tokens[index + 2:]]
        with closing(sqlite3.connect(database, uri=True, timeout=30)) as conn:
            return run_managed_pr(conn, env.get("SYNLYNK_ATTEMPT_ID"),
                                  env.get("SYNLYNK_ATTEMPT_TOKEN"), managed_args, gh,
                                  role=env.get("SYNLYNK_GH_ROLE", ""))
    except (Refused, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"synlynk gh refused: {exc}", file=sys.stderr)
        return 1


def run_shim(args: list, env: Optional[Mapping[str, str]] = None, shim_dir: Optional[str] = None) -> int:
    child_env = dict(env if env is not None else os.environ)
    # Register or heartbeat the session for multi-harness coordination tracking
    register_or_heartbeat_session(child_env)
    refusal = (instruction_receipt_merge_refusal(args, env=child_env)
               or coordination_write_refusal(args, child_env))
    if refusal:
        print(refusal, file=sys.stderr)
        return 1
    refusal = shadow_harness_refusal(args, env=child_env)
    if refusal:
        print(refusal, file=sys.stderr)
        return 1
    current_shim_dir = shim_dir or os.path.dirname(os.path.realpath(sys.argv[0]))
    harness = _is_harness_session(child_env)
    role = child_env.get("SYNLYNK_GH_ROLE", "")
    current_token = child_env.get("GH_TOKEN") or child_env.get("GITHUB_TOKEN")

    # If role is known and token is present, refresh if the daemon cache has a newer token (Issue #2318)
    if harness and role in KNOWN_ROLES and current_token:
        try:
            from synlynk.dispatch import _isolated_gh_config_dir, _resolve_dispatch_gh_token
            fresh_token = _resolve_dispatch_gh_token(role)
            if fresh_token and fresh_token != current_token:
                child_env["GH_TOKEN"] = fresh_token
                child_env["GITHUB_TOKEN"] = fresh_token
                child_env["GH_CONFIG_DIR"] = _isolated_gh_config_dir()
                current_token = fresh_token
        except Exception:
            pass

    has_token = bool(current_token)
    if harness and not has_token and role in KNOWN_ROLES:
        os.execvpe(
            sys.executable,
            [sys.executable, "-m", "synlynk", "gh", "--role", role, "--"] + list(args),
            child_env,
        )
    if harness and not has_token and not _truthy(child_env.get("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "")):
        print(REFUSAL, file=sys.stderr)
        return 1

    real_gh = _real_gh_path(child_env, current_shim_dir)
    if not real_gh:
        print("synlynk gh shim: real gh binary not found on PATH", file=sys.stderr)
        return 127
    if harness and not has_token and _truthy(child_env.get("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "")):
        record_host_auth_gh_call(args, env=child_env)
    managed = _managed_pr_command(args, child_env, real_gh)
    if managed is not None:
        return managed
    os.execvpe(real_gh, [real_gh] + list(args), child_env)
    return 127


def run_gh(args: list, *, env: Optional[Mapping[str, str]] = None, **kwargs):
    """Run an internal ``gh`` call through the harness identity guard.

    Internal Python callers cannot rely on the caller having sourced the shell
    shim.  Apply the same fail-closed rule here, and resolve a marked role to
    its cached App token before invoking the real binary.
    """
    child_env = dict(env if env is not None else os.environ)
    refusal = (instruction_receipt_merge_refusal(args, env=child_env)
               or coordination_write_refusal(args, child_env))
    if refusal:
        return subprocess.CompletedProcess(
            ["gh"] + list(args), 1, "", refusal + "\n"
        )
    refusal = shadow_harness_refusal(args, env=child_env)
    if refusal:
        return subprocess.CompletedProcess(
            ["gh"] + list(args), 1, "", refusal + "\n"
        )
    if _is_harness_session(child_env) and not (
        child_env.get("GH_TOKEN") or child_env.get("GITHUB_TOKEN")
    ):
        role = child_env.get("SYNLYNK_GH_ROLE", "")
        token = None
        if role in KNOWN_ROLES:
            try:
                from synlynk.dispatch import _isolated_gh_config_dir, _resolve_dispatch_gh_token
                token = _resolve_dispatch_gh_token(role)
                if token:
                    child_env["GH_TOKEN"] = token
                    child_env["GITHUB_TOKEN"] = token
                    child_env["GH_CONFIG_DIR"] = _isolated_gh_config_dir()
            except Exception:
                token = None
        if not token and not _truthy(child_env.get("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "")):
            return subprocess.CompletedProcess(
                ["gh"] + list(args), 1, "", REFUSAL + "\n"
            )
        if not token:
            record_host_auth_gh_call(args, env=child_env)
    call_kwargs = dict(kwargs)
    call_kwargs["env"] = child_env
    return subprocess.run(["gh"] + list(args), **call_kwargs)


def main(args: Optional[list] = None, shim_dir: Optional[str] = None) -> int:
    return run_shim(list(sys.argv[1:] if args is None else args), shim_dir=shim_dir)




def _get_harness_name(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Extract the harness name from environment markers."""
    values = env if env is not None else os.environ
    harness_map = {
        "SYNLYNK_HARNESS": "synlynk",
        "CLAUDECODE": "claude",
        "CURSOR_AGENT": "cursor",
        "CODEX_SANDBOX": "codex",
        "GROK_BUILD": "grok",
        "ANTIGRAVITY": "agy",
        "GEMINI_CLI": "gemini",
    }
    for env_key, harness_name in harness_map.items():
        if values.get(env_key):
            return harness_name
    return None


def register_or_heartbeat_session(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Register or heartbeat the current gh_shim session.
    
    Returns the session_id if registration/heartbeat succeeded, None otherwise.
    """
    values = env if env is not None else os.environ
    
    if not _is_harness_session(values):
        return None
    
    harness = _get_harness_name(values)
    if not harness:
        return None
    
    session_id = values.get("SYNLYNK_SESSION_ID")
    job_id = values.get("SYNLYNK_JOB_ID")
    if not session_id and job_id and values.get("SYNLYNK_HARNESS_NAME"):
        session_id = f"dispatch:{values['SYNLYNK_HARNESS_NAME']}:{job_id}"
    if not session_id:
        identity = f"{os.getppid()}:{harness}:{values.get('SYNLYNK_GH_ROLE', '')}"
        session_id = f"sess-{hashlib.sha256(identity.encode()).hexdigest()[:12]}"
    
    try:
        from synlynk.session import register_session, heartbeat_session
        
        if session_id:
            # Try to heartbeat first
            if heartbeat_session(session_id):
                return session_id
        
        # Register or renew session
        result = register_session(
            harness,
            role=values.get("SYNLYNK_GH_ROLE"),
            session_id=session_id,
        )
        return result.get("session_id")
    except Exception:
        # Session registration failures must never block gh operations
        return None

__all__ = [
    "_is_harness_session",
    "install_shim",
    "instruction_receipt_merge_refusal",
    "main",
    "run_gh",
    "run_shim",
    "shadow_harness_refusal",
    "shim_env",
    "write_shim",
]
