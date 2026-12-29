"""Run `gh` as a role-scoped GitHub App (#1436 Hole B)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence

from synlynk.charter_schema import KNOWN_ROLES
from synlynk.dispatch import (
    _gh_write_allow_host_auth,
    _isolated_gh_config_dir,
    _resolve_dispatch_gh_token,
)
from synlynk.gh_shim import (
    coordination_write_refusal, instruction_receipt_merge_refusal, record_host_auth_gh_call,
)


def get_role_gh_env(role: str) -> dict[str, str]:
    """Return an isolated environment dictionary configured with the role App token."""
    env = os.environ.copy()
    token = _resolve_dispatch_gh_token(role)
    if token:
        env.pop("GH_TOKEN", None)
        env.pop("GITHUB_TOKEN", None)
        env["GH_TOKEN"] = token
        env["GITHUB_TOKEN"] = token
        env["GH_CONFIG_DIR"] = _isolated_gh_config_dir()
    return env


def run_gh_as_role(
    role: str,
    args: list[str],
    capture_output: bool = True,
    text: bool = True,
    timeout: int | None = 15,
    cwd: str | None = None,
) -> subprocess.CompletedProcess:
    """Run a gh CLI command under the specified role's GitHub App token."""
    refusal = coordination_write_refusal(args, os.environ)
    if refusal:
        stderr = refusal + "\n"
        return subprocess.CompletedProcess(["gh", *args], 1, "" if text else b"",
                                           stderr if text else stderr.encode())
    env = get_role_gh_env(role)
    return subprocess.run(
        ["gh"] + list(args),
        capture_output=capture_output,
        text=text,
        timeout=timeout,
        cwd=cwd,
        env=env,
    )


def push_as_role(
    role: str,
    branch: str | None = None,
    *,
    repo_path: str | None = None,
    remote: str = "origin",
    force: bool = False,
    push_args: Sequence[str] = (),
    owner_approved: bool = False,
    owner_approval_marker: str | None = None,
):
    """Push a branch with a role-scoped token after enforcing merge_authority.push_gate."""
    from synlynk.push_gate import push_with_role_token

    return push_with_role_token(
        role,
        branch,
        repo_path=repo_path,
        remote=remote,
        force=force,
        push_args=push_args,
        owner_approved=owner_approved,
        owner_approval_marker=owner_approval_marker,
    )


def cmd_gh(role: str, gh_args: list) -> int:
    """Execute `gh` with the role App token. Fail closed if none is cached."""
    if not role:
        print("  usage: synlynk gh --role <role> -- <gh-args>", file=sys.stderr)
        raise SystemExit(1)
    if role not in KNOWN_ROLES:
        print(
            f"  unknown role {role!r}. Known roles: {', '.join(KNOWN_ROLES)}",
            file=sys.stderr,
        )
        raise SystemExit(1)

    args = list(gh_args or [])
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        print("  usage: synlynk gh --role <role> -- <gh-args>", file=sys.stderr)
        raise SystemExit(1)

    refusal = (instruction_receipt_merge_refusal(args, env=os.environ)
               or coordination_write_refusal(args, os.environ))
    if refusal:
        print(refusal, file=sys.stderr)
        return 1

    env = get_role_gh_env(role)
    if not env.get("GH_TOKEN"):
        if _gh_write_allow_host_auth():
            print(
                f"  ⚠ synlynk gh: no App token for role {role!r}; "
                "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH is set — using host gh keyring.",
                file=sys.stderr,
            )
            record_host_auth_gh_call(args, env=env)
        else:
            print(
                f"  synlynk gh refused: no role-scoped GitHub App token for {role!r}. "
                f"Provision with: synlynk identity init --role {role} "
                "(and ensure the daemon has refreshed the token cache). "
                "Host gh (nikhilsoman) is not used unless SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=1.",
                file=sys.stderr,
            )
            raise SystemExit(1)

    try:
        from synlynk.gh_shim import _managed_pr_command, _real_gh_path

        env["SYNLYNK_GH_ROLE"] = role
        binary = _real_gh_path(env, os.path.expanduser("~/.synlynk/gh-shim"))
        if binary:
            managed = _managed_pr_command(args, env, binary)
            if managed is not None:
                return managed
        result = subprocess.run(["gh"] + args, env=env)
    except FileNotFoundError:
        print("  gh binary not found on PATH", file=sys.stderr)
        raise SystemExit(1)
    return result.returncode
