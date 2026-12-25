"""T27: `synlynk init` copy-installs the native skill tree.

Install contract (docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md,
"Host compliance"; plan docs/superpowers/plans/2026-12-17-native-skill-plan-reconciliation.md T27):

- Copies, not symlinks, into ``.claude/skills/<skill>/`` and ``.agents/skills/<skill>/``.
- Each installed ``SKILL.md`` carries ``metadata.synlynk-installer: synlynk-init`` and
  ``metadata.synlynk-source-digest`` = sha256 covering SKILL.md and every reference file.
- A stale copy carrying that provenance is refreshed; a foreign same-name skill is warned
  about and left untouched.
- No ``.github/skills/`` install path and no ``synlynk skills install`` command.
- A symlinked source or destination path component is treated as untrustworthy and skipped,
  never followed.
- A pre-existing destination directory without synlynk provenance (and no in-progress
  install marker) is left alone, even when it has no SKILL.md of its own.
"""

import os
import shutil

import synlynk
from synlynk import (
    SKILL_INSTALLER_ID,
    SKILL_INSTALL_DESTS,
    _skill_pack_digest,
    _skill_pack_source_dir,
    install_skill_pack,
)


def _source_skill_dirs():
    src = _skill_pack_source_dir()
    return sorted(p for p in src.iterdir() if (p / "SKILL.md").is_file())


def _extras_for(skill):
    return sorted(
        (p.relative_to(skill), p)
        for p in skill.rglob("*")
        if p.is_file() and p != skill / "SKILL.md"
    )


def _expected_digest(skill):
    return _skill_pack_digest(skill / "SKILL.md", _extras_for(skill))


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


def _make_source_pack(tmp_path, skill_name="demo-skill", refs=None):
    """A synthetic one-skill pack tree, isolated from the repo's real skills/synlynk/."""
    pack_dir = tmp_path / "pack"
    skill_dir = pack_dir / skill_name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {skill_name}\n"
        "description: a synthetic skill for install_skill_pack tests\n"
        "---\n\n# demo\n"
    )
    for rel, content in (refs or {}).items():
        ref_path = skill_dir / rel
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_text(content)
    return pack_dir, skill_dir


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
            assert _provenance(text) == {
                "synlynk-installer": SKILL_INSTALLER_ID,
                "synlynk-source-digest": _expected_digest(skill),
            }


def test_install_copies_reference_files(tmp_path):
    src = _skill_pack_source_dir()
    extras = [
        p for skill in _source_skill_dirs()
        for p in skill.rglob("*") if p.is_file() and p.name != "SKILL.md"
    ]
    assert extras, "fixture assumption: at least one shipped skill has reference files"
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
    assert _provenance(text)["synlynk-source-digest"] == _expected_digest(skill)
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


# ── Freshness must cover the whole installed skill, not just SKILL.md ──────

def test_install_detects_reference_only_change(tmp_path, monkeypatch):
    pack_dir, skill_dir = _make_source_pack(
        tmp_path, refs={"reference.md": "reference v1\n"}
    )
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    first = install_skill_pack(repo_root=str(tmp_path), quiet=True)
    assert any("demo-skill" in e for e in first["installed"])

    # SKILL.md is untouched; only the reference file's source content changes.
    (skill_dir / "reference.md").write_text("reference v2\n")

    second = install_skill_pack(repo_root=str(tmp_path), quiet=True)
    assert any("demo-skill" in e for e in second["refreshed"]), (
        "a reference-only source change must not be reported unchanged"
    )
    for dest in SKILL_INSTALL_DESTS:
        copied = tmp_path / dest / "demo-skill" / "reference.md"
        assert copied.read_text() == "reference v2\n"


def test_install_restores_missing_reference_file(tmp_path, monkeypatch):
    pack_dir, skill_dir = _make_source_pack(
        tmp_path, refs={"reference.md": "reference v1\n"}
    )
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    install_skill_pack(repo_root=str(tmp_path), quiet=True)

    victim = tmp_path / SKILL_INSTALL_DESTS[0] / "demo-skill" / "reference.md"
    victim.unlink()
    assert not victim.exists()

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["refreshed"]), (
        "a missing reference file must not be reported unchanged"
    )
    assert victim.is_file()
    assert victim.read_text() == "reference v1\n"


def test_install_recovers_from_failed_copy(tmp_path, monkeypatch):
    pack_dir, skill_dir = _make_source_pack(
        tmp_path, refs={"a.md": "a-content\n", "b.md": "b-content\n"}
    )
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    expected_digest = _skill_pack_digest(skill_dir / "SKILL.md", _extras_for(skill_dir))

    # Simulate a prior run that crashed after writing the ownership marker
    # (with the real provenance our own code records) and copying only
    # "a.md", before copying "b.md" or writing SKILL.md.
    dest0 = SKILL_INSTALL_DESTS[0]
    target_dir = tmp_path / dest0 / "demo-skill"
    target_dir.mkdir(parents=True)
    (target_dir / ".synlynk-owned").write_text(
        f"{SKILL_INSTALLER_ID}\n{expected_digest}\n"
    )
    shutil.copyfile(skill_dir / "a.md", target_dir / "a.md")
    assert not (target_dir / "SKILL.md").exists()
    assert not (target_dir / "b.md").exists()

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["installed"])
    assert (target_dir / "SKILL.md").is_file()
    assert (target_dir / "b.md").read_text() == "b-content\n"
    assert _provenance(
        (target_dir / "SKILL.md").read_text()
    )["synlynk-source-digest"] == expected_digest


def test_install_treats_foreign_marker_as_foreign_not_recovery(tmp_path, monkeypatch):
    """A same-named `.synlynk-owned` file with no/foreign provenance must not
    be mistaken for an interrupted synlynk install -- including when the
    foreign directory also happens to contain a file sharing a name with one
    of the skill's own reference files, which a naive marker-presence check
    would overwrite."""
    pack_dir, skill_dir = _make_source_pack(
        tmp_path, refs={"a.md": "a-content\n"}
    )
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    dest0 = SKILL_INSTALL_DESTS[0]
    target_dir = tmp_path / dest0 / "demo-skill"
    target_dir.mkdir(parents=True)
    (target_dir / ".synlynk-owned").write_text("not ours")
    foreign_ref = target_dir / "a.md"
    foreign_ref.write_text("do not touch")

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["skipped_foreign"])
    assert foreign_ref.read_text() == "do not touch"
    assert (target_dir / ".synlynk-owned").read_text() == "not ours"
    assert not (target_dir / "SKILL.md").exists()
    # The other host tree, which had no pre-existing directory, still installs.
    assert (tmp_path / SKILL_INSTALL_DESTS[1] / "demo-skill" / "SKILL.md").is_file()


def test_install_repairs_corrupted_reference_bytes_even_with_matching_digest(
    tmp_path, monkeypatch
):
    """A truncated/corrupted installed file must not be reported unchanged
    merely because the recorded provenance digest still matches the source
    -- actual installed bytes have to be verified too."""
    pack_dir, skill_dir = _make_source_pack(
        tmp_path, refs={"a.md": "a-content\n"}
    )
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    install_skill_pack(repo_root=str(tmp_path), quiet=True)

    victim = tmp_path / SKILL_INSTALL_DESTS[0] / "demo-skill" / "a.md"
    victim.write_text("corrupted")
    assert victim.read_text() == "corrupted"

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["refreshed"]), (
        "corrupted installed bytes must force a refresh, not be reported unchanged"
    )
    assert victim.read_text() == "a-content\n"


def test_install_retry_after_injected_copy_failure_restores_reference(
    tmp_path, monkeypatch
):
    """If the real copy step raises partway through a refresh, a clean
    retry (no injected failure) must still end up byte-correct -- it must
    not be short-circuited as already "unchanged" by a half-written file."""
    pack_dir, skill_dir = _make_source_pack(
        tmp_path, refs={"a.md": "a-content\n", "b.md": "b-content\n"}
    )
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    install_skill_pack(repo_root=str(tmp_path), quiet=True)

    # Source changes, triggering a refresh on the next install.
    (skill_dir / "b.md").write_text("b-content-v2\n")

    real_copyfile = shutil.copyfile
    calls = {"b.md": 0}

    def flaky_copyfile(src, dst):
        if str(src).endswith("b.md"):
            calls["b.md"] += 1
            if calls["b.md"] <= 1:
                # Simulate a copy that fails partway, leaving a truncated file.
                with open(dst, "w") as fh:
                    fh.write("trunc")
                raise OSError("simulated repair-copy failure")
        return real_copyfile(src, dst)

    monkeypatch.setattr(shutil, "copyfile", flaky_copyfile)
    try:
        install_skill_pack(repo_root=str(tmp_path), quiet=True)
    except OSError:
        pass
    monkeypatch.setattr(shutil, "copyfile", real_copyfile)

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    victim = tmp_path / SKILL_INSTALL_DESTS[0] / "demo-skill" / "b.md"
    assert victim.read_text() == "b-content-v2\n", (
        "retry after an injected repair-copy failure must restore correct bytes"
    )
    assert any("demo-skill" in e for e in result["refreshed"] + result["installed"])


def test_install_skips_preexisting_foreign_directory_without_skill_md(tmp_path, monkeypatch):
    pack_dir, skill_dir = _make_source_pack(tmp_path)
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    dest0 = SKILL_INSTALL_DESTS[0]
    target_dir = tmp_path / dest0 / "demo-skill"
    target_dir.mkdir(parents=True)
    foreign_file = target_dir / "random.txt"
    foreign_file.write_text("do not touch")

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["skipped_foreign"])
    assert foreign_file.read_text() == "do not touch"
    assert not (target_dir / "SKILL.md").exists()
    # The other host tree, which had no pre-existing directory, still installs.
    assert (tmp_path / SKILL_INSTALL_DESTS[1] / "demo-skill" / "SKILL.md").is_file()


# ── Symlinked source/destination components must be rejected, not followed ─

def test_install_rejects_symlinked_source_reference_path(tmp_path, monkeypatch):
    pack_dir, skill_dir = _make_source_pack(tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("outside-pack-secret")
    (skill_dir / "leak.md").symlink_to(secret)
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["skipped_foreign"])
    for dest in SKILL_INSTALL_DESTS:
        assert not (tmp_path / dest / "demo-skill").exists(), (
            "a skill reached only through a symlinked source path must not be installed"
        )
    assert secret.read_text() == "outside-pack-secret"


def test_install_rejects_symlinked_source_reference_directory(tmp_path, monkeypatch):
    """A symlinked reference *directory* (not just a symlinked file) inside
    the source tree must be rejected too -- the earlier is_file()-first scan
    would silently skip a directory symlink instead of flagging it."""
    pack_dir, skill_dir = _make_source_pack(tmp_path)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (outside_dir / "secret.txt").write_text("outside-pack-secret")
    (skill_dir / "linked_dir").symlink_to(outside_dir)
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["skipped_foreign"])
    for dest in SKILL_INSTALL_DESTS:
        assert not (tmp_path / dest / "demo-skill").exists(), (
            "a skill with a symlinked reference directory must not be installed"
        )
    assert (outside_dir / "secret.txt").read_text() == "outside-pack-secret"


def test_install_rejects_dangling_symlink_in_source_tree(tmp_path, monkeypatch):
    """A dangling symlink (target doesn't exist) inside the source skill
    directory must be rejected, not silently dropped by an is_file()-first
    filter that treats it as simply absent."""
    pack_dir, skill_dir = _make_source_pack(tmp_path)
    (skill_dir / "dangling.md").symlink_to(tmp_path / "does-not-exist")
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["skipped_foreign"])
    for dest in SKILL_INSTALL_DESTS:
        assert not (tmp_path / dest / "demo-skill").exists(), (
            "a skill with a dangling source symlink must not be installed"
        )


def test_install_rejects_symlinked_destination_component(tmp_path, monkeypatch):
    pack_dir, skill_dir = _make_source_pack(tmp_path)
    monkeypatch.setattr(synlynk, "_skill_pack_source_dir", lambda: pack_dir)

    dest0 = SKILL_INSTALL_DESTS[0]
    outside_dir = tmp_path / "outside"
    (tmp_path / dest0).mkdir(parents=True)
    planted = tmp_path / dest0 / "demo-skill"
    planted.symlink_to(outside_dir)

    result = install_skill_pack(repo_root=str(tmp_path), quiet=True)

    assert any("demo-skill" in e for e in result["skipped_foreign"])
    assert planted.is_symlink(), "the planted symlink itself must be left alone"
    assert not outside_dir.exists(), "nothing should be written through the symlink"
    # The other host tree, unaffected by the planted symlink, still installs.
    assert (tmp_path / SKILL_INSTALL_DESTS[1] / "demo-skill" / "SKILL.md").is_file()
