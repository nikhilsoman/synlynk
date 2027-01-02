"""Gated, head-pinned squash merges for QA."""

import json
import os
import re
import subprocess
import sys
import time

from synlynk import detect_remote_owner_repo
from synlynk.merge_oracle import _run_pr_check
from synlynk.policy_cli import cmd_policy_check_merge


POLL_ATTEMPTS = 12
POLL_INTERVAL = 5
STACK_REFUSAL = "part of a stack and must be merged using the asynchronous merge REST API"


def _qa_gh(args):
    env = os.environ.copy()
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
        env.pop(key, None)
    env["SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH"] = "0"
    return subprocess.run(
        [sys.executable, "-m", "synlynk", "gh", "--role", "qa", "--", *args],
        env=env, capture_output=True, text=True, timeout=15,
    )


def _refuse(message):
    print(message, file=sys.stderr)
    return 1


def cmd_pr_merge(number, head_sha):
    if number < 1 or not re.fullmatch(r"[0-9a-fA-F]{40}", head_sha):
        return _refuse("Expected a positive PR number and a 40-character hexadecimal head SHA.")
    head_sha = head_sha.lower()
    passed, reason = _run_pr_check(number)
    if not passed:
        return _refuse(reason)
    policy_status = cmd_policy_check_merge("qa")
    if policy_status:
        return policy_status
    owner, repo = detect_remote_owner_repo()
    if not owner or not repo:
        return _refuse("Could not determine GitHub owner and repository.")

    slug = f"{owner}/{repo}"
    view = ["pr", "view", str(number), "--repo", slug, "--json", "headRefOid,state"]
    try:
        current = _qa_gh(view)
        if current.returncode:
            return _refuse(current.stderr.strip())
        pr = json.loads(current.stdout)
        if pr.get("headRefOid") != head_sha:
            return _refuse("PR head differs from the supplied head SHA.")
        if pr.get("state") != "OPEN":
            return _refuse("PR must be open to merge.")

        merge = _qa_gh([
            "pr", "merge", str(number), "--squash", "--match-head-commit", head_sha,
            "--repo", slug,
        ])
        if not merge.returncode:
            print(merge.stdout, end="")
            return 0
        if STACK_REFUSAL.casefold() not in merge.stderr.casefold():
            return _refuse(merge.stderr.strip())

        pending = _qa_gh([
            "api", "--include", "--method", "PUT", f"repos/{slug}/pulls/{number}/merge-async",
            "-f", f"sha={head_sha}", "-f", "merge_method=squash",
        ])
        statuses = re.findall(r"^HTTP/\S+ (\d{3})\b", pending.stdout, re.MULTILINE)
        if pending.returncode or statuses[-1:] != ["202"]:
            return _refuse(f"GitHub did not accept the async merge. {pending.stderr.strip()}")

        for _ in range(POLL_ATTEMPTS):
            time.sleep(POLL_INTERVAL)
            observed = _qa_gh(view)
            if observed.returncode:
                continue
            state = json.loads(observed.stdout).get("state")
            if state == "MERGED":
                print(f"PR #{number} merged.")
                return 0
            if state == "CLOSED":
                return _refuse(f"PR #{number} closed before the async merge was confirmed.")
        return _refuse(f"Timed out waiting for PR #{number} to merge. GitHub accepted the request.")
    except subprocess.TimeoutExpired:
        return _refuse(f"GitHub CLI timed out for PR #{number}. Check its state before retrying.")
    except (OSError, ValueError) as exc:
        return _refuse(f"Could not confirm the merge for PR #{number}: {exc}")
