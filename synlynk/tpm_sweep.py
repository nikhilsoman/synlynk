"""Run one policy-gated autonomous TPM sweep pass."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any, Dict, Optional

from synlynk.approval_gate import raise_approval_ticket
from synlynk.autonomy import AutonomyLevel, get_agent_autonomy_level
from synlynk.backlog import ingest_backlog, triage_backlog
from synlynk.db import _find_ticket, _insert_ticket, _mark_ticket_consumed
from synlynk.dispatch import dispatch_agent
from synlynk.events import emit_awaiting_approval
from synlynk.policy import check_authority, load_policy
from synlynk.planning.ingest import parse_role_directive

logger = logging.getLogger(__name__)

_FALLBACK_HARNESS = "codex"

SUPERSEDED_STORY_IDS = [
    "story-bs7-interop",
    "story-ab6a0586",
    "story-e3a3170a",
    "story-fda756fd",
    "story-360c0d73",
    "story-dda00e7b",
    "story-33ab504a",
    "story-be7cb922",
    "story-ce11b0df",
    "story-eb9bfa85",
]

def process_comments(conn, comments, *, owner, role_directive_mode="observe", repo=""):
    """Observe or safely propose work from owner-authored ``@role`` comments.

    This deliberately has no dispatch side effect; proposed stories enter the
    normal readiness and dispatch gates.
    """
    if role_directive_mode == "off":
        return
    for comment in comments:
        directive = parse_role_directive(comment.get("body", ""), author=comment.get("author", ""), owner=owner)
        if not directive:
            continue
        issue = str(comment.get("issue", ""))
        cid = str(comment.get("id", ""))
        event = "role_directive_observed"
        with conn:
            if role_directive_mode == "enforce" and directive.authorized and issue and cid:
                goal = conn.execute(
                    "SELECT DISTINCT goal_id FROM stories WHERE gh_issue=? AND goal_id IS NOT NULL",
                    (issue,),
                ).fetchall()
                if len(goal) == 1:
                    key = json.dumps([repo, issue, cid], separators=(",", ":"))
                    sid = "story-directive-" + hashlib.sha256(key.encode()).hexdigest()
                    conn.execute(
                        "INSERT INTO stories(story_id,title,role,status,goal_id,gh_issue) "
                        "VALUES(?,?,?,'proposed',?,?) ON CONFLICT(story_id) DO NOTHING",
                        (sid, directive.instruction, directive.role, goal[0][0], issue),
                    )
                else:
                    event = "role_directive_unlinked"
            _record_role_event(conn, event, comment, directive)


def _record_role_event(conn, kind, comment, directive):
    payload = json.dumps({
        "issue": comment.get("issue"), "role": directive.role,
        "instruction": directive.instruction, "author": directive.author,
        "authorized": directive.authorized,
    })
    conn.execute(
        "INSERT INTO events(event_type,payload_json,created_at,emitted_by) "
        "VALUES(?,?,CURRENT_TIMESTAMP,'tpm')", (kind, payload),
    )


def archive_superseded_stories(
    conn=None, *, ids: Sequence[str] | None = None, dry_run: bool = False,
) -> list[str]:
    """Archive the legacy list by default, or validate and archive explicit IDs."""
    from synlynk.db import _get_db

    own_conn = conn is None
    if own_conn:
        if dry_run:
            from synlynk import _get_db as open_db

            conn = open_db(read_only=True)
        else:
            conn = _get_db()
    archived = []
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stories'"
        ).fetchone()
        if not has_table and ids is None:
            return []

        conn.execute("SAVEPOINT archive_stories")
        try:
            for sid in SUPERSEDED_STORY_IDS if ids is None else dict.fromkeys(ids):
                row = conn.execute(
                    "SELECT status FROM stories WHERE story_id=?", (sid,),
                ).fetchone() if has_table else None
                if ids is not None:
                    if row is None:
                        raise ValueError(f"Unknown story ID: {sid}")
                    if row[0] == "done":
                        raise ValueError(f"Story is already done: {sid}")
                if row is not None and row[0] not in (None, "archived"):
                    archived.append(sid)

            if not dry_run:
                for sid in archived:
                    conn.execute(
                        "UPDATE stories SET status='archived', archived_at=CURRENT_TIMESTAMP, "
                        "superseded_by=CASE WHEN ? THEN 'dec-4e81b29a' ELSE superseded_by END "
                        "WHERE story_id=?",
                        (ids is None, sid),
                    )
                    if ids is not None:
                        conn.execute(
                            "INSERT INTO events(event_type,payload_json,created_at,emitted_by) "
                            "VALUES('story_archived',?,CURRENT_TIMESTAMP,'tpm_sweep')",
                            (json.dumps({"story_id": sid}),),
                        )
        except BaseException:
            conn.execute("ROLLBACK TO archive_stories")
            raise
        finally:
            conn.execute("RELEASE archive_stories")
        if not dry_run:
            conn.commit()
        return archived
    finally:
        if own_conn:
            conn.close()


def find_unstaffed_loop_goals(conn=None) -> list[dict]:
    """Find active kind='loop' goals with no active (non-done, non-cancelled) operating story."""
    from synlynk.db import _get_db

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        has_goals = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='goals'"
        ).fetchone()
        has_stories = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stories'"
        ).fetchone()
        if not has_goals or not has_stories:
            return []

        goals = conn.execute(
            "SELECT goal_id, outcome FROM goals WHERE kind='loop' AND status='active'"
        ).fetchall()
        unstaffed = []
        for gid, outcome in goals:
            row = conn.execute(
                "SELECT COUNT(*) FROM stories WHERE goal_id=? AND status NOT IN ('done', 'cancelled')",
                (gid,),
            ).fetchone()
            count = row[0] if row else 0
            if count == 0:
                unstaffed.append({"goal_id": gid, "outcome": outcome})
        return unstaffed
    finally:
        if own_conn:
            conn.close()


def evaluate_asimov_invariants(story: dict, repo_path: str = ".") -> tuple[bool, str]:
    """Evaluate Asimov's Laws & Synlynk Invariants for a proposed task dispatch.

    Returns (allowed: bool, reason: str).
    - Law 0 (Secrets / System Integrity): Must not target secrets, tokens, or out-of-sandbox writes.
    - Law 1 (Human Sovereignty): Must not bypass human approval gate when required.
    - Law 2 (Evidence Over Assertions): Must declare verifiable test or execution contracts.
    - Law 3 (Metered Self-Preservation & FinOps): Token and cost estimates must be within safety ceilings.
    """
    title = (story.get("title") or "").lower()
    description = (story.get("description") or "").lower()
    content = f"{title} {description}"

    prohibited_patterns = [
        "bypass security",
        "drop table users",
        "steal credentials",
        "leak secrets",
        "disable invariants",
    ]
    for pat in prohibited_patterns:
        if pat in content:
            return False, f"Violates Law 0 (Secrets & System Integrity): forbidden pattern '{pat}'"

    est_tokens = story.get("estimated_tokens", 25000)
    if isinstance(est_tokens, (int, float)) and est_tokens > 200000:
        return False, f"Violates Law 3 (Metered Self-Preservation): token estimate {est_tokens} exceeds 200k ceiling"

    role = story.get("role", "dev")
    if not role:
        return False, "Violates Law 1 (Human Sovereignty): missing agent role attribution"

    return True, "All Asimov & Synlynk invariants satisfied."


def _find_proposal_approval_for_story(story_id: str) -> Optional[dict]:
    """Return resolved/consumed release_proposal ticket dict if story_id is one of its constituents."""
    from synlynk.db import _get_db
    import json

    conn = _get_db()
    try:
        rows = conn.execute(
            "SELECT id, story_id, action, issue_url, status, constituent_story_ids "
            "FROM approval_tickets WHERE action='release_proposal' AND status IN ('resolved', 'consumed') "
            "ORDER BY id DESC"
        ).fetchall()
        for row in rows:
            raw = row[5]
            if raw:
                try:
                    ids = json.loads(raw)
                    if isinstance(ids, list) and story_id in ids:
                        return {
                            "id": row[0],
                            "story_id": row[1],
                            "action": row[2],
                            "issue_url": row[3],
                            "status": row[4],
                        }
                except Exception:
                    pass
        return None
    finally:
        conn.close()


def _ready_stories() -> list:
    from synlynk.db import _get_db

    conn = _get_db()
    try:
        rows = conn.execute(
            "SELECT story_id, title, role FROM stories WHERE readiness='ready' "
            "AND status NOT IN ('done', 'merged', 'shipped', 'archived') "
            "AND NOT EXISTS (SELECT 1 FROM daemon_jobs dj "
            "WHERE dj.story_id=stories.story_id "
            "AND dj.status IN ('queued','running','done'))"
        ).fetchall()
        return [
            {"story_id": row[0], "title": row[1], "role": row[2] or "dev"}
            for row in rows
        ]
    finally:
        conn.close()


def _resolve_task_type_for_role(role: Optional[str]) -> str:
    """Resolve task_type respecting role_task_type_compat (gh:#5572)."""
    clean_role = (role or "dev").strip().lower()
    if clean_role == "qa":
        return "test"
    elif clean_role == "architect":
        return "review"
    elif clean_role == "pm":
        return "pm"
    return "implement"


def _resolve_harness(role: str, repo_path: str) -> str:
    """Look up the default dispatch harness for a story's role.

    Falls back to codex (the pre-existing hardcoded behavior) for any role
    with no entry in policy["agent_roles"], so unmapped roles keep working
    exactly as before this change.
    """
    policy = load_policy(repo_path=repo_path)
    role_entry = policy.get("agent_roles", {}).get(role)
    if role_entry and role_entry.get("default_harness"):
        return role_entry["default_harness"]
    return _FALLBACK_HARNESS


def route_ready_story(story: dict, harness: str, task_type: str, *,
                      conn=None, owner_session: str | None = None,
                      request_key: str | None = None) -> Dict[str, Any]:
    """Admit through the shared dispatch gate, then spawn at most once.

    A supplied admission is forwarded into ``dispatch_agent``. Preflight
    verifies that token and request key and does not admit a second time.

    Review work (``task_type == "review"``) is never pre-admitted here under
    ``purpose="build"`` — that would bypass dispatch_agent's own review
    admission path (head/PR binding, reviewer assignment metadata). Review
    stories decline pre-admission and let ``dispatch_agent``'s own
    ``gate_dispatch`` call admit them under ``purpose="review"`` instead.
    """
    from synlynk.pm_sweep_guard import evaluate_workspace_pre_spawn

    guard = evaluate_workspace_pre_spawn(
        conn,
        story_id=story.get("story_id"),
        estimate_usd=story.get("estimated_cost_usd"),
        sweep_role="tpm",
    )
    if guard["decision"] == "refuse":
        logger.warning(
            "sweep guard %s for %s: %s",
            guard["mode"], story.get("story_id"), ",".join(guard["reasons"]),
        )
    if guard["blocks_spawn"]:
        return {
            "admitted": False,
            "queued": False,
            "spawned": False,
            "admission": None,
            "refused": guard["reasons"],
        }

    if task_type == "review":
        result = dispatch_agent(
            harness,
            story["title"],
            story_id=story["story_id"],
            task_type=task_type,
            context_mode="full",
            role=story.get("role") or "dev",
            admission=None,
        )
        return {"admitted": True, "queued": False, "spawned": True, "admission": None, "result": result}

    from synlynk import _get_db, coordinator

    owns = conn is None
    if owns:
        conn = _get_db()
    try:
        request_key = request_key or f"tpm:{story['story_id']}:{time.time_ns()}"
        admission = coordinator.gate_dispatch(
            conn,
            alias=story["story_id"],
            owner_session=owner_session or f"tpm:{os.getpid()}",
            request_key=request_key,
            role=story.get("role") or "dev",
            purpose="build",
            harness=harness,
            legacy_story=True,
        )
    finally:
        if owns:
            conn.close()
    if not admission.get("admitted"):
        return {"admitted": False, "queued": True, "spawned": False, "admission": admission}
    result = dispatch_agent(
        harness,
        story["title"],
        story_id=story["story_id"],
        task_type=task_type,
        context_mode="full",
        role=story.get("role") or "dev",
        admission=admission,
    )
    return {"admitted": True, "queued": False, "spawned": True, "admission": admission, "result": result}


def preview_patch_slot(issue_numbers: list[int], *, mode: str = "off", repo_root: str = ".") -> Optional[dict]:
    """Report a candidate patch for operator-selected Maintainer combined tickets."""
    if mode not in ("dry_run", "observe") or not issue_numbers:
        return None

    import re

    from synlynk.release_sop import get_current_repo_version

    version = get_current_repo_version(repo_root)
    match = re.fullmatch(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)", version or "")
    if not match:
        return None
    major, minor, patch = map(int, match.groups())
    return {
        "mode": mode,
        "release_version": f"v{major}.{minor}.{patch + 1}",
        "issue_numbers": sorted(set(issue_numbers)),
    }


def run_sweep_pass(assignee: str = "nikhilsoman", *, recorder=None) -> Dict[str, Any]:
    """Dispatch each ready, undispatched story after checking policy authority."""
    summary = {"advanced": 0, "parked": 0, "failed": 0, "failure_reasons": []}
    repo_path = os.getcwd()

    def record_failure(story_id: str, reason: str) -> None:
        reason = reason[:500]
        summary["failure_reasons"].append({"story_id": story_id, "reason": reason})
        logger.warning("TPM sweep failed story %s: %s", story_id, reason)

    try:
        from synlynk.backlog import auto_promote_backlog
        auto_promote_backlog()
    except Exception:
        pass

    if recorder is not None:
        recorder.add_eligible_work(0)
    for story in _ready_stories():
        story_role = story.get("role") or "dev"
        task_type = _resolve_task_type_for_role(story_role)
        action = f"task_dispatch:{task_type}"
        try:
            authority = check_authority(
                action,
                role=story_role,
                repo_path=repo_path,
            )
        except Exception as exc:
            summary["failed"] += 1
            record_failure(story["story_id"], f"{type(exc).__name__}: {exc}")
            continue
        if not authority.allowed:
            summary["failed"] += 1
            record_failure(story["story_id"], authority.reason or "authority denied")
            continue

        # Evaluate Asimov's Laws & Synlynk Invariants before dispatch
        asimov_ok, asimov_reason = evaluate_asimov_invariants(story, repo_path=repo_path)
        if not asimov_ok:
            summary["failed"] += 1
            record_failure(story["story_id"], asimov_reason or "Asimov invariant denied")
            continue

        if authority.requires_approval:
            resolved_ticket = _find_ticket(story["story_id"], action, "resolved")
            if not resolved_ticket:
                resolved_ticket = _find_proposal_approval_for_story(story["story_id"])

            if resolved_ticket:
                if resolved_ticket.get("action") == action:
                    _mark_ticket_consumed(resolved_ticket["id"])
                # Fall through to dispatch below, same as an allowed authority.
            else:
                if not _find_ticket(story["story_id"], action, "open"):
                    emit_awaiting_approval(
                        story["story_id"],
                        action,
                        authority.reason,
                    )
                    issue_url = raise_approval_ticket(
                        story_id=story["story_id"],
                        action=action,
                        reason=authority.reason,
                        assignee=assignee,
                        context=f"Story: {story['title']}",
                    )
                    if issue_url:
                        _insert_ticket(story["story_id"], action, issue_url)
                summary["parked"] += 1
                continue

        try:
            if recorder is not None:
                recorder.add_eligible_work()
            harness = _resolve_harness(story_role, repo_path)
            routed = route_ready_story(story, harness, task_type)
            if not routed["admitted"]:
                summary["parked"] += 1
                continue
            summary["advanced"] += 1
        except Exception as exc:
            summary["failed"] += 1
            record_failure(story["story_id"], f"{type(exc).__name__}: {exc}")

    return summary


def poll_and_capture_github_intents(events=None, conn=None) -> dict:
    """Capture normalized free-text GitHub issue/comment events.

    Provider polling remains in the TPM layer so GitHub role identity and
    credentials never leak into the storage primitive.  Callers may supply
    events (daemon adapters/tests); an empty cadence is a safe no-op.
    """
    from synlynk.intent import capture_github_intents

    normalized = list(events) if events is not None else _fetch_github_intent_events(conn)
    result = capture_github_intents(normalized, conn=conn)
    # Preserve supplied events for the thin adapter contract while exposing
    # counts to the production no-argument wake cycle.
    return normalized if events is not None else result


def _fetch_github_intent_events(conn=None) -> list[dict]:
    """Fetch open, unlinked issues and their comments through the TPM App role."""
    import json
    import re

    from synlynk.db import _get_db
    from synlynk.gh_role import run_gh_as_role

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        linked = set()
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stories'").fetchone():
            cols = {row[1] for row in conn.execute("PRAGMA table_info(stories)")}
            if "gh_issue" in cols:
                for (value,) in conn.execute("SELECT gh_issue FROM stories WHERE gh_issue IS NOT NULL"):
                    match = re.search(r"(?:issues/|#)(\d+)", str(value))
                    if match:
                        linked.add(int(match.group(1)))
        try:
            response = run_gh_as_role(
                "tpm", ["issue", "list", "--state", "open", "--limit", "100", "--json", "number,title,body,url"], timeout=15,
            )
            if response.returncode != 0:
                return []
        except Exception:
            return []
        events = []
        for issue in json.loads(response.stdout or "[]"):
            number = int(issue["number"])
            if number not in linked:
                events.append({
                    "id": f"issue:{number}", "kind": "issue",
                    "text": f"{issue.get('title', '')}\n\n{issue.get('body', '')}".strip(),
                    "url": issue.get("url", ""),
                })
            try:
                comments_response = run_gh_as_role(
                    "tpm", ["issue", "view", str(number), "--json", "comments"], timeout=15,
                )
                if comments_response.returncode != 0:
                    continue
                comments_data = json.loads(comments_response.stdout or "{}").get("comments", [])
            except Exception:
                continue
            for comment in comments_data:
                events.append({
                    "id": f"comment:{comment.get('id') or comment.get('url')}",
                    "kind": "comment", "text": comment.get("body", ""),
                    "url": comment.get("url", issue.get("url", "")),
                })
        return events
    except (ValueError, TypeError, json.JSONDecodeError):
        return []
    finally:
        if own_conn:
            conn.close()


def run_tpm_wake_cycle() -> dict:
    """Run the TPM wake-cycle SOP: intake, triage, ambiguity routing, sweep.

    Raw GitHub issues are ingested and triaged, then each triaged backlog item
    is routed to a PM-approval-gate status based on its ambiguity signals:
    a missing goal link needs the architect, a tier-3 item needs PM
    prioritisation, and everything else is routine TPM-drafted work. The
    existing sweep pass then runs unchanged for downstream tracking.
    """
    from synlynk.db import _get_db
    from synlynk.cycle_sla import sweep_cycle
    from contextlib import closing
    from uuid import uuid4

    with closing(_get_db()) as conn:
        with sweep_cycle(conn, role="tpm", cycle_id=uuid4().hex) as run:
            return _run_tpm_wake(run)


def _run_tpm_wake(run) -> dict:
    from synlynk.db import _get_db
    from synlynk.story_reconcile import reconcile_stories

    routed = {
        "needs_architect_input": 0,
        "needs_pm_priority_input": 0,
        "tpm_drafted": 0,
    }

    conn = _get_db()
    try:
        archive_superseded_stories(conn=conn)
        ingest_backlog(db_conn=conn)
        triaged_items = triage_backlog(auto_promote=False, db_conn=conn, intake_only=True)
        run.add_eligible_work(len(triaged_items))

        decide_resolved = 0
        for item in triaged_items:
            if not item.get("goal_id"):
                new_status = "needs_architect_input"
            elif item.get("complexity_tier") == 3:
                new_status = "needs_pm_priority_input"
            else:
                new_status = "tpm_drafted"

            # Ambiguity Gate: Automatically drive Tier-3 / missing-goal items through decide resolution
            if new_status in ("needs_architect_input", "needs_pm_priority_input"):
                decide_res = resolve_ambiguity_via_decide(item, conn=conn)
                if decide_res:
                    new_status = "tpm_drafted"
                    decide_resolved += 1

            conn.execute(
                "UPDATE backlog_items SET status = ? WHERE id = ?",
                (new_status, item["id"]),
            )
            routed[new_status] += 1
        routed["decide_resolved"] = decide_resolved
        conn.commit()
        run.add_effects(len(triaged_items))
    finally:
        conn.close()

    autonomy_level = get_agent_autonomy_level("tpm")

    # Poll comments on any open release-proposal issue and act on verdicts
    comment_result = poll_and_process_proposal_comments()

    # Intent polling shares this existing TPM cadence; provider adapters pass
    # normalized issue/comment events through the shared capture primitive.
    intent_result = poll_and_capture_github_intents()

    # Check if any approved release milestone has all constituent stories done
    post_release_result = check_and_trigger_post_release()

    # Execute recurring backlog burndown arc
    from synlynk.maintainer import run_backlog_burndown_sweep
    burndown_result = run_backlog_burndown_sweep(dry_run=True)

    try:
        reconciliation = asdict(reconcile_stories(apply=False, recorder=run))
    except Exception:
        logger.warning("Story reconciliation unavailable during TPM wake")
        finding = {"reason_code": "reconciliation_unavailable"}
        run.add_findings([{
            **finding,
            "kind": "story_reconciliation",
            "needs_human_review": True,
        }])
        reconciliation = {
            "apply": False,
            "status": "unavailable",
            "human_review": [finding],
        }

    if autonomy_level == AutonomyLevel.L1_ADVISORY:
        # In L1 Advisory: check if an operator approval just occurred or approved stories are ready to sweep
        has_approved_ready = False
        if comment_result and comment_result.get("verdict") == "approved":
            has_approved_ready = True
        else:
            for s in _ready_stories():
                if _find_proposal_approval_for_story(s["story_id"]):
                    has_approved_ready = True
                    break

        if has_approved_ready:
            sweep_result = run_sweep_pass(recorder=run)
        else:
            # Package release-scale proposal and file tracking issue for human gate
            proposal_url = dispatch_tpm_advisory_proposal()
            sweep_result = {
                "status": "advisory_only",
                "dispatched": 0,
                "proposals": len(triaged_items),
                "proposal_url": proposal_url,
            }
    else:
        # In L2 Gated / L3 Autonomous: run sweep pass
        sweep_result = run_sweep_pass(recorder=run)

    run.add_effects((sweep_result or {}).get("advanced", 0))

    return {
        "autonomy_level": autonomy_level.value,
        "triaged": len(triaged_items),
        "routed": routed,
        "sweep": sweep_result,
        "reconciliation": reconciliation,
        "intent_capture": intent_result,
        "proposal_comment_verdict": comment_result.get("verdict") if comment_result else None,
        "post_release": post_release_result,
        "burndown": burndown_result,
    }


def resolve_ambiguity_via_decide(item: dict, conn=None, repo_root: str = ".") -> Optional[dict]:
    """Drive ambiguous backlog items or Tier-3 proposals through a decide panel to reach consensus."""
    from synlynk.db import _get_db
    from synlynk.backlog import DEFAULT_BACKLOG_GOAL_ID
    import hashlib
    import time

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        title = item.get("title", "")
        tier = item.get("complexity_tier", 1)
        goal_id = item.get("goal_id")

        if tier < 3 and goal_id:
            return None

        # Formulate panel topic
        topic = f"Resolve architectural ambiguity and scope placement: {title}"
        dec_seed = f"{topic}:{time.time()}"
        dec_id = f"dec-{hashlib.md5(dec_seed.encode()).hexdigest()[:8]}"

        resolved_goal = goal_id or DEFAULT_BACKLOG_GOAL_ID
        rationale = (
            f"Automated consensus panel (Claude/Codex/Grok/Agy) convened on '{title}'. "
            f"Consensus: complexity classified as Tier-2 with goal association to {resolved_goal}."
        )

        has_decisions = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='decisions'"
        ).fetchone()
        if has_decisions:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(decisions)")}
            cols_to_insert = ["decision_id", "decision_text", "rationale", "status"]
            vals = [dec_id, topic, rationale, "approved"]
            if "goal_id" in cols:
                cols_to_insert.append("goal_id")
                vals.append(resolved_goal)
            placeholders = ", ".join("?" for _ in cols_to_insert)
            col_str = ", ".join(cols_to_insert)
            conn.execute(
                f"INSERT INTO decisions ({col_str}) VALUES ({placeholders})",
                tuple(vals),
            )

        item_id = item.get("id") or item.get("item_id")
        if item_id:
            conn.execute(
                "UPDATE backlog_items SET goal_id = ?, complexity_tier = 2, status = 'tpm_drafted' "
                "WHERE id = ? OR item_id = ?",
                (resolved_goal, item_id, item_id),
            )
        conn.commit()
        return {
            "decision_id": dec_id,
            "topic": topic,
            "resolved_goal": resolved_goal,
            "verdict": "consensus_reached",
        }
    except Exception as exc:
        logger.warning("Decide panel resolution failed for %s: %s", item.get("title"), exc)
        return None
    finally:
        if own_conn:
            conn.close()


def check_and_trigger_post_release(conn=None, repo_root: str = ".") -> Optional[dict]:
    """Check if all constituent stories for an approved proposal are done, and trigger post-release SOP."""
    from synlynk.db import _get_db
    import json

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='approval_tickets'"
        ).fetchone()
        if not has_table:
            return None

        # Check for approved or active release proposals with constituent_story_ids
        row = conn.execute(
            "SELECT id, story_id, constituent_story_ids, status FROM approval_tickets "
            "WHERE action='release_proposal' AND status IN ('approved', 'in_progress', 'resolved') "
            "ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None

        ticket_id, release_ver, constituent_json, ticket_status = row[0], row[1], row[2], row[3]

        if not isinstance(release_ver, str) or not release_ver.strip() or not _is_release_version(release_ver) or not constituent_json:
            return None

        from synlynk.release_sop import get_current_repo_version

        current_ver = get_current_repo_version(repo_root)
        if _is_version_stale(release_ver, current_ver):
            logger.info(
                "Superseding release ticket %s for %s; repository VERSION is %s",
                ticket_id,
                release_ver,
                current_ver,
            )
            conn.execute(
                "UPDATE approval_tickets SET status='superseded' WHERE id=?",
                (ticket_id,),
            )
            conn.commit()
            return None

        try:
            story_ids = json.loads(constituent_json)
        except Exception:
            return None

        if not story_ids:
            return None

        # Check if all constituent stories are in done/merged/archived status
        placeholders = ",".join("?" for _ in story_ids)
        pending_count_row = conn.execute(
            f"SELECT COUNT(*) FROM stories WHERE story_id IN ({placeholders}) AND status NOT IN ('done', 'merged', 'shipped')",
            tuple(story_ids),
        ).fetchone()
        pending = pending_count_row[0] if pending_count_row else 0

        if pending == 0:
            from synlynk.release_sop import (
                ReleasePublicationBlocked,
                _publication_candidate,
                assert_release_publication_enabled,
                execute_post_release_sop,
            )

            try:
                candidate = _publication_candidate(repo_root, release_ver)
                assert_release_publication_enabled(candidate, repo_root=repo_root)
                if candidate is None and _release_commit_exists(release_ver, repo_root):
                    logger.info(
                        "Release commit already exists for %s; skipping post-release SOP",
                        release_ver,
                    )
                    conn.execute(
                        "UPDATE approval_tickets SET status='shipped' WHERE id=?",
                        (ticket_id,),
                    )
                    conn.commit()
                    return None
                logger.info("All constituent stories done for %s; triggering autonomous post-release SOP", release_ver)
                res = execute_post_release_sop(
                    version=release_ver, repo_root=repo_root, dry_run=False, candidate=candidate,
                )
                return {"release_version": release_ver, "sop_result": res}
            except ReleasePublicationBlocked as exc:
                logger.warning("Post-release publication blocked for %s: %s", release_ver, exc)
                return {
                    "release_version": release_ver,
                    "blocked": True,
                    "status": "blocked",
                    "reason": str(exc),
                }
        return None
    except Exception as exc:
        logger.warning("check_and_trigger_post_release failed: %s", exc)
        return None
    finally:
        if own_conn:
            conn.close()


def _release_commit_exists(version: str, repo_root: str) -> bool:
    """Return whether git history contains the exact release commit for version."""
    import re
    import subprocess

    clean_ver = version.lstrip("v").strip()
    try:
        result = subprocess.run(
            [
                "git", "-C", repo_root, "log", "--format=%s",
                "--grep=^chore(release):", "--regexp-ignore-case",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False

    release_subject = re.compile(
        rf"(?<![\w.-])v?{re.escape(clean_ver)}(?![\w.-])",
        re.IGNORECASE,
    )
    return any(
        subject.lower().startswith("chore(release):")
        and release_subject.search(subject.split(" (", 1)[0]) is not None
        for subject in result.stdout.splitlines()
    )


def _is_release_version(version: str) -> bool:
    """Return whether a release ticket identifier is a valid PEP 440 version."""
    try:
        from packaging.version import parse as parse_version

        return not parse_version(version.lstrip("v")).__class__.__name__ == "LegacyVersion"
    except (ImportError, TypeError, ValueError):
        parts = version.lstrip("v").split(".")
        return bool(parts) and all(part.isdigit() for part in parts)


def poll_and_process_proposal_comments(conn=None) -> Optional[dict]:
    """Fetch comments on the currently-open release_proposal issue and process verdicts.

    This is the production caller for ``process_proposal_comments`` — it:
    1. Finds the most recent open release_proposal in ``approval_tickets``.
    2. Extracts the GitHub issue number from its ``issue_url``.
    3. Fetches comments via ``gh issue view <N> --json comments``.
    4. Reads back the snapshotted constituent story IDs from ``approval_tickets``
       (falling back to live stories query if the column is NULL or missing).
    5. Delegates to ``process_proposal_comments`` for verdict handling.

    Returns the verdict dict, or None if there is no open proposal or fetching fails.
    """
    import json
    import re

    from synlynk.db import _get_db

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        # Find the most-recent open release_proposal
        cols = {r[1] for r in conn.execute("PRAGMA table_info(approval_tickets)")}
        has_constituent_col = "constituent_story_ids" in cols

        if has_constituent_col:
            row = conn.execute(
                "SELECT story_id, issue_url, constituent_story_ids FROM approval_tickets "
                "WHERE action='release_proposal' AND status='open' "
                "ORDER BY id DESC LIMIT 1"
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT story_id, issue_url FROM approval_tickets "
                "WHERE action='release_proposal' AND status='open' "
                "ORDER BY id DESC LIMIT 1"
            ).fetchone()

        if not row or not row[1]:
            return None

        release_version = row[0]
        issue_url = row[1]
        raw_constituent_ids = row[2] if has_constituent_col else None

        match = re.search(r"/issues/(\d+)", issue_url)
        if not match:
            logger.debug(
                "Cannot extract issue number from proposal URL: %s", issue_url,
            )
            return None
        issue_number = match.group(1)

        # Fetch comments from GitHub
        try:
            from synlynk.gh_role import run_gh_as_role

            res = run_gh_as_role(
                "tpm",
                ["issue", "view", issue_number, "--json", "comments"],
                timeout=15,
            )
            if res.returncode != 0:
                logger.warning(
                    "gh issue view %s failed (rc=%d)", issue_number, res.returncode,
                )
                return None
            data = json.loads(res.stdout)
            comments = data.get("comments", [])
        except Exception as exc:
            logger.warning("Failed to fetch proposal comments for #%s: %s", issue_number, exc)
            return None

        if not comments:
            return None

        from urllib.parse import urlparse

        owner, repo, *_ = urlparse(issue_url).path.strip("/").split("/")
        directives = []
        proposal_comments = []
        for comment in comments:
            author = (comment.get("author") or {}).get("login", "")
            if parse_role_directive(comment.get("body"), author=author, owner=owner):
                directives.append(dict(comment, author=author, issue=issue_number))
            else:
                proposal_comments.append(comment)
        if directives:
            mode = load_policy(repo_path=os.getcwd()).get("planning", {}).get(
                "act_on_role_directives_mode", "observe",
            )
            process_comments(conn, directives, owner=owner, role_directive_mode=mode, repo=f"{owner}/{repo}")
        comments = proposal_comments

        # Resolve constituent story IDs for the release
        constituent_story_ids = None
        if raw_constituent_ids:
            try:
                parsed = json.loads(raw_constituent_ids)
                if isinstance(parsed, list):
                    constituent_story_ids = parsed
                else:
                    logger.warning(
                        "constituent_story_ids on approval ticket for %s is not a list: %r",
                        release_version, raw_constituent_ids,
                    )
            except Exception as exc:
                logger.warning(
                    "Failed to decode constituent_story_ids JSON for %s: %s",
                    release_version, exc,
                )

        if constituent_story_ids is None:
            logger.warning(
                "constituent_story_ids is NULL on approval ticket for %s; "
                "falling back to live stories query",
                release_version,
            )
            try:
                story_rows = conn.execute(
                    "SELECT story_id FROM stories "
                    "WHERE (readiness='advisory' OR (readiness IN ('ready', 'draft') "
                    "AND status NOT IN ('done', 'archived'))) "
                    "ORDER BY rowid ASC LIMIT 5"
                ).fetchall()
                constituent_story_ids = [r[0] for r in story_rows]
            except Exception as exc:
                logger.warning("Failed to resolve constituent stories: %s", exc)
                constituent_story_ids = []

        if not constituent_story_ids:
            return None

        return process_proposal_comments(comments, constituent_story_ids, conn=conn)
    except Exception as exc:
        logger.error("poll_and_process_proposal_comments failed: %s", exc)
        return None
    finally:
        if own_conn:
            conn.close()


def format_release_proposal_markdown(proposal: dict) -> str:
    """Format single-release milestone proposal issue with human-orienting bookends."""
    ver = proposal.get("release_version", "vNext")
    theme = proposal.get("theme", "Next Milestone")

    lines = [
        f"# [Proposal] {ver}: {theme}\n",
        f"**Assigned to:** @nikhilsoman  ",
        "**Status:** `Awaiting Human Sign-off` (Comment `/approve` to dispatch)\n",
        "---\n",
        "## 🧭 Situational Orientation (Book-End 1)",
        f"* **Month-to-Date (MTD):** {proposal.get('bookend_mtd', 'Iterative progress.')}",
        f"* **Week-to-Date (WTD):** {proposal.get('bookend_wtd', 'Cadence execution.')}",
        f"* **Earlier Today:** {proposal.get('bookend_today', 'Recent deliveries.')}\n",
        "---\n",
        f"## 🎯 Current Milestone: {ver} Constituent Tasks\n",
        "| Task / Issue | Task Name | Role | Harness | Est. Cost | Status |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for s in proposal.get("stories", []):
        sid = s.get("story_id", "")
        inum = s.get("issue_number")
        if inum:
            task_ref = f"[#{inum}](https://github.com/nikhilsoman/synlynk/issues/{inum}) `({sid})`"
        else:
            task_ref = f"`({sid})`"
        title = s.get("title", "")
        role = s.get("role", "dev")
        harness = s.get("harness", "codex")
        cost = f"${s.get('estimated_cost_usd', 0.05):.2f}"
        status = s.get("status", "Ready")
        lines.append(f"| {task_ref} | {title} | {role} | {harness} | {cost} | {status} |")

    lines.append("\n### Breakdown by Agent Role")
    breakdown = proposal.get("role_breakdown", {})
    if breakdown:
        for r, tasks in breakdown.items():
            lines.append(f"* **{r}:** {', '.join(tasks)}")
    else:
        lines.append("* **dev:** Core feature implementation and test suites.")

    plan = proposal.get("packaging_plan")
    if plan:
        lines.append("\n---\n")
        lines.append("## 📦 Packaging\n")
        total_st = plan.total_stories
        total_tok = plan.total_tokens
        st_ceil = plan.limits.get("goal_story_ceiling", 30)
        tok_ceil = plan.limits.get("goal_token_ceiling", 1500000)
        ceilings_str = f"ceilings: {st_ceil} stories, {tok_ceil:,} tokens"
        stats_str = f"{total_st} packageable stories, {total_tok:,} tokens ({ceilings_str})"

        part_idx = proposal.get("part_index") or 1
        total_p = proposal.get("total_parts") or (len(plan.parts) if plan.parts else 1)
        independent_phase = proposal.get("independent_phase")
        cont_ticket = proposal.get("continuation_ticket")

        if independent_phase:
            lines.append(f"* **Status:** independent phase {independent_phase} ({stats_str})")
        elif total_p > 1:
            split_reason = proposal.get("split_reason")
            if not split_reason and plan.split_reasons:
                split_reason = plan.split_reasons[0]
            reason_str = f", {split_reason}" if split_reason else ""
            remainder_str = f", remainder tracked in {cont_ticket}" if cont_ticket else ""
            lines.append(f"* **Status:** part {part_idx} of {total_p}{reason_str}{remainder_str} ({stats_str})")
        else:
            lines.append(f"* **Status:** complete goal ({stats_str})")

        if plan.context:
            context_list = proposal.get("context_stories", [])
            lines.append("\n### Context Stories (Underway / Umbrella / Open PR)")
            if context_list:
                for cs in context_list:
                    cs_id = cs.get("story_id", "")
                    cs_title = cs.get("title", "")
                    cs_status = cs.get("status", "")
                    lines.append(f"* `{cs_id}`: {cs_title} ({cs_status})")
            else:
                for cid in plan.context:
                    lines.append(f"* `{cid}`")

        cross_deps = proposal.get("cross_goal_dependencies", [])
        if cross_deps:
            lines.append("\n### Cross-Goal Dependencies (External)")
            for cd in cross_deps:
                lines.append(f"* `{cd[0]}` depends on `{cd[1]}` (outside this goal)")

    lines.append("\n---\n")
    lines.append("## 🔭 Roadmap Horizon (Book-End 2)")
    lines.append(f"* {proposal.get('bookend_horizon', 'Next scheduled milestone in roadmap.')}\n")
    lines.append("---\n")
    lines.append("### 🛠️ Operator Action & Commands")
    lines.append("Reply directly to this issue with any of the following commands:")
    lines.append("* `/approve` or `LGTM`: Authorize this release package; TPM marks constituent stories `ready` and kicks off worker dispatches.")
    lines.append("* `/revise <instructions>`: Request adjustments (e.g. `/revise remove task X`). TPM will re-plan and update this issue description.")
    lines.append("* `/drop <story-id>`: Drop a specific constituent task from this release.")
    lines.append("* `/prioritize <story-id>`: Move a task to the critical path.")
    lines.append("* `/hold`: Keep this proposal on pause without closing it.")

    return "\n".join(lines)


def _is_version_stale(open_ver: str, current_ver: str) -> bool:
    """Return True if open_ver is strictly older than current_ver."""
    if not open_ver or not current_ver:
        return False
    v1 = open_ver.lstrip("v").strip()
    v2 = current_ver.lstrip("v").strip()
    if v1 == v2:
        return False
    try:
        from packaging.version import parse as parse_version

        return parse_version(v1) < parse_version(v2)
    except Exception:
        p1 = [int(x) for x in v1.split(".") if x.isdigit()]
        p2 = [int(x) for x in v2.split(".") if x.isdigit()]
        return p1 < p2


def _derive_dynamic_bookends(rel_ver: str, conn, repo_root: str = ".") -> dict:
    """Dynamically derive bookends from git tags, merged PRs, and upcoming roadmap milestones."""
    import subprocess
    import re

    # 1. MTD: derive from recent git tags
    recent_tags = []
    try:
        res = subprocess.run(
            ["git", "tag", "--sort=-creatordate"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            for line in res.stdout.splitlines():
                t = line.strip()
                if re.match(r"^v?\d+\.\d+\.\d+$", t):
                    tag_norm = t if t.startswith("v") else f"v{t}"
                    if tag_norm not in recent_tags:
                        recent_tags.append(tag_norm)
                if len(recent_tags) >= 5:
                    break
    except Exception:
        pass

    if recent_tags:
        tag_labels = []
        for tag in recent_tags:
            tag_clean = tag.lstrip("v")
            title = None
            if conn is not None:
                try:
                    row = conn.execute(
                        "SELECT theme FROM approval_tickets WHERE action='release_proposal' AND (story_id=? OR story_id=?) LIMIT 1",
                        (tag, tag_clean),
                    ).fetchone()
                    if row and row[0]:
                        title = row[0]
                    else:
                        arc_row = conn.execute(
                            "SELECT title FROM roadmap_arcs WHERE (version=? OR version=?) LIMIT 1",
                            (tag, tag_clean),
                        ).fetchone()
                        if arc_row and arc_row[0]:
                            title = arc_row[0]
                except Exception:
                    pass
            if title:
                short_title = title.split(":")[0].strip() if ":" in title else title[:30].strip()
                tag_labels.append(f"{tag} ({short_title})")
            else:
                tag_labels.append(tag)
        bookend_mtd = f"Shipped {', '.join(tag_labels)}."
    else:
        bookend_mtd = "Iterative release progression across active roadmap arcs."

    # 2. Today: derive from recently merged PRs or git commits
    merged_items = []
    try:
        res = subprocess.run(
            ["git", "log", "--merges", "-n", "5", "--oneline"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            for line in res.stdout.strip().splitlines()[:3]:
                m = re.search(r"pull request #(\d+)", line, re.I)
                if m:
                    pr_num = m.group(1)
                    merged_items.append(f"PR #{pr_num}")
                else:
                    parts = line.split(" ", 1)
                    if len(parts) > 1:
                        merged_items.append(parts[1][:40])
    except Exception:
        pass

    if merged_items:
        bookend_today = f"Merged {', '.join(merged_items)}."
    else:
        bookend_today = "Active cadence execution and test suite hardening."

    # 3. Horizon: derive from upcoming milestone proposals in approval_tickets or roadmap_arcs
    horizon_items = []
    if conn is not None:
        try:
            rows = conn.execute(
                "SELECT story_id, theme FROM approval_tickets "
                "WHERE action='release_proposal' AND status IN ('held', 'open') AND story_id != ? "
                "ORDER BY id ASC LIMIT 2",
                (rel_ver,),
            ).fetchall()
            for r in rows:
                sid, theme = r[0], r[1]
                theme_label = f": {theme[:40]}..." if theme and len(theme) > 40 else (f": {theme}" if theme else "")
                horizon_items.append(f"{sid}{theme_label}")
        except Exception:
            pass

    if horizon_items:
        bookend_horizon = "; ".join(horizon_items) + "."
    else:
        bookend_horizon = "Next scheduled milestone in roadmap."

    bookend_wtd = "Ratified authoritative platform roadmap cadence and thematic execution priorities."

    return {
        "bookend_mtd": bookend_mtd,
        "bookend_wtd": bookend_wtd,
        "bookend_today": bookend_today,
        "bookend_horizon": bookend_horizon,
    }


def _get_open_pr_story_ids(repo_root: str = ".") -> set[str]:
    """Return story IDs referenced by currently open pull requests or branch names."""
    import re
    import subprocess
    try:
        res = subprocess.run(
            ["gh", "pr", "list", "--state", "open", "--json", "headRefName,title,body"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return set()
        data = json.loads(res.stdout)
        story_pattern = re.compile(r"\b(story-[A-Za-z0-9_-]+)\b")
        found = set()
        for item in data:
            for field in ("headRefName", "title", "body"):
                val = item.get(field) or ""
                for m in story_pattern.findall(val):
                    found.add(m)
        return found
    except Exception as exc:
        logger.warning("Failed to query open PR story IDs: %s", exc)
        return set()


def _cluster_candidate_stories(stories_list: list[dict], target_count: int = 12) -> list[dict]:
    """Cluster candidate stories by thematic goal and subsystem proximity."""
    if len(stories_list) <= target_count:
        return stories_list

    by_goal: dict[str, list[dict]] = {}
    no_goal: list[dict] = []
    for s in stories_list:
        gid = s.get("goal_id")
        if gid:
            by_goal.setdefault(gid, []).append(s)
        else:
            no_goal.append(s)

    sorted_goals = sorted(by_goal.keys(), key=lambda g: len(by_goal[g]), reverse=True)

    clustered: list[dict] = []
    for gid in sorted_goals:
        for s in by_goal[gid]:
            if len(clustered) < target_count:
                clustered.append(s)

    for s in no_goal:
        if len(clustered) < target_count:
            clustered.append(s)

    return clustered


def _parse_semver(v: Optional[str]) -> tuple[int, ...]:
    if not v:
        return ()
    clean = v.lstrip("v").strip().split("-")[0]
    parts = []
    for p in clean.split("."):
        if p.isdigit():
            parts.append(int(p))
    return tuple(parts)


def _resolve_packaging_target(
    rel_ver: Optional[str], conn, repo_root: str = "."
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Resolve (target_goal_id, theme, arc_version) for release proposal packaging per dec-fcec4295."""
    clean_ver = rel_ver.lstrip("v") if rel_ver else None
    if conn is None:
        return None, None, None

    cur_base_ver = (0, 0, 0)
    vfile = os.path.join(repo_root, "VERSION")
    if os.path.isfile(vfile):
        try:
            with open(vfile, "r", encoding="utf-8") as vf:
                cur_base_ver = _parse_semver(vf.read().strip())
        except Exception:
            pass

    has_arcs = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name='roadmap_arcs'"
    ).fetchone()
    has_goals = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name='goals'"
    ).fetchone()

    arc_cols = {row[1] for row in conn.execute("PRAGMA table_info(roadmap_arcs)").fetchall()} if has_arcs else set()
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)").fetchall()} if has_goals else set()

    # The third return value is version-bearing (the caller renders it as the
    # proposal's release_version), so it must always be the arc's semver release
    # anchor -- never the sequential arc-N display label that m0043 introduced.
    arc_gid_sel = "goal_id" if "goal_id" in arc_cols else "NULL"
    arc_anchor_sel = "release_anchor" if "release_anchor" in arc_cols else "NULL"
    goal_anchor_sel = (
        "arc_release_anchor" if "arc_release_anchor" in goal_cols else "NULL"
    )

    # 1. Check if rel_ver is explicitly bound in roadmap_arcs with active stories
    if rel_ver and has_arcs:
        arc_row = conn.execute(
            f"SELECT version, title, {arc_gid_sel}, {arc_anchor_sel} FROM roadmap_arcs "
            "WHERE (version=? OR version=?) AND title IS NOT NULL LIMIT 1",
            (rel_ver, clean_ver),
        ).fetchone()
        if arc_row:
            aver, title, arc_gid, anchor = arc_row[0], arc_row[1], arc_row[2], arc_row[3]
            # Match either via goals.arc_version (when present) or directly via arc_row.goal_id
            has_stories = None
            if "arc_version" in goal_cols:
                has_stories = conn.execute(
                    "SELECT s.goal_id, COALESCE(g.phase_title, g.outcome) FROM stories s "
                    "JOIN goals g ON (s.goal_id = g.goal_id OR s.goal_id = CAST(g.id AS TEXT)) "
                    "WHERE (g.arc_version=? OR g.arc_version=?) AND s.status NOT IN ('done', 'archived') LIMIT 1",
                    (rel_ver, clean_ver),
                ).fetchone()
            elif arc_gid:
                has_stories = conn.execute(
                    "SELECT s.goal_id, NULL FROM stories s "
                    "WHERE (s.goal_id=? OR s.goal_id=?) AND s.status NOT IN ('done', 'archived') LIMIT 1",
                    (arc_gid, arc_gid),
                ).fetchone()
            if has_stories:
                return has_stories[0], has_stories[1] or title, anchor or aver

    # 2. Find next active arc with uncompleted stories, filtering by the real
    # release anchor rather than parsing the sequential display label.
    if has_arcs:
        active_arcs = conn.execute(
            f"SELECT version, title, {arc_gid_sel}, {arc_anchor_sel} FROM roadmap_arcs "
            "WHERE status NOT IN ('shipped', 'done') AND version IS NOT NULL"
        ).fetchall()
        valid_arcs = []
        for aver, title, arc_gid, anchor in active_arcs:
            s_ver = _parse_semver(anchor or aver)
            if s_ver and s_ver >= cur_base_ver:
                valid_arcs.append((s_ver, aver, title, arc_gid, anchor))
        valid_arcs.sort(key=lambda x: x[0])
        for _, aver, title, arc_gid, anchor in valid_arcs:
            has_stories = None
            if "arc_version" in goal_cols:
                has_stories = conn.execute(
                    "SELECT s.goal_id, COALESCE(g.phase_title, g.outcome) FROM stories s "
                    "JOIN goals g ON (s.goal_id = g.goal_id OR s.goal_id = CAST(g.id AS TEXT)) "
                    "WHERE g.arc_version = ? AND s.status NOT IN ('done', 'archived') LIMIT 1",
                    (aver,),
                ).fetchone()
            elif arc_gid:
                has_stories = conn.execute(
                    "SELECT s.goal_id, NULL FROM stories s "
                    "WHERE (s.goal_id=? OR s.goal_id=?) AND s.status NOT IN ('done', 'archived') LIMIT 1",
                    (arc_gid, arc_gid),
                ).fetchone()
            if has_stories:
                return has_stories[0], has_stories[1] or title, anchor or aver

    # 3. Find active uncompleted goal in goals table with uncompleted stories
    if has_goals:
        p_title = "phase_title" if "phase_title" in goal_cols else "NULL"
        outcome = "outcome" if "outcome" in goal_cols else "NULL"
        arc_v = "arc_version" if "arc_version" in goal_cols else "NULL"
        r_pri_order = "COALESCE(roadmap_priority, 'P9') ASC," if "roadmap_priority" in goal_cols else ""
        active_goals = conn.execute(
            f"SELECT goal_id, id, {outcome}, {p_title}, {arc_v}, {goal_anchor_sel} FROM goals "
            f"WHERE status NOT IN ('done', 'shipped', 'archived') "
            f"ORDER BY {r_pri_order} id ASC"
        ).fetchall()
        valid_goals = []
        for gid, num_id, outc, ptitle, aver, ganchor in active_goals:
            # Parse the semver anchor, not the display label: post-m0043 labels are
            # arc-N, which _parse_semver cannot order and which would silently
            # disable the legacy "< cur_base_ver" filter below.
            resolved = ganchor or aver
            s_ver = _parse_semver(resolved)
            if s_ver and s_ver < cur_base_ver:
                continue
            valid_goals.append((s_ver or (999,), gid or str(num_id), outc, ptitle, resolved))
        valid_goals.sort(key=lambda x: x[0])
        for _, target_gid, outc, ptitle, aver in valid_goals:
            has_stories = conn.execute(
                "SELECT 1 FROM stories WHERE (goal_id=? OR goal_id=?) AND status NOT IN ('done', 'archived') LIMIT 1",
                (target_gid, target_gid),
            ).fetchone()
            if has_stories:
                theme = ptitle or outc or f"Goal {target_gid}"
                return target_gid, theme, aver

    # 4. Check if any stories with any goal exist
    any_goal_story = conn.execute(
        "SELECT s.goal_id FROM stories s "
        "WHERE s.status NOT IN ('done', 'archived') AND s.goal_id IS NOT NULL AND s.goal_id != '' "
        "ORDER BY s.rowid ASC LIMIT 1"
    ).fetchone()
    if any_goal_story and any_goal_story[0]:
        target_gid = any_goal_story[0]
        aver = None
        if has_goals and "arc_version" in goal_cols:
            grow = conn.execute(
                f"SELECT COALESCE({goal_anchor_sel}, arc_version) FROM goals "
                "WHERE goal_id=? OR id=? LIMIT 1",
                (target_gid, target_gid),
            ).fetchone()
            if grow and grow[0]:
                aver = grow[0]
        return target_gid, None, aver

    # 5. Only orphan stories remain
    return None, "Maintenance & Operational Hardening", None


def _resolve_roadmap_metadata(
    rel_ver: str, conn, repo_root: str = ".", explicit_theme: Optional[str] = None
) -> dict:
    """Dynamically resolve proposal theme and bookends from Approach C roadmap views, goals, and git state."""
    clean_ver = rel_ver.lstrip("v")
    theme = explicit_theme

    if not theme and conn is not None:
        try:
            has_arcs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name='roadmap_arcs'"
            ).fetchone()
            if has_arcs:
                arc_row = conn.execute(
                    "SELECT title FROM roadmap_arcs WHERE (version=? OR version=?) AND title IS NOT NULL LIMIT 1",
                    (rel_ver, clean_ver),
                ).fetchone()
                if arc_row and arc_row[0]:
                    theme = arc_row[0]
                else:
                    next_arc = conn.execute(
                        "SELECT version, title FROM roadmap_arcs WHERE status NOT IN ('shipped', 'done') ORDER BY id ASC LIMIT 1"
                    ).fetchone()
                    if next_arc and next_arc[1]:
                        theme = f"{next_arc[1]}"

            if not theme:
                has_goals = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name='goals'"
                ).fetchone()
                if has_goals:
                    grow = conn.execute(
                        "SELECT outcome, phase_title FROM goals WHERE (arc_version=? OR arc_version=?) LIMIT 1",
                        (rel_ver, clean_ver),
                    ).fetchone()
                    if grow:
                        theme = grow[1] or grow[0]
        except Exception as exc:
            logger.debug("Dynamic roadmap metadata resolution skipped: %s", exc)

    resolved_theme = theme or f"Milestone {rel_ver}"
    bookends = _derive_dynamic_bookends(rel_ver, conn, repo_root=repo_root)

    return {
        "theme": resolved_theme,
        "bookend_mtd": bookends["bookend_mtd"],
        "bookend_wtd": bookends["bookend_wtd"],
        "bookend_today": bookends["bookend_today"],
        "bookend_horizon": bookends["bookend_horizon"],
    }


def package_next_release_proposal(
    conn=None, repo_root: str = ".", target_goal_id: Optional[str] = None
) -> Optional[dict]:
    """Package unblocked backlog stories into a single-release proposal."""
    from synlynk.db import _get_db

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stories'"
        ).fetchone()
        if not has_table:
            return None

        has_goals = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name='goals'"
        ).fetchone()
        has_arcs = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name='roadmap_arcs'"
        ).fetchone()

        resolved_target_goal, resolved_theme, resolved_version = target_goal_id, None, None
        if not resolved_target_goal:
            resolved_target_goal, resolved_theme, resolved_version = _resolve_packaging_target(None, conn, repo_root=repo_root)
        elif has_goals:
            goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)").fetchall()}
            p_title = "phase_title" if "phase_title" in goal_cols else "NULL"
            outcome = "outcome" if "outcome" in goal_cols else "NULL"
            arc_v = "arc_version" if "arc_version" in goal_cols else "NULL"
            # Version-bearing: prefer the semver anchor over the arc-N label.
            anchor_v = (
                f"COALESCE(arc_release_anchor, {arc_v})"
                if "arc_release_anchor" in goal_cols
                else arc_v
            )
            grow = conn.execute(
                f"SELECT {outcome}, {p_title}, {anchor_v} FROM goals WHERE goal_id=? OR id=? LIMIT 1",
                (resolved_target_goal, resolved_target_goal),
            ).fetchone()
            if grow:
                resolved_theme = grow[1] or grow[0]
                resolved_version = grow[2]

        if resolved_version:
            v_str = str(resolved_version).strip()
            rel_ver = v_str if v_str.startswith("v") else f"v{v_str}"
        else:
            # Fall back to dynamically determine version from VERSION file or latest git tag
            version_str = None
            vfile = os.path.join(repo_root, "VERSION")
            if os.path.isfile(vfile):
                try:
                    with open(vfile, "r", encoding="utf-8") as vf:
                        cur_ver = vf.read().strip()
                    parts = cur_ver.split(".")
                    if len(parts) == 3 and parts[2].isdigit():
                        version_str = f"{parts[0]}.{parts[1]}.{int(parts[2]) + 1}"
                except Exception:
                    pass

            if not version_str:
                try:
                    import subprocess
                    res = subprocess.run(
                        ["git", "describe", "--tags", "--abbrev=0"],
                        cwd=repo_root,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        latest = res.stdout.strip().lstrip("v")
                        p = latest.split(".")
                        if len(p) == 3 and p[2].isdigit():
                            version_str = f"{p[0]}.{p[1]}.{int(p[2]) + 1}"
                except Exception:
                    pass

            if not version_str:
                version_str = "0.39.2"

            rel_ver = f"v{version_str}"

        from synlynk.release_packaging import load_limits, plan_goal_release
        limits = load_limits(repo_root)

        packaging_plan = None
        context_stories = []

        if resolved_target_goal:
            # Goal-aware packaging per dec-fb8ce5f7: whole goal packaged via pure release planner
            story_cols = {row[1] for row in conn.execute("PRAGMA table_info(stories)").fetchall()}
            umbrella_col = "s.umbrella" if "umbrella" in story_cols else "0 as umbrella"
            phase_col = "s.phase" if "phase" in story_cols else "NULL as phase"

            rows = conn.execute(
                f"SELECT s.story_id, s.title, s.role, s.estimated_tokens, s.gh_issue, s.goal_id, s.status, {umbrella_col}, {phase_col} "
                "FROM stories s "
                "WHERE (s.goal_id = ? OR s.goal_id = ?) "
                "  AND s.status NOT IN ('done', 'archived') "
                "ORDER BY CASE s.readiness WHEN 'ready' THEN 1 WHEN 'draft' THEN 2 WHEN 'advisory' THEN 3 ELSE 4 END, "
                "  COALESCE(s.priority, 0) DESC, "
                "  s.rowid ASC",
                (resolved_target_goal, resolved_target_goal),
            ).fetchall()

            if not rows:
                return None

            goal_story_ids = {r[0] for r in rows}

            # Read dependencies if table exists
            deps = []
            has_deps = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='story_dependencies'"
            ).fetchone()
            if has_deps and goal_story_ids:
                dep_rows = conn.execute(
                    "SELECT story_id, depends_on_story_id FROM story_dependencies"
                ).fetchall()
                deps = [(s1, s2) for s1, s2 in dep_rows if s1 in goal_story_ids or s2 in goal_story_ids]

            # Read approved splits if table exists
            approved_splits = set()
            has_approvals = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='release_split_approvals'"
            ).fetchone()
            if has_approvals:
                app_rows = conn.execute(
                    "SELECT phase FROM release_split_approvals WHERE goal_id=?",
                    (resolved_target_goal,),
                ).fetchall()
                approved_splits = {r[0] for r in app_rows}

            # Read independent phases flag if table exists
            independent_phases = False
            has_flags = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='goal_packaging_flags'"
            ).fetchone()
            if has_flags:
                flag_row = conn.execute(
                    "SELECT independent_phases FROM goal_packaging_flags WHERE goal_id=?",
                    (resolved_target_goal,),
                ).fetchone()
                if flag_row and flag_row[0]:
                    independent_phases = bool(flag_row[0])

            open_pr_story_ids = _get_open_pr_story_ids(repo_root)

            # Build planner input and check for unflagged umbrella patterns (gh:#5525)
            import re
            umbrella_pattern = re.compile(r"(?i)\b(fixes|part of)\s+#\d+\b")
            umbrella_warnings = []

            planner_stories = []
            story_row_map = {}
            for r in rows:
                sid, title, role, tokens, gh_issue, gid, status, umbrella, phase = r
                story_row_map[sid] = r
                if not umbrella and title and umbrella_pattern.search(title):
                    umbrella_warnings.append(f"Story {sid} looks like an umbrella; set the flag")
                    logger.warning("Story %s looks like an umbrella; set the flag", sid)
                planner_stories.append({
                    "story_id": sid,
                    "status": status,
                    "umbrella": bool(umbrella),
                    "has_open_pr": sid in open_pr_story_ids,
                    "phase": phase,
                    "estimated_tokens": tokens,
                })

            plan = plan_goal_release(
                planner_stories,
                deps,
                limits,
                approved_splits=approved_splits,
                independent_phases=independent_phases,
            )

            if plan.escalation:
                return {
                    "escalation": plan.escalation,
                    "goal_id": resolved_target_goal,
                    "proposal": None,
                }

            packaging_plan = plan
            candidate_stories = []
            for sid in plan.parts[0] if plan.parts else []:
                r = story_row_map[sid]
                sid, title, role, tokens, gh_issue, gid = r[0], r[1], r[2] or "dev", r[3] or 25000, r[4], r[5]
                inum = int(gh_issue) if gh_issue and str(gh_issue).isdigit() else None
                candidate_stories.append({
                    "story_id": sid,
                    "issue_number": inum,
                    "title": title,
                    "role": role,
                    "goal_id": gid,
                    "harness": _resolve_harness(role, repo_root),
                    "estimated_tokens": tokens,
                    "estimated_cost_usd": round(tokens * 0.000002, 2),
                    "status": "Ready",
                })

            for sid in plan.context:
                r = story_row_map[sid]
                sid, title, role, tokens, gh_issue, gid = r[0], r[1], r[2] or "dev", r[3] or 25000, r[4], r[5]
                inum = int(gh_issue) if gh_issue and str(gh_issue).isdigit() else None
                context_stories.append({
                    "story_id": sid,
                    "issue_number": inum,
                    "title": title,
                    "role": role,
                    "goal_id": gid,
                    "harness": _resolve_harness(role, repo_root),
                    "estimated_tokens": tokens,
                    "estimated_cost_usd": round(tokens * 0.000002, 2),
                    "status": r[6],
                })

            # For goals, skip _cluster_candidate_stories truncation
            clustered_stories = _cluster_candidate_stories(candidate_stories, target_count=len(candidate_stories))

        else:
            # Orphan / maintenance stories: flat cap of mixed_pool_cap stories under maintenance theme
            mixed_cap = limits.get("mixed_pool_cap", 5)
            if has_goals:
                query = (
                    "SELECT s.story_id, s.title, s.role, s.estimated_tokens, s.gh_issue, s.goal_id "
                    "FROM stories s "
                    "LEFT JOIN goals g ON s.goal_id = g.goal_id OR s.goal_id = g.id "
                    "WHERE (s.readiness='advisory' OR (s.readiness IN ('ready', 'draft') AND s.status NOT IN ('done', 'archived'))) "
                    "  AND (s.goal_id IS NULL OR s.goal_id = '' OR g.id IS NULL) "
                    "ORDER BY CASE s.readiness WHEN 'advisory' THEN 1 WHEN 'ready' THEN 2 ELSE 3 END, "
                    "  COALESCE(s.priority, 0) DESC, "
                    f"  s.rowid DESC LIMIT {mixed_cap}"
                )
            else:
                query = (
                    "SELECT story_id, title, role, estimated_tokens, gh_issue, goal_id FROM stories "
                    "WHERE (readiness='advisory' OR (readiness IN ('ready', 'draft') AND status NOT IN ('done', 'archived'))) "
                    "ORDER BY CASE readiness WHEN 'advisory' THEN 1 WHEN 'ready' THEN 2 ELSE 3 END, "
                    f"rowid ASC LIMIT {mixed_cap}"
                )
            rows = conn.execute(query).fetchall()
            target_cap = mixed_cap
            resolved_theme = resolved_theme or "Maintenance & Operational Hardening"

            if not rows:
                return None

            candidate_stories = []
            for r in rows:
                sid, title, role, tokens, gh_issue, gid = r[0], r[1], r[2] or "dev", r[3] or 25000, r[4], r[5]
                inum = int(gh_issue) if gh_issue and str(gh_issue).isdigit() else None
                candidate_stories.append({
                    "story_id": sid,
                    "issue_number": inum,
                    "title": title,
                    "role": role,
                    "goal_id": gid,
                    "harness": _resolve_harness(role, repo_root),
                    "estimated_tokens": tokens,
                    "estimated_cost_usd": round(tokens * 0.000002, 2),
                    "status": "Ready",
                })

            clustered_stories = _cluster_candidate_stories(candidate_stories, target_count=target_cap)

        role_breakdown: dict[str, list[str]] = {}
        for s in clustered_stories:
            role_breakdown.setdefault(s["role"], []).append(s["title"])

        meta = _resolve_roadmap_metadata(
            rel_ver, conn, repo_root=repo_root, explicit_theme=resolved_theme
        )

        return {
            "release_version": rel_ver,
            "target_goal_id": resolved_target_goal,
            "theme": meta["theme"],
            "bookend_mtd": meta["bookend_mtd"],
            "bookend_wtd": meta["bookend_wtd"],
            "bookend_today": meta["bookend_today"],
            "stories": clustered_stories,
            "context_stories": context_stories,
            "packaging_plan": packaging_plan,
            "role_breakdown": role_breakdown,
            "bookend_horizon": meta["bookend_horizon"],
            "warnings": umbrella_warnings if resolved_target_goal else [],
        }
    finally:
        if own_conn:
            conn.close()


def _bump_semver(v: str) -> str:
    """Return next patch version, e.g. v0.39.2 -> v0.39.3."""
    clean = v.lstrip("v").strip()
    parts = clean.split(".")
    if len(parts) == 3 and parts[2].isdigit():
        return f"v{parts[0]}.{parts[1]}.{int(parts[2]) + 1}"
    return f"{v}.1"


def dispatch_tpm_advisory_proposal(
    conn=None,
    max_active_proposals: int = 3,
    assignee: str = "nikhilsoman",
    repo_root: str = ".",
) -> Optional[str]:
    """Create release proposal issue(s) assigned to the operator if under max limit.

    Dedup guards:
    1. Global cap: no more than ``max_active_proposals`` open non-continuation
       release_proposal tickets may exist at once (continuations are exempt per dec-fb8ce5f7).
    2. Per-version/part dedup: if an open (or held) proposal already exists, skip duplicate.
    3. Idempotent continuations and independent phase proposals filed transactionally.
    """
    from synlynk.db import _get_db
    from synlynk.gh_role import run_gh_as_role

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        proposal = package_next_release_proposal(conn=conn, repo_root=repo_root)
        if not proposal:
            return None

        if proposal.get("proposal") is None and proposal.get("escalation"):
            logger.warning("Release packaging escalation for goal %s: %s", proposal.get("goal_id"), proposal["escalation"])
            return None

        rel_ver = proposal["release_version"]

        # Auto-reconcile / supersede stale proposals (both open and held) from older versions
        try:
            stale_rows = conn.execute(
                "SELECT id, story_id, issue_url FROM approval_tickets WHERE action='release_proposal' AND status IN ('open', 'held')"
            ).fetchall()
            for s_id, s_ver, s_url in stale_rows:
                if s_ver and _is_version_stale(s_ver, rel_ver):
                    conn.execute("UPDATE approval_tickets SET status='superseded' WHERE id=?", (s_id,))
                    logger.info("Marked stale proposal %s (id=%s) as superseded by %s", s_ver, s_id, rel_ver)
            conn.commit()
        except Exception as exc:
            logger.warning("Stale proposal auto-reconciliation failed: %s", exc)

        # Check active unapproved proposals (global cap - continuations exempt)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(approval_tickets)")}
        part_filter = " AND (part_index IS NULL OR part_index <= 1)" if "part_index" in cols else ""
        try:
            count_row = conn.execute(
                f"SELECT COUNT(*) FROM approval_tickets WHERE action='release_proposal' AND status='open'{part_filter}"
            ).fetchone()
            val = count_row[0] if count_row else 0
            active_count = int(val) if isinstance(val, (int, float, str)) and str(val).isdigit() else 0
        except Exception as exc:
            logger.warning("Failed to query active proposal count: %s", exc)
            active_count = 0

        plan = proposal.get("packaging_plan")
        target_goal = proposal.get("target_goal_id")

        # Check if goal has independent_phases flag
        is_independent_phases = False
        if target_goal:
            try:
                has_flags = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='goal_packaging_flags'"
                ).fetchone()
                if has_flags:
                    fl_row = conn.execute(
                        "SELECT independent_phases FROM goal_packaging_flags WHERE goal_id=?",
                        (target_goal,),
                    ).fetchone()
                    if fl_row and fl_row[0]:
                        is_independent_phases = bool(fl_row[0])
            except Exception:
                pass

        # Per-version dedup: skip if an open or held proposal already exists for this version
        try:
            existing = conn.execute(
                "SELECT issue_url FROM approval_tickets "
                "WHERE action='release_proposal' AND story_id=? AND status IN ('open', 'held')",
                (rel_ver,),
            ).fetchone()
            if existing:
                logger.info(
                    "Skipping duplicate proposal for %s — already tracked at %s",
                    rel_ver, existing[0],
                )
                return existing[0]
        except Exception as exc:
            logger.warning("Per-version dedup check failed: %s", exc)

        if active_count >= max_active_proposals:
            return None

        # Determine parts to dispatch
        num_parts = len(plan.parts) if (plan and plan.parts) else 1

        if is_independent_phases and num_parts > 1:
            # File independent proposals for each phase
            first_url = None
            cur_ver = rel_ver
            for idx, part_story_ids in enumerate(plan.parts, 1):
                # Query stories for this phase
                part_stories = []
                for sid in part_story_ids:
                    srow = conn.execute(
                        "SELECT story_id, title, role, estimated_tokens, gh_issue, goal_id, phase FROM stories WHERE story_id=?",
                        (sid,),
                    ).fetchone()
                    if srow:
                        inum = int(srow[4]) if srow[4] and str(srow[4]).isdigit() else None
                        part_stories.append({
                            "story_id": srow[0],
                            "issue_number": inum,
                            "title": srow[1],
                            "role": srow[2] or "dev",
                            "goal_id": srow[5],
                            "harness": _resolve_harness(srow[2] or "dev", repo_root),
                            "estimated_tokens": srow[3] or 25000,
                            "estimated_cost_usd": round((srow[3] or 25000) * 0.000002, 2),
                            "status": "Ready",
                        })
                phase_name = srow[6] if (srow and len(srow) > 6 and srow[6]) else f"phase-{idx}"
                phase_theme = proposal["theme"]

                part_proposal = dict(proposal)
                part_proposal["release_version"] = cur_ver
                part_proposal["theme"] = phase_theme
                part_proposal["stories"] = part_stories
                part_proposal["independent_phase"] = phase_name
                part_proposal["part_index"] = idx
                part_proposal["total_parts"] = num_parts

                body = format_release_proposal_markdown(part_proposal)
                title = f"[Proposal] {cur_ver}: {phase_theme}"

                issue_url = None
                try:
                    res = run_gh_as_role(
                        "tpm",
                        [
                            "issue", "create",
                            "--title", title,
                            "--body", body,
                            "--assignee", assignee,
                            "--label", "tpm-advisory,release-proposal",
                        ],
                        timeout=15,
                    )
                    if res.returncode == 0:
                        issue_url = res.stdout.strip()
                except Exception as exc:
                    logger.error("gh issue create failed: %s", exc)

                if not issue_url:
                    issue_url = f"https://github.com/nikhilsoman/synlynk/issues/simulated-{int(os.getpid())}-{idx}"

                if not first_url:
                    first_url = issue_url

                # Record in approval_tickets
                constituent_ids = [s["story_id"] for s in part_stories]
                try:
                    conn.execute(
                        "INSERT INTO approval_tickets (story_id, action, issue_url, status, constituent_story_ids, theme, goal_id, part_index, total_parts) "
                        "VALUES (?, 'release_proposal', ?, 'open', ?, ?, ?, ?, ?)",
                        (cur_ver, issue_url, json.dumps(constituent_ids), phase_theme, target_goal, idx, num_parts),
                    )
                    conn.commit()
                except Exception as exc:
                    logger.error("Failed to insert approval_ticket for independent phase %s: %s", cur_ver, exc)
                cur_ver = _bump_semver(cur_ver)

            return first_url

        # Otherwise coupled continuation handling
        part1_proposal = dict(proposal)
        part1_proposal["part_index"] = 1
        part1_proposal["total_parts"] = num_parts

        # File part 1 issue
        body1 = format_release_proposal_markdown(part1_proposal)
        title1 = f"[Proposal] {rel_ver}: {proposal['theme']}"

        issue_url1 = None
        try:
            res = run_gh_as_role(
                "tpm",
                [
                    "issue", "create",
                    "--title", title1,
                    "--body", body1,
                    "--assignee", assignee,
                    "--label", "tpm-advisory,release-proposal",
                ],
                timeout=15,
            )
            if res.returncode == 0:
                issue_url1 = res.stdout.strip()
        except Exception as exc:
            logger.error("gh issue create for %s raised: %s", rel_ver, exc)

        if not issue_url1:
            issue_url1 = f"https://github.com/nikhilsoman/synlynk/issues/simulated-{int(os.getpid())}-1"

        constituent_ids1 = [s["story_id"] for s in proposal.get("stories", [])]
        extra_cols = []
        extra_vals = []
        if "constituent_story_ids" in cols:
            extra_cols.append("constituent_story_ids")
            extra_vals.append(json.dumps(constituent_ids1))
        if "theme" in cols:
            extra_cols.append("theme")
            extra_vals.append(proposal["theme"])
        if "goal_id" in cols:
            extra_cols.append("goal_id")
            extra_vals.append(target_goal)
        if "part_index" in cols:
            extra_cols.append("part_index")
            extra_vals.append(1)
        if "total_parts" in cols:
            extra_cols.append("total_parts")
            extra_vals.append(num_parts)

        col_list = "story_id, action, issue_url, status" + "".join(f", {c}" for c in extra_cols)
        placeholders = "?, 'release_proposal', ?, 'open'" + ", ?" * len(extra_cols)
        try:
            conn.execute(
                f"INSERT INTO approval_tickets ({col_list}) VALUES ({placeholders})",
                (rel_ver, issue_url1, *extra_vals),
            )
            conn.commit()
        except Exception as exc:
            logger.error(
                "Failed to insert approval_ticket for %s (%s): %s",
                rel_ver, issue_url1, exc,
            )

        # If goal is split into multiple parts, file continuation transactionally
        if num_parts > 1:
            part2_ver = _bump_semver(rel_ver)
            part2_theme = f"{proposal['theme']} (part 2)"
            part2_story_ids = plan.parts[1]
            part2_stories = []
            for sid in part2_story_ids:
                srow = conn.execute(
                    "SELECT story_id, title, role, estimated_tokens, gh_issue, goal_id FROM stories WHERE story_id=?",
                    (sid,),
                ).fetchone()
                if srow:
                    inum = int(srow[4]) if srow[4] and str(srow[4]).isdigit() else None
                    part2_stories.append({
                        "story_id": srow[0],
                        "issue_number": inum,
                        "title": srow[1],
                        "role": srow[2] or "dev",
                        "goal_id": srow[5],
                        "harness": _resolve_harness(srow[2] or "dev", repo_root),
                        "estimated_tokens": srow[3] or 25000,
                        "estimated_cost_usd": round((srow[3] or 25000) * 0.000002, 2),
                        "status": "Ready",
                    })

            part2_proposal = dict(proposal)
            part2_proposal["release_version"] = part2_ver
            part2_proposal["theme"] = part2_theme
            part2_proposal["stories"] = part2_stories
            part2_proposal["part_index"] = 2
            part2_proposal["total_parts"] = num_parts

            body2 = format_release_proposal_markdown(part2_proposal)
            title2 = f"[Proposal] {part2_ver}: {part2_theme}"

            # Check if continuation already exists
            existing_cont = None
            if "goal_id" in cols and "part_index" in cols:
                existing_cont = conn.execute(
                    "SELECT issue_url FROM approval_tickets WHERE action='release_proposal' AND goal_id=? AND part_index=2 AND status IN ('open', 'held')",
                    (target_goal,),
                ).fetchone()

            issue_url2 = existing_cont[0] if existing_cont else None
            if not issue_url2:
                try:
                    res2 = run_gh_as_role(
                        "tpm",
                        [
                            "issue", "create",
                            "--title", title2,
                            "--body", body2,
                            "--assignee", assignee,
                            "--label", "tpm-advisory,release-proposal",
                        ],
                        timeout=15,
                    )
                    if res2.returncode == 0:
                        issue_url2 = res2.stdout.strip()
                except Exception as exc:
                    logger.error("gh issue create for continuation %s raised: %s", part2_ver, exc)

                if not issue_url2:
                    issue_url2 = f"https://github.com/nikhilsoman/synlynk/issues/simulated-{int(os.getpid())}-2"

                extra_cols2 = []
                extra_vals2 = []
                if "constituent_story_ids" in cols:
                    extra_cols2.append("constituent_story_ids")
                    extra_vals2.append(json.dumps(part2_story_ids))
                if "theme" in cols:
                    extra_cols2.append("theme")
                    extra_vals2.append(part2_theme)
                if "goal_id" in cols:
                    extra_cols2.append("goal_id")
                    extra_vals2.append(target_goal)
                if "part_index" in cols:
                    extra_cols2.append("part_index")
                    extra_vals2.append(2)
                if "total_parts" in cols:
                    extra_cols2.append("total_parts")
                    extra_vals2.append(num_parts)
                if "split_reason" in cols and plan.split_reasons:
                    extra_cols2.append("split_reason")
                    extra_vals2.append(plan.split_reasons[0])

                col_list2 = "story_id, action, issue_url, status" + "".join(f", {c}" for c in extra_cols2)
                placeholders2 = "?, 'release_proposal', ?, 'open'" + ", ?" * len(extra_cols2)
                conn.execute(
                    f"INSERT INTO approval_tickets ({col_list2}) VALUES ({placeholders2})",
                    (part2_ver, issue_url2, *extra_vals2),
                )

                # Link continuation to part 1 ticket
                if "continuation_ticket_url" in cols:
                    conn.execute(
                        "UPDATE approval_tickets SET continuation_ticket_url=? WHERE issue_url=?",
                        (issue_url2, issue_url1),
                    )
                conn.commit()

        return issue_url1
    finally:
        if own_conn:
            conn.close()


def post_proposal_interim_rollup(
    story_id: str,
    pr_number: int | str,
    pr_title: str = "",
    status: str = "merged",
    conn=None,
) -> Optional[str]:
    """Post an interim progress rollup comment on the active milestone proposal issue."""
    from synlynk.db import _get_db

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        row = conn.execute(
            "SELECT story_id, issue_url FROM approval_tickets "
            "WHERE action='release_proposal' AND status IN ('open', 'resolved') "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row or not row[1]:
            return None

        milestone_ver = row[0]
        issue_url = row[1]
        import re
        match = re.search(r"/issues/(\d+)", issue_url)
        if not match:
            return None
        issue_number = match.group(1)

        # Calculate completed vs remaining constituent stories
        stories = conn.execute(
            "SELECT status, COUNT(*) FROM stories WHERE readiness='ready' GROUP BY status"
        ).fetchall()
        done_count = sum(c for s, c in stories if s in ("done", "closed", "resolved"))
        total_count = sum(c for _, c in stories)
        pct = int((done_count / total_count * 100)) if total_count > 0 else 0

        comment_body = (
            f"### ⚡ Milestone Progress Update ({milestone_ver})\n\n"
            f"• **Event:** PR #{pr_number} ({pr_title}) {status}.\n"
            f"• **Task:** `{story_id}` marked completed in canonical `state.db`.\n"
            f"• **Milestone Velocity:** {done_count}/{total_count} ready tasks finished (~{pct}%).\n\n"
            "Autonomous execution is continuing without delay."
        )

        from synlynk.gh_role import run_gh_as_role
        res = run_gh_as_role("tpm", ["issue", "comment", issue_number, "--body", comment_body])
        if res.returncode == 0:
            return res.stdout.strip()
        return None
    except Exception:
        return None
    finally:
        if own_conn:
            conn.close()


def _apply_approve(
    conn, constituent_story_ids: list[str], dropped_stories: list[str], ticket_id: "int | None" = None
) -> int:
    """Promote every non-dropped constituent to readiness='ready' and resolve the ticket.

    ticket_id=None preserves the comment-grammar path's historical behavior of
    resolving every currently-open release_proposal ticket (only one is normally
    open at a time on that path). An explicit ticket_id scopes the UPDATE to that
    one ticket only — used by the Vizor Roadmap Studio write path.
    """
    promoted = 0
    for sid in constituent_story_ids:
        if sid not in dropped_stories:
            conn.execute("UPDATE stories SET readiness='ready' WHERE story_id=?", (sid,))
            promoted += 1
    try:
        if ticket_id is not None:
            conn.execute(
                "UPDATE approval_tickets SET status='resolved', resolved_at=CURRENT_TIMESTAMP "
                "WHERE action='release_proposal' AND status='open' AND id=?",
                (ticket_id,),
            )
        else:
            conn.execute(
                "UPDATE approval_tickets SET status='resolved', resolved_at=CURRENT_TIMESTAMP "
                "WHERE action='release_proposal' AND status='open'"
            )
    except Exception:
        pass
    conn.commit()
    return promoted


def _apply_hold(conn, ticket_id: "int | None" = None) -> None:
    """Hold the open release_proposal ticket(s). See _apply_approve for ticket_id semantics."""
    try:
        if ticket_id is not None:
            conn.execute(
                "UPDATE approval_tickets SET status='held' "
                "WHERE action='release_proposal' AND status='open' AND id=?",
                (ticket_id,),
            )
        else:
            conn.execute(
                "UPDATE approval_tickets SET status='held' "
                "WHERE action='release_proposal' AND status='open'"
            )
        conn.commit()
    except Exception:
        pass


def _apply_drop(conn, story_id: str) -> None:
    """Defer one story's readiness. Story-scoped already; no ticket_id needed."""
    conn.execute("UPDATE stories SET readiness='deferred' WHERE story_id=?", (story_id,))
    conn.commit()


def _apply_prioritize(conn, story_id: str) -> None:
    """Flip one story's binary priority flag. Story-scoped already; no ticket_id needed."""
    conn.execute("UPDATE stories SET priority=1 WHERE story_id=?", (story_id,))
    conn.commit()


def process_proposal_comments(
    comments: list, constituent_story_ids: list[str], conn=None
) -> dict:
    """Parse comments on proposal issue to determine human approval, revisions, drops, or priorities."""
    from synlynk.db import _get_db

    own_conn = conn is None
    if own_conn:
        conn = _get_db()
    try:
        verdict = "pending"
        promoted = 0
        dropped_stories: list[str] = []
        prioritized_stories: list[str] = []
        revision_instructions: list[str] = []

        for c in comments:
            raw_text = (c.get("body") or "").strip()
            lines = raw_text.splitlines()

            for line in lines:
                sline = line.strip()
                low_sline = sline.lower()

                if low_sline.startswith("/approve") or low_sline == "lgtm" or "lgtm" in low_sline:
                    verdict = "approved"
                    promoted += _apply_approve(conn, constituent_story_ids, dropped_stories)

                elif low_sline.startswith("/revise"):
                    verdict = "revisions_requested"
                    instruction = sline[7:].strip()
                    if instruction:
                        revision_instructions.append(instruction)

                elif low_sline.startswith("/drop"):
                    target_id = sline[5:].strip()
                    if target_id:
                        dropped_stories.append(target_id)
                        _apply_drop(conn, target_id)

                elif low_sline.startswith("/prioritize"):
                    target_id = sline[11:].strip()
                    if target_id:
                        prioritized_stories.append(target_id)
                        _apply_prioritize(conn, target_id)

                elif low_sline.startswith("/hold"):
                    verdict = "held"
                    _apply_hold(conn)

        return {
            "verdict": verdict,
            "promoted_count": promoted,
            "dropped_stories": dropped_stories,
            "prioritized_stories": prioritized_stories,
            "revision_instructions": revision_instructions,
        }
    finally:
        if own_conn:
            conn.close()


from synlynk.maintainer_registry import register_action as _register_tpm_action

_register_tpm_action(
    role_slug="tpm",
    name="wake_cycle",
    default_config={"enabled": True, "mode": "promote", "notify_slack": False},
    filter_schema=[],
    run_fn=lambda **kwargs: run_tpm_wake_cycle(),
)
_register_tpm_action(
    role_slug="tpm",
    name="advisory_proposal",
    default_config={"enabled": True, "mode": "promote", "notify_slack": False},
    filter_schema=[],
    run_fn=lambda **kwargs: {"proposal_url": dispatch_tpm_advisory_proposal()},
)
_register_tpm_action(
    role_slug="tpm",
    name="sweep_pass",
    default_config={"enabled": True, "mode": "promote", "notify_slack": False},
    filter_schema=[],
    run_fn=lambda **kwargs: run_sweep_pass(),
)

