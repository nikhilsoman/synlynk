"""Load validated Domain Pack v2 definitions from workspace, cache, or source."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from synlynk.domain_pack_schema import DomainPackV2, ValidationError, validate_pack_dict


_BUILTIN_PACKS_DIR = Path(__file__).parent / "packs"


def _read_pack(path: Path) -> Optional[DomainPackV2]:
    """Read and validate a pack, treating an unusable candidate as unavailable."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return validate_pack_dict(json.load(handle))
    except (OSError, json.JSONDecodeError, TypeError, ValidationError):
        return None


def load_builtin_pack(domain_id: str) -> Optional[DomainPackV2]:
    """Load a validated pack shipped with Synlynk."""
    return _read_pack(_BUILTIN_PACKS_DIR / f"{domain_id}.json")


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
    """Resolve a pack using workspace, user cache, then built-in precedence."""
    for candidate in (
        load_workspace_pack(workspace_root, domain_id),
        load_cached_pack(domain_id),
        load_builtin_pack(domain_id),
    ):
        if candidate is not None:
            return candidate
    return None
