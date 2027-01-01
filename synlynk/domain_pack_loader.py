"""Load validated Domain Pack v2 definitions from workspace, cache, or source."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from synlynk.domain_pack_schema import DomainPackV2, ValidationError, validate_pack_dict


_BUILTIN_PACKS_DIR = Path(__file__).parent / "packs"
_DOMAIN_PACKS_DIR = Path(__file__).parent / "domain_packs"


def _read_pack(path: Path) -> Optional[DomainPackV2]:
    """Read and validate a pack, treating an unusable candidate as unavailable."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return validate_pack_dict(json.load(handle))
    except (OSError, json.JSONDecodeError, TypeError, ValidationError):
        return None


def load_builtin_pack(domain_id: str) -> Optional[DomainPackV2]:
    """Load a validated pack shipped with Synlynk."""
    if domain_id in ("", ".", "..") or any(char in domain_id for char in ("/", "\\", "\0")):
        return None
    for directory in (_BUILTIN_PACKS_DIR, _DOMAIN_PACKS_DIR):
        pack = _read_pack(directory / f"{domain_id}.json")
        if pack is not None:
            return pack
    return None


def load_workspace_pack(
    workspace_root: str, domain_id: str = "mobile_applications"
) -> Optional[DomainPackV2]:
    """Load a workspace-local override from ``.synlynk/packs``."""
    path = Path(workspace_root) / ".synlynk" / "packs" / f"{domain_id}.json"
    return _read_pack(path)


def load_cached_pack(domain_id: str) -> Optional[DomainPackV2]:
    """Load a user-level cached pack from ``~/.synlynk/cache/packs``."""
    path = Path(os.path.expanduser("~")) / ".synlynk" / "cache" / "packs" / f"{domain_id}.json"
    return _read_pack(path)


def load_domain_pack(
    domain_id: str, workspace_root: str = "."
) -> Optional[DomainPackV2]:
    """Resolve an approved generation or use legacy precedence when unenrolled."""
    from synlynk.domain_pack_activation import BUILTINS, resolve

    active = resolve(workspace_root)
    if active.managed:
        if active.revision == BUILTINS:
            return load_builtin_pack(domain_id)
        if active.generation:
            payload = active.generation["artifact"]["pack"]
            if payload["domain"] == domain_id:
                return validate_pack_dict(payload)
        return None
    return _load_legacy_pack(domain_id, workspace_root)


def _load_legacy_pack(domain_id: str, workspace_root: str) -> Optional[DomainPackV2]:
    """Resolve legacy precedence after the caller has checked enrollment."""
    for candidate in (
        load_workspace_pack(workspace_root, domain_id),
        load_cached_pack(domain_id),
        load_builtin_pack(domain_id),
    ):
        if candidate is not None:
            return candidate
    return None
