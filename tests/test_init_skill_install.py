"""T27: `synlynk init` copy-installs the native skill tree.

Install contract (docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md,
"Host compliance"; plan docs/superpowers/plans/2026-12-17-native-skill-plan-reconciliation.md T27):

- Copies, not symlinks, into ``.claude/skills/<skill>/`` and ``.agents/skills/<skill>/``.
- Each installed ``SKILL.md`` carries ``metadata.synlynk-installer: synlynk-init`` and
  ``metadata.synlynk-source-digest`` = sha256 of the source ``SKILL.md``.
- A stale copy carrying that provenance is refreshed; a foreign same-name skill is warned
  about and left untouched.
- No ``.github/skills/`` install path and no ``synlynk skills install`` command.
"""

import hashlib
import os

import synlynk
from synlynk import (
    SKILL_INSTALLER_ID,
    SKILL_INSTALL_DESTS,
    _skill_pack_source_dir,
    install_skill_pack,
)


def _source_skill_dirs():
    src = _skill_pack_source_dir()
    return sorted(p for p in src.iterdir() if (p / "SKILL.md").is_file())


def _frontmatter(text: str) -> str:
    assert text.startswith("---\n"), "SKILL.md must open with YAML frontmatter"
    return text.split("---\n", 2)[1]


def _body(text: str) -> str:
    return text.split("---\n", 2)[2]


def _provenance(text: str) -> dict:
    found = {}
    for line in _frontmatter(text).splitlines():
        stripped = line.strip()
        for key in ("synlynk-installer", "synlynk-source-digest"):
            if stripped.startswith(key + ":"):
                found[key] = stripped.split(":", 1)[1].strip().strip('"')
    return found


def test_source_tree_is_discoverable():
    src = _skill_pack_source_dir()
    assert src.is_dir(), f"expected skill pack source tree at {src}"
    assert _source_skill_dirs(), "skill pack source tree has no SKILL.md directories"


def test_install_copies_pack_into_both_host_trees(tmp_path):
    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    skills = _source_skill_dirs()
    assert result["installed"], "nothing reported installed"

    for dest in SKILL_INSTALL_DESTS:
        for skill in skills:
            installed = tmp_path / dest / skill.name / "SKILL.md"
            assert installed.is_file(), f"missing {installed}"
            assert not installed.is_symlink(), "copies, not symlinks"
            source_text = (skill / "SKILL.md").read_text()
            text = installed.read_text()
            # Body content is copied verbatim; only frontmatter gains provenance.
            assert _body(text) == _body(source_text)
            digest = hashlib.sha256((skill / "SKILL.md").read_bytes()).hexdigest()
            assert _provenance(text) == {
                "synlynk-installer": SKILL_INSTALLER_ID,
                "synlynk-source-digest": digest,
            }


def test_install_copies_reference_files(tmp_path):
    src = _skill_pack_source_dir()
    extras = [
        p for skill in _source_skill_dirs()
        for p in skill.rglob("*") if p.is_file() and p.name != "SKILL.md"
    ]
    install_skill_pack(repo_root=str(tmp_path), quiet=True)
    for extra in extras:
        rel = extra.relative_to(src)
        for dest in SKILL_INSTALL_DESTS:
            copied = tmp_path / dest / rel
            assert copied.is_file(), f"missing reference file {copied}"
            assert copied.read_bytes() == extra.read_bytes()


def test_install_is_idempotent_and_reports_unchanged(tmp_path):
    install_skill_pack(repo_root=str(tmp_path), quiet=True)
    second = install_skill_pack(repo_root=str(tmp_path), quiet=True)
    assert second["installed"] == []
    assert second["refreshed"] == []
    assert second["unchanged"], "a second install must report unchanged copies"


def test_install_refreshes_stale_synlynk_provenance_copy(tmp_path):
    skill = _source_skill_dirs()[0]
    target_dir = tmp_path / SKILL_INSTALL_DESTS[0] / skill.name
    target_dir.mkdir(parents=True)
    stale = target_dir / "SKILL.md"
    stale.write_text(
        "---\n"
        f"name: {skill.name}\n"
        "description: stale copy\n"
        "metadata:\n"
        f"  synlynk-installer: {SKILL_INSTALLER_ID}\n"
        "  synlynk-source-digest: deadbeef\n"
        "---\n\n# stale\n"
    )

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    text = stale.read_text()
    digest = hashlib.sha256((skill / "SKILL.md").read_bytes()).hexdigest()
    assert _provenance(text)["synlynk-source-digest"] == digest
    assert _body(text) == _body((skill / "SKILL.md").read_text())
    assert any(skill.name in entry for entry in result["refreshed"])


def test_install_preserves_foreign_same_name_skill(tmp_path, capsys):
    skill = _source_skill_dirs()[0]
    target_dir = tmp_path / SKILL_INSTALL_DESTS[0] / skill.name
    target_dir.mkdir(parents=True)
    foreign = target_dir / "SKILL.md"
    foreign_text = (
        "---\n"
        f"name: {skill.name}\n"
        "description: a foreign skill from another pack\n"
        "---\n\n# foreign\n"
    )
    foreign.write_text(foreign_text)

    result = install_skill_pack(repo_root=str(tmp_path), quiet=False)

    assert foreign.read_text() == foreign_text, "foreign skill must not be overwritten"
    assert any(skill.name in entry for entry in result["skipped_foreign"])
    assert skill.name in capsys.readouterr().out
    # The other host tree still receives the skill.
    assert (tmp_path / SKILL_INSTALL_DESTS[1] / skill.name / "SKILL.md").is_file()


def test_install_never_writes_github_skills_path(tmp_path):
    install_skill_pack(repo_root=str(tmp_path), quiet=True)
    assert not (tmp_path / ".github" / "skills").exists()


def test_install_no_ops_when_source_tree_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(
        synlynk, "_skill_pack_source_dir", lambda: tmp_path / "nonexistent" / "skills"
    )
    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)
    assert result == {
        "installed": [],
        "refreshed": [],
        "unchanged": [],
        "skipped_foreign": [],
    }
    assert not (tmp_path / ".claude").exists()


def test_no_skills_install_subcommand():
    from synlynk.taxonomy import COMMAND_TAXONOMY

    assert not any(
        str(name).startswith("skills") for name in COMMAND_TAXONOMY
    ), "T27 must not add a `synlynk skills install` command"


def test_init_installs_skill_pack_into_temp_home(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()

    synlynk.init(non_interactive=True, quiet=True)

    skill = _source_skill_dirs()[0].name
    for dest in SKILL_INSTALL_DESTS:
        assert os.path.isfile(os.path.join(dest, skill, "SKILL.md"))
    assert not os.path.exists(os.path.join(".github", "skills"))
