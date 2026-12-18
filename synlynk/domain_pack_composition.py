"""Resolve and compose locally supplied, content-pinned domain packs."""

from __future__ import annotations

import hashlib
import heapq
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from synlynk.domain_pack_schema import (
    _PACK_ID,
    _SEMVER,
    DomainPackV2,
    ValidationError,
    validate_pack_dict,
)


class CompositionError(ValidationError):
    """The supplied manifests cannot form a locked composition."""


class MissingPinError(CompositionError):
    """A required lock entry or local artifact is missing."""


class PinMismatchError(CompositionError):
    """A lock entry has an invalid or mismatched version or digest."""


class DuplicatePackError(CompositionError):
    """A pack ID identifies multiple distinct artifacts."""


class DependencyCycleError(CompositionError):
    """The dependency graph is cyclic."""


class IncompatibleInterfaceError(CompositionError):
    """A requested export or version range cannot be satisfied."""


class OverlayCollisionError(CompositionError):
    """An overlay write conflicts with another pack's definitions."""


Manifest = Mapping[str, Any] | str | Path


def _normalise(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n")
    if isinstance(value, list):
        return [_normalise(item) for item in value]
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str) or _normalise(key) in result:
                raise CompositionError(f"Invalid or duplicate canonical key {key!r}")
            result[_normalise(key)] = _normalise(item)
        return result
    return value


def canonical_json(data: Any) -> bytes:
    """Encode JSON as UTF-8 with sorted maps and normalised line endings."""
    return json.dumps(
        _normalise(data), ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


@dataclass(frozen=True)
class ComposedPack:
    """A portable artifact whose identity is its canonical JSON bytes."""

    _artifact: bytes

    def to_bytes(self) -> bytes:
        return self._artifact

    @property
    def order(self) -> tuple[str, ...]:
        return tuple(entry["id"] for entry in json.loads(self._artifact)["lock"])

    @property
    def pack(self) -> DomainPackV2:
        return validate_pack_dict(json.loads(self._artifact)["pack"])


def _unique_keys(items: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in items:
        if key in result:
            raise CompositionError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def _read(source: Manifest) -> tuple[str, dict, str]:
    try:
        data = source if isinstance(source, Mapping) else json.loads(
            Path(source).read_text(encoding="utf-8"), object_pairs_hook=_unique_keys,
        )
        encoded = canonical_json(data)
    except (OSError, TypeError, ValueError, UnicodeError) as exc:
        raise CompositionError(f"Invalid local pack artifact: {exc}") from exc
    manifest = json.loads(encoded)
    pack = validate_pack_dict(manifest)
    owner_id = f"{pack.industry}/{pack.domain}"
    pack_id = manifest.get("id", owner_id)
    if (
        not isinstance(pack_id, str) or not _PACK_ID.fullmatch(pack_id)
        or not _PACK_ID.fullmatch(owner_id)
        or (not pack.overlay_of and pack_id != owner_id)
        or (pack.overlay_of and (pack_id == owner_id or pack_id.split("/")[0] != pack.industry))
    ):
        raise CompositionError(f"Invalid namespaced pack ID {pack_id!r}")
    if pack.pack_type not in (None, "industry_core", "domain"):
        raise CompositionError(f"Cannot compose capability pack {pack_id}")
    # Materialise typed defaults before applying any definition writes.
    return pack_id, pack.to_dict(), hashlib.sha256(encoded).hexdigest()


def _sources(value: Manifest | Iterable[Manifest] | None) -> Iterable[Manifest]:
    if value is None:
        return ()
    if isinstance(value, (Mapping, str, Path)):
        return (value,)
    return value


def _lock_entries(lock: Iterable[Mapping[str, str]]) -> dict[str, dict[str, str]]:
    pins = {}
    for entry in lock:
        if not isinstance(entry, Mapping) or entry.keys() != {"id", "version", "sha256"}:
            raise PinMismatchError("Each pin must contain id, version and sha256")
        pack_id, version, digest = entry["id"], entry["version"], entry["sha256"]
        if not isinstance(pack_id, str) or not _PACK_ID.fullmatch(pack_id):
            raise PinMismatchError(f"Invalid namespaced pin ID {pack_id!r}")
        if not isinstance(version, str) or not re.fullmatch(_SEMVER, version):
            raise PinMismatchError(f"{pack_id} needs an exact SemVer pin")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise PinMismatchError(f"{pack_id} needs a SHA-256 pin")
        if pack_id in pins and pins[pack_id] != entry:
            raise DuplicatePackError(f"Conflicting pins for {pack_id}")
        pins[pack_id] = dict(entry)
    return pins


def _version_key(version: str) -> tuple:
    release, _, prerelease = version.split("+", 1)[0].partition("-")
    identifiers = tuple(
        (0, int(item)) if item.isdigit() else (1, item) for item in prerelease.split(".")
    ) if prerelease else ()
    return (*map(int, release.split(".")), not prerelease, identifiers)


def _matches_range(version: str, constraint: str) -> bool:
    if constraint.strip() == "*":
        return True
    actual = _version_key(version)
    for match in re.finditer(rf"(<=|>=|<|>|=|\^|~)?[ \t]*({_SEMVER})", constraint):
        operator, expected = match.groups()
        target = _version_key(expected)
        if operator in ("^", "~"):
            major, minor, patch = target[:3]
            if operator == "~" or (major == 0 and minor):
                upper = (major, minor + 1, 0)
            elif major:
                upper = (major + 1, 0, 0)
            else:
                upper = (0, 0, patch + 1)
            if not (actual >= target and actual[:3] < upper):
                return False
        elif not {
            None: actual == target, "=": actual == target, "<": actual < target,
            "<=": actual <= target, ">": actual > target, ">=": actual >= target,
        }[operator]:
            return False
    return True


def _dependency_order(manifests: dict[str, dict]) -> list[str]:
    dependencies: dict[str, set[str]] = {}
    consumers: dict[str, list[str]] = {pack_id: [] for pack_id in manifests}
    for pack_id, manifest in sorted(manifests.items()):
        required = set()
        owner = manifest.get("overlay_of")
        if owner:
            if owner not in manifests:
                raise MissingPinError(f"{pack_id} has no pinned overlay owner {owner}")
            required.add(owner)
        for entry in manifest.get("requires", []):
            target = entry["id"]
            if target not in manifests:
                raise MissingPinError(f"{pack_id} requires pinned pack {target}")
            if not _matches_range(manifests[target]["version"], entry["range"]):
                raise IncompatibleInterfaceError(
                    f"{pack_id} requires {target} at {entry['range']}"
                )
            required.add(target)
        for name, interface in sorted(manifest.get("interfaces", {}).items()):
            provider = interface["owner"]
            if provider == pack_id:
                continue
            if provider not in manifests:
                raise MissingPinError(f"{pack_id} requires pinned interface owner {provider}")
            export = manifests[provider].get("interfaces", {}).get(name)
            if not export or export["owner"] != provider or export["version"] != interface["version"]:
                raise IncompatibleInterfaceError(
                    f"{pack_id} requires {provider}'s {name} interface at {interface['version']}"
                )
            required.add(provider)
        dependencies[pack_id] = required
        for target in required:
            consumers[target].append(pack_id)

    ready = [pack_id for pack_id, required in dependencies.items() if not required]
    heapq.heapify(ready)
    order = []
    while ready:
        pack_id = heapq.heappop(ready)
        order.append(pack_id)
        for consumer in consumers[pack_id]:
            dependencies[consumer].remove(pack_id)
            if not dependencies[consumer]:
                heapq.heappush(ready, consumer)
    if len(order) != len(manifests):
        unresolved = ", ".join(key for key, required in dependencies.items() if required)
        raise DependencyCycleError(f"Dependency cycle blocks {unresolved}")
    return order


def _merge(manifests: dict[str, dict], order: list[str], reference_id: str) -> dict:
    result = dict(manifests[reference_id], stacks={}, functions={}, interfaces={})
    owners: dict[tuple[str, str], str] = {}
    overlay_writes = set()
    for pack_id in order:
        manifest = manifests[pack_id]
        owner = manifest.get("overlay_of")
        for section in ("stacks", "functions", "interfaces"):
            for key, definition in manifest.get(section, {}).items():
                if section == "interfaces":
                    if definition["owner"] != pack_id:
                        continue
                    # Interface names are scoped to their exporting packs.
                    key = f"{pack_id}/{key}"
                target = (section, key)
                previous = owners.get(target)
                if previous is not None and (
                    owner != previous or target in overlay_writes or section == "interfaces"
                ):
                    raise OverlayCollisionError(f"{pack_id} conflicts with {previous} at {section}.{key}")
                owners[target] = owner or pack_id
                result[section][key] = definition
                if owner:
                    overlay_writes.add(target)
    task_ids = set()
    for function in result["functions"].values():
        for workflow in function["workflows"].values():
            for task_id in workflow["tasks"]:
                if task_id in task_ids:
                    raise OverlayCollisionError(f"Duplicate task ID {task_id}")
                task_ids.add(task_id)
    if not result["interfaces"]:
        del result["interfaces"]
    return result


def compose(
    core: Manifest | Iterable[Manifest],
    reference: Manifest,
    overlay: Manifest | Iterable[Manifest] | None,
    lock: Iterable[Mapping[str, str]],
) -> ComposedPack:
    """Compose local core manifests, a reference domain and owner overlays.

    Sources are JSON mappings or local paths. Semantic pack IDs derive from
    industry/domain. Overlays carry a distinct explicit id in that namespace.
    Their stacks and functions declare whole-definition writes in the owner's
    scope. An interface definition owned by another pack imports that exact
    interface version. A lock is a sequence of id/version/sha256 mappings.
    """
    reference_id, reference_manifest, reference_digest = _read(reference)
    if reference_manifest.get("pack_type") not in (None, "domain") or reference_manifest.get("overlay_of"):
        raise CompositionError("The reference must be a semantic domain pack")
    manifests = {reference_id: reference_manifest}
    digests = {reference_id: reference_digest}
    for sources, expected_overlay in ((_sources(core), False), (_sources(overlay), True)):
        for source in sources:
            pack_id, manifest, digest = _read(source)
            if bool(manifest.get("overlay_of")) != expected_overlay:
                raise CompositionError(f"Unexpected overlay designation for {pack_id}")
            if not expected_overlay and manifest.get("pack_type") != "industry_core":
                raise CompositionError(f"{pack_id} must be an industry_core pack")
            if pack_id in digests and digests[pack_id] != digest:
                raise DuplicatePackError(f"Conflicting artifacts for {pack_id}")
            manifests[pack_id], digests[pack_id] = manifest, digest

    pins = _lock_entries(lock)
    for pack_id in sorted(manifests.keys() - pins.keys()):
        raise MissingPinError(f"No lock pin for {pack_id}")
    for pack_id in sorted(pins.keys() - manifests.keys()):
        raise MissingPinError(f"No local artifact for pinned pack {pack_id}")
    for pack_id, manifest in sorted(manifests.items()):
        pin = pins[pack_id]
        if pin["version"] != manifest["version"] or pin["sha256"] != digests[pack_id]:
            raise PinMismatchError(f"Version or digest mismatch for {pack_id}")

    order = _dependency_order(manifests)
    return ComposedPack(canonical_json({
        "lock": [pins[pack_id] for pack_id in order],
        "pack": _merge(manifests, order, reference_id),
    }))
