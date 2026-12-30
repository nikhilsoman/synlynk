"""Regenerates docs/reference/commands.md and README.md's command table
from synlynk.taxonomy.COMMAND_TAXONOMY. Run after any taxonomy change:

    python3 scripts/generate_command_docs.py
"""

import re
from pathlib import Path

from synlynk.taxonomy import COMMAND_TAXONOMY, entries_for_tier

TIER_LABELS = {
    0: "Tier 0 — First-Time Setup",
    1: "Tier 1 — Goal",
    2: "Tier 2 — Execute",
    3: "Tier 3 — Team / Enterprise",
    "latent": "Latent — Autopilot & Hooks Only",
}

README_START = "<!-- commands:start -->"
README_END = "<!-- commands:end -->"


def render_reference_doc() -> str:
    lines = ["# Command Reference", "",
             "Generated from `synlynk/taxonomy.py`. Do not edit by hand — run "
             "`python3 scripts/generate_command_docs.py`.", "",
             "Start with the [documentation hub](../README.md), the "
             "[10-minute quickstart](../quickstart.md), or a "
             "[task-oriented how-to](../how-to/README.md).", "",
             "See [safe-caller-construction.md](safe-caller-construction.md) for guidance on "
             "building dispatch task text programmatically.", ""]
    gateway = [e for e in COMMAND_TAXONOMY if e["orientation_gateway"]]
    lines.append("## Orientation gateway (always available)")
    lines.append("")
    for e in gateway:
        lines.append(f"- `{e['command']}` — {e['governs_stage']}")
    lines.append("")
    for tier in (0, 1, 2, 3, "latent"):
        entries = [e for e in entries_for_tier(tier) if not e["orientation_gateway"]]
        if not entries:
            continue
        lines.append(f"## {TIER_LABELS[tier]}")
        lines.append("")
        for e in entries:
            prom = f" ({e['prominence']})" if e["prominence"] else ""
            lines.append(f"- `{e['command']}`{prom} — {e['governs_stage']}")
            for option, description in e.get("options", {}).items():
                lines.append(f"  - `{option}`. {description}")
        lines.append("")
        if tier == 2:
            lines.extend([
                "### Resolve aged cleanup uncertainty", "",
                "Use `jobs cleanup-resolve` only when a job remains `cleanup_unverified` after",
                "its persisted cleanup deadline and an operator has independently accepted the",
                "risk that a descendant process may still be running:", "",
                "```shell",
                "synlynk jobs cleanup-resolve job-1234 \\",
                '  --accept-risk \\',
                '  --reason "host reboot independently confirmed"',
                "```", "",
                "The command rejects unknown jobs, missing acknowledgements, blank reasons, and",
                "requests made before `cleanup_deadline_at` (normally 300 seconds after an",
                "unverified cleanup). On success it appends the OS user, timestamp, and reason to",
                "the lifecycle audit, sets `process_state` to `cleanup_overridden`, and releases",
                "the job's capacity reservation atomically. This is an explicit risk override:",
                "it does not claim `stopped_verified` and does not change the independent effect",
                "state.", "",
            ])
    return "\n".join(lines).rstrip() + "\n"


def render_readme_section() -> str:
    lines = [README_START, ""]
    lines.append("**Start here:**")
    lines.append("")
    for e in COMMAND_TAXONOMY:
        if e["maturity_tier"] == 0 and (e["prominence"] == "primary" or e["orientation_gateway"]):
            lines.append(f"- `synlynk {e['command']}`")
    lines.append("")
    lines.append("Full command reference: [docs/reference/commands.md](docs/reference/commands.md)")
    lines.append("")
    lines.append(README_END)
    return "\n".join(lines)


def main(repo_root=None):
    root = Path(repo_root) if repo_root else Path.cwd()
    ref_dir = root / "docs" / "reference"
    ref_dir.mkdir(parents=True, exist_ok=True)
    (ref_dir / "commands.md").write_text(render_reference_doc(), encoding="utf-8")

    readme_path = root / "README.md"
    if readme_path.exists():
        readme = readme_path.read_text(encoding="utf-8")
        section = render_readme_section()
        pattern = re.compile(
            re.escape(README_START) + r".*?" + re.escape(README_END), re.DOTALL
        )
        if pattern.search(readme):
            readme = pattern.sub(section, readme)
            readme_path.write_text(readme, encoding="utf-8")
            print("Regenerated docs/reference/commands.md and README.md command section.")
        elif repo_root is not None:
            pass
        else:
            raise RuntimeError(
                f"README.md is missing {README_START}/{README_END} markers — "
                "add them once around the command section, then re-run this script"
            )
    else:
        if repo_root is None:
            print("Regenerated docs/reference/commands.md.")


if __name__ == "__main__":
    main()
