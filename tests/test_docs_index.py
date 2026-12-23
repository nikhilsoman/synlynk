import subprocess

import pytest

from synlynk.cli import main


def _index_exit_code(*args):
    with pytest.raises(SystemExit) as exit_info:
        main(["docs", "index", *args])
    return exit_info.value.code


def _git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def _doc(root, path, header):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(header, encoding="utf-8")


def test_index_groups_and_sorts_scoped_documents(tmp_path, monkeypatch):
    _git(tmp_path, "init")
    monkeypatch.chdir(tmp_path)
    goal = "goal-1234abcd"
    _doc(tmp_path, "docs/superpowers/specs/z.md", f"---\nstatus: approved\ngoal: {goal}\n---\n")
    _doc(tmp_path, "docs/superpowers/specs/a.md", f"---\nstatus: APPROVED\ngoal: {goal}\n---\n")
    _doc(tmp_path, "docs/superpowers/plans/a.md", f"---\nstatus: proposed\ngoal: {goal}\n---\n")
    _doc(tmp_path, "docs/strategy/nested/a.md", "---\nstatus: implemented\n---\n")
    _doc(tmp_path, "project-docs/decisions/invalid.md", "---\nstatus: invalid\n---\n")
    _doc(tmp_path, "project-docs/decisions/missing.md", "# Missing header\n")
    _doc(tmp_path, "docs/blog/excluded.md", "# Excluded\n")

    assert _index_exit_code() == 0
    index = (tmp_path / "docs/INDEX.md").read_text()
    ordered = [
        f"## {goal}", "### approved", "superpowers/specs/a.md",
        "superpowers/specs/z.md", "### proposed", "superpowers/plans/a.md",
        "## No goal", "### implemented", "strategy/nested/a.md",
        "## Invalid or missing headers", "decisions/invalid.md", "Invalid status",
        "decisions/missing.md", "Missing status",
    ]
    positions = [index.index(value) for value in ordered]
    assert positions == sorted(positions)
    assert "excluded.md" not in index
    assert _index_exit_code() == 0
    assert (tmp_path / "docs/INDEX.md").read_text() == index


def test_check_compares_committed_index_without_writing(tmp_path, monkeypatch):
    _git(tmp_path, "init")
    monkeypatch.chdir(tmp_path)
    index = tmp_path / "docs/INDEX.md"
    assert _index_exit_code("--check") == 1
    assert not index.exists()
    assert _index_exit_code() == 0
    _git(tmp_path, "add", "docs/INDEX.md")
    _git(tmp_path, "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-m", "Add index")
    index.write_text("Local edit\n")
    assert _index_exit_code("--check") == 0
    _doc(tmp_path, "docs/strategy/new.md", "---\nstatus: proposed\n---\n")
    assert _index_exit_code("--check") == 1
    assert index.read_text() == "Local edit\n"


def test_index_displays_live_future_and_retired_statuses(tmp_path):
    from synlynk.docs_index import render_index

    _doc(tmp_path, "docs/strategy/a.md", "---\nstatus: live-intent\n---\n")
    _doc(tmp_path, "docs/strategy/b.md", "---\nstatus: future-intent\n---\n")
    _doc(tmp_path, "docs/strategy/c.md", "---\nstatus: retired\n---\n")
    index = render_index(tmp_path)
    assert "### live-intent" in index
    assert "### future-intent" in index
    assert "### retired" in index
    assert "## Invalid or missing headers" not in index


def test_valid_status_with_extra_fields_and_project_link(tmp_path):
    from synlynk.docs_index import render_index

    _doc(tmp_path, "project-docs/decisions/one.md", "---\nstatus: approved\ndecision_id: d1\ntopic: test\n---\n")
    index = render_index(tmp_path)
    assert "### approved" in index
    assert "(../project-docs/decisions/one.md)" in index
    assert "Unknown" in index
    assert "## Invalid or missing headers" not in index


def test_empty_index_has_no_empty_sections(tmp_path):
    from synlynk.docs_index import render_index

    index = render_index(tmp_path)
    assert "## No goal" not in index
    assert "## Invalid or missing headers" not in index


def test_check_handles_missing_git(tmp_path, monkeypatch, capsys):
    from synlynk.docs_index import cmd_docs_index

    def missing_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", missing_git)
    assert cmd_docs_index(tmp_path, check=True) == 1
    assert "git" in capsys.readouterr().err.lower()
