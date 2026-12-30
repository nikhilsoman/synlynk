"""Render the workspace feature checklist from read-only state."""

import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from synlynk.report_bundle import _state_db_path_read_only


def open_pull_requests():
    env = os.environ.copy()
    env.pop("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", None)
    try:
        result = subprocess.run(
            ["synlynk", "gh", "--role", "qa", "--", "pr", "list",
             "--state", "open", "--limit", "1000", "--json",
             "number,title,body,reviewDecision"],
            env=env, capture_output=True, text=True, timeout=90, check=True,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None


def _pr_label(pr):
    return f"PR #{pr['number']} {pr['reviewDecision'] or 'NO_REVIEW'}"


def _arc_order(arc):
    if not arc:
        return (9,)
    try:
        return tuple(-int(part) for part in arc.lstrip("v").split("."))
    except ValueError:
        return (0,)


def render_checklist(db_path):
    path = Path(db_path).absolute()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("BEGIN")
        goals = conn.execute("""
            SELECT goal_id, outcome, status, placement_status, arc_version,
                   phase_title, roadmap_priority, deadline
            FROM goals WHERE status != 'superseded'
        """).fetchall()
        counts = defaultdict(Counter)
        tickets = defaultdict(set)
        for goal, status, issue in conn.execute("""
            SELECT goal_id, status, gh_issue FROM stories
            WHERE archived_at IS NULL AND goal_id IS NOT NULL
        """):
            counts[goal][status] += 1
            if issue:
                tickets[goal].add(str(issue).lstrip("#"))

    prs = open_pull_requests()
    by_ticket = defaultdict(dict)
    for pr in prs or []:
        content = f"{pr['title'] or ''} {pr['body'] or ''}"
        for ticket in set(re.findall(r"#([0-9]+)\b", content)):
            by_ticket[ticket][pr["number"]] = pr

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# Feature checklist (generated {now})", ""]
    goals.sort(key=lambda row: (_arc_order(row[4]), row[2], row[0]))
    for placed, title in ((True, "Placed on the roadmap"), (False, "Not yet placed")):
        lines.extend((f"## {title}", ""))
        for goal, outcome, status, placement, arc, phase, priority, deadline in goals:
            if (placement == "placed") != placed:
                continue
            box = "x" if status in {"done", "shipped", "completed"} else " "
            outcome = " ".join(outcome.split())
            details = [status]
            details.extend(value for value in (arc, phase) if value)
            if priority is not None and priority != "":
                details.append(f"priority {priority}")
            if deadline:
                details.append(f"due {deadline}")
            story_counts = ", ".join(
                f"{count} {state}" for state, count in sorted(counts[goal].items())
            )
            details.append(story_counts or "no stories")
            if tickets[goal]:
                details.append("tickets " + ", ".join(f"#{n}" for n in sorted(tickets[goal])))
            matches = {}
            for ticket in tickets[goal]:
                matches.update(by_ticket[ticket])
            details.extend(_pr_label(matches[n]) for n in sorted(matches))
            lines.append(f"- [{box}] **{outcome}** - " + ", ".join(details) + f" `{goal}`")
        lines.append("")

    lines.extend(("## Open pull requests", ""))
    if prs is None:
        lines.append("- Could not list open pull requests.")
    elif not prs:
        lines.append("- No open pull requests.")
    else:
        for pr in sorted(prs, key=lambda entry: entry["number"]):
            title = " ".join(pr["title"].split())
            lines.append(f"- {_pr_label(pr)} - {title}")
    return "\n".join(lines) + "\n"


def cmd_features(out):
    try:
        db_path = _state_db_path_read_only()
        if out:
            output = Path(out)
            if output.resolve() == db_path.resolve() or (
                output.exists() and db_path.exists() and output.samefile(db_path)
            ):
                raise ValueError("output file is the state database")
        report = render_checklist(db_path)
        if out:
            output.write_text(report, encoding="utf-8")
        else:
            print(report, end="")
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        print(f"synlynk features: {exc}", file=sys.stderr)
        return 1
    return 0
