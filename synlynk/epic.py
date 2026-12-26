"""synlynk epic open / rollup — epic integration branch support (GA T9).

Lane PRs target `epic/<name>` instead of main; one roll-up PR then takes
`epic/<name>` into main for a single review and merge.
"""

import shlex
import subprocess


def _git(args, cwd=None):
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def cmd_epic_open(name: str) -> int:
    """Create `epic/<name>` from origin/main if it does not already exist."""
    branch = f"epic/{name}"

    exists = _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"])
    if exists.returncode == 0:
        print(f"epic branch '{branch}' already exists")
        return 0

    fetch = _git(["fetch", "origin", "main"])
    if fetch.returncode != 0:
        stderr = (fetch.stderr or "").strip()
        print(f"error: git fetch origin main failed: {stderr}")
        return 1

    create = _git(["branch", branch, "origin/main"])
    if create.returncode != 0:
        stderr = (create.stderr or "").strip()
        print(f"error: failed to create '{branch}' from origin/main: {stderr}")
        return 1

    print(f"created epic branch '{branch}' from origin/main")
    return 0


def cmd_epic_rollup(name: str) -> int:
    """Print (without executing) the `gh pr create` command for the epic roll-up PR."""
    branch = f"epic/{name}"
    title = f"Epic: {name} roll-up"
    body = (
        f"Roll-up PR for epic `{branch}` into `main`.\n\n"
        f"One review and one merge brings every lane PR targeted at "
        f"`{branch}` into `main` together."
    )
    args = [
        "gh", "pr", "create",
        "--base", "main",
        "--head", branch,
        "--title", title,
        "--body", body,
    ]
    print(shlex.join(args))
    return 0
