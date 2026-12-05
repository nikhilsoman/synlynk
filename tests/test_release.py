import os
import sys
import subprocess
from types import SimpleNamespace
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from synlynk import cmd_release
from scripts.generate_command_docs import render_readme_section
from synlynk.release_readme import validate_readme_for_release


def _init_release_repo(tmp_path):
    repo = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    repo.mkdir()
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Release Test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "release@example.test"], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(remote)], check=True)
    (repo / "VERSION").write_text("1.2.3\n")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [v1.2.3] - 2026-12-01\n\n- Previous\n")
    _write_synced_readme(repo, "1.2.4")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "push", "-u", "origin", "main"], check=True, capture_output=True)
    return repo, remote


def _stub_release_dependencies(monkeypatch, events):
    import synlynk as synlynk_init
    import synlynk.policy as policy
    import synlynk.release_marketing as release_marketing
    import synlynk.release_readme as release_readme
    import synlynk.release_sop as release_sop

    monkeypatch.setattr(policy, "check_authority", lambda *args, **kwargs: SimpleNamespace(allowed=True))
    monkeypatch.setattr(release_readme, "validate_readme_for_release", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        release_marketing,
        "execute_release_ceremony",
        lambda **kwargs: SimpleNamespace(ok=True, errors=[], website_updated=False, docs_updated=[]),
    )
    monkeypatch.setattr(
        release_sop,
        "publish_github_release",
        lambda *args, **kwargs: events.append("publish") or (True, "published"),
    )
    monkeypatch.setattr(
        synlynk_init,
        "_mark_roadmap_arc_shipped",
        lambda version: events.append(("closeout", version)),
    )


def _write_synced_readme(root, version):
    import json
    website_data_dir = root / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True, exist_ok=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": version}))
    commands_md = root / "docs" / "reference" / "commands.md"
    commands_md.parent.mkdir(parents=True, exist_ok=True)
    from scripts.generate_command_docs import render_reference_doc

    commands_md.write_text(render_reference_doc())
    (root / "README.md").write_text(
        f"""<p align="center">
  <a href="https://github.com/nikhilsoman/synlynk"><img src="https://img.shields.io/badge/version-{version}-blue" alt="Version"></a>
</p>

**v{version}:** Named release summary for tests covering the README gate.

## Install

```bash
pipx install git+https://github.com/nikhilsoman/synlynk
python3 bin/synlynk.py --help
```

## Commands

{render_readme_section()}
"""
    )


def test_release_install_check_requires_pipx(tmp_path):
    (tmp_path / "README.md").write_text(
        """<p align="center">
  <a href="https://github.com/nikhilsoman/synlynk"><img src="https://img.shields.io/badge/version-0.14.0-blue" alt="Version"></a>
</p>

**v0.14.0:** A sufficiently long named release summary for the gate.

## Install

```bash
python3 bin/synlynk.py --help
```
"""
    )

    findings = validate_readme_for_release(str(tmp_path), "0.14.0", collected_test_count=0)

    install_findings = [item for item in findings if item.check == "install"]
    assert install_findings
    assert "pipx" in install_findings[0].message


def test_release_docs_check_rejects_stale_generated_command_reference(tmp_path):
    from synlynk.release_readme import validate_readme_for_release

    _write_synced_readme(tmp_path, "0.14.0")
    (tmp_path / "docs" / "reference" / "commands.md").write_text(
        "# Command Reference\n\nThis was edited by hand.\n"
    )

    findings = validate_readme_for_release(
        str(tmp_path), "0.14.0", collected_test_count=0
    )

    messages = [item.message for item in findings if item.check == "commands"]
    assert any("docs/reference/commands.md is stale" in message for message in messages)


def test_release_docs_check_rejects_missing_generated_command_reference(tmp_path):
    from synlynk.release_readme import validate_readme_for_release

    _write_synced_readme(tmp_path, "0.14.0")
    (tmp_path / "docs" / "reference" / "commands.md").unlink()

    findings = validate_readme_for_release(
        str(tmp_path), "0.14.0", collected_test_count=0
    )

    messages = [item.message for item in findings if item.check == "commands"]
    assert any("generated command reference is missing" in message for message in messages)


def test_cmd_release_refuses_when_role_not_authorized(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "VERSION").write_text("0.14.0")
    with pytest.raises(RuntimeError, match="not authorized"):
        cmd_release(dry_run=True, role="dev")

def test_cmd_release_dry_run_no_writes(tmp_path, monkeypatch):
    # Setup files
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")
    changelog_file = tmp_path / "CHANGELOG.md"
    changelog_file.write_text("# Changelog\n\n## [0.9.0] - 2026-06-01\n")
    blog_dir = tmp_path / "docs" / "blog"
    blog_dir.mkdir(parents=True)
    readme_file = blog_dir / "README.md"
    readme_file.write_text("## Per-PR Post Template\n```markdown\n---\ntitle: \"PR #N — <theme>\"\ndate: YYYY-MM-DD\nmerged: YYYY-MM-DD (or status: open)\n---\n```\n")

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")

    # Mock git calls
    def mock_check_output(cmd, **kwargs):
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)

    # Run release command in dry-run mode
    cmd_release(dry_run=True, role="pm")

    # Ensure no files were changed
    assert version_file.read_text().strip() == "0.10.0"
    assert "0.10.1" not in changelog_file.read_text()
    assert len(list(blog_dir.glob("*.md"))) == 1 # only README.md

def test_cmd_release_bumps_version(tmp_path, monkeypatch):
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")

    # Mock git calls
    def mock_check_output(cmd, **kwargs):
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)

    # Run release command
    cmd_release(dry_run=False, role="pm")

    # Ensure version file was bumped
    assert version_file.read_text().strip() == "0.10.1"

def test_cmd_release_writes_changelog(tmp_path, monkeypatch):
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")
    changelog_file = tmp_path / "CHANGELOG.md"
    changelog_file.write_text("# Changelog\n\n## [0.9.0] - 2026-06-01\n")

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")

    # Mock git calls to simulate some commits
    def mock_check_output(cmd, **kwargs):
        cmd_str = " ".join(cmd) if isinstance(cmd, list) else cmd
        if "describe" in cmd_str:
            return b"v0.9.0\n"
        elif "log" in cmd_str:
            return b"123456 feat: add release command\n789012 fix: resolve bug\n"
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)

    # Run release command
    cmd_release(dry_run=False, role="pm")

    changelog_content = changelog_file.read_text()
    assert "## [v0.10.1]" in changelog_content
    assert "### Added" in changelog_content
    assert "- feat: add release command" in changelog_content
    assert "### Fixed" in changelog_content
    assert "- fix: resolve bug" in changelog_content

def test_cmd_release_writes_blog_stub(tmp_path, monkeypatch):
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")
    blog_dir = tmp_path / "docs" / "blog"
    blog_dir.mkdir(parents=True)
    # Add a mock blog post to ensure NN sequence works
    (blog_dir / "05-pr12-v0.9.0.md").write_text("stub")

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")

    # Mock git calls
    def mock_check_output(cmd, **kwargs):
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)

    # Run release command
    cmd_release(dry_run=False, role="pm")

    # Expected next blog is 06-prTBD-v0.10.1.md
    expected_blog = blog_dir / "06-prTBD-v0.10.1.md"
    assert expected_blog.exists()
    assert "PR #TBD" in expected_blog.read_text()

def test_cmd_release_checklist_printed(tmp_path, monkeypatch, capsys):
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")
    blog_dir = tmp_path / "docs" / "blog"
    blog_dir.mkdir(parents=True)

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")

    # Mock git calls
    def mock_check_output(cmd, **kwargs):
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)

    # Run release command
    cmd_release(dry_run=False, role="pm")

    captured = capsys.readouterr()
    assert "synlynk release checklist for v0.10.1" in captured.out
    assert "[x] VERSION bumped" in captured.out
    assert "[x] CHANGELOG entry written" in captured.out
    assert "Blog post stub: docs/blog/00-prTBD-v0.10.1.md" in captured.out
    assert "[x] README synchronized" in captured.out
    assert "[ ] git tag v0.10.1 && git push --tags" in captured.out

def test_cmd_release_minor_flag(tmp_path, monkeypatch):
    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n")

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.11.0")

    # Mock git calls
    def mock_check_output(cmd, **kwargs):
        return b""
    monkeypatch.setattr(subprocess, "check_output", mock_check_output)

    # Run release command with minor=True
    cmd_release(dry_run=False, minor=True, role="pm")

    # Ensure version bumped to 0.11.0
    assert version_file.read_text().strip() == "0.11.0"


def test_cmd_release_auto_publish_commits_release_before_tagging_in_isolated_repo(
    tmp_path, monkeypatch
):
    repo, remote = _init_release_repo(tmp_path)
    events = []
    _stub_release_dependencies(monkeypatch, events)
    monkeypatch.chdir(repo)

    cmd_release(version="1.2.4", role="pm", auto_publish=True)

    tag_commit = subprocess.check_output(
        ["git", "-C", str(repo), "rev-list", "-n", "1", "v1.2.4"], text=True
    ).strip()
    assert subprocess.check_output(
        ["git", "-C", str(repo), "show", f"{tag_commit}:VERSION"], text=True
    ) == "1.2.4\n"
    assert subprocess.check_output(
        ["git", "--git-dir", str(remote), "rev-list", "-n", "1", "v1.2.4"], text=True
    ).strip() == tag_commit
    assert subprocess.check_output(
        ["git", "-C", str(repo), "show", f"{tag_commit}^:VERSION"], text=True
    ) == "1.2.3\n"
    assert events == ["publish", ("closeout", "1.2.4")]


def test_auto_publish_refuses_dirty_worktree_before_modifying_release_files(tmp_path, monkeypatch):
    repo, _ = _init_release_repo(tmp_path)
    (repo / "unrelated.txt").write_text("user work")
    _stub_release_dependencies(monkeypatch, [])
    monkeypatch.chdir(repo)
    with pytest.raises(RuntimeError, match="clean"):
        cmd_release(version="1.2.4", role="pm", auto_publish=True)
    assert (repo / "VERSION").read_text() == "1.2.3\n"
    assert (repo / "unrelated.txt").read_text() == "user work"


def test_auto_publish_pushes_release_commit_to_remote_branch(tmp_path, monkeypatch):
    repo, remote = _init_release_repo(tmp_path)
    _stub_release_dependencies(monkeypatch, [])
    monkeypatch.chdir(repo)
    cmd_release(version="1.2.4", role="pm", auto_publish=True)
    branch_head = subprocess.check_output(
        ["git", "--git-dir", str(remote), "rev-parse", "refs/heads/main"], text=True
    ).strip()
    tag_head = subprocess.check_output(
        ["git", "--git-dir", str(remote), "rev-list", "-n", "1", "v1.2.4"], text=True
    ).strip()
    assert branch_head == tag_head


def test_auto_publish_stops_when_release_branch_push_fails(tmp_path, monkeypatch):
    repo, remote = _init_release_repo(tmp_path)
    events = []
    _stub_release_dependencies(monkeypatch, events)
    subprocess.run(["git", "-C", str(repo), "remote", "remove", "origin"], check=True)
    monkeypatch.chdir(repo)
    with pytest.raises(RuntimeError, match="branch push failed"):
        cmd_release(version="1.2.4", role="pm", auto_publish=True)
    assert events == []
    assert subprocess.run(["git", "--git-dir", str(remote), "rev-parse", "--verify", "refs/tags/v1.2.4"], capture_output=True).returncode != 0


def test_cmd_release_auto_publish_stops_before_publication_and_closeout_when_tag_fails(
    tmp_path, monkeypatch
):
    import synlynk.release_sop as release_sop

    repo, _ = _init_release_repo(tmp_path)
    events = []
    _stub_release_dependencies(monkeypatch, events)
    monkeypatch.setattr(
        release_sop,
        "create_and_push_git_tag",
        lambda *args, **kwargs: (False, "tag push failed"),
    )
    monkeypatch.chdir(repo)

    with pytest.raises(RuntimeError, match="tag push failed"):
        cmd_release(version="1.2.4", role="pm", auto_publish=True)

    assert events == []


def test_cmd_release_auto_publish_stops_before_closeout_when_github_release_fails(
    tmp_path, monkeypatch
):
    import synlynk.release_sop as release_sop

    repo, _ = _init_release_repo(tmp_path)
    events = []
    _stub_release_dependencies(monkeypatch, events)
    monkeypatch.setattr(
        release_sop,
        "publish_github_release",
        lambda *args, **kwargs: events.append("publish") or (False, "publication failed"),
    )
    monkeypatch.chdir(repo)

    with pytest.raises(RuntimeError, match="publication failed"):
        cmd_release(version="1.2.4", role="pm", auto_publish=True)

    assert events == ["publish"]


def test_validate_readme_for_release_flags_missing_release_json_in_docs_check(tmp_path):
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    findings = validate_readme_for_release(str(tmp_path), "1.0.0", check_docs=True)
    assert any(f.check == "release_json" for f in findings)
    release_json_finding = next(f for f in findings if f.check == "release_json")
    assert "missing" in release_json_finding.message
    assert "synlynk marketing ceremony" in release_json_finding.message
    assert "release-marketing" not in release_json_finding.message


def test_validate_readme_for_release_flags_release_json_version_mismatch_in_docs_check(tmp_path):
    import json
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    website_data_dir = tmp_path / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": "0.9.0"}))
    findings = validate_readme_for_release(str(tmp_path), "1.0.0", check_docs=True)
    release_json_findings = [f for f in findings if f.check == "release_json"]
    assert len(release_json_findings) == 1
    assert "0.9.0" in release_json_findings[0].message


def test_validate_readme_for_release_ignores_stale_release_json_during_cut(tmp_path):
    import json
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    website_data_dir = tmp_path / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": "0.9.0"}))

    findings = validate_readme_for_release(str(tmp_path), "1.0.0")

    assert not any(f.check == "release_json" for f in findings)


def test_validate_readme_for_release_passes_release_json_when_version_matches(tmp_path):
    import json
    from synlynk.release_readme import validate_readme_for_release

    (tmp_path / "README.md").write_text("# synlynk\n\n**v1.0.0:** first release\n")
    website_data_dir = tmp_path / "website" / "src" / "_data"
    website_data_dir.mkdir(parents=True)
    (website_data_dir / "release.json").write_text(json.dumps({"version": "1.0.0"}))
    findings = validate_readme_for_release(str(tmp_path), "1.0.0", check_docs=True)
    assert not any(f.check == "release_json" for f in findings)


def test_release_json_check_is_waivable():
    from synlynk.release_readme import WAIVABLE_CHECKS
    assert "release_json" in WAIVABLE_CHECKS


def test_cmd_release_auto_publish_blocked_before_file_or_external_side_effects(tmp_path, monkeypatch):
    import synlynk as synlynk_init
    import synlynk.release_marketing as release_marketing
    import synlynk.release_readme as release_readme
    import synlynk.release_sop as release_sop

    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n", encoding="utf-8")
    changelog_file = tmp_path / "CHANGELOG.md"
    original_changelog = "# Changelog\n\n## [0.9.0] - 2026-06-01\n"
    changelog_file.write_text(original_changelog, encoding="utf-8")
    blog_dir = tmp_path / "docs" / "blog"
    blog_dir.mkdir(parents=True)

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")

    side_effects = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: side_effects.append(("subprocess.run", a)),
    )
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda *a, **k: side_effects.append(("subprocess.check_output", a)) or b"",
    )
    monkeypatch.setattr(
        release_readme,
        "sync_readme_for_release",
        lambda *a, **k: side_effects.append(("sync_readme", a)),
    )
    monkeypatch.setattr(
        release_marketing,
        "execute_release_ceremony",
        lambda *a, **k: side_effects.append(("ceremony", a)),
    )
    monkeypatch.setattr(
        release_sop,
        "create_and_push_git_tag",
        lambda *a, **k: side_effects.append(("git_tag", a)) or (True, "ok"),
    )
    monkeypatch.setattr(
        release_sop,
        "publish_github_release",
        lambda *a, **k: side_effects.append(("gh_release", a)) or (True, "ok"),
    )
    monkeypatch.setattr(
        synlynk_init,
        "_mark_roadmap_arc_shipped",
        lambda *a, **k: side_effects.append(("mark_shipped", a)),
    )

    exc_cls = getattr(release_sop, "ReleasePublicationBlocked", RuntimeError)
    with pytest.raises(exc_cls, match="#5706") as exc_info:
        cmd_release(auto_publish=True, dry_run=False, role="pm")
    assert isinstance(exc_info.value, release_sop.ReleasePublicationBlocked)

    assert side_effects == []
    assert version_file.read_text(encoding="utf-8").strip() == "0.10.0"
    assert changelog_file.read_text(encoding="utf-8") == original_changelog
    assert list(blog_dir.glob("*.md")) == []


def test_cmd_release_auto_publish_dry_run_still_allowed(tmp_path, monkeypatch):
    import synlynk.release_sop as release_sop

    version_file = tmp_path / "VERSION"
    version_file.write_text("0.10.0\n", encoding="utf-8")
    changelog_file = tmp_path / "CHANGELOG.md"
    original_changelog = "# Changelog\n\n## [0.9.0] - 2026-06-01\n"
    changelog_file.write_text(original_changelog, encoding="utf-8")
    blog_dir = tmp_path / "docs" / "blog"
    blog_dir.mkdir(parents=True)

    monkeypatch.chdir(tmp_path)
    _write_synced_readme(tmp_path, "0.10.1")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: b"")

    pub_calls = []
    monkeypatch.setattr(
        release_sop,
        "create_and_push_git_tag",
        lambda *a, **k: pub_calls.append(("git_tag", a)) or (True, "ok"),
    )
    monkeypatch.setattr(
        release_sop,
        "publish_github_release",
        lambda *a, **k: pub_calls.append(("gh_release", a)) or (True, "ok"),
    )

    cmd_release(auto_publish=True, dry_run=True, role="pm")

    assert pub_calls == []
    assert version_file.read_text(encoding="utf-8").strip() == "0.10.0"
    assert changelog_file.read_text(encoding="utf-8") == original_changelog
    assert list(blog_dir.glob("*.md")) == []
