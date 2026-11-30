"""Workspace-tailored ceremony seeding for onboarding.

Ceremonies are small, local skills.  Onboarding selects the applicable
catalog entries from the workspace stack and active roles, writes them below
``.synlynk/skills``, and declares them in the matching role charters.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from synlynk import charter_schema


@dataclass(frozen=True)
class Ceremony:
    name: str
    description: str
    roles: tuple[str, ...]
    steps: tuple[str, ...]
    stacks: tuple[str, ...] = ()


CEREMONY_CATALOG: tuple[Ceremony, ...] = (
    Ceremony(
        name="implementation-cycle",
        description="Implement an approved change with tests and a review-ready receipt.",
        roles=("dev", "builder"),
        steps=(
            "Read the approved specification and plan before editing.",
            "Write a focused failing test, then implement the smallest passing change.",
            "Run the affected tests and record the exact verification command.",
            "Prepare the branch for independent review; do not self-merge.",
        ),
    ),
    Ceremony(
        name="python-verification",
        description="Verify Python changes with focused pytest coverage and integration checks.",
        roles=("dev", "builder", "qa", "verifier"),
        stacks=("python", "django", "fastapi", "flask"),
        steps=(
            "Identify the smallest pytest file covering the changed behavior.",
            "Run that file with pytest -q and resolve every failure.",
            "Run the nearest integration test when shared behavior changed.",
            "Report the command, exit code, and test count in the handoff.",
        ),
    ),
    Ceremony(
        name="release-conductor",
        description="Coordinate an evidence-backed release through its governance gates.",
        roles=("pm", "tpm"),
        steps=(
            "Confirm the release scope and linked tracking issue.",
            "Collect implementation, test, review, and migration evidence.",
            "Check release policy and require the designated human gate when applicable.",
            "Publish the release status and update the parent tracking issue.",
        ),
    ),
    Ceremony(
        name="verification-gate",
        description="Independently verify a change and issue a merge-readiness verdict.",
        roles=("qa", "verifier"),
        steps=(
            "Read the governing specification and inspect the complete branch diff.",
            "Run the focused tests and the required integration gate.",
            "Check that the author and reviewer identities are independent.",
            "Approve only with direct evidence; otherwise report actionable findings.",
        ),
    ),
)


def _normalise(values: Iterable[str]) -> set[str]:
    return {str(value).strip().lower() for value in values if str(value).strip()}


def _applies(ceremony: Ceremony, roles: set[str], stack: set[str]) -> bool:
    if not roles.intersection(ceremony.roles):
        return False
    return not ceremony.stacks or bool(stack.intersection(ceremony.stacks))


def _render_skill(ceremony: Ceremony) -> str:
    checklist = "\n".join(
        f"{number}. {step}" for number, step in enumerate(ceremony.steps, start=1)
    )
    roles = ", ".join(f"`{role}`" for role in ceremony.roles)
    return (
        "---\n"
        f"name: {ceremony.name}\n"
        f"description: {ceremony.description}\n"
        "---\n\n"
        f"# {ceremony.name}\n\n"
        f"Bound roles: {roles}.\n\n"
        "## Checklist\n\n"
        f"{checklist}\n"
    )


def _bind_charter(charter_path: Path, skill_names: Iterable[str]) -> None:
    if not charter_path.is_file():
        return
    content = charter_path.read_text(encoding="utf-8")
    frontmatter, _ = charter_schema.split_frontmatter(content)
    parsed = charter_schema.parse_frontmatter(frontmatter) if frontmatter else {}
    existing = parsed.get("skills", [])
    skills = list(existing) if isinstance(existing, list) else []
    for name in skill_names:
        if name not in skills:
            skills.append(name)
    block = "skills:\n" + "".join(f"  - {name}\n" for name in skills)
    updated = charter_schema.set_frontmatter_block(content, "skills", block)
    if updated != content:
        charter_path.write_text(updated, encoding="utf-8")


def seed_workspace_ceremonies(
    repo_root: str | Path,
    *,
    stack: Iterable[str],
    roles: Iterable[str],
) -> dict[str, list[str]]:
    """Seed applicable canonical ceremonies and bind matching role charters.

    Existing skills and charter declarations are preserved. Re-running the
    function is deterministic and does not duplicate skill bindings.
    """
    root = Path(repo_root)
    normalised_stack = _normalise(stack)
    normalised_roles = _normalise(roles)
    selected = [
        ceremony
        for ceremony in CEREMONY_CATALOG
        if _applies(ceremony, normalised_roles, normalised_stack)
    ]

    skills_root = root / ".synlynk" / "skills"
    for ceremony in selected:
        skill_path = skills_root / ceremony.name / "SKILL.md"
        skill_path.parent.mkdir(parents=True, exist_ok=True)
        rendered = _render_skill(ceremony)
        if not skill_path.exists():
            skill_path.write_text(rendered, encoding="utf-8")

    agents_root = root / ".synlynk" / "agents"
    bound: dict[str, list[str]] = {}
    for role in sorted(normalised_roles):
        names = sorted(c.name for c in selected if role in c.roles)
        if not names:
            continue
        _bind_charter(agents_root / f"{role}.md", names)
        bound[role] = names

    return {"seeded": sorted(c.name for c in selected), "bound": bound}
