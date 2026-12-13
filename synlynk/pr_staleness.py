"""Classify and sweep idle pull requests using the PM App identity."""

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone

from synlynk import flow_control
from synlynk.dispatch import _resolve_dispatch_gh_bot_login
from synlynk.gh_shim import _repo_slug
from synlynk.gh_verify import _gh_logins_match, _parse_iso8601

EXEMPT_LABELS = {"release", "parked", "held", "keep-open", "security"}
EXEMPT_PATHS = {"policy.json", "version", "pyproject.toml"}
NOTICE_MARKER = "<!-- synlynk:stale-notice -->"
_gh_runner = subprocess.run
_git_runner = subprocess.run


def _idle(activity, now):
    return activity is not None and now - activity >= timedelta(
        days=flow_control.setting("stale.days")
    )


def _exempt(pr):
    return (
        bool(EXEMPT_LABELS.intersection(label.lower() for label in pr["labels"]))
        or any(path.startswith(".github/") or path.rsplit("/", 1)[-1].lower() in EXEMPT_PATHS
               for path in pr["files"])
        or pr["approved_on_head"] is not False
        or pr.get("release", False)
    )


def _notice_reset(pr):
    notice = pr.get("stale_notice_at")
    return notice is not None and (
        pr.get("notice_head_changed", False)
        or (pr["last_activity"] is not None and pr["last_activity"] >= notice)
    )


def classify(pr, *, now, main_contains_change, mode):
    """Return the next sweep action for a normalized PR snapshot."""
    if (
        _exempt(pr) or not _idle(pr["last_activity"], now)
        or pr.get("roadmap_placement") is None
        or pr["conflicts"] is None or main_contains_change is None
    ):
        return "skip"
    if bool(main_contains_change):
        action = "close_superseded"
    elif not pr["conflicts"]:
        return "skip"
    elif pr.get("stale_notice_at") is None or _notice_reset(pr):
        action = "notice"
    elif now - pr["stale_notice_at"] >= timedelta(days=flow_control.setting("stale.grace_days")):
        action = "close"
    else:
        return "skip"
    return action if mode == "enforce" else "observe_log"


def _is_notice(event, bot_login):
    return (
        event["kind"] == "comment"
        and _gh_logins_match(event.get("login"), bot_login)
        and NOTICE_MARKER in (event.get("body") or "")
    )


def last_activity(pr_events, bot_login):
    dates = [_parse_iso8601(event["at"]) for event in pr_events
             if event["kind"] in {"commit", "review", "comment"} and not _is_notice(event, bot_login)]
    if None in dates:
        return None
    return max(dates, default=None)


def landing_sha_for_comment(value):
    return value if isinstance(value, str) and value else None


def _gh(*args):
    return _gh_runner(
        ["synlynk", "gh", "--role", "pm", "--", *args],
        capture_output=True, text=True, check=True, timeout=30,
        env={**os.environ, "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH": "0"},
    )


def _post_notice(pr, repo):
    days = flow_control.setting("stale.grace_days")
    _gh("pr", "comment", str(pr["number"]), "--repo", repo, "--body",
        f"{NOTICE_MARKER}\n<!-- synlynk:stale-head:{pr['head']} -->\n"
        f"This PR is stale. If it remains idle, it may be closed after {days} days. "
        "Push an update to resolve conflicts or comment with the next step to restart the activity clock.")


def _ensure_stale_label(repo):
    try:
        _gh("api", "--silent", f"repos/{repo}/labels/stale")
        return
    except subprocess.CalledProcessError as exc:
        if "HTTP 404" not in (exc.stderr or ""):
            raise
    try:
        _gh("label", "create", "stale", "--repo", repo, "--color", "ededed",
            "--description", "Idle pull request under the Synlynk stale notice period")
    except subprocess.CalledProcessError:
        # Another sweep may have created the label since the lookup.
        _gh("api", "--silent", f"repos/{repo}/labels/stale")


def apply(action, pr, landing_sha=None, *, repo=None):
    """Apply a classified action, keeping the PR branch on GitHub."""
    repo = repo or _current_repo_slug()
    number = str(pr["number"])
    reset = _notice_reset(pr) if action in {"notice", "skip"} else False
    if reset and "stale" in pr["labels"]:
        _gh("pr", "edit", number, "--repo", repo, "--remove-label", "stale")
    if action == "notice":
        if "stale" not in pr["labels"]:
            _ensure_stale_label(repo)
        _gh("pr", "edit", number, "--repo", repo, "--add-label", "stale")
        _post_notice(pr, repo)
    elif action == "close_superseded":
        sha = landing_sha_for_comment(landing_sha)
        if sha:
            _gh("pr", "close", number, "--repo", repo, "--comment",
                f"Closing as superseded. This change is already on main in commit {sha}.")
    elif action == "close":
        _gh("pr", "close", number, "--repo", repo, "--comment",
            "Closing because this PR still conflicts with main and had no new activity during the stale notice period.")


def main_contains_change(pr_files_patch, repo, *, main_ref="origin/main", expected_files=None):
    """Prove the whole patch is present and find its landing on main's first-parent history."""
    if not pr_files_patch or not pr_files_patch.startswith("diff --git "):
        return None
    if re.search(r"^(?:Binary files .* differ|GIT binary patch|[+-]Subproject commit )",
                 pr_files_patch, re.MULTILINE):
        return None

    with tempfile.TemporaryDirectory(prefix="synlynk-stale-") as temp_dir:
        env = {**os.environ, "GIT_INDEX_FILE": os.path.join(temp_dir, "index")}

        def git(*args, **kwargs):
            return _git_runner(
                ["git", "-C", os.fspath(repo), "--literal-pathspecs", *args], env=env,
                capture_output=True, text=True, timeout=20, **kwargs,
            )

        def reversed_at(ref):
            git("read-tree", ref, check=True)
            return git("apply", "--cached", "--reverse", "--check",
                       input=pr_files_patch).returncode == 0

        try:
            root = git("rev-parse", "--show-toplevel", check=True).stdout.rstrip("\n")
            repo = root
            stats = git("apply", "--numstat", "-z", check=True, input=pr_files_patch).stdout
            records = iter(stats.rstrip("\0").split("\0")) if stats else iter(())
            paths = []
            file_count = 0
            for record in records:
                path = record.split("\t", 2)[2]
                paths.extend([path] if path else [next(records), next(records)])
                file_count += 1
            if not paths or (expected_files is not None and expected_files != file_count):
                return None
            tip = git("rev-parse", "--verify", f"{main_ref}^{{commit}}", check=True).stdout.strip()
            if not reversed_at(tip):
                return False
            history = git("log", "--first-parent", "--full-history", "-m", "-n", "100",
                          "--format=%H %P", "--no-patch", tip, "--", *paths, check=True)
            # The most recent false-to-true edge must still lead to a patch present at tip.
            for line in history.stdout.splitlines():
                commit, *parents = line.split()
                if not reversed_at(commit):
                    return None
                if not parents or not reversed_at(parents[0]):
                    return commit
        except (OSError, subprocess.SubprocessError, IndexError, StopIteration):
            return None
    return None


def _current_repo_slug():
    return _repo_slug({})


def _ensure_main_commit(sha):
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        return False
    options = dict(capture_output=True, text=True, timeout=30)
    if _git_runner(["git", "cat-file", "-e", f"{sha}^{{commit}}"], **options).returncode == 0:
        return True
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH": "0"}
    return _git_runner(
        ["git", "-c", "credential.helper=",
         "-c", "credential.helper=!synlynk gh --role pm -- auth git-credential",
         "fetch", "--no-tags", "--no-write-fetch-head", "--refmap=", "origin", sha],
        env=env, **options,
    ).returncode == 0


def _api(repo, path, *, paginate=False):
    if paginate:
        path += ("&" if "?" in path else "?") + "per_page=100"
    flags = ("--paginate", "--slurp") if paginate else ()
    result = json.loads(_gh("api", *flags, f"repos/{repo}/{path}").stdout)
    return [row for page in result for row in page] if paginate else result


def _roadmap_placement(repo, pr):
    """Resolve dispatch and closing-issue provenance against the workspace roadmap."""
    refs = json.loads(_gh(
        "pr", "view", str(pr["number"]), "--repo", repo, "--json", "closingIssuesReferences",
    ).stdout)["closingIssuesReferences"]
    issue_prefix = f"https://github.com/{repo.lower()}/issues/"
    numbers = [ref["number"] for ref in refs if ref["url"].lower().startswith(issue_prefix)]
    branch = pr.get("dispatch_branch")
    if not (numbers or branch):
        return False
    try:
        conn = flow_control._get_db()
        if conn is None:
            return None
        with closing(conn):
            issue_ids = [value for number in numbers for value in (str(number), f"#{number}")]
            issue_stories = [f"story-issue-{number}" for number in numbers]
            issue_params = ",".join("?" for _ in issue_ids) or "NULL"
            story_params = ",".join("?" for _ in issue_stories) or "NULL"
            return conn.execute(
                f"""SELECT 1 FROM stories AS s
                    WHERE (s.gh_issue IN ({issue_params}) OR s.story_id IN ({story_params})
                       OR s.story_id IN (SELECT j.story_id FROM daemon_jobs AS j WHERE j.worktree_branch = ?))
                      AND (EXISTS (SELECT 1 FROM goals AS g WHERE g.goal_id = s.goal_id)
                        OR EXISTS (SELECT 1 FROM roadmap_phases AS p WHERE p.story_id = s.story_id)
                        OR EXISTS (SELECT 1 FROM goal_contributions AS c
                                   JOIN goals AS g ON g.goal_id = c.goal_id
                                   WHERE c.story_id = s.story_id))
                    LIMIT 1""",
                (*issue_ids, *issue_stories, branch),
            ).fetchone() is not None
    except (sqlite3.Error, OSError, RuntimeError):
        return None


def _now():
    return datetime.now(timezone.utc)


def _snapshot(repo, number, bot_login):
    path = f"pulls/{number}"
    raw = _api(repo, path)
    if raw["state"] != "open" or raw["base"]["ref"] != "main":
        return None
    head = raw["head"]["sha"]
    head_ref = raw["head"].get("ref", "")
    head_repo = (raw["head"].get("repo") or {}).get("full_name", "")
    labels = [label["name"] for label in raw["labels"]]
    # Load the activity timeline independently of GitHub's updated_at.
    files = _api(repo, f"{path}/files", paginate=True)
    commits = _api(repo, f"{path}/commits", paginate=True)
    reviews = _api(repo, f"{path}/reviews", paginate=True)
    comments = _api(repo, f"issues/{number}/comments", paginate=True)
    inline = _api(repo, f"{path}/comments", paginate=True)
    if len(files) != raw["changed_files"] or len(commits) != raw.get("commits", len(commits)):
        raise ValueError("GitHub returned incomplete PR evidence")
    events = [{"kind": "commit", "at": raw["created_at"]}]
    events.extend({"kind": "commit", "at": row["commit"]["committer"]["date"]} for row in commits)
    events.extend({"kind": "review", "at": row["submitted_at"]} for row in reviews
                  if row["state"] != "PENDING")
    events.extend({"kind": "comment", "at": row["created_at"],
                   "login": (row["user"] or {}).get("login"), "body": row["body"]}
                  for row in comments + inline)
    activity = last_activity(events, bot_login)
    notices = [event for event in events if _is_notice(event, bot_login)]
    notice = max(notices, key=lambda event: event["at"], default=None)
    notice_at = _parse_iso8601(notice["at"]) if notice else None
    if notice and notice_at is None:
        raise ValueError("GitHub returned a notice without a timestamp")
    notice_head_changed = False
    updated_at = _parse_iso8601(raw.get("updated_at"))
    if notice:
        marked_head = re.search(r"<!-- synlynk:stale-head:([a-f0-9]+) -->", notice["body"])
        notice_head_changed = marked_head is not None and marked_head[1] != head
    if activity is not None and (notice is None or notice_head_changed):
        # Before a notice pins the head, updated_at protects pushes of backdated commits.
        activity = max(activity, updated_at) if updated_at is not None else None

    return {
        "number": number, "head": head, "labels": labels,
        "updated_at": updated_at, "merge_commit": raw.get("merge_commit_sha"),
        "files": [row[key] for row in files for key in ("filename", "previous_filename") if key in row],
        "patch_files": len(files),
        "dispatch_branch": head_ref if head_repo.lower() == repo.lower() and head_ref.startswith("dispatch/") else None,
        "last_activity": activity, "stale_notice_at": notice_at, "notice_head_changed": notice_head_changed,
        "conflicts": None if raw["mergeable"] is None else not raw["mergeable"],
        "release": bool(re.match(r"^(?:chore\(release\)|release\b)", raw["title"], re.IGNORECASE))
        or head_ref.startswith("release/"),
        "approved_on_head": any(row["state"] == "APPROVED" and row["commit_id"] == head for row in reviews),
    }


def _main_tip(repo):
    return _api(repo, "branches/main")["commit"]["sha"]


def _evaluate(repo, pr, now):
    roadmap = _roadmap_placement(repo, pr)
    tip = None
    landed = None
    if pr["patch_files"]:
        tip = _main_tip(repo)
        if _ensure_main_commit(tip):
            patch = _gh("pr", "diff", str(pr["number"]), "--repo", repo).stdout
            landed = main_contains_change(patch, ".", main_ref=tip, expected_files=pr["patch_files"])
    action = classify({**pr, "roadmap_placement": roadmap}, now=now, main_contains_change=landed, mode="enforce")
    return action, landed, roadmap, tip


def cmd_pr_stale(*, dry_run=False):
    """Run the maintainer's staleness sweep, honoring the workspace's stale mode."""
    repo = _current_repo_slug()
    if repo == "unknown":
        print("Cannot determine the GitHub repository for the stale PR sweep.", file=sys.stderr)
        return 1
    now = _now()
    enforce = not dry_run and flow_control.mode("stale") == "enforce"
    bot_login = _resolve_dispatch_gh_bot_login("pm") or f"synlynk-{repo.split('/')[-1]}-pm[bot]"
    errors = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError)
    try:
        pulls = _api(repo, "pulls?state=open", paginate=True)
    except errors as exc:
        print(f"Cannot list open PRs for the stale sweep ({type(exc).__name__}).", file=sys.stderr)
        return 1

    failed = False
    for pull in pulls:
        number = pull["number"]
        try:
            pr = _snapshot(repo, number, bot_login)
            if pr is None:
                continue
            action, landed = "skip", None
            if _idle(pr["last_activity"], now) and not _exempt(pr):
                action, landed, roadmap, tip = _evaluate(repo, pr, now)
                if roadmap is False:
                    print(f"PR #{number}: review roadmap placement")
            if enforce and action in {"close", "close_superseded"}:
                # Refresh eligibility after the diff and history checks, immediately before closing.
                if _roadmap_placement(repo, pr) != roadmap:
                    continue
                current = _snapshot(repo, number, bot_login)
                if current != pr or _main_tip(repo) != tip:
                    continue
            if enforce:
                apply(action, pr, landing_sha=landed, repo=repo)
            elif action != "skip":
                logged = flow_control.record_event("stale", "observe_log", {
                    "pr": number, "repo": repo, "head": pr["head"],
                    "would_do": action, "landing_sha": landing_sha_for_comment(landed),
                })
                if not logged:
                    print(f"PR #{number}: could not record the stale decision", file=sys.stderr)
                    failed = True
                if logged and not dry_run and (pr["stale_notice_at"] is None or _notice_reset(pr)):
                    _post_notice(pr, repo)
            if action != "skip":
                print(f"PR #{number}: {action if enforce else f'would {action}'}")
        except errors as exc:
            print(f"PR #{number}: stale sweep unavailable ({type(exc).__name__}).", file=sys.stderr)
            failed = True
    return int(failed)
