"""Durable autonomy tick: the PR-flow pass, run from the daemon wake cycle.

Until now the tick -- check open PRs, dispatch a cross-harness review once CI
is green, report status -- lived in a session-only cron that expired after
seven days. This module is the same pass with no session attached, hooked
into the daemon's existing MAINTAINER/TPM wake cycle (GA autonomy ladder T8).

Design constraints, each pinned by a test in ``tests/test_daemon_tick.py``:

* **Opt-in.** Disabled unless ``.synlynk/config.json`` sets
  ``daemon_tick.enabled``.
* **Observe first.** ``mode`` defaults to ``observe``: the cycle classifies
  every open PR and records what it *would* do, touching nothing. ``act`` has
  to be written into config explicitly; an unrecognised mode falls back to
  observe rather than failing open.
* **Role tokens only.** The one GitHub write the tick performs (dispatching a
  review) goes through ``synlynk gh --role <role>`` /
  ``synlynk dispatch --as-agent <role>`` with
  ``SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=0``. The tick never touches a personal
  token.
* **No autonomous merges or branch updates.** The tick classifies a PR as
  ``update_branch``, ``merge`` or ``escalate`` and reports that classification,
  but never performs the write itself -- updating a BEHIND branch and merging
  stay with the qa/dev role flow (``synlynk pr check`` /
  ``synlynk policy check-merge``), which re-checks the gates at the moment it
  actually acts. The tick is a scheduler and reporter for that flow, not a
  second path around it.
* **Cost-capped, fail closed.** The only spending action (dispatching a
  review) is held behind both a per-job and a per-day cap read from config.
  When the day's recorded spend cannot be read at all (missing view, SQLite
  error), the tick treats that as "cannot prove there's room" and refuses to
  dispatch rather than defaulting to zero spent. Within one cycle, every
  review already dispatched (or about to be) counts against the same day's
  cap before the next candidate is evaluated.
* **Idempotent across restarts.** State lives in ``sweep_runs``, not in
  memory: both the inter-cycle interval and the "did I already do this to
  this head SHA" check are derived from the ledger, so a daemon restart
  cannot replay an action.
* **Auditable.** Every cycle writes exactly one ``sweep_runs`` row under role
  ``tick`` carrying the full planned/applied list as findings.
"""

from __future__ import annotations

import json
import os
import subprocess
import uuid
from datetime import datetime, timezone

TICK_ROLE = "tick"


class CostUnavailableError(Exception):
    """Raised when today's recorded spend cannot be read at all.

    A query failure (missing ``cost_entries_effective`` view, locked/corrupt
    database) must never be read as "nothing spent today" -- that would turn
    an outage into unlimited autonomous spend. Callers must fail closed.
    """


MODE_OBSERVE = "observe"
MODE_ACT = "act"
_MODES = (MODE_OBSERVE, MODE_ACT)

#: Actions the tick itself performs (everything else is reported only --
#: `update_branch` and `merge` stay with the qa/dev role flow).
_EFFECTFUL = ("dispatch_review",)
#: Actions whose cost must clear the caps before they run.
_SPENDING = ("dispatch_review",)

#: Labels that hand a PR back to a human; the tick leaves those alone.
HOLD_LABELS = frozenset({"hold", "parked", "held", "needs-user-review",
                         "keep-open", "security", "do-not-merge"})

DEFAULT_TICK_CONFIG = {
    "enabled": False,
    "mode": MODE_OBSERVE,
    "gh_role": "qa",
    "review_role": "qa",
    "max_cost_per_job_usd": 3.0,
    "max_cost_per_day_usd": 60.0,
    "review_cost_estimate_usd": 1.0,
    "min_interval_seconds": 900,
    "max_update_cycles": 2,
    "max_prs_per_cycle": 10,
    "ledger_lookback": 200,
}

# Injected in tests; nothing in this module shells out any other way.
_gh_runner = subprocess.run
_dispatch_runner = subprocess.run


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------


def load_tick_config(config: dict | None = None) -> dict:
    """Merge a workspace's ``daemon_tick`` block over the fail-closed defaults.

    Anything missing, mistyped or unrecognised resolves to the default, so a
    malformed config can only ever make the tick quieter, never louder.
    """
    merged = dict(DEFAULT_TICK_CONFIG)
    block = (config or {}).get("daemon_tick")
    if not isinstance(block, dict):
        return merged

    for key, default in DEFAULT_TICK_CONFIG.items():
        if key not in block:
            continue
        value = block[key]
        try:
            if isinstance(default, bool):
                merged[key] = bool(value)
            elif isinstance(default, int) and not isinstance(default, bool):
                merged[key] = int(value)
            elif isinstance(default, float):
                merged[key] = float(value)
            else:
                merged[key] = str(value)
        except (TypeError, ValueError):
            merged[key] = default

    if merged["mode"] not in _MODES:
        merged["mode"] = MODE_OBSERVE
    return merged


def _load_workspace_config(repo_root: str = ".") -> dict:
    path = os.path.join(repo_root, ".synlynk", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


# ---------------------------------------------------------------------------
# classification (pure)
# ---------------------------------------------------------------------------


def classify_pr(pr: dict, *, update_cycles: int = 0, max_update_cycles: int = 2) -> str:
    """Return the single action the tick would take on one PR snapshot.

    Mode is deliberately not an input: a cycle classifies the same way whether
    it will act or only report, so the observe-mode record is an honest
    preview of what act mode would do.
    """
    if pr.get("isDraft"):
        return "skip"
    if HOLD_LABELS.intersection(str(label).lower() for label in pr.get("labels") or []):
        return "skip"

    if str(pr.get("mergeStateStatus") or "").upper() in {"BEHIND", "DIRTY"}:
        # The retry guard: at most `max_update_cycles` update-branch passes
        # before a human has to look at it.
        return "escalate" if update_cycles >= max_update_cycles else "update_branch"

    ci = str(pr.get("ci") or "").upper()
    if ci == "FAILURE":
        return "report_ci_failure"
    if ci != "SUCCESS":
        return "wait_ci"

    if not pr.get("approved"):
        return "dispatch_review"
    if str(pr.get("mergeStateStatus") or "").upper() == "CLEAN":
        return "merge"
    return "skip"


# ---------------------------------------------------------------------------
# GitHub reads (role token, read-only)
# ---------------------------------------------------------------------------

_PR_FIELDS = "number,headRefOid,mergeStateStatus,isDraft,labels,reviewDecision,statusCheckRollup"


def _ci_state(rollup) -> str:
    """Collapse a statusCheckRollup into SUCCESS / FAILURE / PENDING."""
    if not rollup:
        return "PENDING"
    states = []
    for check in rollup:
        if not isinstance(check, dict):
            continue
        states.append(str(check.get("conclusion") or check.get("state") or "").upper())
    if any(state in {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED"}
           for state in states):
        return "FAILURE"
    if any(state in {"", "PENDING", "IN_PROGRESS", "QUEUED", "EXPECTED"} for state in states):
        return "PENDING"
    return "SUCCESS"


def list_open_prs(*, repo: str, role: str, limit: int = 10) -> list[dict]:
    """Read open PRs for `repo` through the role App token."""
    result = _gh(
        ["pr", "list", "--repo", repo, "--state", "open",
         "--limit", str(limit), "--json", _PR_FIELDS],
        role=role,
    )
    if result.returncode != 0:
        return []
    try:
        raw = json.loads(result.stdout or "[]")
    except ValueError:
        return []

    snapshots = []
    for item in raw:
        snapshots.append({
            "number": item.get("number"),
            "headRefOid": item.get("headRefOid"),
            "mergeStateStatus": item.get("mergeStateStatus"),
            "ci": _ci_state(item.get("statusCheckRollup")),
            "approved": str(item.get("reviewDecision") or "").upper() == "APPROVED",
            "isDraft": bool(item.get("isDraft")),
            "labels": [label.get("name") for label in (item.get("labels") or [])
                       if isinstance(label, dict)],
        })
    return snapshots


def _gh(args: list, *, role: str):
    """Run one `gh` call under the role App token, never host auth."""
    env = dict(os.environ)
    env["SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH"] = "0"
    return _gh_runner(
        ["synlynk", "gh", "--role", role, "--", *args],
        capture_output=True, text=True, timeout=60, env=env,
    )


# ---------------------------------------------------------------------------
# gates
# ---------------------------------------------------------------------------


def _today(now: float | None = None) -> str:
    moment = datetime.fromtimestamp(now, tz=timezone.utc) if now else datetime.now(timezone.utc)
    return moment.date().isoformat()


def daily_spend_usd(conn, *, today: str | None = None) -> float:
    """Total recorded spend for one UTC day, from `cost_entries_effective`.

    Raises `CostUnavailableError` on any read failure (missing view, SQLite
    error) instead of returning 0.0 -- an unreadable ledger is not evidence
    that nothing was spent, and must not be treated as room to spend more.
    """
    try:
        from synlynk.db_schema import ensure_cost_entries_effective_view

        ensure_cost_entries_effective_view(conn)
        row = conn.execute(
            "SELECT COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective "
            "WHERE session_date = ?",
            (today or _today(),),
        ).fetchone()
    except Exception as exc:
        raise CostUnavailableError(str(exc)) from exc
    return float(row[0] or 0.0) if row else 0.0


def _cost_block(conn, cfg: dict, *, now: float | None, committed_usd: float = 0.0) -> str | None:
    """Return the cap that blocks a spending action, or None when clear.

    `committed_usd` is the estimated cost of spending actions already
    planned-and-cleared earlier in this same cycle, so a second candidate
    cannot pass the daily cap just because the first one's spend has not
    been recorded to the ledger yet.
    """
    estimate = float(cfg["review_cost_estimate_usd"])
    if estimate > float(cfg["max_cost_per_job_usd"]):
        return "per_job_cost_cap"
    try:
        spent = daily_spend_usd(conn, today=_today(now))
    except CostUnavailableError:
        return "cost_unavailable"
    if spent + committed_usd + estimate > float(cfg["max_cost_per_day_usd"]):
        return "daily_cost_cap"
    return None


# ---------------------------------------------------------------------------
# ledger (idempotence across restarts)
# ---------------------------------------------------------------------------


def _ensure_tick_schema(conn) -> None:
    """Make sure the shared sweep ledger and cost table exist."""
    from synlynk.cycle_sla import ensure_sweep_runs_schema

    ensure_sweep_runs_schema(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS cost_entries (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               session_date TEXT NOT NULL,
               total_cost_usd REAL,
               cost_source TEXT NOT NULL
           )"""
    )
    conn.commit()


def _prior_findings(conn, *, limit: int) -> list[dict]:
    """Replay the findings of recent tick cycles from state.db."""
    _ensure_tick_schema(conn)
    rows = conn.execute(
        "SELECT findings FROM sweep_runs WHERE role = ? "
        "ORDER BY started_at DESC, id DESC LIMIT ?",
        (TICK_ROLE, int(limit)),
    ).fetchall()
    history: list[dict] = []
    for row in rows:
        try:
            parsed = json.loads(row[0] or "[]")
        except ValueError:
            continue
        history.extend(entry for entry in parsed if isinstance(entry, dict))
    return history


def _last_cycle_started_at(conn) -> float | None:
    _ensure_tick_schema(conn)
    row = conn.execute(
        "SELECT started_at FROM sweep_runs WHERE role = ? "
        "ORDER BY started_at DESC, id DESC LIMIT 1",
        (TICK_ROLE,),
    ).fetchone()
    if not row or not row[0]:
        return None
    try:
        return datetime.fromisoformat(str(row[0])).timestamp()
    except ValueError:
        return None


def _applied(history: list[dict]) -> list[dict]:
    return [entry for entry in history if entry.get("applied")]


def _already_applied(history: list[dict], pr: dict, action: str) -> bool:
    """True when this exact action already ran against this exact head SHA."""
    return any(
        entry.get("pr") == pr.get("number")
        and entry.get("head") == pr.get("headRefOid")
        and entry.get("action") == action
        for entry in _applied(history)
    )


def _update_cycles(history: list[dict], pr: dict) -> int:
    """How many update-branch passes this PR has already had, any head SHA."""
    return sum(
        1 for entry in _applied(history)
        if entry.get("pr") == pr.get("number") and entry.get("action") == "update_branch"
    )


# ---------------------------------------------------------------------------
# effects
# ---------------------------------------------------------------------------


def apply_action(action: str, pr: dict, *, repo: str, cfg: dict) -> bool:
    """Perform one effectful action. Returns whether it succeeded.

    The tick only ever writes one thing: a review dispatch. Updating a
    BEHIND/DIRTY branch and merging are reported (see `classify_pr`) but
    never performed here -- they stay with the qa/dev role flow, which
    re-checks the gates immediately before it acts.
    """
    number = str(pr.get("number"))
    if action == "dispatch_review":
        env = dict(os.environ)
        env["SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH"] = "0"
        result = _dispatch_runner(
            ["synlynk", "dispatch", "--as-agent", cfg["review_role"],
             "--requires-gh-write", "--task",
             f"Review pull request {number} in {repo}: run `synlynk pr check` "
             "and post the review verdict."],
            capture_output=True, text=True, timeout=120, env=env,
        )
        return result.returncode == 0
    return False


# ---------------------------------------------------------------------------
# the cycle
# ---------------------------------------------------------------------------


def run_daemon_tick(*, conn=None, config: dict | None = None, repo_root: str = ".",
                    repo: str | None = None, now: float | None = None) -> dict:
    """Run one tick cycle and leave exactly one audit row behind.

    Returns a summary dict: ``ran``, ``reason`` (when it did not run),
    ``mode``, ``cycle_id``, ``planned`` (every PR with its action and any
    blocking gate) and ``applied`` (the subset that actually happened).
    """
    cfg = load_tick_config(config if config is not None else _load_workspace_config(repo_root))
    if not cfg["enabled"]:
        return {"ran": False, "reason": "disabled", "mode": cfg["mode"],
                "planned": [], "applied": []}

    owns_conn = conn is None
    if owns_conn:
        from synlynk import _get_db

        conn = _get_db()
    try:
        last = _last_cycle_started_at(conn)
        current = now if now is not None else datetime.now(timezone.utc).timestamp()
        if last is not None and current - last < float(cfg["min_interval_seconds"]):
            return {"ran": False, "reason": "interval", "mode": cfg["mode"],
                    "planned": [], "applied": []}
        return _run_cycle(conn, cfg, repo_root=repo_root, repo=repo, now=current)
    finally:
        if owns_conn:
            conn.close()


def _run_cycle(conn, cfg: dict, *, repo_root: str, repo: str | None, now: float) -> dict:
    from synlynk.cycle_sla import sweep_cycle
    from synlynk.gh_shim import _repo_slug

    repo = repo or _repo_slug(os.environ)
    cycle_id = f"tick-{int(now)}-{uuid.uuid4().hex[:8]}"
    mode = cfg["mode"]
    history = _prior_findings(conn, limit=int(cfg["ledger_lookback"]))

    planned: list[dict] = []
    applied: list[dict] = []
    # Estimated spend of every spending action already cleared earlier in
    # this cycle, so a second review dispatch candidate sees the first
    # one's cost even though nothing has hit `cost_entries` yet.
    cycle_committed_usd = 0.0

    with sweep_cycle(
        conn, role=TICK_ROLE, cycle_id=cycle_id, on_error="log",
        sentinel_path=os.path.join(repo_root, ".synlynk", "sentinel.md"),
        now=lambda: now,
    ) as run:
        prs = list_open_prs(repo=repo, role=cfg["gh_role"],
                            limit=int(cfg["max_prs_per_cycle"]))
        run.add_eligible_work(len(prs))

        for pr in prs:
            action = classify_pr(
                pr,
                update_cycles=_update_cycles(history, pr),
                max_update_cycles=int(cfg["max_update_cycles"]),
            )
            entry = {
                "pr": pr.get("number"),
                "head": pr.get("headRefOid"),
                "action": action,
                "mode": mode,
                "applied": False,
                "blocked": None,
            }
            entry["blocked"] = _blocking_gate(conn, cfg, pr, action, history,
                                              now=now, committed_usd=cycle_committed_usd)
            if action in _SPENDING and entry["blocked"] is None:
                cycle_committed_usd += float(cfg["review_cost_estimate_usd"])
            if (mode == MODE_ACT and action in _EFFECTFUL and entry["blocked"] is None
                    and apply_action(action, pr, repo=repo, cfg=cfg)):
                entry["applied"] = True
                applied.append(entry)
                run.add_effects(1)
                # Keep in-cycle history current so a second PR in the same
                # cycle sees this pass's dispatch_review count.
                history.append(entry)
            planned.append(entry)

        run.add_findings(planned)

    return {"ran": True, "reason": None, "mode": mode, "cycle_id": cycle_id,
            "planned": planned, "applied": applied}


def _blocking_gate(conn, cfg: dict, pr: dict, action: str, history: list[dict], *,
                   now: float, committed_usd: float = 0.0) -> str | None:
    """Name the gate that stops this action, or None when it is clear.

    Evaluated in observe mode too, so the audit record shows not just what the
    tick wanted to do but what would have stopped it.
    """
    if action not in _EFFECTFUL:
        return None
    if _already_applied(history, pr, action):
        return "already_applied"
    if action in _SPENDING:
        cost_block = _cost_block(conn, cfg, now=now, committed_usd=committed_usd)
        if cost_block:
            return cost_block
    return None


# ---------------------------------------------------------------------------
# daemon hook
# ---------------------------------------------------------------------------


def tick_wake_hook(repo_root: str = ".") -> dict:
    """Thin, never-raising entry point for the daemon's wake cycle.

    The tick is one step among several in ``_autonomous_tick``; a failure here
    must not cost the cycle its other steps or its SRE heartbeat, so the
    failure is recorded by ``sweep_cycle`` (``on_error="log"``) and reported
    back as a summary rather than raised.
    """
    try:
        return run_daemon_tick(repo_root=repo_root)
    except Exception as exc:  # noqa: BLE001 - reported, never propagated
        return {"ran": False, "reason": f"error: {exc}", "planned": [], "applied": []}
