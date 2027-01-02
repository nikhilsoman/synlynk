"""synlynk dispatch: preflight gates, agent dispatch, exec wrapper."""

import hashlib
import glob
import hmac
import inspect
import json
import logging
import math
import os
import random
import re
import secrets
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import sys
import threading
import tempfile
import time
from contextlib import nullcontext
from typing import List, Optional, Sequence, Tuple

from synlynk.providers import HarnessEnvResolution, resolve_gateway_profile

from synlynk import _constants as _synlynk_constants
from synlynk._constants import (
    DISPATCH_PASS_ENV_ALLOWLIST,
    GH_WRITE_HARNESS_PRIORITY as _GH_WRITE_HARNESS_PRIORITY,
    HARNESS_CAPABILITY_BASELINES,
    _CODEX_NETWORK_PERMISSION,
    augment_path_for_harnesses,
)
from synlynk._lazy import pkg as _pkg
from synlynk.dispatch_circuit_breaker import PREFLIGHT_BLOCKED
from synlynk.harness_adapters.base import PermissionEnforcementError
from synlynk.container_exec import (
    ContainerExecError,
    read_container_id,
    resolve_container_image,
    wrap as wrap_container,
)
from synlynk.process_lifecycle import (
    TerminationResult,
    capture_termination_domain,
    terminate_job_domain,
)


def _fence_hints(existing=None):
    """Copy caller hints and append a Vizor URL when the port file exists."""
    hints = list(existing or [])
    try:
        from synlynk.vizor_daemon import fence_hint

        hint = fence_hint()
    except Exception:
        hint = None
    if hint and hint not in hints:
        hints.append(hint)
    return hints

_ORG_ROLE_TO_BASELINE_ROLE = {
    "dev": "builder",
    "qa": "verifier",
    "architect": "architect",
    "tpm": "architect",
    "pm": "architect",
    "designer": "builder",
    "marketing": "builder",
    "synlynk-bot": "builder",
}

_STARTUP_FAILOVER_ORDER = ("codex", "agy", "claude")
_CODEX_REVIEW_WRITABLE_ROOTS = "sandbox_workspace_write.writable_roots=[]"
DISPATCH_GROK_SANDBOX_PROFILE = "synlynk-dispatch"
_GROK_SANDBOX_MARK_START = "# synlynk-dispatch-sandbox:start"
_GROK_SANDBOX_MARK_END = "# synlynk-dispatch-sandbox:end"


def default_sandbox_writable_paths() -> list[str]:
    """Extra directories a dispatch sandbox may write outside the worktree.

    ``~/.synlynk/gh-shim`` is where ``install_shim()`` / ``write_shim()`` place
    the durable ``gh`` guard. Without this grant, a job that self-installs the
    shim hits ``PermissionError: [Errno 1] Operation not permitted`` (gh:#5242).
    """
    return [os.path.expanduser("~/.synlynk/gh-shim")]


def sandbox_writable_allows(path: str, roots: Optional[Sequence[str]] = None) -> bool:
    """Return whether ``path`` is the same as or under a sandbox writable root."""
    candidate = os.path.normcase(os.path.realpath(os.path.expanduser(path)))
    allowed = list(roots) if roots is not None else default_sandbox_writable_paths()
    for root in allowed:
        base = os.path.normcase(os.path.realpath(os.path.expanduser(root)))
        if candidate == base or candidate.startswith(base + os.sep):
            return True
    return False


def render_grok_dispatch_sandbox_profile(paths: Optional[Sequence[str]] = None) -> str:
    """Render a Grok sandbox profile that extends workspace with the allowlist."""
    roots = list(paths) if paths is not None else default_sandbox_writable_paths()
    rendered = ", ".join(json.dumps(path) for path in roots)
    return (
        f"{_GROK_SANDBOX_MARK_START}\n"
        f"[profiles.{DISPATCH_GROK_SANDBOX_PROFILE}]\n"
        'extends = "workspace"\n'
        f"read_write = [{rendered}]\n"
        f"{_GROK_SANDBOX_MARK_END}\n"
    )


def ensure_grok_dispatch_sandbox(worktree_path: str) -> str:
    """Write the dispatch sandbox profile into the job worktree and return its name."""
    grok_dir = os.path.join(worktree_path, ".grok")
    os.makedirs(grok_dir, mode=0o755, exist_ok=True)
    path = os.path.join(grok_dir, "sandbox.toml")
    block = render_grok_dispatch_sandbox_profile()
    existing = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            existing = handle.read()
    start = existing.find(_GROK_SANDBOX_MARK_START)
    end = existing.find(_GROK_SANDBOX_MARK_END)
    if start != -1 and end != -1 and end >= start:
        end = end + len(_GROK_SANDBOX_MARK_END)
        if end < len(existing) and existing[end] == "\n":
            end += 1
        updated = existing[:start] + block + existing[end:]
    else:
        prefix = existing.rstrip() + "\n\n" if existing.strip() else ""
        updated = prefix + block
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(updated)
    try:
        result = subprocess.run(
            ["git", "-C", worktree_path, "rev-parse", "--git-path", "info/exclude"],
            capture_output=True, text=True, check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            exclude_path = result.stdout.strip()
            if not os.path.isabs(exclude_path):
                exclude_path = os.path.join(worktree_path, exclude_path)
            with open(exclude_path, "a+", encoding="utf-8") as handle:
                handle.seek(0)
                existing_excludes = handle.read().splitlines()
                if "/.grok/sandbox.toml" not in existing_excludes:
                    handle.write(("\n" if existing_excludes else "") + "/.grok/sandbox.toml\n")
    except (OSError, subprocess.SubprocessError, TypeError, AttributeError):
        pass
    return DISPATCH_GROK_SANDBOX_PROFILE


def codex_sandbox_writable_root_flags(
    read_only: bool = False, existing_flags: Optional[Sequence[str]] = None
) -> list[str]:
    """Codex ``-c`` overrides that add the default writable-path allowlist.

    Review dispatches keep ``writable_roots=[]`` so this returns nothing when
    ``read_only`` is set.
    """
    if read_only or any(
        "sandbox_workspace_write.writable_roots=" in flag for flag in (existing_flags or [])
    ):
        return []
    roots = default_sandbox_writable_paths()
    if not roots:
        return []
    rendered = "[" + ",".join(json.dumps(path) for path in roots) + "]"
    return ["-c", f"sandbox_workspace_write.writable_roots={rendered}"]


def _install_durable_gh_shim() -> Optional[str]:
    """Install ``~/.synlynk/gh-shim`` from the dispatcher, before the job sandbox applies.

    The parent is outside the job sandbox, so this is the path that does not
    need a one-off grant. A sandboxed parent that cannot write the directory
    leaves installation to the job, which holds the writable-path grant.
    """
    try:
        from synlynk.gh_shim import install_shim
        return install_shim()
    except OSError:
        return None
_LOCAL_PILOT_RECEIPT_KEY = secrets.token_bytes(32)


def _seal_local_pilot_receipt(payload: dict) -> dict:
    """Authenticate an in-process pilot admission decision."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(_LOCAL_PILOT_RECEIPT_KEY, canonical, hashlib.sha256).hexdigest()
    return {**payload, "_signature": signature}


def _verify_local_pilot_receipt(receipt: dict) -> bool:
    signature = receipt.get("_signature")
    if not isinstance(signature, str):
        return False
    payload = {key: value for key, value in receipt.items() if key != "_signature"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected = hmac.new(_LOCAL_PILOT_RECEIPT_KEY, canonical, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)

# Model selection is deliberately independent from workspace role and harness.
# These are adapter-facing defaults; an explicit ``model`` always wins.
MODEL_TIER_FAST = "fast"
MODEL_TIER_PRO = "pro"
MODEL_TIER_REASONING = "reasoning"
MODEL_TIERS = (MODEL_TIER_FAST, MODEL_TIER_PRO, MODEL_TIER_REASONING)


def _start_dispatch_circuit_breaker_watchdog(proc, job: dict, config: Optional[dict] = None) -> threading.Event:
    """Watch one dispatched process for in-flight circuit-breaker breaches.

    Bare dispatches cannot rely on the watch daemon (or another CLI command)
    to reconcile their running job.  Keep this watchdog tied to the process so
    Invariant 2 is enforced for the lifetime of every dispatch.
    """
    config = config or {}
    interval = float(config.get("watch_interval_seconds", 30) or 30)
    interval = max(0.1, interval)
    stop_event = threading.Event()

    def watch() -> None:
        try:
            from synlynk.circuit_breaker import evaluate_job_circuit_breaker

            while not stop_event.wait(interval):
                try:
                    if proc.poll() is not None:
                        return
                except (AttributeError, OSError):
                    # Test doubles and unusual process wrappers may not expose
                    # poll(); let the evaluator make the authoritative check.
                    pass

                try:
                    result = evaluate_job_circuit_breaker(
                        job,
                        config=config,
                        process=proc,
                    )
                except Exception as exc:
                    # A watchdog must never turn a completed dispatch into a
                    # false failure; the daemon reconciliation path remains a
                    # fallback for malformed/temporarily unreadable state.
                    continue
                if result.tripped:
                    # The evaluator normally stamps these fields itself. Keep
                    # the watchdog's terminal marker explicit so persistence
                    # cannot race with a reconciliation pass.
                    job["status"] = "circuit_breaker_tripped"
                    job["circuit_breaker_result"] = asdict(result)
                    load_jobs = _pkg("_load_jobs")
                    save_jobs = _pkg("_save_jobs")
                    if load_jobs and save_jobs:
                        try:
                            jobs = load_jobs()
                            for index, saved_job in enumerate(jobs):
                                if saved_job.get("id") == job.get("id"):
                                    jobs[index] = dict(job)
                                    break
                            save_jobs(jobs)
                        except Exception:
                            # The critical in-memory state and process kill
                            # must not depend on optional flat-file persistence.
                            pass
                    return
        finally:
            stop_event.set()

    threading.Thread(
        target=watch,
        name=f"synlynk-circuit-breaker-{job.get('id', 'unknown')}",
        daemon=True,
    ).start()
    return stop_event


def _job_purpose(role: str | None, task_type: str | None, *, explicit: bool = True) -> str:
    """Classify provenance from dispatch's explicit role and task type."""
    if task_type == "shadow-review":
        return "shadow_review"
    if not explicit:
        return "other"
    if role == "qa" and task_type == "review":
        return "review"
    if role == "dev" and task_type in {
        "implement", "test", "css", "templates", "content", "subpages",
        "canvas", "js", "infra", "refactor", "cli-plumbing",
    }:
        return "implementation"
    return "other"

_DEFAULT_MODELS_BY_TIER = {
    MODEL_TIER_FAST: {
        "claude": "claude-haiku-4-5-20251001",
        "agy": "gemini-4-hydrogen-medium",
        "codex": "gpt-5.6-luna",
        "grok": "grok-4.6",
        "local": "qwen2.5",
    },
    MODEL_TIER_PRO: {
        "claude": "claude-sonnet-5",
        "agy": "gemini-4-hydrogen-high",
        "codex": "gpt-6.1-terra",
        "grok": "grok-4.7",
        "local": "qwen2.5",
    },
    MODEL_TIER_REASONING: {
        "claude": "claude-opus-5-5",
        "agy": "gemini-4-hydrogen-high",
        "codex": "gpt-6.2-sol",
        "grok": "grok-4.7",
        "local": "deepseek-r1",
    },
}

_DENIED_HARNESS_MODEL_PAIRS = {
    ("agy", "claude-opus-4-6-thinking"): (
        "claude-opus-4-6-thinking is not supported on the agy harness (always fails; #2592). "
        "Use gemini-4-hydrogen-high or omit --model."
    ),
}

_CODE_WRITING_TASK_TYPES = frozenset({
    "implement",
    "test",
    "refactor",
    "cli-plumbing",
    "infra",
    "js",
    "canvas",
})

_HAIKU_MIN_IMPLEMENT_BRIEF_CHARS = 300


def _is_haiku_model(model_id: Optional[str]) -> bool:
    """Return True if model_id is a Haiku-class (FAST tier Claude) model."""
    normalized = (model_id or "").strip().lower()
    if not normalized:
        return False
    fast_claude = _DEFAULT_MODELS_BY_TIER.get(MODEL_TIER_FAST, {}).get("claude", "").lower()
    return "haiku" in normalized or (bool(fast_claude) and normalized == fast_claude)


def _preflight_local_silent(config_path=None) -> bool:
    """Return whether the local oMLX endpoint is reachable without printing."""
    try:
        from synlynk.local_agent import _health_check, _load_local_config

        config = _load_local_config(config_path)
        health = _health_check(
            config["endpoint"],
            timeout=3,
            api_key=os.environ.get("OPENAI_API_KEY"),
        )
        return bool(health.get("reachable", False))
    except Exception:
        return False


def _get_local_capability_score(task_type: str, db) -> float:
    """Return the latest local capability score, or zero when unavailable."""
    try:
        row = db.execute(
            "SELECT weighted_score FROM capability_scores "
            "WHERE agent='local' AND (discipline=? OR stage=?) "
            "ORDER BY last_seen DESC LIMIT 1",
            (task_type, task_type),
        ).fetchone()
        return float(row[0]) if row and row[0] is not None else 0.0
    except Exception:
        # Older/private ledgers may expose the task_type/score shape described
        # by the routing design instead of the current capability view.
        try:
            row = db.execute(
                "SELECT score FROM capability_scores "
                "WHERE agent='local' AND task_type=? "
                "ORDER BY recorded_at DESC LIMIT 1",
                (task_type,),
            ).fetchone()
            return float(row[0]) if row and row[0] is not None else 0.0
        except Exception:
            return 0.0


def _read_local_fallback(config_path=".synlynk/workspace.json") -> str:
    """Read the configured auto-routing fallback, defaulting to ``agy``."""
    try:
        with open(config_path) as handle:
            fallback = json.load(handle).get("local_fallback", "agy")
        return fallback if isinstance(fallback, str) and fallback else "agy"
    except Exception:
        return "agy"


def _read_local_threshold(config_path=".synlynk/workspace.json") -> float:
    """Read the local auto-routing threshold, defaulting to ``0.5``."""
    try:
        with open(config_path) as handle:
            threshold = float(json.load(handle).get("local_auto_threshold", 0.5))
        return min(1.0, max(0.0, threshold))
    except Exception:
        return 0.5


def _eligible_harnesses_for_task_type(task_type: str, config_path: str = ".synlynk/policy.json") -> list[str]:
    """Read the primary + fallback harness list for a task_type from policy.json.

    Returns [] if policy.json is missing, malformed, or the task_type has no
    entry — callers must fall back to _read_local_fallback() in that case.
    """
    try:
        with open(config_path) as handle:
            policy = json.load(handle)
        allocation = policy["overrides"]["dev_authority"]["task_allocation"].get(task_type)
        if not allocation:
            return []
        harnesses = [allocation["harness"]] + list(allocation.get("fallback", []))
        return [h for h in harnesses if h != "local"]
    except Exception:
        return []


def _filter_review_collision_harnesses(
    eligible_harnesses: Sequence[str],
    *,
    task_type: Optional[str],
    task: str,
    db_conn,
    role: Optional[str] = None,
) -> list[str]:
    """Remove the PR implementer from a review router candidate pool.

    Cross-harness review is a pre-routing constraint: the implementer's
    harness must never reach ``LiveQueryRouter`` as a review candidate. The
    implementation identity is resolved from the same dispatch provenance
    used by the merge gate, with a native-session cost row as a fallback.
    Missing or ambiguous provenance is deliberately non-blocking here; the
    existing merge gate remains authoritative when the review is submitted.
    """
    if task_type not in {"review", "pr_review"} and role != "pm":
        return list(eligible_harnesses)

    excluded = set()
    try:
        from synlynk.db import (
            _implementation_identity_from_native_cost_entry,
            _implementation_job_from_branch,
            _job_execution_identity,
        )

        for pr_number in _explicit_pr_numbers(task):
            job_id = _implementation_job_from_branch(db_conn, pr_number)
            identity = _job_execution_identity(db_conn, job_id) if job_id else (None, None)
            if not any(identity):
                identity = _implementation_identity_from_native_cost_entry(db_conn, pr_number)
            harness = identity[0]
            if harness:
                excluded.add(harness.strip().lower())
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return list(eligible_harnesses)

    return [harness for harness in eligible_harnesses if harness.strip().lower() not in excluded]


def _filter_dispatch_harnesses(
    harnesses: list[str],
    *,
    task: str = "",
    task_type: Optional[str] = None,
    requires: Optional[list] = None,
    grants: Optional[list] = None,
    revokes: Optional[list] = None,
    requires_gh_write: bool = False,
) -> list[str]:
    """Remove candidates that cannot physically satisfy this dispatch.

    Policy eligibility is a learned/routing pool, not a capability grant. Do
    this static capability gate before the pool reaches ``LiveQueryRouter`` so
    an incapable harness cannot win round-robin selection and fail later.
    """
    from synlynk.capability_probe import (
        CAP_GH_WRITE,
        evaluate_harness_capabilities,
        infer_task_required_capabilities,
    )

    required = infer_task_required_capabilities(
        task=task,
        task_type=task_type,
        requires=requires,
        requires_gh_write=requires_gh_write,
    )
    baselines_map = _pkg("HARNESS_CAPABILITY_BASELINES", HARNESS_CAPABILITY_BASELINES)
    filtered = []
    for harness in harnesses:
        baseline = baselines_map.get(harness, {})
        # GitHub-write capability is a hard baseline fact; grants may widen
        # tool permissions but cannot make an unavailable harness available.
        if CAP_GH_WRITE in required and not baseline.get("can_gh_write", False):
            continue
        evaluation = evaluate_harness_capabilities(
            harness, required, grants=grants, revokes=revokes
        )
        if evaluation.allowed:
            filtered.append(harness)
    if CAP_GH_WRITE in required:
        gh_priority = _pkg(
            "GH_WRITE_HARNESS_PRIORITY",
            ("codex", "grok", "claude", "agy", "muse"),
        )
        priority = {harness: index for index, harness in enumerate(gh_priority)}
        filtered.sort(key=lambda harness: priority.get(harness, len(priority)))
    return filtered


# Last auto-routing fallback, consumed by the CLI when it records the job.
# Overwritten on the next fallback. Never changes the harness that was chosen.
_pending_routing_fallback: Optional[dict] = None
_pending_local_pilot_receipt: Optional[dict] = None


def take_local_pilot_receipt() -> Optional[dict]:
    """Consume the Local Pilot cohort decision for the dispatch being started."""
    global _pending_local_pilot_receipt
    receipt = _pending_local_pilot_receipt
    _pending_local_pilot_receipt = None
    return receipt


def _log_routing_fallback(message: str, *, requested: str, actual: str) -> None:
    """Record a routing fallback in sentinel.md and for the upcoming job row.

    Stdout already prints ``message``. This only adds the durable copy.
    A sentinel write failure must not change the harness that was chosen.
    """
    global _pending_routing_fallback
    _pending_routing_fallback = {
        "requested_harness": requested,
        "actual_harness": actual,
        "fallback_reason": message,
    }
    try:
        write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
        write_alert(
            "WARN",
            "DISPATCH_ROUTING_FALLBACK",
            (
                f"{message} (requested_harness={requested}, "
                f"actual_harness={actual})"
            ),
            os.path.join(".synlynk", "sentinel.md"),
        )
    except Exception:
        return


def take_routing_fallback(actual_harness: Optional[str] = None) -> Optional[dict]:
    """Return the pending fallback when it matches ``actual_harness``, and always clear it.

    Pass ``actual_harness=None`` to discard a decision that will not be
    stored on a job (dry-run). A mismatch also discards the decision: an
    abandoned or unrelated dispatch must not keep the record pending for a
    later job that happens to use the same harness.
    """
    global _pending_routing_fallback
    pending = _pending_routing_fallback
    _pending_routing_fallback = None
    if pending is None:
        return None
    if actual_harness is not None and pending.get("actual_harness") != actual_harness:
        return None
    return pending


def _resolve_dispatch_agent(
    requested_agent,
    task_type: str,
    db,
    config_path: str = ".synlynk/workspace.json",
    *,
    task: str = "",
    role: Optional[str] = None,
    requires_gh_write: bool = False,
    pilot_class: Optional[str] = None,
    dispatch_key: Optional[str] = None,
    scope_paths: Optional[list[str]] = None,
    requested_model: Optional[str] = None,
    review_fallback_enabled: bool = True,
) -> str:
    """Resolve ``auto`` to the isolated local pilot only for admitted work."""
    global _pending_local_pilot_receipt
    _pending_local_pilot_receipt = None
    if requested_agent is not None and requested_agent != "auto":
        return requested_agent

    configured_harnesses = _eligible_harnesses_for_task_type(task_type)
    eligible = configured_harnesses
    eligible = _filter_review_collision_harnesses(
        eligible,
        task_type=task_type,
        task=task,
        db_conn=db,
        role=role,
    )
    policy_eligible = list(eligible)
    eligible = _filter_dispatch_harnesses(
        eligible,
        task=task,
        task_type=task_type,
        requires_gh_write=requires_gh_write,
    )
    if task_type == "review" and requires_gh_write and configured_harnesses:
        targets = _explicit_pr_numbers(task)
        if len(targets) == 1:
            from synlynk.review_fallback import _eligible, handle_initial_exhaustion

            if eligible:
                review_models = _eligible(db, targets[0], task, model_override=requested_model)
                eligible = [harness for harness in eligible if harness in review_models]
            if not eligible:
                if review_fallback_enabled:
                    handle_initial_exhaustion(db, targets[0])
                raise RuntimeError(f"No eligible review harness for PR #{targets[0]}")
    if not eligible and policy_eligible:
        from synlynk.capability_probe import NoCapableHarnessError

        raise NoCapableHarnessError(
            f"Dispatch failed: no eligible harness can satisfy task {task!r}"
        )
    if len(eligible) > 1:
        from synlynk.routing import LiveQueryRouter, SUB_FLOOR_GUARDED_TASK_TYPES
        router = LiveQueryRouter()
        if not review_fallback_enabled:
            router._persist_rotation = False
        fallback = router.select(eligible, task_type, db)
        if (
            router.last_selection.get("sub_floor")
            and (requires_gh_write or task_type in SUB_FLOOR_GUARDED_TASK_TYPES)
        ):
            from synlynk.routing import sub_floor_exploration_mode

            if sub_floor_exploration_mode() == "enforce":
                raise RuntimeError(
                    "sub-floor exploration requires human approval before dispatch "
                    f"of {task_type!r} via {fallback!r}"
                )
    elif eligible:
        fallback = eligible[0]
    else:
        fallback = _read_local_fallback(config_path)

    def _return_resolved(target: str) -> str:
        """Log the harness dispatch actually returns, never a rejected attempt."""
        if len(eligible) > 1 and review_fallback_enabled:
            try:
                from synlynk.target_selector import record_observe_decision

                record_observe_decision(db, task_type, eligible, target)
            except Exception:
                logging.getLogger(__name__).debug(
                    "routing observe log skipped", exc_info=True
                )
        return target

    def _record_fallback(message: str, *, actual: str) -> None:
        if review_fallback_enabled:
            _log_routing_fallback(message, requested="local", actual=actual)

    # Preserve established auto-routing for callers that have not explicitly
    # opted a task into the graduated pilot. The Local Pilot is an additive,
    # narrow cohort; it must not redefine the legacy `auto` contract.
    if pilot_class is None:
        threshold = _read_local_threshold(config_path)
        if not _preflight_local_silent():
            message = f"Routing to: {fallback} (local oMLX unreachable)"
            print(message)
            _record_fallback(message, actual=fallback)
            return _return_resolved(fallback)
        score = _get_local_capability_score(task_type, db)
        if score >= threshold:
            print(f"Routing to: local (tier-0, capability score: {score:.2f})")
            return _return_resolved("local")
        message = (
            f"Routing to: {fallback} (local capability score {score:.2f} "
            f"< threshold {threshold:.2f})"
        )
        print(message)
        _record_fallback(message, actual=fallback)
        return _return_resolved(fallback)

    from synlynk.local_pilot import (
        REBASELINE_SHARE,
        evaluate_local_pilot,
        evaluate_rebaseline,
        load_pilot_runtime,
    )
    from synlynk.local_pilot_ledger import (
        active_resume_authorization_matches_runtime,
        load_pilot_status,
    )

    try:
        runtime = load_pilot_runtime(os.getcwd())
        rebaseline = evaluate_rebaseline(load_pilot_status(db))
        if runtime.get("max_concurrent") != 1:
            raise ValueError("runtime_concurrency_disagrees_with_rebaseline_cap")
        if runtime["share"] != REBASELINE_SHARE or rebaseline.share != REBASELINE_SHARE:
            raise ValueError("runtime_share_disagrees_with_rebaseline_cap")
        decision = evaluate_local_pilot(
            enabled=runtime["enabled"],
            qualified=runtime["qualified"],
            isolated=runtime["isolated"],
            pilot_class=pilot_class,
            role=role,
            requires_gh_write=requires_gh_write,
            share=rebaseline.share,
            dispatch_key=dispatch_key or hashlib.sha256(task.encode("utf-8")).hexdigest(),
            task=task,
            scope_paths=scope_paths,
            rebaseline=True,
        )
        if not rebaseline.allow_admission:
            decision = type(decision)(False, rebaseline.reason, pilot_class=pilot_class)
    except Exception as exc:
        message = f"Routing to: {fallback} (local pilot: rebaseline ledger unavailable: {exc})"
        print(message)
        _record_fallback(message, actual=fallback)
        return _return_resolved(fallback)
    if not decision.route_local:
        message = f"Routing to: {fallback} (local pilot: {decision.reason})"
        print(message)
        _record_fallback(message, actual=fallback)
        return _return_resolved(fallback)
    try:
        from synlynk.local_agent import resolve_effective_local_model

        model_resolution = resolve_effective_local_model(
            config_path=os.path.join(os.getcwd(), ".agents", "local.json"),
            requested_model=requested_model,
            require_live_inventory=True,
        )
    except Exception as exc:
        # Resolver diagnostics classify auth/inventory failures and never
        # include the configured credential. A failed preflight is a frontier
        # route, not a host-side local attempt.
        message = f"Routing to: {fallback} (local model preflight failed: {exc})"
        print(message)
        _record_fallback(message, actual=fallback)
        return _return_resolved(fallback)
    if model_resolution["effective_model"] not in runtime["qualified_models"]:
        message = f"Routing to: {fallback} (resolved local model is not pilot-qualified)"
        print(message)
        _record_fallback(message, actual=fallback)
        return _return_resolved(fallback)
    if not active_resume_authorization_matches_runtime(
        db,
        share=REBASELINE_SHARE,
        max_concurrent=1,
        effective_model=model_resolution["effective_model"],
    ):
        message = f"Routing to: {fallback} (local pilot: active resume authorization required)"
        print(message)
        _record_fallback(message, actual=fallback)
        return _return_resolved(fallback)
    score = _get_local_capability_score(task_type, db)
    _pending_local_pilot_receipt = _seal_local_pilot_receipt({
        "route_local": True,
        "reason": decision.reason,
        "cohort": rebaseline.cohort,
        "pilot_class": decision.pilot_class,
        "share": decision.share,
        "bucket": decision.bucket,
        "dispatch_key_sha256": hashlib.sha256(
            str(dispatch_key or task).encode("utf-8")
        ).hexdigest(),
        "dispatch_key": str(dispatch_key or task),
        "task_sha256": hashlib.sha256(task.encode("utf-8")).hexdigest(),
        "role": role,
        "scope_paths": list(scope_paths or []),
        "requested_model": requested_model,
        "qualified_models": runtime["qualified_models"],
        "effective_model": model_resolution["effective_model"],
        "edit_format": model_resolution["edit_format"],
        "model_health": model_resolution["health"],
        "historical_capability_score": score,
        "frontier_fallback": fallback,
    })
    print(f"Routing to: local (pilot {decision.share:.0%}; capability score: {score:.2f})")
    return _return_resolved("local")


def ast_blast_radius_score(report: Optional[dict]) -> int:
    """Return a stable, conservative score from a Graphify impact report."""
    if not report:
        return 0
    return sum(
        len(report.get(key) or [])
        for key in ("target_nodes", "upstream_callers", "downstream_callees", "associated_tests")
    )


def _impact_targets(task: str, scope_paths: Optional[Sequence[str]] = None) -> list:
    """Extract likely Graphify targets without requiring a Graphify installation."""
    targets = list(scope_paths or [])
    targets.extend(re.findall(r"(?:[\w.-]+/)+[\w.-]+\.(?:py|js|ts|tsx|go|rs)", task or ""))
    # Symbols are useful when a task names one explicitly, but avoid treating
    # ordinary prose words as graph targets.
    targets.extend(re.findall(r"(?:[A-Za-z_]\w*\.)?[A-Za-z_]\w*\([^)]*\)", task or ""))
    return list(dict.fromkeys(targets))


def calculate_dispatch_impact(
    task: str,
    repo_root: Optional[str] = None,
    scope_paths: Optional[Sequence[str]] = None,
) -> dict:
    """Calculate the aggregate Graphify blast radius for a dispatch task.

    Missing Graphify data is intentionally a zero-score result so dispatch
    remains usable in zero-dependency/local-only environments.
    """
    from synlynk.impact import calculate_impact

    root = repo_root or os.getcwd()
    reports = []
    for target in _impact_targets(task, scope_paths):
        try:
            reports.append(calculate_impact(root, target))
        except Exception:
            continue
    return {"score": sum(ast_blast_radius_score(report) for report in reports), "reports": reports}


def resolve_model_tier(
    task: str,
    impact_score: int = 0,
    role: Optional[str] = None,
    task_type: Optional[str] = None,
    target_ids: Optional[Sequence[str]] = None,
    repo_root: Optional[str] = None,
) -> str:
    """Resolve fast/pro/reasoning from intent and AST blast radius.

    Tier 1 is the inexpensive leaf path, Tier 2 covers multi-file work, and
    Tier 3 reserves frontier reasoning for architecture/spec/root-cause work.
    """
    text = (task or "").lower()
    normalized_task_type = (task_type or "").strip().lower()
    reasoning_terms = ("architecture", "architectural", "spec", "reasoning", "root cause", "forensic")
    if role in {"architect", "pm", "tpm"} or normalized_task_type in {"spec", "architecture", "forensics", "reasoning"}:
        return MODEL_TIER_REASONING
    if any(term in text for term in reasoning_terms):
        return MODEL_TIER_REASONING
    if (
        impact_score > 12
        or len(_impact_targets(task)) > 1
        or any(term in text for term in ("multi-file", "repo-wide", "refactor"))
        or normalized_task_type in _CODE_WRITING_TASK_TYPES
    ):
        tier = MODEL_TIER_PRO
    else:
        tier = MODEL_TIER_FAST
    if tier == MODEL_TIER_FAST and _targets_hit_god_neighborhood(target_ids, repo_root):
        return MODEL_TIER_PRO
    return tier


def _targets_hit_god_neighborhood(target_ids: Optional[Sequence[str]], repo_root: Optional[str]) -> bool:
    if not target_ids or not repo_root:
        return False
    try:
        from synlynk.graph_cache import god_neighborhood_ids
        gods = god_neighborhood_ids(repo_root)
    except Exception:
        return False
    return any(str(target) in gods for target in target_ids)


def resolve_dispatch_model(
    harness: str,
    task: str,
    role: Optional[str] = None,
    task_type: Optional[str] = None,
    model: Optional[str] = None,
    model_tier: Optional[str] = None,
    repo_root: Optional[str] = None,
    scope_paths: Optional[Sequence[str]] = None,
    require_live_inventory: bool = False,
    live_model_ids: Optional[Sequence[str]] = None,
) -> dict:
    """Resolve model metadata while keeping role and harness untouched."""
    if model_tier is not None and model_tier not in MODEL_TIERS:
        raise ValueError(f"Unknown model tier: {model_tier!r}; expected one of {MODEL_TIERS}")
    impact = calculate_dispatch_impact(task, repo_root=repo_root, scope_paths=scope_paths)
    target_ids = []
    if not model:
        for report in impact["reports"]:
            for node in (report or {}).get("target_nodes") or []:
                if isinstance(node, dict) and node.get("id"):
                    target_ids.append(str(node.get("id")))
    tier = model_tier or resolve_model_tier(
        task,
        impact["score"],
        role=role,
        task_type=task_type,
        target_ids=target_ids,
        repo_root=repo_root,
    )
    from synlynk.models import resolve_tier_model

    local_resolution = None
    if harness == "local":
        from synlynk.local_agent import resolve_effective_local_model
        from synlynk.models import load_model_catalog

        config_path = None
        if repo_root:
            candidate = os.path.join(repo_root, ".agents", "local.json")
            if os.path.isfile(candidate):
                config_path = candidate
        resolution_started = time.monotonic()
        local_resolution = resolve_effective_local_model(
            config_path=config_path,
            requested_model=model,
            live_model_ids=live_model_ids,
            catalog=load_model_catalog(repo_root),
            require_live_inventory=require_live_inventory,
        )
        local_resolution["resolution_ms"] = round(
            (time.monotonic() - resolution_started) * 1000, 3
        )
        resolved_model = local_resolution["effective_model"]
    else:
        resolved_model = model
    if not resolved_model:
        if harness == "codex" and model_tier is None:
            try:
                from synlynk.probe import _read_toml_string_value

                codex_home = Path(os.environ.get("CODEX_HOME", os.path.expanduser("~/.codex")))
                configured = _read_toml_string_value(str(codex_home / "config.toml"), "model")
                if configured:
                    resolved_model = configured
            except Exception:
                pass
        if not resolved_model:
            resolved_model = resolve_tier_model(tier, harness, repo_path=repo_root)

    pair = ((harness or "").strip().lower(), (resolved_model or "").strip().lower())
    deny_reason = _DENIED_HARNESS_MODEL_PAIRS.get(pair)
    if deny_reason is not None:
        raise ValueError(
            f"Denied (harness, model) pair ({harness!r}, {resolved_model!r}): {deny_reason}"
        )

    normalized_task_type = (task_type or "").strip().lower()
    task_len = len((task or "").strip())
    if (
        normalized_task_type in {"implement", "test"}
        and _is_haiku_model(resolved_model)
        and task_len < _HAIKU_MIN_IMPLEMENT_BRIEF_CHARS
    ):
        raise ValueError(
            f"Refusing Haiku-class model {resolved_model!r} for task_type={normalized_task_type!r} "
            f"with a short brief ({task_len} chars < {_HAIKU_MIN_IMPLEMENT_BRIEF_CHARS}): "
            "Haiku-class models have a high failure rate on underspecified implement/test tasks. "
            f"Write a fuller brief (at least {_HAIKU_MIN_IMPLEMENT_BRIEF_CHARS} characters) "
            "or choose another model."
        )

    return {
        "harness": harness,
        "role": role or "",
        "model_tier": tier,
        "impact_score": impact["score"],
        "impact_reports": impact["reports"],
        "requested_model": model or resolved_model,
        "resolved_model": resolved_model,
        "local_resolution": local_resolution,
    }


# Open only after the full T19 release gate passes.
_CODEX_GATEWAY_LAUNCH_ENABLED = False


@dataclass(frozen=True)
class GatewayAttemptEvidence:
    classified_gateway_failure: bool = False
    upstream_bytes_seen: bool | None = None
    job_side_effects_seen: bool | None = None


def _gateway_attempt_evidence(proc: subprocess.Popen) -> GatewayAttemptEvidence:
    """Return transport evidence for this attempt when an observer is available.

    The current CLI provides no trustworthy transport or side-effect events.
    """
    return GatewayAttemptEvidence()


def _reap_gateway_attempt(proc: subprocess.Popen, domain: dict) -> bool:
    try:
        if terminate_job_domain(domain).process_state != "stopped_verified":
            return False
        return proc.wait(timeout=5) > 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _resolve_dispatch_gateway(
    config: dict, harness: str, model: str | None,
) -> tuple[str, str | None, HarnessEnvResolution | None]:
    profile_name = config.get("gateway_profile")
    if not isinstance(profile_name, str) or not profile_name.strip():
        return harness, model, None

    resolution = resolve_gateway_profile(config, profile_name.strip()).resolve_harness_env(harness)
    if resolution.status in ("authenticated", "unauthenticated"):
        return harness, model or resolution.default_model, resolution
    if resolution.fallback == "fail":
        raise RuntimeError(f"Gateway dispatch unavailable: {resolution.status}.")
    return "codex", None, None


def _codex_network_flags(read_only: bool = False) -> list:
    """Enable Codex network access while keeping review worktrees unwritable."""
    flags = ["-c", "sandbox_workspace_write.network_access=true"]
    if read_only:
        flags += ["-c", _CODEX_REVIEW_WRITABLE_ROOTS]
    return flags


def _secondary_harness(agent: str, baselines_map: dict = None) -> Optional[str]:
    """Return the next configured harness for a launch-time failover."""
    available = baselines_map or HARNESS_CAPABILITY_BASELINES
    if agent == "grok":
        for candidate in ("codex", "agy", "claude"):
            if candidate in available:
                return candidate
    try:
        index = _STARTUP_FAILOVER_ORDER.index(agent)
    except ValueError:
        return None
    for candidate in _STARTUP_FAILOVER_ORDER[index + 1:]:
        if candidate in available:
            return candidate
    return None


def task_requires_write(
    task: str,
    task_type: Optional[str] = None,
    permissions: Optional[list] = None,
    requires_gh_write: bool = False,
) -> bool:
    """Return True if the task or permissions demand filesystem or shell write access."""
    if requires_gh_write:
        return True
    if permissions and any(p in permissions for p in ("run:shell", "run:tests", "workspace:write")):
        return True
    if task_type in ("fix", "feat", "code", "build", "refactor", "implement"):
        return True
    if task_type in ("read", "research", "audit", "view", "inspect"):
        return False
    keywords = {"implement", "fix", "create", "write", "update", "refactor", "add", "delete", "remove", "patch"}
    words = {w.lower().strip(".,:;!?") for w in (task or "").split()}
    return bool(keywords & words)


def check_grok_sandbox_write_capability(worktree_path: Optional[str] = None) -> bool:
    """Validate Grok execution sandbox write capability (#1522).
    
    Returns False if environment flags or disk canary indicate that
    sandboxed write operations will be denied or fail closed.
    """
    if os.environ.get("SYNLYNK_GROK_DENY_WRITE") in ("1", "true", "yes"):
        return False
    capable_env = os.environ.get("SYNLYNK_GROK_WRITE_CAPABLE", "").strip().lower()
    if capable_env in ("0", "false", "no"):
        return False

    probe_dir = worktree_path or os.getcwd()
    if not os.path.exists(probe_dir) or not os.path.isdir(probe_dir):
        return True

    canary_file = os.path.join(probe_dir, f".synlynk-write-canary-{os.getpid()}")
    try:
        with open(canary_file, "w") as f:
            f.write("probe")
        os.unlink(canary_file)
        return True
    except (OSError, PermissionError):
        return False



def _harness_for_org_role(org_role: str, baselines_map: dict, requires_gh_write: bool = False):
    """Deterministic fallback harness selection for agent_id-driven dispatch.

    Picks the first harness whose declared baseline "roles" (architect/
    builder/verifier — a different vocabulary than org-chart roles, see
    docs/superpowers/specs/2026-08-16-agent-dispatch-integration-design.md
    §6) includes the mapped tag for this org role. Does not consult the
    story_id-based capability_scores DB table — that stays story_id-only.
    When requires_gh_write is set, candidates are tried in
    _GH_WRITE_HARNESS_PRIORITY (codex, grok, claude, agy — 2026-10-14
    capability_ratings), then any remaining CORE_FLEET members
    alphabetically. Non-gh-write selection is untouched: plain alphabetical
    order over CORE_FLEET.
    """
    baseline_role = _ORG_ROLE_TO_BASELINE_ROLE.get(org_role)
    if not baseline_role:
        return None
    from synlynk._constants import CORE_FLEET

    candidates = [n for n in baselines_map if n in CORE_FLEET]
    if requires_gh_write:
        ordered = [n for n in _GH_WRITE_HARNESS_PRIORITY if n in candidates]
        ordered += sorted(n for n in candidates if n not in _GH_WRITE_HARNESS_PRIORITY)
    else:
        ordered = sorted(candidates)

    for name in ordered:
        baseline = baselines_map[name]
        if baseline_role not in baseline.get("roles", []):
            continue
        if requires_gh_write and not baseline.get("can_gh_write", False):
            continue
        return name
    return None

from synlynk.github_app_auth import read_cached_installation_token
from synlynk.fencing import FenceData, is_fenced_command, render_task_fence
from synlynk.git_ref_lock import git_ref_operation_lock
from synlynk.gh_verify import gh_write_verified
from synlynk.sentinel import (
    _read_sentinel_alerts,
    _write_sentinel_alert,
    capture_process_identity,
    process_identity_check,
)
from synlynk.policy import check_authority
from synlynk.capability import expected_value as _capability_expected_value, route_expected_value


def expected_dispatch_value(success_probability: float, criticality: float,
                            amortized_cost: float, p95_latency: float,
                            lambda_: float = 1.0) -> float:
    """Return the adaptive dispatch expected value."""
    return _capability_expected_value(success_probability, criticality, amortized_cost,
                                      p95_latency, lambda_)


def _run_tc7() -> dict:
    """Load the Agy gh-write preflight lazily to avoid the doctor cycle."""
    from synlynk.doctor import _run_tc7 as doctor_run_tc7

    return doctor_run_tc7()


def _print_pending_nudges() -> None:
    """Print any queued workspace-agent nudges when enabled by config."""
    load_config_fn = _pkg("load_config")
    config = load_config_fn() if load_config_fn else {}
    if not config.get("nudges", {}).get("enabled", True):
        return
    try:
        from synlynk.workspace_agent import cmd_workspace_agent_run

        cmd_workspace_agent_run()
    except Exception:
        pass
    try:
        from synlynk.fencing import render_nudge_fence
        from synlynk.ux_nudges import pending_ux_tip

        tip = pending_ux_tip()
        if tip:
            print(render_nudge_fence(tip))
    except Exception:
        pass


def _dispatch_flags_for_agent(
    agent: str, skip_permissions: bool = False, local_model: Optional[str] = None
) -> list:
    """Return the executable dispatch flags for an agent baseline."""
    baselines_map = _pkg("HARNESS_CAPABILITY_BASELINES", HARNESS_CAPABILITY_BASELINES)
    baselines = baselines_map.get(agent, {})
    dispatch_flags = baselines.get("dispatch_flags", [])
    flags = []
    if isinstance(dispatch_flags, dict):
        for flag in dispatch_flags.get("required_flags", []) or []:
            if flag not in flags:
                flags.append(flag)
    else:
        flags = list(dispatch_flags or [])
    if agent == "local":
        from synlynk.local_agent import _local_dispatch_model_flags

        flags = flags + _local_dispatch_model_flags(resolved_model=local_model)
    if skip_permissions and agent in {"claude", "agy"}:
        flags.append("--dangerously-skip-permissions")
    if skip_permissions and agent == "grok" and "--always-approve" not in flags:
        flags.append("--always-approve")
    return flags


_BOOLEAN_CLI_FLAGS = frozenset(
    {
        "--always-approve",
        "--dangerously-skip-permissions",
        "--no-auto-commits",
        "--non-interactive",
        "--print",
        "--verbose",
        "--yes",
        "--yes-always",
    }
)


def _deduplicate_boolean_cli_flags(flags: list) -> list:
    """Remove repeated boolean flags while preserving stable flag ordering."""
    seen = set()
    result = []
    for flag in flags or []:
        if flag in _BOOLEAN_CLI_FLAGS:
            if flag in seen:
                continue
            seen.add(flag)
        result.append(flag)
    return result


_MUSE_NO_FOREIGN_CONTEXT_FLAG = "--no-foreign-personal-context"


def _muse_dispatch_flags(flags: list[str]) -> list[str]:
    """Return Muse flags with stable structured output and a pinned model."""
    result = list(flags)
    if "--json" not in result:
        result += ["--json"]
    if "--approval-mode" not in result:
        result += ["--approval-mode", "never"]
    else:
        index = result.index("--approval-mode")
        if index + 1 == len(result) or result[index + 1].startswith("--"):
            result.insert(index + 1, "never")
    if "--model" not in result:
        result += ["--model", "muse-spark-1.3"]
    if _MUSE_NO_FOREIGN_CONTEXT_FLAG not in result:
        result += [_MUSE_NO_FOREIGN_CONTEXT_FLAG]
    return result


def _muse_exec_argv(cmd_args: list) -> list:
    """Return Muse argv that never loads foreign personal context.

    The flag exists on ``muse exec`` only (not the top-level TUI), so it is
    inserted right after the ``exec`` subcommand. Non-muse argv and bare
    interactive ``muse`` invocations pass through unchanged.
    """
    args = list(cmd_args or [])
    if not args or os.path.basename(args[0]) != "muse":
        return args
    if _MUSE_NO_FOREIGN_CONTEXT_FLAG in args:
        return args
    if len(args) > 1 and args[1] == "exec":
        return [args[0], args[1], _MUSE_NO_FOREIGN_CONTEXT_FLAG] + args[2:]
    return args


def _ensure_daemon_job_columns(conn, definitions: dict[str, str]) -> None:
    """Add missing daemon_jobs columns for legacy schemas and unit fixtures.

    Safe to call on every dispatch write path. No-ops when the table is absent
    or when all requested columns already exist.
    """
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)").fetchall()}
    except Exception:
        return
    if not cols:
        return
    for name, definition in definitions.items():
        if name not in cols:
            try:
                conn.execute(f"ALTER TABLE daemon_jobs ADD COLUMN {name} {definition}")
            except Exception:
                pass


def _context_mode_hint(context_mode: str, task: str) -> Optional[str]:
    if context_mode != "full":
        return None
    has_code_fence = "```" in task
    has_exact_commit = re.search(r"commit\s+-m|commit message", task, re.IGNORECASE) is not None
    if has_code_fence and has_exact_commit:
        return (
            "[context-mode hint] Task text looks fully self-contained "
            "(includes code + an exact commit message) — full project context "
            "may not be needed. Consider --context-mode task or none to reduce "
            "implementer token usage."
        )
    return None


def _load_harness_overrides(agent: str) -> dict:
    """Read per-project harness overrides from .agents/<agent>.json."""
    empty = {"dispatch_flags": {}, "env": {}, "network_deps": []}
    path = os.path.join(".agents", f"{agent}.json")
    if not os.path.exists(path):
        return empty
    try:
        with open(path) as f:
            data = json.load(f)
        return data.get("harness_overrides") or empty
    except (json.JSONDecodeError, OSError):
        sys.stderr.write(f"Warning: corrupt {path}, ignoring harness overrides\n")
        return empty


def _resolve_github_apps_dir() -> str:
    """Resolve the provisioned GitHub App directory across git worktrees."""
    from synlynk.product_store import resolve_github_apps_dir
    return str(resolve_github_apps_dir("."))



def _resolve_dispatch_gh_token(role: str) -> Optional[str]:
    """Resolve a role-scoped GitHub App installation token for dispatch.

    Reads the daemon-maintained token cache only — never signs a JWT or calls
    the GitHub API itself (that live-credential action is what triggered
    Claude Code's auto-mode classifier to block dispatch, #1140).
    Falls back to the synlynk-bot catch-all identity if the role has no
    provisioned App. Returns None if neither is provisioned, or if the
    provisioned role's cached token is missing/stale (daemon not running or
    hasn't refreshed yet) — dispatch's caller decides whether that's a
    fail-closed error (--requires-gh-write) or a silent host-auth fallback.
    """
    apps_dir = _resolve_github_apps_dir()
    for candidate_role in (role, "synlynk-bot"):
        json_path = os.path.join(apps_dir, f"{candidate_role}.json")
        if not os.path.exists(json_path):
            continue
        try:
            with open(json_path) as fh:
                app_config = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if not app_config.get("installation_id"):
            continue
        return read_cached_installation_token(candidate_role, apps_dir)
    return None


def _require_dispatch_gh_token(role: str) -> str:
    """Fail before launch when a GitHub-write dispatch lacks a fresh token."""
    token = _resolve_dispatch_gh_token(role)
    if token:
        return token
    raise RuntimeError(
        "Dispatch refused before launch: no valid, non-stale GitHub App token "
        f"is available for role {role!r}. Run `synlynk identity init --role {role}` "
        "to provision the role-scoped GitHub App, then retry dispatch."
    )


def _resolve_dispatch_gh_bot_login(role: str) -> Optional[str]:
    """Resolve a provisioned GitHub App bot login for dispatch.

    Mirrors _resolve_dispatch_gh_token's lookup order, but derives the bot
    login from each App's ``app_slug`` instead of minting a token. Returns
    None if no App is provisioned; it never guesses a login.
    """
    apps_dir = _resolve_github_apps_dir()
    for candidate_role in (role, "synlynk-bot"):
        json_path = os.path.join(apps_dir, f"{candidate_role}.json")
        if not os.path.exists(json_path):
            continue
        try:
            with open(json_path) as fh:
                app_slug = json.load(fh).get("app_slug")
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(app_slug, str) or not app_slug:
            continue
        return app_slug if app_slug.endswith("[bot]") else f"{app_slug}[bot]"
    return None


def _role_for_story(story_id: str) -> Optional[str]:
    """Look up stories.role for a story_id. Returns None if no story_id or no row."""
    if not story_id:
        return None
    get_db = _pkg("_get_db")
    if not get_db:
        return None
    conn = get_db()
    try:
        row = conn.execute("SELECT role FROM stories WHERE story_id=?", (story_id,)).fetchone()
        return row[0] if row else None
    except Exception:
        return None



def _infer_dispatch_defaults(
    task: str,
    *,
    story_id: str = None,
    agent: str = None,
    role: str = None,
    task_type: str = None,
    requires_gh_write: bool = False,
    base: str = None,
    grants: Optional[list] = None,
    revokes: Optional[list] = None,
) -> dict:
    """Infer the human-facing dispatch defaults without starting a job.

    Story metadata wins over task wording, and explicit CLI values win over
    both.  The policy is deliberately consulted here rather than duplicating
    the routing table in the CLI, so previews and real dispatches describe the
    same contract.
    """
    from synlynk.policy import load_policy

    policy = load_policy(os.getcwd())
    allocation = ((policy.get("dev_authority") or {}).get("task_allocation") or {})
    story_role = _role_for_story(story_id)
    text = (task or "").lower()
    inferred_task_type = task_type
    if inferred_task_type is None:
        if _infer_task_type(task) == "review":
            inferred_task_type = "review"
        else:
            patterns = (
                ("brainstorm", ("brainstorm", "design proposal", "write a spec")),
                ("architecture-review", ("architecture review", "architectural review")),
                ("pm", ("roadmap", "triage backlog", "project management")),
                ("test", ("run tests", "test suite", "add tests", "pytest")),
                ("refactor", ("refactor", "restructure")),
                ("css", ("css", "stylesheet", "styling")),
                ("templates", ("template", "email template")),
                ("content", ("copywriting", "blog post", "content")),
                ("js", ("javascript", "typescript", "frontend")),
                ("infra", ("infrastructure", "deploy", "ci/cd")),
                ("implement", ("implement", "build", "add", "fix", "change")),
            )
            inferred_task_type = next(
                (kind for kind, terms in patterns if any(term in text for term in terms)),
                "implement",
            )

    inferred_role = role or story_role
    if inferred_role is None:
        inferred_role = {
            "review": "qa",
            "brainstorm": "architect",
            "architecture-review": "architect",
            "pm": "pm",
        }.get(inferred_task_type, "dev")

    role_entry = (policy.get("agent_roles") or {}).get(inferred_role) or {}
    from synlynk.capability import ranked_harness_for_task

    entry = allocation.get(inferred_task_type, {}) if inferred_task_type else {}
    if not entry.get("harness"):
        # Preserve the previous implement-table fallback for an unknown type.
        entry = allocation.get("implement") or {}
    default_harness = entry.get("harness")
    fallback_list = entry.get("fallback") or []
    promoted = None
    if default_harness:
        promoted = ranked_harness_for_task(
            inferred_task_type, [default_harness] + list(fallback_list)
        )
        if promoted:
            default_harness = promoted
    inferred_agent = agent
    if inferred_agent is None:
        # Explicit CLI agent (handled above), an explicit --role, and story
        # metadata keep their harness. Empirical promotion replaces only the
        # table default on the unbound path.
        explicit_binding = role is not None or story_role is not None
        if promoted and not explicit_binding:
            inferred_agent = promoted
        else:
            inferred_agent = role_entry.get("default_harness") or default_harness
    if inferred_agent is None:
        inferred_agent = "codex"

    if agent is None and inferred_agent and role is None and story_role is None:
        pool = []
        for name in [default_harness, *list(fallback_list), inferred_agent]:
            if name and name not in pool:
                pool.append(name)
        try:
            from synlynk.quota_capture import prefer_harness_by_weekly_headroom
            get_db = _pkg("_get_db")
            qconn = get_db() if get_db else None
            try:
                if qconn is not None:
                    inferred_agent = prefer_harness_by_weekly_headroom(
                        inferred_agent,
                        [name for name in pool if name != inferred_agent],
                        conn=qconn,
                    )
            finally:
                if qconn is not None:
                    qconn.close()
        except Exception:
            pass

    config = _pkg("load_config")
    config = config() if config else {}
    worktree = (config.get("worktree") or {}).get("mode", "full")
    if base:
        worktree = f"{worktree} (base: {base})"
    explicit_permissions = bool(grants or revokes)
    if task_type == "review" or inferred_task_type == "review":
        permission_profile = "read-only"
    elif explicit_permissions:
        permission_profile = "explicit"
    elif requires_gh_write or _task_requires_gh_write(task, inferred_task_type):
        permission_profile = "scoped + gh-write"
    else:
        permission_profile = "scoped"

    return {
        "role": inferred_role,
        "harness": inferred_agent,
        "task_type": inferred_task_type,
        "worktree": worktree,
        "permission_profile": permission_profile,
        "story_role": story_role,
    }


def compose_dispatch_preview(task: str, **kwargs) -> dict:
    """Human-facing dispatch default. Alias of ``_infer_dispatch_defaults``.

    The empirical-routing design names this entry point
    ``compose_dispatch_preview``; the implementation has always lived in
    ``_infer_dispatch_defaults`` (dispatch.py's policy ``task_allocation``
    read). Keep both names so previews and real dispatches share one contract.
    """
    return _infer_dispatch_defaults(task, **kwargs)


def _local_concurrency_exceeded(conn, max_concurrent: int = 1) -> bool:
    """True if the 'local' agent already has max_concurrent running jobs."""
    try:
        max_concurrent = max(1, int(max_concurrent))
    except (TypeError, ValueError):
        max_concurrent = 1
    row = conn.execute(
        "SELECT COUNT(*) FROM daemon_jobs WHERE status='running' AND agent='local'"
    ).fetchone()
    running = row[0] if row else 0
    return running >= max_concurrent


def _local_max_concurrent(config_path: str = None) -> int:
    """Read the local agent's concurrency cap, defaulting safely to one."""
    path = config_path or os.path.join(".agents", "local.json")
    try:
        with open(path) as fh:
            value = json.load(fh).get("max_concurrent", 1)
        return max(1, int(value))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return 1


def _defer_local_concurrency(conn, *, job_id: str, agent: str, task: str,
                             story_id: str, reason: str) -> dict:
    """Keep an at-capacity local dispatch queued for a later scheduler tick."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(daemon_jobs)").fetchall()}
        if "blocked_reason" not in cols:
            conn.execute("ALTER TABLE daemon_jobs ADD COLUMN blocked_reason TEXT")
        existing = conn.execute(
            "SELECT 1 FROM daemon_jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE daemon_jobs SET status='queued', blocked_reason=? WHERE job_id=?",
                (reason, job_id),
            )
        else:
            conn.execute(
                "INSERT INTO daemon_jobs "
                "(job_id, agent, task, story_id, status, priority, depends_on, "
                "enqueued_at, blocked_reason) VALUES (?, ?, ?, ?, 'queued', 5, '[]', ?, ?)",
                (job_id, agent, task, story_id, now, reason),
            )
        conn.commit()
    except Exception:
        # A deferred result is only truthful if the queue row was persisted.
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    return {"deferred": True, "reason": reason, "job_id": job_id}


def _resolve_dispatch_permissions(
    agent: str,
    role_list: list = None,
    grants: list = None,
    revokes: list = None,
    read_only: bool = False,
) -> list:
    """Compute effective permissions from role defaults, grants, and revokes.

    Review dispatches are allowed to retain read and explicitly requested
    execution capabilities, but never write scopes.  This filter belongs at
    permission resolution so grants cannot bypass the review policy.
    """
    from synlynk._constants import _ROLE_PERMISSION_DEFAULTS

    del agent
    effective = set()
    for role in role_list or []:
        effective.update(_ROLE_PERMISSION_DEFAULTS.get(role, []))
    effective.update(grants or [])
    effective.difference_update(revokes or [])
    if read_only:
        effective = {perm for perm in effective if not perm.startswith("write:")}
    return sorted(effective)


_GROK_PERMISSION_RULES = {
    "read:*": ["Read", "Grep", "Glob", "LS"],
    "write:src/": ["Edit", "Write", "MultiEdit"],
    "write:docs/": ["Edit", "Write", "MultiEdit"],
    "run:tests": ["Bash(pytest:*)"],
    "run:shell": ["Bash"],
}


def _grok_permission_flags(permissions: list, skip_permissions: bool = False) -> list:
    """Translate resolved permission strings into Grok CLI permission flags.

    Grok's CLI has no working non-bypass headless mode (LIVE-13:
    docs/rca/2026-09-22-LIVE-13-grok-headless-dispatch-permission-bypass.md) —
    under --permission-mode dontAsk it silently cancels tool calls while
    reporting success. For headless execution (#1732, #1734), passing
    `--always-approve` and `--permission-mode bypassPermissions` avoids that.

    This is now gated behind `skip_permissions` (gh:#1925 part 1) rather than
    unconditional: when permissions are requested and the caller has not
    opted into the bypass, raise instead of silently granting it.
    dispatch_agent() auto-opts-in for Grok specifically so existing callers
    are unaffected — see
    docs/superpowers/specs/2026-10-04-grok-failclosed-permission-enforcement-design.md.
    """
    permission_set = {perm for perm in (permissions or []) if perm}
    if not permission_set:
        return []

    if not skip_permissions:
        raise PermissionEnforcementError(
            f"grok has no scoped-permission headless mode for requested permissions "
            f"{sorted(permission_set)} (LIVE-13: Grok's --permission-mode dontAsk silently "
            "cancels tool calls). Pass skip_permissions=True to proceed with "
            "--always-approve --permission-mode bypassPermissions instead."
        )

    return ["--always-approve", "--permission-mode", "bypassPermissions"]


def _merge_codex_permission_flags(flags: list, permission_flags: list) -> list:
    """Merge Codex permission flags, giving permission-derived sandbox mode precedence."""
    if not any(
        flag in {"-s", "--sandbox"} or flag.startswith("--sandbox=")
        for flag in permission_flags
    ):
        return flags + permission_flags

    merged = []
    index = 0
    while index < len(flags):
        flag = flags[index]
        if flag in {"-s", "--sandbox"}:
            index += 2
            continue
        if flag.startswith("--sandbox="):
            index += 1
            continue
        merged.append(flag)
        index += 1
    return merged + permission_flags


def _permissions_to_flags(
    agent: str,
    permissions: list,
    read_only: bool = False,
    skip_permissions: bool = False,
) -> list:
    """Translate permission strings into harness-specific CLI flags."""
    from synlynk._constants import _PERMISSION_TO_TOOL_MAP

    if agent == "agy":
        if not permissions:
            print(
                "  ⚠ agy dispatched with no write/run permissions granted -- "
                "headless mode will auto-deny command/write tool calls and may silently no-op"
            )
            return []
        if set(permissions) <= {"read:*"}:
            return ["--mode", "plan"]
        return ["--dangerously-skip-permissions"] if skip_permissions else ["--sandbox"]
    if agent == "claude":
        tools = []
        for perm in permissions or []:
            tools.extend(_PERMISSION_TO_TOOL_MAP.get(perm, []))
        tools = sorted(set(tools))
        if not tools:
            return []
        return ["--allowedTools", ",".join(tools)]
    if agent == "codex":
        has_write = any((perm or "").startswith("write:") for perm in (permissions or []))
        flags = []
        if read_only and _CODEX_NETWORK_PERMISSION in (permissions or []) and not has_write:
            # Codex's read-only profile also blocks networking. workspace-write
            # plus an empty writable-roots override provides the required split:
            # network egress without repository working-tree writes.
            flags = ["-s", "workspace-write"]
        elif has_write:
            # Decouple local workspace writes from network permission (#1351).
            # If the task has explicit write:* grants, allow workspace-write even
            # in review tasks so assessment notes/patches can be written.
            flags = ["-s", "workspace-write"]
        elif read_only or (not has_write and _CODEX_NETWORK_PERMISSION not in (permissions or [])):
            flags = ["-s", "read-only"]
        if _CODEX_NETWORK_PERMISSION in (permissions or []):
            flags += _codex_network_flags(read_only=read_only and not has_write)
        return flags
    if agent == "grok":
        return _grok_permission_flags(permissions, skip_permissions=skip_permissions)
    if agent == "local":
        if permissions:
            raise PermissionEnforcementError(
                f"local (aider) has no mechanism to enforce permissions {sorted(permissions)}; "
                "aider's declared CLI flags include no read-only/file-scope restriction. Refusing "
                "to dispatch rather than silently granting full read/write access."
            )
        return []
    return []


_ENV_ALLOWLIST_BASE = [
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TERM",
    "TMPDIR",
    "USER",
    "SHELL",
    "SSH_AUTH_SOCK",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_SSH_COMMAND",
    "SOURCE_DATE_EPOCH",
    "SYNLYNK_JOB_ID",
    "SYNLYNK_PARENT_JOB_ID",
]


def _worktree_pythonpath(worktree_path: str | None) -> str | None:
    """Return the worktree root when it contains the synlynk package.

    The global launcher imports ``synlynk`` from whatever editable install
    last rewrote user site-packages. That install can point at a deleted job
    worktree (gh:#2442, gh:#2483). A dispatched job must import the checkout
    it is reviewing, and it must not inherit the operator's PYTHONPATH.
    """
    if not worktree_path:
        return None
    init = os.path.join(worktree_path, "synlynk", "__init__.py")
    if os.path.isfile(init):
        return os.path.abspath(worktree_path)
    return None


def get_worktree_epoch(worktree_path: str) -> str:
    """Returns the Unix timestamp of HEAD commit in the worktree for reproducible builds (#1349)."""
    if worktree_path and os.path.exists(worktree_path):
        try:
            res = subprocess.run(
                ["git", "-C", worktree_path, "log", "-1", "--format=%ct", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            val = res.stdout.strip()
            if val and val.isdigit():
                return val
        except Exception:
            pass
        try:
            return str(int(os.path.getmtime(worktree_path)))
        except (OSError, OverflowError, ValueError):
            pass
    return "0"


def _gh_write_allow_host_auth() -> bool:
    """Operator opt-in to use host `gh` keyring when no App token is available (#569)."""
    raw = (os.environ.get("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _create_exec_gh_shim() -> Tuple[tempfile.TemporaryDirectory, str]:
    """Create the short-lived shared ``gh`` guard used by ``synlynk exec``."""
    from synlynk.gh_shim import write_shim

    shim_dir = tempfile.TemporaryDirectory(prefix="synlynk-exec-")
    shim_path = os.path.join(shim_dir.name, "gh")
    write_shim(shim_path)
    return shim_dir, shim_path


def _create_pytest_shim() -> Tuple[tempfile.TemporaryDirectory, str]:
    """Create the short-lived quiet ``pytest`` guard for dispatched jobs."""
    from synlynk.pytest_shim import write_shim

    shim_dir = tempfile.TemporaryDirectory(prefix="synlynk-pytest-")
    shim_path = os.path.join(shim_dir.name, "pytest")
    write_shim(shim_path)
    return shim_dir, shim_path


def _setup_shim_zdotdir(shim_dir_path: str) -> str:
    """Create an isolated ZDOTDIR ensuring synlynk shims stay at the front of PATH under zsh -lc."""
    zdot_dir = os.path.join(shim_dir_path, "zdot")
    os.makedirs(zdot_dir, mode=0o700, exist_ok=True)
    header = (
        'if [ -n "$SYNLYNK_SHIM_DIR" ]; then\n'
        '  export PATH="$SYNLYNK_SHIM_DIR:$PATH"\n'
        'fi\n'
        # gh:#5764: the user's rc files are sourced above and may re-export a
        # personal token (e.g. ~/.zshenv). Strip again after they run, but only
        # for interactive exec: headless dispatch injects a role App GH_TOKEN
        # on purpose and must keep it.
        'if [ -n "$SYNLYNK_STRIP_GH_TOKENS" ]; then\n'
        '  unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN\n'
        'fi\n'
    )
    zshenv_content = (
        'if [ -f "$HOME/.zshenv" ]; then\n'
        '  source "$HOME/.zshenv"\n'
        'fi\n'
        + header
    )
    zprofile_content = (
        'if [ -f "$HOME/.zprofile" ]; then\n'
        '  source "$HOME/.zprofile"\n'
        'fi\n'
        + header
    )
    zshrc_content = (
        'if [ -f "$HOME/.zshrc" ]; then\n'
        '  source "$HOME/.zshrc"\n'
        'fi\n'
        + header
    )
    with open(os.path.join(zdot_dir, ".zshenv"), "w", encoding="utf-8") as f:
        f.write(zshenv_content)
    with open(os.path.join(zdot_dir, ".zprofile"), "w", encoding="utf-8") as f:
        f.write(zprofile_content)
    with open(os.path.join(zdot_dir, ".zshrc"), "w", encoding="utf-8") as f:
        f.write(zshrc_content)
    return zdot_dir


def _create_dispatch_shims() -> Tuple[tempfile.TemporaryDirectory, dict]:
    """Create short-lived pytest and gh shims with login-shell isolation."""
    from synlynk.gh_shim import write_shim as write_gh_shim
    from synlynk.pytest_shim import write_shim as write_pytest_shim

    shim_dir = tempfile.TemporaryDirectory(prefix="synlynk-dispatch-shims-")
    write_pytest_shim(os.path.join(shim_dir.name, "pytest"))
    write_gh_shim(os.path.join(shim_dir.name, "gh"))
    zdot_dir = _setup_shim_zdotdir(shim_dir.name)

    env_vars = {
        "SYNLYNK_SHIM_DIR": shim_dir.name,
        "ZDOTDIR": zdot_dir,
        "BASH_ENV": os.path.join(zdot_dir, ".zshenv"),
        "ENV": os.path.join(zdot_dir, ".zshenv"),
        "SYNLYNK_ALLOW_CWD_FALLBACK": "1",
        "SYNLYNK_FAST_CLI": "1",
    }
    return shim_dir, env_vars


def _exec_child_env(harness: str | None = None) -> Tuple[dict, tempfile.TemporaryDirectory]:
    """Return the inherited env with the shared GitHub CLI PATH guard and shell isolation."""
    shim_dir, _shim_path = _create_exec_gh_shim()
    zdot_dir = _setup_shim_zdotdir(shim_dir.name)
    env = os.environ.copy()
    # F2 / gh:#5764: an interactive harness must not inherit the operator's
    # personal GitHub credentials. The opt-in is read from the parent for this
    # invocation, but is never propagated into the child.
    for key in (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN",
    ):
        env.pop(key, None)
    operator_opt_in = _gh_write_allow_host_auth()
    env.pop("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", None)
    if operator_opt_in:
        env.pop("GH_CONFIG_DIR", None)
    else:
        env["GH_CONFIG_DIR"] = _isolated_gh_config_dir("exec")
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "credential.helper"
    env["GIT_CONFIG_VALUE_0"] = ""
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["SYNLYNK_HARNESS"] = "1"
    if harness:
        env["SYNLYNK_HARNESS_NAME"] = harness
    env["SYNLYNK_SHIM_DIR"] = shim_dir.name
    env["SYNLYNK_STRIP_GH_TOKENS"] = "1"
    env["ZDOTDIR"] = zdot_dir
    env["BASH_ENV"] = os.path.join(zdot_dir, ".zshenv")
    env["ENV"] = os.path.join(zdot_dir, ".zshenv")
    env["PATH"] = shim_dir.name + os.pathsep + env.get("PATH", "")
    return env, shim_dir


def _isolated_gh_config_dir(kind: str = "dispatch") -> str:
    """Return a directory for GH_CONFIG_DIR so `gh` cannot use the host keyring session.

    `gh` prefers GH_TOKEN when set, but still consults config under HOME. Pointing
    GH_CONFIG_DIR at an empty synlynk-managed dir isolates host `gh auth login`
    state from the child. ``kind`` distinguishes headless dispatches from
    interactive ``synlynk exec`` sessions (#569, #5764).
    """
    path = os.path.join(os.path.expanduser("~/.synlynk"), "gh-config", kind)
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _resolve_pass_env(names, *, task: str = "") -> dict[str, str]:
    values = {}
    for name in names:
        if name not in DISPATCH_PASS_ENV_ALLOWLIST:
            allowed = ", ".join(sorted(DISPATCH_PASS_ENV_ALLOWLIST))
            raise ValueError(f"--pass-env name not allowlisted. Allowed names: {allowed}")
        value = os.environ.get(name)
        if not value:
            raise ValueError(f"--pass-env {name} is not set or is empty")
        if value in (task or ""):
            raise ValueError("--pass-env credentials must be supplied through the environment only")
        values[name] = value
    return values


def _build_subprocess_env(
    agent: str,
    overrides: dict,
    requires_gh_write: bool,
    story_id: str,
    agent_role: str = None,
    worktree_path: str = None,
    pass_env: tuple[str, ...] = (),
) -> Tuple[dict, tempfile.TemporaryDirectory]:
    """Build a minimal, allowlisted environment for a dispatched subprocess.

    Replaces copying the full parent environment: only a fixed base set of
    vars (PATH/HOME/git identity/etc.) plus each agent's declared
    env_passthrough vars are inherited. Everything else the operator's shell
    happens to have set (AWS keys, unrelated API tokens, etc.) is excluded by
    default.

    When ``requires_gh_write`` is set (#569 / Epic B0-B1):
    - Role App token present → inject GH_TOKEN + isolate GH_CONFIG_DIR.
    - Token missing → **fail closed** (raise RuntimeError) unless
      SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH is truthy.
    """
    explicit_env = _resolve_pass_env(pass_env)
    baseline = HARNESS_CAPABILITY_BASELINES.get(agent, {})
    allowed = set(_ENV_ALLOWLIST_BASE) | set(baseline.get("env_passthrough", []))
    proc_env = {k: v for k, v in os.environ.items() if k in allowed}
    proc_env.update(overrides.get("env", {}))
    if "PATH" not in overrides.get("env", {}):
        proc_env["PATH"] = augment_path_for_harnesses(proc_env.get("PATH"))

    for var in baseline.get("headless_contract", {}).get("env_vars_required", []):
        if "=" in var:
            k, v = var.split("=", 1)
            proc_env[k] = v

    if worktree_path:
        proc_env["SOURCE_DATE_EPOCH"] = get_worktree_epoch(worktree_path)
    elif "SOURCE_DATE_EPOCH" not in proc_env and os.environ.get("SOURCE_DATE_EPOCH"):
        proc_env["SOURCE_DATE_EPOCH"] = os.environ["SOURCE_DATE_EPOCH"]

    if requires_gh_write:
        role = agent_role or _role_for_story(story_id)
        if not role:
            raise RuntimeError(
                "Dispatch refused: --requires-gh-write requires a resolvable role identity "
                "(agent_role or a story-tagged role), but none was provided. Pass --role "
                "<role> to dispatch, or use --as-agent/--story with a role-tagged entry. "
                "Refusing to default to 'dev' for a GitHub-write dispatch (see #423, #569)."
            )
        gh_token = _resolve_dispatch_gh_token(role)
        # Never inherit ambient tokens from the parent shell for GH-write jobs.
        proc_env.pop("GH_TOKEN", None)
        proc_env.pop("GITHUB_TOKEN", None)
        if gh_token:
            proc_env["GH_TOKEN"] = gh_token
            proc_env["GITHUB_TOKEN"] = gh_token
            proc_env["GH_CONFIG_DIR"] = _isolated_gh_config_dir()
        elif _gh_write_allow_host_auth():
            print(
                "  ⚠ --requires-gh-write: no role-scoped GitHub App token; "
                "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH is set — child may use host `gh` "
                f"keyring under shared personal identity (role={role!r}). "
                "Provision a role App: synlynk identity init --role " + role,
                file=sys.stderr,
            )
        else:
            raise RuntimeError(
                "Dispatch refused: --requires-gh-write requires a role-scoped GitHub App "
                f"token, but none is available for role {role!r} "
                f"(checked .synlynk/github_apps/{role}.json and synlynk-bot.json). "
                f"If the App is provisioned, ensure the token cache is fresh: "
                f"synlynk daemon status  (start it with: synlynk daemon start — "
                f"it refreshes tokens automatically every ~50 min). "
                f"If the App isn't provisioned yet: synlynk identity init --role {role}  "
                "Or set SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=1 to opt into host `gh` auth "
                "(uses personal keyring — not recommended; see #569)."
            )
    _install_durable_gh_shim()
    shim_dir, shim_env_vars = _create_dispatch_shims()
    proc_env["SYNLYNK_HARNESS"] = "1"
    proc_env["SYNLYNK_HARNESS_NAME"] = agent
    proc_env["SYNLYNK_SHIM_DIR"] = shim_env_vars["SYNLYNK_SHIM_DIR"]
    proc_env["ZDOTDIR"] = shim_env_vars["ZDOTDIR"]
    proc_env["BASH_ENV"] = shim_env_vars["BASH_ENV"]
    proc_env["ENV"] = shim_env_vars["ENV"]
    proc_env["PATH"] = shim_dir.name + os.pathsep + proc_env.get("PATH", "")
    resolved_role = agent_role or _role_for_story(story_id)
    if resolved_role:
        proc_env["SYNLYNK_GH_ROLE"] = resolved_role
    pythonpath = _synlynk_constants.resolve_stable_import_root(
        fallback=lambda: _worktree_pythonpath(worktree_path)
    )
    if pythonpath:
        proc_env["PYTHONPATH"] = pythonpath
    proc_env.update(explicit_env)
    return proc_env, shim_dir


def _cleanup_shim_after_process(process, shim_dir: tempfile.TemporaryDirectory) -> None:
    """Keep a dispatched shim alive until its detached child exits."""
    try:
        process.wait()
    finally:
        shim_dir.cleanup()


def _spawn_with_pty_fallback(cmd, env, cwd):
    """Try pipe mode first; fall back to PTY if stdout hangs (POSIX only)."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=env, cwd=cwd)
    try:
        out, _ = proc.communicate(timeout=5)
        if out:
            return proc, out
    except subprocess.TimeoutExpired:
        proc.kill()
    if sys.platform != "win32":
        import pty

        master_fd, slave_fd = pty.openpty()
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=slave_fd,
                stderr=slave_fd,
                env=env,
                cwd=cwd,
                close_fds=True,
            )
            os.close(slave_fd)
            out_chunks = []
            while True:
                r, _, _ = select.select([master_fd], [], [], 5)
                if not r:
                    proc.kill()
                    break
                try:
                    data = os.read(master_fd, 1024)
                    if not data:
                        break
                    out_chunks.append(data)
                except OSError:
                    break
            proc.wait(timeout=5)
            return proc, b"".join(out_chunks)
        finally:
            try:
                os.close(master_fd)
            except OSError:
                pass
    return None, b""


def _is_interactive(cmd_args: list) -> bool:
    """Returns True if the command needs a real TTY (no stdout capture)."""
    non_interactive = ["--no-tty", "--output-format json", "--print", "--non-interactive", "-p "]
    cmd_str = " ".join(cmd_args)
    return not any(flag in cmd_str for flag in non_interactive)


def _dispatch_context() -> str:
    """Return whether this dispatch was initiated from an operator TTY."""
    try:
        return "home" if sys.stdin.isatty() else "headless"
    except (AttributeError, OSError, ValueError):
        # stdin may be closed or replaced with an object without a usable fd
        # when dispatch is invoked from a daemon, CI, or another process.
        return "headless"


def _grok_dispatch_rules_flags(*roots: Optional[str]) -> list:
    """Return ``--rules <GROK.md>`` from the first root that has the file.

    ``synlynk exec grok`` already appends this flag. Headless ``dispatch``
    did not, so a Grok job's initial context omitted GROK.md and the model
    correctly printed ``SYNLYNK_INSTRUCTION_VERSION: none`` (gh:#5236).
    Prefer the job worktree, then the dispatcher checkout, so a sparse
    worktree that left GROK.md behind still injects the file.
    """
    for root in roots:
        if not root:
            continue
        path = os.path.join(root, "GROK.md")
        if os.path.isfile(path):
            return ["--rules", os.path.abspath(path)]
    return []


def _append_grok_dispatch_rules(flags: list, *roots: Optional[str]) -> list:
    """Append Grok's rules flag unless the caller supplied one already."""
    if "--rules" in flags:
        return flags
    return flags + _grok_dispatch_rules_flags(*roots)


def _inject_grok_rules(cmd_args: list) -> list:
    """Adds Grok rules flags when invoking grok and the rule files exist."""
    if not cmd_args or cmd_args[0] != "grok":
        return list(cmd_args)

    injected = [cmd_args[0]]
    if os.path.exists("GROK.md"):
        injected.extend(["--rules", "GROK.md"])
    if "-p" in cmd_args and os.path.exists(os.path.join(".synlynk", "context.md")):
        injected.extend(["--rules", os.path.join(".synlynk", "context.md")])
    injected.extend(cmd_args[1:])
    return injected


def _tee_process(process, buffer: list, meta: Optional[dict] = None) -> None:
    """Reads process stdout line-by-line, writes to terminal and appends to buffer."""
    for line in iter(process.stdout.readline, b""):
        if meta is not None:
            meta["output_bytes"] = meta.get("output_bytes", 0) + len(line)
            if not meta.get("first_output_at") and line.strip():
                meta["first_output_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        buffer.append(line.decode("utf-8", errors="replace"))
    process.stdout.close()


def _check_pre_exec_gate(force: bool = False) -> bool:
    """Checks for active sentinel alerts. Returns False to abort if CRITICAL and not forced."""
    warns = _read_sentinel_alerts(severity="WARN")
    criticals = _read_sentinel_alerts(severity="CRITICAL")
    for w in warns:
        print(f"  ⚠ {w}")
    if criticals:
        for c in criticals:
            print(f"  🚨 {c}")
        if not force:
            print("  Exec blocked by CRITICAL sentinel alert. "
                  "Fix the issue or re-run with --force to bypass.")
            return False
    return True


def _check_job_stall(job: dict, config: dict, sentinel_path: str) -> bool:
    """Returns True if job was stalled and killed."""
    if job.get("status") != "running":
        return False
    log_file = job.get("log_file", "")
    if not log_file or not os.path.exists(log_file):
        return False

    agent = job.get("agent", "")
    global_timeout = config.get("stall_timeout_minutes", 30)
    if job.get("task_type") == "review":
        timeout = config.get("review_stall_timeout_minutes", 90)
    else:
        timeout = config.get("agents", {}).get(agent, {}).get("stall_timeout_minutes", global_timeout)

    stale_minutes = (time.time() - os.path.getmtime(log_file)) / 60
    if stale_minutes < timeout:
        return False

    def terminate_stalled_process() -> TerminationResult:
        """Terminate only the persisted dispatch-owned domain."""
        domain = job.get("termination_domain")
        if isinstance(domain, str):
            try:
                domain = json.loads(domain)
            except (TypeError, json.JSONDecodeError):
                domain = None
        if not isinstance(domain, dict):
            pid = job.get("pid")
            identity_verified = (
                isinstance(pid, int)
                and not isinstance(pid, bool)
                and process_identity_check(pid, job.get("pid_identity")) == "safe to kill"
            )
            domain = {
                "version": 1,
                "kind": "legacy_process",
                "leader_pid": pid,
                "leader_identity": job.get("pid_identity"),
                "identity_verified": identity_verified,
            }
        job.setdefault("lifecycle_evidence", []).append({
            "kind": "cleanup", "process_state": "stop_requested",
            "observed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
        job["process_state"] = "stop_requested"
        result = terminate_job_domain(
            domain,
            grace_seconds=float(config.get("termination_grace_seconds", 5) or 0),
        )
        if result.process_state == "stopped_verified" and _has_unresolved_child_job(job.get("id")):
            result = TerminationResult(
                "cleanup_unverified", result.attempted, result.method,
                "active_child_job", result.evidence,
            )
        job["process_state"] = result.process_state
        job["cleanup_result"] = {
            "process_state": result.process_state,
            "attempted": result.attempted,
            "method": result.method,
            "reason_code": result.reason_code,
            "evidence": list(result.evidence),
        }
        job["lifecycle_evidence"].append({
            "kind": "cleanup", "process_state": result.process_state,
            "reason_code": result.reason_code,
            "evidence": list(result.evidence),
            "observed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
        return result

    if job.get("requires_gh_write"):
        target = job.get("gh_write_target")
        expect = job.get("gh_write_expect") or "closed"
        evidence = {}
        try:
            verified = gh_write_verified(
                target, expect=expect, since=job.get("started_at"),
                expect_author=job.get("gh_write_author"), evidence=evidence,
            )
        except TypeError as exc:
            # Preserve compatibility with test/third-party verifier shims using
            # the pre-evidence signature.
            if "evidence" not in str(exc):
                raise
            verified = gh_write_verified(
                target, expect=expect, since=job.get("started_at"),
                expect_author=job.get("gh_write_author"),
            )
        job["gh_write_evidence"] = evidence or None
        job["gh_write_verified"] = (
            "true" if verified is True else ("false" if verified is False else "unknown")
        )
        if verified is True:
            print(
                f"  Stall check extended for job {job.get('id')}: gh-write target {target} "
                "verified delivered (ground truth).",
                file=sys.stderr,
            )
            return False
        if verified is False:
            cleanup = terminate_stalled_process()
            killed = cleanup.process_state == "stopped_verified"
            kill_skipped = not cleanup.attempted
            if kill_skipped:
                job["pid_identity_kill_skipped"] = True
            job["status"] = "failed"
            job["exit_code"] = -1
            job["ended_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
            write_alert(
                "CRITICAL", "STALL_GH_WRITE_UNVERIFIED",
                f"Job {job.get('id')} on agent '{job.get('agent', '')}' stalled and its "
                f"declared gh-write target {target} was confirmed NOT delivered. "
                f"Process {'killed' if killed else 'kill skipped' if kill_skipped else 'not found'}.",
                sentinel_path,
            )
            return True

    inspect_worktree_git_state = _pkg("_inspect_worktree_git_state")
    git_state = (
        inspect_worktree_git_state(
            job.get("worktree_path"),
            job.get("worktree_branch"),
            job.get("started_at"),
        )
        if inspect_worktree_git_state
        else None
    )
    if git_state and git_state.get("has_activity"):
        worktree_path = job.get("worktree_path")
        commit_count = git_state.get("commits_ahead", 0)
        dirty = git_state.get("dirty", False)
        parts = []
        if commit_count:
            parts.append(f"{commit_count} commit(s)")
        if dirty:
            parts.append("uncommitted changes")
        details = " and ".join(parts) if parts else "git activity"
        print(
            f"  Stall check extended for job {job.get('id')}: git activity detected in "
            f"{worktree_path} ({details}).",
            file=sys.stderr,
        )
        return False
    if git_state and git_state.get("remote_has_activity"):
        remote_ref = git_state.get("remote_ref")
        remote_commit_count = git_state.get("remote_commit_count", 0)
        print(
            f"  Stall check extended for job {job.get('id')}: remote activity detected on "
            f"{remote_ref} ({remote_commit_count} commit(s) since {job.get('started_at')}).",
            file=sys.stderr,
        )
        return False

    cleanup = terminate_stalled_process()
    killed = cleanup.process_state == "stopped_verified"
    kill_skipped = not cleanup.attempted
    if kill_skipped:
        job["pid_identity_kill_skipped"] = True

    job["status"] = "failed"
    job["exit_code"] = -1
    job["ended_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")

    write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
    write_alert(
        "CRITICAL", "STALL_NO_OUTPUT",
        f"Job {job.get('id')} on agent '{agent}' stalled with zero output after {timeout}min. "
        f"Process {'killed' if killed else 'kill skipped' if kill_skipped else 'not found'}.",
        sentinel_path,
    )
    write_alert(
        "WARN", "HANDOFF_PENDING",
        f"Job {job.get('id')} on agent '{agent}' is awaiting handoff to another agent.",
        sentinel_path,
    )
    return True


def _has_unresolved_child_job(parent_job_id: str | None) -> bool:
    if not parent_job_id:
        return False
    load_jobs = _pkg("_load_jobs")
    if not load_jobs:
        return False
    try:
        children = [
            item for item in load_jobs()
            if item.get("parent_job_id") == parent_job_id
        ]
    except Exception:
        return True
    unresolved_states = {"unknown", "running", "stop_requested", "cleanup_unverified"}
    return any(
        child.get("process_state", "unknown") in unresolved_states
        for child in children
    )


_HELD_LOCAL_PILOT_CONTROLS: list = []


def _release_local_pilot_control_after_cleanup(process, control, domain, job: dict) -> bool:
    """Release Local admission control only after its process group is verified stopped."""
    try:
        process.wait()
    except (AttributeError, OSError):
        pass
    result = terminate_job_domain(domain)
    job["process_state"] = result.process_state
    job["cleanup_result"] = {
        "process_state": result.process_state,
        "attempted": result.attempted,
        "method": result.method,
        "reason_code": result.reason_code,
        "evidence": list(result.evidence),
    }
    if result.process_state != "stopped_verified":
        _HELD_LOCAL_PILOT_CONTROLS.append(control)
        return False
    control.__exit__(None, None, None)
    return True


def _resolve_worktree_base_commit(worktree_path: Optional[str]) -> Optional[dict]:
    """Find the merge-base used to compare a worktree against mainline refs."""
    if not _worktree_path_is_available(worktree_path, "resolve base commit"):
        return None

    for ref in ("origin/main", "origin/master", "main", "master"):
        try:
            base_result = subprocess.run(
                ["git", "-C", worktree_path, "merge-base", "HEAD", ref],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception:
            continue

        base_commit = (base_result.stdout or "").strip()
        if base_result.returncode != 0 or not base_commit:
            continue

        return {"base_commit": base_commit, "base_ref": ref}

    return None


def _worktree_files_touched(worktree_path: Optional[str], base_sha: Optional[str] = None) -> list:
    """Return files committed or currently changed since this job's diff base.

    ``base_sha`` is the commit recorded at dispatch. Stacked jobs must not
    report files their parent branch already committed (gh:#2245).
    """
    if not worktree_path or not os.path.isdir(worktree_path):
        return []

    resolve_job_diff_base = _pkg("_resolve_job_diff_base")
    base_commit = resolve_job_diff_base(worktree_path, base_sha) if resolve_job_diff_base else None
    if not base_commit:
        base_commit = (_resolve_worktree_base_commit(worktree_path) or {}).get("base_commit")
    if not base_commit:
        return []

    touched = set()

    try:
        diff_result = subprocess.run(
            ["git", "-C", worktree_path, "diff", "--name-only", base_commit, "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        diff_result = None

    if diff_result and diff_result.returncode == 0:
        for path in (diff_result.stdout or "").splitlines():
            path = path.strip()
            if path:
                touched.add(path)

    try:
        working_tree_result = subprocess.run(
            ["git", "-C", worktree_path, "diff", "--name-only", "HEAD"],
            capture_output=True, text=True, check=False,
        )
        untracked_result = subprocess.run(
            ["git", "-C", worktree_path, "ls-files", "--others", "--exclude-standard"],
            capture_output=True, text=True, check=False,
        )
    except Exception:
        working_tree_result = untracked_result = None

    for result in (working_tree_result, untracked_result):
        if result and result.returncode == 0:
            for path in (result.stdout or "").splitlines():
                path = path.strip()
                if path:
                    touched.add(path)

    return sorted(touched)


def _resolve_gate_suite_timeout(timeout: Optional[float] = None) -> float:
    """Resolve a bounded gate suite timeout from argument or dispatch config (default 120s)."""
    raw = timeout
    if raw is None:
        load_config_fn = _pkg("load_config")
        config = load_config_fn() if load_config_fn else {}
        raw = (config.get("dispatch") or {}).get("gate_suite_timeout_seconds", 120)
    if isinstance(raw, bool) or raw is None:
        return 120
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        return 120
    if not math.isfinite(parsed) or parsed <= 0:
        return 120
    return int(parsed) if parsed.is_integer() else parsed


def _run_dispatch_gate(
    job: dict, gate_suite_cmd: str, timeout: Optional[float] = None
) -> Optional[dict]:
    """Runs the configured test-suite command inside a job's worktree.

    Returns {"passed": int, "failed": int, "skipped": int} parsed from the
    command's combined output, or None if no gate command is configured or
    the worktree is unavailable. On timeout, returns a failed result dict with
    reason "gate suite timed out".
    """
    if not gate_suite_cmd:
        return None
    worktree_path = job.get("worktree_path")
    if not _worktree_path_is_available(worktree_path, "run dispatch gate"):
        return None

    effective_timeout = _resolve_gate_suite_timeout(timeout)

    try:
        result = subprocess.run(
            gate_suite_cmd,
            shell=True,
            cwd=worktree_path,
            capture_output=True,
            text=True,
            check=False,
            timeout=effective_timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "passed": 0,
            "failed": 1,
            "skipped": 0,
            "reason": "gate suite timed out",
        }
    except Exception:
        return None

    combined = (result.stdout or "") + "\n" + (result.stderr or "")

    def _count(pattern: str) -> int:
        match = re.search(pattern, combined)
        return int(match.group(1)) if match else 0

    passed = _count(r"(\d+)\s+passed")
    failed = _count(r"(\d+)\s+failed")
    skipped = _count(r"(\d+)\s+skipped")
    # A gate command can fail before pytest emits its normal summary (missing
    # interpreter dependency, collection error, signal, etc.).  A non-zero
    # command must still fail closed instead of looking like a zero-test pass.
    if result.returncode != 0 and failed == 0:
        failed = 1
    return {"passed": passed, "failed": failed, "skipped": skipped}


def _check_dispatch_base_still_fresh(job: dict, repo_path: Optional[str] = None) -> bool:
    """Returns False if job base_branch has moved past job base_sha since dispatch.

    True (fresh) when no base was recorded (legacy jobs, or stacking: never).
    """
    base_branch = job.get("base_branch")
    base_sha = job.get("base_sha")
    if not base_branch or not base_sha:
        return True

    repo_path = repo_path or os.getcwd()
    try:
        tip_result = subprocess.run(
            ["git", "-C", repo_path, "rev-parse", base_branch],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except Exception:
        return True

    current_tip = (tip_result.stdout or "").strip()
    if tip_result.returncode != 0 or not current_tip:
        return True

    return current_tip == base_sha


def _render_dispatch_preview(agent: str, task: str, context_mode: str,
                              agent_id: str = None, story_id: str = None,
                              force_agent: bool = False, requires_gh_write: bool = False,
                              static_baseline: bool = False,
                              task_type: str = None, role: str = None) -> dict:
    """Compute task/context digest data for dispatch inspection.

    Runs the same role/task_type policy gate as dispatch_agent() so a
    --dry-run preview never looks successful for a combination the live
    dispatch would refuse (gh:#2258).
    """
    if task_type:
        from synlynk.policy import check_authority
        try:
            authority = check_authority(
                f"task_dispatch:{task_type}",
                role=role or "dev",
                repo_path=os.getcwd(),
                enforce_role_compat=role is not None,
            )
        except ValueError:
            authority = None  # unknown task_type action shape — not a policy-covered task_type, skip gate
        if authority is not None and not authority.allowed:
            raise RuntimeError(
                f"Dispatch refused: task_type {task_type!r} is not an authorized task_type "
                f"for role {role or 'dev'!r} per policy.json (see #423, #569)."
            )
    requires_gh_write = bool(
        requires_gh_write or _task_requires_gh_write(task, task_type=task_type)
    )
    agent = resolve_dispatch_harness(
        agent, agent_id=agent_id, story_id=story_id,
        force_agent=force_agent, requires_gh_write=requires_gh_write,
        static_baseline=static_baseline, read_only=True,
    )
    task_sha256 = hashlib.sha256(task.encode("utf-8")).hexdigest()
    context_digest = None
    context_bytes = None
    if context_mode != "none":
        context_path = os.path.join(".synlynk", "context.md")
        if os.path.exists(context_path):
            try:
                with open(context_path, "rb") as f:
                    content = f.read()
                context_digest = hashlib.sha256(content).hexdigest()
                context_bytes = len(content)
            except OSError:
                pass
    return {
        "agent": agent,
        "task": task,
        "task_len": len(task),
        "task_sha256": task_sha256,
        "context_mode": context_mode,
        "context_digest": context_digest,
        "context_bytes": context_bytes,
        "requires_gh_write": requires_gh_write,
        "governed_prerequisite": "present" if story_id else "required",
    }


_GH_CLI_WRITE_RE = re.compile(
    r"\bgh\s+(?:issue|pr|release)\s+(?:create|review|comment|close|merge|edit|reopen|delete)\b",
    re.IGNORECASE,
)

_GH_ACTION_TARGET_RE = re.compile(
    r"(?:"
    r"\b(?:review|approv(?:e|ing))\s+(?:(?:the|this)\s+)?(?:github\s+)?(?:pr|pull\s+request)\s*#?\d+\b|"
    r"\b(?:post|submit|add)\s+(?:(?:a|an)\s+)?(?:formal\s+)?(?:github\s+)?(?:pr\s+|pull\s+request\s+)?review\b|"
    r"\b(?:do|conduct|perform)\s+(?:a\s+)?(?:code\s+)?review\s+of\s+(?:github\s+)?(?:pr|pull\s+request)\s*#?\d+\b|"
    r"\b(?:pr|pull\s+request)\s+review\s+(?:for|on|of)\s+(?:pr|pull\s+request)?\s*#?\d+\b|"
    r"\breview\s+and\s+post\b|"
    r"\bclose\s+(?:(?:the|this|all)\s+)?(?:github\s+)?(?:issues?|prs?|pull\s+requests?)\s*#?\d+\b|"
    r"\bclose\s+(?:(?:the|this|all)\s+)?(?:github\s+)?(?:issues?|prs?|pull\s+requests?)\s+(?:as|citing)\b|"
    r"\bmerge\s+(?:(?:the|this)\s+)?(?:github\s+)?(?:pr|pull\s+request)\s*#?\d+\b|"
    r"\bmerge\s+(?:(?:the|this)\s+)?(?:pr|pull\s+request)\s+via\b|"
    r"\bcomment\s+on\s+(?:(?:the|this)\s+)?(?:github\s+)?(?:issues?|prs?|pull\s+requests?)\s*#?\d+\b|"
    r"\bpost\s+(?:(?:a|an)\s+)?(?:comment|response)\s+(?:on|to)\s+(?:(?:the|this)\s+)?(?:github\s+)?(?:issues?|prs?|pull\s+requests?)\s*#?\d+\b|"
    r"\b(?:create|open)\s+(?:(?:a|an)\s+)?(?:new\s+)?(?:github\s+)?(?:pr|pull\s+request)\b"
    r")",
    re.IGNORECASE,
)

_REVIEW_TASK_RE = re.compile(
    r"(?:"
    r"\breview\s+and\s+post\b|"
    r"\bpost(?:\s+(?:a|an))?\s+(?:github\s+)?(?:pr|pull\s+request)\s+review\b|"
    r"\bpost(?:\s+(?:a|an))?\s+review\b|"
    r"\b(?:pr|pull\s+request)\s+review\b|"
    r"\bcode\s+review\s+of\s+(?:github\s+)?(?:pr|pull\s+request)\b|"
    r"\breview\s+(?:github\s+)?(?:pr|pull\s+request)\s*#?\d+\b"
    r")",
    re.IGNORECASE,
)

_PR_OPEN_TASK_RE = re.compile(
    r"\b(?:gh\s+pr\s+create|(?:create|open)\s+(?:(?:a|an)\s+)?(?:new\s+)?(?:github\s+)?(?:pr|pull\s+request))\b",
    re.IGNORECASE,
)

# A pull request the task names directly. ``--issue`` is a separate GOVERNS
# link and must not be substituted for one of these (#2056).
_EXPLICIT_PR_RE = re.compile(
    r"\b(?:pull\s+request|pr)\s*#?\s*(\d+)\b|\bpull/(\d+)\b",
    re.IGNORECASE,
)


def _task_opens_pr(task: str) -> bool:
    return bool(_PR_OPEN_TASK_RE.search(task or ""))


_GOVERNS_LINKAGE_WARNING = (
    "GOVERNS linkage missing — dispatch proceeding, but this will hard-fail once #1990 ships"
)
_UNSUPPLIED = object()
_FTUE_FIRST_WIN_STORY_ID = "story-ftue-firstwin"


def _governs_linkage_resolvable(
    *,
    story_id: Optional[str] = None,
    issue: Optional[int] = None,
    pr: Optional[int] = None,
    task: str = "",
) -> bool:
    """True when --story, --issue, or --pr can be resolved for this dispatch.

    ``--issue`` is resolvable from the flag or from a ``#N`` mention in the
    task (the CLI auto-detect). ``--pr`` is resolvable from an explicit
    number or from a pull-request number named in the task. An ad-hoc
    ``story-adhoc-*`` id synthesized later does not count.
    """
    if story_id:
        return True
    if issue is not None or pr is not None:
        return True
    if _explicit_pr_numbers(task):
        return True
    from synlynk.story_provisioning import _detect_issue_number

    return _detect_issue_number(task or "", issue=None) is not None


def _emit_missing_governs_linkage_warning(sentinel_path: Optional[str] = None) -> None:
    """Loud, non-blocking notice that #1990's hard-fail is not in force yet."""
    print(f"  ⚠ {_GOVERNS_LINKAGE_WARNING}")
    write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
    path = sentinel_path or os.path.join(".synlynk", "sentinel.md")
    write_alert("WARNING", "GOVERNS_LINKAGE_MISSING", _GOVERNS_LINKAGE_WARNING, path)


def _check_story_already_merged_pr_warning(
    story_id,
    db_conn=None,
    sentinel_path=None,
):
    """Non-blocking preflight warning when *story_id* already has a merged PR
    referencing it (gh:#6168 fix 3) — a duplicate-work signal, not a gate.

    Fails soft: any gh failure, timeout, bad JSON, or missing story returns
    None without raising. Never refuses dispatch or touches story status.
    """
    if not story_id:
        return None
    try:
        gh_issue = None
        if db_conn is not None:
            row = db_conn.execute(
                "SELECT gh_issue FROM stories WHERE story_id=?", (story_id,)
            ).fetchone()
            if row is None:
                return None
            gh_issue = row[0]
        search = f"{story_id} OR gh:#{gh_issue}" if gh_issue else story_id
        result = subprocess.run(
            ["gh", "pr", "list", "--state", "merged", "--search", search, "--json", "number,title"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return None
        prs = json.loads(result.stdout or "[]")
    except Exception:
        return None
    if not prs:
        return None
    numbers = ", ".join(f"#{pr['number']}" for pr in prs if pr.get("number") is not None)
    if not numbers:
        return None
    message = (
        f"story {story_id} already has a merged PR ({numbers}) referencing it — "
        "verify this dispatch is not duplicate work before proceeding"
    )
    print(f"  ⚠ {message}")
    write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
    path = sentinel_path or os.path.join(".synlynk", "sentinel.md")
    write_alert("WARNING", "STORY_ALREADY_MERGED_PR", message, path)
    return message


def _explicit_pr_numbers(task: str) -> list[int]:
    """Return PR numbers named in *task*, in first-seen order."""
    found: list[int] = []
    for match in _EXPLICIT_PR_RE.finditer(task or ""):
        raw = match.group(1) or match.group(2)
        number = int(raw)
        if number not in found:
            found.append(number)
    return found


def _resolve_gh_write_target(
    task: str,
    issue: Optional[int],
    kind: Optional[str],
    requires_gh_write: bool,
    expect: Optional[str] = None,
) -> tuple[Optional[str], str, Optional[str]]:
    """Resolve ``(gh_write_target, kind, cross_branch_pr)``.

    ``--issue`` associates the dispatch (GOVERNS). When the task names a
    different pull request, that PR is the verification target for a review or
    merge. A comment or close stays on the object named by that verb.
    ``cross_branch_pr`` is set when the named PR is an existing PR rather than
    a PR this job's own branch is about to open, so the completion oracle can
    read that PR instead of the local worktree diff.
    """
    resolved_kind = kind or "issue"
    if not requires_gh_write:
        return None, resolved_kind, None

    issue_number = int(issue) if issue is not None else None
    # A comment or close must not inherit a PR that the prompt only mentions
    # as context (gh:#2309, job-965cb726 / job-e9ec7d3e).
    if _has_unnegated(_CLOSE_TASK_RE, task or ""):
        anchored = _anchored_effect_target(task, "closed", issue_number, resolved_kind)
        if anchored is not None:
            prefix, number = anchored
            return f"{prefix}:{number}", prefix, None
        if issue_number is not None:
            prefix = "pr" if resolved_kind == "pr" else "issue"
            return f"{prefix}:{issue_number}", prefix, None
    elif (expect or _gh_write_expectation(task)) == "comment_posted":
        anchored = _anchored_effect_target(task, "comment_posted", issue_number, resolved_kind)
        if anchored is not None:
            prefix, number = anchored
            return f"{prefix}:{number}", prefix, None
        if issue_number is not None:
            prefix = "pr" if resolved_kind == "pr" else "issue"
            return f"{prefix}:{issue_number}", prefix, None

    pr_numbers = _explicit_pr_numbers(task)
    distinct = [number for number in pr_numbers if issue_number is None or number != issue_number]
    number: Optional[int] = None
    if distinct:
        number = distinct[0]
        resolved_kind = "pr"
    elif issue_number is not None:
        number = issue_number
    else:
        issue_match = re.search(r"\bissues?\s*#?\s*(\d+)\b", task or "", re.IGNORECASE)
        if pr_numbers:
            number = pr_numbers[0]
            resolved_kind = "pr"
        elif issue_match:
            number = int(issue_match.group(1))
            resolved_kind = "issue"
        else:
            print(
                "  ⚠ --requires-gh-write task has no numbered PR/issue target; "
                "falling back to worktree activity verification",
                file=sys.stderr,
            )
            return None, resolved_kind, None

    prefix = "pr" if resolved_kind == "pr" else "issue"
    target = f"{prefix}:{number}"
    # Only a PR number that is not the --issue link is cross-branch. Jobs that
    # name the same number (or no PR) keep the existing local-diff / gh-write
    # evidence path, including "open a PR" for the linked issue.
    cross_branch = f"pr:{number}" if issue_number is not None and distinct else None
    return target, resolved_kind, cross_branch


_COMMENT_TASK_RE = re.compile(
    r"\b(?:gh\s+)?(?:pr|issue)\s+comment\b|"
    r"\b(?:comment|post\s+(?:a\s+)?comment)\s+(?:on|to)\b|"
    r"\b(?:groom|grooming|triage|audit|summarize|summary|findings|note|post\s+update|leave\s+feedback)\b",
    re.IGNORECASE,
)
_CLOSE_TASK_RE = re.compile(
    r"\b(?:gh\s+)?(?:pr|issue)\s+(?:close|reopen)\b|\bclose\s+(?:issue|ticket|pr|#\d+)\b",
    re.IGNORECASE,
)
_COMMENT_TARGET_RE = re.compile(
    r"\bcomment\s+on\s+(?:the\s+|parent\s+)?"
    r"(?:(?P<kind>issue|pr|pull\s+request)\s+)?#(?P<num>\d+)\b",
    re.IGNORECASE,
)
_CLOSE_TARGET_RE = re.compile(
    r"\b(?:gh\s+)?(?P<cli>pr|issue)\s+close\s+#?(?P<cli_num>\d+)\b"
    r"|\bclose\s+(?:(?P<kind>issue|ticket|pr|pull\s+request)\s+)?#(?P<num>\d+)\b",
    re.IGNORECASE,
)


def _phrase_is_negated(text: str, start: int) -> bool:
    """True when the phrase at *start* is preceded by "not" or "don't"."""
    window = (text or "")[max(0, start - 16):start]
    return bool(re.search(r"\b(?:not|don't|dont)\s+$", window, re.IGNORECASE))


def _has_unnegated(pattern: re.Pattern, text: str) -> bool:
    for match in pattern.finditer(text or ""):
        if not _phrase_is_negated(text or "", match.start()):
            return True
    return False


def _ref_prefix(
    number: int,
    kind_word: Optional[str],
    issue_number: Optional[int],
    passed_kind: str,
    task: str,
) -> str:
    word = (kind_word or "").lower()
    if word in ("pr", "pull request"):
        return "pr"
    if word in ("issue", "ticket"):
        return "issue"
    if issue_number is not None and int(number) == int(issue_number):
        return "pr" if passed_kind == "pr" else "issue"
    if re.search(rf"\b(?:pull\s+request|pr)\s*#?\s*{int(number)}\b", task or "", re.IGNORECASE):
        return "pr"
    return "issue"


def _anchored_effect_target(
    task: str,
    effect: str,
    issue_number: Optional[int],
    passed_kind: str,
) -> Optional[tuple[str, int]]:
    """Return ``(prefix, number)`` for the object a comment or close verb names."""
    text = task or ""
    if effect == "comment_posted":
        for match in _COMMENT_TARGET_RE.finditer(text):
            if _phrase_is_negated(text, match.start()):
                continue
            number = int(match.group("num"))
            return _ref_prefix(number, match.group("kind"), issue_number, passed_kind, text), number
        return None
    for match in _CLOSE_TARGET_RE.finditer(text):
        if _phrase_is_negated(text, match.start()):
            continue
        if match.group("cli_num"):
            number = int(match.group("cli_num"))
            kind_word = match.group("cli")
        else:
            number = int(match.group("num"))
            kind_word = match.group("kind")
        return _ref_prefix(number, kind_word, issue_number, passed_kind, text), number
    return None


def _gh_write_expectation(task: str, task_type: str = None, target: Optional[str] = None) -> str:
    """Return the delivery effect expected from a GitHub-writing task."""
    text = task or ""
    if task_type == "review" or _REVIEW_TASK_RE.search(text):
        return "review_posted"
    # Merge before open: prompts often say "Do not open a new PR" after a merge
    # instruction (job-be622768 stored pr_open and never verified the squash).
    if re.search(r"\b(?:gh\s+)?pr\s+merge\b|\bmerge\s+(?:the\s+)?(?:github\s+)?(?:pr|pull\s+request)\b", text, re.IGNORECASE):
        return "merged"
    if _task_opens_pr(text):
        return "pr_open"
    # Close wins over a comment posted in the same instruction. "Do not close"
    # does not count, and "closed #N" narrative does not match this verb.
    if _has_unnegated(_CLOSE_TASK_RE, text):
        return "closed"
    if _COMMENT_TASK_RE.search(text):
        return "comment_posted"
    if target and target.startswith("issue:"):
        return "comment_posted"
    # Preserve the historical contract for explicitly targeted legacy writes.
    return "closed"


def _task_requires_gh_write(task: str, task_type: str = None) -> bool:
    """Infer GitHub-write intent so operators do not have to remember a flag.

    The explicit ``--requires-gh-write`` flag remains the override. This detector
    checks for explicit ``gh`` CLI write invocations or tight co-occurrence of
    GitHub write actions directly paired with target objects (PRs/issues), preventing
    false positives on file paths, tracking issue mentions, and non-action prose.
    """
    if task_type in ("calibration", "calibration_verify", "eval", "review"):
        return False
    text = task or ""
    if _GH_CLI_WRITE_RE.search(text):
        return True
    return bool(_GH_ACTION_TARGET_RE.search(text))


def _cleanup_stale_worktree_preflight(worktree_path: str) -> bool:
    """Safely remove a stale worktree directory before dispatch spawn (#2185)."""
    if not worktree_path or not os.path.exists(worktree_path):
        return True
    try:
        import shutil
        subprocess.run(["git", "worktree", "remove", "--force", worktree_path], cwd=os.getcwd(), capture_output=True)
        if os.path.exists(worktree_path):
            shutil.rmtree(worktree_path, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=os.getcwd(), capture_output=True)
        return not os.path.exists(worktree_path)
    except Exception:
        return False




def _infer_task_type(task: str) -> Optional[str]:
    """Infer only an unambiguous PR review task type from task text."""
    text = task or ""
    if _REVIEW_TASK_RE.search(text):
        return "review"
    return None


def _job_summary_path(job_id: str) -> str:
    return os.path.join(".synlynk/logs", f"{job_id}.summary")


def _summary_status_label(summary_text: str) -> Optional[str]:
    match = re.search(r"^status:\s+(.*)$", summary_text, re.MULTILINE)
    if not match:
        return None
    return match.group(1).strip()


def _summary_files_touched_count(summary_text: str) -> Optional[int]:
    match = re.search(r"^files:\s+(\d+)\s+touched$", summary_text, re.MULTILINE)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


_GITHUB_MCP_CANCELLATION_MARKERS = (
    '"message":"user cancelled MCP tool call"',
    "GitHub review submission was cancelled by the connector again;",
)


def _log_is_provider_quota_exhausted(log_text: Optional[str]) -> bool:
    """True when a harness log shows a provider credit or quota rejection.

    A bare HTTP 429 is not enough: job logs mention that status for unrelated
    retries. The Agy credit failure names RESOURCE_EXHAUSTED or the credit
    balance sentence (gh:#5012).
    """
    lowered = (log_text or "").lower()
    return (
        "resource_exhausted" in lowered
        or "credits balance is too low" in lowered
        or "your ai credits balance" in lowered
    )


def _record_provider_quota_exhaustion(agent: str) -> None:
    """Zero the 5h window after an observed provider rejection.

    The next preflight then defers instead of starting another job against
    the same empty pool. A ledger failure must not hide the job summary.
    """
    if not agent:
        return
    try:
        from synlynk.quota import _force_exhaust_quota

        get_db = _pkg("_get_db")
        if not get_db:
            return
        conn = get_db()
        try:
            _force_exhaust_quota(conn, agent, "5h")
        finally:
            conn.close()
    except Exception:
        return


def _begin_immediate(conn) -> bool:
    """Take the write lock so the quota check and reservation commit together."""
    try:
        if conn.in_transaction:
            conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        return True
    except sqlite3.OperationalError:
        return False


def _has_github_mcp_cancellation(log_text: Optional[str]) -> bool:
    """Return whether a job log records a cancelled GitHub MCP write.

    The connector's JSON error is the primary marker.  The agent-emitted
    summary phrase is retained as a fallback for logs where the structured
    MCP event is abbreviated or omitted.
    """
    return bool(log_text) and any(marker in log_text for marker in _GITHUB_MCP_CANCELLATION_MARKERS)


def _claude_receipt_diagnostics(result: dict) -> tuple:
    """Read native transcript evidence; absent transcripts must stay unknown."""
    session_id = result.get("session_id", "")
    if not isinstance(session_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id):
        return "unknown", "unknown"
    paths = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{session_id}.jsonl"))
    if len(paths) != 1:
        return "unknown", "unknown"
    stop_reason, tool_ids = "unknown", set()
    try:
        with open(paths[0]) as transcript:
            for line in transcript:
                event = json.loads(line)
                if event.get("type") != "assistant":
                    continue
                message = event.get("message") or {}
                stop_reason = message.get("stop_reason") or stop_reason
                for block in message.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id"):
                        tool_ids.add(block["id"])
    except (OSError, ValueError, TypeError, AttributeError):
        return "unknown", "unknown"
    return stop_reason, len(tool_ids)


def _format_job_summary(job_id: str, agent: str, story_id: Optional[str],
                        exit_code: Optional[int], duration_s: Optional[float],
                        in_tokens: int, out_tokens: int, cost_usd: float,
                        files_touched: Optional[list] = None,
                        worktree_path: Optional[str] = None,
                        worktree_branch: Optional[str] = None,
                        status_label: Optional[str] = None,
                        note: Optional[str] = None,
                        base_branch: Optional[str] = None,
                        base_sha: Optional[str] = None,
                        suite_result: Optional[dict] = None,
                        task_sha256: Optional[str] = None,
                        task_preview: Optional[str] = None,
                        log_text: Optional[str] = None) -> str:
    """Formats the structured completion summary for a finished job."""
    files_touched = sorted(set(files_touched or []))
    story_label = story_id or "-"
    provider_rejected = (
        exit_code not in (0, None)
        and _log_is_provider_quota_exhausted(log_text)
    )
    exit_code = -1 if exit_code is None else exit_code
    if status_label is None and provider_rejected:
        if files_touched:
            status_label = f"QUOTA_EXHAUSTED (partial work, {len(files_touched)} files)"
            note = note or (
                "provider credit or quota pool rejected the job; "
                "touched files in the worktree are partial and unusable"
            )
        else:
            status_label = "QUOTA_EXHAUSTED (no files written)"
            note = note or (
                "provider credit or quota pool rejected the job before any file was written"
            )
    status_label = status_label or ("OK (exit 0)" if exit_code == 0 else f"FAILED (exit {exit_code})")
    if exit_code == 0 and _has_github_mcp_cancellation(log_text):
        status_label = f"{status_label} — GH WRITE CANCELLED"
    duration_label = f"{duration_s:.1f}s" if duration_s is not None else "?s"
    worktree_line = ""
    note_line = f"note:     {note}\n" if note else ""
    task_line = f"task:     {task_preview}\n" if task_preview else ""
    task_sha_line = f"task_sha256: {task_sha256}\n" if task_sha256 else ""
    diagnostics_line = ""
    if agent == "claude" and log_text:
        try:
            result = json.loads(log_text)
            if (isinstance(result, dict) and result.get("type") == "result"
                    and str(result.get("result", "")).strip().startswith("SYNLYNK_TASK_RECEIVED:")
                    and len(str(result.get("result", "")).strip().splitlines()) <= 2):
                denials = [
                    {key: denial[key] for key in ("tool_name", "tool_use_id") if key in denial}
                    for denial in result.get("permission_denials", []) if isinstance(denial, dict)
                ]
                stop_reason, tool_count = _claude_receipt_diagnostics(result)
                diagnostics_line = (
                    f"stop_reason: {stop_reason}\n"
                    f"tool_call_count: {tool_count}\n"
                    f"permission_denials: {json.dumps(denials, sort_keys=True)}\n"
                )
        except (ValueError, TypeError):
            pass
    base_line = ""
    if base_branch:
        sha_label = f" @ {base_sha[:8]}" if base_sha else ""
        base_line = f"base:     {base_branch}{sha_label}\n"
    suite_line = ""
    if suite_result:
        suite_line = (
            f"suite:    {suite_result.get('passed', 0)} passed, "
            f"{suite_result.get('failed', 0)} failed, "
            f"{suite_result.get('skipped', 0)} skipped\n"
        )
    if worktree_path:
        branch_note = f" (branch: {worktree_branch})" if worktree_branch else ""
        worktree_line = f"worktree: {worktree_path}{branch_note}\n"
    files_line = f"files:    {len(files_touched)} touched\n"
    if files_touched:
        visible_files = files_touched[:20]
        rendered_files = "".join(f"          {path}\n" for path in visible_files)
        more_count = len(files_touched) - len(visible_files)
        if more_count > 0:
            rendered_files += f"          +{more_count} more\n"
        files_line += rendered_files
    from synlynk.report_cmd import report_hint

    report_line = f"{report_hint(job_id)}\n"
    load_config_fn = _pkg("load_config")
    config = load_config_fn() if load_config_fn else {}
    if is_fenced_command("jobs", config):
        fence = FenceData(
            command="jobs",
            kind="actual",
            in_tokens=in_tokens,
            out_tokens=out_tokens,
            cost_usd=cost_usd,
            basis="structured_output",
            hints=_fence_hints(["Run \"synlynk watch\" for a live overview"]),
            label=job_id,
        )
        return (
            f"-- job {job_id} complete ---------\n"
            f"agent:    {agent}   story: {story_label}\n"
            f"status:   {status_label}\n"
            f"{note_line}"
            f"{diagnostics_line}"
            f"{base_line}"
            f"{suite_line}"
            f"duration: {duration_label}\n"
            f"{render_task_fence(fence)}"
            f"{worktree_line}"
            f"{files_line}"
            f"{task_line}"
            f"{task_sha_line}"
            f"{report_line}"
            f"---------------------------------\n"
        )
    return (
        f"-- job {job_id} complete ---------\n"
        f"agent:    {agent}   story: {story_label}\n"
        f"status:   {status_label}\n"
        f"{note_line}"
        f"{diagnostics_line}"
        f"{base_line}"
        f"{suite_line}"
        f"duration: {duration_label}\n"
        f"tokens:   in {in_tokens:,}  out {out_tokens:,}  (~${cost_usd:.2f})\n"
        f"{worktree_line}"
        f"{files_line}"
        f"{task_line}"
        f"{task_sha_line}"
        f"{report_line}"
        f"---------------------------------\n"
    )


def _write_job_summary(job_id: str, agent: str, story_id: Optional[str],
                       exit_code: Optional[int], duration_s: Optional[float],
                       in_tokens: int, out_tokens: int, cost_usd: float,
                       files_touched: Optional[list],
                       worktree_path: Optional[str] = None,
                       worktree_branch: Optional[str] = None,
                       status_label: Optional[str] = None,
                       note: Optional[str] = None,
                       base_branch: Optional[str] = None,
                       base_sha: Optional[str] = None,
                       suite_result: Optional[dict] = None,
                       task_sha256: Optional[str] = None,
                       task_preview: Optional[str] = None,
                       log_text: Optional[str] = None) -> str:
    """Writes a structured completion summary for a job and returns the text."""
    os.makedirs(".synlynk/logs", exist_ok=True)
    summary = _format_job_summary(
        job_id, agent, story_id, exit_code, duration_s, in_tokens, out_tokens,
        cost_usd, files_touched, worktree_path=worktree_path, worktree_branch=worktree_branch,
        status_label=status_label, note=note, base_branch=base_branch, base_sha=base_sha,
        suite_result=suite_result, task_sha256=task_sha256, task_preview=task_preview,
        log_text=log_text,
    )
    if exit_code not in (None, 0) and _log_is_provider_quota_exhausted(log_text):
        _record_provider_quota_exhaustion(agent)
    summary_path = _job_summary_path(job_id)
    existing_summary = None
    if os.path.exists(summary_path):
        try:
            with open(summary_path) as f:
                existing_summary = f.read()
        except OSError:
            existing_summary = None
    existing_status = _summary_status_label(existing_summary) if existing_summary else None
    existing_files_touched = _summary_files_touched_count(existing_summary) if existing_summary else None
    new_status = _summary_status_label(summary)
    # Do not downgrade a verified OK summary with an ambiguous race rewrite
    # (FAILED_UNVERIFIED / UNKNOWN / fabricated timed_out exit -9 from #753 reconcile).
    if existing_status == "OK (exit 0)" and new_status:
        if (
            new_status.startswith("FAILED")
            or new_status.startswith("FAILED_UNVERIFIED")
            or new_status == "UNKNOWN (exit unknown)"
            or "timed_out" in new_status.lower()
        ):
            return existing_summary
    if (
        existing_summary
        and existing_files_touched
        and not (files_touched or [])
        and exit_code in (None, -1, -9)
        and existing_status
        and re.match(r"^(?:OK|FAILED)\s+\(exit\s+-?\d+\)$", existing_status)
    ):
        return existing_summary
    with open(summary_path, "w") as f:
        f.write(summary)
    return summary


#: Harnesses whose structured capture is terminal-only, so a marker printed as
#: the first output line is not recoverable from the captured artifact and the
#: final response is additionally asked for.  Every other harness keeps the
#: legacy prompt verbatim (gh:#4327, spec 2026-12-04).
_FINAL_RESULT_RECEIPT_HARNESSES = frozenset({"claude"})


def _render_task_receipt_instruction(
    task_sha256: Optional[str], harness: Optional[str] = None
) -> str:
    """Returns a prompt-prepend block instructing the agent to echo the
    task digest (see #720 receipt protocol).

    For a harness in :data:`_FINAL_RESULT_RECEIPT_HARNESSES`, a text-only first
    turn ends ``claude --print`` with no work done, so the prompt asks the
    agent to do the task normally and include the marker as a complete line in
    its final response instead of printing it as its very first output.
    ``harness=None`` and every other harness keep the legacy first-output text,
    so a caller that does not know the harness never opts a harness in by
    accident.
    """
    if not task_sha256:
        return ""
    if harness in _FINAL_RESULT_RECEIPT_HARNESSES:
        return (
            "## Task Receipt (required)\n"
            "Do the task normally, and put this exact line as a complete line "
            "in your final response:\n"
            f"SYNLYNK_TASK_RECEIVED: {task_sha256}\n\n"
        )
    return (
        "## Task Receipt (required)\n"
        "Before doing anything else, print this exact line as your very "
        "first output:\n"
        f"SYNLYNK_TASK_RECEIVED: {task_sha256}\n"
        "Then proceed with the task below.\n\n"
    )


def _render_instruction_receipt_instruction(
    instruction_file: Optional[str], harness: Optional[str] = None
) -> str:
    """Returns a prompt-prepend block instructing the agent to confirm that
    its project instruction file was loaded by echoing its version tag
    (see #347 instruction-receipt protocol).

    As with :func:`_render_task_receipt_instruction`, the final-response ask is
    scoped to terminal-only-capture harnesses; all others keep the legacy text.
    """
    if not instruction_file:
        return ""
    block = (
        "## Instruction Receipt (required)\n"
        f"Confirm that your project instruction file ({instruction_file}) is loaded.\n"
        "Print this exact line as your second output line (immediately after SYNLYNK_TASK_RECEIVED if present):\n"
        "SYNLYNK_INSTRUCTION_VERSION: <version>\n"
        "where <version> is the version string from your instruction file (e.g. from `synlynk:start version=\"...\"` or `synlynk:harness ...`).\n"
        "If no instruction file is loaded, print:\n"
        "SYNLYNK_INSTRUCTION_VERSION: none\n"
        "Before any `gh pr review --approve` or `gh pr merge`, write that same "
        "SYNLYNK_INSTRUCTION_VERSION line and nothing else to "
        "`$SYNLYNK_INSTRUCTION_RECEIPT_FILE` when that variable is set. "
        "Those GitHub commands are refused while the receipt is missing, `none`, "
        "or a version other than the instruction file's version.\n"
    )
    if harness in _FINAL_RESULT_RECEIPT_HARNESSES:
        block += (
            "Repeat that same line as a complete line in your final response "
            "as well, so it survives terminal-only structured capture. A "
            "final-result copy is a self-report, not proof that the file was "
            "read.\n"
        )
    return block + "\n"


_PR_REVIEW_RETRY_GUARD = (
    "## PR Review Retry Guard (MANDATORY)\n"
    "For a `BEHIND` or `DIRTY` PR, allow at most 2 `gh pr update-branch` "
    "→ CI-wait cycles. If the PR is still `BEHIND` or `DIRTY` after the "
    "second cycle, stop retrying and report back for escalation.\n\n"
)

# A present graph is stale once HEAD has moved past the commit recorded at extract
# time. Zero-drift invariant ensures dispatch context is always synchronized to current HEAD.
_GRAPH_STALE_COMMIT_THRESHOLD = 0
_GRAPH_STALE_MTIME_SECONDS = 7 * 24 * 60 * 60
_CONTEXT_BUILD_SENTINEL_CODE = "CONTEXT_BUILD_DEGRADED"
_CONTEXT_BUDGET_EXCEEDED_CODE = "CONTEXT_BUDGET_EXCEEDED"



def _read_graph_built_at_commit(repo_root: str) -> str:
    """Return the commit the on-disk graph was built at, or ""."""
    out_dir = os.path.join(repo_root, ".synlynk", "graphify-out")
    # manifest.json is the stamp written by _run_graphify_extract. graph.json
    # can be multi-megabyte, so only a prefix is scanned for the same key.
    candidates = (
        (os.path.join(out_dir, "manifest.json"), None),
        (os.path.join(out_dir, "graph.json"), 65536),
    )
    for path, limit in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                raw = fh.read() if limit is None else fh.read(limit)
        except OSError:
            continue
        for key in ("built_at_commit", "head_commit"):
            match = re.search(rf'"{key}"\s*:\s*"([^"]+)"', raw)
            if match and match.group(1).strip():
                return match.group(1).strip()
    return ""


def _commits_since_graph_build(repo_root: str, built_at_commit: str) -> Optional[int]:
    """Commits reachable from HEAD but not from built_at_commit.

    Returns None when git cannot measure the distance (missing repo, unknown
    commit, timeout) so the caller can fall back to mtime.
    """
    built = (built_at_commit or "").strip()
    if not built:
        return None
    try:
        result = subprocess.run(
            ["git", "-C", repo_root, "rev-list", "--count", f"{built}..HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if result.returncode != 0:
        return None
    raw = (result.stdout or "").strip()
    try:
        return int(raw)
    except ValueError:
        return None


def _graph_mtime_is_stale(graph_file: str, *, now: Optional[float] = None) -> bool:
    try:
        age = (time.time() if now is None else now) - os.path.getmtime(graph_file)
    except OSError:
        return True
    return age > _GRAPH_STALE_MTIME_SECONDS


def _graph_needs_refresh(repo_root: str, graph_file: str) -> bool:
    """True when the graph is missing or stale relative to HEAD (#2140)."""
    if not os.path.exists(graph_file):
        return True
    built_at = _read_graph_built_at_commit(repo_root)
    distance = _commits_since_graph_build(repo_root, built_at)
    if distance is None:
        return _graph_mtime_is_stale(graph_file)
    return distance > _GRAPH_STALE_COMMIT_THRESHOLD


def _warn_context_build_failure(step: str, reason: str, repo_root: str) -> None:
    """Log a context-build failure and record a sentinel alert (#2141).

    Graph extraction and pack synthesis used to swallow every exception.
    A degraded prompt must stay visible to the job log and to `synlynk sentinel`.
    """
    message = f"{step} failed: {reason}"
    print(f"  ⚠ context build: {message}", file=sys.stderr)
    sentinel_path = os.path.join(repo_root, ".synlynk", "sentinel.md")
    try:
        from synlynk.sentinel import _write_sentinel_alert

        _write_sentinel_alert(
            "WARN",
            _CONTEXT_BUILD_SENTINEL_CODE,
            message,
            sentinel_path=sentinel_path,
        )
    except Exception as exc:
        print(
            f"  ⚠ context build: could not record sentinel alert "
            f"({type(exc).__name__}: {exc})",
            file=sys.stderr,
        )


def _warn_context_budget_exceeded(tokens: int, limit: int, repo_root: str) -> None:
    """Log a budget exceeded warning and record a sentinel alert."""
    message = (
        f"dispatch context payload ({tokens} tokens) exceeds standard budget ({limit} tokens). "
        "Use --full-context to bypass the budget limit."
    )
    print(f"  ⚠ context budget: {message}", file=sys.stderr)
    sentinel_path = os.path.join(repo_root, ".synlynk", "sentinel.md")
    try:
        from synlynk.sentinel import _write_sentinel_alert

        _write_sentinel_alert(
            "WARN",
            _CONTEXT_BUDGET_EXCEEDED_CODE,
            message,
            sentinel_path=sentinel_path,
        )
    except Exception as exc:
        print(
            f"  ⚠ context budget: could not record sentinel alert "
            f"({type(exc).__name__}: {exc})",
            file=sys.stderr,
        )



# Verbose pytest output is resent as cache-hit input on every later tool
# round. Keep at most this many characters of a verify step in the transcript.
VERIFY_OUTPUT_INLINE_LIMIT = 4000
VERIFY_OUTPUT_TAIL_LINES = 30
_VERIFY_INLINE_HEADROOM = 32


def _verify_job_label(job_id: str) -> str:
    label = (job_id or "verify").replace("/", "-").replace("\\", "-").strip()
    return label or "verify"


def verify_log_relpath(job_id: str, index: int = 1) -> str:
    """Relative path of a spilled verify log inside the job worktree."""
    return f".synlynk/logs/{_verify_job_label(job_id)}-verify-{int(index)}.log"


def _verify_output_tail(text: str, lines: int = VERIFY_OUTPUT_TAIL_LINES) -> str:
    return "\n".join((text or "").splitlines()[-lines:])


def summarize_verify_output(
    output: str,
    exit_code: int,
    *,
    job_id: str,
    worktree: str,
    index: int = 1,
    threshold: int = VERIFY_OUTPUT_INLINE_LIMIT,
) -> str:
    """Return a transcript-safe verify summary.

    When the captured output is too large to keep inline, the full text is
    written to ``.synlynk/logs/<job_id>-verify-<n>.log`` under ``worktree``.
    The returned string always includes the exit code and stays within
    ``threshold`` characters.
    """
    output = output or ""
    prefix = f"exit_code={exit_code}\n"
    if len(output) <= threshold and len(prefix) + len(output) <= threshold:
        return prefix + output

    root = worktree or os.getcwd()
    logs_dir = os.path.join(root, ".synlynk", "logs")
    os.makedirs(logs_dir, exist_ok=True)
    rel = verify_log_relpath(job_id, index)
    log_path = os.path.join(root, rel)
    with open(log_path, "w", encoding="utf-8") as handle:
        handle.write(output)

    header = f"{prefix}full_log={rel}\n"
    budget = threshold - len(header)
    tail = _verify_output_tail(output)
    if budget < 0:
        header = prefix
        budget = threshold - len(header)
    if len(tail) > budget:
        tail = tail[-budget:] if budget > 0 else ""
    summary = header + tail
    if len(summary) > threshold:
        summary = summary[:threshold]
    return summary


def run_verify_step(
    command: str,
    *,
    job_id: str,
    worktree: str = None,
    index: int = 1,
) -> str:
    """Run a verify command and return only a transcript-safe summary."""
    root = worktree or os.getcwd()
    completed = subprocess.run(
        command,
        shell=True,
        cwd=root,
        capture_output=True,
        text=True,
    )
    output = f"{completed.stdout or ''}{completed.stderr or ''}"
    return summarize_verify_output(
        output,
        completed.returncode,
        job_id=job_id,
        worktree=root,
        index=index,
    )


def verify_step_shell(command: str, job_id: str, index: int = 1) -> str:
    """Shell form of ``run_verify_step`` for the How to Verify contract.

    The harness tool result is this command's stdout, so the full pytest
    stream is redirected to a log once it passes the inline limit.
    """
    import shlex

    log_rel = verify_log_relpath(job_id, index)
    quoted_log = shlex.quote(log_rel)
    inline_limit = VERIFY_OUTPUT_INLINE_LIMIT - _VERIFY_INLINE_HEADROOM
    tail_budget = VERIFY_OUTPUT_INLINE_LIMIT - _VERIFY_INLINE_HEADROOM
    return (
        "mkdir -p .synlynk/logs && "
        "_synlynk_verify_out=$(mktemp) && "
        f"{{ {command}; }} > \"$_synlynk_verify_out\" 2>&1; "
        "ec=$?; "
        "_synlynk_verify_bytes=$(wc -c < \"$_synlynk_verify_out\" | tr -d ' '); "
        f"if [ \"$_synlynk_verify_bytes\" -gt {inline_limit} ]; then "
        f"mv \"$_synlynk_verify_out\" {quoted_log}; "
        "echo exit_code=$ec; "
        f"echo full_log={log_rel}; "
        f"tail -n {VERIFY_OUTPUT_TAIL_LINES} {quoted_log} | head -c {tail_budget}; "
        "else "
        "echo exit_code=$ec; "
        "cat \"$_synlynk_verify_out\"; "
        "rm -f \"$_synlynk_verify_out\"; "
        "fi; "
        "exit $ec"
    )


def _format_prompt_for_agent(agent: str, context_text: str, story_id: str,
                              task: str, file_section: str, verify_section: str,
                              cwd_hint: Optional[str] = None,
                              task_sha256: Optional[str] = None,
                              instruction_file: Optional[str] = None,
                              role: Optional[str] = None,
                              *, requires_gh_write: bool = False,
                              full_context: bool = False,
                              instruction_body: Optional[str] = None) -> str:
    """Returns a prompt formatted for the agent's preferred input style."""
    requires_gh_write = bool(
        requires_gh_write or _task_requires_gh_write(task)
    )
    receipt_instruction = _render_task_receipt_instruction(task_sha256, harness=agent)
    instruction_receipt = _render_instruction_receipt_instruction(
        instruction_file, harness=agent
    )
    instruction_section = ""
    if instruction_body and instruction_file:
        instruction_section = (
            f"## Project Instruction File ({instruction_file})\n"
            "This file is loaded as part of your initial dispatch context. "
            "Take SYNLYNK_INSTRUCTION_VERSION from its synlynk:start version.\n\n"
            f"{instruction_body.strip()}\n\n"
        )
    headers = f"{receipt_instruction}{instruction_receipt}{instruction_section}"

    repo_root = cwd_hint or os.getcwd()
    graph_file = os.path.join(repo_root, ".synlynk", "graphify-out", "graph.json")
    if _graph_needs_refresh(repo_root, graph_file):
        try:
            from synlynk.scan import _run_graphify_extract
            refreshed = _run_graphify_extract(repo_root)
            if refreshed is False:
                _warn_context_build_failure(
                    "graph extraction",
                    "graphify extract returned failure",
                    repo_root,
                )
        except Exception as exc:
            _warn_context_build_failure(
                "graph extraction",
                f"{type(exc).__name__}: {exc}",
                repo_root,
            )
    try:
        if full_context:
            from synlynk.pack import synthesize_context_pack
            pack_text = synthesize_context_pack(repo_root, task_text=task, story_id=story_id)
        else:
            from synlynk.pack import pack_body, synthesize_sub3k_context_pack
            pack_text = synthesize_sub3k_context_pack(repo_root, task_text=task, story_id=story_id, max_tokens=3000)
            if not pack_body(pack_text):
                from synlynk.pack import synthesize_context_pack
                pack_text = synthesize_context_pack(repo_root, task_text=task, story_id=story_id, token_budget=3000)
        if pack_text:
            context_text = f"{context_text}\n\n{pack_text}" if context_text else pack_text
    except Exception as exc:
        _warn_context_build_failure(
            "pack synthesis",
            f"{type(exc).__name__}: {exc}",
            repo_root,
        )
    if role:
        try:
            from synlynk.charter_injection import render_charter_section

            charter_section = render_charter_section(repo_path=repo_root, role=role)
            charter_header = f"## Role Charter ({role},"
            if charter_section and charter_header not in context_text:
                context_text = (
                    f"{charter_section}{context_text}" if context_text else charter_section
                )
        except Exception:
            # Keep legacy workspaces dispatchable before agent-store adoption.
            pass
        try:
            from synlynk.bearings import inject_bearings_block
            if context_text:
                context_text = inject_bearings_block(context_text)
        except Exception:
            pass
    if not full_context and context_text:
        tokens_est = len(context_text) // 4
        if tokens_est > 3000:
            _warn_context_budget_exceeded(tokens_est, 3000, repo_root)
    story_ref = f"\n\n## Story / Task Reference\nStory ID: {story_id}" if story_id else ""
    gh_write_instruction = ""
    if requires_gh_write:
        gh_write_instruction = (
            "## GitHub Write Instructions (MANDATORY)\n"
            "This task requires a real GitHub write. You MUST use the `gh` CLI "
            "directly through the shell for every write: `gh pr review`, `gh pr "
            "comment`, `gh pr merge`, `gh issue comment`, or `gh issue close`. "
            "Do not use MCP GitHub tools for these writes. NEVER call the MCP "
            "GitHub write tool `close_issue` or any similar `github_*` write "
            "tool. MCP writes are structurally unreliable "
            "in dispatched sessions and have caused confirmed silent cancellations. "
            "After running `gh`, verify its exit status and report the result.\n\n"
        )
        task_lower = (task or "").lower()
        is_pr_review_or_merge = (
            ("review" in task_lower or "merge" in task_lower)
            and ("pr" in task_lower or "pull request" in task_lower)
        )
        if is_pr_review_or_merge:
            gh_write_instruction += (
                "For a PR review, approve only when required gates pass. When CI or the QA gate "
                "blocks approval, publish findings with a formal `gh pr review --comment`. "
                "Receipts are the first lines of the task; continue execution until the review "
                "command has run and its exit status is recorded.\n\n"
            )
            gh_write_instruction += _PR_REVIEW_RETRY_GUARD
    if agent == "codex":
        sentences = [s.strip() for s in re.split(r"[.!?]", task) if s.strip()]
        criteria = "\n".join(f"- {s}" for s in sentences) if sentences else f"- {task}"
        return (
            f"{headers}"
            f"{gh_write_instruction}"
            f"## Task Criteria\n{criteria}\n"
            f"{file_section}\n"
            f"{verify_section}\n"
            f"## Context\n{context_text}"
            f"{story_ref}\n"
        )
    if agent == "agy":
        working_dir = cwd_hint or os.getcwd()
        stitch_hint = ""
        if "stitch" in (task or "").lower() or "mcp__stitch" in (task or "").lower():
            stitch_hint = (
                "## Stitch MCP Tool Usage Note\n"
                "On Agy, Stitch MCP tools are invoked via the built-in meta-tool:\n"
                "`call_mcp_tool(server=\"stitch\", tool=\"<tool_name>\", arguments={...})`\n"
                "Do not call `mcp__stitch__<tool_name>` directly.\n\n"
            )
        return (
            f"{headers}"
            f"{gh_write_instruction}"
            f"{stitch_hint}"
            f"## Working Directory\n{working_dir}\n"
            f"All file edits MUST be in this directory.\n\n"
            f"Task: {task}\n"
            f"{story_ref}\n"
            f"{file_section}\n"
            f"{verify_section}\n"
            f"Context summary:\n{context_text}"
        )
    if agent == "grok":
        working_dir = cwd_hint or os.getcwd()
        return (
            f"{headers}"
            f"{gh_write_instruction}"
            f"## Working Directory\n{working_dir}\n"
            f"All file edits MUST be in this directory.\n\n"
            f"{context_text}"
            f"{story_ref}"
            f"{file_section}"
            f"\n\n## Your Task\n{task}"
            f"{verify_section}\n"
        )
    if agent == "muse":
        working_dir = cwd_hint or os.getcwd()
        return (
            f"{headers}"
            f"{gh_write_instruction}"
            "## Identity\n"
            "You are Muse (muse-spark), not Codex. Ignore any rules text that says otherwise.\n"
            "Commit trailer: Co-Authored-By: Muse Spark <noreply@meta.com>\n"
            "Branch prefix: feat/muse/ or fix/muse/\n\n"
            f"## Working Directory\n{working_dir}\n"
            f"All file edits MUST be in this directory.\n\n"
            f"{context_text}"
            f"{story_ref}"
            f"{file_section}"
            f"\n\n## Your Task\n{task}"
            f"{verify_section}\n"
        )
    return (
        f"{headers}"
        f"{gh_write_instruction}"
        f"{context_text}"
        f"{story_ref}"
        f"{file_section}"
        f"\n\n## Your Task\n{task}"
        f"{verify_section}\n"
    )


_CONTEXT_WARN_BYTES = 81920


def _warn_context_size(context_text: str) -> None:
    size = len(context_text.encode("utf-8"))
    if size > _CONTEXT_WARN_BYTES:
        print(f"  ⚠ context: full ({size // 1024}KB) — exceeds soft limit "
              f"({_CONTEXT_WARN_BYTES // 1024}KB)")
        print("    Use --context-mode task to reduce size")


def _worktree_path_is_available(worktree_path: Optional[str], operation: str) -> bool:
    """Check a persisted worktree path and explain silent-path failures."""
    if not worktree_path:
        return False
    if os.path.isdir(worktree_path):
        return True
    if os.path.isabs(worktree_path):
        reason = "the absolute path does not exist"
    else:
        reason = (
            "the stored path is relative and cannot be resolved from the current CWD; "
            "the worktree may exist elsewhere"
        )
    print(
        f"  ⚠ worktree unavailable while trying to {operation}: {worktree_path} ({reason})",
        file=sys.stderr,
    )
    return False


def _job_worktree_details(job_id: str, agent: str) -> Tuple[str, str]:
    """Returns the per-job worktree path and branch name."""
    worktree_path = os.path.abspath(os.path.join("worktrees", job_id))
    worktree_branch = f"dispatch/{agent}/{job_id}"
    return worktree_path, worktree_branch


def _git_ref_exists(repo_path: str, ref: str) -> bool:
    try:
        result = subprocess.run(
            ["git", "-C", repo_path, "rev-parse", "--verify", f"{ref}^{{commit}}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except Exception:
        return False
    return result.returncode == 0 and bool((result.stdout or "").strip())


def _fetch_origin_branch(repo_path: str, branch: str) -> bool:
    """Best-effort `git fetch origin <branch>`. Returns True if fetch exit 0."""
    try:
        result = subprocess.run(
            ["git", "fetch", "origin", branch],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=repo_path,
        )
    except Exception:
        return False
    return result.returncode == 0


def _resolve_explicit_base_ref(repo_path: Optional[str], explicit_base: str) -> str:
    """Resolve ``--base`` to a fresh tip (#832).

    Bare branch names (e.g. ``main``) previously returned as-is and were
    ``rev-parse``'d against the **local** ref, which can lag ``origin/main``.
    Prefer ``origin/<branch>`` after a fetch when available.
    """
    base = (explicit_base or "").strip()
    if not base:
        return "HEAD"
    # Full commit SHA — use as-is.
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", base):
        return base

    path = repo_path if repo_path and os.path.isdir(repo_path) else os.getcwd()

    # Already a remote-tracking ref: freshen then use.
    if base.startswith("origin/"):
        branch = base[len("origin/") :]
        if branch:
            _fetch_origin_branch(path, branch)
        return base

    # Other remote forms (upstream/foo) — leave alone after optional fetch of suffix.
    if "/" in base and not base.startswith("."):
        return base

    # Bare branch name: fetch origin/<name> and prefer it.
    fetched = _fetch_origin_branch(path, base)
    remote_ref = f"origin/{base}"
    if _git_ref_exists(path, remote_ref):
        if _git_ref_exists(path, base):
            try:
                local_sha = subprocess.run(
                    ["git", "-C", path, "rev-parse", base],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                remote_sha = subprocess.run(
                    ["git", "-C", path, "rev-parse", remote_ref],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                l = (local_sha.stdout or "").strip()
                r = (remote_sha.stdout or "").strip()
                if l and r and l != r:
                    print(
                        f"  ⚠ worktree base: local '{base}' ({l[:8]}) differs from "
                        f"{remote_ref} ({r[:8]}) — using remote tip (#832)"
                    )
            except Exception:
                pass
        if not fetched:
            print(
                f"  ⚠ worktree base: fetch origin {base} failed; using existing {remote_ref}"
            )
        return remote_ref

    if _git_ref_exists(path, base):
        print(
            f"  ⚠ worktree base: origin/{base} unavailable — using local '{base}' "
            f"(may be stale if remotes exist)"
        )
        return base

    # Unknown ref — return as given so rev-parse / worktree add fails loudly.
    return base


# Auto mode stacks only on short-lived task branches. A long-lived workspace
# branch (for example docs/claude/...) is not a task base: inheriting it makes
# the job diff and the opened PR contain that branch's unrelated history (#2229).
# "epic/" is included so lane dispatches checked out on an epic integration
# branch stack on it instead of silently falling back to mainline (GA T9).
_AUTO_STACK_BRANCH_PREFIXES = ("feat/", "fix/", "chore/", "dispatch/", "release/", "epic/")


def _is_auto_stackable_task_branch(branch: str) -> bool:
    return bool(branch) and branch.startswith(_AUTO_STACK_BRANCH_PREFIXES)


def _resolve_dispatch_worktree_base_ref(
    repo_path: Optional[str],
    stacking_mode: str = "auto",
    explicit_base: Optional[str] = None,
) -> str:
    """Resolve the base ref a new dispatch worktree should be anchored to.

    stacking_mode: "auto" (stack on a current task branch such as feat/ or
    fix/, otherwise the fresh mainline — never a long-lived workspace branch),
    "always" (stack on current branch, error on mainline/detached HEAD),
    "never" (always mainline — legacy behavior)

    ``explicit_base`` (``--base``) is freshened via :func:`_resolve_explicit_base_ref`
    so ``--base main`` tracks ``origin/main`` after fetch (#832).
    """
    if explicit_base:
        return _resolve_explicit_base_ref(repo_path, explicit_base)

    if not repo_path or not os.path.isdir(repo_path):
        return "HEAD"

    if stacking_mode != "never":
        try:
            branch_result = subprocess.run(
                ["git", "-C", repo_path, "branch", "--show-current"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except Exception:
            branch_result = None
        current_branch = (
            (branch_result.stdout or "").strip()
            if branch_result and branch_result.returncode == 0
            else ""
        )
        if current_branch and current_branch not in ("main", "master"):
            if stacking_mode == "always" or _is_auto_stackable_task_branch(current_branch):
                return current_branch
            print(
                f"  ⚠ worktree base: '{current_branch}' is not a task branch "
                f"— using fresh mainline instead of this long-lived checkout (#2229)"
            )
        if stacking_mode == "always":
            raise RuntimeError(
                f"dispatch stacking is 'always' but current branch is "
                f"'{current_branch or '(detached HEAD)'}' — refusing to stack on mainline"
            )

    for candidate in ("main", "master"):
        if _fetch_origin_branch(repo_path, candidate) and _git_ref_exists(
            repo_path, f"origin/{candidate}"
        ):
            return f"origin/{candidate}"

    for candidate in ("origin/main", "origin/master", "main", "master"):
        if _git_ref_exists(repo_path, candidate):
            return candidate

    return "HEAD"


def _assert_dispatch_worktree_base_is_fresh(worktree_path: str, base_ref: str) -> None:
    """Fail loudly if a new worktree is not anchored to the intended mainline tip."""
    if not worktree_path or not base_ref or base_ref == "HEAD":
        return

    try:
        ref_result = subprocess.run(
            ["git", "-C", worktree_path, "rev-parse", base_ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        merge_base_result = subprocess.run(
            ["git", "-C", worktree_path, "merge-base", "HEAD", base_ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
    except Exception as exc:
        raise RuntimeError(
            f"Failed to verify worktree base for {worktree_path} against {base_ref}: {exc}"
        ) from exc

    ref_commit = (ref_result.stdout or "").strip()
    merge_base = (merge_base_result.stdout or "").strip()
    if (
        ref_result.returncode != 0
        or merge_base_result.returncode != 0
        or not ref_commit
        or not merge_base
        or ref_commit != merge_base
    ):
        raise RuntimeError(
            f"Worktree {worktree_path} is not anchored to fresh {base_ref} "
            f"(expected {ref_commit or 'unknown'}, merge-base {merge_base or 'unknown'})."
        )

    print(f"  worktree base verified against {base_ref} @ {ref_commit}")


def _preflight_auth_check(harness_name: str, auth_check: dict) -> Optional[dict]:
    """Run a lightweight auth probe and fail when it reports an unauthenticated state."""
    if not auth_check:
        return None

    probe_cmd = auth_check.get("probe")
    if not probe_cmd:
        return None

    probe_exe = probe_cmd[0] if isinstance(probe_cmd, (list, tuple)) and probe_cmd else None
    if not probe_exe or shutil.which(probe_exe) is None:
        return None

    required_paths = [
        os.path.expanduser(path)
        for path in auth_check.get("required_paths", [])
        if path
    ]
    missing_paths = [path for path in required_paths if not os.path.exists(path)]
    if missing_paths:
        return {
            "passed": False,
            "sentinel": "HARNESS_PREFLIGHT_FAIL",
            "reason": (
                f"Harness '{harness_name}' auth preflight failed: missing required auth state "
                f"file(s) {', '.join(missing_paths)}. Re-authenticate before dispatch."
            ),
        }

    try:
        probe_result = subprocess.run(
            probe_cmd,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except FileNotFoundError:
        return {
            "passed": False,
            "sentinel": "HARNESS_PREFLIGHT_FAIL",
            "reason": (
                f"Harness '{harness_name}' auth preflight failed: probe command "
                f"{' '.join(probe_cmd)!r} is unavailable."
            ),
        }
    except subprocess.TimeoutExpired:
        return {
            "passed": False,
            "sentinel": "HARNESS_PREFLIGHT_FAIL",
            "reason": (
                f"Harness '{harness_name}' auth preflight failed: probe command "
                f"{' '.join(probe_cmd)!r} timed out."
            ),
        }

    auth_text = "\n".join(
        part for part in [probe_result.stdout or "", probe_result.stderr or ""] if part
    ).lower()
    markers = [marker.lower() for marker in auth_check.get("unauthenticated_markers", []) if marker]
    if markers and any(marker in auth_text for marker in markers):
        return {
            "passed": False,
            "sentinel": "HARNESS_PREFLIGHT_FAIL",
            "reason": (
                f"Harness '{harness_name}' is not authenticated: "
                f"{(probe_result.stderr or probe_result.stdout or 'auth probe failed').strip()}"
            ),
        }
    return None


def _known_headless_permission_denial(harness_name: str) -> Optional[dict]:
    """Return a known matching permission-denial log id when we have one."""
    get_db = _pkg("_get_db")
    if get_db:
        try:
            conn = get_db()
        except Exception:
            conn = None
        if conn is not None:
            try:
                row = conn.execute(
                    "SELECT job_id, log_path FROM daemon_jobs "
                    "WHERE agent=? AND status='permission_denied' "
                    "ORDER BY completed_at DESC LIMIT 1",
                    (harness_name,),
                ).fetchone()
            except Exception:
                row = None
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
            if row:
                job_id, log_path = row
                if log_path and os.path.exists(log_path):
                    try:
                        with open(log_path) as fh:
                            log_text = fh.read()
                    except OSError:
                        log_text = ""
                    detector = _pkg("_log_has_permission_denied_signature")
                    if detector and detector(log_text):
                        return {
                            "job_id": job_id,
                            "log_path": log_path,
                        }

    load_jobs = _pkg("_load_jobs")
    if not load_jobs:
        return None
    try:
        jobs = load_jobs() or []
    except Exception:
        return None
    for job in reversed(jobs):
        if job.get("agent") != harness_name:
            continue
        log_path = job.get("log_file") or job.get("log_path")
        if not log_path or not os.path.exists(log_path):
            continue
        try:
            with open(log_path) as fh:
                log_text = fh.read()
        except OSError:
            continue
        detector = _pkg("_log_has_permission_denied_signature")
        if detector and detector(log_text):
            return {
                "job_id": job.get("id") or job.get("job_id"),
                "log_path": log_path,
            }
    return None


def _preflight_headless_permission_check(harness_name: str, permissions: list, dispatch_flags: list) -> Optional[dict]:
    """Block known headless permission auto-denials before dispatching."""
    if harness_name != "agy":
        return None

    permissions = permissions or []
    dispatch_flags = dispatch_flags or []
    has_write_or_run = any(not (perm or "").startswith("read:*") for perm in permissions)
    bypass_flag = "--dangerously-skip-permissions" in dispatch_flags
    if has_write_or_run or bypass_flag:
        return None

    known = _known_headless_permission_denial(harness_name)
    if known:
        return {
            "passed": False,
            "sentinel": "HARNESS_PREFLIGHT_FAIL",
            "reason": (
                f"Harness '{harness_name}' would dispatch headless with read-only permissions, "
                f"and prior job {known['job_id']} hit the same auto-denial pattern. "
                "Grant a write/run permission or reroute this work."
            ),
        }

    return {
        "passed": False,
        "sentinel": "HARNESS_PREFLIGHT_FAIL",
        "reason": (
            f"Harness '{harness_name}' would dispatch headless with read-only permissions, "
            "which is a known auto-denial pattern. Grant a write/run permission or reroute this work."
        ),
    }


def _create_job_worktree(
    job_id: str,
    agent: str,
    base: Optional[str] = None,
    scoped_paths: Optional[Sequence[str]] = None,
) -> dict:
    """Create the isolated git worktree for a dispatched job.

    Returns {"path": str, "branch": str, "base_branch": str, "base_sha": str}
    """
    from synlynk.dispatch_circuit_breaker import check_dispatch_worktree_circuit_breaker

    breaker = check_dispatch_worktree_circuit_breaker(os.getcwd())
    if not breaker["allowed"]:
        raise RuntimeError(f"{PREFLIGHT_BLOCKED}: Dispatch circuit breaker tripped: {breaker['reason']}")

    worktree_path, worktree_branch = _job_worktree_details(job_id, agent)
    os.makedirs(os.path.dirname(worktree_path), exist_ok=True)

    load_config_fn = _pkg("load_config")
    config = load_config_fn() if load_config_fn else {}
    stacking_mode = (config.get("dispatch") or {}).get("stacking", "auto")
    worktree_mode = (config.get("worktree") or {}).get("mode", "full")

    base_ref = _resolve_dispatch_worktree_base_ref(
        os.getcwd(), stacking_mode=stacking_mode, explicit_base=base
    )

    base_sha = None
    if base_ref and base_ref != "HEAD":
        sha_result = subprocess.run(
            ["git", "-C", os.getcwd(), "rev-parse", base_ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if sha_result.returncode == 0:
            base_sha = (sha_result.stdout or "").strip()
    # Always log resolved base before worktree create (#832 diagnosability).
    if base_sha:
        print(f"  worktree base resolving against {base_ref} @ {base_sha}")
    else:
        print(f"  worktree base resolving against {base_ref}")

    if worktree_mode == "sparse":
        try:
            from synlynk.worktree_sparse import create_sparse_cone_worktree
            with git_ref_operation_lock(os.getcwd()):
                sparse_ok = create_sparse_cone_worktree(
                    repo_root=os.getcwd(),
                    worktree_path=worktree_path,
                    branch=worktree_branch,
                    base_ref=base_sha or (base_ref if base_ref and base_ref != "HEAD" else "HEAD"),
                    scoped_paths=scoped_paths,
                )
            if sparse_ok:
                _provision_job_github_apps(worktree_path)
                _provision_shared_graph_caches(worktree_path)
                _assert_dispatch_worktree_base_is_fresh(worktree_path, base_ref)
                try:
                    from synlynk.worktree_lease import acquire_worktree_lease
                    acquire_worktree_lease(worktree_path, leased_by=agent, job_id=job_id, pid=os.getpid())
                except Exception as exc:
                    logger.debug("Worktree lease acquisition advisory: %s", exc)
                return {
                    "path": worktree_path,
                    "branch": worktree_branch,
                    "base_branch": base_ref,
                    "base_sha": base_sha,
                }
        except Exception as exc:
            print(f"  warning: sparse worktree creation failed ({exc}); falling back to full worktree")

    _cleanup_stale_worktree_preflight(worktree_path)
    worktree_cmd = ["git", "worktree", "add", worktree_path, "-b", worktree_branch]
    if base_sha:
        worktree_cmd.append(base_sha)
    elif base_ref and base_ref != "HEAD":
        worktree_cmd.append(base_ref)
    with git_ref_operation_lock(os.getcwd()):
        for attempt in range(1, 4):
            result = subprocess.run(
                worktree_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=os.getcwd(),
            )
            if result.returncode == 0:
                break
            stderr = (result.stderr or "").lower()
            contention = any(
                signature in stderr
                for signature in (
                    "eperm",
                    "operation not permitted",
                    "file exists",
                    "cannot lock ref",
                    "already exists",
                )
            ) or ("unable to create" in stderr and "lock" in stderr)
            if not contention or attempt == 3:
                break
            time.sleep(random.uniform(0.01, 0.05))
    if result.returncode != 0:
        details = "\n".join(
            part for part in [result.stdout.strip(), result.stderr.strip()] if part
        )
        raise RuntimeError(
            f"Failed to create worktree for job {job_id} at {worktree_path} "
            f"on branch {worktree_branch} after 3 attempts."
            + (f" {details}" if details else "")
        )
    _provision_job_github_apps(worktree_path)
    _provision_shared_graph_caches(worktree_path)
    _assert_dispatch_worktree_base_is_fresh(worktree_path, base_ref)
    try:
        from synlynk.worktree_lease import acquire_worktree_lease
        acquire_worktree_lease(worktree_path, leased_by=agent, job_id=job_id, pid=os.getpid())
    except Exception as exc:
        logger.debug("Worktree lease acquisition advisory: %s", exc)
    return {
        "path": worktree_path,
        "branch": worktree_branch,
        "base_branch": base_ref,
        "base_sha": base_sha,
    }


def _resolve_main_repo_root(cwd: Optional[str] = None) -> Optional[str]:
    """Return the main repository root via ``--git-common-dir``, or None."""
    target_cwd = cwd or os.getcwd()
    try:
        common = subprocess.run(
            ["git", "-C", target_cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, check=False,
        )
        if common.returncode != 0 or not common.stdout.strip():
            return None
        git_dir = os.path.realpath(common.stdout.strip())
        return os.path.dirname(git_dir)
    except OSError:
        return None


def _provision_shared_graph_caches(worktree_path: str) -> None:
    """Symlink heavy graph cache artifacts from the active or main repo into a job worktree."""
    try:
        from synlynk.worktree_sparse import link_shared_graph_caches

        cwd = os.getcwd()
        link_shared_graph_caches(cwd, worktree_path)
        main_repo = _resolve_main_repo_root(cwd)
        if main_repo and os.path.realpath(main_repo) != os.path.realpath(cwd):
            link_shared_graph_caches(main_repo, worktree_path)
    except (OSError, ValueError):
        logger.debug("Shared graph cache provisioning advisory failure", exc_info=True)


def _provision_job_github_apps(worktree_path: str) -> None:
    """Expose the main checkout's role-token directory inside a job worktree."""
    try:
        main_repo = _resolve_main_repo_root()
        if not main_repo:
            return
        source = os.path.join(main_repo, ".synlynk", "github_apps")
        target = os.path.join(worktree_path, ".synlynk", "github_apps")
        if os.path.lexists(target):
            return
        if not os.path.isdir(source):
            return
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        os.symlink(source, target, target_is_directory=True)
    except (OSError, ValueError):
        logger.debug("GitHub App directory provisioning advisory failure", exc_info=True)


def _probe_results_trustworthy() -> bool:
    """Hard gate for TC1-5 trust.

    #578/#580 are still open, so literal probe pass/fail values are not
    # authoritative yet. Flip this to True only when that fix stack lands.
    """
    return False


def _parse_probe_timestamp(last_probe_at: Optional[str]) -> Optional[float]:
    if not last_probe_at:
        return None
    try:
        return time.mktime(time.strptime(last_probe_at, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


def _normalize_dispatch_requires(requires: Optional[list] = None, requires_gh_write: bool = False) -> list:
    declared = []
    for requirement in list(requires or []):
        if requirement and requirement not in declared:
            declared.append(requirement)
    del requires_gh_write
    return declared


def _capability_block_remediation(agent: str, declared_requires: list) -> str:
    if agent == "agy":
        return "Run `synlynk doctor --fix agy` and review the diff, then rerun dispatch."
    if declared_requires:
        declared = ", ".join(f"`{cap}`" for cap in declared_requires)
        return f"Remove {declared} from `--requires` if the job does not truly need it, or rerun after a fresh probe."
    return f"Run `synlynk probe {agent}` and rerun dispatch."


def _probe_record_names(harness_name: str) -> tuple:
    """Return probe row names, including legacy aliases."""
    if harness_name == "claude":
        return ("claude", "claude-cli")
    return (harness_name,)


def _read_harness_probe_row(db_conn, harness_name: str):
    if db_conn is None:
        return None
    for record_name in _probe_record_names(harness_name):
        try:
            row = db_conn.execute(
                "SELECT compliance_status, active_flags FROM harness_records WHERE harness_name=?",
                (record_name,),
            ).fetchone()
        except Exception:
            return None
        if row:
            return row
    return None


def _inline_probe_harness(harness_name: str, db_conn) -> dict:
    """Run the first-use probe without spawning a second synlynk process."""
    try:
        from synlynk.probe import _probe_agent

        result = _probe_agent(
            harness_name, db_conn, fast_path_ok=False, write_fence=False
        )
        db_conn.commit()
        return result
    except Exception as exc:
        return {"status": "unavailable", "error": str(exc)}


def _reprobe_harness_sync(agent: str, timeout_s: int = 120) -> dict:
    """Re-run probe in-process via the CLI when the cached probe is stale."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "synlynk", "probe", agent],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd=os.getcwd(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "passed": False,
            "timed_out": True,
            "reason": f"Fresh probe for '{agent}' timed out after {timeout_s}s.",
        }
    except Exception as exc:
        return {
            "passed": False,
            "timed_out": False,
            "reason": f"Fresh probe for '{agent}' could not run: {exc}",
        }

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or "probe command failed"
        return {
            "passed": False,
            "timed_out": False,
            "reason": f"Fresh probe for '{agent}' failed: {detail}",
        }

    return {"passed": True, "timed_out": False, "reason": None}


def _dispatch_capability_preflight(
    agent: str,
    task: str,
    *,
    db_conn=None,
    cwd: Optional[str] = None,
    requires: Optional[list] = None,
) -> dict:
    """Preflight the capability gate before dispatch spawns a subprocess."""
    from synlynk.probe import _scan_repo_requirements

    del task
    cwd = cwd or os.getcwd()
    declared_requires = _normalize_dispatch_requires(requires=requires)
    repo_requirements = sorted(_scan_repo_requirements(cwd))

    probe_row = None
    if db_conn is not None:
        try:
            probe_row = db_conn.execute(
                "SELECT compliance_status, last_probe_at FROM harness_records WHERE harness_name=?",
                (agent,),
            ).fetchone()
        except Exception:
            probe_row = None

    probe_status = (probe_row[0] if probe_row else None) or "unknown"
    last_probe_at = probe_row[1] if probe_row else None
    probe_age_seconds = None
    probe_state = "no_coverage"
    trusted = _probe_results_trustworthy()
    if probe_row:
        probe_ts = _parse_probe_timestamp(last_probe_at)
        if probe_ts is not None:
            probe_age_seconds = max(0.0, time.time() - probe_ts)
        if trusted:
            if probe_ts is None:
                probe_state = "no_coverage"
            elif probe_age_seconds is not None and probe_age_seconds > 3600:
                probe_state = "stale"
            elif probe_status not in {"ok", "passed"}:
                probe_state = "failing"
            else:
                probe_state = "covered"
        else:
            probe_state = "no_coverage"

    stale_reprobe = None
    if probe_state == "stale":
        stale_reprobe = _reprobe_harness_sync(agent)
        if not stale_reprobe.get("passed", False):
            return {
                "passed": False,
                "status": "blocked",
                "decision": "block",
                "branch": "stale",
                "reason": stale_reprobe.get("reason") or (
                    f"Cached probe for '{agent}' is stale and a fresh probe failed."
                ),
                "remediation": _capability_block_remediation(agent, declared_requires),
                "probe_trustworthy": trusted,
                "probe_status": probe_status,
                "probe_age_seconds": probe_age_seconds,
                "repo_requirements": repo_requirements,
                "declared_requires": declared_requires,
            }
        probe_state = "covered"

    if probe_state == "failing":
        return {
            "passed": False,
            "status": "blocked",
            "decision": "block",
            "branch": "failing",
            "reason": f"Latest probe for '{agent}' reports compliance_status={probe_status!r}.",
            "remediation": _capability_block_remediation(agent, declared_requires),
            "probe_trustworthy": trusted,
            "probe_status": probe_status,
            "probe_age_seconds": probe_age_seconds,
            "repo_requirements": repo_requirements,
            "declared_requires": declared_requires,
        }

    hard_required = list(declared_requires)
    soft_requirements = [cap for cap in repo_requirements if cap not in hard_required]

    if hard_required and probe_state in {"no_coverage", "stale", "failing"}:
        return {
            "passed": False,
            "status": "blocked",
            "decision": "block",
            "branch": "no-coverage",
            "reason": (
                f"Dispatch for '{agent}' explicitly requires {', '.join(sorted(hard_required))}, "
                "but the current probe state is treated as no-coverage."
            ),
            "remediation": _capability_block_remediation(agent, hard_required),
            "probe_trustworthy": trusted,
            "probe_status": probe_status,
            "probe_age_seconds": probe_age_seconds,
            "repo_requirements": repo_requirements,
            "declared_requires": hard_required,
        }

    if probe_state == "no_coverage" and (soft_requirements or not hard_required):
        reason_bits = []
        if soft_requirements:
            reason_bits.append(
                "repo artifacts present for " + ", ".join(sorted(soft_requirements))
            )
        if not hard_required:
            reason_bits.append("no explicit `--requires` declaration")
        reason = "; ".join(reason_bits) or "no authoritative probe coverage"
        return {
            "passed": True,
            "status": "degraded",
            "decision": "degrade",
            "branch": "no-coverage",
            "reason": reason,
            "remediation": None,
            "probe_trustworthy": trusted,
            "probe_status": probe_status,
            "probe_age_seconds": probe_age_seconds,
            "repo_requirements": repo_requirements,
            "declared_requires": hard_required,
        }

    if soft_requirements:
        return {
            "passed": True,
            "status": "degraded",
            "decision": "degrade",
            "branch": "repo-present",
            "reason": "repo artifacts present: " + ", ".join(sorted(soft_requirements)),
            "remediation": None,
            "probe_trustworthy": trusted,
            "probe_status": probe_status,
            "probe_age_seconds": probe_age_seconds,
            "repo_requirements": repo_requirements,
            "declared_requires": hard_required,
        }

    return {
        "passed": True,
        "status": "ok",
        "decision": "allow",
        "branch": probe_state,
        "reason": None,
        "remediation": None,
        "probe_trustworthy": trusted,
        "probe_status": probe_status,
        "probe_age_seconds": probe_age_seconds,
        "repo_requirements": repo_requirements,
        "declared_requires": hard_required,
        "stale_probe": stale_reprobe,
    }


def _cleanup_rejected_dispatch_worktree(info: dict, job_id: str, agent: str) -> None:
    """Remove only the clean worktree allocated for this rejected job."""
    path, branch = _job_worktree_details(job_id, agent)
    if (os.path.abspath(info.get("path", "")) != os.path.abspath(path)
            or info.get("branch") != branch):
        return
    ignored = subprocess.run(
        ["git", "-C", path, "ls-files", "--others", "--ignored", "--exclude-standard", "-z"],
        capture_output=True,
    )
    if ignored.returncode:
        print(f"  warning: rejected dispatch worktree retained at {path}: ignored files may contain user work", file=sys.stderr)
        return
    # The job's own raw log/exit sidecar live under the gitignored .synlynk/
    # dir; copy them out (gh:#6168) and don't let their mere presence block
    # cleanup the way other ignored (possibly real user) content should.
    own_log_names = {f"{job_id}.log", f"{job_id}.log.exit"}
    extraneous_ignored = [
        entry for entry in ignored.stdout.split(b"\0") if entry
        and os.path.basename(entry.decode("utf-8", "replace")) not in own_log_names
    ]
    if extraneous_ignored:
        print(f"  warning: rejected dispatch worktree retained at {path}: ignored files may contain user work", file=sys.stderr)
        return
    try:
        from synlynk.jobs import _preserve_job_log_before_worktree_removal
        _preserve_job_log_before_worktree_removal(path, job_id)
    except Exception:
        pass
    result = subprocess.run(["git", "worktree", "remove", path], capture_output=True, text=True)
    if result.returncode:
        print(f"  warning: rejected dispatch worktree retained at {path}: {result.stderr.strip()}", file=sys.stderr)
        return
    deleted = subprocess.run(["git", "branch", "-d", branch], capture_output=True, text=True)
    if deleted.returncode:
        print(f"  warning: rejected dispatch branch retained: {branch}", file=sys.stderr)
    try:
        from synlynk.worktree_lease import release_worktree_lease
        release_worktree_lease(path, leased_by=agent)
    except Exception as exc:
        print(f"  warning: could not release rejected worktree lease: {exc}", file=sys.stderr)


def _dispatch_capacity_check(harness_name: str, prompt: str, task: str, db_conn,
                             task_type: Optional[str] = None) -> dict:
    """Check the assembled prompt and the expected repository-read allowance."""
    from synlynk.status import (
        TIER1_CAPACITY, _classify_task_type, _estimate_target_diff_size,
        estimate_dispatch_tokens,
    )

    task_type = task_type or _infer_task_type(task) or _classify_task_type(task)
    diff_size = _estimate_target_diff_size(task) if task_type == "review" else 0
    est = estimate_dispatch_tokens(prompt, "", harness_name, task_type=task_type,
                                   target_diff_size=diff_size)
    try:
        row = db_conn.execute(
            "SELECT read_budget_tokens, write_budget_tokens, tool_budget_count "
            "FROM harness_status WHERE harness_name=?", (harness_name,),
        ).fetchone()
    except (sqlite3.Error, AttributeError):
        row = None
    if row and any(value is not None for value in row):
        read_budget, write_budget, tool_budget = row
    else:
        tier = TIER1_CAPACITY.get(harness_name, {})
        read_budget = tier.get("read_budget_tokens", 999_999)
        write_budget = tier.get("write_budget_tokens", 32_000)
        tool_budget = tier.get("tool_budget_count", 200)
    if est["input"] >= (read_budget or 0):
        prompt_tokens = int(len((prompt or "").split()) * 1.3)
        return {"passed": False, "sentinel": "CAPACITY_EXCEEDED_INPUT", "reason": (
            f"task needs ~{est['input']:,} input tokens (prompt ~{prompt_tokens:,}; "
            f"read allowance {est['read_allowance']:,}, plus overhead); "
            f"{harness_name} budget is {(read_budget or 0):,}."
        )}
    if est["output"] >= (write_budget or 0):
        return {"passed": False, "sentinel": "CAPACITY_EXCEEDED_OUTPUT", "reason": (
            f"task needs ~{est['output']:,} output tokens; "
            f"{harness_name} write budget is {(write_budget or 0):,}."
        )}
    if tool_budget and est["tools"] > tool_budget * 0.7:
        write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
        try:
            write_alert("WARNING", "TOOL_PRESSURE",
                        f"{harness_name} tool budget ~{tool_budget}; estimated usage {est['tools']}")
        except Exception:
            pass
    return {"passed": True, "sentinel": None, "reason": None}


def _call_preflight_compat(preflight_fn, agent: str, preflight_kwargs: dict) -> dict:
    """Invoke preflight with the keyword arguments its signature accepts."""
    import inspect

    try:
        params = inspect.signature(preflight_fn).parameters
    except (TypeError, ValueError):
        return preflight_fn(**preflight_kwargs)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return preflight_fn(**preflight_kwargs)
    candidate_kwargs = dict(preflight_kwargs)
    if "agent_name" in params and "harness_name" not in params:
        candidate_kwargs["agent_name"] = agent
    accepted = {k: v for k, v in candidate_kwargs.items() if k in params}
    return preflight_fn(**accepted)


def _dispatch_wip_preflight(task_type, task, override_wip):
    from synlynk.wip_limit import preflight_block_reason

    if not task_type and task:
        task_type = _infer_task_type(task) or "implement"
    reason = preflight_block_reason(task_type, override_wip)
    if reason:
        return {"passed": False, "sentinel": PREFLIGHT_BLOCKED, "reason": reason}
    return None


def _preflight_dispatch(
    harness_name: str,
    dispatch_flags: list,
    db_conn=None,
    _task_hint: str = "",
    permissions: Optional[list] = None,
    force_agent: bool = False,
    root: Optional[str] = None,
    declared_requires: Optional[list] = None,
    story_id: Optional[str] = None,
    issue: Optional[int] = None,
    pr: Optional[int] = None,
    governs_story_id=_UNSUPPLIED,
    task_type: Optional[str] = None,
    override_wip: Optional[str] = None,
) -> dict:
    import socket as _socket
    from synlynk._constants import CORE_FLEET as _CORE_FLEET, CORE_INSTRUCTION_FILES as _CORE_INSTRUCTION_FILES
    from synlynk.fleet import repo_has_any_core_instruction_file

    check_root = root or os.getcwd()

    if harness_name == "local":
        # Aider can exit zero after doing no work when its configured oMLX
        # backend is unavailable.  Verify the actual local capability before
        # spawning it so the job cannot be recorded as a successful no-op.
        from synlynk.local_agent import (
            _health_check,
            _load_local_config,
            _orbstack_health_check,
        )

        try:
            local_config = _load_local_config()
        except (FileNotFoundError, OSError, KeyError, TypeError, ValueError) as exc:
            return {
                "passed": False,
                "sentinel": "LOCAL_CAPABILITY_UNAVAILABLE",
                "reason": (
                    f"Local harness configuration is unavailable: {exc}. "
                    "Run `synlynk local doctor` and start oMLX before dispatching."
                ),
            }
        endpoint = local_config.get("endpoint")
        if not endpoint:
            return {
                "passed": False,
                "sentinel": "LOCAL_CAPABILITY_UNAVAILABLE",
                "reason": (
                    "Local harness configuration has no oMLX endpoint. "
                    "Run `synlynk local doctor` and fix .agents/local.json."
                ),
            }
        health = _health_check(endpoint, api_key=os.environ.get("OPENAI_API_KEY"))
        if not health.get("reachable"):
            return {
                "passed": False,
                "sentinel": "LOCAL_CAPABILITY_UNAVAILABLE",
                "reason": (
                    f"Local oMLX endpoint {endpoint!r} is unavailable: "
                    f"{health.get('error', 'health check failed')}. "
                    "Run `synlynk local doctor` and start oMLX before retrying."
                ),
            }
        if shutil.which("aider") is None:
            return {
                "passed": False,
                "sentinel": "LOCAL_CAPABILITY_UNAVAILABLE",
                "reason": (
                    "Local harness requires `aider`, but it is not installed on PATH. "
                    "Run `synlynk local doctor` or install aider-chat before retrying."
                ),
            }
        container = local_config.get("container")
        container_runtime = (
            container.get("runtime") if isinstance(container, dict) else None
        )
        requires_orbstack = local_config.get("requires_orbstack")
        if requires_orbstack is None:
            requires_orbstack = local_config.get("container_required")
        if requires_orbstack is None:
            runtime = local_config.get("container_runtime") or container_runtime
            if runtime is not None:
                requires_orbstack = str(runtime).lower() == "orbstack"
            else:
                # The sovereign image reaches host-served oMLX through
                # OrbStack's bridge hostname. Treat that endpoint as an
                # implicit containerized setup for older configs.
                requires_orbstack = "host.docker.internal" in str(endpoint).lower()
        if requires_orbstack:
            orb_health = _orbstack_health_check()
            if not orb_health.get("reachable"):
                return {
                    "passed": False,
                    "sentinel": "LOCAL_ORBSTACK_UNAVAILABLE",
                    "reason": (
                        "Local harness requires OrbStack for its containerized setup, "
                        f"but OrbStack is unavailable: {orb_health.get('error', 'health check failed')}. "
                        "Install OrbStack and run `orbctl start` before retrying."
                    ),
                }

    if harness_name in _CORE_FLEET and repo_has_any_core_instruction_file(check_root):
        expected_file = _CORE_INSTRUCTION_FILES.get(harness_name)
        if expected_file and not os.path.exists(os.path.join(check_root, expected_file)):
            if not force_agent:
                return {
                    "passed": False,
                    "sentinel": "INSTRUCTION_FILE_MISSING",
                    "reason": f"Missing instruction file '{expected_file}' for Core 4 agent '{harness_name}' (LIVE-1 / #343 class error). Run synlynk init or pass --force-harness.",
                }

    if harness_name == "agy" and declared_requires:
        req_set = set(declared_requires)
        if "stitch" in req_set or "mcp" in req_set:
            from synlynk.doctor import _run_tc8
            tc8_res = _run_tc8()
            if not tc8_res["passed"]:
                if not force_agent:
                    return {
                        "passed": False,
                        "sentinel": "MCP_SERVER_MISSING",
                        "reason": f"Agy requires Stitch MCP server ({tc8_res['error']}). Run 'synlynk doctor --fix agy' or configure with 'agy mcp add'.",
                    }

    baseline = HARNESS_CAPABILITY_BASELINES.get(harness_name, {})

    if db_conn:
        try:
            _row = db_conn.execute(
                "SELECT installed_version, last_probe_at FROM harness_records WHERE harness_name=?",
                (harness_name,),
            ).fetchone()
        except Exception:
            _row = None
        if _row:
            _recorded_version, _last_probe_at = _row
            _is_stale = True
            if _last_probe_at:
                try:
                    _probe_ts = time.mktime(time.strptime(_last_probe_at, "%Y-%m-%dT%H:%M:%SZ"))
                    _is_stale = (time.time() - _probe_ts) > 3600
                except ValueError:
                    _is_stale = True
            if _is_stale:
                try:
                    _ver_result = subprocess.run(
                        [harness_name, "--version"], capture_output=True, text=True, timeout=3
                    )
                    _live_version = _ver_result.stdout.strip().split()[-1] if _ver_result.stdout.strip() else "unknown"
                    if _live_version != _recorded_version:
                        write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
                        write_alert(
                            "WARNING",
                            "HARNESS_VERSION_DRIFT",
                            f"Harness '{harness_name}' version changed: {_recorded_version} -> {_live_version}. Run synlynk probe to update.",
                        )
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

    flags_spec = baseline.get("dispatch_flags", {})
    invalid_flags = set(flags_spec.get("invalid_flags", [])) if isinstance(flags_spec, dict) else set()
    for flag in dispatch_flags or []:
        f = flag.split("=", 1)[0]
        if f in invalid_flags:
            return {
                "passed": False,
                "sentinel": "HARNESS_PREFLIGHT_FAIL",
                "reason": f"Flag {f!r} is invalid for agent '{harness_name}' (LIVE-1 class error)",
            }

    if harness_name in HARNESS_CAPABILITY_BASELINES:
        try:
            from synlynk.harness_manifest import _cli_version_hash, discover_and_validate

            manifest_path = os.path.join(".synlynk", "harnesses", f"{harness_name}.json")
            if not os.path.exists(manifest_path):
                discover_and_validate(harness_name)
            else:
                with open(manifest_path) as f:
                    manifest = json.load(f)
                current_hash = _cli_version_hash(baseline.get("cli", harness_name))
                if manifest.get("cli_version_hash") != current_hash and not force_agent:
                    return {
                        "passed": False,
                        "sentinel": "HARNESS_MANIFEST_REVALIDATION_FAILED",
                        "reason": (
                            f"{harness_name}'s CLI version changed since its manifest was "
                            f"written (manifest={manifest.get('cli_version_hash')}, "
                            f"current={current_hash}); re-run `synlynk harness probe "
                            f"--harness {harness_name} --discover` or pass --force-harness."
                        ),
                    }
                if manifest.get("cli_version_hash") != current_hash and force_agent:
                    discover_and_validate(harness_name)
        except ValueError:
            # Billing-config failures from discover_and_validate surface through
            # the same manifest-check sentinel rather than crashing preflight.
            return {
                "passed": False,
                "sentinel": "HARNESS_MANIFEST_REVALIDATION_FAILED",
                "reason": f"{harness_name}'s manifest could not be (re)validated; see HARNESS_BILLING_CONFIG_INVALID.",
            }
        except Exception:
            pass

    if isinstance(flags_spec, dict):
        valid_flags = list(flags_spec.get("valid_flags", []))
        required_flags = list(flags_spec.get("required_flags", []))
    else:
        valid_flags, required_flags = [], []
    if valid_flags or required_flags:
        probe_row = _read_harness_probe_row(db_conn, harness_name)
        if not probe_row:
            if db_conn is not None:
                _inline_probe_harness(harness_name, db_conn)
                probe_row = _read_harness_probe_row(db_conn, harness_name)
            if not probe_row:
                return {
                    "passed": False,
                    "sentinel": "HARNESS_PREFLIGHT_FAIL",
                    "reason": f"no probe data for agent; run synlynk probe {harness_name}",
                }
        compliance_status, _active_flags_json = probe_row
        if compliance_status != "ok":
            return {
                "passed": False,
                "sentinel": "HARNESS_PREFLIGHT_FAIL",
                "reason": (
                    f"TC-2 flag check failed for {harness_name}: probe status is {compliance_status!r}. "
                    f"Run synlynk probe {harness_name} to update."
                ),
            }

    required = baseline.get("network_deps", {}).get("required_endpoints", [])
    for endpoint in required:
        host, _, port_str = endpoint.rpartition(":")
        if not host:
            host = endpoint
        port = int(port_str) if port_str.isdigit() else 443
        try:
            sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
            sock.settimeout(2.0)
            sock.connect((host, port))
            sock.close()
        except (OSError, ConnectionRefusedError, _socket.timeout):
            return {
                "passed": False,
                "sentinel": "HARNESS_PREFLIGHT_FAIL",
                "reason": f"Required endpoint {endpoint!r} unreachable for agent '{harness_name}'",
            }

    auth_check = baseline.get("auth_check", {})
    auth_failure = _preflight_auth_check(harness_name, auth_check)
    if auth_failure:
        return auth_failure

    headless_failure = _preflight_headless_permission_check(harness_name, permissions or [], dispatch_flags or [])
    if headless_failure:
        return headless_failure

    wip_block = _dispatch_wip_preflight(task_type, _task_hint, override_wip)
    if wip_block:
        return wip_block

    _check_story_already_merged_pr_warning(story_id, db_conn)

    # A real dispatch carries a task hint. When the caller supplied no
    # --issue/--pr/--story (and none can be read from the task), warn and
    # continue. #1990's hard-fail is still unbuilt. An explicitly supplied
    # story/issue/PR keeps the existing fail-closed goal check. Harness-only
    # preflight calls without a task hint stay backward compatible.
    caller_story_id = story_id if governs_story_id is _UNSUPPLIED else governs_story_id
    linkage_resolvable = _governs_linkage_resolvable(
        story_id=caller_story_id,
        issue=issue,
        pr=pr,
        task=_task_hint or "",
    )
    from synlynk.policy_gates import gate_mode

    governs_mode = gate_mode("governs_authority", "require_linked_goal_mode")

    # The FTUE launch supplies a synthetic story marker for the first win, which
    # is deliberately not persisted or validated as a governed story.
    if caller_story_id == _FTUE_FIRST_WIN_STORY_ID:
        return {"passed": True, "sentinel": None, "reason": None}

    if _task_hint and not linkage_resolvable:
        if governs_mode == "enforce":
            _reason = (
                "Dispatch rejected: task is not linked to a GOVERNS story, issue, or PR. "
                "Link with --story <id>, --issue <num>, or --pr <num>."
            )
            write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
            write_alert(
                "ERROR",
                "GOVERNS_LINKAGE_MISSING",
                _reason,
                os.path.join(".synlynk", "sentinel.md"),
            )
            return {
                "passed": False,
                "sentinel": "GOVERNS_LINKAGE_MISSING",
                "reason": _reason,
            }
        _emit_missing_governs_linkage_warning()
    elif story_id is not None or _task_hint or harness_name not in HARNESS_CAPABILITY_BASELINES:
        from synlynk.governs_gate import dispatch_governs_linkage
        from synlynk.policy_gates import gate_mode_default_observe

        governs_gate = dispatch_governs_linkage(db_conn, story_id)
        if not governs_gate["passed"]:
            # gh:#5647/§6 — placement blocking is its own opt-in gate,
            # independent of require_linked_goal_mode. A missing story or
            # goal (GOVERNS_LINKAGE_MISSING) still fails closed unconditionally.
            if governs_gate.get("sentinel") == "GOVERNS_PHASE_MISSING":
                placement_mode = gate_mode_default_observe(
                    "governs_authority", "require_roadmap_placement_mode"
                )
                if placement_mode == "enforce":
                    return governs_gate
                print(
                    "  ⚠ [OBSERVE MODE — not blocking] "
                    f"{governs_gate.get('reason')}"
                )
            else:
                return governs_gate

    from synlynk.dispatch_circuit_breaker import check_dispatch_worktree_circuit_breaker

    breaker = check_dispatch_worktree_circuit_breaker(check_root)
    if not breaker["allowed"]:
        return {
            "passed": False,
            "sentinel": "PREFLIGHT_BLOCKED",
            "reason": breaker["reason"],
        }

    return {"passed": True, "sentinel": None, "reason": None}


_probed_dispatch_harness: Optional[str] = None


def _set_probed_dispatch_harness(name: Optional[str]) -> None:
    global _probed_dispatch_harness
    _probed_dispatch_harness = name


def take_probed_dispatch_harness() -> Optional[str]:
    """Return and clear the harness the capability gate actually checked."""
    global _probed_dispatch_harness
    name = _probed_dispatch_harness
    _probed_dispatch_harness = None
    return name


def _capability_reroute_message(initial_agent: str, resolved_agent: str, probed_agent: Optional[str]) -> str:
    """Name why the CLI harness was not the one that ran.

    Cold-start routing can substitute `local` before the gate runs (gh:#2048).
    That line must blame the substituted candidate when the probe rejects it.
    Story routing can also select a different capable harness (gh:#5011).
    That line must not claim the CLI harness failed the capability probe.
    """
    if probed_agent is None:
        return (
            f"  ↪ rerouted '{initial_agent}' -> '{resolved_agent}' "
            f"(routing selected '{resolved_agent}')"
        )
    if probed_agent != initial_agent and probed_agent == resolved_agent:
        return (
            f"  ↪ rerouted '{initial_agent}' -> '{resolved_agent}' "
            f"(routing selected '{resolved_agent}'; the capability probe "
            f"did not reject '{initial_agent}')"
        )
    return (
        f"  ↪ rerouted '{initial_agent}' -> '{resolved_agent}' "
        f"(capability-probed: '{probed_agent}' lacks required capability for task)"
    )


def _story_routing_capabilities(task, task_type, requires, requires_gh_write):
    if not (task or task_type or requires or requires_gh_write):
        return None
    from synlynk.capability_probe import infer_task_required_capabilities

    return infer_task_required_capabilities(
        task or "",
        task_type=task_type,
        requires=requires,
        requires_gh_write=requires_gh_write,
    )


def _call_best_agent(
    best_agent, story_id, required_capabilities, *, read_only: bool = False
):
    """Call the story router, tolerating test doubles with narrower signatures."""
    kwargs = {}
    if required_capabilities:
        kwargs["required_capabilities"] = required_capabilities
    if read_only:
        kwargs["read_only"] = True
    if not kwargs:
        return best_agent(story_id)
    try:
        sig = inspect.signature(best_agent)
        accepts_varkw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
        if not accepts_varkw:
            kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}
    except (TypeError, ValueError):
        pass
    return best_agent(story_id, **kwargs)


def _open_read_only_db():
    """Open state.db read-only, returning ``(conn, should_close)``."""
    from synlynk import _get_db

    try:
        return _get_db(read_only=True), True
    except TypeError:
        return _get_db(), False


def resolve_dispatch_harness(agent: str, agent_id: str = None, story_id: str = None,
                              force_agent: bool = False, requires_gh_write: bool = False,
                              static_baseline: bool = False, task_domain: str = None,
                              criticality: float = 1.0, lambda_: float = 1.0,
                              task: str = None, task_type: str = None,
                              requires: list = None, grants: list = None, revokes: list = None,
                              read_only: bool = False) -> str:
    """Resolve which harness a dispatch will actually run on.

    Side-effect-free (no subprocess spawn, no DB write) so both the live
    dispatch path and the --dry-run preview path can call it and see the
    same answer. Raises ValueError for an unregistered/disabled agent_id,
    same as the live path always has.
    static_baseline=True bypasses learned capability-score routing entirely
    (both real story_id and synthetic role-dispatch story lookups) and
    forces the deterministic _harness_for_org_role static pick.
    """
    if task_type == "shadow-review":
        from synlynk.dispatch_pipeline import validate_shadow_dispatch

        return validate_shadow_dispatch(
            agent, force_agent, has_effects=bool(requires_gh_write or requires or grants),
        )

    resolved_agent_role = None
    if agent_id:
        from synlynk import agent_store
        entry = next(
            (a for a in agent_store.list_agents() if a["agent_id"] == agent_id), None
        )
        if entry is None:
            raise ValueError(
                f"agent_id {agent_id!r} is unregistered — cannot dispatch. "
                f"Run `synlynk agent list` to see registered agents."
            )
        if entry.get("disabled"):
            raise ValueError(
                f"agent {agent_id!r} is disabled — cannot dispatch. "
                f"Use `synlynk agent show {agent_id}` to check status."
            )
        resolved_agent_role = next(
            (a["value"] for a in entry["aliases"] if a["kind"] == "role_slug"), None
        )

    if force_agent and not (task or task_type or requires or requires_gh_write):
        return agent

    baselines_map = _pkg("HARNESS_CAPABILITY_BASELINES", HARNESS_CAPABILITY_BASELINES)
    required_capabilities = _story_routing_capabilities(
        task, task_type, requires, requires_gh_write
    )
    picked = None
    if task_domain and not static_baseline:
        try:
            conn, should_close = _open_read_only_db()
            try:
                has_evidence = conn.execute(
                    "SELECT 1 FROM capability_ledger WHERE task_domain=? LIMIT 1", (task_domain,)
                ).fetchone()
                if has_evidence:
                    from synlynk._constants import CORE_FLEET
                    candidates = [name for name in baselines_map if name in CORE_FLEET]
                    choice = route_expected_value(candidates, task_domain, criticality,
                                                   conn=conn, lambda_=lambda_)
                    picked = choice["harness"] if choice else None
            finally:
                if should_close:
                    conn.close()
        except Exception:
            picked = None
    if story_id and not static_baseline and picked is None:
        best_agent = _pkg("_best_agent_for_story")
        if best_agent:
            best = _call_best_agent(
                best_agent, story_id, required_capabilities, read_only=read_only
            )
            if best and best in baselines_map:
                picked = best
    if picked is None and resolved_agent_role and not static_baseline:
        from synlynk._constants import _role_dispatch_story_id

        synthetic_story_id = _role_dispatch_story_id(resolved_agent_role)
        best_agent = _pkg("_best_agent_for_story")
        if best_agent:
            best = _call_best_agent(
                best_agent, synthetic_story_id, required_capabilities, read_only=read_only
            )
            if best and best in baselines_map:
                picked = best
    if picked is None and resolved_agent_role:
        picked = _harness_for_org_role(resolved_agent_role, baselines_map, requires_gh_write)

    # An explicitly forced harness is binding.  Auto-routing may still
    # calculate a preferred harness for non-forced dispatches, but it must
    # never replace the user's requested harness when force_agent is set.
    excluded_harnesses = set()
    if task_type in {"review", "pr_review"} and task:
        try:
            from synlynk.db import _implementation_job_from_branch
            conn, should_close = _open_read_only_db()
            try:
                for pr_num in _explicit_pr_numbers(task):
                    job_id = _implementation_job_from_branch(conn, pr_num)
                    if job_id:
                        row = conn.execute(
                            "SELECT lower(COALESCE(NULLIF(harness, ''), agent, '')) FROM daemon_jobs WHERE job_id=?",
                            (job_id,),
                        ).fetchone()
                        if row and row[0]:
                            excluded_harnesses.add(row[0].strip().lower())
            finally:
                if should_close:
                    conn.close()
        except Exception:
            pass

    candidate = agent if force_agent else (picked or agent)
    if task or task_type or requires or requires_gh_write or excluded_harnesses:
        from synlynk.capability_probe import resolve_capable_dispatch_harness
        _set_probed_dispatch_harness(candidate)
        return resolve_capable_dispatch_harness(
            candidate_harness=candidate,
            task=task or "",
            requires=requires,
            force_agent=force_agent,
            grants=grants,
            revokes=revokes,
            task_type=task_type,
            requires_gh_write=requires_gh_write,
            excluded_harnesses=excluded_harnesses,
        )
    return candidate


def _record_new_preflight_block(conn, job_id, agent, task, story_id, error):
    """Record direct failures before process launch. The queue owns existing jobs."""
    from synlynk.jobs import _settle_daemon_job_terminal

    if conn is None:
        return
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        with conn:
            _ensure_daemon_job_columns(conn, {"blocked_reason": "TEXT"})
            inserted = conn.execute(
                "INSERT INTO daemon_jobs (job_id, agent, task, story_id, enqueued_at, blocked_reason) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(job_id) DO NOTHING",
                (job_id, agent, task, story_id, now, error),
            )
            if inserted.rowcount:
                _settle_daemon_job_terminal(
                    conn, job_id, "failed", 1, now, only_running=False,
                    process_state="stopped_verified", effect_state="not_required",
                    release_reservation=True,
                )
    except sqlite3.Error as exc:
        logging.getLogger(__name__).warning("Could not record preflight block for %s: %s", job_id, exc)



def _muse_workspace_flags(flags: list, worktree_path: str) -> list:
    """Ensure Muse runs in the job worktree and trusts it exactly once.

    Muse ignores project rules and skills in an untrusted workspace. Trust is
    granted automatically only when the effective --workspace (added here or
    supplied by an override) is this job's own worktree.
    """
    flags = list(flags)
    if "--workspace" not in flags and not any(f.startswith("--workspace=") for f in flags):
        flags += ["--workspace", worktree_path]
    ws = next((flags[i + 1] for i, f in enumerate(flags[:-1]) if f == "--workspace"), None)
    ws = ws or next((f.split("=", 1)[1] for f in flags if f.startswith("--workspace=")), None)
    if ws and os.path.realpath(ws) == os.path.realpath(worktree_path) and "--trust-workspace" not in flags:
        flags.append("--trust-workspace")
    return flags

def dispatch_agent(agent: str, task: str, story_id: str = None,
                   agent_id: str = None,
                   force_agent: bool = False,
                   allow_reroute: bool = False,
                   context_mode: str = None,
                   cycle: str = "work",
                   skip_preflight: bool = False,
                   requires_gh_write: Optional[bool] = None,
                   static_baseline: bool = False,
                   task_type: str = None,
                   task_type_explicit: bool = None,
                   requires: list = None,
                   grants: list = None,
                   revokes: list = None,
                   job_id: str = None,
                   issue: int = None,
                   pr: int = None,
                   base: str = None,
                   scope_paths: list = None,
                   session_id: str = None,
                   gh_write_target_kind: str = "issue",
                   gh_write_expect: str = None,
                   model: str = None,
                   effort: str = None,
                   model_tier: str = None,
                   role: str = None,
                   task_domain: str = None,
                   criticality: float = 1.0,
                   lambda_: float = 1.0,
                   db_conn=None,
                   _startup_failover: bool = True,
                   skip_permissions: bool = False,
                   container_image: str | None = None,
                   routing_fallback: Optional[dict] = None,
                   local_pilot_receipt: Optional[dict] = None,
                   local_pilot_requested: bool = False,
                   override: bool = False,
                   full_context: bool = False,
                   pin_harness: bool = False,
                   review_head: Optional[str] = None,
                   override_wip: Optional[str] = None,
                   admission: Optional[dict] = None,
                   create_story: bool = False,
                   pass_env: tuple[str, ...] = ()) -> dict:
    pass_env = tuple(_resolve_pass_env(pass_env, task=task))
    if pass_env and (container_image is not None or local_pilot_requested or local_pilot_receipt):
        raise ValueError("--pass-env requires a direct host dispatch")
    if task_type == "shadow-review":
        from synlynk.dispatch_pipeline import (
            refuse_unisolated_shadow_worker,
            validate_shadow_dispatch,
        )

        validate_shadow_dispatch(
            agent, force_agent or pin_harness,
            has_effects=bool(requires_gh_write or requires or grants or skip_permissions
                             or gh_write_expect or issue or pr),
        )
        refuse_unisolated_shadow_worker()

    if not task or not task.strip():
        raise ValueError(
            "--task is empty or whitespace-only; refusing to dispatch (see #720)"
        )

    if override_wip is not None and not override_wip.strip():
        raise ValueError("--override-wip requires a non-empty reason")

    resolve_story = _pkg("resolve_or_create_story_id")
    explicit_story = bool(story_id and not story_id.startswith("gh:#"))
    if story_id is not None and (not create_story or not explicit_story):
        from synlynk.story_provisioning import validate_explicit_story_id

        validate_explicit_story_id(story_id, db_conn=db_conn)

    def frontier_fallback(reason: str, receipt: Optional[dict] = None) -> dict:
        """Refuse Local and continue only on the frontier selected for this task."""
        fallback = (receipt or {}).get("frontier_fallback") or _read_local_fallback()
        if fallback == "local":
            raise RuntimeError("Local Pilot fallback cannot resolve to local")
        message = f"Routing to: {fallback} (local pilot: {reason})"
        print(message)
        _log_routing_fallback(message, requested="local", actual=fallback)
        return dispatch_agent(
            fallback, task, story_id=story_id, agent_id=agent_id,
            force_agent=True, context_mode=context_mode, cycle=cycle,
            skip_preflight=skip_preflight, requires_gh_write=requires_gh_write,
            static_baseline=static_baseline, task_type=task_type,
            task_type_explicit=task_type_explicit, requires=requires, grants=grants,
            revokes=revokes, job_id=job_id, issue=issue, base=base,
            scope_paths=scope_paths, session_id=session_id,
            gh_write_target_kind=gh_write_target_kind, gh_write_expect=gh_write_expect,
            model=None, effort=effort, model_tier=model_tier, role=role,
            task_domain=task_domain, criticality=criticality, lambda_=lambda_,
            db_conn=None, _startup_failover=_startup_failover, pr=pr,
            skip_permissions=skip_permissions, container_image=None,
            local_pilot_requested=False, override=override, override_wip=override_wip,
            admission=admission,
            create_story=create_story,
        )
    if local_pilot_receipt:
        if (
            agent != "local"
            or not local_pilot_receipt.get("route_local")
            or not _verify_local_pilot_receipt(local_pilot_receipt)
        ):
            raise RuntimeError("invalid Local Pilot routing receipt; refusing dispatch")
        if requires_gh_write or _task_requires_gh_write(task, task_type=task_type):
            raise RuntimeError("Local Pilot cannot execute GitHub-write work")
        if container_image:
            raise RuntimeError(
                "Local Pilot uses its fixed isolated Compose runner; custom container images are refused"
            )
        from synlynk.local_pilot import (
            REBASELINE_SHARE,
            evaluate_local_pilot,
            evaluate_rebaseline,
            load_pilot_runtime,
        )
        from synlynk.local_pilot_ledger import (
            active_resume_authorization_matches_runtime,
            load_pilot_status,
        )

        receipt_payload = {
            key: value for key, value in local_pilot_receipt.items() if key != "_signature"
        }
        current_dispatch_key = str(story_id or issue or task)
        runtime = load_pilot_runtime(os.getcwd())
        try:
            ledger_conn = db_conn or _pkg("_get_db")()
            rebaseline = evaluate_rebaseline(load_pilot_status(ledger_conn))
            authorization_matches = active_resume_authorization_matches_runtime(
                ledger_conn, share=REBASELINE_SHARE, max_concurrent=1,
                effective_model=receipt_payload.get("effective_model"),
            )
        except Exception:
            return frontier_fallback("rebaseline ledger unavailable", local_pilot_receipt)
        decision = evaluate_local_pilot(
            enabled=runtime["enabled"],
            qualified=runtime["qualified"],
            isolated=runtime["isolated"],
            pilot_class=receipt_payload.get("pilot_class"),
            role=role,
            requires_gh_write=requires_gh_write,
            share=rebaseline.share,
            dispatch_key=current_dispatch_key,
            task=task,
            scope_paths=scope_paths or [],
            rebaseline=True,
        )
        if (
            not decision.route_local
            or not rebaseline.allow_admission
            or not authorization_matches
            or runtime["share"] != REBASELINE_SHARE
            or runtime.get("max_concurrent") != 1
            or rebaseline.share != REBASELINE_SHARE
            or decision.share != receipt_payload.get("share")
            or decision.bucket != receipt_payload.get("bucket")
            or decision.pilot_class != receipt_payload.get("pilot_class")
            or receipt_payload.get("task_sha256")
            != hashlib.sha256(task.encode("utf-8")).hexdigest()
            or receipt_payload.get("role") != role
            or receipt_payload.get("scope_paths") != list(scope_paths or [])
            or receipt_payload.get("requested_model") != model
            or receipt_payload.get("dispatch_key") != current_dispatch_key
            or receipt_payload.get("dispatch_key_sha256")
            != hashlib.sha256(current_dispatch_key.encode("utf-8")).hexdigest()
        ):
            if local_pilot_requested:
                return frontier_fallback("admission receipt no longer matches", local_pilot_receipt)
            raise RuntimeError("Local Pilot admission no longer matches dispatch request")
        if receipt_payload.get("cohort") not in (None, rebaseline.cohort):
            if local_pilot_requested:
                return frontier_fallback("admission cohort no longer matches", local_pilot_receipt)
            raise RuntimeError("Local Pilot admission cohort no longer matches dispatch request")
        receipt_payload["cohort"] = rebaseline.cohort
        # Drop the signing material and raw cohort key before persisting the
        # receipt; task identity remains auditable via its one-way digest.
        local_pilot_receipt = {
            key: value for key, value in receipt_payload.items() if key != "dispatch_key"
        }
    if routing_fallback is None:
        routing_fallback = take_routing_fallback(agent)
    if task_type:
        try:
            authority = check_authority(
                f"task_dispatch:{task_type}",
                role=role or "dev",
                repo_path=os.getcwd(),
                enforce_role_compat=role is not None,
            )
        except ValueError:
            authority = None  # unknown task_type action shape — not a policy-covered task_type, skip gate
        if authority is not None and not authority.allowed:
            raise RuntimeError(
                f"Dispatch refused: task_type {task_type!r} is not an authorized task_type "
                f"for role {role or 'dev'!r} per policy.json (see #423, #569)."
            )
    # Keep the explicit flag as an override, but infer the same safety and
    # identity requirements for obvious GitHub-write task shapes (#659).
    if requires_gh_write is None:
        requires_gh_write = _task_requires_gh_write(task, task_type=task_type)
    requires_gh_write = bool(requires_gh_write)
    # Keep the public dispatch_agent() contract stable while threading the
    # request through the adapter pipeline.  The remaining body deliberately
    # stays in place until each stage can preserve its existing bookkeeping
    # contract exactly.
    from synlynk.harness_adapters.request import DispatchRequest
    from synlynk.harness_adapters.registry import get_adapter
    from synlynk import dispatch_pipeline as pipeline

    request = DispatchRequest(
        agent=agent, task=task, story_id=story_id, agent_id=agent_id,
        force_agent=force_agent, pin_harness=pin_harness, context_mode=context_mode, cycle=cycle,
        skip_preflight=skip_preflight, requires_gh_write=requires_gh_write,
        static_baseline=static_baseline, task_type=task_type,
        requires=requires or [], grants=grants or [], revokes=revokes or [],
        job_id=job_id, issue=issue, base=base, scope_paths=scope_paths or [],
        session_id=session_id, gh_write_target_kind=gh_write_target_kind,
        gh_write_expect=gh_write_expect, model=model, effort=effort,
        model_tier=model_tier, role=role, task_domain=task_domain,
        criticality=criticality, lambda_=lambda_,
    )
    request = pipeline.resolve(request)
    pipeline.authorize(request)
    probed_agent = take_probed_dispatch_harness()
    initial_agent = agent
    agent = request.agent
    if agent != initial_agent and initial_agent == "local" and not allow_reroute and not force_agent:
        raise RuntimeError(
            f"Refusing silent reroute from local to {agent}: pass --allow-reroute "
            f"to opt in, or --force-harness local to pin it."
        )
    if local_pilot_requested and agent == "local" and not local_pilot_receipt:
        raise RuntimeError(
            "Local Pilot dispatch refused: local execution requires a valid admitted "
            "isolated-runner receipt. Retry through auto-routing after checking pilot eligibility."
        )
    if agent != initial_agent and not force_agent:
        print(_capability_reroute_message(initial_agent, agent, probed_agent))
    # Reject unsupported harnesses before model resolution opens state.db.
    try:
        get_adapter(agent)
    except KeyError as exc:
        raise ValueError(
            f"Unknown agent '{agent}': Harness '{agent}' has no registered dispatch adapter. "
            "Register an adapter before dispatching it."
        ) from exc
    resolved_agent_role = None
    if agent_id:
        from synlynk import agent_store
        entry = next(
            (a for a in agent_store.list_agents() if a["agent_id"] == agent_id), None
        )
        if entry:
            resolved_agent_role = next(
                (a["value"] for a in entry["aliases"] if a["kind"] == "role_slug"), None
            )
    resolved_agent_role = role or resolved_agent_role
    # W5: when a product registry exists, role/type dispatch must resolve the
    # product-owned type rather than silently treating an arbitrary string as
    # an identity. Legacy repos without a registry retain role-only dispatch.
    if resolved_agent_role:
        from synlynk.product_store import configured_identity_slug, types_yaml_path
        from synlynk.types_registry import resolve_type

        product_slug = configured_identity_slug(".")
        if product_slug and types_yaml_path(product_slug).exists():
            resolve_type(product_slug, resolved_agent_role)
    from synlynk.wave6 import connector_dispatch_allowed
    if not connector_dispatch_allowed(resolved_agent_role, grants=grants):
        raise RuntimeError(
            f"Dispatch refused for connector role {resolved_agent_role!r}: explicit connector grant required"
        )
    if requires_gh_write and not resolved_agent_role:
        resolved_agent_role = _role_for_story(story_id)
    if requires_gh_write and not resolved_agent_role:
        raise RuntimeError(
            "Dispatch refused: --requires-gh-write requires a resolvable role identity, "
            "but none was provided. Pass --role <role>, or dispatch via --as-agent "
            "<registered-agent-id> or --story <id> with a role-tagged story. Refusing to "
            "silently default to the 'dev' identity for a GitHub-write dispatch "
            "(see #423, #569)."
        )
    if session_id is None:
        from synlynk.session import _read_active_session
        session_id = _read_active_session()
    baselines_map = _pkg("HARNESS_CAPABILITY_BASELINES", HARNESS_CAPABILITY_BASELINES)
    dispatch_time = None
    if not story_id:
        dispatch_time = time.time()
    if requires_gh_write:
        current_baseline = baselines_map.get(agent, {})
        if not current_baseline.get("can_gh_write", False):
            capable_agents = [
                name for name, baseline in baselines_map.items()
                if baseline.get("can_gh_write", False)
            ]
            if not capable_agents:
                raise ValueError(
                    "No agent in HARNESS_CAPABILITY_BASELINES has can_gh_write: True"
                )
            if force_agent:
                print(
                    f"  ⚠ '{agent}' cannot reliably complete GitHub-write actions "
                    f"headless (see #426) — proceeding because --force-agent was set",
                    file=sys.stderr,
                )
            else:
                rerouted_to = capable_agents[0]
                print(
                    f"  ↪ rerouted '{agent}' -> '{rerouted_to}' "
                    f"(--requires-gh-write; '{agent}' cannot do this headless, see #426)"
                )
                agent = rerouted_to

    if requires_gh_write and agent == "agy":
        tc7_result = _run_tc7()
        if not tc7_result["passed"]:
            print(
                "  ✗ TC-7 preflight failed: Agy is missing required gh-write allow-rules: "
                f"{', '.join(tc7_result['missing'])}"
            )
            print(
                "    Configure ~/.gemini/antigravity-cli/settings.json with these allowRules, "
                "or dispatch to a different agent (Codex/Grok)."
            )
            raise SystemExit(1)
    if requires_gh_write:
        # Resolve credentials before opening a DB connection, creating a job
        # worktree, or spawning a child process. The child-env check below is
        # intentionally retained as defense in depth for races/stale caches.
        _require_dispatch_gh_token(resolved_agent_role)
    if agent == "grok" and task_requires_write(
        task, task_type=task_type, permissions=grants, requires_gh_write=requires_gh_write
    ):
        if not check_grok_sandbox_write_capability():
            sentinel_path = os.path.join(".synlynk", "sentinel.md")
            write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
            write_alert(
                "WARNING",
                "GROK_WRITE_SANDBOX_DENIED",
                "Grok sandbox denies write capability for write-required task",
                sentinel_path,
            )
            if not force_agent and _startup_failover:
                secondary = _secondary_harness("grok", baselines_map) or "codex"
                print(
                    f"  ↪ Grok sandbox write denied (#1522); failing over to '{secondary}'"
                )
                agent = secondary
            else:
                raise RuntimeError(
                    "Dispatch refused: Grok sandbox denies write capability for write-required task (see #1522)."
                )

    if agent not in baselines_map:
        raise ValueError(f"Unknown agent: '{agent}'. Known: {list(baselines_map)}")
    if pass_env and (agent == "local" or resolve_container_image(container_image, baselines_map[agent])):
        raise ValueError("--pass-env requires a direct, non-queued host dispatch")

    requested_model_input = model if agent == initial_agent else None
    load_config = _pkg("load_config")
    cfg = load_config() if load_config else {}
    if agent in ("codex", "claude") and not local_pilot_receipt:
        agent, requested_model_input, gateway_resolution = _resolve_dispatch_gateway(
            cfg, agent, requested_model_input,
        )
    else:
        gateway_resolution = None

    # Adapter coverage is the source of truth for dispatchable harnesses.
    # Check after capability-driven reroutes, but before opening the DB or
    # creating any job state/worktree.
    try:
        adapter = get_adapter(agent)
    except KeyError as exc:
        raise ValueError(
            f"Unknown agent '{agent}': Harness '{agent}' has no registered dispatch adapter. "
            "Register an adapter before dispatching it."
        ) from exc

    # The explicit model belongs to the requested harness. The tier can
    # carry across a reroute and resolve against the final harness.
    model_routing = resolve_dispatch_model(
        agent,
        task,
        role=resolved_agent_role,
        task_type=task_type,
        model=requested_model_input,
        model_tier=model_tier,
        repo_root=os.getcwd(),
        scope_paths=scope_paths,
        require_live_inventory=(agent == "local"),
    )
    model = model_routing["resolved_model"]
    if local_pilot_receipt and (
        model != local_pilot_receipt.get("effective_model")
        or model not in local_pilot_receipt.get("qualified_models", [])
    ):
        raise RuntimeError(
            "resolved Local Pilot model differs from the qualified admission receipt"
        )

    import hashlib as _hashlib_early
    if not job_id:
        _job_seed = dispatch_time if dispatch_time is not None else time.time()
        job_id = "job-" + _hashlib_early.md5(f"{agent}{task}{_job_seed}".encode()).hexdigest()[:8]

    if requires_gh_write and agent == "grok" and not skip_permissions:
        skip_permissions = True

    if skip_permissions:
        print(
            "  \033[1;33m⚠ SECURITY WARNING: --dangerously-skip-permissions is enabled. "
            "Dispatched agent has unconstrained execution permissions.\033[0m",
            file=sys.stderr,
        )
        try:
            sentinel_path = os.path.join(".synlynk", "sentinel.md")
            _write_sentinel_alert(
                "WARNING",
                "DANGEROUS_PERMISSIONS_BYPASS",
                f"Job {job_id}: --dangerously-skip-permissions explicitly enabled for agent '{agent}' with role '{resolved_agent_role or 'dev'}'",
                sentinel_path,
            )
        except Exception as e:
            logger.debug("Sentinel alert write failure: %s", e)

    dconn = db_conn
    owns_dconn = False
    try:
        if dconn is None:
            get_db_fn = _pkg("_get_db")
            if get_db_fn:
                dconn = get_db_fn() if callable(get_db_fn) else get_db_fn
                owns_dconn = True
        elif callable(dconn) and not isinstance(dconn, sqlite3.Connection):
            dconn = dconn()
            owns_dconn = True
    except (sqlite3.OperationalError, OSError):
        if story_id or issue:
            return {"passed": False, "status": "blocked", "coordination_reason": "queued",
                    "reason": "Coordination queued: ledger unavailable"}
        raise

    if gateway_resolution is not None:
        from synlynk.models import get_dispatch_catalog_model

        model_routing["gateway_resolution"] = gateway_resolution
        model_routing["gateway_model_metadata"] = get_dispatch_catalog_model(
            dconn, agent, gateway_resolution.profile_name, model,
        )
        if not _CODEX_GATEWAY_LAUNCH_ENABLED:
            if owns_dconn and dconn is not None:
                dconn.close()
            raise RuntimeError("Gateway dispatch unavailable: launch_gate_closed.")

    # Local models have already been validated against the authoritative
    # local policy and authenticated live oMLX inventory above. The global
    # harness_models catalog is discovery metadata, and may be stale or
    # polluted by filesystem shard names when an unauthenticated oMLX probe
    # cannot read /v1/models. It must not override the local resolver.
    if requested_model_input and agent != "local":
        from synlynk.models import valid_harness_model_ids

        valid_model_ids = valid_harness_model_ids(agent, conn=dconn)
        if valid_model_ids and requested_model_input not in valid_model_ids:
            if owns_dconn and dconn is not None:
                try:
                    dconn.close()
                except Exception:
                    pass
            import difflib

            matches = difflib.get_close_matches(
                requested_model_input, valid_model_ids, n=1, cutoff=0.5
            )
            suggestion = f". Did you mean '{matches[0]}'?" if matches else ""
            raise ValueError(
                f"Invalid model '{requested_model_input}' for harness '{agent}'. "
                f"Valid model ids: {', '.join(valid_model_ids)}{suggestion}"
            )

    if agent == "local" and dconn is not None:
        # Direct dispatch is a valid first-use path; do not require the
        # operator to run `local doctor` before the router can see local.
        from synlynk.local_agent_seed import seed_local_capability_envelope
        seed_local_capability_envelope(dconn)
        max_concurrent = _local_max_concurrent()
        if _local_concurrency_exceeded(dconn, max_concurrent=max_concurrent):
            result = _defer_local_concurrency(
                dconn,
                job_id=job_id,
                agent=agent,
                task=task,
                story_id=story_id,
                reason="local_concurrency",
            )
            if owns_dconn:
                try:
                    dconn.close()
                except Exception:
                    pass
            return result

    capacity_reservation_id = None
    review_pr = None
    review_dispatch_head = None
    review_started_at = None
    if dconn is not None and requires_gh_write:
        expectation = gh_write_expect or _gh_write_expectation(task, task_type)
        if expectation == "review_posted":
            target, _, _ = _resolve_gh_write_target(
                task, issue, gh_write_target_kind, True, expect=expectation,
            )
            if target and target.startswith("pr:"):
                from synlynk import flow_control
                from synlynk.review_fallback import dispatch_allowed, dispatch_head, sweep_excluded

                review_pr = int(target.removeprefix("pr:"))
                if sweep_excluded(dconn, review_pr):
                    if owns_dconn:
                        dconn.close()
                    raise RuntimeError(f"PR #{review_pr} is temporarily excluded from review dispatch")
                review_dispatch_head = dispatch_head(review_pr)
                if review_dispatch_head is None:
                    flow_control.record_event("review", "review_check_unavailable", {
                        "pr_number": review_pr, "job_id": job_id, "stage": "dispatch",
                    })
                if review_head and review_dispatch_head != review_head:
                    if owns_dconn:
                        dconn.close()
                    return {
                        "status": "blocked", "reason": "review_head_changed",
                        "review_head_changed": review_dispatch_head is not None,
                    }
                if review_dispatch_head and not dispatch_allowed(dconn, review_pr, review_dispatch_head, agent):
                    if owns_dconn:
                        dconn.close()
                    raise RuntimeError(f"PR #{review_pr} already has a review or has used its review attempts")
    if dconn is not None:
        resolve_story_fn = _pkg("resolve_or_create_story_id")
        _est_tokens = None
        if story_id and resolve_story_fn:
            _row = dconn.execute(
                "SELECT estimated_tokens FROM stories WHERE story_id=?", (story_id,)
            ).fetchone()
            if _row and _row[0]:
                _est_tokens = int(_row[0])
        if _est_tokens is None:
            # Ad-hoc call with no story estimate: rough heuristic, ~4 chars/token.
            _est_tokens = max(1000, len(task) // 4)

        # Weight the raw token estimate by this (harness, model)'s historical
        # burn rate so a heavier model correctly predicts eating more of the
        # pooled 5h/weekly window than the same token count on a lighter one.
        cached_multiplier_fn = _pkg("cached_burn_rate_multiplier")
        _weighted_est_tokens = _est_tokens
        if cached_multiplier_fn:
            _weighted_est_tokens = int(round(
                _est_tokens * cached_multiplier_fn(agent, model, dconn)
            ))

        from synlynk.quota import provider_pool_preflight

        began_quota_txn = _begin_immediate(dconn)
        try:
            qstatus = provider_pool_preflight(
                dconn, agent, model, _weighted_est_tokens
            )
        except Exception:
            if began_quota_txn:
                try:
                    dconn.rollback()
                except sqlite3.Error:
                    pass
            raise

        if qstatus.get("status") == "exhausted":
            if pass_env:
                if owns_dconn:
                    dconn.close()
                raise RuntimeError("--pass-env dispatch cannot be queued when harness quota is exhausted")
            reset_at = None
            rows_fn = _pkg("_read_agent_quota_rows")
            if rows_fn:
                for _r in rows_fn(dconn, agent) or []:
                    if _r.get("reset_at"):
                        reset_at = _r["reset_at"]
                        break
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
            blocked_reason = (
                "credit_pool_exhausted"
                if qstatus.get("reason") == "credit_pool_exhausted"
                else "quota_exhausted"
            )
            if review_dispatch_head:
                from datetime import datetime, timezone
                from synlynk.review_fallback import enforce_fallback, record_attempt

                record_attempt(
                    dconn, review_pr, review_dispatch_head, job_id, agent,
                    started_at=datetime.now(timezone.utc).isoformat(), status="quota",
                    reason=blocked_reason,
                )
                if review_head or flow_control.mode("review") == "enforce":
                    dconn.commit()
                    try:
                        if not review_head:
                            enforce_fallback(dconn, review_pr)
                    finally:
                        if owns_dconn:
                            dconn.close()
                    return {"review_quota": True, "status": "blocked", "reason": blocked_reason}
            existing_job = dconn.execute(
                "SELECT 1 FROM daemon_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if existing_job:
                dconn.execute(
                    "UPDATE daemon_jobs SET status='queued', "
                    "blocked_reason=? WHERE job_id=?",
                    (blocked_reason, job_id),
                )
            else:
                dconn.execute(
                    "INSERT INTO daemon_jobs (job_id, agent, task, story_id, status, "
                    "priority, depends_on, enqueued_at, blocked_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (job_id, agent, task, story_id, "queued", 5, "[]", now_iso,
                     blocked_reason),
                )
            dconn.commit()
            if owns_dconn and dconn is not None:
                try:
                    dconn.close()
                except Exception:
                    pass
            return {
                "deferred": True,
                "reason": qstatus.get("reason", "quota_exhausted"),
                "retry_after": reset_at,
                "job_id": job_id,
            }

        open_reservation_fn = _pkg("_open_reservation")
        has_reservations_table = dconn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harness_reservations'"
        ).fetchone()
        if open_reservation_fn and has_reservations_table:
            _scope = "plan" if os.environ.get("SYNLYNK_SCHEDULE_RUN_ID") else "session"
            existing_reservation = dconn.execute(
                "SELECT 1 FROM harness_reservations "
                "WHERE status='open' AND job_id=?",
                (job_id,),
            ).fetchone()
            if not existing_reservation:
                try:
                    capacity_reservation_id = open_reservation_fn(
                        dconn,
                        agent,
                        _weighted_est_tokens,
                        scope=_scope,
                        scope_id=os.environ.get("SYNLYNK_SCHEDULE_RUN_ID"),
                        job_id=job_id,
                        track=qstatus.get("track"),
                    )
                except TypeError:
                    capacity_reservation_id = open_reservation_fn(
                        dconn,
                        agent,
                        _weighted_est_tokens,
                        scope=_scope,
                        scope_id=os.environ.get("SYNLYNK_SCHEDULE_RUN_ID"),
                        job_id=job_id,
                    )
        if began_quota_txn and dconn.in_transaction:
            dconn.commit()

    # Captured before ad-hoc story synthesis. story-adhoc-* is not GOVERNS linkage.
    caller_story_id = story_id
    # Issue aliases must resolve to existing linked stories; provisioning one as
    # a story ID would create a second identity for the same issue.
    if resolve_story:
        if explicit_story and create_story:
            story_id = resolve_story(
                task, issue=issue, timestamp=dispatch_time, story_id=story_id,
                create_story=True,
            )
        elif not story_id:
            story_id = resolve_story(task, issue=issue, timestamp=dispatch_time)

    baselines = baselines_map[agent]
    cli = baselines["cli"]
    dispatch_flags = (
        _dispatch_flags_for_agent(agent, skip_permissions=True)
        if skip_permissions
        else _dispatch_flags_for_agent(agent)
    )
    flags = baselines["non_interactive_flags"] + dispatch_flags
    overrides = _load_harness_overrides(agent)
    for key, value in overrides.get("dispatch_flags", {}).items():
        flags = flags + [f"--{key}"] if value in (None, "") else flags + [f"--{key}", str(value)]
    if model and agent != "local":
        flags += ["--model", model]
    if effort:
        flags += ["--effort", effort]
    role_list = (cfg.get("roles", {}) or {}).get(agent, [])
    import inspect as _inspect
    if task_type == "review":
        role_list = ["review"]
    effective_grants = list(grants or [])
    if requires_gh_write:
        if "run:shell" not in effective_grants:
            effective_grants.append("run:shell")
        if agent == "codex" and _CODEX_NETWORK_PERMISSION not in effective_grants:
            effective_grants.append(_CODEX_NETWORK_PERMISSION)
    permissions = _resolve_dispatch_permissions(
        agent,
        role_list=role_list,
        grants=effective_grants,
        revokes=revokes,
        read_only=task_type == "review",
    )
    if agent == "local":
        # LocalAdapter is the production owner of local command construction.
        # Rebuild the prefix after permissions are known so it can refuse a
        # request Aider cannot enforce, rather than relying on registry-only
        # conformance coverage.
        local_request = DispatchRequest(
            agent=agent,
            task=task,
            story_id=story_id,
            job_id=job_id,
            # Pass the single resolved ID through the adapter. The original
            # request remains separate in job metadata; this value is already
            # verified against policy and live oMLX inventory.
            model=model_routing["resolved_model"],
            effort=effort,
            model_tier=model_tier,
            task_type=task_type,
            permissions=permissions,
            read_only=task_type == "review",
            skip_permissions=skip_permissions,
        )
        dispatch_flags = adapter.build_cmd(local_request)
        flags = baselines["non_interactive_flags"] + dispatch_flags
        for key, value in overrides.get("dispatch_flags", {}).items():
            flags = flags + [f"--{key}"] if value in (None, "") else flags + [f"--{key}", str(value)]
        if effort:
            flags += ["--effort", effort]
    if task_type == "review":
        # Keep compatibility with test/integration adapters that implement the
        # historical two-argument translator while using the hardened native
        # translator when available.
        permission_params = _inspect.signature(_permissions_to_flags).parameters
        if "read_only" in permission_params or "skip_permissions" in permission_params:
            permission_kwargs = {}
            if "read_only" in permission_params:
                permission_kwargs["read_only"] = True
            if "skip_permissions" in permission_params:
                permission_kwargs["skip_permissions"] = skip_permissions
            permission_flags = _permissions_to_flags(agent, permissions, **permission_kwargs)
        else:
            permission_flags = _permissions_to_flags(agent, permissions)
    else:
        permission_params = _inspect.signature(_permissions_to_flags).parameters
        if "skip_permissions" in permission_params:
            permission_flags = _permissions_to_flags(
                agent, permissions, skip_permissions=skip_permissions
            )
        else:
            permission_flags = _permissions_to_flags(agent, permissions)
    if agent == "codex":
        flags = _merge_codex_permission_flags(flags, permission_flags)
    else:
        flags = flags + permission_flags
    if agent == "agy" and permissions:
        perm_lines = "\n".join(f"- {p}" for p in permissions)
        task = f"## Permissions\n{perm_lines}\n\n{task}"
    if agent == "grok" and not any(
        flag == "--sandbox" or flag.startswith("--sandbox=") for flag in flags
    ):
        flags = flags + ["--sandbox", DISPATCH_GROK_SANDBOX_PROFILE]
    declared_requires = _normalize_dispatch_requires(requires=requires, requires_gh_write=requires_gh_write)

    def _abandon_leaked_admission() -> None:
        """Release a caller-supplied admission on any exit before the
        verification block (coordination_token assignment) runs — otherwise
        the story stays owned for the full lease with nothing to release it.
        """
        if admission is not None:
            from synlynk import coordinator as _coordinator

            try:
                _coordinator.abandon_dispatch(dconn, admission.get("token"))
            except Exception:
                logging.getLogger("synlynk").warning(
                    "Could not abandon supplied admission for dispatch %s", job_id,
                )

    if not skip_preflight:
        # Core 4: missing instruction file is a hard preflight fail unless --force-agent
        try:
            from synlynk.fleet import check_core_instruction_files, preflight_blocks_dispatch
            from synlynk._constants import CORE_FLEET as _CORE_FLEET

            if agent in _CORE_FLEET:
                _cwd = os.getcwd()
                _missing = check_core_instruction_files(_cwd, agents=[agent])
                if preflight_blocks_dispatch(
                    agent,
                    missing_instructions=_missing,
                    force_agent=force_agent,
                    root=_cwd,
                ):
                    raise RuntimeError(
                        f"Dispatch blocked — missing instruction file for Core 4 agent "
                        f"'{agent}' (run from repo root or pass --force-agent)"
                    )
                if _missing and force_agent:
                    print(
                        f"  ⚠ missing instruction for '{agent}' — proceeding because "
                        f"--force-agent was set"
                    )
        except RuntimeError:
            raise
        except Exception:
            pass
        capability_gate_fn = _pkg("_dispatch_capability_preflight", _dispatch_capability_preflight)
        capability_gate = capability_gate_fn(
            agent,
            task,
            db_conn=dconn,
            cwd=os.getcwd(),
            requires=declared_requires,
        )
        if not capability_gate.get("passed", False):
            _abandon_leaked_admission()
            return capability_gate
        if capability_gate.get("status") == "degraded":
            print(f"  ⚠ capability gate degraded: {capability_gate.get('reason')}")
    if not skip_preflight:
        preflight_fn = _pkg("_preflight_dispatch", _preflight_dispatch)
        preflight_kwargs = {
            "harness_name": agent,
            "dispatch_flags": flags,
            "db_conn": dconn,
            "_task_hint": task,
            "permissions": permissions,
            "force_agent": force_agent,
            "declared_requires": declared_requires,
            "story_id": story_id,
            "issue": issue,
            "pr": pr,
            "governs_story_id": caller_story_id,
            "task_type": task_type,
            "override_wip": override_wip,
        }
        preflight = _call_preflight_compat(preflight_fn, agent, preflight_kwargs)
    else:
        preflight = _dispatch_wip_preflight(task_type, task, override_wip)
    from synlynk import coordinator

    coordination_token = None
    effective_story = story_id
    if ((not preflight or isinstance(preflight, dict) and preflight.get("passed"))
            and effective_story and not effective_story.startswith("story-adhoc-")):
        alias = effective_story
        # Legacy scope declarations can include globs. Keep literal paths and
        # translate the bounded recursive directory form into a ledger prefix.
        paths = [path[:-2] if path.endswith("/**") else path for path in scope_paths or ()]
        reservation_paths = [path for path in paths if not any(ch in path for ch in "*?[")]
        review_repository = None
        if task_type == "review":
            owner, repo = _pkg("detect_remote_owner_repo")()
            if owner and repo:
                review_repository = f"{owner}/{repo}"
        if admission is not None:
            if not coordinator.verify_admission(dconn, admission):
                if capacity_reservation_id is not None:
                    from synlynk.quota import _release_reservation

                    try:
                        _release_reservation(dconn, capacity_reservation_id)
                    except sqlite3.Error:
                        logging.getLogger("synlynk").warning(
                            "Could not release capacity for stale admission %s", job_id,
                        )
                if owns_dconn and dconn is not None:
                    dconn.close()
                return {
                    "passed": False, "status": "blocked", "coordination_reason": "stale_admission",
                    "reason": "Coordination stale_admission: supplied admission is no longer current",
                }
        else:
            admission = coordinator.gate_dispatch(
                dconn, alias=alias, owner_session=f"dispatch:{agent}:{job_id}",
                request_key=f"dispatch:{job_id}:{time.time_ns()}",
                role=resolved_agent_role, purpose="review" if task_type == "review" else "build",
                head_revision=review_dispatch_head or review_head, pr_number=review_pr, harness=agent,
                override=override, legacy_story=True,
                scope_paths=reservation_paths if task_type != "review" else (),
                review_repository=review_repository,
            )
        if not admission["admitted"]:
            if capacity_reservation_id is not None:
                from synlynk.quota import _release_reservation

                try:
                    _release_reservation(dconn, capacity_reservation_id)
                except sqlite3.Error:
                    logging.getLogger("synlynk").warning(
                        "Could not release capacity for unadmitted dispatch %s", job_id,
                    )
            if owns_dconn and dconn is not None:
                dconn.close()
            holder = admission.get("leased_by")
            if holder and not holder.startswith("dispatch:"):
                raise RuntimeError(
                    f"Story {effective_story} is currently claimed by active home session {holder}"
                )
            return {
                "passed": False, "status": "blocked", "coordination_reason": admission["reason"],
                "reason": f"Coordination {admission['reason']}: {admission.get('detail', alias)}",
            }
        coordination_token = admission["token"]
        story_id = admission["story_id"] or story_id
    if isinstance(preflight, dict):
        if not preflight.get("passed", False):
            sentinel_path = os.path.join(".synlynk", "sentinel.md")
            write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
            write_alert("CRITICAL", preflight["sentinel"], preflight["reason"], sentinel_path)
            _abandon_leaked_admission()
            if preflight["sentinel"] == PREFLIGHT_BLOCKED:
                error = f"{PREFLIGHT_BLOCKED}: {preflight['reason']}"
                _record_new_preflight_block(dconn, job_id, agent, task, story_id, error)
                raise RuntimeError(error)
            raise RuntimeError(f"Dispatch blocked — preflight failed: {preflight['reason']}")
    elif preflight:
        sentinel_path = os.path.join(".synlynk", "sentinel.md")
        write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
        write_alert("CRITICAL", "HARNESS_PREFLIGHT_FAIL", str(preflight), sentinel_path)
        _abandon_leaked_admission()
        raise RuntimeError(f"Dispatch blocked — preflight failed: {preflight}")

    load_profile = _pkg("_load_agent_profile")
    profile = load_profile(agent) if load_profile else {}
    dispatch_mode = (cfg or {}).get("dispatch_mode", "daily-grind") if load_config else "daily-grind"
    if agent == "grok" and profile.get("always_approve_unsupported"):
        flags = [flag for flag in flags if flag != "--always-approve"]
        if "--permission-mode" not in flags:
            flags = flags + ["--permission-mode", "bypassPermissions"]
    if agent == "grok":
        flags = flags + ["--output-format", "json"]
    if agent == "claude":
        flags = flags + ["--output-format", "json"]
    if agent == "agy":
        flags = flags + ["--output-format", "json"]
        if "--print-timeout" not in flags:
            # Review jobs post their verdict well inside 10m; a longer cap only
            # extends the post-completion idle wait (gh:#6168 canary).
            flags = flags + ["--print-timeout", "10m0s" if task_type == "review" else "30m0s"]
    if agent == "codex":
        flags = flags + ["--json"]
        if _CODEX_NETWORK_PERMISSION in permissions and not any(
            "network_access=true" in flag for flag in flags
        ):
            flags = flags + _codex_network_flags(read_only=task_type == "review")
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                capture_output=True,
                text=True,
                cwd=os.getcwd(),
                timeout=5,
            )
            if result.returncode == 0:
                git_common_dir = result.stdout.strip()
                if git_common_dir:
                    flags = flags + ["--add-dir", git_common_dir]
        except Exception:
            pass
        write_capable = any((permission or "").startswith("write:") for permission in permissions)
        if write_capable and task_type != "review":
            flags = flags + codex_sandbox_writable_root_flags(
                read_only=False, existing_flags=flags
            )
    if agent == "muse":
        flags = _muse_dispatch_flags(flags)

    # Baseline, override, permission, and harness-specific sources can each
    # contribute the same boolean flag (notably Grok's --always-approve).
    flags = _deduplicate_boolean_cli_flags(flags)

    probe_model = _pkg("_probe_model_version")
    model_at_dispatch = model or (probe_model(agent, cli) if probe_model else "unknown")
    if context_mode is None:
        context_mode = profile.get("context_mode", "task")
    hint = _context_mode_hint(context_mode, task)
    if hint:
        print(f"    {hint}")

    _unused_path, worktree_branch = _job_worktree_details(job_id, agent)
    request = request.__class__(
        **{
            **request.__dict__,
            "agent": agent,
            "job_id": job_id,
            "base": base,
            "scope_paths": scope_paths or [],
        }
    )
    try:
        try:
            worktree_info = pipeline.prepare_worktree(request)
        except TypeError as exc:
            # Keep compatibility with older three-argument worktree helpers.
            if "scoped_paths" not in str(exc):
                raise
            worktree_info = _create_job_worktree(job_id, agent, base=base)
    except RuntimeError as exc:
        if str(exc).startswith(f"{PREFLIGHT_BLOCKED}:"):
            _record_new_preflight_block(dconn, job_id, agent, task, story_id, str(exc))
        raise
    worktree_path = worktree_info["path"]
    base_branch = worktree_info["base_branch"]
    base_sha = worktree_info["base_sha"]
    if agent == "grok" and worktree_path and "--cwd" not in flags:
        flags = flags + ["--cwd", worktree_path]
    if agent == "grok" and worktree_path:
        ensure_grok_dispatch_sandbox(worktree_path)
    if agent == "grok":
        flags = _append_grok_dispatch_rules(flags, worktree_path, os.getcwd())
    if agent == "codex" and worktree_path and "-C" not in flags and "--cd" not in flags:
        flags = flags + ["-C", worktree_path]
    if agent == "muse" and worktree_path:
        flags = _muse_workspace_flags(flags, worktree_path)
    if agent == "claude" and worktree_path:
        try:
            from synlynk.policy import get_role_permission_profile
            perm_profile = get_role_permission_profile(resolved_agent_role or "dev", repo_path=os.getcwd())
            if perm_profile and "allowed_tools" in perm_profile:
                claude_dir = os.path.join(worktree_path, ".claude")
                os.makedirs(claude_dir, exist_ok=True)
                claude_settings_path = os.path.join(claude_dir, "settings.json")
                if not os.path.exists(claude_settings_path):
                    with open(claude_settings_path, "w", encoding="utf-8") as f:
                        json.dump({"allowedTools": perm_profile["allowed_tools"]}, f, indent=2)
        except Exception as e:
            logger.debug("Failed to inject Claude permission profile: %s", e)
    worktree_synlynk_dir = os.path.join(worktree_path, ".synlynk")
    logs_dir = os.path.join(worktree_synlynk_dir, "logs")
    prompts_dir = os.path.join(worktree_synlynk_dir, "prompts")
    contexts_dir = os.path.join(worktree_synlynk_dir, "contexts")
    os.makedirs(logs_dir, exist_ok=True)
    os.makedirs(prompts_dir, exist_ok=True)
    os.makedirs(contexts_dir, exist_ok=True)

    log_file = os.path.abspath(os.path.join(logs_dir, f"{job_id}.log"))
    if pass_env:
        with open(log_file, "w", encoding="utf-8") as log:
            log.write("Dispatch environment passthrough: " + ", ".join(pass_env) + "\n")
    prompt_file = os.path.abspath(os.path.join(prompts_dir, f"{job_id}.md"))
    context_file = os.path.abspath(os.path.join(contexts_dir, f"{job_id}.md"))

    context_text = ""
    if context_mode != "none":
        if context_mode == "task":
            scope = f"task:{story_id}" if story_id else "task"
        else:
            scope = "full"
        try:
            generate_context = _pkg("generate_context")
            try:
                context_text = generate_context(scope=scope, out_path=context_file, role=resolved_agent_role) or ""
            except TypeError as te:
                if "unexpected keyword argument 'role'" in str(te) or "unexpected keyword argument \"role\"" in str(te):
                    context_text = generate_context(scope=scope, out_path=context_file) or ""
                else:
                    raise
        except Exception:
            pass
    warn_context = _pkg("_warn_context_size", _warn_context_size)
    warn_context(context_text)

    context_max_bytes = profile.get("context_max_bytes")
    if context_max_bytes is not None:
        try:
            context_max_bytes = int(context_max_bytes)
        except (TypeError, ValueError):
            context_max_bytes = None
    if context_max_bytes is not None:
        encoded_context = context_text.encode("utf-8")
        if len(encoded_context) > context_max_bytes:
            context_text = encoded_context[:context_max_bytes].decode("utf-8", errors="ignore")
            print(f"  context truncated to {context_max_bytes}B (agent profile limit)")
    # Bytes after truncation — the payload the agent actually received.
    context_bytes = len(context_text.encode("utf-8")) if context_text else 0

    relevant_files = _pkg("_relevant_files_for_story")
    file_list = relevant_files(story_id) if (story_id and relevant_files) else []
    file_section = ""
    if file_list:
        file_section = "\n\n## Relevant Files\n" + "\n".join(f"- `{f}`" for f in file_list)

    verify_contract = _pkg("_verify_contract_for_story")
    verify_section = ""
    # The authenticated Local Pilot receipt defines a bounded runner contract.
    # Generic story verification can conflict with its read-only or edit scope.
    if story_id and verify_contract and not local_pilot_receipt:
        try:
            verify_section = verify_contract(story_id, task, job_id=job_id)
        except TypeError:
            verify_section = verify_contract(story_id, task)

    task_sha256_for_receipt = hashlib.sha256(task.encode("utf-8")).hexdigest()
    from synlynk.instructions import extract_instruction_version, get_instruction_file_for_agent

    instruction_file = get_instruction_file_for_agent(agent)
    expected_instruction_version = None
    instruction_body = None
    if instruction_file:
        instr_path = os.path.join(worktree_path or os.getcwd(), instruction_file)
        if not os.path.exists(instr_path):
            instr_path = os.path.join(os.getcwd(), instruction_file)
        if os.path.exists(instr_path):
            try:
                with open(instr_path, "r", encoding="utf-8") as _f:
                    instruction_text = _f.read()
                expected_instruction_version = extract_instruction_version(instruction_text)
                # Grok does not auto-load GROK.md. Put the file in the prompt
                # so the receipt has a real version to echo (gh:#5236).
                if agent == "grok":
                    instruction_body = instruction_text
            except Exception:
                pass

    format_prompt = _pkg("_format_prompt_for_agent", _format_prompt_for_agent)
    cwd_hint = (
        "/workspace (credential-isolated scratch copy)"
        if local_pilot_receipt
        else worktree_path
    )
    try:
        prompt = format_prompt(
            agent,
            context_text,
            story_id or "",
            task,
            file_section,
            verify_section,
            cwd_hint=cwd_hint,
            task_sha256=task_sha256_for_receipt,
            instruction_file=instruction_file,
            role=resolved_agent_role,
            requires_gh_write=requires_gh_write,
            full_context=full_context,
            instruction_body=instruction_body,
        )
    except TypeError:
        prompt = format_prompt(agent, context_text, story_id or "", task, file_section, verify_section)
    if not skip_preflight:
        capacity = _dispatch_capacity_check(agent, prompt, task, dconn, task_type=task_type)
        if not capacity["passed"]:
            sentinel_path = os.path.join(".synlynk", "sentinel.md")
            write_alert = _pkg("_write_sentinel_alert", _write_sentinel_alert)
            try:
                write_alert("CRITICAL", capacity["sentinel"], capacity["reason"], sentinel_path)
            except Exception as exc:
                print(f"  warning: could not record capacity alert: {exc}", file=sys.stderr)
            try:
                _cleanup_rejected_dispatch_worktree(worktree_info, job_id, agent)
            except Exception as exc:
                print(f"  warning: could not clean rejected worktree: {exc}", file=sys.stderr)
            try:
                if capacity_reservation_id is not None:
                    from synlynk.quota import _release_reservation
                    _release_reservation(dconn, capacity_reservation_id)
            except Exception as exc:
                print(f"  warning: could not release dispatch reservation: {exc}", file=sys.stderr)
            try:
                if coordination_token is not None:
                    from synlynk import coordinator as _coordinator
                    _coordinator.abandon_dispatch(dconn, coordination_token)
            except Exception as exc:
                print(f"  warning: could not release coordinator claim: {exc}", file=sys.stderr)
            finally:
                if owns_dconn:
                    dconn.close()
            raise RuntimeError(f"Dispatch blocked — preflight failed: {capacity['reason']}")
    with open(prompt_file, "w") as f:
        f.write(prompt)

    fence_data = None
    load_config_fn = _pkg("load_config")
    fence_config = load_config_fn() if load_config_fn else {}
    from synlynk.fencing import FenceData, is_fenced_command
    from synlynk.status import estimate_dispatch_tokens
    if is_fenced_command("dispatch", fence_config):
        rate_fn = _pkg("_model_rate_for_version")
        if context_mode != "none":
            est = estimate_dispatch_tokens(prompt, context_text, agent, task_type=task_type)
            in_tok, out_tok = est["input"], est["output"]
            basis = "prompt_estimate"
        else:
            db_conn = _pkg("_get_db")
            conn = db_conn() if db_conn else None
            if conn is not None:
                if story_id:
                    row = conn.execute(
                        "SELECT estimated_tokens FROM stories WHERE story_id=?",
                        (story_id,),
                    ).fetchone()
                    if row and row[0]:
                        total_tokens = int(row[0])
                        half = total_tokens // 2
                        in_tok, out_tok, basis = half, total_tokens - half, "story_estimate"
                    else:
                        discipline = None
                        phase = None
                        row = conn.execute(
                            "SELECT discipline, phase FROM stories WHERE story_id=?",
                            (story_id,),
                        ).fetchone()
                        if row:
                            discipline, phase = row[0], row[1]
                        if discipline and phase:
                            rows = conn.execute(
                                """SELECT cost_entries_effective.input_tokens, cost_entries_effective.output_tokens
                                   FROM cost_entries_effective
                                   JOIN stories ON cost_entries_effective.story_id = stories.story_id
                                   WHERE stories.discipline = ?
                                     AND stories.phase = ?
                                     AND cost_entries_effective.cost_source IN ('actual', 'estimated_token_rate')
                                   ORDER BY cost_entries_effective.id DESC
                                   LIMIT ?""",
                                (discipline, phase, 20),
                            ).fetchall()
                            if len(rows) >= 3:
                                avg_in = sum((row[0] or 0) for row in rows) // len(rows)
                                avg_out = sum((row[1] or 0) for row in rows) // len(rows)
                                in_tok, out_tok, basis = avg_in, avg_out, "historical_avg"
                            else:
                                in_tok, out_tok, basis = 5000, 2000, "fixed_default"
                        else:
                            in_tok, out_tok, basis = 5000, 2000, "fixed_default"
                else:
                    in_tok, out_tok, basis = 5000, 2000, "fixed_default"
            else:
                in_tok, out_tok, basis = 5000, 2000, "fixed_default"
        rates = rate_fn(model_at_dispatch, agent=agent) if rate_fn else {"input": 0.003, "output": 0.015}
        cost_usd = (in_tok / 1000 * rates["input"]) + (out_tok / 1000 * rates["output"])
        fence_data = FenceData(
            command="dispatch",
            kind="estimate",
            in_tokens=in_tok,
            out_tokens=out_tok,
            cost_usd=cost_usd,
            basis=basis,
            hints=_fence_hints(),
        )

    import shlex as _shlex
    prompt_file_flag = baselines.get("prompt_file_flag")
    prompt_via_arg = baselines.get("prompt_via_arg", False)
    prompt_flag = baselines.get("prompt_flag")
    exit_marker = "" if coordination_token else f"; echo $? > {_shlex.quote(log_file)}.exit"

    def launch_shell(attempt_flags, *, gateway=False):
        command = [cli, *attempt_flags]
        retain_gateway_usage = gateway and not container_image
        prefix = ""
        if prompt_file_flag:
            command += [prompt_file_flag, prompt_file]
            prompt_input = ""
        elif prompt_via_arg:
            if prompt_flag:
                command.append(prompt_flag)
            prefix = f"synlynk_prompt=$(cat {_shlex.quote(prompt_file)}); "
            prompt_input = ' "$synlynk_prompt"'
        else:
            prompt_input = f" < {_shlex.quote(prompt_file)}"
        if retain_gateway_usage:
            from synlynk.harness_adapters import codex_usage

            command = [sys.executable, codex_usage.__file__, *command]
        output = "/dev/null" if gateway and not retain_gateway_usage else _shlex.quote(log_file)
        marker = exit_marker
        if gateway and not coordination_token:
            marker = f"; code=$?; echo \"$code\" > {_shlex.quote(log_file)}.exit; exit \"$code\""
        if pass_env:
            from synlynk import dispatch_secret_output

            command = [sys.executable, dispatch_secret_output.__file__, *pass_env, "--", *command]
        redirect = ">>" if pass_env else ">"
        return f"{prefix}{_shlex.join(command)}{prompt_input} {redirect} {output} 2>&1{marker}"

    shell_cmd = launch_shell(flags, gateway=gateway_resolution is not None)
    native_gateway_retry = False
    gateway_attempts = []
    if gateway_resolution is not None:
        from synlynk.gateway import target_key

        gateway_attempts.append(target_key(agent, gateway_resolution.profile_name, model))

    proc_env, pytest_shim_dir = _build_subprocess_env(
        agent,
        overrides,
        requires_gh_write,
        story_id,
        agent_role=resolved_agent_role,
        worktree_path=worktree_path,
        **({"pass_env": pass_env} if pass_env else {}),
    )
    if task_type == "review":
        # Review children run in a read-only sandbox.  Their own synlynk CLI
        # must not attempt the flat-file reconciliation lock, which is an
        # unconditional ``a+`` write even for read-only commands.
        proc_env["SYNLYNK_SKIP_RECONCILE"] = "1"
    parent_job_id = (
        os.environ.get("SYNLYNK_JOB_ID")
        or os.environ.get("SYNLYNK_PARENT_JOB_ID")
        or None
    )
    proc_env["SYNLYNK_JOB_ID"] = job_id
    if expected_instruction_version:
        proc_env["SYNLYNK_EXPECTED_INSTRUCTION_VERSION"] = expected_instruction_version
    proc_env["SYNLYNK_JOB_LOG"] = log_file
    proc_env["SYNLYNK_INSTRUCTION_RECEIPT_FILE"] = os.path.join(
        os.path.dirname(log_file), f"{job_id}.instruction-receipt"
    )
    if parent_job_id:
        proc_env["SYNLYNK_PARENT_JOB_ID"] = parent_job_id
    else:
        proc_env.pop("SYNLYNK_PARENT_JOB_ID", None)
    if worktree_path and "SOURCE_DATE_EPOCH" not in proc_env:
        epoch = get_worktree_epoch(worktree_path)
        if epoch:
            proc_env["SOURCE_DATE_EPOCH"] = epoch
    gh_write_target_value = None
    gh_write_author_value = None
    gh_write_expect_value = None
    cross_branch_pr_value = None
    expect_hint = gh_write_expect or _gh_write_expectation(task, task_type)
    gh_write_target_value, _resolved_kind, cross_branch_pr_value = _resolve_gh_write_target(
        task, issue, gh_write_target_kind, requires_gh_write, expect=expect_hint,
    )
    if requires_gh_write and gh_write_target_value is not None:
        gh_write_role = resolved_agent_role or _role_for_story(story_id)
        gh_write_author_value = _resolve_dispatch_gh_bot_login(gh_write_role)
        gh_write_expect_value = gh_write_expect or _gh_write_expectation(
            task, task_type, target=gh_write_target_value,
        )
    gh_write_expect_for_job = gh_write_expect or gh_write_expect_value or "closed"

    local_slot_claimed = False
    local_pilot_control = None
    coordination_env = {}
    if coordination_token:
        coordination_db = dconn.execute("PRAGMA database_list").fetchone()[2]
        attempt_id, request_key = admission["attempt_id"], admission["request_key"]
        # Commit before any subprocess or Local capacity transaction. The child
        # uses the exact database selected by admission, independent of cwd.
        if not coordination_db or not coordinator.record_launch_intent(
            dconn, attempt_id, coordination_token, request_key, branch=worktree_branch,
        ):
            coordinator.abandon_dispatch(dconn, coordination_token)
            if capacity_reservation_id is not None:
                from synlynk.quota import _release_reservation

                _release_reservation(dconn, capacity_reservation_id)
            if pytest_shim_dir is not None:
                pytest_shim_dir.cleanup()
            if owns_dconn:
                dconn.close()
            return {"status": "blocked", "passed": False, "reason": "launch intent refused"}
        coordination_env = dict(
            SYNLYNK_COORDINATION_DB=coordination_db,
            SYNLYNK_ATTEMPT_ID=attempt_id,
            SYNLYNK_ATTEMPT_TOKEN=coordination_token,
            SYNLYNK_ATTEMPT_REQUEST=request_key,
            SYNLYNK_COORDINATION_EXIT_FILE=log_file + ".exit",
        )
    if agent == "local" and dconn is not None:
        if local_pilot_receipt:
            from synlynk.local_pilot_ledger import local_pilot_control_lock
            local_pilot_control = local_pilot_control_lock(os.getcwd())
            local_pilot_control.__enter__()
        # Serialize the final capacity check with the running-row claim. The
        # transaction stays open through Popen and the row update below, so a
        # direct dispatch and a scheduler dispatch cannot both take the slot.
        dconn.execute("BEGIN IMMEDIATE")
        if local_pilot_receipt:
            from synlynk.local_pilot import REBASELINE_SHARE, evaluate_rebaseline, load_pilot_runtime
            from synlynk.local_pilot_ledger import (
                active_resume_authorization_matches_runtime,
                load_pilot_status,
            )
            final_runtime = load_pilot_runtime(os.getcwd())
            final_authorization_matches = active_resume_authorization_matches_runtime(
                dconn,
                share=REBASELINE_SHARE,
                max_concurrent=1,
                effective_model=local_pilot_receipt.get("effective_model"),
            )
            final_rebaseline = evaluate_rebaseline(load_pilot_status(dconn))
            if (
                not final_authorization_matches
                or not final_rebaseline.allow_admission
                or final_runtime.get("enabled") is not True
                or final_runtime.get("share") != REBASELINE_SHARE
                or final_runtime.get("max_concurrent") != 1
                or _local_max_concurrent() != 1
            ):
                dconn.rollback()
                if coordination_token:
                    coordinator.abandon_dispatch(dconn, coordination_token)
                local_pilot_control.__exit__(None, None, None)
                local_pilot_control = None
                if pytest_shim_dir is not None:
                    pytest_shim_dir.cleanup()
                if owns_dconn:
                    dconn.close()
                return frontier_fallback("Local authorization or runtime changed before slot claim", local_pilot_receipt)
        if _local_concurrency_exceeded(dconn, max_concurrent=1):
            dconn.rollback()
            if coordination_token:
                coordinator.abandon_dispatch(dconn, coordination_token)
            if local_pilot_control is not None:
                local_pilot_control.__exit__(None, None, None)
                local_pilot_control = None
            if local_pilot_receipt:
                if pytest_shim_dir is not None:
                    pytest_shim_dir.cleanup()
                if owns_dconn:
                    dconn.close()
                return frontier_fallback("Local reservation unavailable", local_pilot_receipt)
            result = _defer_local_concurrency(
                dconn, job_id=job_id, agent=agent, task=task, story_id=story_id,
                reason="local_concurrency",
            )
            if pytest_shim_dir is not None:
                pytest_shim_dir.cleanup()
            if owns_dconn:
                dconn.close()
            return result
        _ensure_daemon_job_columns(dconn, {
            "context_mode": "TEXT",
            "context_bytes": "INTEGER",
        })
        _ensure_daemon_job_columns(dconn, {
            "session_id": "TEXT REFERENCES sessions(session_id)",
        })
        _ensure_daemon_job_columns(dconn, {"agent_id": "TEXT"})
        _ensure_daemon_job_columns(dconn, {
            "requires_gh_write": "INTEGER NOT NULL DEFAULT 0",
            "gh_write_target": "TEXT",
            "cross_branch_pr": "TEXT",
            "gh_write_verified": "TEXT",
            "gh_write_author": "TEXT",
            "gh_write_expect": "TEXT DEFAULT 'closed'",
            "gh_write_evidence": "TEXT",
            "gh_write_verification_attempts": "INTEGER NOT NULL DEFAULT 0",
        })
        _ensure_daemon_job_columns(dconn, {
            "harness": "TEXT",
            "role": "TEXT",
            "model_tier": "TEXT",
            "impact_score": "INTEGER DEFAULT 0",
            "requested_model": "TEXT",
            "resolved_model": "TEXT",
        })
        _ensure_daemon_job_columns(dconn, {
            "worktree_path": "TEXT",
            "worktree_branch": "TEXT",
            "pid_identity": "TEXT",
            "termination_domain_json": "TEXT",
            "parent_job_id": "TEXT",
            "cleanup_deadline_at": "TEXT",
            "process_state": "TEXT NOT NULL DEFAULT 'unknown'",
        })
        dconn.execute(
            "INSERT OR IGNORE INTO daemon_jobs "
            "(job_id, agent, task, story_id, status, priority, depends_on, enqueued_at) "
            "VALUES (?, ?, ?, ?, 'running', 5, '[]', ?)",
            (job_id, agent, task, story_id, time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
        local_slot_claimed = True

    container_image = resolve_container_image(container_image, baselines)
    spawn_cmd = ["sh", "-c", shell_cmd]
    spawn_env = proc_env
    if agent == "codex":
        from synlynk.harness_adapters.codex import prepare_codex_env

        # Profile contributions belong to this attempt alone.
        spawn_env = prepare_codex_env(proc_env, gateway_resolution)
    spawn_cwd = worktree_path
    stderr_target = subprocess.DEVNULL
    stderr_handle = None
    container_cidfile = None
    isolated_local_pilot = bool(local_pilot_receipt)
    if isolated_local_pilot:
        from synlynk.local_pilot import build_isolated_compose_shell

        try:
            spawn_cmd, spawn_env = build_isolated_compose_shell(
                repo_root=os.getcwd(),
                worktree=worktree_path,
                prompt_file=prompt_file,
                log_file=log_file,
                exit_file=log_file + (".worker-exit" if coordination_token else ".exit"),
                job_id=job_id,
                aider_args=flags,
                pilot_class=local_pilot_receipt["pilot_class"],
                scope_paths=scope_paths or [],
                env=spawn_env,
            )
        except Exception as exc:
            if pytest_shim_dir is not None:
                pytest_shim_dir.cleanup()
            if local_slot_claimed:
                dconn.rollback()
            if local_pilot_control is not None:
                local_pilot_control.__exit__(None, None, None)
                local_pilot_control = None
            if owns_dconn and dconn is not None:
                dconn.close()
            return frontier_fallback("isolated runner setup failed", local_pilot_receipt)
        try:
            from synlynk.local_pilot_ledger import record_admission

            sample = record_admission(dconn, {
                "job_id": job_id,
                "cohort": local_pilot_receipt["cohort"],
                "task_class": local_pilot_receipt["pilot_class"],
                "task_digest": local_pilot_receipt["task_sha256"],
                "receipt": local_pilot_receipt,
            })
            local_pilot_receipt = {
                **local_pilot_receipt,
                "admission_id": sample["job_id"],
                "receipt_digest": sample["receipt_digest"],
            }
        except Exception as exc:
            if pytest_shim_dir is not None:
                pytest_shim_dir.cleanup()
            if local_slot_claimed:
                dconn.rollback()
            if local_pilot_control is not None:
                local_pilot_control.__exit__(None, None, None)
                local_pilot_control = None
            if owns_dconn and dconn is not None:
                dconn.close()
            return frontier_fallback("ledger admission failed", local_pilot_receipt)
    elif container_image is not None:
        docker_bin = shutil.which("docker")
        if not docker_bin:
            if pytest_shim_dir is not None:
                pytest_shim_dir.cleanup()
            raise ContainerExecError(
                "docker is not on PATH; refusing to fall back to a host subprocess"
            )
        try:
            container_cidfile = log_file + ".cid"
            spawn_cmd, spawn_env, spawn_cwd = wrap_container(
                spawn_cmd,
                {**spawn_env, **({"SYNLYNK_ATTEMPT_ID": attempt_id} if coordination_token else {})},
                worktree_path,
                container_image,
                docker_bin=docker_bin,
                cidfile=container_cidfile,
            )
        except Exception:
            if pytest_shim_dir is not None:
                pytest_shim_dir.cleanup()
            raise
        stderr_handle = open(log_file, "a", encoding="utf-8")
        stderr_target = stderr_handle
    review_launch = review_pr is not None and flow_control.mode("review") == "enforce"
    launch_lock = nullcontext(True)
    if review_launch:
        from synlynk.review_fallback import review_lock

        launch_lock = review_lock(dconn, review_pr, "launch")
    proc = None
    try:
        with launch_lock as acquired:
            if review_pr is not None:
                from datetime import datetime, timezone
                from synlynk.review_fallback import record_attempt

                review_dispatch_head = dispatch_head(review_pr)
                changed = review_head is not None and review_head != review_dispatch_head
                blocked = review_launch and (
                    not acquired or not review_dispatch_head
                    or sweep_excluded(dconn, review_pr)
                    or not dispatch_allowed(dconn, review_pr, review_dispatch_head, agent)
                )
                if changed or blocked:
                    if coordination_token:
                        if local_slot_claimed:
                            dconn.rollback()
                        coordinator.abandon_dispatch(dconn, coordination_token)
                    if capacity_reservation_id is not None:
                        from synlynk.quota import _release_reservation

                        _release_reservation(dconn, capacity_reservation_id)
                    if pytest_shim_dir is not None:
                        pytest_shim_dir.cleanup()
                    if owns_dconn:
                        dconn.close()
                    return {
                        "status": "blocked",
                        "reason": "review_head_changed" if changed else "review_dispatch_blocked",
                        "review_head_changed": changed and bool(review_dispatch_head),
                    }
                if review_dispatch_head:
                    review_started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            if coordination_token:
                from synlynk import coordinator_worker

                spawn_cmd = [sys.executable, coordinator_worker.__file__, *spawn_cmd]
                spawn_env = {**spawn_env, **coordination_env}
                if stderr_handle is None:
                    stderr_handle = open(log_file, "a", encoding="utf-8")
                    stderr_target = stderr_handle
            proc = subprocess.Popen(
                spawn_cmd,
                stdout=subprocess.DEVNULL,
                stderr=stderr_target,
                start_new_session=True,
                cwd=spawn_cwd,
                env=spawn_env,
            )
            if gateway_resolution is not None and not coordination_token and container_image is None:
                gateway_domain = capture_termination_domain(proc)
                evidence = _gateway_attempt_evidence(proc)
                if (
                    gateway_resolution.fallback == "codex_direct"
                    and evidence.classified_gateway_failure
                    and evidence.upstream_bytes_seen is False
                    and evidence.job_side_effects_seen is False
                    and _reap_gateway_attempt(proc, gateway_domain)
                ):
                    model_routing = resolve_dispatch_model(
                        agent, task, role=resolved_agent_role, task_type=task_type,
                        model=None, model_tier=model_tier, repo_root=os.getcwd(), scope_paths=scope_paths,
                    )
                    native_model = model_routing["resolved_model"]
                    native_flags = list(flags)
                    if model:
                        index = max(
                            position for position, flag in enumerate(native_flags[:-1])
                            if flag == "--model" and native_flags[position + 1] == model
                        )
                        del native_flags[index:index + 2]
                    if native_model:
                        native_flags += ["--model", native_model]
                    model_at_dispatch = native_model or "unknown"
                    Path(log_file + ".exit").unlink(missing_ok=True)
                    proc = subprocess.Popen(
                        ["sh", "-c", launch_shell(native_flags)],
                        stdout=subprocess.DEVNULL,
                        stderr=stderr_target,
                        start_new_session=True,
                        cwd=spawn_cwd,
                        env=prepare_codex_env(proc_env, None),
                    )
                    native_gateway_retry = True
                    gateway_attempts.append(target_key(agent, None, native_model))
            if review_started_at:
                with dconn:
                    record_attempt(
                        dconn, review_pr, review_dispatch_head, job_id, agent,
                        started_at=review_started_at,
                    )
    except Exception:
        if pytest_shim_dir is not None:
            pytest_shim_dir.cleanup()
        if local_slot_claimed:
            dconn.rollback()
        if coordination_token and proc is None:
            coordinator.abandon_dispatch(dconn, coordination_token)
        if local_pilot_control is not None:
            local_pilot_control.__exit__(None, None, None)
            local_pilot_control = None
        raise
    finally:
        if stderr_handle is not None:
            stderr_handle.close()

    if hasattr(proc, "wait"):
        threading.Thread(
            target=_cleanup_shim_after_process,
            args=(proc, pytest_shim_dir),
            daemon=True,
        ).start()
    else:
        if pytest_shim_dir is not None:
            pytest_shim_dir.cleanup()

    # A process that has already exited failed during CLI startup (bad flag,
    # missing binary, or sandbox setup). Give the task one deterministic
    # failover before recording a normal running job. Fake processes used by
    # callers/tests may not expose poll(), hence this is deliberately best effort.
    try:
        startup_exit = proc.poll()
    except (AttributeError, OSError):
        startup_exit = None
    isolated_execution = container_image is not None or isolated_local_pilot
    if isolated_execution and startup_exit is None:
        try:
            startup_exit = proc.wait(timeout=1.0)
        except (AttributeError, OSError, subprocess.TimeoutExpired):
            startup_exit = None
    gateway_failed = (
        gateway_resolution is not None and not coordination_token
        and startup_exit not in (None, 0)
    )
    container_failed = (isolated_execution and startup_exit not in (None, 0)) or gateway_failed
    if container_failed:
        if coordination_token:
            if local_slot_claimed:
                dconn.rollback()
            coordinator.abandon_dispatch(dconn, coordination_token)
        exit_path = log_file + ".exit"
        if not os.path.exists(exit_path):
            with open(exit_path, "w", encoding="utf-8") as exit_handle:
                exit_handle.write(f"{startup_exit}\n")
    elif gateway_resolution is None and startup_exit not in (None, 0):
        if force_agent:
            # gh:#2541 -- a forced harness is binding. A launch-time startup
            # failure must fail closed, never silently substitute another
            # harness (the reported case: forced agy ran on Claude). The
            # refusal is unconditional: it does not depend on whether a
            # fallback harness happens to be eligible, so a forced dispatch
            # can never fall through into a normally-recorded running job.
            raise RuntimeError(
                f"Dispatch refused: forced harness '{agent}' failed to start "
                f"(exit {startup_exit}); a forced harness is binding and will "
                f"not be substituted. requested={agent} exit={startup_exit}"
            )
        secondary = _secondary_harness(agent, baselines_map) if _startup_failover and not pass_env else None
        touched = (
            _worktree_files_touched(worktree_path)
            if (_startup_failover and worktree_path)
            else []
        )
        if _startup_failover and secondary and not touched:
            if local_slot_claimed:
                dconn.rollback()
            if coordination_token:
                coordinator.abandon_dispatch(dconn, coordination_token)
            print(f"  ↪ startup failure on '{agent}' (exit {startup_exit}); failing over to '{secondary}'")
            failover_route = None
            if routing_fallback:
                failover_route = dict(routing_fallback)
                failover_route["actual_harness"] = secondary
            return dispatch_agent(
                secondary, task, story_id=caller_story_id, agent_id=agent_id,
                force_agent=force_agent, context_mode=context_mode, cycle=cycle,
                skip_preflight=skip_preflight, requires_gh_write=requires_gh_write,
                static_baseline=static_baseline, task_type=task_type, requires=requires,
                grants=grants, revokes=revokes, job_id=job_id, issue=issue, base=base,
                scope_paths=scope_paths, session_id=session_id,
                gh_write_target_kind=gh_write_target_kind, role=role,
                model_tier=model_tier,
                db_conn=db_conn, _startup_failover=False,
                container_image=container_image,
                skip_permissions=skip_permissions,
                routing_fallback=failover_route,
                override=override,
                override_wip=override_wip,
                admission=admission,
                create_story=create_story,
            )

    if local_pilot_receipt:
        local_pilot_receipt = {
            **local_pilot_receipt,
            "result_receipt_file": log_file + ".pilot.json",
        }

    container_id = read_container_id(container_cidfile) if container_cidfile else None
    termination_domain = capture_termination_domain(
        proc,
        container_id=container_id,
        parent_job_id=parent_job_id,
    )
    if container_cidfile:
        termination_domain["cidfile"] = container_cidfile
    pid_identity = termination_domain.get("leader_identity") or capture_process_identity(
        proc.pid, proc
    )
    process_state = (
        "running"
        if termination_domain.get("kind") in {"host_process_group", "container"}
        else "cleanup_unverified"
    )
    cleanup_deadline_at = None
    if process_state == "cleanup_unverified":
        cleanup_timeout = float(
            fence_config.get("cleanup_verification_timeout_seconds", 300) or 300
        )
        cleanup_deadline_at = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ",
            time.gmtime(time.time() + max(0.0, cleanup_timeout)),
        )
    job = {
        "id": job_id,
        "agent": agent,
        "harness": agent,
        "accounting_route": gateway_attempts[-1] if gateway_attempts else None,
        "role": resolved_agent_role or "",
        "agent_role": resolved_agent_role or "",
        "story_id": story_id or "",
        "task": task,
        "cycle": cycle,
        **({"pass_env": list(pass_env)} if pass_env else {}),
        "pid": proc.pid,
        "pid_identity": pid_identity,
        "termination_domain": termination_domain,
        "parent_job_id": parent_job_id,
        "cleanup_deadline_at": cleanup_deadline_at,
        "process_state": process_state,
        "log_file": log_file,
        "prompt_file": prompt_file,
        "context_file": context_file if context_mode != "none" else "",
        "context_mode": context_mode,
        "context_bytes": context_bytes,
        "worktree_path": worktree_path,
        "worktree_branch": worktree_branch,
        "base_branch": base_branch,
        "base_sha": base_sha,
        "suite_result": None,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "ended_at": time.strftime("%Y-%m-%dT%H:%M:%S") if container_failed else None,
        "status": "failed" if container_failed else "running",
        "exit_code": startup_exit if container_failed else None,
        "dispatch_mode": dispatch_mode,
        "dispatch_rework": _pkg("_count_dispatch_rework")(story_id or "") if _pkg("_count_dispatch_rework") else 0,
        "micro_rework": 0,
        "retry_count": 0,
        "model_at_dispatch": model_at_dispatch,
        "model_tier": model_routing["model_tier"],
        "impact_score": model_routing["impact_score"],
        "requested_model": model_routing["requested_model"],
        "resolved_model": model_routing["resolved_model"],
        "local_model_resolution": model_routing["local_resolution"],
        "local_model_receipt": (
            {
                **model_routing["local_resolution"],
                "retry_count": 0,
                "memory_mib": None,
                "pilot": local_pilot_receipt,
            }
            if model_routing["local_resolution"] is not None
            else None
        ),
        "local_pilot_receipt": local_pilot_receipt,
        "fence": fence_data,
        "scope_paths": scope_paths or [],
        "coordination_attempt_id": admission["attempt_id"] if coordination_token else None,
        "requires_gh_write": requires_gh_write,
        "gh_write_target": gh_write_target_value,
        "cross_branch_pr": cross_branch_pr_value,
        "gh_write_author": gh_write_author_value,
        "gh_write_expect": gh_write_expect_for_job,
        "task_type": task_type or "",
        "task_type_explicit": int(bool(task_type if task_type_explicit is None else task_type_explicit)),
        "purpose": _job_purpose(
            resolved_agent_role,
            task_type or ("implement" if resolved_agent_role == "dev" else ("review" if resolved_agent_role == "qa" else None)),
            explicit=bool(task_type or resolved_agent_role in {"dev", "qa"} if task_type_explicit is None else task_type_explicit),
        ),
        "agent_id": agent_id or "",
        "resolved_agent_role": resolved_agent_role or "",
        "instruction_file": instruction_file or "",
        "expected_instruction_version": expected_instruction_version or "",
        "instruction_receipt": None,
        "charter_role": resolved_agent_role or "",
        "charter_revision": _pkg("resolve_role_charter")(role=resolved_agent_role)[2] if (_pkg("resolve_role_charter") and resolved_agent_role) else None,
    }
    if routing_fallback:
        job["requested_harness"] = routing_fallback.get("requested_harness")
        job["actual_harness"] = agent
        job["fallback_reason"] = routing_fallback.get("fallback_reason")
    if gateway_failed:
        job["reason"] = "native_retry_failed" if native_gateway_retry else "gateway_attempt_failed"

    load_jobs = _pkg("_load_jobs")
    save_jobs = _pkg("_save_jobs")
    jobs = load_jobs() if load_jobs else []
    jobs.append(job)
    if save_jobs:
        jobs_to_save = []
        for saved_job in jobs:
            if hasattr(saved_job.get("fence"), "__dataclass_fields__"):
                saved_job = dict(saved_job)
                saved_job["fence"] = asdict(saved_job["fence"])
            jobs_to_save.append(saved_job)
        save_jobs(jobs_to_save)

    # Invariant 2 must be enforced while a bare dispatch is still running;
    # neither daemon polling nor opportunistic CLI reconciliation is required.
    if not container_failed:
        _start_dispatch_circuit_breaker_watchdog(proc, job, cfg)

    try:
        if dconn is not None:
            # Tests and older DBs may create daemon_jobs without these columns;
            # ensure before INSERT so dispatch never hard-fails on schema lag.
            _ensure_daemon_job_columns(dconn, {
                "context_mode": "TEXT",
                "context_bytes": "INTEGER",
            })
            _ensure_daemon_job_columns(dconn, {
                "session_id": "TEXT REFERENCES sessions(session_id)",
            })
            _ensure_daemon_job_columns(dconn, {"agent_id": "TEXT"})
            _ensure_daemon_job_columns(dconn, {
                "requires_gh_write": "INTEGER NOT NULL DEFAULT 0",
                "gh_write_target": "TEXT",
                "cross_branch_pr": "TEXT",
                "gh_write_verified": "TEXT",
                "gh_write_author": "TEXT",
                "gh_write_expect": "TEXT DEFAULT 'closed'",
                "gh_write_evidence": "TEXT",
                "gh_write_verification_attempts": "INTEGER NOT NULL DEFAULT 0",
            })
            _ensure_daemon_job_columns(dconn, {
                "harness": "TEXT",
                "role": "TEXT",
                "model_tier": "TEXT",
                "impact_score": "INTEGER DEFAULT 0",
                "requested_model": "TEXT",
                "resolved_model": "TEXT",
                "local_model_resolution": "TEXT",
                "local_model_receipt": "TEXT",
                "requested_harness": "TEXT",
                "actual_harness": "TEXT",
                "fallback_reason": "TEXT",
                "task_type": "TEXT",
                "task_type_explicit": "INTEGER",
                "purpose": "TEXT",
            })
            _ensure_daemon_job_columns(dconn, {
                "worktree_path": "TEXT",
                "worktree_branch": "TEXT",
                "pid_identity": "TEXT",
                "termination_domain_json": "TEXT",
                "parent_job_id": "TEXT",
                "cleanup_deadline_at": "TEXT",
                "process_state": "TEXT NOT NULL DEFAULT 'unknown'",
            })
            if session_id and dconn is not None:
                try:
                    s_exists = dconn.execute("SELECT 1 FROM sessions WHERE session_id=?", (session_id,)).fetchone()
                    if not s_exists:
                        session_id = None
                except Exception:
                    session_id = None
            existing = dconn.execute(
                "SELECT 1 FROM daemon_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if existing:
                # Preserve priority/depends_on/enqueued_at from the queue row.
                dispatch_context = _dispatch_context()
                dconn.execute(
                    "UPDATE daemon_jobs SET status='running', pid=?, started_at=?, "
                    "log_path=?, worktree_path=?, worktree_branch=?, pid_identity=?, termination_domain_json=?, "
                    "parent_job_id=?, cleanup_deadline_at=?, process_state=?, "
                    "agent=?, harness=?, role=?, task=?, story_id=?, "
                    "model_tier=?, impact_score=?, requested_model=?, resolved_model=?, "
                    "dispatch_context=COALESCE(dispatch_context, ?), "
                    "context_mode=?, context_bytes=?, "
                    "session_id=COALESCE(session_id, ?), "
                    "agent_id=COALESCE(agent_id, ?), "
                    "gh_write_target=COALESCE(?, gh_write_target), "
                    "cross_branch_pr=COALESCE(?, cross_branch_pr), "
                    "gh_write_author=COALESCE(gh_write_author, ?), "
                    "gh_write_expect=COALESCE(gh_write_expect, ?), "
                    "requested_harness=?, actual_harness=?, fallback_reason=?, task_type=?, task_type_explicit=?, purpose=? "
                    "WHERE job_id=?",
                    (
                        proc.pid,
                        job["started_at"],
                        log_file,
                        worktree_path,
                        worktree_branch,
                        json.dumps(job.get("pid_identity")) if job.get("pid_identity") else None,
                        json.dumps(job["termination_domain"], sort_keys=True),
                        parent_job_id,
                        job["cleanup_deadline_at"],
                        job["process_state"],
                        agent,
                        agent,
                        resolved_agent_role or None,
                        task,
                        story_id,
                        model_routing["model_tier"],
                        model_routing["impact_score"],
                        model_routing["requested_model"],
                        model_routing["resolved_model"],
                        dispatch_context,
                        context_mode,
                        context_bytes,
                        session_id,
                        agent_id,
                        gh_write_target_value,
                        cross_branch_pr_value,
                        gh_write_author_value,
                        gh_write_expect_for_job,
                        job.get("requested_harness"),
                        job.get("actual_harness"),
                        job.get("fallback_reason"),
                        job.get("task_type"),
                        job.get("task_type_explicit"),
                        job.get("purpose"),
                        job_id,
                    ),
                )
            else:
                dispatch_context = _dispatch_context()
                dconn.execute(
                    "INSERT OR REPLACE INTO daemon_jobs "
                    "(job_id, agent, harness, role, task, story_id, status, priority, depends_on, pid, pid_identity, "
                    "termination_domain_json, parent_job_id, cleanup_deadline_at, process_state, "
                    "enqueued_at, started_at, log_path, worktree_path, worktree_branch, dispatch_context, context_mode, context_bytes, session_id, "
                    "agent_id, requires_gh_write, gh_write_target, gh_write_author, gh_write_expect, "
                    "model_tier, impact_score, requested_model, resolved_model, "
                    "requested_harness, actual_harness, fallback_reason, task_type, task_type_explicit, purpose) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        job_id,
                        agent,
                        agent,
                        resolved_agent_role or None,
                        task,
                        story_id,
                        "running",
                        5,
                        "[]",
                        proc.pid,
                        json.dumps(job.get("pid_identity")) if job.get("pid_identity") else None,
                        json.dumps(job["termination_domain"], sort_keys=True),
                        parent_job_id,
                        job["cleanup_deadline_at"],
                        job["process_state"],
                        job["started_at"],
                        job["started_at"],
                        log_file,
                        worktree_path,
                        worktree_branch,
                        dispatch_context,
                        context_mode,
                        context_bytes,
                        session_id,
                        agent_id,
                        1 if requires_gh_write else 0,
                        gh_write_target_value,
                        gh_write_author_value,
                        gh_write_expect_for_job,
                        model_routing["model_tier"],
                        model_routing["impact_score"],
                        model_routing["requested_model"],
                        model_routing["resolved_model"],
                        job.get("requested_harness"),
                        job.get("actual_harness"),
                        job.get("fallback_reason"),
                        job.get("task_type"),
                        job.get("task_type_explicit"),
                        job.get("purpose"),
                    ),
                )
                if cross_branch_pr_value:
                    dconn.execute(
                        "UPDATE daemon_jobs SET cross_branch_pr=? WHERE job_id=?",
                        (cross_branch_pr_value, job_id),
                    )
            _ensure_daemon_job_columns(dconn, {"base_sha": "TEXT"})
            if gateway_attempts:
                _ensure_daemon_job_columns(dconn, {"accounting_route": "TEXT"})
                dconn.execute(
                    "UPDATE daemon_jobs SET accounting_route=? WHERE job_id=?",
                    (json.dumps(job["accounting_route"]), job_id),
                )
            dconn.execute(
                "UPDATE daemon_jobs SET base_sha=? WHERE job_id=?",
                (base_sha, job_id),
            )
            if agent == "local":
                dconn.execute(
                    "UPDATE daemon_jobs SET local_model_resolution=?, local_model_receipt=? WHERE job_id=?",
                    (
                        json.dumps(model_routing["local_resolution"], sort_keys=True),
                        json.dumps(job["local_model_receipt"], sort_keys=True),
                        job_id,
                    ),
                )
            if container_failed:
                dconn.execute(
                    "UPDATE daemon_jobs SET status=?, exit_code=?, completed_at=? WHERE job_id=?",
                    ("failed", startup_exit, job["ended_at"], job_id),
                )
            if review_started_at:
                from synlynk.review_fallback import record_attempt

                record_attempt(
                    dconn, review_pr, review_dispatch_head, job_id, agent,
                    started_at=review_started_at,
                )
            dconn.commit()
            if coordination_token and not container_failed:
                try:
                    coordinator.record_worker(dconn, coordination_token, pid=proc.pid, harness=agent)
                except sqlite3.Error:
                    logging.getLogger("synlynk").warning(
                        "Could not record worker PID for admitted dispatch %s", job_id,
                    )
            # PR1: every dispatched daemon job gets an immutable effect
            # contract.  Legacy/test ledgers without the new tables remain
            # compatible; normal state DBs are migrated before this point.
            try:
                from synlynk.job_truth import ensure_effect_contract
                ensure_effect_contract(dconn, job)
                dconn.commit()
            except (sqlite3.OperationalError, ValueError):
                # Contract backfill is retried by the migration/reconciler;
                # it must not turn a launch failure into a false terminal job.
                dconn.rollback()
    finally:
        if owns_dconn and dconn is not None:
            try:
                dconn.close()
            except Exception:
                pass

    if local_pilot_control is not None:
        threading.Thread(
            target=_release_local_pilot_control_after_cleanup,
            args=(proc, local_pilot_control, termination_domain, job),
            daemon=True,
        ).start()
        local_pilot_control = None

    log_telemetry = _pkg("log_telemetry_event")
    if log_telemetry:
        for number, key in enumerate(gateway_attempts, start=1):
            event = {
                "type": "dispatch_attempt",
                "job_id": job_id,
                "attempt_id": f"{job_id}:{number}",
                "harness": key[0],
                "gateway": key[1],
                "model": key[2],
                "accounting": {"cost": key, "capability": key, "quota": key},
            }
            if number == 1:
                event["provenance"] = f"gateway={key[1]}"
                if native_gateway_retry:
                    event["outcome"] = "gateway_pre_byte_failure"
            else:
                event["fallback_reason"] = "gateway_pre_byte_failure"
            log_telemetry(event)
        log_telemetry({
            "type": "dispatch",
            "agent": agent,
            "story_id": story_id,
            "job_id": job_id,
            "context_mode": context_mode,
            "context_bytes": context_bytes,
            "requested_model": model_routing["requested_model"],
            "resolved_model": model_routing["resolved_model"],
            "local_model_resolution": model_routing["local_resolution"],
            "local_model_receipt": job["local_model_receipt"],
        })
    return job


def exec_command(cmd_args: list, force: bool = False) -> int:
    if not cmd_args:
        print("Error: No command provided to exec.")
        return 1

    generate_context = _pkg("generate_context")
    check_budgets = _pkg("check_budgets")
    set_state = _pkg("set_state")
    check_costs = _pkg("_check_costs_freshness", lambda: None)
    log_telemetry = _pkg("log_telemetry_event")
    check_sentinels = _pkg("check_sentinel_patterns")
    update_costs = _pkg("update_costs")
    extract_tokens = _pkg("extract_tokens")
    extract_model_version = _pkg("extract_model_version")
    model_rate_for_version = _pkg("_model_rate_for_version")
    get_username = _pkg("get_username")
    check_drift = _pkg("_check_instruction_drift", lambda: None)
    watch_daemon_cls = _pkg("WatchDaemon")

    if generate_context:
        generate_context()
    try:
        from synlynk.jobs import heartbeat_claims_for_pid, heartbeat_claims_by_story_ids
        from synlynk.session import _read_active_claim_leases
        heartbeat_claims_for_pid(os.getpid())
        heartbeat_claims_by_story_ids(_read_active_claim_leases())
    except Exception:
        pass
    cmd_args = _inject_grok_rules(cmd_args)
    if check_budgets:
        check_budgets()

    check_gate = _pkg("_check_pre_exec_gate", _check_pre_exec_gate)
    run_housekeeping = _pkg("_run_daily_housekeeping", lambda: None)
    if run_housekeeping:
        run_housekeeping()
    if not check_gate(force=force):
        return 1

    if set_state:
        set_state("active")
    executable = os.path.basename(cmd_args[0]) if cmd_args else ""
    if executable == "muse":
        cmd_args = _muse_exec_argv(cmd_args)
    print(f"  Executing: {' '.join(cmd_args)}")
    start_time = time.time()
    exit_code = 0
    output_text = ""
    known_harnesses = set(HARNESS_CAPABILITY_BASELINES)
    child_env, gh_shim_dir = _exec_child_env(
        harness=executable if executable in known_harnesses else None
    )

    try:
        interactive = _is_interactive(cmd_args)
        if interactive:
            process = subprocess.Popen(cmd_args, env=child_env)
            process.wait()
            exit_code = process.returncode
        else:
            process = subprocess.Popen(
                cmd_args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=child_env,
            )
            buffer: list = []
            stream_meta = {"first_output_at": None, "output_bytes": 0}
            tee_thread = threading.Thread(target=_tee_process, args=(process, buffer, stream_meta))
            tee_thread.start()
            process.wait()
            tee_thread.join()
            exit_code = process.returncode
            output_text = "".join(buffer)
    except FileNotFoundError:
        exit_code = 127
        print(f"  Error: Command '{cmd_args[0]}' not found.")
    except Exception as e:
        exit_code = 1
        print(f"  Error: {e}")
    finally:
        gh_shim_dir.cleanup()
        duration = time.time() - start_time
        print(f"\n  ✓ Execution finished in {duration:.2f}s")

        if extract_tokens:
            token_counts = extract_tokens(output_text, agent=cmd_args[0])
            in_tokens, out_tokens = token_counts
            cache_read_tokens = getattr(token_counts, "cache_read_tokens", 0)
            basis = getattr(token_counts, "basis", "none")
        else:
            in_tokens, out_tokens, cache_read_tokens, basis = 0, 0, 0, "none"

        if not _is_interactive(cmd_args):
            model_version = (
                extract_model_version(output_text, agent=cmd_args[0], cli_args=cmd_args)
                if extract_model_version else "unknown"
            )
            if update_costs:
                cmd_label = " ".join(cmd_args)
                if exit_code != 0 and in_tokens == 0 and out_tokens == 0:
                    cmd_label = "[failed job] " + cmd_label
                update_costs(
                    cmd_label,
                    in_tokens,
                    out_tokens,
                    duration,
                    cache_read_tokens=cache_read_tokens,
                    model_version=model_version,
                    agent=cmd_args[0],
                    basis=basis,
                )
            if in_tokens > 0 or out_tokens > 0:
                from synlynk.costs import api_equivalent_usd
                est_cost = api_equivalent_usd(
                    cmd_args[0], in_tokens, out_tokens, cache_read_tokens,
                    model=model_version,
                )
                load_config_fn = _pkg("load_config")
                fence_config = load_config_fn() if load_config_fn else {}
                if is_fenced_command("exec", fence_config):
                    fence = FenceData(
                        command="exec",
                        kind="actual",
                        in_tokens=in_tokens,
                        out_tokens=out_tokens,
                        cost_usd=est_cost,
                        basis=basis,
                        hints=_fence_hints(),
                    )
                    print(render_task_fence(fence))
                else:
                    print(f"  ⚡ Tokens: {in_tokens:,} in / {out_tokens:,} out  |  est. ${est_cost:.4f}")
            else:
                print(f"  ⚡ Token count unavailable — logged as estimated_tshirt fallback")
        else:
            print("  ⚡ Token count unavailable (interactive mode)")

        if check_costs:
            check_costs()
        if log_telemetry:
            tool_call_count = _pkg("_count_tool_calls", lambda _text: 0)(output_text)
            output_bytes = 0
            first_output_at = None
            output_velocity_bpm = None
            if not _is_interactive(cmd_args):
                output_bytes = len(output_text.encode("utf-8"))
                if output_text:
                    first_output_at = stream_meta.get("first_output_at") if "stream_meta" in locals() else None
                if duration > 0 and output_bytes > 0:
                    output_velocity_bpm = round(output_bytes / (duration / 60.0), 1)
            log_telemetry({
                "type": "exec",
                "schema_version": 1,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "_ts": time.time(),
                "user": get_username() if get_username else "unknown",
                "command": " ".join(cmd_args),
                "duration": round(duration, 2),
                "exit_code": exit_code,
                "in_tokens": in_tokens,
                "out_tokens": out_tokens,
                "first_output_at": first_output_at,
                "tool_call_count": tool_call_count,
                "rescue_agent": None,
                "output_velocity_bpm": output_velocity_bpm,
            })
            # #291: roll exec usage into harness_quotas so stage-2 headroom is live
            refresh_quotas = _pkg("_refresh_agent_quotas_from_telemetry") or _pkg(
                "refresh_agent_quotas_from_telemetry"
            )
            if refresh_quotas:
                try:
                    refresh_quotas()
                except Exception:
                    pass
        _print_pending_nudges()
        if check_sentinels:
            check_sentinels(output_text=output_text, exit_code=exit_code, cmd=" ".join(cmd_args))
        if check_drift:
            check_drift()
        if watch_daemon_cls is not None:
            daemon = watch_daemon_cls()
            if set_state:
                set_state("watching" if daemon._is_running() else "stopped")

    from synlynk.quota_capture import note_exec_return
    return note_exec_return(cmd_args, exit_code)
