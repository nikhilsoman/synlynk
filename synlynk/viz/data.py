"""Workspace snapshot for Vizor.

The ecosystem block is the existing ``synlynk status --json`` seam
(``python -m synlynk.cli status --json``). Keep that call; do not add
a second status API."""
import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit
from synlynk.observatory import build_job_observatory_snapshot
from synlynk.viz_views import build_workspace_views_snapshot
from synlynk.scan import _query_repo_file_tree


@dataclass
class FleetStatus:
    summary: tuple
    harnesses: list[tuple]
    sessions: list[tuple]


@dataclass
class JobList:
    rows: list[tuple]
    has_jobs: bool


def _load_ecosystem(workspace=None):
    try:
        result = subprocess.run(
            [sys.executable or "python3", "-m", "synlynk.cli", "status", "--json"],
            capture_output=True, text=True, timeout=5.0,
            cwd=workspace.repo_path if workspace else None,
            env={**os.environ, "SYNLYNK_STATE_DB_PATH": str(workspace.db_path)} if workspace else None,
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {}


def _pilot_db(workspace=None):
    from synlynk import open_state_db

    if workspace:
        return closing(sqlite3.connect(f"{workspace.db_path.as_uri()}?mode=ro", uri=True))
    return closing(open_state_db(read_only=True))


def _pilot_label(value):
    """Accept identifiers, excluding paths, domains and free text."""
    return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value) else None


def _pilot_number(value):
    return value if type(value) in (int, float) else None


def _pilot_timestamp(value):
    try:
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            if text.endswith(("Z", "z")):
                text = text[:-1] + "+00:00"
            stamp = datetime.fromisoformat(text)
            return stamp.replace(tzinfo=stamp.tzinfo or timezone.utc)
        if _pilot_number(value) is not None:
            return datetime.fromtimestamp(value, timezone.utc)
    except (ValueError, OverflowError, OSError):
        pass
    return None


def _resident_sessions(conn):
    return conn.execute("""
        SELECT s.session_id, l.node_id, s.status, l.access_route, l.harness,
               s.role, l.last_heartbeat, s.weekly_spend,
               CASE WHEN l.cost_window = 'weekly' THEN l.cost_cap END
        FROM sessions AS s
        JOIN lane_registry AS l USING (node_id, identity_id)
        WHERE s.status != 'closed'
        ORDER BY l.node_id, s.session_id
    """)


def status_view(*, workspace=None) -> FleetStatus:
    from synlynk.hud import CYCLES

    snapshot = _load_ecosystem(workspace)
    fleet = snapshot.get("fleet", {})
    worktrees = snapshot.get("worktrees", {})
    summary = (
        _pilot_number(fleet.get("attached")), _pilot_number(fleet.get("total")),
        _pilot_label(fleet.get("dispatch_mode")), _pilot_number(snapshot.get("sentinels_active")),
        _pilot_number(worktrees.get("local")), _pilot_number(worktrees.get("stale_hint")),
    )
    harnesses = []
    for harness, record in snapshot.get("agents", {}).items():
        capability = snapshot.get("cycle_capability", {}).get(harness, {})
        support = [capability.get(cycle) for cycle in CYCLES]
        version = record.get("installed_version") or ""
        harnesses.append((
            _pilot_label(harness),
            "attached" if record.get("attach_point_in_time") else "unattached",
            _pilot_label(record.get("plan_tier")),
            version if re.fullmatch(r"\d+(?:\.\d+){1,3}", version) else None,
            _pilot_number(record.get("attach_rate_24h")),
            _pilot_number(record.get("completion_rate_24h")),
            _pilot_number(record.get("adherence_score")),
            *(level if level in ("full", "partial") else "none" for level in support),
        ))
    sessions = []
    try:
        with _pilot_db(workspace) as conn:
            now = datetime.now(timezone.utc)
            for session, lane, state, route, harness, role, heartbeat, spend, cap in _resident_sessions(conn):
                stamp = _pilot_timestamp(heartbeat)
                age = max(0, int((now - stamp).total_seconds())) if stamp else None
                sessions.append((
                    *map(_pilot_label, (lane, session, state, route, harness, role)),
                    age, _pilot_number(spend), _pilot_number(cap),
                ))
    except (sqlite3.OperationalError, FileNotFoundError):
        pass
    return FleetStatus(summary, harnesses, sessions)


def jobs_view(lane=None, harness=None, agent=None, status=None, limit=20, *, workspace=None) -> JobList:
    rows = []
    has_jobs = False
    try:
        with _pilot_db(workspace) as conn:
            has_jobs = conn.execute("SELECT 1 FROM daemon_jobs LIMIT 1").fetchone() is not None
            try:
                conn.execute("SELECT node_id, identity_id FROM lane_registry LIMIT 0")
                conn.execute("SELECT node_id, identity_id FROM sessions LIMIT 0")
            except sqlite3.OperationalError:
                lane_source = "'central-direct'"
                joins = ""
            else:
                lane_source = "COALESCE(l.node_id, 'central-direct')"
                joins = """
                    LEFT JOIN sessions AS s ON s.session_id = j.session_id
                    LEFT JOIN lane_registry AS l
                        ON l.node_id = s.node_id AND l.identity_id = s.identity_id
                """
            filters = ((lane_source, lane), ("j.harness", harness),
                       ("j.agent", agent), ("j.status", status))
            active = [(column, value) for column, value in filters if value]
            where = " AND ".join(f"{column} = ?" for column, _ in active) or "1"
            result = conn.execute(f"""
                SELECT j.job_id, j.status, {lane_source}, j.session_id,
                       j.harness, j.role, j.agent, j.task_type, j.purpose,
                       j.story_id, j.enqueued_at, j.completed_at, j.exit_code, j.handoff_count
                FROM daemon_jobs AS j {joins}
                WHERE {where}
                ORDER BY julianday(j.enqueued_at) DESC, j.job_id DESC
                LIMIT ?
            """, [*(value for _, value in active), max(0, limit)])
            for row in result:
                stamps = [_pilot_timestamp(value) for value in row[10:12]]
                rows.append((
                    *map(_pilot_label, row[:10]),
                    *(stamp.isoformat() if stamp else None for stamp in stamps),
                    *map(_pilot_number, row[12:]),
                ))
    except (sqlite3.OperationalError, FileNotFoundError):
        pass
    return JobList(rows, has_jobs)


def _pkg():
    """Package namespace tests and the Vizor daemon rebind."""
    import synlynk.viz as viz
    return viz


def report_issue_payload(route: str, meta: dict) -> dict:
    """Build the public-safe Vizor issue payload from allowlisted fields."""
    from synlynk.report_bundle import fingerprint

    route_path = urlsplit(str(route or "")).path or "/"
    version = str((meta or {}).get("version") or "unavailable")
    if not re.fullmatch(r"[A-Za-z0-9._+-]{1,64}", version):
        version = "unavailable"

    issue_fingerprint = str((meta or {}).get("fingerprint") or "")
    if not re.fullmatch(r"[0-9a-f]{12}", issue_fingerprint):
        issue_fingerprint = fingerprint([], f"vizor:{route_path}", 0, "")

    return {
        "route": route_path,
        "version": version,
        "fingerprint": issue_fingerprint,
    }


def load_workspace_sentinel_alerts(sentinel_path: str, *, active_only: bool = False) -> list:
    """Project sentinel.md into the Overview and SSE alert shape.

    The message text is the reproduction record. This function does not write
    the file and does not execute anything inside it.
    """
    from synlynk.sentinel import _iter_sentinel_alerts

    alerts = []
    try:
        parsed = _iter_sentinel_alerts(sentinel_path, active_only=active_only)
    except Exception:
        return []
    for alert in parsed:
        sev = alert.get("original_severity") or alert.get("severity") or "INFO"
        sev_upper = str(sev).strip().upper()
        if sev_upper in ("CRITICAL", "CRIT"):
            severity_out = "CRITICAL"
        elif sev_upper in ("WARNING", "WARN"):
            severity_out = "WARNING"
        else:
            severity_out = "INFO"
        raw_line = alert.get("raw_line") or ""
        alerts.append({
            "ts": alert.get("timestamp") or "",
            "pattern": alert.get("code") or "",
            "severity": severity_out,
            "resolved": "[RESOLVED]" in raw_line or alert.get("code") == "RESOLVED",
            "message": alert.get("message") or "",
            "raw_line": raw_line,
            "occurrences": int(alert.get("occurrences") or 1),
            "first_seen": alert.get("first_seen") or alert.get("timestamp") or "",
            "last_seen": alert.get("last_seen") or alert.get("timestamp") or "",
        })
    return alerts


def load_sentinel_acks(path: str) -> dict:
    """Read the ack sidecar. A missing or corrupt file is an empty ack set.

    Writes land in a later change. This reader must not create the file.
    """
    empty = {"version": 1, "acks": []}
    if not path or not os.path.isfile(path):
        return empty
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        import logging
        logging.getLogger(__name__).info("sentinel acks unreadable: %s", path)
        return {"version": 1, "acks": []}
    if not isinstance(data, dict) or not isinstance(data.get("acks"), list):
        import logging
        logging.getLogger(__name__).info("sentinel acks unreadable: %s", path)
        return {"version": 1, "acks": []}
    result = {"version": 1, "acks": data["acks"]}
    if data.get("slug") is not None:
        result["slug"] = str(data["slug"])
    return result


_ACK_LOCKS = {}
_ACK_LOCKS_GUARD = threading.Lock()


def _ack_lock(path: str):
    key = os.path.abspath(path)
    with _ACK_LOCKS_GUARD:
        return _ACK_LOCKS.setdefault(key, threading.Lock())


def save_sentinel_ack(path: str, row: dict, *, slug: str) -> dict:
    """Upsert one ack in a workspace-owned sidecar using atomic replace."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with _ack_lock(path):
        data = load_sentinel_acks(path)
        rows = list(data.get("acks") or [])
        kind = str(row.get("kind") or "")

        def _matches(existing: dict) -> bool:
            if str(existing.get("kind") or "") != kind:
                return False
            if kind == "occurrence":
                return list(existing.get("identity") or []) == list(row.get("identity") or [])
            return str(existing.get("code") or "").upper() == str(row.get("code") or "").upper()

        rows = [existing for existing in rows if not _matches(existing)]
        rows.append(dict(row))
        output = {"version": 1, "slug": str(slug), "acks": rows}
        fd, temporary = tempfile.mkstemp(
            prefix="sentinel-acks-", suffix=".tmp", dir=parent or "."
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(output, handle, indent=2)
                handle.write("\n")
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return output


def raise_sentinel_issue(slug: str, repo_path: str, group: dict) -> str:
    """Create one bounded support issue for a sentinel group."""
    code = str(group.get("code") or "UNPARSED").upper()
    count = int(group.get("count") or 1)
    brief = investigate_brief(slug, group)
    raw_lines = [
        str(member.get("raw_line") or "")
        for member in (group.get("members") or [])[:20]
        if member.get("raw_line")
    ]
    body_lines = [
        f"Workspace: {slug}",
        f"Code: {code}",
        f"Severity: {group.get('severity') or 'WARNING'}",
        f"First seen: {group.get('first_seen') or ''}",
        f"Last seen: {group.get('last_seen') or ''}",
        f"Count: {count}",
        "",
        "Sample alerts:",
        *[f"- {line}" for line in raw_lines],
        "",
        "Investigation brief:",
        "```json",
        json.dumps(brief, indent=2),
        "```",
    ]
    env = os.environ.copy()
    env.pop("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", None)
    argv = [
        "synlynk", "gh", "--role", "support", "--",
        "issue", "create",
        "--title", f"[support] sentinel: {code} ({count})",
        "--body", "\n".join(body_lines),
    ]
    result = subprocess.run(
        argv, capture_output=True, text=True, check=False, env=env,
        cwd=str(repo_path),
    )
    if result.returncode != 0:
        raise RuntimeError("gh failed")
    for line in reversed((result.stdout or "").splitlines()):
        candidate = line.strip()
        if candidate.startswith("https://"):
            return candidate
    raise RuntimeError("gh returned no issue URL")


def investigate_brief(slug: str, group: dict) -> dict:
    """Build the bounded, command-free clipboard payload for one group."""
    from synlynk.sentinel import _alert_identity, _extract_sentinel_agent

    code = str(group.get("code") or "UNPARSED").upper()
    members = list(group.get("members") or [])[:20]
    messages = [str(member.get("message") or "") for member in members]
    identities = [list(_alert_identity({
        "severity": member.get("severity"),
        "code": code if code != "UNPARSED" else "",
        "message": member.get("message") or "",
    })) for member in members]
    job_ids = []
    agents = []
    for member in members:
        source = " ".join((
            str(member.get("message") or ""),
            str(member.get("raw_line") or ""),
        ))
        for job_id in re.findall(r"\bjob-[0-9a-f]+\b", source, flags=re.IGNORECASE):
            if job_id not in job_ids and len(job_ids) < 20:
                job_ids.append(job_id)
        agent = _extract_sentinel_agent(str(member.get("raw_line") or ""))
        if agent and agent not in agents and len(agents) < 20:
            agents.append(agent)
    return {
        "slug": str(slug),
        "code": code,
        "severity": str(group.get("severity") or "WARNING").upper(),
        "count": int(group.get("count") or 0),
        "first_seen": str(group.get("first_seen") or ""),
        "last_seen": str(group.get("last_seen") or ""),
        "sample_messages": messages,
        "identities": identities,
        "job_ids": job_ids,
        "agents": agents,
    }


_SEV_RANK = {"CRITICAL": 3, "CRIT": 3, "WARNING": 2, "WARN": 2, "INFO": 1}


def _code_key(alert: dict) -> str:
    code = str(alert.get("pattern") or alert.get("code") or "").strip().upper()
    return code or "UNPARSED"


def _last_seen(alert: dict) -> str:
    return str(alert.get("last_seen") or alert.get("ts") or "")


def group_workspace_sentinel_alerts(alerts, acks=None, *, member_cap: int = 50) -> dict:
    """Split projected alerts into Active groups and Acked groups.

    ``acks`` is the sidecar object ``{"version": 1, "acks": [...]}`` or ``{}``.
    Occurrence / pattern hide rules are applied here so Overview and SSE share one shape.
    """
    from synlynk.sentinel import _alert_identity

    acks = acks or {}
    ack_rows = list(acks.get("acks") or [])
    active_alerts = [a for a in (alerts or []) if not a.get("resolved")]
    buckets = {}
    for alert in active_alerts:
        key = _code_key(alert)
        bucket = buckets.setdefault(key, [])
        bucket.append(alert)

    def _hidden(alert, code, pattern_rows):
        identity = list(_alert_identity({
            "severity": alert.get("severity"),
            "code": code if code != "UNPARSED" else "",
            "message": alert.get("message") or "",
        }))
        last = _last_seen(alert)
        for row in ack_rows:
            kind = row.get("kind")
            if kind == "occurrence" and list(row.get("identity") or []) == identity:
                watermark = str(row.get("last_seen_at_ack") or "")
                if not last or last <= watermark:
                    return True
            if row in pattern_rows:
                watermark = str(row.get("last_seen_at_ack") or "")
                if not last or last <= watermark:
                    return True
        return False

    def _pack(code, members, collapsed_default):
        count = sum(int(m.get("occurrences") or 1) for m in members)
        firsts = [m.get("first_seen") or m.get("ts") or "" for m in members]
        lasts = [_last_seen(m) for m in members]
        worst = max(members, key=lambda m: _SEV_RANK.get(str(m.get("severity") or "").upper(), 0))
        shown = members[:member_cap]
        return {
            "code": code,
            "severity": str(worst.get("severity") or "WARNING").upper(),
            "count": count,
            "first_seen": min((x for x in firsts if x), default=""),
            "last_seen": max((x for x in lasts if x), default=""),
            "collapsed": bool(collapsed_default if collapsed_default is not None else count > 3),
            "members": shown,
            "hidden_member_count": max(0, len(members) - len(shown)),
        }

    groups = []
    acked = []
    for code, members in buckets.items():
        pattern_rows = []
        for row in ack_rows:
            if row.get("kind") not in ("pattern", "group"):
                continue
            if str(row.get("code") or "").upper() != code:
                continue
            watermark = str(row.get("last_seen_at_ack") or "")
            if not any(_last_seen(member) and _last_seen(member) > watermark for member in members):
                pattern_rows.append(row)
        visible = [m for m in members if not _hidden(m, code, pattern_rows)]
        hidden = [m for m in members if _hidden(m, code, pattern_rows)]
        if visible:
            packed = _pack(code, visible, None)
            packed["collapsed"] = packed["count"] > 3
            groups.append(packed)
        if hidden:
            packed = _pack(code, hidden, True)
            packed["collapsed"] = True
            acked.append(packed)
    groups.sort(key=lambda g: (-_SEV_RANK.get(g["severity"], 0), -g["count"], g["code"]))
    acked.sort(key=lambda g: g["code"])
    return {
        "groups": groups,
        "acked": acked,
        "active_count": sum(g["count"] for g in groups),
        "acked_count": sum(g["count"] for g in acked),
    }


def collect_data(*, db_path: Optional[str] = None) -> dict:
    """Collect workspace-owned goal data from an explicitly scoped ledger.

    Goal reads must not fall back to the process CWD: the Vizor daemon can be
    serving several workspaces while its own CWD is unrelated (and may be
    ``/``).  A missing or unusable path is an empty, safe read.
    """
    if not db_path:
        return {"goals": []}
    try:
        from synlynk import governs_engine

        with _pkg()._open_state_db(db_path=db_path, read_only=True) as conn:
            goals = governs_engine.scoped_goals(conn, status="active")
            product_id = governs_engine.workspace_product_id(conn)
        return {
            "product_id": product_id,
            "goals": [
                {
                    **goal,
                    "id": goal.get("goal_id"),
                }
                for goal in goals
            ]
        }
    except Exception:
        return {"goals": []}

def _load_workspace_repos(config: dict) -> list:
    """Read the multi-repo list from the workspace config, defaulting to the 'default' workspace."""
    ws_name = config.get("workspace_name") or "default"
    ws_config_path = os.path.expanduser(f"~/.synlynk/workspaces/{ws_name}/config.json")
    if not os.path.exists(ws_config_path):
        ws_config_path = os.path.join(".synlynk", "workspaces", ws_name, "config.json")
    try:
        with open(ws_config_path) as f:
            ws_config = json.load(f)
        return ws_config.get("repos", [])
    except Exception:
        return []


def _load_workspace_map() -> dict:
    """Read typed edges between repos from .synlynk/vizor-workspace-map.json."""
    try:
        with open(_pkg().VIZ_WORKSPACE_MAP_PATH) as f:
            data = json.load(f)
        return {"edges": data.get("edges", []), "edge_types": data.get("edge_types", {})}
    except Exception:
        return {"edges": [], "edge_types": {}}


def _repo_github_url(repo_path: str) -> Optional[str]:
    """Derive an https://github.com/<org>/<repo> URL from the repo's origin remote, if any."""
    try:
        result = subprocess.run(
            ["git", "-C", repo_path, "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return None
        url = result.stdout.strip()
    except Exception:
        return None
    if url.startswith("git@github.com:"):
        slug = url[len("git@github.com:"):]
    elif "github.com/" in url:
        slug = url.split("github.com/", 1)[1]
    else:
        return None
    slug = slug[:-4] if slug.endswith(".git") else slug
    return f"https://github.com/{slug}" if slug else None


def _load_pending_approvable_prs() -> list[dict]:
    """Return open, non-draft PRs that GitHub currently considers clean."""
    try:
        result = subprocess.run(
            [
                "gh", "pr", "list", "--state", "open",
                "--json", "number,isDraft,mergeStateStatus",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    try:
        pull_requests = json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(pull_requests, list):
        return []
    return [
        pull_request
        for pull_request in pull_requests
        if isinstance(pull_request, dict)
        and not pull_request.get("isDraft")
        and pull_request.get("mergeStateStatus") == "CLEAN"
    ]


def _merge_routes_through_reviewer_dispatch() -> bool:
    """Whether policy delegates every merge to a review role."""
    try:
        from synlynk.policy import load_policy

        can_merge = load_policy(repo_path=os.getcwd()).get("merge_authority", {}).get("can_merge", [])
    except Exception:
        return False
    if not isinstance(can_merge, list) or not can_merge:
        return False
    return set(can_merge).issubset({"qa", "reviewer", "architect"})

def generate_viz_data(db_path: Optional[str] = None) -> dict:
    def _ts() -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def _workspace_name() -> str:
        try:
            with open(".synlynk/config.json") as f:
                config = json.load(f)
        except Exception:
            config = {}
        return config.get("project_name") or os.path.basename(os.getcwd()) or "workspace"

    def _load_action_history() -> list:
        actions = []
        try:
            with open(".synlynk/events.jsonl") as f:
                for line in f:
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(event, dict):
                        actions.append(event)
        except (OSError, TypeError):
            pass
        return actions

    def _collect_worktrees() -> dict:
        """Project the worktree audit into the Observatory JSON shape."""
        empty = {
            "items": [],
            "active": 0,
            "safe": 0,
            "needs_review": 0,
            "dirty_orphan": 0,
        }
        try:
            from synlynk.worktree import _collect_verdicts, _get_repo_root

            main_repo_path = _get_repo_root()
            verdicts = _collect_verdicts(main_repo_path, os.getcwd(), gh_available=False)
        except Exception:
            return empty

        items = []
        counts = {key: 0 for key in empty if key != "items"}
        for verdict in verdicts:
            raw_verdict = str(getattr(verdict, "verdict", "") or "")
            reason = str(getattr(verdict, "reason", "") or "")
            if raw_verdict == "safe":
                status = "safe"
            elif raw_verdict == "needs-review":
                status = "needs-review"
            elif any(token in reason.lower() for token in ("dirty", "artifact", "orphan", "missing")):
                status = "dirty-artifact"
            else:
                status = "active"
            counts[{
                "safe": "safe",
                "needs-review": "needs_review",
                "dirty-artifact": "dirty_orphan",
                "active": "active",
            }[status]] += 1
            items.append({
                "path": getattr(verdict, "path", ""),
                "branch": getattr(verdict, "branch", ""),
                "verdict": raw_verdict,
                "status": status,
                "reason": reason,
                "nested_under": getattr(verdict, "nested_under", None),
            })
        return {"items": items, **counts}

    def _base_data() -> dict:
        observatory = build_job_observatory_snapshot()
        observatory["worktrees"] = _collect_worktrees()
        repos = list(workspace_repos)
        for repo in repos:
            repo["active_dream_count"] = active_story_count if len(repos) == 1 else 0
        try:
            views_conn = _pkg()._get_db()
            try:
                file_tree = _query_repo_file_tree(conn=views_conn)
                workspace_views = build_workspace_views_snapshot(views_conn, os.getcwd())
            finally:
                views_conn.close()
        except Exception:
            file_tree = {"name": ".", "dirs": {}, "files": []}
            workspace_views = {
                "product": {"nodes": [], "edges": []},
                "logical": {"nodes": [], "edges": []},
                "infra": {"nodes": [], "edges": []},
            }
        return {
            "workspace": {
                "name": _workspace_name(),
                "updated_at": _ts(),
                "repos": repos,
            },
            "workspace_views": workspace_views,
            "goals": collect_data(db_path=db_path).get("goals", []),
            "spec_verifications": _load_spec_verifications(),
            "dreams": [],
            "costs": {"total_usd": 0.0, "total_usd_estimated": 0.0, "by_agent": {}, "by_stage": {}},
            "agents": {},
            "workspace_agents": _load_workspace_agents(),
            "maintainer_ops": _load_role_ops_data("maintainer"),
            "archetypes": _load_archetypes(),
            "workflow_edges": _load_workflow_edges(),
            "capability_registry": _load_capability_registry(),
            "workspace_map": _load_workspace_map(),
            "file_tree": file_tree,
            "notes": _load_json_optional(_pkg().VIZ_NOTES_PATH, default={}),
            "jobs": observatory.get("jobs", []),
            "actions": _load_action_history(),
            "pending_approvable_prs": _load_pending_approvable_prs(),
            "reviewer_dispatch": _merge_routes_through_reviewer_dispatch(),
            "ecosystem": {},
            "observatory": observatory,
        }

    def _minimal_data() -> dict:
        data = _base_data()
        data["telemetry"] = {"recent": [], "sentinel_alerts": []}
        data["journeys"] = []
        return data

    def _load_json_optional(path: str, default):
        try:
            with open(path) as f:
                return json.load(f)
        except Exception:
            return default

    def _load_config() -> dict:
        try:
            with open(".synlynk/config.json") as f:
                return json.load(f)
        except Exception:
            return {}

    def _load_capability_registry() -> list:
        from synlynk import capability_registry
        try:
            native_caps = capability_registry.load_native_capabilities()
        except ValueError:
            native_caps = []
        try:
            local_caps = capability_registry.load_local_capabilities()
        except ValueError:
            local_caps = []
        return native_caps + local_caps

    _ENFORCED_AUTHORITIES = {"worktree_cleanup", "release_cut", "policy_sync", "approve_priority"}

    def _load_archetypes() -> list:
        try:
            from synlynk.db import _get_db
            from synlynk.archetypes import list_archetypes
            conn = _get_db()
            try:
                return list_archetypes(conn)
            finally:
                conn.close()
        except Exception:
            return []

    def _load_workflow_edges() -> list:
        try:
            from synlynk.db import _get_db
            conn = _get_db()
            try:
                rows = conn.execute(
                    "SELECT edge_id, source_agent_id, target_agent_id, edge_type, properties_json FROM agent_workflow_edges"
                ).fetchall()
                return [
                    {
                        "edge_id": r[0],
                        "source_agent_id": r[1],
                        "target_agent_id": r[2],
                        "edge_type": r[3],
                        "properties_json": r[4],
                    }
                    for r in rows
                ]
            finally:
                conn.close()
        except Exception:
            return []

    def _load_role_ops_data(role_slug: str) -> Optional[dict]:
        """Build Role Operations Panel data if role_slug has registered actions."""
        try:
            import synlynk.maintainer  # noqa: F401 - ensures maintainer actions are registered
            from synlynk.maintainer_registry import build_maintainer_ops_data, registered_actions

            if not registered_actions(role_slug=role_slug):
                return None
            return build_maintainer_ops_data(role_slug, repo_root=".")
        except Exception:
            return None

    def _load_workspace_agents() -> list:
        """Project the durable agent registry into the Vizor data shape."""
        from synlynk import agent_store, charter_schema

        try:
            registry = agent_store.list_agents()
        except Exception:
            return []
        projected = []
        for entry in registry:
            if not isinstance(entry, dict):
                continue
            aliases = entry.get("aliases") or []
            role = next(
                (alias.get("value") for alias in aliases
                 if isinstance(alias, dict) and alias.get("kind") == "role_slug"),
                "",
            )
            if not role:
                continue
            try:
                charter, revision = agent_store.read_charter(entry.get("agent_id", ""))
            except Exception:
                charter, revision = "", 0
            if not charter:
                try:
                    from synlynk import agent_cli
                    charter = agent_cli.SEED_CHARTERS.get(role, "")
                except Exception:
                    charter = ""
            metadata_text, body = charter_schema.split_frontmatter(charter)
            metadata = charter_schema.parse_frontmatter(metadata_text or "")
            harnesses = metadata.get("harnesses") or metadata.get("target_harnesses") or []
            if isinstance(harnesses, str):
                harnesses = [item.strip() for item in harnesses.strip("[]").split(",") if item.strip()]
            raw_authorities = metadata.get("autonomous_authorities") or []
            authorities = [
                {"name": a, "enforced": a in _ENFORCED_AUTHORITIES}
                for a in (raw_authorities if isinstance(raw_authorities, list) else [])
            ]
            projected.append({
                "agent_id": entry.get("agent_id", ""),
                "role": role,
                "durability": metadata.get("durability", "dispatch-only"),
                "target_harnesses": list(harnesses) if isinstance(harnesses, list) else [],
                "autonomous_authorities": authorities,
                "charter": charter,
                "charter_excerpt": " ".join(body.strip().split())[:220],
                "charter_revision": revision,
                "disabled": bool(entry.get("disabled")),
                "created_at": entry.get("created_at", ""),
                "ops_data": _load_role_ops_data(role),
            })
        return projected

    def _normalize_stage(name: str) -> str:
        key = (name or "").strip().lower()
        aliases = {
            "dream": "goal",
            "design": "visualize",
            "plan": "open",
            "work": "execute",
            "build": "execute",
            "ship": "release",
            "maintain": "sustain",
            "engage": "execute",
        }
        return aliases.get(key, key)

    _KNOWN_AGENTS = {"claude", "agy", "codex", "grok", "muse"}

    def _looks_like_stage_label(name: str) -> bool:
        # Reject anything that isn't a known agent name — stories.phase is repurposed
        # and often contains stage labels, arc versions, or roadmap cluster names
        return name.lower().strip() not in _KNOWN_AGENTS

    def _empty_agent_bucket() -> dict:
        return {
            "tasks_done": 0,
            "tasks_active": 0,
            "total_usd": 0.0,
            "success_rate": 0.0,
            "alert_count": 0,
        }

    def _read_support_files() -> dict:
        data = _base_data()
        data["telemetry"] = {
            "recent": _load_recent_telemetry(),
            "sentinel_alerts": _load_sentinel_alerts(),
        }
        data["journeys"] = _load_journeys()
        return data

    def _load_recent_telemetry() -> list:
        try:
            with open(".synlynk/telemetry.json") as f:
                rows = json.load(f)
        except Exception:
            return []
        if not isinstance(rows, list):
            return []
        recent = []
        for row in rows[-20:]:
            if not isinstance(row, dict):
                continue
            recent.append({
                "ts": row.get("ts") or row.get("timestamp") or "",
                "agent": row.get("agent") or "",
                "duration_s": float(row.get("duration_s") or 0.0),
                "exit_code": int(row.get("exit_code") or 0),
                "cost_usd": float(row.get("cost_usd") or 0.0),
            })
        return recent

    def _load_sentinel_alerts() -> list:
        return load_workspace_sentinel_alerts(".synlynk/sentinel.md")

    def _load_spec_verifications(limit: int = 20) -> list:
        try:
            rows = _pkg()._get_db().execute(
                "SELECT payload_json FROM events "
                "WHERE event_type='spec_verified' ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        except Exception:
            return []
        verifications = []
        for (payload_json,) in rows:
            try:
                payload = json.loads(payload_json)
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                verifications.append(payload)
        return verifications

    def _load_journeys() -> list:
        journeys_dir = os.path.join("docs", "journeys")
        if not os.path.isdir(journeys_dir):
            return []
        journeys = []
        for filename in sorted(os.listdir(journeys_dir)):
            if not filename.endswith(".md"):
                continue
            path = os.path.join(journeys_dir, filename)
            try:
                with open(path) as f:
                    lines = f.read().splitlines()
            except Exception:
                continue
            name = None
            current_step = None
            steps = []
            for line in lines:
                if name is None and line.startswith("# "):
                    name = line[2:].strip()
                    continue
                if line.startswith("## "):
                    if current_step:
                        steps.append(current_step)
                    current_step = {
                        "screen": line[3:].strip(),
                        "route": "",
                        "desc": "",
                        "agent": "",
                        "stage": "",
                    }
                    continue
                if current_step and ":" in line:
                    key, _, value = line.partition(":")
                    key = key.strip().lower()
                    value = value.strip()
                    if key in current_step:
                        current_step[key] = value
            if current_step:
                steps.append(current_step)
            if name is not None:
                journeys.append({"id": os.path.splitext(filename)[0], "name": name, "steps": steps})
        return journeys

    def _get_latest_capability_agent(conn, story_id: str) -> str:
        try:
            row = conn.execute(
                "SELECT agent FROM capability_ratings WHERE story_id=? ORDER BY ts DESC, id DESC LIMIT 1",
                (story_id,),
            ).fetchone()
        except Exception:
            return ""
        return row[0] if row and row[0] else ""

    def _story_cost_actual(conn, story_id: str) -> float:
        try:
            rows = conn.execute(
                "SELECT COALESCE(SUM(total_cost_usd), 0) FROM cost_entries_effective WHERE notes LIKE ?",
                (f"%{story_id}%",),
            ).fetchone()
        except Exception:
            return 0.0
        return float(rows[0] or 0.0) if rows else 0.0

    def _dream_cost_breakdown(conn, dream_id: str) -> tuple:
        try:
            rows = conn.execute(
                "SELECT COALESCE(SUM(total_cost_usd), 0), cost_source FROM cost_entries_effective "
                "WHERE notes LIKE ? GROUP BY cost_source",
                (f"%{dream_id}%",),
            ).fetchall()
        except Exception:
            return 0.0, 0.0
        total = 0.0
        prov_estimated = 0.0
        for amount, cost_source in rows:
            amount = float(amount or 0.0)
            total += amount
            if cost_source != "actual":
                prov_estimated += amount
        return total, prov_estimated

    def _story_cost_est(tokens) -> Optional[float]:
        if tokens is None:
            return None
        try:
            return float(tokens) / 1000.0 * 0.003
        except Exception:
            return None

    def _stage_order_key(row) -> int:
        try:
            return int(row[0])
        except Exception:
            return 0

    from synlynk import uxcore

    config = _load_config()
    workspace_repos = [
        {**repo, "github_url": _repo_github_url(repo["path"])}
        for repo in _load_workspace_repos(config)
    ]
    active_story_count = 0

    try:
        conn = (
            _pkg()._open_state_db(db_path=db_path, read_only=True)
            if db_path
            else _pkg()._get_db()
        )
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')").fetchall()
        }
        db_path = None
        try:
            row = conn.execute("PRAGMA database_list").fetchone()
            db_path = row[2] if row else None
        except Exception:
            pass
    except Exception:
        return _minimal_data()

    if len(workspace_repos) == 1:
        try:
            active_story_count = conn.execute(
                "SELECT COUNT(*) FROM stories WHERE status = 'active'"
            ).fetchone()[0]
        except Exception:
            active_story_count = 0

    required_tables = {"roadmap_arcs", "roadmap_phases", "stories", "cost_entries"}
    if not required_tables.issubset(tables):
        try:
            conn.close()
        except Exception:
            pass
        return _minimal_data()
    data = _read_support_files()

    try:
        conn.close()
    except Exception:
        pass

    original_uxcore_get_db = uxcore._get_db
    if db_path:
        # db_path came from the already-selected connection above. Re-open it
        # through the central resolver in read-only mode so Vizor never
        # discovers or mutates a second ledger.
        uxcore._get_db = lambda: _pkg()._open_state_db(db_path=db_path, read_only=True)
    else:
        uxcore._get_db = _pkg()._get_db
    try:
        costs = uxcore.get_costs()
        dreams_typed = uxcore.get_gantt_data()
        fleet = uxcore.get_fleet_state()
    except uxcore.UxCoreError:
        return _minimal_data()
    finally:
        uxcore._get_db = original_uxcore_get_db

    data["costs"] = {
        "total_usd": costs.total_usd,
        "total_usd_estimated": costs.total_usd_estimated,
        "by_agent": costs.by_agent,
        "by_stage": costs.by_stage,
    }
    data["agents"] = {
        agent: {
            "tasks_done": bucket.tasks_done,
            "tasks_active": bucket.tasks_active,
            "total_usd": bucket.total_usd,
            "success_rate": bucket.success_rate,
            "alert_count": bucket.alert_count,
        }
        for agent, bucket in fleet.items()
    }
    data["releases"] = [
        {
            "id": dream.id,
            "name": dream.name,
            "status": dream.status,
            "cost_total": dream.cost_total,
            "cost_total_estimated": dream.cost_total_estimated,
            "cost_est": dream.cost_est,
            "target_date": getattr(dream, "target_date", None),
            "goal_id": getattr(dream, "goal_id", None),
            "goal_outcome": getattr(dream, "goal_outcome", None),
            "stages": [
                {
                    "key": stage.key,
                    "status": stage.status,
                    "agents": stage.agents,
                    "start_frac": stage.start_frac,
                    "width_frac": stage.width_frac,
                    "cost_actual": stage.cost_actual,
                    "cost_est": stage.cost_est,
                    "tasks": [
                        {
                            "id": task.id,
                            "name": task.name,
                            "agent": task.agent,
                            "status": task.status,
                            "cost_est": task.cost_est,
                            "cost_actual": task.cost_actual,
                            "cost_prov_estimated": task.cost_prov_estimated,
                            "note": data["notes"].get(task.id)
                            if isinstance(data["notes"], dict)
                            else None,
                        }
                        for task in stage.tasks
                    ],
                }
                for stage in dream.stages
            ],
        }
        for dream in dreams_typed
    ]
    data["dreams"] = data["releases"]

    data["ecosystem"] = _load_ecosystem()

    try:
        conn.close()
    except Exception:
        pass
    return data


# --- T29.2 Scorecard (read-only, GA pilot) -----------------------------------
#
# Groups ``capability_ratings`` by reconciled harness key. ``agent`` values
# may hold canonical harness names (``codex``) or dispatch-string keys
# (``dispatch/codex/job-0001``, ``codex:review``, ``claude-sonnet``); only
# the reconciled canonical key ever crosses the HTTP boundary — raw agent
# strings are never echoed. No cross-workspace comparison output: one row
# per harness, no workspace fields, no rankings.

SCORECARD_MIN_SAMPLES = 5

SCORECARD_EMPTY_MESSAGE = (
    "No capability samples yet. Samples are recorded when dispatched "
    "jobs complete — run `synlynk dispatch` to generate the first samples."
)


def _scorecard_canonical_harnesses() -> tuple:
    """Canonical harness keys, matching the keys used in Status rows."""
    try:
        from synlynk._constants import HARNESS_CAPABILITY_BASELINES

        return tuple(HARNESS_CAPABILITY_BASELINES)
    except Exception:
        return ("claude", "codex", "agy", "grok")


def reconcile_harness_key(agent, *, canonical_harnesses=None) -> Optional[str]:
    """Normalize a ``capability_ratings.agent`` value to a canonical harness.

    Returns the canonical harness key (``claude``, ``codex``, ``agy``,
    ``grok``, or a key present in ``canonical_harnesses``) or ``None`` when
    the value matches no known harness.
    """
    canonical = (
        tuple(canonical_harnesses)
        if canonical_harnesses is not None
        else _scorecard_canonical_harnesses()
    )
    if not isinstance(agent, str):
        return None
    text = agent.strip().lower()
    if not text:
        return None
    if text in canonical:
        return text
    for separator in ("/", ":", "."):
        for part in text.split(separator):
            if part.strip() in canonical:
                return part.strip()
    first = re.split(r"[-_]", text, maxsplit=1)[0].strip()
    if first in canonical:
        return first
    base = os.path.basename(text)
    if base in canonical:
        return base
    return None


def _scorecard_median(values) -> Optional[float]:
    clean = [value for value in values if value is not None]
    if not clean:
        return None
    return statistics.median(clean)


def scorecard_view(rows, *, status_agents=None) -> dict:
    """Build the Scorecard payload from ``capability_ratings``-shaped rows.

    Each row needs ``agent``, ``quality``, ``pr_review_cycles``,
    ``dispatch_rework``, ``micro_rework``, ``test_pass_rate`` and ``ts``.
    Harnesses below ``SCORECARD_MIN_SAMPLES`` render ``unmeasured`` with
    suppressed medians. Zero samples overall render an actionable empty
    state naming the filling command.
    """
    canonical = tuple(
        dict.fromkeys(
            [
                str(agent).strip().lower()
                for agent in (status_agents or [])
                if isinstance(agent, str) and agent.strip()
            ]
            + list(_scorecard_canonical_harnesses())
        )
    )
    groups: dict = {}
    encounter_order: list = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = reconcile_harness_key(row.get("agent"), canonical_harnesses=canonical)
        if key is None:
            continue
        if key not in groups:
            groups[key] = []
            encounter_order.append(key)
        groups[key].append(row)
    wanted: list = []
    for agent in status_agents or []:
        key = reconcile_harness_key(agent, canonical_harnesses=canonical)
        if key is not None and key not in wanted:
            wanted.append(key)
    harnesses = wanted + [key for key in encounter_order if key not in wanted]

    view_rows = []
    for harness in harnesses:
        samples = groups.get(harness, [])
        count = len(samples)
        measured = count >= SCORECARD_MIN_SAMPLES
        test_rates = [
            sample.get("test_pass_rate")
            for sample in samples
            if sample.get("test_pass_rate") is not None
        ]
        stamps = [
            parsed
            for sample in samples
            if (parsed := _pilot_timestamp(sample.get("ts"))) is not None
        ]
        view_rows.append(
            {
                "harness": harness,
                "samples": count,
                "status": "measured" if measured else "unmeasured",
                "quality_median": (
                    _scorecard_median([s.get("quality") for s in samples])
                    if measured
                    else None
                ),
                "review_cycle_median": (
                    _scorecard_median(
                        [s.get("pr_review_cycles") for s in samples]
                    )
                    if measured
                    else None
                ),
                "dispatch_rework": sum(
                    (sample.get("dispatch_rework") or 0) for sample in samples
                ),
                "micro_rework": sum(
                    (sample.get("micro_rework") or 0) for sample in samples
                ),
                "test_pass_avg": (
                    sum(test_rates) / len(test_rates) if test_rates else None
                ),
                "last_sample": (
                    max(stamps).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if stamps
                    else None
                ),
            }
        )

    total = sum(row["samples"] for row in view_rows)
    return {
        "rows": view_rows,
        "empty": total == 0,
        "empty_message": SCORECARD_EMPTY_MESSAGE if total == 0 else "",
        "min_samples": SCORECARD_MIN_SAMPLES,
    }


def scorecard_rows_from_conn(conn) -> list:
    """Read ``capability_ratings`` rows for :func:`scorecard_view`.

    A missing table reads as zero rows (actionable empty state), never an
    error.
    """
    try:
        cursor = conn.execute(
            "SELECT agent, quality, pr_review_cycles, dispatch_rework, "
            "micro_rework, test_pass_rate, ts FROM capability_ratings"
        )
    except Exception:
        return []
    columns = [description[0] for description in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def scorecard_data(repo_path: str = ".", *, workspace=None) -> dict:
    """Scorecard payload for one workspace product ledger (read-only)."""
    snapshot = _load_ecosystem(workspace) or {}
    agents = snapshot.get("agents")
    status_agents = list(agents.keys()) if isinstance(agents, dict) else []
    rows = []
    try:
        if workspace is not None or str(repo_path) == ".":
            with _pilot_db(workspace) as conn:
                rows = scorecard_rows_from_conn(conn)
        else:
            from synlynk.board import _open_product_db

            conn, _slug = _open_product_db(str(repo_path), read_only=True)
            try:
                rows = scorecard_rows_from_conn(conn)
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
    except Exception:
        rows = []
    return scorecard_view(rows, status_agents=status_agents)

