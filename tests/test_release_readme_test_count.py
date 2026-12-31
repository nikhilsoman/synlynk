import json
import subprocess

import pytest

from scripts.generate_command_docs import render_readme_section, render_reference_doc
from synlynk.cli import main
from synlynk.release_readme import sync_readme_for_release, validate_readme_for_release


def _init_check_docs_repo(root, stored_count: int = 41):
    (root / "VERSION").write_text("0.25.5\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [v0.25.5]\n- Test release entry\n", encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        '[project]\ndynamic = ["version"]\n\n'
        '[tool.setuptools.dynamic]\nversion = {file = ["VERSION"]}\n',
        encoding="utf-8",
    )
    (root / "docs" / "reference").mkdir(parents=True)
    (root / "docs" / "reference" / "commands.md").write_text(
        render_reference_doc(), encoding="utf-8"
    )
    (root / "website" / "src" / "_data").mkdir(parents=True)
    (root / "website" / "src" / "_data" / "release.json").write_text(
        json.dumps({"version": "0.25.5"}), encoding="utf-8"
    )
    (root / "README.md").write_text(
        f"""<img src="https://img.shields.io/badge/version-0.25.5-blue">

**v0.25.5:** Release integrity stabilization with generated test-count block.

<!-- test-count:start -->
{stored_count} tests collected.
<!-- test-count:end -->

```bash
curl -fsSL https://raw.githubusercontent.com/nikhilsoman/synlynk/main/install.sh | sh
```

"""
        + render_readme_section()
        + "\n",
        encoding="utf-8",
    )
    for args in (
        ["init", "-b", "main"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.com"],
        ["add", "."],
        ["commit", "-m", "base"],
        ["update-ref", "refs/remotes/origin/main", "HEAD"],
        ["switch", "-c", "feature"],
    ):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)
    with (root / "README.md").open("a", encoding="utf-8") as handle:
        handle.write("\nPR documentation touch.\n")
    subprocess.run(["git", "add", "README.md"], cwd=root, check=True, capture_output=True, text=True)
    subprocess.run(["git", "commit", "-m", "touch readme"], cwd=root, check=True, capture_output=True, text=True)


@pytest.mark.parametrize(
    "body",
    ["42 tests collected.", "41 tests collected.", "42 tests collected!"],
    ids=["matching", "stale-count", "edited-format"],
)
def test_check_docs_validates_generated_test_count(tmp_path, body):
    (tmp_path / "README.md").write_text(
        f"<!-- test-count:start -->\n{body}\n<!-- test-count:end -->\n"
    )
    findings = validate_readme_for_release(
        str(tmp_path), "1.0.0", collected_test_count=42, check_docs=True
    )
    assert any(f.check == "test_count" for f in findings) == (body != "42 tests collected.")


def test_pr_mode_stale_count_exits_zero_and_prints_informational_note(
    tmp_path, monkeypatch, capsys
):
    _init_check_docs_repo(tmp_path, stored_count=41)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setattr("synlynk.release_readme.collect_pytest_test_count", lambda _root: 42)

    main(["release", "--check-docs", "--pr-mode"])

    out = capsys.readouterr().out
    assert "41" in out
    assert "42" in out
    assert "note" in out.lower() or "informational" in out.lower()


def test_non_pr_mode_stale_count_still_fails(tmp_path, monkeypatch):
    _init_check_docs_repo(tmp_path, stored_count=41)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("synlynk.release_readme.collect_pytest_test_count", lambda _root: 42)

    with pytest.raises(SystemExit) as exc:
        main(["release", "--check-docs"])

    assert exc.value.code == 1


def test_pr_mode_still_rejects_edited_test_count_block_format(tmp_path):
    (tmp_path / "README.md").write_text(
        "<!-- test-count:start -->\n42 tests collected!\n<!-- test-count:end -->\n"
    )
    notes: list[str] = []
    findings = validate_readme_for_release(
        str(tmp_path), "1.0.0", collected_test_count=42, pr_mode=True, check_docs=True, notes=notes
    )
    assert any(f.check == "test_count" for f in findings)


@pytest.mark.parametrize("dry_run", [True, False])
def test_sync_regenerates_entire_test_count_block(tmp_path, dry_run):
    readme = tmp_path / "README.md"
    original = "Before\n<!-- test-count:start -->\nStale text\n<!-- test-count:end -->\nAfter\n"
    readme.write_text(original)
    expected = original.replace("Stale text", "42 tests collected.")

    result = sync_readme_for_release(str(tmp_path), "1.0.0", 42, dry_run=dry_run)

    if dry_run:
        assert result == expected
        assert readme.read_text() == original
    else:
        assert result is True
        assert readme.read_text() == expected
