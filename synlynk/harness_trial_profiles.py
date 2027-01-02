"""Versioned capability profiles for headless harness trials (gh:#6499 Task 1)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

HARNESS_NAMES: tuple[str, ...] = ("claude", "codex", "agy", "grok", "muse")

_REQUIRED_TOP_LEVEL_FIELDS: tuple[str, ...] = (
    "schema_version",
    "profile_id",
    "harness",
    "harness_version",
    "model_version",
    "argv_template",
    "instruction_loading",
    "skill_loading",
    "sandbox_approval",
    "mcp_api_setup",
    "role_repo_requirements",
    "known_failure_modes",
    "combinations",
)

_REQUIRED_DICT_FIELDS: tuple[str, ...] = (
    "harness_version",
    "model_version",
    "instruction_loading",
    "skill_loading",
    "sandbox_approval",
    "mcp_api_setup",
    "role_repo_requirements",
)


class ProfileValidationError(ValueError):
    """Raised when a capability profile JSON is missing fields or malformed."""


class UnverifiedProfileError(RuntimeError):
    """Raised when attempting to execute against an unverified or drifted profile."""


class UnverifiedCombinationError(RuntimeError):
    """Raised when attempting to execute an explicitly unverified combination."""


class UnresolvedReferenceError(RuntimeError):
    """Raised when a required machine-local or credential reference cannot be resolved."""


@dataclass(frozen=True)
class InstalledHarness:
    """Offline or probed snapshot of a locally installed harness."""

    harness: str
    installed_version: str
    available_flags: frozenset[str] = field(default_factory=frozenset)
    resolved_references: Mapping[str, str] = field(default_factory=dict)
    unsupported_flags: frozenset[str] = field(default_factory=frozenset)
    binary_available: bool = True
    supported_loading_routes: frozenset[str] = field(
        default_factory=lambda: frozenset({"instruction_file"})
    )


@dataclass(frozen=True)
class ProfileCombination:
    """Single task/route/mode combination declared in a capability profile."""

    combination_id: str
    task_type: str
    loading_route: str
    session_mode: str
    verified: bool
    flags: tuple[str, ...] = ()
    reason: Optional[str] = None


@dataclass(frozen=True)
class TrialProfile:
    """Validated capability profile loaded from JSON."""

    schema_version: int
    profile_id: str
    revision_digest: str
    harness: str
    harness_version: Mapping[str, Any]
    model_version: Mapping[str, Any]
    argv_template: tuple[str, ...]
    instruction_loading: Mapping[str, Any]
    skill_loading: Mapping[str, Any]
    sandbox_approval: Mapping[str, Any]
    mcp_api_setup: Mapping[str, Any]
    role_repo_requirements: Mapping[str, Any]
    known_failure_modes: tuple[str, ...]
    invalid_flags: tuple[str, ...]
    combinations: tuple[ProfileCombination, ...]
    raw_data: Mapping[str, Any] = field(repr=False)


@dataclass(frozen=True)
class ProfileVerification:
    """Result of verifying a TrialProfile against an InstalledHarness."""

    valid: bool
    profile_id: str
    revision_digest: str
    harness: str
    snapshot_digest: str = ""
    drift_detected: bool = False
    unresolved_references: tuple[str, ...] = ()
    unverified_flags: tuple[str, ...] = ()
    invalid_flags_used: tuple[str, ...] = ()
    executable_combinations: tuple[str, ...] = ()
    blocked_combinations: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    restricted_evidence: Optional[Mapping[str, Any]] = None


_PUBLIC_REASON_CODES: frozenset[str] = frozenset(
    {
        "harness_mismatch",
        "binary_unavailable",
        "unresolved_references",
        "installed_version_drift",
        "invalid_flags_used",
        "unverified_flags",
        "verification_failed",
    }
)


def _installed_snapshot_digest(installed: InstalledHarness) -> str:
    """Compute a canonical digest binding verification to an installed harness snapshot."""
    payload = {
        "harness": installed.harness,
        "installed_version": installed.installed_version,
        "available_flags": sorted(installed.available_flags),
        "resolved_references": dict(
            sorted((str(k), str(v)) for k, v in installed.resolved_references.items())
        ),
        "unsupported_flags": sorted(installed.unsupported_flags),
        "binary_available": installed.binary_available,
        "supported_loading_routes": sorted(installed.supported_loading_routes),
    }
    return _canonical_digest(payload)


def _sanitize_public_reason(reason: str) -> str:
    """Map verification reason strings to allowlisted public reason codes."""
    if reason in _PUBLIC_REASON_CODES:
        return reason
    lowered = reason.lower()
    if "drift" in lowered:
        return "installed_version_drift"
    if "harness mismatch" in lowered:
        return "harness_mismatch"
    if "binary unavailable" in lowered:
        return "binary_unavailable"
    if "unresolved reference" in lowered:
        return "unresolved_references"
    if "invalid" in lowered or "unsupported" in lowered:
        return "invalid_flags_used"
    if "unverified" in lowered:
        return "unverified_flags"
    return "verification_failed"


def _canonical_digest(data: Mapping[str, Any]) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProfileValidationError(f"Missing or invalid non-empty string for '{field_name}'")
    return value.strip()


def _require_ref(value: Any, field_name: str) -> str:
    text = _require_non_empty_str(value, field_name)
    if not text.startswith("ref:"):
        raise ProfileValidationError(
            f"Field '{field_name}' must use a 'ref:' reference, got literal value"
        )
    return text


def _parse_combinations(raw_combos: Any) -> tuple[ProfileCombination, ...]:
    if not isinstance(raw_combos, list) or not raw_combos:
        raise ProfileValidationError("Field 'combinations' must be a non-empty list")
    parsed: list[ProfileCombination] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(raw_combos):
        if not isinstance(entry, dict):
            raise ProfileValidationError(f"combinations[{idx}] must be an object")
        combo_id = _require_non_empty_str(
            entry.get("combination_id"), f"combinations[{idx}].combination_id"
        )
        if combo_id in seen_ids:
            raise ProfileValidationError(f"Duplicate combination_id '{combo_id}'")
        seen_ids.add(combo_id)
        task_type = _require_non_empty_str(
            entry.get("task_type"), f"combinations[{idx}].task_type"
        )
        loading_route = _require_non_empty_str(
            entry.get("loading_route"), f"combinations[{idx}].loading_route"
        )
        session_mode = _require_non_empty_str(
            entry.get("session_mode"), f"combinations[{idx}].session_mode"
        )
        verified = entry.get("verified")
        if not isinstance(verified, bool):
            raise ProfileValidationError(
                f"combinations[{idx}].verified must be a boolean"
            )
        raw_flags = entry.get("flags", [])
        if not isinstance(raw_flags, list) or not all(isinstance(f, str) for f in raw_flags):
            raise ProfileValidationError(
                f"combinations[{idx}].flags must be a list of strings"
            )
        reason = entry.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise ProfileValidationError(
                f"combinations[{idx}].reason must be a string if provided"
            )
        parsed.append(
            ProfileCombination(
                combination_id=combo_id,
                task_type=task_type,
                loading_route=loading_route,
                session_mode=session_mode,
                verified=verified,
                flags=tuple(raw_flags),
                reason=reason,
            )
        )
    return tuple(parsed)


def load_profile(path: Path) -> TrialProfile:
    """Load and validate a versioned TrialProfile from a JSON file."""
    profile_path = Path(path)
    try:
        raw_text = profile_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileValidationError(f"Cannot read profile {profile_path}: {exc}") from exc

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ProfileValidationError(f"Invalid JSON in profile {profile_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ProfileValidationError(f"Profile {profile_path} must be a JSON object")

    missing = [field for field in _REQUIRED_TOP_LEVEL_FIELDS if field not in data]
    if missing:
        raise ProfileValidationError(
            f"Missing required profile fields: {', '.join(missing)}"
        )

    schema_version = data["schema_version"]
    if not isinstance(schema_version, int) or schema_version < 1:
        raise ProfileValidationError("Field 'schema_version' must be a positive integer")

    profile_id = _require_non_empty_str(data["profile_id"], "profile_id")
    harness = _require_non_empty_str(data["harness"], "harness")
    if harness not in HARNESS_NAMES:
        raise ProfileValidationError(
            f"Unsupported harness '{harness}'; expected one of {HARNESS_NAMES}"
        )

    for dict_field in _REQUIRED_DICT_FIELDS:
        if not isinstance(data[dict_field], dict) or not data[dict_field]:
            raise ProfileValidationError(
                f"Field '{dict_field}' must be a non-empty object"
            )

    _require_ref(data["harness_version"].get("version_ref"), "harness_version.version_ref")
    probe_argv = data["harness_version"].get("probe_argv")
    if not isinstance(probe_argv, list) or not probe_argv or not all(isinstance(t, str) for t in probe_argv):
        raise ProfileValidationError("Field 'harness_version.probe_argv' must be a non-empty string list")

    _require_ref(data["model_version"].get("model_ref"), "model_version.model_ref")
    _require_non_empty_str(data["model_version"].get("tier"), "model_version.tier")
    _require_non_empty_str(data["model_version"].get("model_flag"), "model_version.model_flag")

    argv_template = data["argv_template"]
    if (
        not isinstance(argv_template, list)
        or len(argv_template) < 2
        or not all(isinstance(tok, str) and tok for tok in argv_template)
    ):
        raise ProfileValidationError("Field 'argv_template' must be an ordered list of tokens")
    _require_ref(argv_template[0], "argv_template[0]")

    role_req = data["role_repo_requirements"]
    for ref_key in ("role_identity_ref", "gh_write_actor_ref", "review_actor_ref", "trial_repo_ref"):
        _require_ref(role_req.get(ref_key), f"role_repo_requirements.{ref_key}")

    mcp_setup = data["mcp_api_setup"]
    for list_ref_key in ("credential_refs", "endpoint_refs"):
        refs = mcp_setup.get(list_ref_key)
        if not isinstance(refs, list) or not refs:
            raise ProfileValidationError(
                f"Field 'mcp_api_setup.{list_ref_key}' must be a non-empty reference list"
            )
        for idx, item in enumerate(refs):
            _require_ref(item, f"mcp_api_setup.{list_ref_key}[{idx}]")

    failure_modes = data["known_failure_modes"]
    if (
        not isinstance(failure_modes, list)
        or not failure_modes
        or not all(isinstance(item, str) and item.strip() for item in failure_modes)
    ):
        raise ProfileValidationError("Field 'known_failure_modes' must be a non-empty string list")

    invalid_flags = data.get("invalid_flags", [])
    if not isinstance(invalid_flags, list) or not all(isinstance(f, str) for f in invalid_flags):
        raise ProfileValidationError("Field 'invalid_flags' must be a list of strings")

    combinations = _parse_combinations(data["combinations"])

    return TrialProfile(
        schema_version=schema_version,
        profile_id=profile_id,
        revision_digest=_canonical_digest(data),
        harness=harness,
        harness_version=data["harness_version"],
        model_version=data["model_version"],
        argv_template=tuple(argv_template),
        instruction_loading=data["instruction_loading"],
        skill_loading=data["skill_loading"],
        sandbox_approval=data["sandbox_approval"],
        mcp_api_setup=data["mcp_api_setup"],
        role_repo_requirements=data["role_repo_requirements"],
        known_failure_modes=tuple(failure_modes),
        invalid_flags=tuple(invalid_flags),
        combinations=combinations,
        raw_data=data,
    )


def _collect_required_references(profile: TrialProfile) -> tuple[str, ...]:
    refs: list[str] = []

    def _walk(obj: Any) -> None:
        if isinstance(obj, str) and obj.startswith("ref:"):
            if obj not in refs:
                refs.append(obj)
        elif isinstance(obj, Mapping):
            for key, val in obj.items():
                if str(key).startswith("optional_"):
                    continue
                _walk(val)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _walk(item)

    for section in (
        profile.harness_version,
        profile.model_version,
        profile.argv_template,
        profile.instruction_loading,
        profile.skill_loading,
        profile.sandbox_approval,
        profile.mcp_api_setup,
        profile.role_repo_requirements,
    ):
        _walk(section)

    for combo in profile.combinations:
        if combo.verified:
            _walk(combo.flags)

    return tuple(refs)


def _extract_cli_flags(tokens: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    flags: list[str] = []
    for token in tokens:
        if not token.startswith("-") or token == "-" or token.startswith("{"):
            continue
        flag_name = token.split("=", 1)[0]
        if flag_name not in flags:
            flags.append(flag_name)
    return tuple(flags)


def _collect_baseline_flags(profile: TrialProfile) -> tuple[str, ...]:
    tokens: list[str] = list(profile.argv_template)
    for key in ("read_only_flags", "workspace_write_flags", "gh_write_flags"):
        val = profile.sandbox_approval.get(key, ())
        if isinstance(val, (list, tuple)):
            tokens.extend(str(item) for item in val)
    return _extract_cli_flags(tokens)


def _resolve_tokens(
    tokens: tuple[str, ...] | list[str],
    resolved_references: Mapping[str, str],
) -> tuple[str, ...]:
    resolved: list[str] = []
    for tok in tokens:
        if tok.startswith("ref:"):
            val = resolved_references.get(tok)
            if not isinstance(val, str) or not val.strip():
                raise UnresolvedReferenceError(f"Unresolved reference '{tok}'")
            resolved.append(val)
        else:
            resolved.append(tok)
    return tuple(resolved)


def _expand_argv(
    profile: TrialProfile,
    combo: ProfileCombination,
    resolved_references: Mapping[str, str],
    extra_vars: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    vars_map = dict(extra_vars or {})
    expanded: list[str] = []
    sandbox_injected = False
    for tok in profile.argv_template:
        if tok == "{sandbox_flags}":
            expanded.extend(_resolve_tokens(combo.flags, resolved_references))
            sandbox_injected = True
        elif tok == "{prompt}":
            expanded.append(vars_map.get("prompt", ""))
        elif tok.startswith("{") and tok.endswith("}"):
            var_name = tok[1:-1]
            if var_name in vars_map:
                expanded.append(vars_map[var_name])
        else:
            expanded.extend(_resolve_tokens((tok,), resolved_references))

    if not sandbox_injected and combo.flags:
        expanded.extend(_resolve_tokens(combo.flags, resolved_references))
    return tuple(expanded)


def verify_profile(
    profile: TrialProfile,
    installed: InstalledHarness,
) -> ProfileVerification:
    """Verify a capability profile against an installed harness snapshot."""
    reasons: list[str] = []
    diagnostics: list[str] = []
    drift_detected = False
    snapshot_digest = _installed_snapshot_digest(installed)

    if installed.harness != profile.harness:
        reasons.append("harness_mismatch")
        diagnostics.append(
            f"harness mismatch: profile requires '{profile.harness}', got '{installed.harness}'"
        )

    if not installed.binary_available:
        reasons.append("binary_unavailable")
        diagnostics.append(f"installed binary unavailable for '{profile.harness}'")

    required_refs = _collect_required_references(profile)
    unresolved = tuple(
        ref
        for ref in required_refs
        if not isinstance(installed.resolved_references.get(ref), str)
        or not installed.resolved_references[ref].strip()
    )
    if unresolved:
        reasons.append("unresolved_references")
        diagnostics.append(f"unresolved references: {', '.join(unresolved)}")

    version_ref = str(profile.harness_version["version_ref"])
    expected_version = installed.resolved_references.get(
        version_ref,
        profile.harness_version.get("expected_version"),
    )
    if expected_version is not None:
        if not installed.installed_version or installed.installed_version != str(expected_version):
            drift_detected = True
            reasons.append("installed_version_drift")
            diagnostics.append(
                f"installed version drift: expected '{expected_version}', "
                f"got '{installed.installed_version}'"
            )

    baseline_flags = _collect_baseline_flags(profile)
    invalid_set = set(profile.invalid_flags) | set(installed.unsupported_flags)

    invalid_used: list[str] = []
    unverified_flags: list[str] = []
    for flag in baseline_flags:
        if flag in invalid_set and flag not in invalid_used:
            invalid_used.append(flag)
        if flag not in installed.available_flags and flag not in unverified_flags:
            unverified_flags.append(flag)

    executable_combos: list[str] = []
    blocked_combos: list[str] = []
    for combo in profile.combinations:
        combo_flags = _extract_cli_flags(combo.flags)
        combo_invalid = [f for f in combo_flags if f in invalid_set]
        combo_missing = [f for f in combo_flags if f not in installed.available_flags]
        for flag in combo_invalid:
            if flag not in invalid_used:
                invalid_used.append(flag)
        if combo.verified:
            for flag in combo_missing:
                if flag not in unverified_flags:
                    unverified_flags.append(flag)

        if (
            combo.verified
            and combo.loading_route in installed.supported_loading_routes
            and not combo_invalid
            and not combo_missing
        ):
            executable_combos.append(combo.combination_id)
        else:
            blocked_combos.append(combo.combination_id)

    if invalid_used:
        reasons.append("invalid_flags_used")
        diagnostics.append(f"invalid or unsupported flags used: {', '.join(invalid_used)}")
    if unverified_flags:
        reasons.append("unverified_flags")
        diagnostics.append(
            f"unverified flags not present in installed harness: {', '.join(unverified_flags)}"
        )

    valid = len(reasons) == 0
    model_ref = str(profile.model_version["model_ref"])
    restricted_evidence: dict[str, Any] = {
        "profile_id": profile.profile_id,
        "revision_digest": profile.revision_digest,
        "harness": profile.harness,
        "snapshot_digest": snapshot_digest,
        "expected_harness_version": str(expected_version) if expected_version is not None else None,
        "resolved_harness_version": installed.installed_version,
        "resolved_model_id": installed.resolved_references.get(model_ref),
        "resolved_references": dict(installed.resolved_references),
        "diagnostics": list(diagnostics),
    }
    if valid:
        combo_by_id = {combo.combination_id: combo for combo in profile.combinations}
        restricted_evidence["resolved_argv_templates"] = {
            cid: list(
                _expand_argv(
                    profile,
                    combo_by_id[cid],
                    installed.resolved_references,
                    extra_vars={"prompt": "{prompt}"},
                )
            )
            for cid in executable_combos
        }

    return ProfileVerification(
        valid=valid,
        profile_id=profile.profile_id,
        revision_digest=profile.revision_digest,
        harness=profile.harness,
        snapshot_digest=snapshot_digest,
        drift_detected=drift_detected,
        unresolved_references=unresolved,
        unverified_flags=tuple(unverified_flags),
        invalid_flags_used=tuple(invalid_used),
        executable_combinations=tuple(executable_combos),
        blocked_combinations=tuple(blocked_combos),
        reasons=tuple(reasons),
        restricted_evidence=restricted_evidence,
    )


def resolve_execution_argv(
    profile: TrialProfile,
    verification: ProfileVerification,
    combination_id: str,
    installed: InstalledHarness,
    *,
    extra_vars: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Resolve an executable argv tuple, refusing unverified profiles or combinations."""
    if (
        not verification.valid
        or verification.profile_id != profile.profile_id
        or verification.revision_digest != profile.revision_digest
        or verification.harness != profile.harness
    ):
        raise UnverifiedProfileError(
            f"Refusing execution for unverified profile '{profile.profile_id}': "
            f"{'; '.join(verification.reasons) or 'digest/id mismatch'}"
        )

    current_snapshot_digest = _installed_snapshot_digest(installed)
    revalidated = verify_profile(profile, installed)
    if (
        not verification.snapshot_digest
        or verification.snapshot_digest != current_snapshot_digest
    ):
        detail = "; ".join(revalidated.reasons) or "installed snapshot mismatch"
        raise UnverifiedProfileError(
            f"Refusing execution for unverified profile '{profile.profile_id}': "
            f"installed snapshot changed since verification ({detail})"
        )

    if not revalidated.valid:
        raise UnverifiedProfileError(
            f"Refusing execution for unverified profile '{profile.profile_id}': "
            f"{'; '.join(revalidated.reasons) or 'revalidation failed'}"
        )

    combo_map = {combo.combination_id: combo for combo in profile.combinations}
    combo = combo_map.get(combination_id)
    if (
        combo is None
        or not combo.verified
        or combination_id not in verification.executable_combinations
        or combination_id not in revalidated.executable_combinations
    ):
        reason = combo.reason if combo and combo.reason else "combination is not verified"
        raise UnverifiedCombinationError(
            f"Refusing execution for unverified combination '{combination_id}' "
            f"on '{profile.harness}': {reason}"
        )

    return _expand_argv(
        profile,
        combo,
        installed.resolved_references,
        extra_vars=extra_vars,
    )


def public_summary(
    profile: TrialProfile,
    verification: ProfileVerification,
) -> dict[str, Any]:
    """Render allowlisted public fields only, omitting machine-local evidence."""
    public_reasons = list(
        dict.fromkeys(_sanitize_public_reason(reason) for reason in verification.reasons)
    )
    return {
        "profile_id": profile.profile_id,
        "revision_digest": profile.revision_digest,
        "harness": profile.harness,
        "valid": verification.valid,
        "drift_detected": verification.drift_detected,
        "executable_combinations": list(verification.executable_combinations),
        "blocked_combinations": list(verification.blocked_combinations),
        "reasons": public_reasons,
    }
