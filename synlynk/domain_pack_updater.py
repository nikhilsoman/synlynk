"""Offline drift inspection and reviewed replacements for domain packs."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from synlynk import domain_pack_activation as gate
from synlynk.domain_pack_composition import (
    ComposedPack, _read, _version_key, canonical_json, compose,
)
from synlynk.domain_pack_content import (
    check_pack_freshness,
    _parse_iso_date,
)
from synlynk.domain_pack_creator import (
    BudgetMeter, BuildError, BuildRequest, _reserve, digest, stage,
)
from synlynk.domain_pack_loader import load_builtin_pack
from synlynk.domain_pack_schema import GraphNode, ValidationError, validate_pack_dict
from synlynk.domaingraph import compile_candidate_graph


_ADDITIVE_MAPS = {
    "stacks", "functions", "workflows", "tasks", "interfaces", "nodes", "tools",
}
_EDITORIAL = {"description", "display_name"}


def _change_level(old, new, *, field="", definitions=False) -> int:
    if old == new or field in _EDITORIAL:
        return 0
    if isinstance(old, dict) and isinstance(new, dict) and old.keys() <= new.keys():
        if field == "graph":
            return max(
                _change_level(old[key], new[key], field=key, definitions=(key in _ADDITIVE_MAPS))
                for key in old
            )
        if old.keys() != new.keys() and not definitions:
            return 2
        return max(
            [int(old.keys() != new.keys())]
            + [_change_level(old[key], new[key], field="" if definitions else key,
                             definitions=not definitions and key in _ADDITIVE_MAPS)
               for key in old]
        )
    if field in ("competencies", "edges", "link_blocks") and isinstance(old, list) and isinstance(new, list) and new[:len(old)] == old:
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


def drift_check(
    workspace: str | Path,
    *,
    evidence: Iterable[dict] | None = None,
    manifests: Iterable[dict] | None = None,
    today: date | None = None,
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


@dataclass(frozen=True)
class SourceFetchResult:
    """Result from an injectable source fetcher (no network in tests)."""

    reachable: bool = True
    content_hash: str = ""
    passage: str = ""
    content: str = ""


@dataclass(frozen=True)
class SourceCheckResult:
    """Per-source citation verification outcome."""

    source_id: str
    url: str
    reachable: bool
    hash_drifted: bool
    expired: bool
    status: str
    passage_supported: bool
    unsupported_claims: list[str] = field(default_factory=list)
    detail: str = ""


@dataclass(frozen=True)
class UpdaterQAReport:
    """Outcome of v4 Updater QA over citation reachability, hash drift, expiry, and passage support."""

    passed: bool
    offline: bool
    expired_sources: list[str] = field(default_factory=list)
    drifted_sources: list[str] = field(default_factory=list)
    unreachable_sources: list[str] = field(default_factory=list)
    unverified_sources: list[str] = field(default_factory=list)
    unsupported_claims: list[dict[str, str]] = field(default_factory=list)
    source_checks: list[SourceCheckResult] = field(default_factory=list)
    needs_reeval: bool = False
    diff_for_review: Optional[dict[str, Any]] = None


def _resolve_fetched_hash(fetched: SourceFetchResult) -> str:
    if fetched.content_hash.strip():
        return fetched.content_hash.strip()
    if fetched.content:
        return "sha256:" + hashlib.sha256(fetched.content.encode("utf-8")).hexdigest()
    return ""


def updater_qa(
    raw_pack: dict[str, Any],
    *,
    fetcher: Optional[Callable[[GraphNode], SourceFetchResult]] = None,
    passage_verifier: Optional[Callable[[GraphNode, GraphNode, str], tuple[bool, str]]] = None,
    as_of: Optional[date] = None,
    last_eval_date: Optional[date] = None,
) -> UpdaterQAReport:
    """Check citation reachability, hash drift, expiry, and passage support for a v4 pack.

    When ``fetcher`` is None (offline mode), sources are marked ``unverified``
    and the result is flagged ``offline=True`` without blocking local work.
    Expired, drifted, unreachable, or unsupported sources fail Updater QA and
    open a ``diff_for_review`` requiring a release-gate rerun.
    """
    try:
        pack = validate_pack_dict(raw_pack)
    except ValidationError as exc:
        raise BuildError(f"Updater QA requires a valid pack: {exc}") from exc

    if pack.graph is None:
        raise BuildError("Updater QA requires a v4 pack with a grounding graph")

    check_date = as_of or datetime.now(timezone.utc).date()
    freshness = check_pack_freshness(raw_pack, as_of=check_date, last_eval_date=last_eval_date)
    offline = fetcher is None

    citing_by_source: dict[str, list[GraphNode]] = {}
    for edge in pack.graph.edges:
        if edge.type == "cites":
            src_node = pack.graph.nodes.get(edge.source)
            if src_node is not None:
                citing_by_source.setdefault(edge.target, []).append(src_node)

    expired_sources: list[str] = []
    drifted_sources: list[str] = []
    unreachable_sources: list[str] = []
    unverified_sources: list[str] = []
    unsupported_claims: list[dict[str, str]] = []
    source_checks: list[SourceCheckResult] = []
    failed_sources_diff: list[dict[str, Any]] = []

    proposed_pack = pack.to_dict()
    proposed_nodes = proposed_pack.get("graph", {}).get("nodes", {})

    for source_id in sorted(pack.graph.nodes):
        node = pack.graph.nodes[source_id]
        if node.type != "source":
            continue

        expires_date = _parse_iso_date(node.expires, f"source '{source_id}' expires")
        is_expired = node.status == "expired" or (
            expires_date is not None and expires_date <= check_date
        )
        if is_expired:
            expired_sources.append(source_id)

        reachable = not offline
        hash_drifted = node.status == "drifted"
        passage_ok = True
        node_unsupported: list[str] = []
        new_hash = node.content_hash
        new_status = "expired" if is_expired else ("drifted" if hash_drifted else node.status or "verified")

        if offline:
            if not is_expired and not hash_drifted:
                new_status = "unverified"
            unverified_sources.append(source_id)
        else:
            fetched = fetcher(node)
            reachable = bool(fetched.reachable)
            if not reachable:
                unreachable_sources.append(source_id)
                if not is_expired:
                    new_status = "unverified"
            else:
                observed_hash = _resolve_fetched_hash(fetched)
                if observed_hash and node.content_hash and observed_hash != node.content_hash:
                    hash_drifted = True
                    new_hash = observed_hash
                    new_status = "drifted"
                if passage_verifier is not None:
                    for claim_node in citing_by_source.get(source_id, []):
                        supported, reason = passage_verifier(claim_node, node, fetched.passage)
                        if not supported:
                            passage_ok = False
                            node_unsupported.append(claim_node.id)
                            unsupported_claims.append({
                                "node_id": claim_node.id,
                                "source_id": source_id,
                                "reason": reason,
                            })

        if hash_drifted and source_id not in drifted_sources:
            drifted_sources.append(source_id)

        if source_id in proposed_nodes:
            proposed_nodes[source_id]["status"] = new_status
            if new_hash:
                proposed_nodes[source_id]["content_hash"] = new_hash

        source_failed = is_expired or hash_drifted or (not offline and not reachable) or not passage_ok
        if source_failed:
            failed_sources_diff.append({
                "source_id": source_id,
                "url": node.url,
                "old_status": node.status,
                "new_status": new_status,
                "old_hash": node.content_hash,
                "new_hash": new_hash,
                "expired": is_expired,
                "reachable": reachable,
                "citing_nodes": sorted(n.id for n in citing_by_source.get(source_id, [])),
            })

        source_checks.append(
            SourceCheckResult(
                source_id=source_id,
                url=node.url,
                reachable=reachable,
                hash_drifted=hash_drifted,
                expired=is_expired,
                status=new_status,
                passage_supported=passage_ok,
                unsupported_claims=node_unsupported,
                detail="offline" if offline else ("ok" if not source_failed else new_status),
            )
        )

    passed = (
        not expired_sources
        and not drifted_sources
        and not unreachable_sources
        and not unsupported_claims
    )
    diff_for_review: Optional[dict[str, Any]] = None
    if not passed:
        diff_for_review = {
            "pack_id": f"{pack.industry}/{pack.domain}",
            "pack_version": pack.version,
            "pack_digest": digest(pack.to_dict()),
            "failed_sources": failed_sources_diff,
            "unsupported_claims": unsupported_claims,
            "proposed_pack": proposed_pack,
            "requires_gate_rerun": True,
        }

    return UpdaterQAReport(
        passed=passed,
        offline=offline,
        expired_sources=expired_sources,
        drifted_sources=drifted_sources,
        unreachable_sources=unreachable_sources,
        unverified_sources=unverified_sources,
        unsupported_claims=unsupported_claims,
        source_checks=source_checks,
        needs_reeval=freshness.needs_reeval,
        diff_for_review=diff_for_review,
    )
