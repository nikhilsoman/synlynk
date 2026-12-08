"""synlynk launch: First-Win automated remediation and quick diagnostic dispatcher."""

import json
import os
import subprocess
import sys
import time
import sqlite3
from typing import Optional

_BOLD = "\033[1m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_CYAN = "\033[36m"
_DIM = "\033[2m"
_RESET = "\033[0m"


def _repo_urgency(repo: dict, fallback: dict = None) -> float:
    data = repo.get("scan") or repo
    tests = data.get("tests") or {}
    git = data.get("git") or {}
    if fallback and not tests and not git:
        tests = fallback.get("tests") or {}
        git = fallback.get("git") or {}
    churn = git.get("churn") or []
    return float(tests.get("gap_count", 0) or 0) + sum(
        float(item.get("commits", 0) or 0) for item in churn if isinstance(item, dict)
    )


def prioritize_launch_repos(scan: dict) -> list:
    """Order multi-repo launch candidates by scan urgency, not discovery order."""
    repos = list(scan.get("repos") or [])
    return sorted(repos, key=lambda repo: (-_repo_urgency(repo, scan if repo is repos[0] else None), repo.get("name", "")))


def _scan_metric(scan: dict, metric: str) -> int:
    if metric == "coverage":
        tests = scan.get("tests") or {}
        value = tests.get("ratio", scan.get("test_ratio", 0)) if isinstance(tests, dict) else scan.get("test_ratio", 0)
        return round(float(value or 0) * 100)
    else:
        source = scan.get("source") or []
        value = (sum(float(item.get("typed_pct", 0) or 0) for item in source) / len(source)) if source else scan.get("typed_pct", 0)
        return round(float(value or 0))


def _returning_launch_summary(scan: dict, repo_dir: str = ".", db_path: str = None) -> Optional[dict]:
    """Return the welcome-back data when the canonical ledger has prior jobs."""
    scan_path = os.path.join(repo_dir, ".synlynk", "scan-result.json")
    try:
        with open(scan_path, encoding="utf-8") as handle:
            previous_scan = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(previous_scan, dict):
        return None

    close_conn = False
    try:
        if db_path is None:
            import synlynk
            conn = synlynk.open_state_db(read_only=True)
            close_conn = True
        else:
            conn = sqlite3.connect(db_path)
            close_conn = True
        row = conn.execute(
            "SELECT status, job_id FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 1"
        ).fetchone()
    except (OSError, sqlite3.Error, AttributeError):
        return None
    finally:
        if close_conn and "conn" in locals():
            conn.close()
    if not row:
        return None

    try:
        from synlynk import _select_launch_tasks
        next_template = (_select_launch_tasks(scan) or [None])[0]
    except Exception:
        next_template = None
    return {
        "last_job": {"status": row[0], "job_id": row[1]},
        "coverage": _scan_metric(scan, "coverage"),
        "typed": _scan_metric(scan, "typed"),
        "coverage_delta": _scan_metric(scan, "coverage") - _scan_metric(previous_scan, "coverage"),
        "typed_delta": _scan_metric(scan, "typed") - _scan_metric(previous_scan, "typed"),
        "next_template": next_template,
    }


def find_top_scan_finding(scan: dict = None, repo_dir: str = ".") -> dict:
    """Identify the highest-confidence low-hanging improvement from the scan.

    Returns a finding dict with id, title, description, category, confidence,
    recommended_action, agent, and prompt.
    """
    if scan is None:
        try:
            from synlynk.scan import run_workspace_scan
            scan = run_workspace_scan(roots=[repo_dir], deep=False)
        except Exception:
            scan = {}

    # 1. Missing .gitignore hygiene rules
    gitignore_path = os.path.join(repo_dir, ".gitignore")
    missing_gitignores = []
    needed_ignores = [".synlynk/backups/", "__pycache__/", "*.pyc", ".DS_Store"]
    if os.path.exists(gitignore_path):
        try:
            with open(gitignore_path) as f:
                content = f.read()
                for rule in needed_ignores:
                    if rule not in content and rule.rstrip("/") not in content:
                        missing_gitignores.append(rule)
        except Exception:
            pass
    else:
        missing_gitignores = needed_ignores

    if missing_gitignores:
        return {
            "id": "hygiene-gitignore",
            "title": "Add essential .gitignore hygiene rules",
            "description": f"Ensure temporary files, caches, and backups are ignored ({', '.join(missing_gitignores[:3])}).",
            "category": "hygiene",
            "confidence": 0.95,
            "recommended_action": f"Add {', '.join(missing_gitignores)} to .gitignore",
            "agent": "dev",
            "prompt": (
                "Hygiene First-Win: Add essential missing rules to .gitignore "
                f"({', '.join(missing_gitignores)}). Run tests, create feature branch, and open a GitHub PR."
            ),
        }

    # 2. Test coverage gap
    test_ratio = scan.get("test_ratio", 1.0)
    if test_ratio < 0.5:
        return {
            "id": "coverage-gap",
            "title": "Address test coverage gap",
            "description": f"Current test ratio is {test_ratio:.1%}. Add baseline unit tests for core modules.",
            "category": "testing",
            "confidence": 0.90,
            "recommended_action": "Add baseline test coverage for public functions",
            "agent": "qa",
            "prompt": (
                "Test Coverage First-Win: Add unit tests to improve coverage. "
                "Verify tests pass, commit on feature branch, and open a GitHub PR."
            ),
        }

    # 3. Missing README or sparse documentation
    readme_words = scan.get("readme_word_count", 0)
    if readme_words < 50:
        return {
            "id": "docs-readme",
            "title": "Enhance repository documentation",
            "description": "README is sparse or missing quick-start instructions.",
            "category": "documentation",
            "confidence": 0.85,
            "recommended_action": "Add quick-start and architecture overview to README.md",
            "agent": "dev",
            "prompt": (
                "Documentation First-Win: Add quickstart and overview to README.md. "
                "Commit on feature branch and open a GitHub PR."
            ),
        }

    # 4. Fallback general hygiene
    return {
        "id": "repo-hygiene",
        "title": "Optimize repository hygiene and baseline tests",
        "description": "Ensure repository standards, clean configs, and baseline safety checks.",
        "category": "hygiene",
        "confidence": 0.80,
        "recommended_action": "Run repository linting and cleanliness pass",
        "agent": "dev",
        "prompt": "Hygiene First-Win: Verify repository cleanliness and standards, commit on feature branch, and open a GitHub PR.",
    }


def dispatch_first_win_remediation(
    finding: dict = None,
    scan: dict = None,
    agent: str = None,
    repo_dir: str = ".",
    dry_run: bool = False,
) -> dict:
    """Dispatches automated fix in an isolated worktree to remediate top finding and open a GitHub PR in <2 minutes."""
    if finding is None:
        finding = find_top_scan_finding(scan, repo_dir=repo_dir)

    target_agent = agent or finding.get("agent", "dev")
    prompt = finding.get("prompt") or f"Auto-remediate finding: {finding.get('title')}. Ensure tests pass and open a PR."

    if dry_run:
        return {
            "status": "dry_run",
            "finding": finding,
            "agent": target_agent,
            "prompt": prompt,
        }

    from synlynk.dispatch import dispatch_agent
    try:
        job = dispatch_agent(
            agent=target_agent,
            task=prompt,
            story_id="story-ftue-firstwin",
            requires_gh_write=True,
            force_agent=True,
        )
        job_id = job.get("job_id", "unknown") if isinstance(job, dict) else "dispatched"
        print(f"\n  {_GREEN}▶{_RESET} [{job_id}] Automated fix dispatched to open a GitHub PR in <2 minutes.")
        return {
            "status": "dispatched",
            "finding": finding,
            "job": job,
            "job_id": job_id,
            "agent": target_agent,
        }
    except Exception as exc:
        return {
            "status": "simulated" if os.environ.get("SYNLYNK_TEST_MODE") else "error",
            "finding": finding,
            "error": str(exc),
            "agent": target_agent,
        }


def prompt_first_win_remediation(
    scan: dict = None,
    auto_confirm: bool = False,
    agent: str = None,
    repo_dir: str = ".",
    dry_run: bool = False,
) -> dict:
    """Prompt user to auto-remediate top scan finding and dispatch fix to open a PR."""
    finding = find_top_scan_finding(scan, repo_dir=repo_dir)
    print(f"\n  {_CYAN}⚡ First-Win Opportunity Discovered:{_RESET} {_BOLD}{finding['title']}{_RESET}")
    print(f"     {_DIM}{finding['description']}{_RESET}")
    print(f"     {_GREEN}Recommended Fix:{_RESET} {finding['recommended_action']}")

    if auto_confirm:
        confirmed = True
    else:
        try:
            val = input("\n  Auto-remediate and dispatch automated fix to GitHub PR in <2m? [Y/n]: ").strip().lower()
            confirmed = val in ("", "y", "yes")
        except (EOFError, KeyboardInterrupt):
            confirmed = False

    if not confirmed:
        print(f"  {_DIM}First-win auto-remediation skipped.{_RESET}")
        return {"status": "skipped", "finding": finding}

    print(f"\n  {_GREEN}▶{_RESET} Dispatching automated fix to open a GitHub PR...")
    return dispatch_first_win_remediation(
        finding=finding,
        scan=scan,
        agent=agent,
        repo_dir=repo_dir,
        dry_run=dry_run,
    )
