"""MAINTAINER close-rule guard rails (S5, observe + guard slice of v0.41.3).

The 2026-12-18 false-close rule is the whole reason this module exists: the
backlog burndown loop closed owner tickets because a commit message merely
mentioned their issue number. Nothing here writes to GitHub. A proposed
``verified-fixed`` label and its evidence comment are recorded as *dry-run
findings*, with one audit row per finding, and the closure guard refuses every
close while the dry-run default holds.

Remediation evidence means a merged pull request that changed code or tests
relevant to the ticket. A docs-only pull request that merely references the
issue is not evidence. Real label and comment writes, and auto-close of the
role's own ``[Maintainer Triage]`` tickets, land in a later release behind the
narrow hygiene grant.
"""

from __future__ import annotations

import json
import os
from typing import Callable, Iterable, Optional

VERIFIED_FIXED_LABEL = "verified-fixed"

#: Issue classes the role never proposes against, let alone closes.
EXCLUDED_ISSUE_LABELS: tuple[str, ...] = ("needs-user-review", "decision", "epic")

MAINTAINER_TRIAGE_TITLE_PREFIX = "[maintainer triage]"

_GUARD_AUDIT_FILENAME = "maintainer_guard_audit.jsonl"

_DOCS_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")
_DOCS_DIRS = ("docs/", "project-docs/", "blog/")

REASON_ALREADY_LABELLED = "already_labelled"
REASON_DOCS_ONLY = "docs_only_evidence"
REASON_CLOSE_NOT_GRANTED = "close_not_granted"
REASON_DRY_RUN_DEFAULT = "dry_run_default"
REASON_NOT_OWN_TRIAGE = "not_own_triage_issue"
REASON_NO_MERGED_PR = "no_merged_pr_reference"
REASON_OWN_TRIAGE_OK = "own_triage_with_merged_code_evidence"
REASON_PROPOSED = "verified_fixed_proposed"


# --- changed-path and pull-request classification ----------------------------


def classify_changed_path(path: str) -> str:
    """Return ``"test"``, ``"code"`` or ``"docs"`` for one changed path."""
    normalized = str(path or "").strip().replace("\\", "/").lstrip("./").lower()
    if not normalized:
        return "docs"

    basename = normalized.rsplit("/", 1)[-1]
    if normalized.startswith("tests/") or basename.startswith("test_") or basename.endswith("_test.py"):
        return "test"
    if normalized.endswith(_DOCS_SUFFIXES):
        return "docs"
    if any(normalized.startswith(prefix) or f"/{prefix}" in normalized for prefix in _DOCS_DIRS):
        return "docs"
    return "code"


def _pr_is_merged(pr: dict) -> bool:
    """True when the pull request record reports a completed merge."""
    if pr.get("merged") is True:
        return True
    if pr.get("mergedAt") or pr.get("merged_at"):
        return True
    return str(pr.get("state") or "").strip().upper() == "MERGED"


def _pr_changed_paths(pr: dict) -> list[str]:
    """Normalize either a plain path list or GitHub's ``[{"path": ...}]`` shape."""
    paths: list[str] = []
    for entry in pr.get("files") or []:
        if isinstance(entry, dict):
            candidate = entry.get("path") or entry.get("filename") or ""
        else:
            candidate = entry
        if candidate:
            paths.append(str(candidate))
    return paths


def pr_evidence_kinds(pr: dict) -> set:
    """Set of ``code``/``test``/``docs`` kinds the pull request touched."""
    return {classify_changed_path(path) for path in _pr_changed_paths(pr)}


def pr_qualifies_as_remediation(pr: dict) -> bool:
    """True only for a merged pull request that changed code or tests."""
    if not isinstance(pr, dict) or not _pr_is_merged(pr):
        return False
    return bool(pr_evidence_kinds(pr) & {"code", "test"})


def _qualifying_prs(prs: Optional[Iterable[dict]]) -> list[dict]:
    return [pr for pr in (prs or []) if pr_qualifies_as_remediation(pr)]


def _merged_prs(prs: Optional[Iterable[dict]]) -> list[dict]:
    return [pr for pr in (prs or []) if isinstance(pr, dict) and _pr_is_merged(pr)]


# --- issue classification ------------------------------------------------------


def _issue_labels(issue: dict) -> list[str]:
    labels = []
    for label in issue.get("labels") or []:
        name = label.get("name", "") if isinstance(label, dict) else label
        if name:
            labels.append(str(name).strip().lower())
    return labels


def is_maintainer_triage_issue(issue: dict) -> bool:
    """True when the issue is one the role filed itself as a triage ticket."""
    return str(issue.get("title") or "").strip().lower().startswith(
        MAINTAINER_TRIAGE_TITLE_PREFIX
    )


def issue_exclusion_reason(issue: dict) -> Optional[str]:
    """Reason this issue is off limits, or None when it may be considered.

    Label exclusions come first because they are the owner's explicit signal;
    the title markers catch a decision or epic ticket that was filed without
    its label.
    """
    labels = _issue_labels(issue)
    for excluded in EXCLUDED_ISSUE_LABELS:
        if excluded in labels:
            return f"excluded_label:{excluded}"

    title = str(issue.get("title") or "").strip().lower()
    for kind in ("decision", "epic"):
        if title.startswith(f"[{kind}]") or title.startswith(f"{kind}:"):
            return f"excluded_kind:{kind}"
    return None


# --- dry-run proposal ------------------------------------------------------------


def format_verified_fixed_comment(issue: dict, prs: Iterable[dict]) -> str:
    """Evidence comment body the role *would* post once writes are granted."""
    references = ", ".join(f"#{pr.get('number')}" for pr in prs)
    return (
        f"Proposed `{VERIFIED_FIXED_LABEL}`: merged code or test changes "
        f"referencing this ticket were found in {references}. "
        "Recorded as a dry-run finding; no label or close applied. "
        "The owner or PM decides whether to close."
    )


def evaluate_verified_fixed_proposal(issue: dict, prs: Optional[Iterable[dict]]) -> dict:
    """Decide whether to propose ``verified-fixed`` for one issue, as a finding.

    The returned record is always a dry-run finding: ``dry_run`` is True and
    ``applied`` is False in every branch, including the eligible one.
    """
    number = issue.get("number")
    finding = {
        "issue": number,
        "title": str(issue.get("title") or ""),
        "eligible": False,
        "reason": "",
        "proposed_label": None,
        "proposed_comment": None,
        "evidence_prs": [],
        "own_triage_issue": is_maintainer_triage_issue(issue),
        "dry_run": True,
        "applied": False,
    }

    exclusion = issue_exclusion_reason(issue)
    if exclusion:
        finding["reason"] = exclusion
        return finding

    if VERIFIED_FIXED_LABEL in _issue_labels(issue):
        finding["reason"] = REASON_ALREADY_LABELLED
        return finding

    merged = _merged_prs(prs)
    if not merged:
        finding["reason"] = REASON_NO_MERGED_PR
        return finding

    qualifying = _qualifying_prs(merged)
    if not qualifying:
        finding["reason"] = REASON_DOCS_ONLY
        return finding

    finding["eligible"] = True
    finding["reason"] = REASON_PROPOSED
    finding["evidence_prs"] = [pr.get("number") for pr in qualifying]
    finding["proposed_label"] = VERIFIED_FIXED_LABEL
    finding["proposed_comment"] = format_verified_fixed_comment(issue, qualifying)
    return finding


def collect_verified_fixed_findings(
    issues: Iterable[dict],
    pr_lookup: Optional[Callable[[Optional[int]], list]] = None,
    repo_root: Optional[str] = None,
    cycle_id: str = "",
) -> list[dict]:
    """Evaluate every issue and, when ``repo_root`` is given, audit each finding."""
    lookup = pr_lookup or (lambda _number: [])
    findings: list[dict] = []
    for issue in issues or []:
        try:
            prs = lookup(issue.get("number"))
        except Exception:
            prs = []
        finding = evaluate_verified_fixed_proposal(issue, prs)
        findings.append(finding)
        if repo_root:
            append_guard_audit_entry(repo_root, {**finding, "cycle_id": cycle_id})
    return findings


# --- closure guard (the #6158 false-close rule) -------------------------------------


def closure_guard_verdict(
    issue: dict,
    prs: Optional[Iterable[dict]] = None,
    dry_run: bool = True,
    allow_close: bool = False,
) -> dict:
    """Whether the role may close this issue. Fails closed in every unclear case.

    ``dry_run`` defaults to True and ``allow_close`` to False, so the observe +
    guard slice never closes anything. Even once a grant flips both, the role
    may close only its own triage ticket, never an excluded class, and only on
    merged code or test evidence.
    """
    verdict = {
        "issue": issue.get("number"),
        "may_close": False,
        "reason": "",
        "dry_run": bool(dry_run),
        "allow_close": bool(allow_close),
        "evidence_prs": [pr.get("number") for pr in _qualifying_prs(prs)],
    }

    if dry_run:
        verdict["reason"] = REASON_DRY_RUN_DEFAULT
        return verdict
    if not allow_close:
        verdict["reason"] = REASON_CLOSE_NOT_GRANTED
        return verdict

    exclusion = issue_exclusion_reason(issue)
    if exclusion:
        verdict["reason"] = exclusion
        return verdict

    if not is_maintainer_triage_issue(issue):
        verdict["reason"] = REASON_NOT_OWN_TRIAGE
        return verdict

    merged = _merged_prs(prs)
    if not merged:
        verdict["reason"] = REASON_NO_MERGED_PR
        return verdict
    if not _qualifying_prs(merged):
        verdict["reason"] = REASON_DOCS_ONLY
        return verdict

    verdict["may_close"] = True
    verdict["reason"] = REASON_OWN_TRIAGE_OK
    return verdict


# --- audit log -----------------------------------------------------------------------


def guard_audit_log_path(repo_root: str = ".") -> str:
    """Path of the append-only guard audit log."""
    return os.path.join(repo_root, ".synlynk", _GUARD_AUDIT_FILENAME)


def append_guard_audit_entry(repo_root: str, entry: dict) -> None:
    """Append one JSON object on its own line; never rewrites earlier lines."""
    path = guard_audit_log_path(repo_root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, default=str) + "\n")


def read_guard_audit_log(repo_root: str = ".") -> list[dict]:
    """Read the audit log, skipping any line a cut-off write left unparseable."""
    path = guard_audit_log_path(repo_root)
    if not os.path.exists(path):
        return []
    entries: list[dict] = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return entries


# --- read-only evidence lookup -----------------------------------------------------------


def fetch_merged_prs_for_issue(number: Optional[int], repo_root: str = ".") -> list[dict]:
    """Merged pull requests referencing an issue, with their changed paths.

    Read-only and best effort: any failure degrades to an empty list, which the
    evaluator treats as "no evidence" rather than as grounds to act.
    """
    import subprocess

    if not number:
        return []
    try:
        listing = subprocess.run(
            [
                "gh", "pr", "list", "--state", "merged", "--limit", "20",
                "--search", str(number), "--json", "number,title,mergedAt",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        candidates = json.loads(listing.stdout or "[]")
    except Exception:
        return []

    prs: list[dict] = []
    for candidate in candidates if isinstance(candidates, list) else []:
        pr_number = candidate.get("number")
        if not pr_number:
            continue
        try:
            detail = subprocess.run(
                ["gh", "pr", "view", str(pr_number), "--json", "number,state,mergedAt,files"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=30,
            )
            payload = json.loads(detail.stdout or "{}")
        except Exception:
            continue
        if isinstance(payload, dict) and payload.get("number"):
            prs.append(payload)
    return prs
