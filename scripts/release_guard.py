#!/usr/bin/env python3
"""CI guard for a pushed release tag (gh:#5618, gh:#5647 §4).

Run on push: tags: v* before PyPI publish. Verifies:
  1. The tag carries a synlynk-release provenance marker matching its commit.
  2. The tag's version is strictly greater than every other non-prerelease tag.
  3. No other tag already points at the same commit (one release per commit).
  4. The tag's version matches the VERSION file's content at that commit.
"""
from __future__ import annotations

import re
import subprocess
import sys


def _parse_semver(tag: str):
    match = re.fullmatch(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _run(args: list) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()


def main() -> int:
    if len(sys.argv) > 1:
        tag_name = sys.argv[1]
    else:
        tag_name = _run(["git", "describe", "--tags", "--exact-match"])

    errors: list[str] = []

    version = _parse_semver(tag_name)
    if version is None:
        print(f"::error::tag {tag_name!r} is not a vX.Y.Z semver tag")
        return 1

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

    if errors:
        for err in errors:
            print(f"::error::{err}")
        return 1

    print(f"release_guard: {tag_name} passed all checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
