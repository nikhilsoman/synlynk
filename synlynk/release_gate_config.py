"""Release approval gate configuration (gh:#5895). Invalid config raises; callers treat that as closed."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MODES = ("off", "dry_run", "enforce")
DEFAULT_TTL_HOURS = 72
TTL_HARD_CAP_HOURS = 168


@dataclass(frozen=True)
class GateConfig:
    mode: str
    approvers: list[str]
    ttl_hours: int


def load_gate_config(policy: dict[str, Any] | None) -> GateConfig:
    """Parse and validate release_authority gate settings from a loaded policy dict.

    Raises ValueError (or TypeError for non-convertible TTL values) on any invalid
    or malformed configuration so callers fail closed.
    """
    if policy is None:
        policy = {}
    if not isinstance(policy, dict):
        raise ValueError("policy must be a mapping")

    ra = policy.get("release_authority", {})
    if ra is None:
        ra = {}
    if not isinstance(ra, dict):
        raise ValueError("release_authority must be a mapping")

    mode = ra.get("approval_gate_mode", "off")
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError(f"approval_gate_mode must be one of {MODES}, got {mode!r}")

    raw_approvers = ra.get("approvers", [])
    if not isinstance(raw_approvers, list):
        raise ValueError("approvers must be a list of GitHub logins")
    if any(not isinstance(a, str) or not a.strip() for a in raw_approvers):
        raise ValueError("approvers must contain non-empty string logins")
    if any(a.endswith("[bot]") for a in raw_approvers):
        raise ValueError("approvers must be human logins, not bot identities")
    approvers = list(raw_approvers)

    if mode == "enforce" and not approvers:
        raise ValueError("enforce mode requires a non-empty approvers list")

    raw_ttl = ra.get("approval_ttl_hours", DEFAULT_TTL_HOURS)
    if isinstance(raw_ttl, bool) or raw_ttl is None:
        raise ValueError(f"approval_ttl_hours must be a positive integer, got {raw_ttl!r}")
    ttl = int(raw_ttl)
    if ttl <= 0:
        raise ValueError(f"approval_ttl_hours must be positive, got {ttl!r}")
    ttl = min(ttl, TTL_HARD_CAP_HOURS)

    return GateConfig(mode=mode, approvers=approvers, ttl_hours=ttl)
