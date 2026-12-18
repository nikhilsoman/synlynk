"""Pure release-approval evaluation (gh:#5895)."""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

TTL_HARD_CAP_HOURS = 168
_VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
_PHRASE = re.compile(rf"(approve|revoke) v({_VERSION}) ([0-9a-f]{{12}})")


@dataclass(frozen=True)
class Candidate:
    version: str
    commit_sha: str
    changelog_digest: str


def build_candidate(root: str) -> Candidate:
    """Read the release manifest from one immutable commit."""
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=root, text=True, timeout=15)

    sha = git("rev-parse", "--verify", "HEAD").strip()
    version = git("show", f"{sha}:VERSION").strip()
    return Candidate(version, sha, changelog_digest(git("show", f"{sha}:CHANGELOG.md"), version))


@dataclass(frozen=True)
class ApprovalResult:
    approved: bool
    reason: str
    comment_id: int | None = None
    state: str = ""  # "unclaimed" or "resume" when approved


def _refuse(reason: str) -> ApprovalResult:
    return ApprovalResult(False, reason)


def changelog_digest(changelog: str, version: str) -> str:
    headings = list(re.finditer(rf"^## \[v{re.escape(version)}\][^\n]*$", changelog, re.M))
    if len(headings) != 1:
        raise ValueError(f"CHANGELOG must have exactly one section for v{version}")
    start = headings[0]
    next_heading = re.compile(r"^## \[", re.M).search(changelog, start.end())
    end = next_heading.start() if next_heading else len(changelog)
    return hashlib.sha256(changelog[start.start():end].strip().encode()).hexdigest()


def manifest_digest(c: Candidate) -> str:
    return hashlib.sha256(f"{c.version}\n{c.commit_sha}\n{c.changelog_digest}".encode()).hexdigest()


def short_digest(c: Candidate) -> str:
    return manifest_digest(c)[:12]


def _parse_ts(value: str) -> datetime:
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.utcoffset() is None:
        raise ValueError("approval timestamp must include a time zone")
    return timestamp


def evaluate_approval(
    candidate: Candidate,
    comments: list[Any],
    *,
    approvers: list[str],
    requester: str,
    ttl_hours: int,
    now: datetime,
    claim: dict[str, Any] | None,
    done: bool,
) -> ApprovalResult:
    try:
        return _evaluate(candidate, comments, approvers, requester, ttl_hours, now, claim, done)
    except Exception as exc:
        return _refuse(f"verifier error: {type(exc).__name__}")


def _evaluate(
    candidate: Candidate,
    comments: list[Any],
    approvers: list[str],
    requester: str,
    ttl_hours: int,
    now: datetime,
    claim: dict[str, Any] | None,
    done: bool,
) -> ApprovalResult:
    if (
        not isinstance(comments, list)
        or not isinstance(approvers, list)
        or any(not isinstance(login, str) or not login for login in approvers)
        or not isinstance(requester, str)
        or not requester
        or type(ttl_hours) is not int
        or ttl_hours <= 0
        or type(done) is not bool
        or (claim is not None and not isinstance(claim, dict))
    ):
        return _refuse("invalid approval inputs")
    if (
        not re.fullmatch(_VERSION, candidate.version)
        or not re.fullmatch(r"[0-9a-f]{40}", candidate.commit_sha)
        or not re.fullmatch(r"[0-9a-f]{64}", candidate.changelog_digest)
    ):
        return _refuse("invalid candidate manifest")

    digest = short_digest(candidate)
    events: list[tuple[datetime, str, int]] = []
    for comment in comments:
        if not isinstance(comment, dict):
            continue
        body = comment.get("body")
        match = _PHRASE.fullmatch(body.strip()) if isinstance(body, str) else None
        if not match or match.group(2, 3) != (candidate.version, digest):
            continue
        user = comment["user"]
        if user["type"] != "User":
            continue
        if user["login"] not in approvers:
            continue
        kind = match.group(1)
        if kind == "approve":
            if user["login"] == requester:
                continue
            if comment["updated_at"] != comment["created_at"]:
                continue
        created_at = _parse_ts(comment["created_at"])
        if created_at > now:
            return _refuse("approval event is in the future")
        comment_id = comment["id"]
        if type(comment_id) is not int or comment_id <= 0:
            return _refuse("invalid approval comment ID")
        events.append((created_at, kind, comment_id))

    if not events:
        return _refuse("no valid approval for this exact candidate")
    events.sort(key=lambda event: event[0])
    created_at, kind, comment_id = events[-1]
    if len(events) > 1 and created_at == events[-2][0]:
        return _refuse("ambiguous latest approval event")
    if kind == "revoke":
        return _refuse("approval revoked")
    ttl = min(ttl_hours, TTL_HARD_CAP_HOURS)
    if now - created_at > timedelta(hours=ttl):
        return _refuse("approval expired")
    if done:
        return _refuse("candidate already published (done ref present)")
    if claim is not None:
        if claim.get("sha") != candidate.commit_sha or claim.get("digest") != digest:
            return _refuse("conflicting claim for a different candidate")
        return ApprovalResult(True, "resume interrupted publication", comment_id, "resume")
    return ApprovalResult(True, "approved", comment_id, "unclaimed")
