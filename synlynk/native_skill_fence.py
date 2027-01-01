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
    """Check whether ``text`` follows the managed fence.

    ``codex`` fails when any required line is absent. Every other harness
    stays ``ok`` and sets ``soft`` when the fence is incomplete.
    """
    card = managed_fence_text()
    required = [line for line in card.splitlines() if line and not line.startswith("<!--")]
    missing = [line for line in required if line not in (text or "")]
    if harness == "codex":
        return {"ok": not missing, "soft": False, "missing": missing, "harness": harness}
    return {"ok": True, "soft": bool(missing), "missing": missing, "harness": harness}
