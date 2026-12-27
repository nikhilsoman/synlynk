"""Capability-gated plan publication with injectable writers."""
from datetime import date, datetime
from functools import partial
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from synlynk.planning.ledger import append_entry

DEFAULT_GRANTS = {"pm", "architect", "tpm", "wingman"}
PATHS = {"docs_pr", "ledger_branch", "direct"}


def publish(conn, plan, *, role, path="docs_pr", policy=None, writers=None):
    policy = policy or {}
    grants = policy.get("capability_grants", {}).get("plan:publish", DEFAULT_GRANTS)
    if role not in grants:
        raise PermissionError(f"role '{role}' lacks plan:publish")
    if path not in PATHS:
        raise ValueError(f"unknown publish path: {path}")
    if path == "direct":
        mode = policy.get("planning", {}).get("publish_direct_mode", "off")
        if mode not in {"observe", "enforce"}:
            raise PermissionError("direct publishing is disabled")
        if mode == "observe":
            append_entry(conn, plan_id=plan["plan_id"], event="direct_would_have_run",
                         payload={"digest": plan.get("digest")}, actor=role)
            path = "docs_pr"
    writer = (writers or {}).get(path, partial(_write_plan, path))
    return writer(plan, role)


def _git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


def _write_plan(mode, plan, role):
    slug = re.sub(r"[^a-z0-9-]+", "-", plan["plan_id"].lower()).strip("-")
    if not slug:
        raise ValueError("plan ID must contain a letter or digit")
    sealed_date = datetime.fromisoformat(plan["sealed_at"]).date() if plan.get("sealed_at") else date.today()
    target = Path("docs/superpowers/plans") / f"{sealed_date}-{slug}.md"
    branch = {"docs_pr": f"docs/pm/plan-{slug}", "ledger_branch": "planning-ledger", "direct": "main"}[mode]
    root = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel"))
    branches = _git(root, "branch", "--list", branch, "--format=%(refname:short)").splitlines()
    with TemporaryDirectory(prefix="synlynk-plan-") as temp:
        worktree = Path(temp).resolve() / "checkout"
        if branch in branches or mode == "direct":
            _git(root, "worktree", "add", str(worktree), branch)
        else:
            _git(root, "worktree", "add", "-b", branch, str(worktree), "main")
        try:
            destination = worktree / target
            if not destination.resolve().is_relative_to(worktree):
                raise ValueError("plan publication path escapes the worktree")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(plan["body"], encoding="utf-8")
            _git(worktree, "add", "--", str(target))
            if _git(worktree, "diff", "--cached", "--name-only"):
                _git(worktree, "commit", "-m", f"docs(planning): publish {slug}")
            result = {"path": str(target), "branch": branch, "commit": _git(worktree, "rev-parse", "HEAD")}
            if mode == "docs_pr":
                from synlynk.gh_role import get_role_gh_env

                env = get_role_gh_env(role)
                if not env.get("GH_TOKEN") or "GH_CONFIG_DIR" not in env:
                    raise PermissionError(f"no GitHub App credentials for role '{role}'")
                origin = _git(worktree, "remote", "get-url", "origin")
                match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+)", origin)
                if not match:
                    raise ValueError("docs_pr requires a GitHub origin")
                subprocess.run(
                    ["git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
                     "push", f"https://github.com/{match[1]}", f"HEAD:refs/heads/{branch}"],
                    cwd=worktree, env=env, check=True,
                )
                subprocess.run(
                    ["synlynk", "gh", "--role", role, "--", "pr", "create", "--base", "main",
                     "--head", branch, "--title", f"Publish plan {slug}", "--body", str(target)],
                    cwd=worktree, check=True,
                )
            return result
        finally:
            _git(root, "worktree", "remove", "--force", str(worktree))
