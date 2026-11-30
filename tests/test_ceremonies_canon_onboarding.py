"""Workspace ceremony catalog integration with onboarding."""

from pathlib import Path

from synlynk.onboarding import seed_workspace_ceremonies
from synlynk.wizard import cmd_wizard_init


def _write_charter(root: Path, role: str) -> Path:
    path = root / ".synlynk" / "agents" / f"{role}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "schema_version: 1\n"
        f"role: {role}\n"
        "skills: []\n"
        "---\n\n"
        f"# {role}\n",
        encoding="utf-8",
    )
    return path


def test_seed_workspace_ceremonies_filters_by_stack_and_role(tmp_path):
    dev_charter = _write_charter(tmp_path, "dev")
    qa_charter = _write_charter(tmp_path, "qa")

    result = seed_workspace_ceremonies(
        tmp_path,
        stack=["Python", "FastAPI"],
        roles=["dev", "qa"],
    )

    assert result["seeded"] == [
        "implementation-cycle",
        "python-verification",
        "verification-gate",
    ]
    assert not (tmp_path / ".synlynk" / "skills" / "release-conductor").exists()
    for skill in result["seeded"]:
        skill_text = (
            tmp_path / ".synlynk" / "skills" / skill / "SKILL.md"
        ).read_text(encoding="utf-8")
        assert f"name: {skill}" in skill_text

    dev_text = dev_charter.read_text(encoding="utf-8")
    assert "  - implementation-cycle" in dev_text
    assert "  - python-verification" in dev_text
    assert "  - verification-gate" not in dev_text

    qa_text = qa_charter.read_text(encoding="utf-8")
    assert "  - verification-gate" in qa_text
    assert "  - python-verification" in qa_text
    assert "  - implementation-cycle" not in qa_text


def test_seed_workspace_ceremonies_is_idempotent(tmp_path):
    charter = _write_charter(tmp_path, "dev")

    first = seed_workspace_ceremonies(tmp_path, stack=["python"], roles=["dev"])
    second = seed_workspace_ceremonies(tmp_path, stack=["python"], roles=["dev"])

    assert first == second
    text = charter.read_text(encoding="utf-8")
    assert text.count("  - implementation-cycle") == 1
    assert text.count("  - python-verification") == 1


def test_seed_workspace_ceremonies_preserves_existing_skill_body(tmp_path):
    _write_charter(tmp_path, "dev")
    skill = tmp_path / ".synlynk" / "skills" / "implementation-cycle" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("human-tailored ceremony\n", encoding="utf-8")

    seed_workspace_ceremonies(tmp_path, stack=[], roles=["dev"])

    assert skill.read_text(encoding="utf-8") == "human-tailored ceremony\n"


def test_cmd_wizard_init_seeds_ceremonies_after_charters(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "synlynk.backlog.ingest_backlog",
        lambda **kwargs: {"ingested": 0, "fetched": 0, "duplicates": 0},
    )

    cmd_wizard_init(
        repo_dir=str(tmp_path),
        scan={
            "harnesses": [],
            "repos": [{"stack_labels": ["Python", "FastAPI"]}],
        },
        sync_github=False,
        non_interactive=True,
    )

    assert (
        tmp_path / ".synlynk" / "skills" / "python-verification" / "SKILL.md"
    ).is_file()
    dev_charter = (tmp_path / ".synlynk" / "agents" / "dev.md").read_text(
        encoding="utf-8"
    )
    assert "  - implementation-cycle" in dev_charter
    assert "  - python-verification" in dev_charter


def test_cmd_wizard_init_preserves_charters_and_uses_active_roles(tmp_path, monkeypatch):
    charter = _write_charter(tmp_path, "dev")
    charter.write_text(
        charter.read_text(encoding="utf-8") + "\nHuman-owned instructions.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "synlynk.backlog.ingest_backlog",
        lambda **kwargs: {"ingested": 0, "fetched": 0, "duplicates": 0},
    )

    cmd_wizard_init(
        repo_dir=str(tmp_path),
        scan={
            "harnesses": [],
            "repos": [{"stack_labels": ["Python"]}],
            "active_roles": ["dev"],
        },
        sync_github=False,
        non_interactive=True,
    )

    assert "Human-owned instructions." in charter.read_text(encoding="utf-8")
    assert not (tmp_path / ".synlynk" / "skills" / "release-conductor").exists()

