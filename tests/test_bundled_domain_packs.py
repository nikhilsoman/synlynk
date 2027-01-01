"""Every shipped domain pack must validate and load as a builtin."""
import inspect
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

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


def _packaged_schema() -> dict:
    path = _REPO / "synlynk" / "schemas" / "domain-pack.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _validate_schema_node(instance, node_schema: dict, path: str = "$") -> None:
    expected_type = node_schema.get("type")
    if expected_type is not None:
        type_checks = {
            "object": lambda v: isinstance(v, dict),
            "string": lambda v: isinstance(v, str),
            "array": lambda v: isinstance(v, list),
            "boolean": lambda v: isinstance(v, bool),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        }
        checker = type_checks.get(expected_type)
        assert checker is not None, f"{path}: unsupported schema type {expected_type!r}"
        assert checker(instance), f"{path}: expected {expected_type}, got {type(instance).__name__}"

    if "enum" in node_schema:
        assert instance in node_schema["enum"], (
            f"{path}: value {instance!r} not in allowed enum {node_schema['enum']!r}"
        )

    if isinstance(instance, dict):
        for req in node_schema.get("required", ()):
            assert req in instance, f"{path}: missing required field {req!r}"

        props = node_schema.get("properties", {})
        for prop_name, prop_schema in props.items():
            if prop_name in instance:
                _validate_schema_node(instance[prop_name], prop_schema, f"{path}.{prop_name}")

        add_props = node_schema.get("additionalProperties")
        if isinstance(add_props, dict):
            for key, val in instance.items():
                if key not in props:
                    _validate_schema_node(val, add_props, f"{path}.{key}")

        if_schema = node_schema.get("if")
        if if_schema is not None:
            try:
                _validate_schema_node(instance, if_schema, path)
                if_matched = True
            except AssertionError:
                if_matched = False
            if if_matched and "then" in node_schema:
                _validate_schema_node(instance, node_schema["then"], path)
            elif not if_matched and "else" in node_schema:
                _validate_schema_node(instance, node_schema["else"], path)


def _validate_bundled_pack_manifest(domain_id: str, raw: dict, schema: dict, validator=validate_pack_dict):
    _validate_schema_node(raw, schema, path=domain_id)

    # mobile_applications is explicitly declared schema_version "4.0" (a graph-first
    # v4 guidebook pack); validate it against its intended v4 schema contract, while
    # hitchcock, rxcc, software, and software_generic must satisfy the v2 contract.
    # PM-approved scope exception: hitchcock, rxcc, software = v2 contract; mobile_applications = v4 contract (own schema).
    if domain_id == "mobile_applications":
        assert raw.get("schema_version") == "4.0", (
            f"{domain_id}: expected schema_version '4.0', got {raw.get('schema_version')!r}"
        )
        pack = validator(raw)
        assert pack.schema_version == "4.0"
        assert pack.graph is not None, f"{domain_id}: expected v4 pack to define graph"
        assert pack.domain == raw.get("domain", domain_id)
        return pack

    v2_versions = tuple(schema["if"]["properties"]["schema_version"]["enum"])
    assert raw.get("schema_version") in v2_versions, (
        f"{domain_id}: expected v2 schema_version in {v2_versions!r}, got {raw.get('schema_version')!r}"
    )
    v2_schema = dict(schema)
    v2_schema["properties"] = {
        **schema["properties"],
        "schema_version": {"enum": list(v2_versions)},
    }
    v2_schema["required"] = list(dict.fromkeys([*schema["required"], *schema["then"]["required"]]))
    _validate_schema_node(raw, v2_schema, path=f"{domain_id}[v2]")

    pack = validator(raw)
    assert pack.schema_version in v2_versions
    assert pack.domain == raw.get("domain", domain_id)
    return pack


def test_required_domain_packs_are_bundled():
    ids = set(_bundled_pack_ids())
    missing = sorted({"hitchcock", "rxcc", "software"} - ids)
    assert missing == []


def test_mutated_software_pack_v4_without_v2_fields_is_rejected():
    schema = _packaged_schema()
    mutated_v4 = dict(_raw_pack("software"))
    mutated_v4["schema_version"] = "4.0"
    mutated_v4.pop("stacks", None)
    mutated_v4.pop("functions", None)

    # Raw validate_pack_dict accepts v4 manifests without stacks/functions.
    assert validate_pack_dict(mutated_v4).schema_version == "4.0"

    with pytest.raises(AssertionError):
        _validate_bundled_pack_manifest("software", mutated_v4, schema)

    # A v2 manifest missing v2-required stacks/functions must also fail schema validation.
    mutated_v2 = dict(_raw_pack("software"))
    mutated_v2.pop("stacks", None)
    mutated_v2.pop("functions", None)
    with pytest.raises(AssertionError):
        _validate_bundled_pack_manifest("software", mutated_v2, schema)


@pytest.mark.parametrize("domain_id", _bundled_pack_ids())
def test_bundled_pack_validates_and_loads(domain_id):
    pack = _validate_bundled_pack_manifest(domain_id, _raw_pack(domain_id), _packaged_schema())
    loaded = load_builtin_pack(domain_id)
    assert loaded is not None
    assert loaded.domain == pack.domain
    assert loaded.schema_version == pack.schema_version
    assert loaded.version == pack.version
    if domain_id == "mobile_applications":
        assert loaded.graph is not None


def test_built_wheel_contains_schema_and_loads_domain_packs(tmp_path):
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", str(tmp_path), str(_REPO)],
        check=True,
    )
    wheel, = tmp_path.glob("synlynk-*.whl")
    installed = tmp_path / "installed"
    with ZipFile(wheel) as archive:
        archive.extractall(installed)

    helper_src = "\n\n".join(
        [
            inspect.getsource(_validate_schema_node),
            inspect.getsource(_validate_bundled_pack_manifest),
        ]
    )
    wheel_script = f"""
import json
import sys
from importlib.resources import files

sys.path.insert(0, sys.argv[1])
from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domain_pack_schema import validate_pack_dict

{helper_src}

root = files("synlynk")
schema = json.loads(root.joinpath("schemas", "domain-pack.schema.json").read_text(encoding="utf-8"))
found = set(sys.argv[2:])
missing = sorted({{"hitchcock", "rxcc", "software"}} - found)
assert missing == [], missing
assert "mobile_applications" in found

software_raw = None
for domain_id in sys.argv[2:]:
    raw = None
    for folder in ("domain_packs", "packs"):
        candidate = root.joinpath(folder, f"{{domain_id}}.json")
        if candidate.is_file():
            raw = json.loads(candidate.read_text(encoding="utf-8"))
            break
    assert raw is not None, domain_id
    if domain_id == "software":
        software_raw = raw
    pack = _validate_bundled_pack_manifest(domain_id, raw, schema, validate_pack_dict)
    loaded = load_builtin_pack(domain_id)
    assert loaded is not None, domain_id
    assert loaded.domain == pack.domain
    assert loaded.schema_version == pack.schema_version
    if domain_id == "mobile_applications":
        assert loaded.graph is not None

mutated_software = dict(software_raw)
mutated_software["schema_version"] = "4.0"
mutated_software.pop("stacks", None)
mutated_software.pop("functions", None)
try:
    _validate_bundled_pack_manifest("software", mutated_software, schema, validate_pack_dict)
except AssertionError:
    pass
else:
    raise AssertionError("mutated v4 software pack unexpectedly passed wheel v2 contract")
"""

    subprocess.run(
        [sys.executable, "-I", "-c", wheel_script, str(installed), *_bundled_pack_ids()],
        cwd=tmp_path,
        check=True,
    )
