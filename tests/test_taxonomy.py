import synlynk.cli as synlynk_cli
import synlynk

synlynk.build_parser = synlynk_cli.build_parser

from synlynk import build_parser
from synlynk.taxonomy import (
    COMMAND_TAXONOMY,
    CORE_COMMANDS,
    EXPERIMENTAL_COMMANDS,
    PACK_COMMANDS,
    entries_for_tier,
    entries_up_to_tier,
    entries_for_help,
    format_tiered_help,
    get_entry,
    iter_leaf_commands,
)


REQUIRED_KEYS = {
    "command",
    "governs_stage",
    "maturity_tier",
    "prominence",
    "orientation_gateway",
    "audience",
    "trigger_phrases",
    "hook_event",
}
VALID_STAGES = {"goal", "open", "visualize", "execute", "release", "notify", "sustain"}
VALID_TIERS = {0, 1, 2, 3, "latent"}
VALID_PROMINENCE = {"primary", "secondary", None}
VALID_AUDIENCE = {"human", "pilot", "hook"}


def test_every_entry_has_required_keys():
    for entry in COMMAND_TAXONOMY:
        assert REQUIRED_KEYS <= entry.keys(), f"{entry.get('command')} missing keys"


def test_every_entry_has_valid_field_values():
    for entry in COMMAND_TAXONOMY:
        assert entry["governs_stage"] in VALID_STAGES, entry["command"]
        assert entry["maturity_tier"] in VALID_TIERS, entry["command"]
        assert entry["prominence"] in VALID_PROMINENCE, entry["command"]
        assert entry["audience"] in VALID_AUDIENCE, entry["command"]
        assert isinstance(entry["trigger_phrases"], list), entry["command"]
        if entry["audience"] != "human":
            assert entry["trigger_phrases"] == [], entry["command"]


def test_no_duplicate_commands():
    commands = [entry["command"] for entry in COMMAND_TAXONOMY]
    assert len(commands) == len(set(commands))


def test_get_entry_returns_matching_command():
    entry = get_entry("dispatch")
    assert entry["command"] == "dispatch"
    assert entry["governs_stage"] == "execute"


def test_entries_for_tier_filters_exact_matches():
    tier_1_commands = [entry["command"] for entry in entries_for_tier(1)]
    assert "goal create" in tier_1_commands
    assert "dispatch" not in tier_1_commands


def test_entries_up_to_tier_includes_lower_tiers_only():
    commands = [entry["command"] for entry in entries_up_to_tier(1)]
    assert "init" in commands
    assert "dispatch" not in commands
    assert "status" in commands
    assert "relay start" not in commands


def test_entries_up_to_tier_always_includes_orientation_gateway():
    from synlynk.taxonomy import COMMAND_TAXONOMY

    expected_gateways = {
        entry["command"] for entry in COMMAND_TAXONOMY if entry["orientation_gateway"]
    }
    commands = {entry["command"] for entry in entries_up_to_tier(-1)}
    assert commands == expected_gateways
    assert {"status", "watch", "viz"} <= commands
    assert "dispatch" not in commands


def test_tiered_help_uses_core_taxonomy_entries():
    commands = {entry["command"] for entry in entries_for_help()}
    assert commands == {"init", "scan", "dispatch", "jobs", "status", "doctor", "heal", "probe"}
    assert "workflow" in format_tiered_help("workflow").lower()
    assert "dispatch" not in {entry["command"] for entry in entries_for_help("workflow")}


def test_taxonomy_three_tiers_classification():
    assert CORE_COMMANDS == ("init", "scan", "dispatch", "jobs", "status", "doctor", "heal", "probe")
    assert "concierge" in EXPERIMENTAL_COMMANDS
    assert "addon" in EXPERIMENTAL_COMMANDS
    assert "media" in EXPERIMENTAL_COMMANDS
    assert "spike" in EXPERIMENTAL_COMMANDS
    assert "board" in EXPERIMENTAL_COMMANDS
    assert "gateway" in EXPERIMENTAL_COMMANDS
    assert "mesh" in EXPERIMENTAL_COMMANDS

    core_entries = entries_for_help("core")
    core_cmds = {entry["command"] for entry in core_entries}
    assert core_cmds == set(CORE_COMMANDS)

    op_entries = entries_for_help("operational")
    op_cmds = {entry["command"] for entry in op_entries}
    assert any("story" in c for c in op_cmds)
    assert any("pr" in c for c in op_cmds)
    assert any("relay" in c for c in op_cmds)
    for cmd in op_cmds:
        root = cmd.split()[0]
        assert root not in CORE_COMMANDS
        assert root not in EXPERIMENTAL_COMMANDS


def test_taxonomy_has_explicit_core_and_packs_split():
    assert set(CORE_COMMANDS).isdisjoint(PACK_COMMANDS)
    assert {"domain", "models", "pack"} <= set(PACK_COMMANDS)

    pack_entries = entries_for_help("packs")
    pack_roots = {entry["command"].split()[0] for entry in pack_entries}
    assert {"domain", "models", "pack"} <= pack_roots
    assert not pack_roots & set(CORE_COMMANDS)


def test_tiered_help_all_includes_every_taxonomy_entry():
    rendered = format_tiered_help(include_all=True)
    assert "All commands" in rendered
    for entry in COMMAND_TAXONOMY:
        assert entry["command"] in rendered


def test_taxonomy_matches_real_cli_surface():
    parser = build_parser()
    real_commands = set(iter_leaf_commands(parser))
    taxonomy_commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    missing_from_taxonomy = real_commands - taxonomy_commands
    stale_in_taxonomy = taxonomy_commands - real_commands
    assert not missing_from_taxonomy, (
        f"cli.py commands with no taxonomy entry: {missing_from_taxonomy}"
    )
    assert not stale_in_taxonomy, (
        f"taxonomy entries for commands no longer in cli.py: {stale_in_taxonomy}"
    )


def test_capability_introductions_are_one_line_and_parseable():
    import shlex
    from synlynk.taxonomy import CAPABILITY_INTRODUCTIONS, format_capability_introductions

    assert len(CAPABILITY_INTRODUCTIONS) >= 5
    parser = build_parser()
    lines = format_capability_introductions()
    assert len(lines) == len(CAPABILITY_INTRODUCTIONS)

    for cap, line in zip(CAPABILITY_INTRODUCTIONS, lines):
        assert {"name", "what", "when", "first_command"} <= cap.keys()
        assert "\n" not in line
        assert cap["name"] in line
        assert cap["what"] in line
        assert cap["when"] in line
        assert cap["first_command"] in line
        argv = shlex.split(cap["first_command"])
        assert argv[0] == "synlynk"
        parser.parse_args(argv[1:])
