#!/usr/bin/env python3
"""CI guard for a pushed release tag (gh:#5618, gh:#5647 §4).

Run on push: tags: v* before PyPI publish. Verifies:
  1. The tag carries a synlynk-release provenance marker matching its commit.
  2. The tag's version is strictly greater than every other non-prerelease tag.
  3. No other tag already points at the same commit (one release per commit).
  4. The tag's version matches the VERSION file's content at that commit.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone


def _parse_semver(tag: str):
    match = re.fullmatch(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _run(args: list) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()


def _check_extension_version(tag_name: str, errors: list[str]) -> None:
    path = "clients/vscode/package.json"
    try:
        package = json.loads(_run(["git", "show", f"{tag_name}:{path}"]))
        extension_version = package["version"]
    except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError, TypeError):
        errors.append(f"cannot read version from {path} at tag {tag_name}")
        return
    expected = tag_name.removeprefix("v")
    if extension_version != expected:
        errors.append(f"{path} version {extension_version!r} does not match tag version {expected!r}")


def _workflow_api(args: list[str]) -> subprocess.CompletedProcess[str]:
    token = os.environ["GITHUB_TOKEN"]
    if not token.strip():
        raise ValueError("workflow token is empty")
    return subprocess.run(
        ["gh", *args],
        env={"PATH": os.environ["PATH"], "GH_HOST": "github.com", "GH_TOKEN": token},
        capture_output=True, text=True, timeout=15,
    )


def _approval_gate(flag: str, tag_name: str) -> int:
    from synlynk.release_approval import Candidate, changelog_digest, short_digest
    from synlynk.release_approval_github import create_done, read_claim, verify_release_approval
    from synlynk.release_gate_config import load_gate_config

    ref = f"refs/tags/{tag_name}"
    if not tag_name.startswith("v") or _parse_semver(tag_name) is None or os.environ["GITHUB_REF"] != ref:
        raise ValueError("expected a version tag event")
    if flag == "--require-approval":
        # Checkout may create a lightweight local ref even for an annotated remote tag.
        _run(["git", "fetch", "--no-tags", "--force", "origin", f"{ref}:{ref}"])
    sha = _run(["git", "rev-parse", f"{ref}^{{commit}}"])
    if sha != _run(["git", "rev-parse", "HEAD"]):
        raise ValueError("tag commit does not match the checkout")
    # Only commits already on main may supply release policy.
    _run(["git", "merge-base", "--is-ancestor", sha, "refs/remotes/origin/main"])
    policy = json.loads(_run(["git", "show", f"{sha}:.synlynk/policy.json"]))
    config = load_gate_config(policy.get("overrides", {}))
    if config.mode != "enforce":
        print(f"::error::release approval requires enforce mode (mode={config.mode})")
        return 1

    if flag == "--require-approval":
        if _run(["git", "cat-file", "-t", ref]) != "tag":
            print("::error::release approval requires an annotated tag")
            return 1
        if _check_tag(tag_name):
            return 1
    version = tag_name[1:]
    notes = subprocess.check_output(["git", "show", f"{sha}:CHANGELOG.md"], text=True)
    candidate = Candidate(version, sha, changelog_digest(notes, version))
    repo = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid GitHub repository")

    if flag == "--mark-complete":
        claim, _ = read_claim(_workflow_api, repo, version, short_digest(candidate))
        if claim is None or claim["sha"] != sha:
            print("::error::release completion requires a matching claim")
            return 1
        create_done(_workflow_api, repo, candidate)
        print(f"release_guard: {tag_name} marked complete")
        return 0

    result = verify_release_approval(
        candidate, repo=repo, config=config, now=datetime.now(timezone.utc), runner=_workflow_api,
    )
    if not result.approved or result.state != "resume":
        reason = result.reason if not result.approved else "release claim is missing"
        print(f"::error::release approval refused: {reason}")
        return 1
    print(f"release_guard: {tag_name} approved by comment {result.comment_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in ("--require-approval", "--mark-complete"):
        try:
            flag, tag_name = args
            return _approval_gate(flag, tag_name)
        except Exception as exc:
            print(f"::error::release approval gate failed ({type(exc).__name__})")
            return 1
    if args:
        tag_name = args[0]
    else:
        tag_name = _run(["git", "describe", "--tags", "--exact-match"])
    return _check_tag(tag_name)


def _check_tag(tag_name: str) -> int:
    errors: list[str] = []

    version = _parse_semver(tag_name)
    if version is None:
        print(f"::error::tag {tag_name!r} is not a vX.Y.Z semver tag")
        return 1

    ref = f"refs/tags/{tag_name}"
    subprocess.run(["git", "fetch", "--force", "origin", f"{ref}:{ref}"], capture_output=True, text=True)
    tag_sha = _run(["git", "rev-parse", f"{tag_name}^{{commit}}"])

    annotation = _run(["git", "tag", "-l", "--format=%(contents)", tag_name])
    marker_match = re.search(r"synlynk-release:\s*([0-9a-f]{7,40})", annotation)
    if not marker_match:
        errors.append(f"tag {tag_name} has no synlynk-release provenance marker in its annotation")
    else:
        marker_sha = marker_match.group(1)
        shortest = min(len(marker_sha), len(tag_sha))
        if marker_sha[:shortest] != tag_sha[:shortest]:
            errors.append(
                f"tag {tag_name}'s provenance marker ({marker_sha}) does not match its commit ({tag_sha})"
            )

    all_tags = [t for t in _run(["git", "tag", "-l", "v*"]).splitlines() if t]
    other_versions = [v for t in all_tags if t != tag_name and (v := _parse_semver(t)) is not None]
    if other_versions and version <= max(other_versions):
        highest = ".".join(str(part) for part in max(other_versions))
        errors.append(f"tag {tag_name} ({'.'.join(str(p) for p in version)}) is not greater than the highest existing tag ({highest})")

    for other_tag in all_tags:
        if other_tag == tag_name:
            continue
        other_sha = _run(["git", "rev-parse", f"{other_tag}^{{commit}}"])
        if other_sha == tag_sha:
            errors.append(f"tag {tag_name} points at the same commit as existing tag {other_tag} ({tag_sha})")

    version_file_contents = _run(["git", "show", f"{tag_name}:VERSION"]).strip().lstrip("v")
    if version_file_contents != tag_name.lstrip("v"):
        errors.append(
            f"tag {tag_name} does not match VERSION file content at that commit ({version_file_contents!r})"
        )

    _check_extension_version(tag_name, errors)

    if errors:
        for err in errors:
            print(f"::error::{err}")
        return 1

    print(f"release_guard: {tag_name} passed all checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
