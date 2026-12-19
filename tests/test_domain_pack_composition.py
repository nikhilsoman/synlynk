import hashlib
import json
import os
from pathlib import Path
import socket

import pytest

from synlynk.domain_pack_schema import estimate_pack_tokens, validate_pack_dict
from synlynk.domaingraph import compile_domain_graph
from synlynk.pack import _enrich_domain_graph, extract_domain_context_slice


FIXTURES = Path(__file__).parent / "fixtures/domain_packs/composition"
REFERENCE = Path(__file__).parents[1] / "synlynk/packs/mobile_applications.json"
PREFIX = "software_technology/"


def digest(data):
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def pins(*artifacts):
    return [
        {
            "id": data.get("id", f"{data['industry']}/{data['domain']}"),
            "version": data["version"],
            "sha256": digest(data),
        }
        for data in artifacts
    ]


@pytest.fixture
def artifacts():
    from synlynk.domain_pack_schema import validate_pack_dict

    core = json.loads((FIXTURES / "core.json").read_text())
    ref_raw = json.loads(REFERENCE.read_text())
    ref = validate_pack_dict(ref_raw).to_v3_dict() if ref_raw.get("schema_version") == "4.0" else ref_raw
    overlay = json.loads((FIXTURES / "overlay.json").read_text())
    return core, ref, overlay


def test_compose_local_pins(artifacts, tmp_path, monkeypatch):
    from synlynk.domain_pack_composition import compose

    def no_network(*args, **kwargs):
        pytest.fail("composition attempted network access")

    monkeypatch.setattr(socket, "socket", no_network)
    core, reference, overlay = artifacts
    core["description"] = "caf\u00e9\nrelease"
    source = tmp_path / "core.json"
    source.write_bytes(json.dumps(
        dict(core, description="caf\u00e9\r\nrelease"), indent=2, ensure_ascii=False
    ).replace("\n", "\r\n").encode())
    lock = pins(*artifacts)
    result = compose(source, reference, overlay, lock)
    assert json.loads(result.to_bytes())["lock"] == lock
    task = result.pack.functions["deployment"].workflows["release"].tasks["verify_deployment"]
    assert task.tools == ["second", "first"]


def test_diamond_order_and_stable_graphs(artifacts, tmp_path):
    from synlynk.domain_pack_composition import compose

    core, reference, overlay = artifacts
    left = dict(core, domain="alpha", interfaces={}, requires=[{"id": PREFIX + "core", "range": "^1.0.0"}])
    right = dict(left, domain="beta")
    reference["requires"] = [{"id": PREFIX + name, "range": "~1.0.0"} for name in ("beta", "alpha")]
    reference["interfaces"] = {"delivery": {"owner": PREFIX + "core", "version": "1.2.0"}}
    lock = pins(core, left, right, reference, overlay)
    outputs = []
    for index, inputs in enumerate(((right, core, left), (left, core, right))):
        root = tmp_path / str(index)
        root.mkdir()
        sources = []
        for number, data in enumerate(inputs):
            path = root / f".input-{number}.json"
            path.write_text(json.dumps(data, sort_keys=bool(index)))
            os.utime(path, (100 + index, 100 + index))
            sources.append(path)
        files = {"build.gradle.kts": "", "README.md": "# Work\n"}
        for name in sorted(files, reverse=bool(index)):
            path = root / name
            path.write_text(files[name])
            os.utime(path, (200 + index, 200 + index))
        result = compose(sources, reference, overlay, lock[::-1] if index else lock)
        assert result.order == tuple(PREFIX + name for name in (
            "core", "alpha", "beta", "mobile_applications", "mobile_deployment",
        ))
        graph = compile_domain_graph(str(root), result)
        assert "build.gradle.kts" in graph["code_to_domain_index"]
        assert "verify_deployment" in graph["task_index"]
        outputs.append((result.to_bytes(), (root / ".synlynk/domaingraph.json").read_bytes()))
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize(("failure", "error"), [
    ("cycle", "DependencyCycleError"),
    ("missing", "MissingPinError"),
    ("version", "PinMismatchError"),
    ("digest", "PinMismatchError"),
    ("id", "CompositionError"),
    ("duplicate", "DuplicatePackError"),
    ("interface", "IncompatibleInterfaceError"),
    ("dependency-version", "IncompatibleInterfaceError"),
    ("artifact", "MissingPinError"),
    ("overlay", "OverlayCollisionError"),
])
def test_reject_invalid_composition(artifacts, failure, error):
    from synlynk import domain_pack_composition as composition

    core, reference, overlay = artifacts
    cores = [core]
    overlays = [overlay]
    if failure == "cycle":
        core["requires"] = [{"id": PREFIX + "mobile_applications", "range": "*"}]
        reference["requires"] = [{"id": PREFIX + "core", "range": "*"}]
    if failure == "interface":
        reference["interfaces"] = {"delivery": {"owner": PREFIX + "core", "version": "2.0.0"}}
    if failure == "dependency-version":
        reference["requires"] = [{"id": PREFIX + "core", "range": ">=1.0.0, <1.0.0"}]
    if failure == "overlay":
        overlays.append(dict(overlay, id=PREFIX + "other_deployment"))
    lock = pins(core, reference, *overlays)
    if failure == "missing":
        lock.pop(0)
    if failure == "artifact":
        cores.clear()
    if failure == "version":
        lock[0]["version"] = "^1.0.0"
    if failure == "digest":
        lock[0]["sha256"] = "0" * 64
    if failure == "id":
        core["domain"] = "invalid/id"
    if failure == "duplicate":
        cores.append(dict(core, description="different bytes"))
    with pytest.raises(getattr(composition, error)):
        composition.compose(cores, reference, overlays, lock)


def test_composed_slice_uses_overlay_guidance_and_caps_aggregate(artifacts, tmp_path):
    from synlynk.domain_pack_composition import compose

    core, reference, overlay = artifacts
    stack = reference["stacks"]["android_kotlin"]
    stack["competencies"][0]["rules"].extend(["Keep state stable. " * 40] * 30)
    result = compose(core, reference, overlay, pins(*artifacts))
    assert estimate_pack_tokens(result.pack) > 1500
    graph = compile_domain_graph(str(tmp_path), result)
    enriched = _enrich_domain_graph(graph, str(tmp_path))
    rendered = extract_domain_context_slice(enriched, "verify_deployment", max_tokens=3000)
    assert "Verify deployment" in rendered
    assert rendered.index("`second`") < rendered.index("`first`")
    assert "compose_state_hoisting" in rendered
    assert "[Context truncated to 1500 token budget]" in rendered
    assert len(rendered) <= 1500 * 4
    # Meter the rendered slice with the pack estimator, including JSON escaping.
    envelope = validate_pack_dict(dict(core, description=rendered))
    empty_envelope = validate_pack_dict(dict(core, description=""))
    assert estimate_pack_tokens(envelope) - estimate_pack_tokens(empty_envelope) <= 1500
