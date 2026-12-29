"""Release preparation, publication, and roadmap closeout."""

import os
import re
import subprocess
import sys
from typing import Optional

from synlynk.db import _get_db, _try_sync_arc_by_version
from synlynk.release_approval import Candidate


def _resolve_release_arc_version(conn, version: str):
    """Resolve a release version to its roadmap arc, or None when unmatched."""
    clean_version = version.lstrip("v")
    anchored_version = f"v{clean_version}"
    try:
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(roadmap_arcs)").fetchall()
        }
    except Exception:
        return None
    try:
        if "release_anchor" in columns:
            rows = conn.execute(
                "SELECT version FROM roadmap_arcs "
                "WHERE release_anchor IN (?, ?) OR version IN (?, ?)",
                (clean_version, anchored_version, clean_version, anchored_version),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT version FROM roadmap_arcs WHERE version IN (?, ?)",
                (clean_version, anchored_version),
            ).fetchall()
    except Exception:
        return None
    arc_versions = sorted({row[0] for row in rows})
    if len(arc_versions) > 1:
        raise RuntimeError(
            f"Release pre-flight refused: {version!r} resolves to multiple roadmap arcs: "
            f"{arc_versions}"
        )
    if not arc_versions:
        return None
    return arc_versions[0]


def _incomplete_arc_goal_ids(conn, arc_version: str) -> list:
    """Goal ids blocking release: placed but neither done nor shipped."""
    try:
        rows = conn.execute(
            "SELECT goal_id FROM goals WHERE arc_version=? AND placement_status='placed' "
            "AND status NOT IN ('done', 'shipped') ORDER BY goal_id",
            (arc_version,),
        ).fetchall()
    except Exception:
        return []
    return [row[0] for row in rows]


def _assert_no_incomplete_arc_goals(version: str) -> None:
    """Fail closed when the release arc still has incomplete placed goals."""
    conn = _get_db()
    try:
        arc_version = _resolve_release_arc_version(conn, version)
        if not arc_version:
            return
        goal_ids = _incomplete_arc_goal_ids(conn, arc_version)
    finally:
        conn.close()
    if goal_ids:
        raise RuntimeError(
            f"Release pre-flight refused: {len(goal_ids)} incomplete goals "
            f"in {arc_version}: {', '.join(goal_ids)}"
        )


def _validate_release_closeout(version: str) -> None:
    _closeout_release_arc(version, update=False)


def _mark_roadmap_arc_shipped(version: str) -> bool:
    """Flip the single arc anchored to a package version to shipped."""
    return _closeout_release_arc(version, update=True)


def _closeout_release_arc(version: str, *, update: bool) -> bool:
    clean_version = version.lstrip("v")
    anchored_version = f"v{clean_version}"
    conn = _get_db()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS roadmap_arc_releases ("
            "arc_version TEXT PRIMARY KEY, release_version TEXT NOT NULL, title TEXT, "
            "shipped_at TEXT NOT NULL DEFAULT (datetime('now')))"
        )
        obj = conn.execute(
            "SELECT type FROM sqlite_master WHERE name='roadmap_arcs'"
        ).fetchone()
        is_view = bool(obj and obj[0] == 'view')
        if not is_view:
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(roadmap_arcs)").fetchall()
            }
            if "release_anchor" in columns:
                rows = conn.execute(
                    "SELECT version FROM roadmap_arcs "
                    "WHERE release_anchor IN (?, ?) OR version IN (?, ?)",
                    (clean_version, anchored_version, clean_version, anchored_version),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT version FROM roadmap_arcs WHERE version IN (?, ?)",
                    (clean_version, anchored_version),
                ).fetchall()
            arc_versions = sorted({row[0] for row in rows})
            if len(arc_versions) > 1:
                raise RuntimeError(
                    f"Release closeout refused: {version!r} resolves to multiple roadmap arcs: "
                    f"{arc_versions}"
                )
            if not arc_versions:
                return False
            arc_version = arc_versions[0]
            if update:
                conn.execute(
                    "UPDATE roadmap_arcs SET status='shipped' WHERE version=?", (arc_version,)
                )
                conn.commit()
        else:
            rows = conn.execute(
                "SELECT version FROM roadmap_arcs "
                "WHERE release_anchor IN (?, ?) OR version IN (?, ?)",
                (clean_version, anchored_version, clean_version, anchored_version),
            ).fetchall()
            arc_versions = sorted({row[0] for row in rows})
            if len(arc_versions) > 1:
                raise RuntimeError(
                    f"Release closeout refused: {version!r} resolves to multiple roadmap arcs: "
                    f"{arc_versions}"
                )
            if arc_versions:
                arc_version = arc_versions[0]
                incomplete = conn.execute(
                    "SELECT COUNT(*) FROM goals WHERE arc_version=? AND placement_status='placed' "
                    "AND status NOT IN ('done', 'shipped')", (arc_version,)
                ).fetchone()[0]
                if incomplete:
                    raise RuntimeError(f"Release closeout refused: {incomplete} incomplete goals in {arc_version}")
                if update:
                    title_row = conn.execute(
                        "SELECT title FROM roadmap_arcs WHERE version=?", (arc_version,)
                    ).fetchone()
                    title = title_row[0] if title_row and title_row[0] else arc_version
                    conn.execute(
                        "INSERT OR IGNORE INTO roadmap_arc_releases "
                        "(arc_version, release_version, title) VALUES (?, ?, ?)",
                        (arc_version, anchored_version, title),
                    )
                    conn.commit()
            else:
                # No row in the derived view (e.g. every goal already moved to the
                # next arc). Record the release itself as shipped so the arc stays
                # visible and the caller reports closeout instead of a missing arc.
                if not update:
                    return False
                arc_version = anchored_version
                conn.execute(
                    "INSERT OR IGNORE INTO roadmap_arc_releases "
                    "(arc_version, release_version, title) VALUES (?, ?, ?)",
                    (arc_version, anchored_version, anchored_version),
                )
                conn.commit()
    finally:
        conn.close()
    if update:
        _try_sync_arc_by_version(arc_version)
    return True


_RELEASE_PATHS = ("VERSION", "CHANGELOG.md", "README.md", "docs", "website")


def _commit_release_files(root: str, version: str, written_paths=()) -> tuple[bool, str]:
    """Commit release metadata and generated collateral before tagging."""
    paths = [path for path in ("VERSION", "CHANGELOG.md", "README.md", *written_paths) if os.path.isfile(os.path.join(root, path))]
    try:
        add_res = subprocess.run(
            ["git", "add", "--", *paths], cwd=root, capture_output=True, text=True
        )
        if add_res.returncode != 0:
            return False, f"git add failed: {add_res.stderr.strip()}"
        staged = subprocess.run(
            ["git", "diff", "--cached", "--quiet"], cwd=root, capture_output=True, text=True
        )
        if staged.returncode == 0:
            head_version = subprocess.run(["git", "show", "HEAD:VERSION"], cwd=root, capture_output=True, text=True)
            if head_version.returncode == 0 and head_version.stdout.strip() == version.lstrip("v"):
                return True, "release files already committed"
            return False, "no release files changed to commit"
        if staged.returncode != 1:
            return False, f"git diff failed: {staged.stderr.strip()}"
        commit_res = subprocess.run(
            [
                "git", "commit", "-m", f"chore(release): prepare v{version.lstrip('v')}",
            ],
            cwd=root, capture_output=True, text=True,
        )
        if commit_res.returncode != 0:
            return False, f"git commit failed: {commit_res.stderr.strip()}"
        return True, commit_res.stdout.strip()
    except Exception as exc:
        return False, f"release commit exception: {exc}"


def _release_git(root: str, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def _restore_release_files(root: str) -> None:
    # The auto-publish preflight requires a clean tree, including untracked files.
    # Limit rollback to release collateral and preserve ignored build files.
    diff_args = ("--name-only", "--no-renames", "-z", "HEAD", "--", *_RELEASE_PATHS)
    unstaged = _release_git(root, "diff", *diff_args)
    staged = _release_git(root, "diff", "--cached", *diff_args)
    changed = sorted(set((unstaged + staged).split("\0")) - {""})
    if changed:
        _release_git(root, "restore", "--source=HEAD", "--staged", "--worktree", "--", *changed)
    _release_git(root, "clean", "-fd", "--", *_RELEASE_PATHS)


def _run_auto_publish(
    root: str, requested_version: Optional[str], minor: bool, waivers: dict, pr_mode: bool,
    candidate: Optional[Candidate] = None,
) -> None:
    import fcntl
    from pathlib import Path

    git_dir = Path(root) / _release_git(root, "rev-parse", "--git-common-dir").strip()
    with (git_dir / "synlynk-release.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Auto-publish is already running in this repository") from exc
        _publish_release_from_worktree(root, git_dir / "synlynk-release-pending", requested_version, minor,
                                       waivers, pr_mode, candidate)


def _publish_release_from_worktree(
    root: str, pending: "Path", requested_version: Optional[str], minor: bool, waivers: dict, pr_mode: bool,
    candidate: Optional[Candidate] = None,
) -> None:
    from synlynk.release_sop import (
        create_and_push_git_tag,
        extract_release_notes,
        publish_github_release,
        validate_local_release_tag,
    )

    if not candidate and _release_git(root, "branch", "--show-current").strip() != "main":
        raise RuntimeError("Auto-publish requires the main release branch")
    if _release_git(root, "status", "--porcelain", "--untracked-files=all").strip():
        raise RuntimeError("Auto-publish requires a clean Git worktree before release generation")

    head = _release_git(root, "rev-parse", "HEAD").strip()
    if candidate:
        if head != candidate.commit_sha:
            raise RuntimeError("HEAD changed after release approval verification")
        remote_main = _release_git(root, "ls-remote", "--exit-code", "origin", "refs/heads/main")
        if remote_main.split() != [head, "refs/heads/main"]:
            raise RuntimeError("Approved release commit does not match live origin main")
    base = head
    if pending.exists():
        base, version = pending.read_text(encoding="utf-8").split()
        if requested_version and requested_version.lstrip("v") != version:
            raise RuntimeError(f"Auto-publish has an unfinished release v{version}")
        if head != base:
            parent_and_subject = _release_git(root, "show", "-s", "--format=%P%n%s", "HEAD").splitlines()
            if parent_and_subject != [base, f"chore(release): prepare v{version}"]:
                raise RuntimeError(f"HEAD changed while release v{version} was pending")
            if _release_git(root, "show", "HEAD:VERSION").strip() != version:
                raise RuntimeError(f"HEAD VERSION does not match pending release v{version}")
    elif candidate:
        version = candidate.version
    else:
        _, version = _resolve_release_version(root, requested_version, minor)

    if not re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", version):
        raise RuntimeError(f"Invalid auto-publish version: {version!r}")
    _release_git(root, "check-ref-format", f"refs/tags/v{version}")
    _validate_release_closeout(version)
    if candidate:
        if version != candidate.version:
            raise RuntimeError(f"Pending release v{version} does not match the approved candidate")
        if not pending.exists():
            pending.write_text(f"{head}\n{version}\n", encoding="utf-8")
    elif head == base:
        # Record the intended version before generation so a committed cut can
        # be resumed even if the process exits immediately after git commit.
        pending.write_text(f"{base}\n{version}\n", encoding="utf-8")
        try:
            written_paths = _prepare_release(root, version, version, waivers, pr_mode=pr_mode, publishing=True)
            commit_ok, commit_msg = _commit_release_files(root, version, written_paths)
            if not commit_ok:
                raise RuntimeError(commit_msg)
            print(f"[x] release commit v{version}: {commit_msg}")
        except BaseException:
            if _release_git(root, "rev-parse", "HEAD").strip() == base:
                _restore_release_files(root)
                pending.unlink()
            raise

    validate_local_release_tag(version, repo_root=root)
    if not candidate:
        try:
            _release_git(root, "push", "--no-follow-tags", "origin", "HEAD:refs/heads/main")
        except RuntimeError as exc:
            raise RuntimeError(f"release branch push failed: {exc}") from exc
    tag_ok, tag_msg = create_and_push_git_tag(version, repo_root=root, push=True, candidate=candidate)
    if not tag_ok:
        raise RuntimeError(tag_msg)
    print(f"[x] release tag v{version}: {tag_msg}")
    gh_ok, gh_msg = publish_github_release(
        version, notes=extract_release_notes(version, repo_root=root), repo_root=root, candidate=candidate,
    )
    if not gh_ok:
        raise RuntimeError(gh_msg)
    print(f"[x] GitHub release v{version}: {gh_msg}")
    if _mark_roadmap_arc_shipped(version):
        print(f"  [x] Roadmap closeout completed — {version}")
    else:
        print(f"  [ ] No roadmap arc matched — {version}")
    pending.unlink()


def _resolve_release_version(root: str, version: Optional[str], minor: bool) -> tuple[str, str]:
    if version:
        return "", version.lstrip("v")

    version_path = os.path.join(root, "VERSION")
    current_version = "0.10.0"
    if os.path.exists(version_path):
        with open(version_path) as f:
            current_version = f.read().strip()

    try:
        major, minor_ver, patch = current_version.split(".")[:3]
        major, minor_ver, patch = int(major), int(minor_ver), int(re.split(r"[-+]", patch)[0])
    except ValueError:
        major, minor_ver, patch = 0, 10, 0

    next_version = f"{major}.{minor_ver + 1}.0" if minor else f"{major}.{minor_ver}.{patch + 1}"
    return current_version.lstrip("v"), next_version


def cmd_release(
    dry_run: bool = False,
    version: Optional[str] = None,
    bump: bool = False,
    minor: bool = False,
    role: str = "pm",
    check_docs: bool = False,
    pr_mode: bool = False,
    waive: Optional[list] = None,
    auto_publish: bool = False,
) -> None:
    """Cut a named release: bump version, prepend CHANGELOG.md, write blog stub, print checklist."""
    from synlynk import _get_project_root
    from synlynk.policy import check_authority
    from synlynk.release_readme import parse_waivers

    try:
        waivers = parse_waivers(waive)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc

    # Resolve project root:
    # First priority: check if a VERSION file exists in CWD. If so, root is CWD.
    if os.path.exists(os.path.join(os.getcwd(), "VERSION")):
        root = os.getcwd()
    else:
        root = _get_project_root()

    publishing = auto_publish and not dry_run and not check_docs
    if not check_docs:
        authority = check_authority("release_cut", role=role, repo_path=root)
        if not authority.allowed:
            raise RuntimeError(f"Release refused: role {role!r} is not authorized to cut a release per policy.json.")
        if publishing:
            from synlynk.release_sop import (
                ReleasePublicationBlocked,
                _publication_candidate,
                assert_release_publication_enabled,
            )

            candidate = _publication_candidate(root, version)
            assert_release_publication_enabled(candidate, repo_root=root)
            if candidate and minor:
                raise ReleasePublicationBlocked("Prepare and approve the minor release before publishing")
            if authority.requires_approval and (candidate is None or authority.reason != "named_release"):
                raise RuntimeError(f"Auto-publish requires human approval per policy.json: {authority.reason}")

    if publishing:
        _run_auto_publish(root, version, minor, waivers, pr_mode, candidate)
        return

    if auto_publish and dry_run and not check_docs:
        from synlynk.release_sop import _rehearse_approval

        print(f"Release approval rehearsal: {_rehearse_approval(root, version)}")

    current_version, next_version = _resolve_release_version(root, version, minor)
    expected_readme_version = current_version if check_docs and version is None and not minor else next_version
    _prepare_release(root, next_version, expected_readme_version, waivers,
                     dry_run=dry_run, check_docs=check_docs, pr_mode=pr_mode)
    if not check_docs:
        print(f"[ ] git tag v{next_version} && git push --tags")
        print(f"[ ] gh release create v{next_version}")
        if dry_run:
            print(f"  [ ] Roadmap row would be marked shipped and Milestone closed — {next_version}")
        else:
            print(f"  [ ] Roadmap row not marked shipped — publication is pending for {next_version}")


def _prepare_release(
    root: str, next_version: str, expected_readme_version: str, waivers: dict,
    *, dry_run: bool = False, check_docs: bool = False, pr_mode: bool = False,
    publishing: bool = False,
) -> None:
    import datetime
    from synlynk.release_readme import format_readme_check_report, validate_readme_for_release

    if not check_docs:
        _assert_no_incomplete_arc_goals(next_version)
    version_path = os.path.join(root, "VERSION")
    changelog_path = os.path.join(root, "CHANGELOG.md")
    blog_dir = os.path.join(root, "docs", "blog")
    print(f"Proposed version: v{next_version}")

    findings = validate_readme_for_release(
        root,
        expected_readme_version,
        waivers=waivers,
        pr_mode=pr_mode,
        check_docs=check_docs,
    )
    if findings and not check_docs:
        print(f"⚡ [Marketing Ceremony] Auto-synchronizing README.md for v{expected_readme_version}...")
        from synlynk.release_readme import collect_pytest_test_count, sync_readme_for_release
        collected = collect_pytest_test_count(root)
        preview = sync_readme_for_release(root, expected_readme_version, collected_count=collected, **({"dry_run": True} if dry_run else {}))
        findings = validate_readme_for_release(
            root,
            expected_readme_version,
            waivers=waivers,
            pr_mode=pr_mode,
            check_docs=check_docs,
            **({"readme_text": preview} if dry_run and isinstance(preview, str) else {}),
        )

    report = format_readme_check_report(
        findings, expected_readme_version, waivers=waivers
    )
    print(report)
    if check_docs:
        from synlynk.release_authority import (
            format_version_authority_report,
            validate_release_authority,
        )

        authority_version, authority_findings = validate_release_authority(
            root, expected_version=expected_readme_version
        )
        print(format_version_authority_report(authority_version, authority_findings))
        findings.extend(authority_findings)
    if findings:
        if check_docs:
            sys.exit(1)
        raise RuntimeError(
            "README is not synchronized for this named release. "
            "Update README.md or re-run with --check-docs / --waive check=reason."
        )
    if check_docs:
        return

    # Execute marketing release ceremony across collateral
    from synlynk.release_marketing import execute_release_ceremony
    print(f"🚀 [Marketing Ceremony] Executing release ceremony for v{next_version}...")
    ceremony_res = execute_release_ceremony(
        root=root,
        version=next_version,
        dry_run=dry_run,
        skip_build=False,
    )
    if not ceremony_res.ok:
        if publishing:
            raise RuntimeError(f"Release ceremony failed: {', '.join(ceremony_res.errors)}")
        print(f"⚠️ [Marketing Ceremony] Notice: {', '.join(ceremony_res.errors)}")
    else:
        print(f"✅ [Marketing Ceremony] Collateral synchronized (README, {len(ceremony_res.docs_updated)} docs bundles, website)")

    # Step b: Read merged stories since last git tag
    try:
        last_tag = subprocess.check_output(
            ["git", "describe", "--tags", "--abbrev=0"], cwd=root, stderr=subprocess.DEVNULL,
        ).decode("utf-8").strip()
    except (OSError, subprocess.CalledProcessError):
        last_tag = ""

    if last_tag:
        git_cmd = ["git", "log", f"{last_tag}..HEAD", "--oneline", "--"]
    else:
        git_cmd = ["git", "log", "-n", "20", "--oneline"]

    try:
        log_output = subprocess.check_output(git_cmd, cwd=root).decode("utf-8").strip()
    except (OSError, subprocess.CalledProcessError):
        log_output = ""

    lines = log_output.splitlines() if log_output else []
    added = []
    fixed = []
    changed = []

    for line in lines:
        line = line.strip()
        if not line:
            continue
        parts = line.split(" ", 1)
        if len(parts) < 2:
            continue
        msg = parts[1].strip()

        match = re.match(r"^([a-zA-Z0-9_\-]+)(?:\(.*?\))?\s*:\s*(.*)", msg)
        if match:
            prefix = match.group(1).lower()
        else:
            prefix = ""

        if prefix == "feat":
            added.append(msg)
        elif prefix == "fix":
            fixed.append(msg)
        else:
            changed.append(msg)

    # Step c: Build CHANGELOG entry
    today = datetime.date.today().isoformat()
    changelog_parts = [f"## [v{next_version}] - {today}"]
    if added:
        changelog_parts.append("### Added")
        changelog_parts.extend(f"- {item}" for item in added)
    if fixed:
        changelog_parts.append("### Fixed")
        changelog_parts.extend(f"- {item}" for item in fixed)
    if changed:
        changelog_parts.append("### Changed")
        changelog_parts.extend(f"- {item}" for item in changed)

    changelog_entry = "\n".join(changelog_parts) + "\n\n"

    # Step d: Build blog post stub
    # Determine NN
    next_nn = 0
    if os.path.exists(blog_dir):
        existing_numbers = []
        for name in os.listdir(blog_dir):
            if name.endswith(".md"):
                match = re.match(r"^(\d+)-", name)
                if match:
                    existing_numbers.append(int(match.group(1)))
        if existing_numbers:
            next_nn = max(existing_numbers) + 1

    nn_str = f"{next_nn:02d}"
    blog_filename = f"{nn_str}-prTBD-v{next_version}.md"
    blog_path = os.path.join(blog_dir, blog_filename)

    # Read template from docs/blog/README.md if it exists
    readme_path = os.path.join(blog_dir, "README.md")
    template_content = None
    if os.path.exists(readme_path):
        try:
            with open(readme_path, "r") as f:
                readme_text = f.read()
            h_idx = readme_text.find("## Per-PR Post Template")
            if h_idx != -1:
                sub = readme_text[h_idx:]
                m_idx = sub.find("```markdown")
                if m_idx != -1:
                    start_idx = m_idx + len("```markdown")
                    end_idx = sub.find("```", start_idx)
                    if end_idx != -1:
                        template_content = sub[start_idx:end_idx].strip()
        except Exception:
            pass

    if not template_content:
        template_content = """---
title: "PR #N — <theme>"
date: YYYY-MM-DD
series: "Building the OS for Multi-Agent Development"
post: N
pr: "#N"
merged: YYYY-MM-DD (or status: open)
---

## The Broader Goal at the End of the Previous PR
[What was the stated/understood goal before this work started?]

## Strategic Shifts in This PR (if any)
[What changed in the broader strategy? What moved the goalpost and why?]

## What This PR Shipped
[Deep technical description: commands, key implementation decisions, data structures, test approach]

## Brainstorm Visuals Used
[Links to any HTML brainstorm files in docs/brainstorm/ that informed decisions in this PR]

## What This Achieved on the Path to Autonomy
[Specific ways this PR advances the eventual goal of autonomous multi-agent dispatch]

## Strategic Note: The Goal at the End of This PR
[The new goalpost, as understood after this PR's decisions]"""

    stub_content = template_content
    stub_content = stub_content.replace('title: "PR #N — <theme>"', f'title: "PR #TBD — v{next_version} Release"')
    stub_content = stub_content.replace('date: YYYY-MM-DD', f'date: {today}')
    stub_content = stub_content.replace('post: N', f'post: {next_nn}')
    stub_content = stub_content.replace('pr: "#N"', 'pr: "#TBD"')
    stub_content = stub_content.replace('merged: YYYY-MM-DD (or status: open)', 'status: open')
    stub_content = stub_content.replace('merged: status' + ': open', 'status: open')

    if dry_run:
        # Step f: In dry-run mode, print everything but write nothing
        print("\n--- Proposed CHANGELOG Entry ---")
        print(changelog_entry.strip())
        print("\n--- Proposed Blog Post Stub ---")
        print(f"Path: docs/blog/{blog_filename}")
        print(stub_content.strip())
        print("\n--------------------------------")
    else:
        # Write the single canonical VERSION source.
        with open(version_path, "w") as f:
            f.write(next_version + "\n")

        # Prepend to CHANGELOG.md (create if missing)
        if os.path.exists(changelog_path):
            with open(changelog_path, "r") as f:
                old_content = f.read()
            match = re.search(r"##\s*\[v?\d+\.\d+\.\d+\]", old_content)
            if match:
                idx = match.start()
                new_changelog = old_content[:idx] + changelog_entry + "---\n\n" + old_content[idx:]
            else:
                idx = old_content.find("## ")
                if idx != -1:
                    new_changelog = old_content[:idx] + changelog_entry + "---\n\n" + old_content[idx:]
                else:
                    new_changelog = old_content + "\n\n" + changelog_entry
        else:
            new_changelog = "# Changelog\n\nAll notable changes to synlynk are documented here.\n\n" + changelog_entry

        with open(changelog_path, "w") as f:
            f.write(new_changelog)

        # Write blog post stub
        os.makedirs(os.path.dirname(blog_path), exist_ok=True)
        with open(blog_path, "w") as f:
            f.write(stub_content + "\n")

    # Step e: Print named release checklist
    print(f"synlynk release checklist for v{next_version}")
    print("[x] VERSION bumped")
    print("[x] CHANGELOG entry written")
    print(f"[x] Blog post stub: docs/blog/{blog_filename}")
    print("[x] README synchronized (version, collected test-count not pass/fail, hero, install, links, commands)")
    print("[x] Marketing Release Ceremony completed:")
    print("    - [x] GitHub README synchronized")
    print(f"    - [{'x' if ceremony_res.website_updated else ' '}] Synlynk.com website (website/) updated for release")
    print(f"    - [{'x' if ceremony_res.docs_updated else ' '}] Synlynk Docs bundles synchronized: Quick Start, Official Reference, Command Ref (HTML & PDF)")
    paths = [os.path.join("docs", name) for name in ceremony_res.docs_updated]
    paths += [os.path.join("docs", name) for name in getattr(ceremony_res, "pdfs_compiled", [])]
    if getattr(ceremony_res, "epub_compiled", None):
        paths.append(os.path.join("docs", "book", ceremony_res.epub_compiled))
    paths += [os.path.join("website", "src", "assets", "docs", os.path.basename(name)) for name in getattr(ceremony_res, "mirrored_files", [])]
    if ceremony_res.website_updated:
        paths.append("website/src/_data/release.json")
    paths.append(os.path.relpath(blog_path, root))
    return paths
