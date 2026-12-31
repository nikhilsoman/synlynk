"""Propose and apply explicitly approved local branch pruning.

The sweep reads ``maintainer.branch_prune`` from ``.synlynk/workspace.json``.
Execution requires ``dry_run: false`` and an ``approval`` record containing the
exact previous proposal plus ``"approved": true``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess

from synlynk.autonomy import AutonomyMode
from synlynk.maintainer_hygiene import PROTECTED_BRANCHES

MAX_DELETIONS = 200
CHECK = "local_branch_prune"


def _command(root, *args):
    return subprocess.run(
        args, cwd=root, text=True, capture_output=True, timeout=120,
        env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"},
    )


def _git(root, *args):
    result = _command(root, "git", *args)
    if result.returncode:
        raise ValueError(f"git {args[0]} failed")
    return result.stdout.strip()


def _origin_repository(root):
    origin = _git(root, "remote", "get-url", "origin")
    match = re.fullmatch(
        r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
        r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", origin
    )
    if match is None:
        raise ValueError("origin is not a supported GitHub remote")
    return match[1].lower()


def _live_main(root):
    output = _git(root, "ls-remote", "--exit-code", "origin", "refs/heads/main")
    tip, ref = output.split()
    if ref != "refs/heads/main" or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", tip):
        raise ValueError("invalid live main evidence")
    return tip


def _pull_requests(root, repository):
    result = _command(
        root, "gh", "api", "--paginate", "--slurp",
        f"repos/{repository}/pulls?state=all&per_page=100",
    )
    if result.returncode:
        raise ValueError("GitHub PR inventory unavailable")
    return [pr for page in json.loads(result.stdout) for pr in page]


def prune_approval_matches(approval: dict | None, proposal: dict) -> bool:
    """Check an explicit approval record against the complete sweep proposal.

    The trusted caller supplies the record as the proposal fields plus
    ``"approved": true``. Repository, live main, and the ordered branch list
    (names, tips, and evidence) must match exactly.
    """
    return (
        bool(proposal["branches"])
        and isinstance(approval, dict)
        and approval.get("approved") is True
        and {key: value for key, value in approval.items() if key != "approved"} == proposal
    )


def run_hygiene_act(
    repo_root=".", *, recorder, dry_run=True, approval=None,
    autonomy_mode=AutonomyMode.SUPERVISED,
):
    """Record a proposal and per-branch decisions on the enclosing sweep."""
    events = []

    def audit(item, reason, action="refused"):
        event = {**item, "check": CHECK, "reason": reason, "action": action}
        events.append(event)
        recorder.add_findings([event])

    local = [
        line.split("\t", 1)
        for line in _git(
            repo_root, "for-each-ref", "--sort=refname",
            "--format=%(refname:lstrip=2)%09%(objectname)", "refs/heads",
        ).splitlines()
    ]
    proposal = {"repository": None, "main_tip": None, "branches": []}
    try:
        proposal["repository"] = _origin_repository(repo_root)
        main = proposal["main_tip"] = _live_main(repo_root)
        reachable = set(_git(
            repo_root, "for-each-ref", f"--merged={main}",
            "--format=%(refname:lstrip=2)%09%(objectname)", "refs/heads",
        ).splitlines())
        checked_out = {
            field.removeprefix("branch refs/heads/")
            for field in _git(repo_root, "worktree", "list", "--porcelain", "-z").split("\0")
            if field.startswith("branch refs/heads/")
        }
        merged_by_name, merged_by_tip = {}, {}
        open_names, open_tips = set(), set()
        for pr in _pull_requests(repo_root, proposal["repository"]):
            head = pr["head"]
            same_repo = (head.get("repo") or {}).get("full_name", "").lower() == proposal["repository"]
            if pr["state"] == "open":
                open_tips.add(head["sha"])
                if same_repo:
                    open_names.add(head["ref"])
            elif pr.get("merged_at"):
                merged_by_tip.setdefault(head["sha"], set()).add(pr["number"])
                if same_repo:
                    merged_by_name.setdefault(head["ref"], set()).add(pr["number"])
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError, TypeError, AttributeError):
        for branch, tip in local:
            audit({"branch": branch, "tip": tip, "evidence": {}}, "evidence_unavailable")
        return {"proposal": proposal, "events": events, "deleted": 0}

    candidates = proposal["branches"]
    for branch, tip in local:
        exact = sorted(merged_by_tip.get(tip, ()))
        named = sorted(merged_by_name.get(branch, ()))
        evidence = {
            "main_tip": main, "ancestor": f"{branch}\t{tip}" in reachable,
            "checked_out": branch in checked_out,
            "open_pr": branch in open_names or tip in open_tips,
            "merged_prs_by_head": exact, "merged_prs_by_name": named,
        }
        item = {"branch": branch, "tip": tip, "evidence": evidence}
        if branch in PROTECTED_BRANCHES or branch.startswith("release/"):
            audit(item, "protected")
        elif evidence["checked_out"]:
            audit(item, "checked_out")
        elif evidence["open_pr"]:
            audit(item, "open_pr")
        elif not evidence["ancestor"]:
            # The ancestry gate excludes every tip that would need an archive.
            audit(item, "not_ancestor")
        elif not (exact or named):
            audit(item, "no_merged_pr")
        elif len(candidates) >= MAX_DELETIONS:
            audit(item, "run_limit")
        else:
            candidates.append(item)

    recorder.add_findings([{"check": CHECK, "action": "proposal", **proposal}])
    recorder.add_eligible_work(len(candidates))
    blocked = None
    if dry_run:
        blocked = "dry_run"
    elif autonomy_mode not in (AutonomyMode.SUPERVISED, AutonomyMode.AUTONOMOUS):
        blocked = "autonomy_mode"
    elif not prune_approval_matches(approval, proposal):
        blocked = "approval_required"
    else:
        try:
            if _live_main(repo_root) != main or _origin_repository(repo_root) != proposal["repository"]:
                blocked = "origin_changed"
        except (ValueError, OSError, subprocess.TimeoutExpired):
            blocked = "evidence_unavailable"

    deleted = 0
    for item in candidates:
        if blocked:
            audit(item, blocked)
            continue
        branch, tip = item["branch"], item["tip"]
        try:
            current = _git(repo_root, "rev-parse", "--verify", f"refs/heads/{branch}")
            if current != tip:
                audit(item, "tip_changed")
                continue
            # Recheck the exact tip, independently of the branch-name inventory.
            if _command(repo_root, "git", "merge-base", "--is-ancestor", tip, main).returncode:
                audit(item, "ancestry_unverified")
                continue
            audit(item, "reachable_from_main", action="recorded_before_delete")
            recorder.checkpoint()
            # Native branch deletion also refuses a checked-out branch, even
            # with force, including checkouts created since the inventory.
            result = _command(repo_root, "git", "branch", "-D", "--", branch)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            audit(item, "delete_unverified")
            continue
        if result.returncode:
            audit(item, "git_refused_delete")
        else:
            audit(item, "deleted", action="deleted")
            recorder.add_effects()
            deleted += 1
        recorder.checkpoint()
    return {"proposal": proposal, "events": events, "deleted": deleted}
