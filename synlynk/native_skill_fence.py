"""Pilot fence card for the native skill pack.

Codex must carry this card. Other harnesses are reported and do not fail.
"""

_PHASES = (
    ("ideate", "setting-up-synlynk"),
    ("build", "dispatching-work"),
    ("operate", "using-capability-and-cost"),
    ("sustain", "systematic-debugging"),
)


def managed_fence_text() -> str:
    """Return the managed fence block the skill pack must contain."""
    phase_lines = "\n".join(f"- {phase}: {skill}" for phase, skill in _PHASES)
    return (
        "<!-- synlynk:native-skill-fence -->\n"
        "## Native skill fence\n"
        "Load skills/synlynk/using-synlynk before other skills.\n"
        "Codex follows this fence first.\n"
        f"{phase_lines}\n"
        "Do not commit to main.\n"
        "<!-- /synlynk:native-skill-fence -->\n"
    )


def adherence_check(harness: str, text: str) -> dict:
    """Check whether ``text`` contains the complete managed fence block.

    ``codex`` fails unless the entire managed block (including boundary markers)
    appears contiguously and in sequence. Every other harness stays ``ok`` and
    sets ``soft`` when the block is absent or malformed.
    """
    card = managed_fence_text()
    required = card.splitlines()
    lines = (text or "").splitlines()
    block_len = len(required)
    matched = any(
        lines[idx : idx + block_len] == required
        for idx in range(len(lines) - block_len + 1)
    )
    if matched:
        missing: list[str] = []
    else:
        present = set(lines)
        missing = [line for line in required if line not in present]
        if not missing:
            missing = [card.rstrip("\n")]
    if harness == "codex":
        return {"ok": not missing, "soft": False, "missing": missing, "harness": harness}
    return {"ok": True, "soft": bool(missing), "missing": missing, "harness": harness}
