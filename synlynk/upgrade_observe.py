"""Rung 1 observe-only workspace upgrade path (story-815028ca).

Observe-only: inspects a workspace with autonomy disabled and reports what a
mutating upgrade *would* change. Performs no filesystem writes, no network
calls, no commits, and creates no ledger/state.db.

Do-no-harm rules (from the approved plan) are exported as DO_NO_HARM_RULES
and echoed in every report. The first mutating step after an observe report
is always ``git sparse-checkout disable`` (full checkout) — observe mode
never runs it.
"""

from __future__ import annotations

import json
import os
import subprocess  # imported so tests can assert no subprocess use; never called here
from pathlib import Path
from typing import Any, Dict, List

DO_NO_HARM_RULES: List[str] = [
    "observe-only: no filesystem writes in this path",
    "no network calls in this path",
    "no commit is created (would_commit=False)",
    "no ledger or state.db is created (create_ledger=False)",
    "no edits outside managed synlynk fences; human prose is never rewritten",
    "autonomy must be disabled (manual) before any mutating upgrade",
    "refuse protected branches (main/master) without changing them",
    "first mutating step after observe is: git sparse-checkout disable",
    "mutating upgrades serialize per workspace and snapshot files for rollback",
]

_PROTECTED_BRANCHES = {"main", "master"}


def _read_autonomy_mode(repo_root: str | Path) -> str:
    """Mirror runtime precedence (synlynk.autonomy.get_autonomy_mode).

    The runtime selects workspace.json whenever it exists and defaults to
    supervised for an invalid/unreadable value; it never falls through to
    config.json in that case.
    """
    repo = Path(repo_root)
    workspace_path = repo / ".synlynk" / "workspace.json"
    config_path = repo / ".synlynk" / "config.json"
    path = workspace_path if workspace_path.exists() else config_path
    if not path.is_file():
        return "supervised"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "supervised"
    if not isinstance(data, dict):
        return "supervised"
    mode = str(data.get("autonomy_mode", "supervised")).lower()
    if mode in ("manual", "supervised", "autonomous"):
        return mode
    return "supervised"


def _git_branch(repo_root: str | Path) -> str | None:
    """Read the current branch from .git/HEAD without shelling out."""
    repo = Path(repo_root)
    git_path = repo / ".git"
    head = None
    try:
        if git_path.is_file():
            # Worktree pointer: "gitdir: <path>"
            text = git_path.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                gitdir = Path(text.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = repo / gitdir
                head = gitdir / "HEAD"
            else:
                return None
        else:
            head = git_path / "HEAD"
        if head is None or not head.is_file():
            return None
        content = head.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if content.startswith("ref:"):
        ref = content.split(":", 1)[1].strip()
        parts = ref.split("/")
        if len(parts) >= 3 and parts[0] == "refs" and parts[1] == "heads":
            return "/".join(parts[2:])
        return None
    # Detached HEAD (raw SHA).
    return None


def _sparse_checkout_state(repo_root: str | Path) -> Dict[str, Any]:
    """Describe sparse-checkout config without running git (read-only)."""
    repo = Path(repo_root)
    git_path = repo / ".git"
    info_file = None
    try:
        if git_path.is_dir():
            info_file = git_path / "info" / "sparse-checkout"
        elif git_path.is_file():
            text = git_path.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                gitdir = Path(text.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = repo / gitdir
                info_file = gitdir / "info" / "sparse-checkout"
    except OSError:
        info_file = None
    patterns: List[str] = []
    if info_file is not None:
        try:
            if info_file.is_file():
                patterns = [
                    line.strip()
                    for line in info_file.read_text(encoding="utf-8").splitlines()
                    if line.strip() and not line.strip().startswith("#")
                ]
        except OSError:
            patterns = []
    return {
        "sparse_file_present": bool(patterns),
        "patterns": patterns,
        "first_mutating_step": "git sparse-checkout disable",
    }


def _plan_fence_changes(repo_root: str | Path) -> Dict[str, List[Dict[str, Any]]]:
    """Plan managed-fence refreshes without writing (offline)."""
    from synlynk.fleet import _FLEET_UPGRADE_FILES, _refresh_fence_text
    from synlynk.instructions import _build_templates
    from synlynk._constants import VERSION

    repo = Path(repo_root)
    templates = _build_templates()
    changes: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for name in _FLEET_UPGRADE_FILES:
        path = repo / name
        if not path.is_file():
            continue
        try:
            original = path.read_text(encoding="utf-8")
        except OSError:
            continue
        _updated, action, skip_reason = _refresh_fence_text(
            original, VERSION, filename=name, templates=templates
        )
        if action == "skip":
            skipped.append({"path": name, "action": "skip", "reason": skip_reason})
            continue
        if action == "unchanged":
            continue
        changes.append({"path": name, "action": action, "to_version": VERSION})
    return {"changes": changes, "skipped": skipped}


def _detect_install_type_offline() -> str:
    try:
        from synlynk.upgrade import _detect_install_type

        return _detect_install_type()
    except Exception:
        return "unknown"


def format_observe_report(report: Dict[str, Any]) -> str:
    lines = [
        "Synlynk observe-only upgrade report (rung 1 — changes nothing)",
        f"repo: {report.get('repo')}",
        f"autonomy_mode: {report.get('autonomy_mode')} "
        f"({'disabled' if report.get('autonomy_disabled') else 'ENABLED — disable to manual before mutating'})",
        f"install_type: {report.get('install_type')}",
        f"branch: {report.get('branch') or 'unknown/detached'}"
        + (f" (REFUSED protected branch)" if report.get("refused") else ""),
        f"fence changes that would apply: {len(report.get('changes', []))}",
    ]
    for item in report.get("changes", []):
        lines.append(f"  ~ {item.get('path')}: {item.get('action')} -> {item.get('to_version')}")
    if report.get("skipped"):
        lines.append(f"skipped: {len(report['skipped'])} file(s) left untouched")
    sparse = report.get("sparse_checkout", {})
    lines.append(f"first mutating step (not run in observe mode): {sparse.get('first_mutating_step')}")
    lines.append("do-no-harm rules:")
    for rule in report.get("do_no_harm_rules", DO_NO_HARM_RULES):
        lines.append(f"  - {rule}")
    lines.append("would_commit=False; create_ledger=False; dry_run=True; applied=False")
    return "\n".join(lines)


def observe_workspace_upgrade(repo_root: str | Path = ".") -> Dict[str, Any]:
    """Observe-only upgrade plan for one workspace. Never writes, never dials out."""
    repo = Path(repo_root)
    autonomy_mode = _read_autonomy_mode(repo)
    branch = _git_branch(repo)
    fence = _plan_fence_changes(repo)
    sparse = _sparse_checkout_state(repo)
    report: Dict[str, Any] = {
        "repo": str(repo),
        "dry_run": True,
        "applied": False,
        "would_commit": False,
        "create_ledger": False,
        "autonomy_mode": autonomy_mode,
        "autonomy_disabled": autonomy_mode == "manual",
        "install_type": os.environ.get("SYNLYNK_OBSERVE_INSTALL_TYPE")
        or _detect_install_type_offline(),
        "branch": branch,
        "refused": branch if branch in _PROTECTED_BRANCHES else None,
        "changes": fence["changes"],
        "skipped": fence["skipped"],
        "sparse_checkout": sparse,
        "do_no_harm_rules": list(DO_NO_HARM_RULES),
    }
    report["report_text"] = format_observe_report(report)
    return report
