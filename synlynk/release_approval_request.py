"""Open approval tickets for release candidates already on main."""

from __future__ import annotations

import json
import os
import re
import subprocess
from tempfile import TemporaryDirectory

from synlynk.policy import check_authority
from synlynk.release_approval import Candidate, changelog_digest, short_digest
from synlynk.release_approval_github import APPROVAL_TICKET_LABEL
from synlynk.release_authority import validate_release_authority
from synlynk.release_publish import _release_git
from synlynk.release_readme import validate_readme_for_release


def _role_gh(root, role: str, *args: str) -> str:
    # The Python role runner inherits ambient credentials if no App token exists.
    env = dict(os.environ, SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH="0")
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                 "GITHUB_ENTERPRISE_TOKEN", "GH_HOST"):
        env.pop(name, None)
    with TemporaryDirectory(prefix="synlynk-release-gh-") as config_dir:
        env["GH_CONFIG_DIR"] = config_dir
        result = subprocess.run(
            ["synlynk", "gh", "--role", role, "--", *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=30,
        )
    if result.returncode:
        detail = (result.stderr or "").strip()
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(f"Role GitHub command {args[0]} failed (exit {result.returncode}){suffix}")
    return result.stdout.strip()


def _ensure_approval_label(root, role: str, repo: str) -> None:
    try:
        _role_gh(root, role, "api", f"repos/{repo}/labels/{APPROVAL_TICKET_LABEL}")
        return
    except RuntimeError:
        pass
    try:
        _role_gh(
            root, role, "api", "--method", "POST", f"repos/{repo}/labels",
            "-f", f"name={APPROVAL_TICKET_LABEL}",
            "-f", "color=0E8A16",
            "-f", "description=Release approval requests",
        )
    except RuntimeError as exc:
        message = str(exc).lower()
        if "422" in message or "already exists" in message or "already_exists" in message:
            return
        raise


def _ci_status(root, role: str, repo: str, sha: str) -> str:
    endpoint = f"repos/{repo}/commits/{sha}"
    status = json.loads(_role_gh(root, role, "api", f"{endpoint}/status"))
    pages = json.loads(_role_gh(
        root, role, "api", "--paginate", "--slurp", f"{endpoint}/check-runs?per_page=100",
    ))
    checks = [check for page in pages for check in page["check_runs"]]
    if status["state"] in ("failure", "error") or any(
        check["status"] == "completed" and check["conclusion"] not in ("success", "neutral", "skipped")
        for check in checks
    ):
        return "failed"
    if any(check["status"] != "completed" for check in checks):
        return "pending"
    if status["state"] == "success" or (checks and status.get("total_count") == 0):
        return "success"
    return "pending" if status.get("total_count") else "no checks reported"


def _constituent_pr_count(root, candidate: Candidate) -> int:
    tags = _release_git(root, "tag", "--merged", candidate.commit_sha, "--sort=-version:refname")
    version = tuple(map(int, candidate.version.split(".")))
    base = next((
        tag for tag in tags.splitlines()
        if re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag)
        and tuple(map(int, tag[1:].split("."))) < version
    ), None)
    revision = f"{base}..{candidate.commit_sha}" if base else candidate.commit_sha
    subjects = _release_git(root, "log", "--first-parent", "--format=%s", revision)
    prs = re.findall(r"\(#([0-9]+)\)$|^Merge pull request #([0-9]+) ", subjects, re.M)
    return len({squash or merge for squash, merge in prs})


def _comment_supersession(root, role, repo, tickets, url, digest, *, retry=False):
    message = f"Superseded by {url} (candidate digest `{digest}`)."
    for ticket in tickets:
        number = str(ticket["number"])
        if retry:
            pages = json.loads(_role_gh(
                root, role, "api", "--paginate", "--slurp",
                f"repos/{repo}/issues/{number}/comments?per_page=100",
            ))
            if any(comment["body"] == message for page in pages for comment in page):
                continue
        _role_gh(root, role, "issue", "comment", number, "--repo", repo, "--body", message)


def request_release_approval(root, version: str, role: str) -> str:
    """Return the URL of the open request for the immutable candidate."""
    authority = check_authority("release_request_approval", role, os.fspath(root))
    if not authority.allowed or authority.requires_approval:
        raise RuntimeError(authority.reason)

    sha = _release_git(root, "rev-parse", "HEAD").strip()
    try:
        _release_git(root, "merge-base", "--is-ancestor", sha, "refs/remotes/origin/main")
    except RuntimeError as exc:
        raise RuntimeError("Release candidate must be reachable from origin/main") from exc
    committed_version = _release_git(root, "show", f"{sha}:VERSION").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or version != committed_version:
        raise ValueError("Requested release version must match VERSION at HEAD")
    from synlynk.release_publish import _assert_no_incomplete_arc_goals

    _assert_no_incomplete_arc_goals(version)
    notes = _release_git(root, "show", f"{sha}:CHANGELOG.md")
    candidate = Candidate(version, sha, changelog_digest(notes, version))
    digest = short_digest(candidate)
    title = f"[RELEASE-APPROVAL] v{version}"
    marker = f"Short digest: `{digest}`"

    remote = _release_git(root, "remote", "get-url", "origin").strip()
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                         r"([\w.-]+/[\w.-]+?)(?:\.git)?", remote, re.ASCII)
    if not match:
        raise ValueError("origin must point to a GitHub repository")
    repo = match[1]
    pages = json.loads(_role_gh(
        root, role, "api", "--paginate", "--slurp",
        f"repos/{repo}/issues?state=open&labels={APPROVAL_TICKET_LABEL}"
        f"&sort=created&direction=desc&per_page=100",
    ))
    tickets = [
        issue for page in pages for issue in page
        if issue["title"] == title and "pull_request" not in issue
    ]
    for ticket in tickets:
        if marker in (ticket["body"] or "").splitlines():
            url = ticket["html_url"]
            older = [issue for issue in tickets if issue["number"] < ticket["number"]]
            _comment_supersession(root, role, repo, older, url, digest, retry=True)
            return url

    docs_findings = validate_readme_for_release(root, version, check_docs=True)
    _, authority_findings = validate_release_authority(root, expected_version=version)
    docs_status = "failed" if docs_findings or authority_findings else "passed"
    ci = _ci_status(root, role, repo, sha)
    pr_count = _constituent_pr_count(root, candidate)
    body = (
        f"Version: `{version}`\nCommit SHA: `{sha}`\n"
        f"Changelog digest: `{candidate.changelog_digest}`\n{marker}\n\n"
        f"README docs-check: {docs_status}\nCI status: {ci}\n"
        f"Constituent PR count: {pr_count}\n\n"
        f"```text\napprove v{version} {digest}\n```\n\n"
        f"```text\nrevoke v{version} {digest}\n```\n"
    )
    _ensure_approval_label(root, role, repo)
    url = _role_gh(
        root, role, "issue", "create", "--repo", repo,
        "--label", APPROVAL_TICKET_LABEL, "--title", title, "--body", body,
    )
    _comment_supersession(root, role, repo, tickets, url, digest)
    return url
