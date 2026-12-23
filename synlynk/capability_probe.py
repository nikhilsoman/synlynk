"""synlynk capability_probe: Invariant 3 fail-closed capability-probed routing and sandbox enforcement."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Set, List, Dict

# Capability Taxonomy Constants
CAP_SHELL = "run:shell"              # Shell/bash subprocess execution
CAP_WORKSPACE_WRITE = "write:workspace" # Filesystem write/modification in worktree
CAP_GH_WRITE = "write:github"        # GitHub API write operations (PRs, issues, reviews)
CAP_NET = "net:external"             # Outbound network connectivity
CAP_REVIEW = "review"                 # Enforce review task permission profiles
CAP_MERGE_AUTHORITY = "merge_authority"  # Authority to execute a PR merge (narrower than CAP_REVIEW)

ALL_CAPABILITIES = {
    CAP_SHELL,
    CAP_WORKSPACE_WRITE,
    CAP_GH_WRITE,
    CAP_NET,
}

# Canonical Harness Capability Profiles
HARNESS_CAPABILITY_PROFILES: Dict[str, Dict[str, bool]] = {
    "claude": {
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: True,
        CAP_NET: True,
        CAP_REVIEW: True,
        CAP_MERGE_AUTHORITY: True,
    },
    "codex": {
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: True,
        CAP_NET: True,
        CAP_REVIEW: True,
        CAP_MERGE_AUTHORITY: True,
    },
    "agy": {
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: True,
        CAP_NET: True,
        CAP_REVIEW: True,
        CAP_MERGE_AUTHORITY: True,
    },
    "grok": {
        # Shell dispatch works via --always-approve + --permission-mode
        # bypassPermissions since #1277; the stale deny predates that fix.
        # CAP_GH_WRITE flipped True 2026-10-04 (gh:#2034): live TC-9 probe
        # (`_run_tc9("grok", live=True)`) passed (mechanism=sandbox_allowed)
        # after the LIVE-13 permission-bypass fix (PRs #1734/#1735). Every
        # prior "sandbox_denied" result in harness_version_history was the
        # non-live stub, not a live measurement.
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: True,
        CAP_NET: True,
        CAP_REVIEW: True,
        CAP_MERGE_AUTHORITY: True,
    },
    # CAP_REVIEW flipped True 2026-12-23 as an explicit owner exception (Nikhil,
    # gh:#5900 comment 7973288415), ahead of the Muse capability-readiness plan:
    # an explicitly forced review dispatch to muse is allowed. Muse stays in
    # capability_policy.shadow_only_harnesses, so capability_status() still
    # reports "shadow" and auto-routing never selects muse for review work.
    "muse": {
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: True,
        CAP_NET: True,
        CAP_REVIEW: True,
        # Merge authority is withheld even under the review owner exception above:
        # a forced pr_merge dispatch to muse must still be refused.
        CAP_MERGE_AUTHORITY: False,
    },
    "local": {
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: False,
        CAP_NET: False,
        CAP_REVIEW: False,
        CAP_MERGE_AUTHORITY: False,
    },
}

def capability_status(harness: str, capability: str) -> str:
    """Report a harness capability as capable, shadow, or incapable.

    A review capability the harness lacks is "shadow" when the harness is listed
    in ``capability_policy.shadow_only_harnesses`` (single source of truth, shared
    with dispatch routing): it is tracked for evidence but must not gate live
    dispatch decisions.
    """
    harness_key = harness.strip().lower()
    norm_cap = normalize_capability_name(capability)
    profile = HARNESS_CAPABILITY_PROFILES.get(harness_key, {})
    # Shadow policy takes precedence over a static "capable" profile.
    if norm_cap == CAP_REVIEW and harness_key in _shadow_only_harnesses():
        return "shadow"
    if profile.get(norm_cap, False):
        return "capable"
    return "incapable"


# Standard Capability Aliases
_CAP_ALIASES = {
    "shell": CAP_SHELL,
    "bash": CAP_SHELL,
    "run:shell": CAP_SHELL,
    "exec": CAP_SHELL,
    "workspace": CAP_WORKSPACE_WRITE,
    "workspace_write": CAP_WORKSPACE_WRITE,
    "write:workspace": CAP_WORKSPACE_WRITE,
    "write": CAP_WORKSPACE_WRITE,
    "gh": CAP_GH_WRITE,
    "gh_write": CAP_GH_WRITE,
    "write:github": CAP_GH_WRITE,
    "github_write": CAP_GH_WRITE,
    "net": CAP_NET,
    "network": CAP_NET,
    "net:external": CAP_NET,
    "external_net": CAP_NET,
    "review": CAP_REVIEW,
    "merge_authority": CAP_MERGE_AUTHORITY,
}

_SHELL_PATTERNS = re.compile(
    r"\b(pytest|test|npm|cargo|make|pip|git|python|go test|run tests|verify|check|build|selftest)\b",
    re.IGNORECASE,
)

_GH_WRITE_PATTERNS = re.compile(
    r"\b(gh pr|gh issue|review pr|merge pr|create pr|open pr|approve pr|pr review)\b",
    re.IGNORECASE,
)

class IncompatibleHarnessCapabilityError(RuntimeError):
    """Raised when a forced harness lacks required capabilities."""
    pass


class NoCapableHarnessError(RuntimeError):
    """Raised when no harness in the fleet satisfies task capabilities."""
    pass


@dataclass
class CapabilityEvaluationResult:
    allowed: bool
    missing_capabilities: List[str] = field(default_factory=list)
    reason: Optional[str] = None


def normalize_capability_name(cap: str) -> str:
    """Normalize a capability string or alias to canonical form."""
    norm = cap.strip().lower()
    return _CAP_ALIASES.get(norm, norm)


def infer_task_required_capabilities(
    task: str,
    task_type: Optional[str] = None,
    requires: Optional[Iterable[str]] = None,
    requires_gh_write: bool = False,
) -> Set[str]:
    """Infer the set of capabilities required to safely execute a task."""
    required: Set[str] = set()

    if requires:
        for req in requires:
            if req:
                required.add(normalize_capability_name(str(req)))

    if requires_gh_write or task_type in {"gh_write", "pr_review", "pr_merge", "issue_comment"}:
        required.add(CAP_GH_WRITE)
        required.add(CAP_SHELL)

    # Typed verdict work (types review, pr_review) requires CAP_REVIEW; shadow-only
    # harnesses are additionally excluded from auto-routing for it in
    # resolve_capable_dispatch_harness(). pr_merge requires the narrower
    # CAP_MERGE_AUTHORITY instead -- a harness can be granted CAP_REVIEW (e.g. the
    # muse owner exception, gh:#5900) without being trusted to execute a merge.
    if task_type in {"review", "pr_review"}:
        required.add(CAP_REVIEW)
    if task_type == "pr_merge":
        required.add(CAP_MERGE_AUTHORITY)

    if task:
        if _GH_WRITE_PATTERNS.search(task):
            required.add(CAP_GH_WRITE)
            required.add(CAP_SHELL)
        if _SHELL_PATTERNS.search(task):
            required.add(CAP_SHELL)

        # Default mutating / development tasks require workspace write
        # Tasks are assumed to be workspace modifications unless explicitly read-only / research
        if not task.strip().lower().startswith(("research", "read", "view", "inspect", "check ")):
            required.add(CAP_WORKSPACE_WRITE)

    return required


def evaluate_harness_capabilities(
    harness: str,
    required_capabilities: Set[str],
    grants: Optional[Iterable[str]] = None,
    revokes: Optional[Iterable[str]] = None,
) -> CapabilityEvaluationResult:
    """Evaluate whether a harness satisfies required capabilities with grant/revoke overrides."""
    harness_key = harness.strip().lower()
    profile = dict(HARNESS_CAPABILITY_PROFILES.get(harness_key, {
        CAP_SHELL: True,
        CAP_WORKSPACE_WRITE: True,
        CAP_GH_WRITE: False,
        CAP_NET: True,
    }))

    if grants:
        for g in grants:
            if g:
                profile[normalize_capability_name(str(g))] = True

    if revokes:
        for r in revokes:
            if r:
                profile[normalize_capability_name(str(r))] = False

    missing = []
    for req in required_capabilities:
        norm_req = normalize_capability_name(req)
        if not profile.get(norm_req, False):
            missing.append(norm_req)

    if missing:
        reason = f"Harness '{harness}' lacks required capability: {', '.join(missing)}"
        return CapabilityEvaluationResult(allowed=False, missing_capabilities=sorted(missing), reason=reason)

    return CapabilityEvaluationResult(allowed=True, missing_capabilities=[], reason=None)


def _runtime_capability_evaluation(
    harness: str,
    required_capabilities: Set[str],
    grants: Optional[Iterable[str]] = None,
    revokes: Optional[Iterable[str]] = None,
) -> CapabilityEvaluationResult:
    """Apply the live capability gate after static profile evaluation."""
    static_result = evaluate_harness_capabilities(
        harness, required_capabilities, grants=grants, revokes=revokes
    )
    if not static_result.allowed:
        return static_result

    missing = [
        normalize_capability_name(capability)
        for capability in required_capabilities
        if not probe_harness_runtime_capability(
            harness, capability, grants=grants, revokes=revokes
        )
    ]
    if missing:
        return CapabilityEvaluationResult(
            allowed=False,
            missing_capabilities=sorted(set(missing)),
            reason=(
                f"Harness '{harness}' failed runtime capability probe: "
                f"{', '.join(sorted(set(missing)))}"
            ),
        )
    return static_result


# In-memory fast probe cache includes overrides to avoid stale grant results.
_PROBE_CACHE: Dict[
    tuple[str, str, tuple[str, ...], tuple[str, ...], bool, bool, bool], tuple[float, bool]
] = {}


def probe_harness_runtime_capability(
    harness: str,
    capability: str,
    ttl_seconds: float = 300.0,
    grants: Optional[Iterable[str]] = None,
    revokes: Optional[Iterable[str]] = None,
) -> bool:
    """Probe whether the harness runtime environment currently satisfies the capability."""
    harness_key = harness.strip().lower()
    norm_cap = normalize_capability_name(capability)
    grant_keys = tuple(sorted(normalize_capability_name(str(g)) for g in (grants or ()) if g))
    revoke_keys = tuple(sorted(normalize_capability_name(str(r)) for r in (revokes or ()) if r))
    grok_shell_disabled = (
        harness_key == "grok"
        and norm_cap == CAP_SHELL
        and os.environ.get("SYNLYNK_GROK_SHELL_DISABLED") == "1"
    )
    pytest_mode = bool(os.environ.get("PYTEST_CURRENT_TEST"))
    cli_name = harness_key
    if harness_key == "local":
        cli_name = "aider"
    elif harness_key == "agy":
        cli_name = "agy"
    has_binary = shutil.which(cli_name) is not None
    cache_key = (
        harness_key,
        norm_cap,
        grant_keys,
        revoke_keys,
        grok_shell_disabled,
        pytest_mode,
        has_binary,
    )
    now = time.time()

    if cache_key in _PROBE_CACHE:
        ts, cached_val = _PROBE_CACHE[cache_key]
        if (now - ts) < ttl_seconds:
            return cached_val

    # Check baseline static profile first
    static_eval = evaluate_harness_capabilities(
        harness_key, {norm_cap}, grants=grant_keys, revokes=revoke_keys
    )
    if not static_eval.allowed:
        _PROBE_CACHE[cache_key] = (now, False)
        return False

    # Check runtime overrides (e.g. environment or binary existence)
    if norm_cap == CAP_SHELL:
        if harness_key == "grok" and os.environ.get("SYNLYNK_GROK_SHELL_DISABLED") == "1":
            allowed = False
            _PROBE_CACHE[cache_key] = (now, allowed)
            return allowed

    # If binary is found or standard mock/test mode, accept True
    res = True if has_binary or os.environ.get("PYTEST_CURRENT_TEST") else False
    _PROBE_CACHE[cache_key] = (now, res)
    return res


_SHADOW_ONLY_DEFAULT = frozenset({"muse"})


def _shadow_only_harnesses() -> frozenset:
    """Return harnesses restricted to shadow/advisory work from policy."""
    current = os.getcwd()
    while True:
        candidate = os.path.join(current, ".synlynk", "policy.json")
        if os.path.isfile(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as handle:
                    policy = json.load(handle)
                if not isinstance(policy, dict):
                    return _SHADOW_ONLY_DEFAULT
                capability = policy.get("capability_policy", {})
                if not isinstance(capability, dict):
                    return _SHADOW_ONLY_DEFAULT
                if "shadow_only_harnesses" not in capability:
                    return _SHADOW_ONLY_DEFAULT
                value = capability["shadow_only_harnesses"]
                if not isinstance(value, list):
                    return _SHADOW_ONLY_DEFAULT
                return frozenset(str(name).strip().lower() for name in value if str(name).strip())
            except (OSError, ValueError):
                return _SHADOW_ONLY_DEFAULT
        parent = os.path.dirname(current)
        if parent == current:
            return _SHADOW_ONLY_DEFAULT
        current = parent


def resolve_capable_dispatch_harness(
    candidate_harness: str,
    task: str,
    required_capabilities: Optional[Set[str]] = None,
    requires: Optional[Iterable[str]] = None,
    force_agent: bool = False,
    fallback_chain: Optional[List[str]] = None,
    grants: Optional[Iterable[str]] = None,
    revokes: Optional[Iterable[str]] = None,
    task_type: Optional[str] = None,
    requires_gh_write: bool = False,
    excluded_harnesses: Optional[Iterable[str]] = None,
) -> str:
    """Resolve a capable harness prior to dispatch, enforcing fail-closed semantics.

    Untyped GitHub-write work is never auto-routed to a shadow-only harness;
    ordinary untyped implement/test work still can be. Review work is never
    auto-routed to a shadow-only harness, but an explicitly forced dispatch
    (``force_agent``) may target one when its profile grants CAP_REVIEW.
    """
    if required_capabilities is None:
        required_capabilities = infer_task_required_capabilities(
            task=task,
            task_type=task_type,
            requires=requires,
            requires_gh_write=requires_gh_write,
        )
    excluded_set = {h.strip().lower() for h in (excluded_harnesses or ())}
    if CAP_GH_WRITE in required_capabilities and not task_type and not force_agent:
        excluded_set |= _shadow_only_harnesses()
    # Review work is never auto-routed to a shadow-only harness. Only an explicit
    # forced dispatch (force_agent) may send review work to one — the 2026-12-23
    # owner exception for muse relies on this split.
    if CAP_REVIEW in required_capabilities and not force_agent:
        excluded_set |= _shadow_only_harnesses()
    if candidate_harness.lower() in excluded_set:
        if force_agent:
            raise IncompatibleHarnessCapabilityError(
                f"Dispatch refused: forced harness '{candidate_harness}' is excluded from this dispatch."
            )
        candidate_eligible = False
    else:
        candidate_eligible = True

    if candidate_eligible:
        eval_result = _runtime_capability_evaluation(
            candidate_harness,
            required_capabilities,
            grants=grants,
            revokes=revokes,
        )
        if eval_result.allowed:
            return candidate_harness
    else:
        eval_result = _runtime_capability_evaluation(
            candidate_harness,
            required_capabilities,
            grants=grants,
            revokes=revokes,
        )

    # Candidate does NOT satisfy requirements (or is excluded and force_agent is False)
    if force_agent:
        missing_str = ", ".join(eval_result.missing_capabilities)
        reason = eval_result.reason or (
            f"Harness '{candidate_harness}' lacks required capabilities: {missing_str}"
        )
        raise IncompatibleHarnessCapabilityError(f"Dispatch refused: {reason}")

    # Autonomous rerouting through fallback chain
    if fallback_chain is None:
        # Default priority fallback order
        fallback_chain = ["codex", "agy", "claude", "grok", "local"]

    for alt_harness in fallback_chain:
        if alt_harness == candidate_harness or alt_harness.lower() in excluded_set:
            continue
        alt_eval = _runtime_capability_evaluation(
            alt_harness,
            required_capabilities,
            grants=grants,
            revokes=revokes,
        )
        if alt_eval.allowed:
            return alt_harness

    # If no harness in chain satisfies requirements
    missing_str = ", ".join(eval_result.missing_capabilities)
    raise NoCapableHarnessError(
        f"Dispatch failed: no harness in fleet satisfies required capabilities: {missing_str} for task {task!r}."
    )

