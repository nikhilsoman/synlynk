"""Offline drift inspection and reviewed replacements for domain packs."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

from synlynk import domain_pack_activation as gate
from synlynk.domain_pack_composition import (
    ComposedPack, _read, _version_key, canonical_json, compose,
)
from synlynk.domain_pack_creator import (
    BudgetMeter, BuildError, BuildRequest, _reserve, digest, stage,
)
from synlynk.domain_pack_content import check_pack_freshness
from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domain_pack_schema import GraphNode, validate_pack_dict
from synlynk.domaingraph import compile_candidate_graph


_ADDITIVE_MAPS = {
    "stacks", "functions", "workflows", "tasks", "interfaces",
}
_EDITORIAL = {"description", "display_name"}


def _change_level(old, new, *, field="", definitions=False) -> int:
    if old == new or field in _EDITORIAL:
        return 0
    if isinstance(old, dict) and isinstance(new, dict) and old.keys() <= new.keys():
        if old.keys() != new.keys() and not definitions:
            return 2
        return max(
            [int(old.keys() != new.keys())]
            + [_change_level(old[key], new[key], field="" if definitions else key,
                             definitions=not definitions and key in _ADDITIVE_MAPS)
               for key in old]
        )
    if field == "competencies" and new[:len(old)] == old:
        return 1
    return 2


def classify_change(old: dict, new: dict) -> str:
    """Return the minimum SemVer bump, rejecting versions below that minimum."""
    old_pack = validate_pack_dict(old).to_dict()
    new_pack = validate_pack_dict(new).to_dict()
    before, after = old_pack.pop("version"), new_pack.pop("version")
    if before == after and canonical_json(old) == canonical_json(new):
        return "unchanged"
    old_version, new_version = _version_key(before), _version_key(after)
    if new_version <= old_version:
        raise BuildError("Replacement version must increase for changed pack content")
    minimum = _change_level(old_pack, new_pack)
    # Prerelease increments are patch-level unless the release components move.
    actual = 2 if new_version[0] > old_version[0] else int(new_version[1] > old_version[1])
    if actual < minimum:
        raise BuildError(f"Replacement needs a {('patch', 'minor', 'major')[minimum]} SemVer bump")
    return ("patch", "minor", "major")[minimum]


def _composition(build: BuildRequest) -> ComposedPack:
    return compose(build.core, build.candidate, build.overlays, build.lock)


def _builtin_artifact(domain: str) -> dict | None:
    builtin = load_builtin_pack(domain)
    if builtin is None:
        return None
    pack = builtin.to_dict()
    lock = [{"id": f"{builtin.industry}/{builtin.domain}", "version": builtin.version,
             "sha256": digest(pack)}]
    return json.loads(compose([], pack, [], lock).to_bytes())


def _previous_artifact(active: gate.Resolution, domain: str) -> dict | None:
    if active.generation is not None:
        return active.generation["artifact"]
    return _builtin_artifact(domain)


def _classify_artifacts(old: dict, new: dict, *, check_pins: bool = True) -> str:
    if check_pins:
        old_pins = {pin["id"]: pin for pin in old["lock"]}
        for pin in new["lock"]:
            previous = old_pins.get(pin["id"])
            if previous and previous["version"] == pin["version"] and previous != pin:
                raise BuildError(f"Changed lock content at the same version for {pin['id']}")
        if old["lock"] != new["lock"] and old["pack"]["version"] == new["pack"]["version"]:
            raise BuildError("Replacement version must increase for a changed lock")
    return classify_change(old["pack"], new["pack"])


def _require_guidance(request: BuildRequest) -> str:
    guidance = request.candidate.get("migration_guidance")
    if not isinstance(guidance, str) or not guidance.strip():
        raise BuildError("Breaking change requires migration guidance in the candidate")
    return guidance


def _replacement(active: gate.Resolution, request: BuildRequest, artifact: dict) -> tuple[dict | None, str]:
    expected = request.candidate.get("upgrade_baseline")
    renewing = (active.generation is not None
                and active.generation["approval"]["binding"]["revision"] == request.sha256)
    if "upgrade_baseline" in request.candidate and expected != active.revision and not renewing:
        raise BuildError("Replacement baseline changed. Draft again against the active generation")
    previous = _previous_artifact(active, artifact["pack"]["domain"])
    if previous is None:
        return None, "new"
    if (previous["pack"]["industry"], previous["pack"]["domain"]) != (
        artifact["pack"]["industry"], artifact["pack"]["domain"]
    ):
        raise BuildError("Replacement must retain the active pack identity")
    classification = _classify_artifacts(previous, artifact, check_pins=active.generation is not None)
    if classification == "major":
        _require_guidance(request)
    return previous, classification


def draft_replacement(
    workspace: str | Path,
    build: BuildRequest,
    job_id: str,
    *,
    migration: Callable[[dict], None] | None = None,
    meter: BudgetMeter | None = None,
    print_binding: bool = False,
) -> str:
    """Pin the baseline and stage a copy, optionally migrating the candidate copy."""
    active = gate.resolve(workspace)
    if active.revision is None:
        raise BuildError("An enrolled workspace with a verified active revision is required")
    _reserve(BudgetMeter(build.budget), build.to_bytes())
    _composition(build)
    replacement = deepcopy(build)
    if migration is not None:
        migration(replacement.candidate)
    replacement.candidate["upgrade_baseline"] = active.revision
    reference = f"{build.candidate['industry']}/{build.candidate['domain']}"
    for pin in replacement.lock:
        if pin["id"] == reference:
            pin.update(version=replacement.candidate["version"], sha256=digest(replacement.candidate))
    _replacement(active, replacement, json.loads(_composition(replacement).to_bytes()))
    if print_binding:
        _reserve(BudgetMeter(replacement.budget), replacement.to_bytes())
        return gate.TASK_BINDING_PREFIX + canonical_json(gate.draft_binding(workspace, replacement)).decode()
    return stage(workspace, replacement, job_id, meter=meter)


def compare(old: dict, new: dict, frozen_workspace: str | Path, *, check_pins: bool = True) -> dict:
    """Compile both composed artifacts against the same caller-supplied workspace snapshot."""
    classification = _classify_artifacts(old, new, check_pins=check_pins)
    before, after = (
        compile_candidate_graph(str(frozen_workspace), ComposedPack(canonical_json(artifact)))
        for artifact in (old, new)
    )

    def contracts(graph):
        return {
            "task_index": {
                key: {field: value for field, value in task.items() if field != "description"}
                for key, task in graph["task_index"].items()
            },
            "task_tools_index": graph["task_tools_index"],
            "code_to_domain_index": graph["code_to_domain_index"],
            "doc_to_domain_index": {
                key: dict(entry, tasks=[task for task in entry["tasks"] if task in before["task_index"]])
                for key, entry in graph["doc_to_domain_index"].items()
            },
        }

    old_contracts, new_contracts = contracts(before), contracts(after)
    changes = {
        section: sorted(key for key, value in entries.items()
                        if value != new_contracts[section].get(key))
        for section, entries in old_contracts.items()
    }
    if any(changes.values()):
        if _version_key(new["pack"]["version"])[0] <= _version_key(old["pack"]["version"])[0]:
            raise BuildError("Changes to existing compiled contracts require a major SemVer bump")
        classification = "major"
    return {
        "classification": classification,
        "unchanged_contracts": classification != "major",
        "changed_graph_entries": changes,
        "old_graph_sha256": digest(before),
        "new_graph_sha256": digest(after),
    }


def check_citations(
    pack: dict,
    *,
    fetch: Callable[[GraphNode], bytes | None] | None = None,
    supports: Callable[[GraphNode, GraphNode, bytes], bool] | None = None,
    today: date | None = None,
) -> dict:
    """Compare pinned citations with observed bytes and anchored claim evidence."""
    graph = validate_pack_dict(pack).graph
    if graph is None:
        raise BuildError("Citation QA requires a v4 graph")
    freshness = check_pack_freshness(pack, as_of=today)
    expired = set(freshness.expired_sources)
    drifted = set(freshness.drifted_sources)
    unverified = set()
    unsupported = []
    changes = {}
    passages = {}
    for source_id, source in sorted(graph.nodes.items()):
        if source.type != "source":
            continue
        try:
            passage = fetch(source) if fetch else None
        except OSError:
            passage = None
        observed = None
        if passage is None:
            unverified.add(source_id)
        else:
            observed = hashlib.sha256(passage).hexdigest()
            if observed != source.content_hash.removeprefix("sha256:"):
                drifted.add(source_id)
            else:
                passages[source_id] = passage
        if source.status == "unverified" or supports is None:
            unverified.add(source_id)
        if source_id in expired or source_id in drifted or source_id in unverified:
            changes[source_id] = {
                "pinned_hash": source.content_hash, "observed_hash": observed,
                "expired": source_id in expired, "drifted": source_id in drifted,
                "unverified": source_id in unverified,
            }
    if supports is not None:
        for edge in graph.edges:
            if edge.type != "cites" or edge.target not in passages:
                continue
            claim, source = graph.nodes[edge.source], graph.nodes[edge.target]
            if not supports(claim, source, passages[edge.target]):
                unsupported.append({"claim": claim.id, "source": source.id})
    return {
        "qa_passed": not (changes or unsupported),
        "expired_sources": sorted(expired), "drifted_sources": sorted(drifted),
        "unverified_sources": sorted(unverified), "unsupported_claims": unsupported,
        "offline": fetch is None,
        "review_diff": {"sources": changes, "unsupported_claims": unsupported}
        if changes or unsupported else {},
    }


def drift_check(
    workspace: str | Path,
    *,
    evidence: Iterable[dict] | None = None,
    manifests: Iterable[dict] | None = None,
    today: date | None = None,
    fetch: Callable[[GraphNode], bytes | None] | None = None,
    supports: Callable[[GraphNode, GraphNode, bytes], bool] | None = None,
) -> dict:
    """Check reviewed pins against supplied snapshots, defaulting to the pinned local inputs."""
    active = gate.resolve(workspace)
    if active.revision is None:
        raise BuildError("An enrolled workspace with a verified active revision is required")
    result = {
        "revision": active.revision, "missing_evidence": [], "expired_evidence": [],
        "changed_evidence": [], "incompatible_dependencies": [],
    }
    if active.generation is None:
        return result
    if "request" not in active.generation:
        result["incompatible_dependencies"].append("This generation predates retained input snapshots")
        return result
    pack = active.generation["artifact"]["pack"]
    if pack.get("schema_version") == "4.0":
        result["citations"] = check_citations(pack, fetch=fetch, supports=supports, today=today)
        release = active.generation["approval"]["validation"].get("release", {})
        evaluated = release.get("evaluated")
        result["needs_reeval"] = check_pack_freshness(
            pack, as_of=today, last_eval_date=date.fromisoformat(evaluated) if evaluated else None,
        ).needs_reeval
    request = BuildRequest.from_bytes(canonical_json(active.generation["request"]))
    available = {entry["source_id"]: entry for entry in (request.evidence if evidence is None else evidence)}
    day = today or date.today()
    for pin in sorted(request.evidence, key=lambda entry: entry["source_id"]):
        source = pin["source_id"]
        local = available.get(source, {})
        snapshot = local.get("snapshot")
        if not isinstance(snapshot, str):
            result["missing_evidence"].append(source)
        elif hashlib.sha256(snapshot.encode("utf-8")).hexdigest() != pin["sha256"]:
            result["changed_evidence"].append(source)
        expires = local.get("expires_at", pin.get("expires_at"))
        if pin["stale"] or local.get("stale") or (
            expires is not None and date.fromisoformat(expires) <= day
        ):
            result["expired_evidence"].append(source)
    try:
        if manifests is None:
            _composition(request)
        else:
            sources = {}
            for manifest in manifests:
                pack_id, _, _ = _read(manifest)
                if pack_id in sources:
                    raise BuildError(f"Duplicate dependency snapshot for {pack_id}")
                sources[pack_id] = manifest
            reference = f"{request.candidate['industry']}/{request.candidate['domain']}"
            candidate = sources.pop(reference, request.candidate)
            core = [item for item in sources.values() if not item.get("overlay_of")]
            overlays = [item for item in sources.values() if item.get("overlay_of")]
            compose(core, candidate, overlays, request.lock)
    except ValueError as exc:
        result["incompatible_dependencies"].append(str(exc))
    return result


def rollback(workspace: str | Path, target_generation: str, reason: str, actor: int) -> str:
    """Restore a reviewed immutable generation as the authenticated owner."""
    return gate.rollback(workspace, target_generation, reason, actor=actor)
