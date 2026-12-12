import os
import sys
import subprocess
import pytest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from synlynk import cmd_release
from scripts.generate_command_docs import render_readme_section
from synlynk.release_readme import validate_readme_for_release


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


def test_cmd_release_auto_publish_commits_before_tagging_and_publishes_atomically(
    tmp_path, monkeypatch
):
    import sqlite3
    import synlynk as synlynk_init
    import synlynk.release_marketing as release_marketing
    import synlynk.release_sop as release_sop

    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=repo, check=True)
    (repo / "VERSION").write_text("0.10.0\n")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [v0.9.0]\n")
    _write_synced_readme(repo, "0.10.1")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "chore: baseline"], cwd=repo, check=True)
    subprocess.run(["git", "push", "-q", "-u", "origin", "HEAD"], cwd=repo, check=True)

    monkeypatch.chdir(repo)
    monkeypatch.setattr(synlynk_init.policy, "check_authority", lambda *a, **k: type("A", (), {"allowed": True})())
    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda: None)
    monkeypatch.setattr(
        release_marketing,
        "execute_release_ceremony",
        lambda **kwargs: type("Ceremony", (), {"ok": True, "errors": [], "docs_updated": [], "website_updated": False})(),
    )
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **k: (True, "mocked-gh"))
    monkeypatch.setattr(synlynk_init, "_mark_roadmap_arc_shipped", lambda *a, **k: None)
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE roadmap_arcs (version TEXT, release_anchor TEXT, status TEXT)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(synlynk_init, "_get_db", lambda: sqlite3.connect(db_path))

    cmd_release(version="0.10.1", auto_publish=True, role="pm")

    tag_commit = subprocess.run(
        ["git", "rev-parse", "v0.10.1^{commit}"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert tag_commit == head
    assert subprocess.run(["git", "show", "v0.10.1:VERSION"], cwd=repo, capture_output=True, text=True, check=True).stdout == "0.10.1\n"
    guard = subprocess.run(
        [sys.executable, str(Path(__file__).parent.parent / "scripts" / "release_guard.py"), "v0.10.1"],
        cwd=repo, capture_output=True, text=True,
    )
    assert guard.returncode == 0, guard.stdout + guard.stderr


def test_commit_release_files_does_not_add_hard_coded_codex_trailer(tmp_path):
    import synlynk as synlynk_init

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "VERSION").write_text("0.10.1\n")

    ok, _ = synlynk_init._commit_release_files(str(tmp_path), "0.10.1")

    assert ok is True
    message = subprocess.run(
        ["git", "log", "-1", "--format=%B"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "Co-Authored-By: Codex <noreply@openai.com>" not in message


def test_cmd_release_auto_publish_skips_publication_and_closeout_when_commit_fails(
    tmp_path, monkeypatch
):
    import synlynk as synlynk_init
    import synlynk.release_marketing as release_marketing
    import synlynk.release_sop as release_sop

    (tmp_path / "VERSION").write_text("0.10.0\n")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n")
    _write_synced_readme(tmp_path, "0.10.1")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(synlynk_init.policy, "check_authority", lambda *a, **k: type("A", (), {"allowed": True})())
    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda: None)
    monkeypatch.setattr(release_marketing, "execute_release_ceremony", lambda **k: type("C", (), {"ok": True, "errors": [], "docs_updated": [], "website_updated": False})())
    monkeypatch.setattr(synlynk_init, "_commit_release_files", lambda *a, **k: (False, "commit failed"))
    calls = []
    monkeypatch.setattr(release_sop, "create_and_push_git_tag", lambda *a, **k: calls.append("tag"))
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **k: calls.append("release"))
    monkeypatch.setattr(synlynk_init, "_mark_roadmap_arc_shipped", lambda *a, **k: calls.append("closeout"))

    cmd_release(version="0.10.1", auto_publish=True, role="pm")

    assert calls == []


@pytest.mark.parametrize("tag_ok,gh_ok,expected_closeout", [(False, True, False), (True, False, False)])
def test_cmd_release_auto_publish_fails_closed_before_roadmap_closeout(
    tmp_path, monkeypatch, tag_ok, gh_ok, expected_closeout
):
    import synlynk as synlynk_init
    import synlynk.release_marketing as release_marketing
    import synlynk.release_sop as release_sop

    (tmp_path / "VERSION").write_text("0.10.0\n")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n")
    _write_synced_readme(tmp_path, "0.10.1")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(synlynk_init.policy, "check_authority", lambda *a, **k: type("A", (), {"allowed": True})())
    monkeypatch.setattr(release_sop, "assert_release_publication_enabled", lambda: None)
    monkeypatch.setattr(release_marketing, "execute_release_ceremony", lambda **k: type("C", (), {"ok": True, "errors": [], "docs_updated": [], "website_updated": False})())
    monkeypatch.setattr(synlynk_init, "_commit_release_files", lambda *a, **k: (True, "commit"))
    monkeypatch.setattr(release_sop, "create_and_push_git_tag", lambda *a, **k: (tag_ok, "tag"))
    gh_calls = []
    monkeypatch.setattr(release_sop, "publish_github_release", lambda *a, **k: gh_calls.append(1) or (gh_ok, "gh"))
    closeout_calls = []
    monkeypatch.setattr(synlynk_init, "_mark_roadmap_arc_shipped", lambda *a, **k: closeout_calls.append(1))

    cmd_release(version="0.10.1", auto_publish=True, role="pm")

    assert gh_calls == ([] if not tag_ok else [1])
    assert closeout_calls == ([] if not expected_closeout else [1])
