"""Every shipped domain pack must validate and load as a builtin."""
import json
from pathlib import Path

import pytest

from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domain_pack_schema import validate_pack_dict
from synlynk.domain_packs import list_domain_packs

_REPO = Path(__file__).resolve().parents[1]


def _bundled_pack_ids():
    ids = set(list_domain_packs())
    ids.update(path.stem for path in (_REPO / "synlynk" / "packs").glob("*.json"))
    return sorted(ids)


def _raw_pack(domain_id: str) -> dict:
    for directory in ("domain_packs", "packs"):
        path = _REPO / "synlynk" / directory / f"{domain_id}.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise AssertionError(f"no bundled pack file for {domain_id}")


@pytest.mark.parametrize("domain_id", _bundled_pack_ids())
def test_bundled_pack_validates_and_loads(domain_id):
    pack = validate_pack_dict(_raw_pack(domain_id))
    loaded = load_builtin_pack(domain_id)
    assert loaded is not None
    assert loaded.domain == pack.domain
    assert loaded.schema_version == pack.schema_version
    assert loaded.version == pack.version
