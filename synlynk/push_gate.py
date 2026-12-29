"""Role-token push gating, token redaction, and audit logging (gh:#6313)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Optional, Sequence

from synlynk.charter_schema import KNOWN_ROLES
from synlynk.policy import get_push_gate

ALLOWED_WORK_BRANCH_PREFIXES = ("dispatch/", "chore/", "fix/", "feat/")
PROTECTED_BRANCHES = frozenset({
    "main",
    "master",
    "HEAD",
    "unstable",
    "staging",
    "production",
    "prod",
})
PROTECTED_REF_PREFIXES = (
    "refs/tags/",
    "refs/remotes/",
    "refs/pull/",
    "refs/notes/",
    "release/",
    "origin/",
)
_FORCE_OR_DESTRUCTIVE_FLAGS = frozenset({
    "-f",
    "--force",
    "--force-with-lease",
    "--force-if-includes",
    "-d",
    "--delete",
    "--mirror",
    "--tags",
    "--all",
})
_TOKEN_PATTERNS = (
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{6,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{6,}"),
    re.compile(r"(x-access-token:)[^@/\s]+"),
)


class PushRefusedError(PermissionError):
    """Raised when a role-token push violates policy or protection rules."""


@dataclass(frozen=True)
class PushGateDecision:
    """Result of evaluating merge_authority.push_gate against a target push."""

    allowed: bool
    push_gate: str
    branch: str
    reason: str
    requires_owner_approval: bool = False
    is_force: bool = False
    is_protected: bool = False


@dataclass(frozen=True)
class PushResult:
    """Outcome of a role-token git push attempt."""

    returncode: int
    stdout: str
    stderr: str
    branch: str
    head_sha: str
    push_gate: str
    role: str
    audited: bool


def redact_tokens(text: str, extra_tokens: Sequence[str] = ()) -> str:
    """Mask role/GitHub tokens in logs, errors, and audit fields."""
    if not text:
        return text
    masked = str(text)
    candidates: list[str] = [str(tok) for tok in extra_tokens if tok]
    try:
        from synlynk.github_app_auth import _load_redaction_tokens

        candidates.extend(str(tok) for tok in _load_redaction_tokens() if tok)
    except Exception:
        pass
    for token in sorted(set(candidates), key=len, reverse=True):
        masked = masked.replace(token, "[REDACTED]")
    for idx, pattern in enumerate(_TOKEN_PATTERNS):
        if idx == 2:
            masked = pattern.sub(r"\1[REDACTED]", masked)
        else:
            masked = pattern.sub("[REDACTED]", masked)
    return masked


def _has_force_flag(push_args: Sequence[str]) -> bool:
    for arg in push_args:
        token = str(arg).strip()
        if not token:
            continue
        if token == "--":
            break
        if token in _FORCE_OR_DESTRUCTIVE_FLAGS:
            return True
        if token.startswith("--force-with-lease="):
            return True
        if token.startswith("-") and not token.startswith("--") and ("f" in token[1:] or "d" in token[1:]):
            return True
    return False


def _extract_push_refspecs(push_args: Sequence[str]) -> list[str]:
    """Extract positional refspec arguments from *push_args*, including after '--'."""
    refspecs: list[str] = []
    after_double_dash = False
    for arg in push_args:
        token = str(arg).strip()
        if not after_double_dash:
            if token == "--":
                after_double_dash = True
                continue
            if token.startswith("-") and not any(ch.isspace() for ch in token):
                continue
        refspecs.append(token)
    return refspecs


def _parse_push_refspec(refspec: str) -> tuple[str, bool, bool]:
    """Return (normalized_branch_or_ref, is_force_or_delete, is_protected)."""
    raw = (refspec or "").strip()
    if not raw:
        return "", False, True

    is_force = raw.startswith("+")
    if is_force:
        raw = raw[1:]

    if raw.startswith("-"):
        return raw, is_force, True

    if ":" in raw:
        src, dst = raw.split(":", 1)
        if not src.strip():
            return dst.strip(), True, True
        target = dst.strip()
        if target.startswith("+"):
            is_force = True
            target = target[1:]
    else:
        target = raw

    if not target or target.startswith("-"):
        return target, is_force, True

    if target.startswith("refs/heads/"):
        branch = target[len("refs/heads/"):]
        protected = is_protected_ref(branch)
        return branch, is_force, protected

    if target.startswith("refs/"):
        return target, is_force, True

    return target, is_force, is_protected_ref(target)


def is_protected_ref(branch_or_ref: Optional[str]) -> bool:
    """Return True if *branch_or_ref* targets a protected branch or ref."""
    raw = (branch_or_ref or "").strip()
    if not raw:
        return True
    if raw.startswith("+"):
        raw = raw[1:]
    if ":" in raw:
        src, dst = raw.split(":", 1)
        if not src.strip():
            return True
        raw = dst.strip().lstrip("+")
    if raw.startswith("refs/heads/"):
        raw = raw[len("refs/heads/"):]
    elif raw.startswith("refs/"):
        return True
    if not raw or raw.startswith("-") or raw in PROTECTED_BRANCHES:
        return True
    return any(raw.startswith(prefix) for prefix in PROTECTED_REF_PREFIXES)


def matches_work_branch(branch: str) -> bool:
    """Return True when *branch* matches dispatch/*, chore/*, fix/*, or feat/*."""
    if not branch or any(ch.isspace() for ch in branch) or ".." in branch:
        return False
    for prefix in ALLOWED_WORK_BRANCH_PREFIXES:
        if branch.startswith(prefix) and len(branch) > len(prefix):
            return True
    return False


def evaluate_role_push(
    branch_or_refspec: Optional[str],
    *,
    repo_path: Optional[str] = None,
    workspace_name: Optional[str] = None,
    force: bool = False,
    push_args: Sequence[str] = (),
    owner_approved: bool = False,
    owner_approval_marker: Optional[str] = None,
) -> PushGateDecision:
    """Evaluate whether a role-token push is allowed under merge_authority.push_gate."""
    resolved_repo = repo_path if repo_path is not None else os.getcwd()
    gate = get_push_gate(repo_path=resolved_repo, workspace_name=workspace_name)

    if force or _has_force_flag(push_args):
        return PushGateDecision(
            allowed=False,
            push_gate=gate,
            branch=str(branch_or_refspec or ""),
            reason="force-push and destructive push flags are refused regardless of push_gate",
            is_force=True,
        )

    extra_refspecs = _extract_push_refspecs(push_args)
    parsed_refspecs = [_parse_push_refspec(raw) for raw in (branch_or_refspec or "", *extra_refspecs)]

    for branch, refspec_force, _ in parsed_refspecs:
        if refspec_force:
            return PushGateDecision(
                allowed=False,
                push_gate=gate,
                branch=branch,
                reason="force-push refspecs (+) and ref deletions are refused regardless of push_gate",
                is_force=True,
            )

    for branch, _, protected in parsed_refspecs:
        if protected:
            return PushGateDecision(
                allowed=False,
                push_gate=gate,
                branch=branch,
                reason=f"push to protected ref {branch!r} is refused regardless of push_gate",
                is_protected=True,
            )

    has_owner_approval = bool(owner_approved) or bool((owner_approval_marker or "").strip())
    primary_branch = parsed_refspecs[0][0]
    if gate == "merge":
        for branch, _, _ in parsed_refspecs:
            if not matches_work_branch(branch) and not has_owner_approval:
                return PushGateDecision(
                    allowed=False,
                    push_gate=gate,
                    branch=branch,
                    reason=(
                        f"push_gate is 'merge', but branch {branch!r} does not match "
                        "dispatch/*, chore/*, fix/*, feat/* and lacks an owner-approval marker"
                    ),
                    requires_owner_approval=True,
                )
        if all(matches_work_branch(branch) for branch, _, _ in parsed_refspecs):
            return PushGateDecision(
                allowed=True,
                push_gate=gate,
                branch=primary_branch,
                reason=f"allowed by merge push_gate for work branch {primary_branch!r}",
            )
        return PushGateDecision(
            allowed=True,
            push_gate=gate,
            branch=primary_branch,
            reason=f"allowed with owner-approval marker for branch {primary_branch!r}",
        )

    if has_owner_approval:
        return PushGateDecision(
            allowed=True,
            push_gate=gate,
            branch=primary_branch,
            reason=f"allowed with owner-approval marker under push_gate='push' for {primary_branch!r}",
        )

    return PushGateDecision(
        allowed=False,
        push_gate=gate,
        branch=primary_branch,
        reason=(
            f"push_gate is 'push': role-token push to {primary_branch!r} requires an "
            "owner-approval marker"
        ),
        requires_owner_approval=True,
    )


def _append_repo_telemetry_event(repo_path: str, event: dict) -> bool:
    """Append an event to <repo_path>/.synlynk/telemetry.json when cwd differs."""
    telemetry_dir = os.path.join(repo_path, ".synlynk")
    if not os.path.isdir(telemetry_dir):
        return False
    telemetry_file = os.path.join(telemetry_dir, "telemetry.json")
    try:
        from synlynk.sentinel import _sentinel_file_lock

        with _sentinel_file_lock(telemetry_file):
            data = []
            if os.path.exists(telemetry_file):
                try:
                    with open(telemetry_file, encoding="utf-8") as handle:
                        loaded = json.load(handle)
                        if isinstance(loaded, list):
                            data = loaded
                except (OSError, json.JSONDecodeError):
                    data = []
            data.append(event)
            data = data[-100:]
            with open(telemetry_file, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
        return True
    except Exception:
        return False


def record_role_push_audit(
    role: str,
    branch: str,
    head_sha: str,
    *,
    repo_path: Optional[str] = None,
    push_gate: str = "push",
    remote: str = "origin",
    extra_tokens: Sequence[str] = (),
) -> bool:
    """Emit an audit event for a role-token push without ever logging any token.

    Uses the existing host-auth fallback event log (gh:#1992 ->
    ``.synlynk/telemetry.json`` via ``log_telemetry_event``) when present, and
    falls back to the generic ``events`` table via ``synlynk.events.emit_event``.
    """
    event = {
        "type": "role_token_push",
        "role": redact_tokens(str(role or "unknown"), extra_tokens),
        "branch": redact_tokens(str(branch or "unknown"), extra_tokens),
        "head_sha": redact_tokens(str(head_sha or "unknown"), extra_tokens),
        "push_gate": str(push_gate or "push"),
        "remote": redact_tokens(str(remote or "origin"), extra_tokens),
        "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    if repo_path and os.path.isdir(os.path.join(repo_path, ".synlynk")):
        if os.path.realpath(repo_path) == os.path.realpath(os.getcwd()):
            try:
                from synlynk.sentinel import log_telemetry_event

                log_telemetry_event(event)
                return True
            except Exception:
                pass
        if _append_repo_telemetry_event(repo_path, event):
            return True

    if repo_path is None and os.path.exists(".synlynk"):
        try:
            from synlynk.sentinel import log_telemetry_event

            log_telemetry_event(event)
            return True
        except Exception:
            pass

    try:
        from synlynk.events import emit_event

        emit_event("role_token_push", event, emitted_by="synlynk.push_gate")
        return True
    except Exception:
        return False


def _resolve_current_branch(repo_path: str) -> str:
    result = subprocess.run(
        ["git", "-C", repo_path, "symbolic-ref", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def _resolve_head_sha(repo_path: str) -> str:
    result = subprocess.run(
        ["git", "-C", repo_path, "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and (result.stdout or "").strip():
        return result.stdout.strip()
    return "unknown"


def _resolve_head_sha_from_git_dir(repo_path: str) -> str:
    """Best-effort pure-file HEAD SHA read (avoids extra git subprocesses)."""
    try:
        git_entry = Path(repo_path) / ".git"
        if git_entry.is_file():
            content = git_entry.read_text(encoding="utf-8").strip()
            if content.startswith("gitdir:"):
                git_dir = Path(content[len("gitdir:"):].strip())
                if not git_dir.is_absolute():
                    git_dir = (Path(repo_path) / git_dir).resolve()
            else:
                return "unknown"
        elif git_entry.is_dir():
            git_dir = git_entry
        else:
            return "unknown"
        head_text = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if head_text.startswith("ref:"):
            ref_rel = head_text[len("ref:"):].strip()
            ref_file = git_dir / ref_rel
            if ref_file.is_file():
                return ref_file.read_text(encoding="utf-8").strip()
            return "unknown"
        return head_text or "unknown"
    except OSError:
        return "unknown"


def _resolve_role_token(role: str) -> Optional[str]:
    try:
        from synlynk.dispatch import _resolve_dispatch_gh_token

        return _resolve_dispatch_gh_token(role)
    except Exception:
        return None


def _build_role_push_env(role_token: str, base_env: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    env = dict(base_env if base_env is not None else os.environ)
    for key in (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN",
        "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH",
    ):
        env.pop(key, None)
    env["GH_TOKEN"] = role_token
    env["GITHUB_TOKEN"] = role_token
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        from synlynk.dispatch import _isolated_gh_config_dir

        env["GH_CONFIG_DIR"] = _isolated_gh_config_dir()
    except Exception:
        pass
    return env


def push_with_role_token(
    role: str,
    branch: Optional[str] = None,
    *,
    repo_path: Optional[str] = None,
    remote: str = "origin",
    force: bool = False,
    push_args: Sequence[str] = (),
    owner_approved: bool = False,
    owner_approval_marker: Optional[str] = None,
    token: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
) -> PushResult:
    """Push a branch using a role-scoped token after enforcing push_gate policy."""
    if not role or role not in KNOWN_ROLES:
        raise PushRefusedError(f"role-token push refused: unknown role {role!r}")

    resolved_repo = os.path.abspath(repo_path if repo_path is not None else os.getcwd())
    target_ref = branch if branch is not None else _resolve_current_branch(resolved_repo)
    decision = evaluate_role_push(
        target_ref,
        repo_path=resolved_repo,
        force=force,
        push_args=push_args,
        owner_approved=owner_approved,
        owner_approval_marker=owner_approval_marker,
    )
    if not decision.allowed:
        raise PushRefusedError(redact_tokens(decision.reason, [token] if token else ()))

    role_token = token or _resolve_role_token(role)
    if not role_token:
        raise PushRefusedError(
            f"role-token push refused: no role-scoped GitHub App token for role {role!r}"
        )

    head_sha = _resolve_head_sha(resolved_repo)
    push_env = _build_role_push_env(role_token, base_env=env)
    cmd = ["git", "-C", resolved_repo]
    if shutil.which("gh", path=push_env.get("PATH")):
        cmd.extend(["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"])
    cmd.extend(["push", remote, target_ref, *push_args])

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        env=push_env,
    )
    stdout = redact_tokens(result.stdout or "", [role_token])
    stderr = redact_tokens(result.stderr or "", [role_token])

    audited = False
    if result.returncode == 0:
        audited = record_role_push_audit(
            role=role,
            branch=decision.branch,
            head_sha=head_sha,
            repo_path=resolved_repo,
            push_gate=decision.push_gate,
            remote=remote,
            extra_tokens=[role_token],
        )

    return PushResult(
        returncode=result.returncode,
        stdout=stdout,
        stderr=stderr,
        branch=decision.branch,
        head_sha=head_sha,
        push_gate=decision.push_gate,
        role=role,
        audited=audited,
    )
