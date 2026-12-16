"""Read GitHub approval evidence and create durable release refs."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable
from datetime import datetime
from subprocess import CompletedProcess
from typing import Any

from synlynk.release_approval import ApprovalResult, Candidate, evaluate_approval, short_digest
from synlynk.release_gate_config import GateConfig

Runner = Callable[[list[str]], CompletedProcess[str]]


APPROVAL_TICKET_LABEL = "release-approval"


class AmbiguousApproval(ValueError):
    """More than one ticket could supply approval."""


class ClaimExists:
    """Sentinel returned when GitHub reports that a claim already exists."""


def _run_api(args: list[str]) -> CompletedProcess[str]:
    # The role CLI refuses missing App credentials when host fallback is disabled.
    env = dict(os.environ, SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH="0")
    return subprocess.run(
        ["synlynk", "gh", "--role", "qa", "--", *args],
        env=env, capture_output=True, text=True, timeout=15,
    )


def _read_json(
    runner: Runner, endpoint: str, *, paginate: bool = False, missing_ok: bool = False
) -> Any:
    flags = ["--paginate", "--slurp"] if paginate else []
    result = runner(["api", *flags, endpoint])
    if result.returncode:
        if missing_ok and re.search(r"^gh: [^\n]* \(HTTP 404\)\s*$", result.stderr, re.M):
            return None
        raise RuntimeError("GitHub API read failed")
    payload = json.loads(result.stdout)
    if payload is None:
        raise ValueError("GitHub returned a null response")
    return payload


def _list_objects(runner: Runner, endpoint: str) -> list[dict]:
    pages = _read_json(runner, endpoint, paginate=True)
    if not isinstance(pages, list) or not pages:
        raise ValueError("GitHub returned invalid pages")
    objects = []
    for page in pages:
        if not isinstance(page, list) or any(not isinstance(item, dict) for item in page):
            raise ValueError("GitHub returned an invalid page")
        objects.extend(page)
    return objects


def find_approval_ticket(runner: Runner, repo: str, version: str) -> dict | None:
    """Find an exact-title issue, preferring the active request."""
    # Server-side label filter keeps this to one small query no matter how
    # many issues the repo holds (gh:#5939). Tickets created before the
    # label existed are intentionally not found; re-request after the fix.
    endpoint = (
        f"repos/{repo}/issues?state=all&labels={APPROVAL_TICKET_LABEL}"
        f"&sort=created&direction=desc&per_page=100"
    )
    issues = _list_objects(runner, endpoint)
    title = f"[RELEASE-APPROVAL] v{version}"
    matching = [issue for issue in issues if issue["title"] == title and "pull_request" not in issue]
    for issue in matching:
        if issue["state"] not in ("open", "closed"):
            raise ValueError("invalid approval ticket state")
    tickets = [issue for issue in matching if issue["state"] == "open"] or matching
    if len(tickets) > 1:
        raise AmbiguousApproval("multiple matching release approval tickets")
    return tickets[0] if tickets else None


def list_comments(runner: Runner, repo: str, issue_number: int) -> list[dict]:
    if type(issue_number) is not int or issue_number <= 0:
        raise ValueError("invalid approval issue number")
    return _list_objects(runner, f"repos/{repo}/issues/{issue_number}/comments?per_page=100")


def _read_ref(runner: Runner, endpoint: str) -> str | None:
    ref = _read_json(runner, endpoint, missing_ok=True)
    if ref is None:
        return None
    sha = ref["object"]["sha"]
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("invalid release ref SHA")
    return sha


def _claim_ref(version: str, digest: str) -> str:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or not re.fullmatch(r"[0-9a-f]{12}", digest):
        raise ValueError("invalid release ref name")
    return f"release-claims/v{version}-{digest}"


def read_claim(runner: Runner, repo: str, version: str, digest: str) -> tuple[dict | None, bool]:
    endpoint = f"repos/{repo}/git/ref/{_claim_ref(version, digest)}"
    sha = _read_ref(runner, endpoint)
    done = _read_ref(runner, f"{endpoint}-done") is not None
    claim = {"sha": sha, "digest": digest} if sha is not None else None
    return claim, done


def _create_ref(runner: Runner, repo: str, ref: str, sha: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid GitHub repository")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("invalid release ref SHA")
    result = runner([
        "api", "--method", "POST", f"repos/{repo}/git/refs",
        "-f", f"ref=refs/{ref}", "-f", f"sha={sha}",
    ])
    if result.returncode:
        if result.stderr.strip() == "gh: Reference already exists (HTTP 422)":
            return False
        raise RuntimeError("GitHub release ref creation failed")
    payload = json.loads(result.stdout)
    if payload["ref"] != f"refs/{ref}" or payload["object"]["sha"] != sha:
        raise ValueError("GitHub returned an unexpected release ref")
    return True


def create_claim(
    runner: Runner, repo: str, candidate: Candidate, approval_comment_id: int, attempt_id: str,
) -> type[ClaimExists] | None:
    """Create the claim once. On collision, the caller must verify a resume."""
    if type(approval_comment_id) is not int or approval_comment_id <= 0:
        raise ValueError("invalid approval comment ID")
    if not isinstance(attempt_id, str) or not attempt_id.strip():
        raise ValueError("invalid release attempt ID")
    # Direct commit refs have no annotation fields for the approval or attempt IDs.
    ref = _claim_ref(candidate.version, short_digest(candidate))
    if not _create_ref(runner, repo, ref, candidate.commit_sha):
        return ClaimExists
    return None


def create_done(runner: Runner, repo: str, candidate: Candidate) -> None:
    """Create the completion ref, accepting a retry only at the same SHA."""
    ref = f"{_claim_ref(candidate.version, short_digest(candidate))}-done"
    if _create_ref(runner, repo, ref, candidate.commit_sha):
        return
    if _read_ref(runner, f"repos/{repo}/git/ref/{ref}") != candidate.commit_sha:
        raise RuntimeError("GitHub release completion ref does not match the candidate")


def _evaluate_from_github(
    runner: Runner, candidate: Candidate, repo: str, config: GateConfig, now: datetime
) -> ApprovalResult:
    ticket = find_approval_ticket(runner, repo, candidate.version)
    if ticket is None:
        return ApprovalResult(False, "no release approval ticket found")
    comments = list_comments(runner, repo, ticket["number"])
    claim, done = read_claim(runner, repo, candidate.version, short_digest(candidate))
    return evaluate_approval(
        candidate, comments, approvers=config.approvers, requester=ticket["user"]["login"],
        ttl_hours=config.ttl_hours, now=now, claim=claim, done=done,
    )


def verify_release_approval(
    candidate: Candidate, *, repo: str, config: GateConfig, now: datetime,
    runner: Runner | None = None,
) -> ApprovalResult:
    """Evaluate live approval evidence and refuse on any lookup failure."""
    mode = None
    try:
        mode = config.mode
        if mode not in ("dry_run", "enforce"):
            return ApprovalResult(False, f"mode={mode}")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise ValueError("invalid GitHub repository")
        result = _evaluate_from_github(
            _run_api if runner is None else runner, candidate, repo, config, now
        )
    except Exception as exc:
        result = ApprovalResult(False, f"verifier error: {type(exc).__name__}")
    if mode == "dry_run":
        return ApprovalResult(False, f"mode=dry_run; {result.reason}")
    return result
