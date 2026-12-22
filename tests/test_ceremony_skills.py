"""Authoring invariants for ceremony skills in skills/ (gh:#3011).

Enforces the progressive-disclosure contract defined in
docs/superpowers/specs/2026-11-30-release-conductor-reference-ceremony-design.md
for skills that opt into the ceremony contract.
"""
import os
import re

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS_ROOT = os.path.join(REPO_ROOT, "skills")

SKILL_MD_MAX_LINES = 200
REFERENCE_MAX_LINES = 400
FRONTMATTER_MAX_CHARS = 1024

_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def _skill_dirs():
    if not os.path.isdir(SKILLS_ROOT):
        return []
    found = []
    for dirpath, _dirnames, filenames in os.walk(SKILLS_ROOT):
        if "SKILL.md" in filenames:
            found.append(dirpath)
    return sorted(found)


def _ids(paths):
    return [os.path.relpath(p, SKILLS_ROOT) for p in paths]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _parse_frontmatter(text):
    """Return (raw_frontmatter, fields) for a leading --- delimited block."""
    if not text.startswith("---\n"):
        return None, {}
    end = text.find("\n---\n", 3)
    if end == -1:
        return None, {}
    raw = text[4:end + 1]
    fields = {}
    for line in raw.splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return raw, fields


def _opts_into_ceremony(skill_dir):
    _, fields = _parse_frontmatter(_read(os.path.join(skill_dir, "SKILL.md")))
    return fields.get("ceremony-contract") == "v1"


SKILL_DIRS = [path for path in _skill_dirs() if _opts_into_ceremony(path)]


def test_release_conductor_opts_into_ceremony():
    assert os.path.join(SKILLS_ROOT, "synlynk", "release-conductor") in SKILL_DIRS


def _reference_files(skill_dir):
    ref_dir = os.path.join(skill_dir, "references")
    if not os.path.isdir(ref_dir):
        return []
    return sorted(
        os.path.join(ref_dir, name)
        for name in os.listdir(ref_dir)
        if name.endswith(".md")
    )


def _tree_files(skill_dir):
    return [os.path.join(skill_dir, "SKILL.md")] + _reference_files(skill_dir)


def _link_targets(text):
    targets = []
    for match in _MD_LINK_RE.finditer(text):
        target = match.group(1).strip()
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        targets.append(target.split("#", 1)[0])
    return [t for t in targets if t]


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_frontmatter_declares_name_and_description(skill_dir):
    raw, fields = _parse_frontmatter(_read(os.path.join(skill_dir, "SKILL.md")))
    assert raw is not None, "SKILL.md must open with a --- delimited YAML frontmatter block"
    assert "name" in fields, "frontmatter must declare name"
    assert fields.get("description"), "frontmatter must declare a non-empty description"
    assert len(raw) <= FRONTMATTER_MAX_CHARS, (
        f"frontmatter is {len(raw)} chars; the loader contract caps it at "
        f"{FRONTMATTER_MAX_CHARS}"
    )


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_name_is_kebab_case_and_matches_directory(skill_dir):
    _raw, fields = _parse_frontmatter(_read(os.path.join(skill_dir, "SKILL.md")))
    name = fields.get("name", "")
    assert _NAME_RE.match(name), f"name {name!r} must be kebab-case (letters, digits, hyphens)"
    assert name == os.path.basename(skill_dir), (
        f"name {name!r} must equal its directory {os.path.basename(skill_dir)!r} — "
        "the name is the invocation handle in a flat namespace"
    )


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_description_states_triggering_conditions(skill_dir):
    _raw, fields = _parse_frontmatter(_read(os.path.join(skill_dir, "SKILL.md")))
    description = fields.get("description", "")
    assert description.startswith("Use when"), (
        "description must start with 'Use when' and state triggering conditions; "
        "summarizing the process lets a harness skip loading the skill"
    )


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_skill_md_respects_tier_one_ceiling(skill_dir):
    path = os.path.join(skill_dir, "SKILL.md")
    lines = _read(path).splitlines()
    assert len(lines) <= SKILL_MD_MAX_LINES, (
        f"SKILL.md is {len(lines)} lines; tier 1 is capped at {SKILL_MD_MAX_LINES}. "
        "Move procedural detail into references/ so it loads on demand."
    )


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_references_respect_tier_two_ceiling(skill_dir):
    oversized = {}
    for path in _reference_files(skill_dir):
        count = len(_read(path).splitlines())
        if count > REFERENCE_MAX_LINES:
            oversized[os.path.basename(path)] = count
    assert not oversized, (
        f"reference files exceed the {REFERENCE_MAX_LINES}-line tier-2 cap: {oversized}"
    )


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_every_reference_is_linked_from_skill_md(skill_dir):
    skill_md = os.path.join(skill_dir, "SKILL.md")
    linked = {
        os.path.realpath(os.path.join(skill_dir, target))
        for target in _link_targets(_read(skill_md))
    }
    orphans = [
        os.path.relpath(path, skill_dir)
        for path in _reference_files(skill_dir)
        if os.path.realpath(path) not in linked
    ]
    assert not orphans, (
        f"reference files are never routed to from SKILL.md and will rot unseen: {orphans}"
    )


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_relative_links_resolve(skill_dir):
    dangling = []
    for path in _tree_files(skill_dir):
        base = os.path.dirname(path)
        for target in _link_targets(_read(path)):
            if not os.path.exists(os.path.join(base, target)):
                dangling.append((os.path.relpath(path, skill_dir), target))
    assert not dangling, f"links do not resolve: {dangling}"


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=_ids(SKILL_DIRS))
def test_documented_commands_are_shipped(skill_dir):
    from synlynk.release_readme import (
        _command_is_shipped,
        _extract_command_candidates,
        _taxonomy_commands,
    )

    shipped = _taxonomy_commands()
    unknown = []
    for path in _tree_files(skill_dir):
        for _line, command in _extract_command_candidates(_read(path)):
            if not _command_is_shipped(command, shipped):
                unknown.append((os.path.relpath(path, skill_dir), command))
    assert not unknown, (
        "ceremony documents commands that are not in the shipped command taxonomy "
        f"(mark the line planned if intentional): {unknown}"
    )
