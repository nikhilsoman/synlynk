---
status: implemented
---

# Release Pipeline + CI Guards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close gh:#5618 (duplicate/stale-latest release tags) by making tag creation refuse to double-tag a commit, giving every tag a verifiable provenance marker, adding a CI guard job that enforces both before PyPI publish, removing the `PYPI_PUBLISH` toggle so CI unconditionally owns publish, fixing the naive "trust GitHub's `/releases/latest`" resolution used by `synlynk upgrade`/`synlynk doctor`, and adding a `release_json` README sync check.

**Architecture:** `synlynk/release_sop.py`'s `create_and_push_git_tag()` gains a same-commit-already-tagged guard and embeds a `synlynk-release: <sha>` marker in the tag annotation; `publish_github_release()` calls a new `reconcile_latest_release()` to keep GitHub's "latest" flag on the true max-semver release. A new standalone `scripts/release_guard.py` re-verifies both invariants from a fresh CI checkout and is wired into `.github/workflows/release-pypi.yml` as a `guard` job that `pypi-publish` depends on; the existing `vars.PYPI_PUBLISH` conditionals are removed. `synlynk/upgrade.py` gains `resolve_max_semver_release_tag()`, reusing the existing `_ver_tuple()` helper, and both `fetch_latest_remote_version()` and `synlynk/doctor.py::_hc_version_current()` are switched to use it instead of trusting `/releases/latest` directly. `synlynk/release_readme.py` gains a `release_json` check comparing `website/src/_data/release.json`'s version against the release being cut.

**Tech Stack:** Python stdlib (subprocess, json, re, urllib), pytest, GitHub Actions YAML, `gh` CLI.

Spec reference: `docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md` §4.

---

### Task 1: Same-commit tag guard + provenance marker in `create_and_push_git_tag`

**Files:**
- Modify: `synlynk/release_sop.py:69-105` (`create_and_push_git_tag`)
- Test: `tests/test_release_sop.py`

- [ ] **Step 1: Read the existing test file's conventions**

Run: `python3 -m pytest tests/test_release_sop.py -v --collect-only` and note the existing fixture/mocking style for `create_and_push_git_tag` before writing new tests (it mocks `subprocess.run` via `monkeypatch`).

- [ ] **Step 2: Write the failing tests**

Add to `tests/test_release_sop.py`:

```python
def test_create_and_push_git_tag_refuses_when_head_already_tagged(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import create_and_push_git_tag

    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[:2] == ["git", "tag"] and "--points-at" in args:
            return subprocess_mod.CompletedProcess(args, 0, stdout="v1.2.0\n", stderr="")
        if args[:3] == ["git", "rev-parse", "-q"]:
            return subprocess_mod.CompletedProcess(args, 1, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=True)
    assert ok is False
    assert "v1.2.0" in msg
    assert "gh:#5618" in msg


def test_create_and_push_git_tag_embeds_provenance_marker(tmp_path, monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import create_and_push_git_tag

    tag_create_calls = []

    def fake_run(args, **kwargs):
        if args[:2] == ["git", "tag"] and "--points-at" in args:
            return subprocess_mod.CompletedProcess(args, 0, stdout="\n", stderr="")
        if args[:3] == ["git", "rev-parse", "-q"]:
            return subprocess_mod.CompletedProcess(args, 1, stdout="", stderr="")
        if args[:2] == ["git", "rev-parse"] and args[2] == "HEAD":
            return subprocess_mod.CompletedProcess(args, 0, stdout="abc1234\n", stderr="")
        if args[:2] == ["git", "tag"] and "-a" in args:
            tag_create_calls.append(args)
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        if args[:2] == ["git", "push"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = create_and_push_git_tag("1.3.0", repo_root=str(tmp_path), dry_run=False, push=True)
    assert ok is True
    assert len(tag_create_calls) == 1
    tag_msg_index = tag_create_calls[0].index("-m") + 1
    assert "synlynk-release: abc1234" in tag_create_calls[0][tag_msg_index]
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_release_sop.py -k "same_commit or provenance_marker" -v`
Expected: both FAIL (`test_create_and_push_git_tag_refuses_when_head_already_tagged` fails because no guard exists yet and the fake `git tag -a` branch isn't reached by current code the same way; `test_create_and_push_git_tag_embeds_provenance_marker` fails because current tag message is `f"Release {tag_name}"` with no marker).

- [ ] **Step 4: Implement the guard + marker**

Replace `create_and_push_git_tag` in `synlynk/release_sop.py` (current lines ~69-105) with:

```python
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

    try:
        points_at_head = subprocess.run(
            ["git", "tag", "--points-at", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        existing_tags_at_head = [
            t for t in points_at_head.stdout.split() if t.startswith("v") and t != tag_name
        ]
        if existing_tags_at_head:
            return False, (
                f"refusing to tag {tag_name}: HEAD already carries "
                f"{existing_tags_at_head} (gh:#5618 — one release per commit)"
            )

        # Check if tag exists locally
        res = subprocess.run(
            ["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag_name}"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            head_sha_res = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo_root,
                capture_output=True,
                text=True,
            )
            head_sha = head_sha_res.stdout.strip()
            # Tag does not exist; create it
            create_res = subprocess.run(
                [
                    "git", "tag", "-a", tag_name, "-m",
                    f"Release {tag_name}\n\nsynlynk-release: {head_sha}",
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
                ["git", "push", "origin", tag_name],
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
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_release_sop.py -v`
Expected: all PASS, including pre-existing tests (confirm no regression in `create_and_push_git_tag`'s happy-path tests).

- [ ] **Step 6: Commit**

```bash
git add synlynk/release_sop.py tests/test_release_sop.py
git commit -m "fix: refuse same-commit re-tagging, embed provenance marker (gh:#5618)"
```

---

### Task 2: `reconcile_latest_release()` + wire into `publish_github_release`

**Files:**
- Modify: `synlynk/release_sop.py` (add new function, edit `publish_github_release`)
- Test: `tests/test_release_sop.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_reconcile_latest_release_promotes_max_semver(monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import reconcile_latest_release

    list_output = (
        '[{"tagName":"v0.40.0","isLatest":false,"isDraft":false,"isPrerelease":false},'
        '{"tagName":"v0.39.7","isLatest":true,"isDraft":false,"isPrerelease":false}]'
    )
    edit_calls = []

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "list"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout=list_output, stderr="")
        if args[:3] == ["gh", "release", "edit"]:
            edit_calls.append(args)
            return subprocess_mod.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = reconcile_latest_release(repo_root=".")
    assert ok is True
    assert "v0.40.0" in msg
    assert edit_calls == [["gh", "release", "edit", "v0.40.0", "--latest"]]


def test_reconcile_latest_release_noop_when_already_correct(monkeypatch):
    import subprocess as subprocess_mod
    from synlynk.release_sop import reconcile_latest_release

    list_output = '[{"tagName":"v0.40.0","isLatest":true,"isDraft":false,"isPrerelease":false}]'

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "list"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)
    ok, msg = reconcile_latest_release(repo_root=".")
    assert ok is True
    assert "already latest" in msg
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_release_sop.py -k reconcile_latest_release -v`
Expected: both FAIL with `ImportError: cannot import name 'reconcile_latest_release'`

- [ ] **Step 3: Implement `reconcile_latest_release`**

Add to `synlynk/release_sop.py`, directly after `publish_github_release`:

```python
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
                "gh", "release", "list", "--limit", "100",
                "--json", "tagName,isLatest,isDraft,isPrerelease",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            return False, f"gh release list failed: {res.stderr.strip()}"
        releases = _json.loads(res.stdout)
    except Exception as exc:
        return False, f"reconcile_latest_release exception: {exc}"

    eligible = [r for r in releases if not r.get("isDraft") and not r.get("isPrerelease")]
    if not eligible:
        return True, "no eligible releases to reconcile"

    max_release = max(eligible, key=lambda r: _ver_tuple(r["tagName"].lstrip("v")))
    if max_release.get("isLatest"):
        return True, f"{max_release['tagName']} is already latest"

    edit_res = subprocess.run(
        ["gh", "release", "edit", max_release["tagName"], "--latest"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if edit_res.returncode != 0:
        return False, f"gh release edit --latest failed: {edit_res.stderr.strip()}"
    return True, f"promoted {max_release['tagName']} to latest"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_release_sop.py -k reconcile_latest_release -v`
Expected: both PASS

- [ ] **Step 5: Wire into `publish_github_release`**

In `synlynk/release_sop.py`, `publish_github_release`'s two success-returning branches currently read:

```python
        if res.returncode == 0:
            rel_url = res.stdout.strip()
            return True, rel_url or f"https://github.com/nikhilsoman/synlynk/releases/tag/{tag_name}"
```

and

```python
        if res.returncode == 0:
            return True, res.stdout.strip() or f"https://github.com/nikhilsoman/synlynk/releases/tag/{tag_name}"
```

Replace each with a call to `reconcile_latest_release` before returning — first branch:

```python
        if res.returncode == 0:
            rel_url = res.stdout.strip()
            reconcile_latest_release(repo_root=repo_root)
            return True, rel_url or f"https://github.com/nikhilsoman/synlynk/releases/tag/{tag_name}"
```

second branch:

```python
        if res.returncode == 0:
            reconcile_latest_release(repo_root=repo_root)
            return True, res.stdout.strip() or f"https://github.com/nikhilsoman/synlynk/releases/tag/{tag_name}"
```

- [ ] **Step 6: Write a test that `publish_github_release` calls reconcile on success**

```python
def test_publish_github_release_calls_reconcile_on_success(monkeypatch):
    import synlynk.release_sop as release_sop

    monkeypatch.setattr(release_sop, "run_gh_as_role", None, raising=False)

    reconcile_calls = []
    monkeypatch.setattr(
        release_sop, "reconcile_latest_release",
        lambda repo_root=".": reconcile_calls.append(repo_root) or (True, "ok"),
    )

    import subprocess as subprocess_mod

    def fake_run(args, **kwargs):
        if args[:2] == ["gh", "release"]:
            return subprocess_mod.CompletedProcess(args, 0, stdout="https://x/y\n", stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess_mod, "run", fake_run)

    def fake_gh_role_import(*a, **k):
        raise ImportError("no gh_role in test")

    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "synlynk.gh_role":
            raise ImportError("no gh_role in test")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    ok, msg = release_sop.publish_github_release("1.3.0", notes="notes", repo_root=".")
    assert ok is True
    assert reconcile_calls == ["."]
```

- [ ] **Step 7: Run the full `test_release_sop.py` suite**

Run: `python3 -m pytest tests/test_release_sop.py -v`
Expected: all PASS

- [ ] **Step 8: Commit**

```bash
git add synlynk/release_sop.py tests/test_release_sop.py
git commit -m "fix: self-heal GitHub 'latest' flag to max-semver release after publish (gh:#5618)"
```

---

### Task 3: `scripts/release_guard.py` — standalone CI verification script

**Files:**
- Create: `scripts/release_guard.py`
- Test: `tests/test_release_guard.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_release_guard.py`:

```python
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release_guard.py"


def _init_repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    return tmp_path


def _commit_version_file(tmp_path, version):
    (tmp_path / "VERSION").write_text(version + "\n")
    subprocess.run(["git", "add", "VERSION"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", f"bump to {version}"], cwd=tmp_path, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_release_guard_passes_for_well_formed_tag(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v1.0.0", "-m", f"Release v1.0.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_release_guard_fails_without_provenance_marker(tmp_path):
    _init_repo(tmp_path)
    _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(["git", "tag", "-a", "v1.0.0", "-m", "Release v1.0.0"], cwd=tmp_path, check=True)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "provenance marker" in result.stdout + result.stderr


def test_release_guard_fails_when_commit_already_tagged(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v1.0.0", "-m", f"Release v1.0.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    subprocess.run(
        ["git", "tag", "-a", "v0.9.0", "-m", f"Release v0.9.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "same commit" in result.stdout + result.stderr


def test_release_guard_fails_when_not_greater_than_existing(tmp_path):
    _init_repo(tmp_path)
    sha1 = _commit_version_file(tmp_path, "2.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v2.0.0", "-m", f"Release v2.0.0\n\nsynlynk-release: {sha1}"],
        cwd=tmp_path, check=True,
    )
    sha2 = _commit_version_file(tmp_path, "1.5.0")
    subprocess.run(
        ["git", "tag", "-a", "v1.5.0", "-m", f"Release v1.5.0\n\nsynlynk-release: {sha2}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v1.5.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "not greater than" in result.stdout + result.stderr


def test_release_guard_fails_when_version_file_mismatch(tmp_path):
    _init_repo(tmp_path)
    sha = _commit_version_file(tmp_path, "1.0.0")
    subprocess.run(
        ["git", "tag", "-a", "v2.0.0", "-m", f"Release v2.0.0\n\nsynlynk-release: {sha}"],
        cwd=tmp_path, check=True,
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "v2.0.0"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "VERSION file" in result.stdout + result.stderr
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_release_guard.py -v`
Expected: all FAIL (`scripts/release_guard.py` does not exist — `FileNotFoundError` surfaced as a non-zero/garbage subprocess result, or collection passes but each test fails the assertion).

- [ ] **Step 3: Implement `scripts/release_guard.py`**

Create `scripts/release_guard.py`:

```python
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
    clean = tag.lstrip("v")
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)", clean)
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_release_guard.py -v`
Expected: all PASS

- [ ] **Step 5: Make the script executable and commit**

```bash
chmod +x scripts/release_guard.py
git add scripts/release_guard.py tests/test_release_guard.py
git commit -m "feat: add scripts/release_guard.py, standalone CI tag verification (gh:#5618)"
```

---

### Task 4: Rewrite `.github/workflows/release-pypi.yml` — remove `PYPI_PUBLISH`, add `guard` job

**Files:**
- Modify: `.github/workflows/release-pypi.yml`
- Modify/rewrite: `tests/test_release_pypi_workflow.py`

- [ ] **Step 1: Read the current workflow file in full**

Run: `cat .github/workflows/release-pypi.yml`

Identify the exact `if: vars.PYPI_PUBLISH == 'true'` / `if: vars.PYPI_PUBLISH != 'true'` steps and the job name containing `pypa/gh-action-pypi-publish@release/v1` (expected to be named `pypi-publish`, per the existing test's assertions).

- [ ] **Step 2: Write the failing test (full rewrite of `tests/test_release_pypi_workflow.py`)**

Replace the entire file with:

```python
from pathlib import Path

WORKFLOW = Path(".github/workflows/release-pypi.yml")


def test_release_pypi_workflow_publishes_unconditionally_behind_a_guard_job():
    """gh:#5618, gh:#5647 §4 — CI owns publish; no PYPI_PUBLISH toggle, no silent skip."""
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert 'tags:\n      - "v*"' in workflow
    assert "types: [published]" in workflow
    assert "id-token: write" in workflow
    assert "python -m build" in workflow
    assert "twine check dist/*" in workflow
    assert "pypa/gh-action-pypi-publish@release/v1" in workflow
    assert "skip-existing: true" in workflow

    # The old gated-publish toggle must be fully gone.
    assert "PYPI_PUBLISH" not in workflow
    assert "vars.PYPI_PUBLISH" not in workflow

    # A guard job runs the standalone verification script and pypi-publish
    # depends on it, so a malformed/duplicate tag never reaches PyPI.
    assert "scripts/release_guard.py" in workflow
    assert "guard:" in workflow
    assert "needs: guard" in workflow

    assert "gh:#5618" in workflow
    assert ".github/workflows/release-pypi.yml" in workflow
```

- [ ] **Step 3: Run the test to verify it fails against the current workflow**

Run: `python3 -m pytest tests/test_release_pypi_workflow.py -v`
Expected: FAIL — `PYPI_PUBLISH not in workflow` assertion fails (current workflow still has it), `"guard:" in workflow` fails (job doesn't exist yet).

- [ ] **Step 4: Edit the workflow**

Open `.github/workflows/release-pypi.yml`. Remove every step/condition referencing `vars.PYPI_PUBLISH` (both the `if: vars.PYPI_PUBLISH == 'true'` publish step and the `if: vars.PYPI_PUBLISH != 'true'` skip-notice step) so the `pypa/gh-action-pypi-publish@release/v1` step runs unconditionally within its job. Add a new `guard` job before the `pypi-publish` job:

```yaml
  guard:
    name: Verify release tag provenance and semver
    runs-on: ubuntu-latest
    if: startsWith(github.ref, 'refs/tags/v')
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Run release guard (gh:#5618)
        run: python3 scripts/release_guard.py "${GITHUB_REF_NAME}"
```

Add `needs: guard` to the `pypi-publish` job's definition (alongside its existing `runs-on`/`permissions` keys). Keep a one-line comment near the top of the file referencing `gh:#5618` and this file's own path, matching the prior test's existing assertions (`"gh:#5618" in workflow`, `".github/workflows/release-pypi.yml" in workflow`) — these were already present as header comments and must be preserved verbatim.

- [ ] **Step 5: Validate YAML syntax**

Run: `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/release-pypi.yml'))"`
Expected: no output, exit code 0 (install pyyaml first if missing: `pip install pyyaml`, it's already a transitive CI dependency so this is only needed for local validation)

- [ ] **Step 6: Run the test to verify it passes**

Run: `python3 -m pytest tests/test_release_pypi_workflow.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add .github/workflows/release-pypi.yml tests/test_release_pypi_workflow.py
git commit -m "fix: remove PYPI_PUBLISH toggle, add guard job before PyPI publish (gh:#5618)"
```

---

### Task 5: `resolve_max_semver_release_tag()` in `synlynk/upgrade.py`, used by `fetch_latest_remote_version` and `doctor.py`

**Files:**
- Modify: `synlynk/upgrade.py:223-264` (`fetch_latest_remote_version`)
- Modify: `synlynk/doctor.py:888-918` (`_hc_version_current`)
- Test: `tests/test_upgrade.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_upgrade.py`:

```python
def test_resolve_max_semver_release_tag_picks_highest_not_most_recent(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    list_output = (
        '[{"tagName":"v0.40.0","isDraft":false,"isPrerelease":false},'
        '{"tagName":"v0.39.7","isDraft":false,"isPrerelease":false}]'
    )

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "list"]:
            return subprocess.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() == "0.40.0"


def test_resolve_max_semver_release_tag_excludes_prereleases_and_drafts(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    list_output = (
        '[{"tagName":"v0.41.0-rc1","isDraft":false,"isPrerelease":true},'
        '{"tagName":"v0.41.0","isDraft":true,"isPrerelease":false},'
        '{"tagName":"v0.40.0","isDraft":false,"isPrerelease":false}]'
    )

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "release", "list"]:
            return subprocess.CompletedProcess(args, 0, stdout=list_output, stderr="")
        raise AssertionError(f"unexpected subprocess call: {args}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() == "0.40.0"


def test_resolve_max_semver_release_tag_returns_none_when_gh_fails(monkeypatch):
    import subprocess
    from synlynk.upgrade import resolve_max_semver_release_tag

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="not authenticated")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert resolve_max_semver_release_tag() is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_upgrade.py -k resolve_max_semver_release_tag -v`
Expected: all FAIL with `ImportError: cannot import name 'resolve_max_semver_release_tag'`

- [ ] **Step 3: Implement `resolve_max_semver_release_tag`**

Add to `synlynk/upgrade.py`, directly after `_ver_tuple` (line 59):

```python
def resolve_max_semver_release_tag(timeout: int = 5) -> Optional[str]:
    """Return the highest-semver non-draft, non-prerelease release tag.

    GitHub's /releases/latest endpoint returns the most-recently-published
    release, not the highest-semver one — a stale or out-of-order publish
    can hijack "latest" (gh:#5618). This lists all releases and resolves
    the max by parsed semver instead of trusting the API's own ordering.
    """
    try:
        result = subprocess.run(
            [
                "gh", "release", "list", "--limit", "100",
                "--json", "tagName,isDraft,isPrerelease",
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            return None
        releases = json.loads(result.stdout)
    except Exception:
        return None

    eligible = [
        r.get("tagName", "").lstrip("v")
        for r in releases
        if not r.get("isDraft") and not r.get("isPrerelease") and r.get("tagName")
    ]
    if not eligible:
        return None
    return max(eligible, key=_ver_tuple)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_upgrade.py -k resolve_max_semver_release_tag -v`
Expected: all PASS

- [ ] **Step 5: Wire into `fetch_latest_remote_version`**

In `synlynk/upgrade.py`, `fetch_latest_remote_version`'s current step 1 (lines ~226-238):

```python
    # 1. Try gh CLI
    try:
        result = subprocess.run(
            ["gh", "api", "repos/nikhilsoman/synlynk/releases/latest", "--jq", ".tag_name"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode == 0:
            tag = result.stdout.strip().lstrip("v")
            if tag:
                return tag
    except Exception:
        pass
```

Replace with:

```python
    # 1. Try gh CLI, resolving by max semver rather than trusting /releases/latest (gh:#5618)
    tag = resolve_max_semver_release_tag(timeout=timeout)
    if tag:
        return tag
```

- [ ] **Step 6: Add a regression test pinning this wiring**

```python
def test_fetch_latest_remote_version_uses_max_semver_resolver(monkeypatch):
    import synlynk.upgrade as upgrade_mod

    monkeypatch.setattr(upgrade_mod, "resolve_max_semver_release_tag", lambda timeout=5: "0.40.0")
    assert upgrade_mod.fetch_latest_remote_version() == "0.40.0"
```

- [ ] **Step 7: Run the full `test_upgrade.py` suite**

Run: `python3 -m pytest tests/test_upgrade.py -v`
Expected: all PASS

- [ ] **Step 8: Wire into `doctor.py::_hc_version_current`**

In `synlynk/doctor.py`, replace the current `_hc_version_current` body (lines 888-918):

```python
def _hc_version_current() -> HealthCheck:
    """Compares installed VERSION against latest GitHub release tag (best-effort, timeout 5s)."""
    url = "https://api.github.com/repos/nikhilsoman/synlynk/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"synlynk/{VERSION}"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
        latest_tag = data.get("tag_name", "").lstrip("v")
        if not latest_tag:
            return HealthCheck("version_current", "warn", "Could not parse latest release tag")
        if latest_tag == VERSION:
            return HealthCheck("version_current", "ok", f"synlynk {VERSION} is up to date")

        def _ver(s):
            try:
                return tuple(int(x) for x in s.split("."))
            except ValueError:
                return (0,)

        if _ver(latest_tag) > _ver(VERSION):
            return HealthCheck(
                "version_current",
                "warn",
                f"Update available: {VERSION} → {latest_tag}",
                fix="Run: synlynk upgrade",
            )
        return HealthCheck("version_current", "ok", f"synlynk {VERSION} (latest: {latest_tag})")
    except (urllib.error.URLError, OSError):
        return HealthCheck("version_current", "warn", "Version check skipped (offline or timeout)")
    except Exception:
        return HealthCheck("version_current", "warn", "Version check failed (unexpected error)")
```

with:

```python
def _hc_version_current() -> HealthCheck:
    """Compares installed VERSION against the highest-semver GitHub release tag (gh:#5618)."""
    try:
        from synlynk.upgrade import _ver_tuple, resolve_max_semver_release_tag

        latest_tag = resolve_max_semver_release_tag(timeout=5)
        if not latest_tag:
            return HealthCheck("version_current", "warn", "Version check skipped (offline or timeout)")
        if latest_tag == VERSION:
            return HealthCheck("version_current", "ok", f"synlynk {VERSION} is up to date")
        if _ver_tuple(latest_tag) > _ver_tuple(VERSION):
            return HealthCheck(
                "version_current",
                "warn",
                f"Update available: {VERSION} → {latest_tag}",
                fix="Run: synlynk upgrade",
            )
        return HealthCheck("version_current", "ok", f"synlynk {VERSION} (latest: {latest_tag})")
    except Exception:
        return HealthCheck("version_current", "warn", "Version check failed (unexpected error)")
```

- [ ] **Step 9: Check for now-unused imports in `doctor.py`**

Run: `grep -n "^import urllib\|urllib\." synlynk/doctor.py | head -20` — if `urllib` is still used elsewhere in the file (expected: yes, other health checks), leave the import. Do not remove it speculatively.

- [ ] **Step 10: Write a `doctor.py` regression test**

Find or create `tests/test_doctor.py`'s existing `_hc_version_current` test (search `grep -n "_hc_version_current" tests/test_doctor.py`); if one exists asserting the old `/releases/latest` URL is hit, update it to instead monkeypatch `synlynk.upgrade.resolve_max_semver_release_tag`:

```python
def test_hc_version_current_uses_max_semver_resolver(monkeypatch):
    import synlynk.doctor as doctor_mod
    import synlynk.upgrade as upgrade_mod

    monkeypatch.setattr(upgrade_mod, "resolve_max_semver_release_tag", lambda timeout=5: "0.40.0")
    check = doctor_mod._hc_version_current()
    assert check.status in ("ok", "warn")
    assert "0.40.0" in check.message
```

If no `tests/test_doctor.py` exists, create it with just this one test and the necessary imports (`from synlynk.doctor import HealthCheck` is not required for this test since we only inspect `.status`/`.message`).

- [ ] **Step 11: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_upgrade.py tests/test_doctor.py -v`
Expected: all PASS

- [ ] **Step 12: Commit**

```bash
git add synlynk/upgrade.py synlynk/doctor.py tests/test_upgrade.py tests/test_doctor.py
git commit -m "fix: resolve latest release by max semver, not /releases/latest (gh:#5618)"
```

---

### Task 6: `release_json` README sync check

**Files:**
- Modify: `synlynk/release_readme.py` (add `import json`, extend `WAIVABLE_CHECKS`, extend `validate_readme_for_release`, extend `format_readme_check_report`)
- Test: `tests/test_release_checklist.py` (or `tests/test_release.py` — whichever already imports `validate_readme_for_release`; follow its existing fixture style)

- [ ] **Step 1: Confirm which test file to extend**

Run: `grep -n "^def test_\|^import\|^from" tests/test_release.py | head -30` — use whichever of `tests/test_release.py` / `tests/test_release_checklist.py` already has a `tmp_path`-based repo-root fixture building README.md + VERSION for `validate_readme_for_release`; add the new tests there, following its exact existing setup helper.

- [ ] **Step 2: Write the failing tests**

```python
def test_validate_readme_for_release_flags_missing_release_json(tmp_path):
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    findings = validate_readme_for_release(str(tmp_path), "1.0.0")
    assert any(f.check == "release_json" for f in findings)
    assert any("missing" in f.message for f in findings if f.check == "release_json")


def test_validate_readme_for_release_flags_release_json_version_mismatch(tmp_path):
    import json
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    website_data_dir = tmp_path / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": "0.9.0"}))
    findings = validate_readme_for_release(str(tmp_path), "1.0.0")
    release_json_findings = [f for f in findings if f.check == "release_json"]
    assert len(release_json_findings) == 1
    assert "0.9.0" in release_json_findings[0].message


def test_validate_readme_for_release_passes_release_json_when_version_matches(tmp_path):
    import json
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    website_data_dir = tmp_path / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": "1.0.0"}))
    findings = validate_readme_for_release(str(tmp_path), "1.0.0")
    assert not any(f.check == "release_json" for f in findings)


def test_release_json_check_is_waivable():
    from synlynk.release_readme import WAIVABLE_CHECKS
    assert "release_json" in WAIVABLE_CHECKS
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_release.py -k release_json -v` (adjust file name per Step 1's finding)
Expected: all FAIL (`release_json` never appears in findings, not in `WAIVABLE_CHECKS`)

- [ ] **Step 4: Add `import json` and extend `WAIVABLE_CHECKS`**

In `synlynk/release_readme.py`, add `import json` to the top-of-file import block (alongside the existing `import os`/`import re`/etc.). Change:

```python
WAIVABLE_CHECKS = frozenset(
    {"test_count", "hero", "install", "links", "commands"}
)
```

to:

```python
WAIVABLE_CHECKS = frozenset(
    {"test_count", "hero", "install", "links", "commands", "release_json"}
)
```

- [ ] **Step 5: Add the check logic to `validate_readme_for_release`**

Inside `validate_readme_for_release`, immediately before the `return _apply_waivers(findings, waivers)` line at the end of the function, add:

```python
    release_json_path = os.path.join(root, "website", "src", "_data", "release.json")
    if os.path.isfile(release_json_path):
        try:
            with open(release_json_path, "r", encoding="utf-8") as f:
                release_data = json.load(f)
            release_json_version = str(release_data.get("version", "")).lstrip("v")
        except Exception as exc:
            findings.append(
                ReadmeFinding(
                    "release_json",
                    f"could not parse website/src/_data/release.json: {exc}",
                )
            )
        else:
            if release_json_version != expected_version.lstrip("v"):
                findings.append(
                    ReadmeFinding(
                        "release_json",
                        f"website/src/_data/release.json version ({release_json_version!r}) "
                        f"does not match release version (v{expected_version.lstrip('v')})",
                    )
                )
    else:
        findings.append(
            ReadmeFinding(
                "release_json",
                "website/src/_data/release.json is missing — run "
                "`synlynk release-marketing sync` or `synlynk release` to regenerate it",
            )
        )
```

(Confirm the function's parameter is named `expected_version` by checking its `def validate_readme_for_release(...)` signature; if the local variable name differs, use the actual parameter name.)

- [ ] **Step 6: Extend `format_readme_check_report`'s labels**

In `synlynk/release_readme.py`'s `format_readme_check_report`, the `labels` tuple currently ends with `("commands", "shipped vs planned commands"),`. Add directly after it:

```python
        ("release_json", "website release.json sync"),
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_release.py -k release_json -v`
Expected: all PASS

- [ ] **Step 8: Run the full README-check test suite for regressions**

Run: `python3 -m pytest tests/test_release.py tests/test_release_checklist.py tests/test_release_docs_pr_mode.py tests/test_agent_cli.py -v`
Expected: all PASS

- [ ] **Step 9: Commit**

```bash
git add synlynk/release_readme.py tests/test_release.py
git commit -m "feat: add release_json README sync check (gh:#5647/§4)"
```

---

### Task 7: Full-suite verification, `--check-docs` smoke test, and PR

**Files:** none new — verification only.

- [ ] **Step 1: Run the full test suite**

Run: `python3 -m pytest -q`
Expected: all PASS, 0 failures

- [ ] **Step 2: Smoke-test `synlynk release --check-docs` end to end**

Run: `python3 bin/synlynk.py release --dry-run --check-docs` from the repo root (or `synlynk release --dry-run --check-docs` if installed). Confirm the printed README checklist includes a `website release.json sync` line and does not crash.

- [ ] **Step 3: Push and open PR**

```bash
git push -u origin chore/release-framework-spec
gh pr create --title "fix: release pipeline + CI tag guard, remove PYPI_PUBLISH toggle (gh:#5618)" --body "$(cat <<'EOF'
## Summary
- `create_and_push_git_tag` refuses to tag a commit that already carries a different v*-tag, and embeds a `synlynk-release: <sha>` provenance marker in every tag annotation.
- `publish_github_release` now self-heals GitHub's "latest" flag onto the true max-semver release via a new `reconcile_latest_release()`.
- New standalone `scripts/release_guard.py`, wired into `.github/workflows/release-pypi.yml` as a `guard` job that `pypi-publish` depends on; it independently re-verifies the provenance marker, semver monotonicity, no-duplicate-commit, and VERSION-file match from a fresh CI checkout.
- `vars.PYPI_PUBLISH` toggle fully removed — CI unconditionally owns PyPI publish behind the new guard, closing the 9-tags-never-published gap from the original gh:#5618 investigation.
- `synlynk upgrade` / `synlynk doctor` no longer trust GitHub's `/releases/latest` directly — both resolve the highest-semver non-prerelease release via a new `resolve_max_semver_release_tag()`.
- New `release_json` README-sync check validates `website/src/_data/release.json`'s version against the release being cut.

Part 2/3 of the release-versioning-framework rollout, gh:#5647 §4.

## Test plan
- [ ] `pytest tests/test_release_sop.py tests/test_release_guard.py tests/test_release_pypi_workflow.py tests/test_upgrade.py tests/test_doctor.py tests/test_release.py -q`
- [ ] `pytest -q` (full suite)
- [ ] `synlynk release --dry-run --check-docs` smoke test
EOF
)"
```

---

## Self-Review Notes

- **Spec coverage:** §4's requirements — one-tag-per-commit guard, provenance marker, CI-side re-verification, removal of the silent-skip `PYPI_PUBLISH` toggle, max-semver "latest" resolution (both at publish time and at consumption time in `upgrade`/`doctor`), and `release.json` sync — are covered by Tasks 1-6 respectively.
- **Placeholder scan:** none found — all steps show complete code; Task 6 Step 1/Task 1 Step 1 ask the executor to confirm an exact pre-existing file/fixture name via `grep` rather than guessing, which is a verification step, not a placeholder.
- **Type consistency:** `create_and_push_git_tag`/`publish_github_release` signatures unchanged (still `-> tuple[bool, str]`); `reconcile_latest_release(repo_root: str = ".") -> tuple[bool, str]` matches its call site in Task 2 Step 5; `resolve_max_semver_release_tag(timeout: int = 5) -> Optional[str]` matches `_ver_tuple`'s existing signature style and its call sites in Tasks 5 Steps 5 and 8.
- **Consolidation note (resolved):** `cmd_release(auto_publish=True)` and `tpm_sweep.py::check_and_trigger_post_release` both already call the *same* `create_and_push_git_tag`/`publish_github_release` primitives in `release_sop.py` — there is no duplicate tag/publish logic to consolidate, only duplicate orchestration sequencing across two callers, which both benefit automatically from Tasks 1-2's fixes with no further changes needed.
