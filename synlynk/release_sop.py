"""Autonomous Post-Release SOP Engine.

Executes closed-loop post-release operations upon milestone completion:
1. Verifies milestone constituent stories readiness.
2. Executes Marketing Release Ceremony (README, docs HTML/PDF bundles, website).
3. Automatically cuts annotated git tag v<version> and pushes to remote.
4. Publishes named GitHub Release via QA role identity.
5. Marks approval tickets and roadmap arcs as shipped in state.db.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class ReleasePublicationBlocked(RuntimeError):
    """Raised when release publication is held closed pending gh:#5706."""


def assert_release_publication_enabled() -> None:
    """Fail closed while release publication is disabled pending an authorized release coordinator."""
    raise ReleasePublicationBlocked(
        "Release publication is disabled pending an authorized release coordinator (gh:#5706)."
    )


def get_current_repo_version(repo_root: str = ".") -> Optional[str]:
    """Read the version string from the VERSION file in the repo root."""
    vfile = os.path.join(repo_root, "VERSION")
    if os.path.isfile(vfile):
        try:
            with open(vfile, "r", encoding="utf-8") as f:
                return f.read().strip()
        except Exception as exc:
            logger.warning("Failed to read VERSION file: %s", exc)
    return None


def extract_release_notes(version: str, repo_root: str = ".") -> str:
    """Extract release notes from CHANGELOG.md for the given version, or construct from git."""
    clean_ver = version.lstrip("v")
    changelog_path = os.path.join(repo_root, "CHANGELOG.md")
    if os.path.isfile(changelog_path):
        try:
            with open(changelog_path, "r", encoding="utf-8") as f:
                content = f.read()
            # Extract section for ## [vX.Y.Z] or ## [X.Y.Z]
            patterns = [f"## [v{clean_ver}]", f"## [{clean_ver}]"]
            start_idx = -1
            for pat in patterns:
                start_idx = content.find(pat)
                if start_idx != -1:
                    break
            if start_idx != -1:
                end_idx = content.find("\n## [", start_idx + len(pat))
                section = content[start_idx:end_idx] if end_idx != -1 else content[start_idx:]
                return section.strip()
        except Exception as exc:
            logger.warning("Failed to parse CHANGELOG.md: %s", exc)

    # Fallback to recent git commit messages
    try:
        cmd = ["git", "log", "-n", "10", "--oneline"]
        out = subprocess.check_output(cmd, cwd=repo_root).decode("utf-8")
        return f"## [v{clean_ver}]\n\n### Changes\n" + out
    except Exception:
        return f"## [v{clean_ver}]\n\nAutonomous release v{clean_ver}."


def validate_local_release_tag(version: str, repo_root: str = ".") -> bool:
    """Return whether a matching tag exists, refusing unsafe local tags."""
    tag_ref = f"refs/tags/v{version.lstrip('v')}"
    exists = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", tag_ref],
        cwd=repo_root, capture_output=True, text=True,
    )
    if exists.returncode == 1:
        return False
    if exists.returncode:
        raise RuntimeError(f"Cannot inspect {tag_ref}: {exists.stderr.strip()}")

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True,
    )
    tag = subprocess.run(
        ["git", "for-each-ref", "--format=%(objecttype)%0a%(*objectname)%0a%(contents)", tag_ref],
        cwd=repo_root, capture_output=True, text=True,
    )
    sha = head.stdout.strip()
    fields = tag.stdout.splitlines()
    markers = [line for line in fields[2:] if line.startswith("synlynk-release:")]
    if (head.returncode or tag.returncode or not sha or fields[:2] != ["tag", sha]
            or markers != [f"synlynk-release: {sha}"]):
        raise RuntimeError(f"Refusing {tag_ref}: expected an annotated tag at HEAD with matching release provenance")
    return True


def create_and_push_git_tag(
    version: str,
    repo_root: str = ".",
    dry_run: bool = False,
    push: bool = True,
) -> tuple[bool, str]:
    """Create annotated git tag v<version> and optionally push to remote.

    Refuses to create a tag at a commit that already carries a different
    v*-tag (gh:#5618 — one release per commit) and embeds a synlynk-release
    provenance marker (the tagged commit's sha) in the tag annotation so
    CI can re-verify it without trusting the local working tree.
    """
    tag_name = f"v{version.lstrip('v')}"
    if dry_run:
        return True, f"[DRY-RUN] Would create and push tag {tag_name}"
    assert_release_publication_enabled()

    try:
        points_at_head = subprocess.run(
            ["git", "tag", "--points-at", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        if points_at_head.returncode:
            return False, f"Cannot inspect tags at HEAD: {points_at_head.stderr.strip()}"
        existing_tags_at_head = [
            t for t in points_at_head.stdout.split() if t.startswith("v") and t != tag_name
        ]
        if existing_tags_at_head:
            return False, (
                f"refusing to tag {tag_name}: HEAD already carries "
                f"{existing_tags_at_head} (gh:#5618 — one release per commit)"
            )

        if not validate_local_release_tag(version, repo_root):
            head_sha_res = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo_root,
                capture_output=True,
                text=True,
            )
            head_sha = head_sha_res.stdout.strip()
            if head_sha_res.returncode or not head_sha:
                return False, f"Cannot resolve HEAD: {head_sha_res.stderr.strip()}"
            # Tag does not exist; create it
            create_res = subprocess.run(
                [
                    "git", "tag", "-a", tag_name, "-m",
                    f"Release {tag_name}\n\nsynlynk-release: {head_sha}",
                    head_sha,
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
            )
            if create_res.returncode != 0:
                return False, f"git tag failed: {create_res.stderr.strip()}"
            logger.info("Created local git tag %s", tag_name)

        if push:
            push_res = subprocess.run(
                ["git", "push", "--no-follow-tags", "origin", f"refs/tags/{tag_name}:refs/tags/{tag_name}"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if push_res.returncode != 0:
                return False, f"git push origin {tag_name} failed: {push_res.stderr.strip()}"
            logger.info("Pushed git tag %s to origin", tag_name)

        return True, f"Git tag {tag_name} created and pushed successfully."
    except Exception as exc:
        return False, f"Git tagging exception: {exc}"


def publish_github_release(
    version: str,
    notes: str,
    repo_root: str = ".",
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Publish a GitHub release using the QA role identity."""
    tag_name = f"v{version.lstrip('v')}"
    if dry_run:
        return True, f"[DRY-RUN] Would publish GitHub release {tag_name}"
    assert_release_publication_enabled()
    create_args = ["release", "create", tag_name, "--verify-tag", "--title", tag_name, "--notes", notes]

    # Try publishing via synlynk gh_role
    try:
        from synlynk.gh_role import run_gh_as_role

        res = run_gh_as_role(
            "qa",
            create_args,
            cwd=repo_root,
            timeout=30,
        )
        if res.returncode == 0:
            rel_url = res.stdout.strip()
            reconcile_latest_release(repo_root=repo_root)
            return True, rel_url or f"https://github.com/nikhilsoman/synlynk/releases/tag/{tag_name}"
        else:
            err = res.stderr.strip() if hasattr(res, "stderr") else ""
            logger.warning("run_gh_as_role release create failed: %s", err)
    except Exception as exc:
        logger.warning("Exception during run_gh_as_role release create: %s", exc)

    # Fallback to direct gh CLI
    try:
        res = subprocess.run(
            ["gh", *create_args],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode == 0:
            reconcile_latest_release(repo_root=repo_root)
            return True, res.stdout.strip() or f"https://github.com/nikhilsoman/synlynk/releases/tag/{tag_name}"
        error = f"gh release create failed: {res.stderr.strip()}"
    except Exception as exc:
        error = f"GitHub release creation exception: {exc}"

    # A timed-out request may have created the release. Accept a published
    # release for the verified tag so a retry can finish roadmap closeout.
    try:
        existing = subprocess.run(
            ["gh", "release", "view", tag_name, "--json", "tagName,isDraft,url"],
            cwd=repo_root, capture_output=True, text=True, timeout=30,
        )
        if existing.returncode == 0:
            release = json.loads(existing.stdout)
            if release["tagName"] == tag_name and release["isDraft"] is False and release["url"]:
                reconcile_latest_release(repo_root=repo_root)
                return True, release["url"]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        logger.warning("Could not verify existing GitHub release %s", tag_name)
    return False, error


def reconcile_latest_release(repo_root: str = ".") -> tuple[bool, str]:
    """Ensure GitHub's 'latest' release is the highest non-prerelease semver tag.

    GitHub's /releases/latest returns the most-recently-published release,
    not the highest-semver one — a stale or out-of-order publish can hijack
    "latest" (gh:#5618). Call this after every publish to self-heal.
    """
    import json as _json

    from synlynk.upgrade import _ver_tuple

    try:
        res = subprocess.run(
            [
                "gh", "api", "--paginate", "--slurp",
                "repos/{owner}/{repo}/releases?per_page=100",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            return False, f"gh api release list failed: {res.stderr.strip()}"
        pages = _json.loads(res.stdout)
        if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
            return False, "unexpected release list response shape"
        releases = [release for page in pages for release in page]
        eligible = [r for r in releases if not r.get("draft") and not r.get("prerelease") and r.get("tag_name")]
        if not eligible:
            return True, "no eligible releases to reconcile"
        max_release = max(eligible, key=lambda r: _ver_tuple(r["tag_name"].lstrip("v")))
        tag = max_release["tag_name"]
    except Exception as exc:
        return False, f"reconcile_latest_release exception: {exc}"
    try:
        view_res = subprocess.run(
            ["gh", "api", "repos/{owner}/{repo}/releases/latest"],
            cwd=repo_root, capture_output=True, text=True, timeout=30,
        )
        if view_res.returncode != 0 and "HTTP 404" not in view_res.stderr:
            return False, f"gh latest release lookup failed: {view_res.stderr.strip()}"
        if view_res.returncode == 0 and _json.loads(view_res.stdout).get("tag_name") == tag:
            return True, f"{tag} is already latest"
    except Exception as exc:
        return False, f"reconcile_latest_release exception: {exc}"

    edit_res = subprocess.run(
        ["gh", "release", "edit", tag, "--latest"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if edit_res.returncode != 0:
        return False, f"gh release edit --latest failed: {edit_res.stderr.strip()}"
    return True, f"promoted {tag} to latest"


def mark_milestone_shipped_in_db(
    version: str,
    conn=None,
) -> int:
    """Mark approval_tickets and roadmap arcs as shipped in state.db."""
    from synlynk.db import _get_db

    clean_ver = version.lstrip("v")
    ver_tag = f"v{clean_ver}"
    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    updated_count = 0
    try:
        # Check approval_tickets table
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='approval_tickets'"
        ).fetchone()
        if has_table:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(approval_tickets)")}
            if "consumed_at" in cols:
                cur = conn.execute(
                    "UPDATE approval_tickets SET status='shipped', consumed_at=CURRENT_TIMESTAMP "
                    "WHERE (story_id=? OR story_id=?) AND status IN ('open', 'approved', 'resolved')",
                    (clean_ver, ver_tag),
                )
            else:
                cur = conn.execute(
                    "UPDATE approval_tickets SET status='shipped' "
                    "WHERE (story_id=? OR story_id=?) AND status IN ('open', 'approved', 'resolved')",
                    (clean_ver, ver_tag),
                )
            updated_count += getattr(cur, "rowcount", 0)

        # Mark roadmap phase shipped if table exists
        has_roadmap = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='roadmap_phases'"
        ).fetchone()
        if has_roadmap:
            conn.execute(
                "UPDATE roadmap_phases SET status='shipped' WHERE version=? OR version=?",
                (clean_ver, ver_tag),
            )

        conn.commit()
        return updated_count
    finally:
        if own_conn:
            conn.close()


def execute_post_release_sop(
    version: Optional[str] = None,
    repo_root: str = ".",
    dry_run: bool = False,
    skip_git: bool = False,
    skip_gh: bool = False,
    skip_marketing: bool = False,
) -> Dict[str, Any]:
    """Execute the end-to-end Autonomous Post-Release SOP."""
    if not dry_run:
        assert_release_publication_enabled()

    if not version:
        version = get_current_repo_version(repo_root)

    if not version or not version.strip():
        raise ValueError("release version is required")

    clean_ver = version.lstrip("v")
    results: Dict[str, Any] = {
        "version": clean_ver,
        "dry_run": dry_run,
        "success": True,
        "steps": {},
        "errors": [],
    }

    # 1. Marketing Release Ceremony
    if not skip_marketing:
        try:
            from synlynk.release_marketing import execute_release_ceremony

            ceremony = execute_release_ceremony(
                root=repo_root,
                version=clean_ver,
                dry_run=dry_run,
                skip_build=False,
            )
            results["steps"]["marketing_ceremony"] = {
                "ok": ceremony.ok,
                "readme_updated": ceremony.readme_updated,
                "docs_updated": len(ceremony.docs_updated),
                "website_updated": ceremony.website_updated,
            }
            if not ceremony.ok:
                results["errors"].extend(ceremony.errors)
        except Exception as exc:
            err = f"Marketing ceremony failed: {exc}"
            logger.warning(err)
            results["errors"].append(err)
            results["steps"]["marketing_ceremony"] = {"ok": False, "error": str(exc)}
    else:
        results["steps"]["marketing_ceremony"] = {"skipped": True}

    # 2. Release Notes Extraction
    notes = extract_release_notes(clean_ver, repo_root=repo_root)
    results["release_notes"] = notes

    # 3. Git Tagging & Push
    if not skip_git:
        tag_ok, tag_msg = create_and_push_git_tag(
            clean_ver, repo_root=repo_root, dry_run=dry_run, push=True
        )
        results["steps"]["git_tag"] = {"ok": tag_ok, "message": tag_msg}
        if not tag_ok and not dry_run:
            results["errors"].append(tag_msg)
    else:
        results["steps"]["git_tag"] = {"skipped": True}

    # 4. GitHub Release Publication
    if not skip_gh:
        gh_ok, gh_msg = publish_github_release(
            clean_ver, notes=notes, repo_root=repo_root, dry_run=dry_run
        )
        results["steps"]["gh_release"] = {"ok": gh_ok, "url_or_message": gh_msg}
        if not gh_ok and not dry_run:
            results["errors"].append(gh_msg)
    else:
        results["steps"]["gh_release"] = {"skipped": True}

    # 5. Database Closeout
    if not dry_run:
        shipped_count = mark_milestone_shipped_in_db(clean_ver)
        results["steps"]["db_closeout"] = {"ok": True, "shipped_tickets": shipped_count}
    else:
        results["steps"]["db_closeout"] = {"ok": True, "dry_run": True}

    results["success"] = len(results["errors"]) == 0
    return results
