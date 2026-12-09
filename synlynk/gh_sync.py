"""GitHub-native sync for roadmap/story/decision rows (gh:#2653 design).

Renders already-authoritative state.db rows onto GitHub Milestones/Issues
(Pattern A: core primitives only, no Projects v2 custom fields -- see the
design spec's "Why Pattern A, not Pattern B" section). github_sync_map is
a cache of GitHub-side facts, never a second source of truth.
"""

import hashlib
import json
import os
import re
import sys
import time

from synlynk.gh_shim import run_gh


_SECONDARY_RATE_LIMIT_MARKER = "secondary rate limit"
_RATE_LIMIT_BACKOFF_SECONDS = (60, 120, 240)


def _content_hash(fields: dict) -> str:
    """Stable hash of the fields that determine a synced item's rendered content."""
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _gh_api_json(args: list, role: str = "pm", **kwargs):
    """Run ``gh api <args>`` and parse JSON stdout.

    Raises RuntimeError on failure. Retries with increasing backoff when
    GitHub's secondary (abuse-detection) rate limit is hit; any other failure
    raises immediately.
    """
    env = kwargs.pop("env", None)
    env = dict(env) if env is not None else dict(os.environ)
    env["SYNLYNK_GH_ROLE"] = role

    attempt = 0
    while True:
        result = run_gh(
            ["api"] + args, capture_output=True, text=True, env=env, **kwargs
        )
        if result.returncode == 0:
            break
        if (
            _SECONDARY_RATE_LIMIT_MARKER in result.stderr.lower()
            and attempt < len(_RATE_LIMIT_BACKOFF_SECONDS)
        ):
            time.sleep(_RATE_LIMIT_BACKOFF_SECONDS[attempt])
            attempt += 1
            continue
        raise RuntimeError(f"gh api {args} failed: {result.stderr.strip()}")

    if not result.stdout.strip():
        return None
    return json.loads(result.stdout)


_STATUS_LABELS = {"deferred": "status:deferred", "superseded": "status:superseded"}
_CLOSED_STATUSES = {"shipped", "superseded"}
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TITLE_MAX_LEN = 240  # Headroom under GitHub's practical 256-character limit.




def story_arc_version(conn, story_id: str) -> str | None:
    """Return the roadmap arc containing a story through its linked goal or phase."""
    try:
        row = conn.execute(
            """
            SELECT arc_version
            FROM (
                SELECT g.arc_version, 0 AS link_order
                FROM stories s
                JOIN goals g ON g.goal_id = s.goal_id
                WHERE s.story_id = ?
                UNION ALL
                SELECT g.arc_version, 1 AS link_order
                FROM goal_contributions gc
                JOIN goals g ON g.goal_id = gc.goal_id
                WHERE gc.story_id = ?
            )
            WHERE arc_version IS NOT NULL
            ORDER BY link_order
            LIMIT 1
            """,
            (story_id, story_id),
        ).fetchone()
        if row and row[0]:
            return row[0]
    except Exception:
        pass
    try:
        phase = conn.execute(
            "SELECT arc_version FROM roadmap_phases WHERE story_id=?", (story_id,)
        ).fetchone()
        if phase and phase[0]:
            return phase[0]
    except Exception:
        pass
    return None

def _render_arc_description(conn, arc_uid: str) -> str:
    notes_row = conn.execute(
        "SELECT notes FROM roadmap_arcs WHERE arc_uid=?",
        (arc_uid,),
    ).fetchone()
    notes = (notes_row[0] or "").strip() if notes_row else ""
    phases = conn.execute(
        "SELECT phase_title, status FROM roadmap_phases "
        "WHERE arc_version = (SELECT version FROM roadmap_arcs WHERE arc_uid=?) "
        "ORDER BY id ASC",
        (arc_uid,),
    ).fetchall()
    rollup = _cost_rollup_for_arc(conn, arc_uid)
    lines = []
    if notes:
        lines.append(notes)
        lines.append("")
    lines.extend(
        f"- [{'x' if status == 'done' else ' '}] {title}" for title, status in phases
    )
    lines.append("")
    lines.append(
        f"**Cost rollup:** ${rollup['actual_usd']:.2f} actual "
        f"across {rollup['entry_count']} entries "
        f"({rollup['unresolved_count']} unattributed)"
    )
    return "\n".join(lines)


def _arc_sync_fields(conn, arc_uid: str) -> dict:
    arc_cols = {row[1] for row in conn.execute("PRAGMA table_info(roadmap_arcs)").fetchall()}
    # The milestone title must carry the semver release target, not the sequential
    # arc-N display label introduced by m0043 (spec 2026-12-02, line 63).
    anchor_sel = "release_anchor" if "release_anchor" in arc_cols else "NULL"
    row = conn.execute(
        f"SELECT version, title, status, target_date, {anchor_sel} FROM roadmap_arcs WHERE arc_uid=?",
        (arc_uid,),
    ).fetchone()
    version, title, status, target_date, release_anchor = row
    return {
        "title": release_anchor or version,
        "state": "closed" if status in _CLOSED_STATUSES else "open",
        "due_on": target_date,
        "description": _render_arc_description(conn, arc_uid),
    }


def _find_milestone_by_title(
    owner: str, repo: str, title: str, role: str = "pm"
) -> dict | None:
    """Look up an existing GitHub milestone by exact title match, or None."""
    milestones = _gh_api_json(
        [
            f"repos/{owner}/{repo}/milestones",
            "--method",
            "GET",
            "-fstate=all",
            "-fper_page=100",
        ],
        role=role,
    )
    if not milestones:
        return None
    for milestone in milestones:
        if milestone.get("title") == title:
            return milestone
    return None


def sync_arc(conn, arc_uid: str, owner: str, repo: str, role: str = "pm") -> None:
    from synlynk.roadmap_identity import resolve_arc_uid

    resolved_uid = resolve_arc_uid(conn, arc_uid)
    row = conn.execute(
        "SELECT version, status, is_milestone_eligible FROM roadmap_arcs WHERE arc_uid=?",
        (resolved_uid,),
    ).fetchone()
    if row is None:
        return  # arc_uid unresolvable (e.g. diverged arc_version group) -- skip, doctor already warns
    version, status, eligible = row
    if not eligible:
        return

    fields = _arc_sync_fields(conn, resolved_uid)
    new_hash = _content_hash(fields)

    mapped = conn.execute(
        "SELECT github_number, content_hash FROM github_sync_map "
        "WHERE entity_type='roadmap_arc' AND entity_id=?",
        (resolved_uid,),
    ).fetchone()

    if mapped and mapped[1] == new_hash:
        return  # nothing changed since last sync

    payload = {
        "title": fields["title"],
        "state": fields["state"],
        "description": fields["description"],
    }
    if fields["due_on"] and _ISO_DATE_RE.match(fields["due_on"]):
        payload["due_on"] = f"{fields['due_on']}T00:00:00Z"

    if mapped:
        github_number = mapped[0]
        live_milestone = _gh_api_json(
            [
                f"repos/{owner}/{repo}/milestones/{github_number}",
                "--method",
                "GET",
            ],
            role=role,
        )
        live_title = live_milestone.get("title") if live_milestone else None
        if live_title != fields["title"]:
            print(
                f"warning: stale mapping for arc {resolved_uid}: expected mapped milestone "
                f"title {fields['title']!r}, found {live_title!r}",
                file=sys.stderr,
            )
            mapped = None
        else:
            result = _gh_api_json(
                [f"repos/{owner}/{repo}/milestones/{github_number}", "--method", "PATCH"]
                + [f"-f{k}={v}" for k, v in payload.items()],
                role=role,
            )
            node_id = result.get("node_id") if result else None

    if not mapped:
        existing = _find_milestone_by_title(owner, repo, fields["title"], role=role)
        if existing is not None:
            github_number = existing["number"]
            result = _gh_api_json(
                [
                    f"repos/{owner}/{repo}/milestones/{github_number}",
                    "--method",
                    "PATCH",
                ]
                + [f"-f{k}={v}" for k, v in payload.items()],
                role=role,
            )
            node_id = result.get("node_id") if result else existing.get("node_id")
        else:
            result = _gh_api_json(
                [f"repos/{owner}/{repo}/milestones", "--method", "POST"]
                + [f"-f{k}={v}" for k, v in payload.items()],
                role=role,
            )
            github_number = result["number"]
            node_id = result.get("node_id")

    conn.execute(
        "INSERT INTO github_sync_map (entity_type, entity_id, github_number, github_node_id, content_hash, last_synced_at) "
        "VALUES ('roadmap_arc', ?, ?, ?, ?, datetime('now')) "
        "ON CONFLICT(entity_type, entity_id) DO UPDATE SET "
        "github_number=excluded.github_number, github_node_id=excluded.github_node_id, "
        "content_hash=excluded.content_hash, last_synced_at=excluded.last_synced_at",
        (resolved_uid, github_number, node_id, new_hash),
    )
    conn.commit()

    label = _STATUS_LABELS.get(status)
    if label:
        try:
            _gh_api_json(
                [
                    f"repos/{owner}/{repo}/issues/{github_number}/labels",
                    "--method",
                    "POST",
                    f"-flabels[]={label}",
                ],
                role=role,
            )
        except RuntimeError:
            pass  # Milestones don't support labels directly on all gh versions; best-effort only


def _cost_rollup_for_arc(conn, arc_uid: str) -> dict:
    positional_id = conn.execute(
        "SELECT id FROM roadmap_arcs WHERE arc_uid=?", (arc_uid,)
    ).fetchone()
    if positional_id is None:
        return {"actual_usd": 0.0, "entry_count": 0, "unresolved_count": 0}
    row = conn.execute(
        "SELECT COALESCE(SUM(actual_usd), 0.0), COUNT(*), "
        "SUM(CASE WHEN estimate_basis='epic_unresolved' THEN 1 ELSE 0 END) "
        "FROM cost_entries_effective WHERE epic_id=?",
        (positional_id[0],),
    ).fetchone()
    return {
        "actual_usd": row[0] or 0.0,
        "entry_count": row[1] or 0,
        "unresolved_count": row[2] or 0,
    }


def _story_sync_fields(conn, story_id: str) -> dict:
    """Issue title is ``stories.summary``. The prompt stays in the body.

    GitHub issue numbers are identities, not a sequence or a priority.
    """
    row = conn.execute(
        "SELECT title, status, summary FROM stories WHERE story_id=?", (story_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"story {story_id} does not exist")
    title, status, summary = row
    summary = (summary or "").strip()
    if not summary:
        raise ValueError(
            f"story {story_id} has no summary. Set stories.summary before sync. "
            "The GitHub title is that summary, not a slice of the task prompt."
        )
    body = f"{title or story_id}\n\n<!-- synlynk:story_id={story_id} -->"
    return {
        "title": summary,
        "state": "closed" if status == "done" else "open",
        "body": body,
    }


def goal_issue_fields(goal_id: str, outcome: str, status: str, criterion: str = "") -> dict:
    """Epic title is a short name of the goal. The outcome stays in the body.

    A goal epic is the parent of its stories. The GitHub issue number is not
    a priority or a sequence.
    """
    from synlynk.story_summary import derive_story_summary

    title = derive_story_summary(outcome or goal_id)
    body_parts = [outcome or goal_id]
    if (criterion or "").strip():
        body_parts.append(f"**Done when:** {criterion.strip()}")
    body_parts.append(f"<!-- synlynk:goal_id={goal_id} -->")
    return {
        "title": title,
        "state": "closed" if status in {"done", "superseded"} else "open",
        "body": "\n\n".join(body_parts),
    }


def sync_story(
    conn,
    story_id: str,
    owner: str,
    repo: str,
    milestone_number: int | None,
    role: str = "pm",
) -> None:
    fields = _story_sync_fields(conn, story_id)
    new_hash = _content_hash(fields)

    mapped = conn.execute(
        "SELECT github_number, content_hash FROM github_sync_map "
        "WHERE entity_type='story' AND entity_id=?",
        (story_id,),
    ).fetchone()
    if mapped and mapped[1] == new_hash:
        return

    # Create ignores `state`. Close with a follow-up PATCH, then record the hash.
    payload = {
        "title": fields["title"],
        "body": fields["body"],
    }
    if milestone_number is not None:
        payload["milestone"] = milestone_number

    if mapped:
        github_number = mapped[0]
        result = _gh_api_json(
            [f"repos/{owner}/{repo}/issues/{github_number}", "--method", "PATCH"]
            + [f"-f{k}={v}" for k, v in payload.items()]
            + [f"-fstate={fields['state']}"],
            role=role,
        )
        node_id = result.get("node_id") if result else None
    else:
        result = _gh_api_json(
            [f"repos/{owner}/{repo}/issues", "--method", "POST"]
            + [f"-f{k}={v}" for k, v in payload.items()],
            role=role,
        )
        github_number = result["number"]
        node_id = result.get("node_id")
        conn.execute(
            "UPDATE stories SET gh_issue=? WHERE story_id=?",
            (str(github_number), story_id),
        )
        if fields["state"] == "closed":
            _gh_api_json(
                [
                    f"repos/{owner}/{repo}/issues/{github_number}",
                    "--method",
                    "PATCH",
                    "-fstate=closed",
                ],
                role=role,
            )

    conn.execute(
        "INSERT INTO github_sync_map (entity_type, entity_id, github_number, github_node_id, content_hash, last_synced_at) "
        "VALUES ('story', ?, ?, ?, ?, datetime('now')) "
        "ON CONFLICT(entity_type, entity_id) DO UPDATE SET "
        "github_number=excluded.github_number, github_node_id=excluded.github_node_id, "
        "content_hash=excluded.content_hash, last_synced_at=excluded.last_synced_at",
        (story_id, github_number, node_id, new_hash),
    )
    conn.commit()


def _decision_issue_title(topic: str) -> str:
    """Derive a single-line, length-bounded title from a decision topic.

    Decision topics may contain free-form, multi-paragraph prompts. The caller
    preserves the full topic in the issue body whenever this derived title
    differs from the original topic.
    """
    first_line = topic.splitlines()[0].strip() if topic.strip() else ""
    if not first_line:
        first_line = "(untitled decision)"
    if len(first_line) > _TITLE_MAX_LEN:
        first_line = first_line[: _TITLE_MAX_LEN - 1].rstrip() + "…"
    return first_line


def _decision_sync_fields(conn, decision_id: str) -> dict:
    row = conn.execute(
        "SELECT topic, status, synthesis, decision_text FROM decisions WHERE decision_id=?",
        (decision_id,),
    ).fetchone()
    topic, status, synthesis, decision_text = row
    title = _decision_issue_title(topic)

    body_parts = []
    if title != topic:
        body_parts.append(f"**Topic:** {topic}")
    body_parts.append(f"**Synthesis:** {synthesis}\n\n**Decision:** {decision_text}")
    body_parts.append(f"<!-- synlynk:decision_id={decision_id} -->")
    body = "\n\n".join(body_parts)

    return {
        "title": title,
        "state": "closed" if status == "decided" else "open",
        "body": body,
    }


def sync_decision(
    conn, decision_id: str, owner: str, repo: str, role: str = "pm"
) -> None:
    fields = _decision_sync_fields(conn, decision_id)
    new_hash = _content_hash(fields)

    mapped = conn.execute(
        "SELECT github_number, content_hash FROM github_sync_map "
        "WHERE entity_type='decision' AND entity_id=?",
        (decision_id,),
    ).fetchone()
    if mapped and mapped[1] == new_hash:
        return

    payload = {
        "title": fields["title"],
        "state": fields["state"],
        "body": fields["body"],
        "labels[]": "decision",
    }

    if mapped:
        github_number = mapped[0]
        result = _gh_api_json(
            [f"repos/{owner}/{repo}/issues/{github_number}", "--method", "PATCH"]
            + [f"-f{k}={v}" for k, v in payload.items()],
            role=role,
        )
        node_id = result.get("node_id") if result else None
    else:
        result = _gh_api_json(
            [f"repos/{owner}/{repo}/issues", "--method", "POST"]
            + [f"-f{k}={v}" for k, v in payload.items()],
            role=role,
        )
        github_number = result["number"]
        node_id = result.get("node_id")

    conn.execute(
        "INSERT INTO github_sync_map (entity_type, entity_id, github_number, github_node_id, content_hash, last_synced_at) "
        "VALUES ('decision', ?, ?, ?, ?, datetime('now')) "
        "ON CONFLICT(entity_type, entity_id) DO UPDATE SET "
        "github_number=excluded.github_number, github_node_id=excluded.github_node_id, "
        "content_hash=excluded.content_hash, last_synced_at=excluded.last_synced_at",
        (decision_id, github_number, node_id, new_hash),
    )
    conn.commit()
