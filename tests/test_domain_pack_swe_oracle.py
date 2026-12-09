"""Regression oracle for the v2 generic software domain pack."""

import json
from pathlib import Path

from synlynk.domain_pack_schema import DomainPackV2, validate_pack_dict
from synlynk.domain_packs import get_suggested_tool_baseline


PACK_PATH = Path(__file__).parents[1] / "synlynk" / "packs" / "software_generic.json"


def test_software_generic_pack_validates_and_ports_swe_workflows():
    pack = validate_pack_dict(json.loads(PACK_PATH.read_text(encoding="utf-8")))

    assert isinstance(pack, DomainPackV2)
    assert pack.domain == "software_generic"
    assert set(pack.functions) == {"software_engineering"}

    tasks = pack.functions["software_engineering"].workflows["repository_change"].tasks
    assert set(tasks) == {"cli-plumbing", "refactor", "test", "implement"}
    assert tasks["cli-plumbing"].default_role == "dev"
    assert tasks["refactor"].default_role == "dev"
    assert tasks["test"].default_role == "qa"
    assert tasks["implement"].default_role == "dev"


def test_software_generic_toolbindings_match_legacy_swe_baseline():
    pack = validate_pack_dict(json.loads(PACK_PATH.read_text(encoding="utf-8")))
    tasks = pack.functions["software_engineering"].workflows["repository_change"].tasks

    legacy = {
        "cli-plumbing": get_suggested_tool_baseline("software", "creator", ["PROG"]),
        "refactor": get_suggested_tool_baseline("software", "creator", ["PROG"]),
        "test": get_suggested_tool_baseline("software", "inspector", ["TEST"]),
        "implement": get_suggested_tool_baseline("software", "creator", ["PROG"]),
    }

    for task_id, bindings in legacy.items():
        assert tasks[task_id].tools == [binding["tool_id"] for binding in bindings]
