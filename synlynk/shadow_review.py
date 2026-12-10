"""Shadow-mode review bookkeeping for harnesses not yet trusted as binding reviewers.

A shadow review records what an untrusted harness (today: muse) *would* have
decided on a PR, alongside the binding reviewer's verdict. Shadow signals
never feed routing; they only inform the upgrade decision once enough
evidence accumulates.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
from datetime import datetime, timezone
from typing import Optional

SHADOW_PREFIX = "SHADOW (muse):"
VERDICTS = ("WOULD-APPROVE", "WOULD-REQUEST-CHANGES", "WOULD-MERGE", "WOULD-NOT-MERGE")
_VERDICT_RE = re.compile(r"^VERDICT:\s*(WOULD-APPROVE|WOULD-REQUEST-CHANGES|WOULD-MERGE|WOULD-NOT-MERGE)\s*$",
                         re.MULTILINE)

MIN_REVIEWS = 10
MIN_DISTINCT_PRS = 5
MIN_AGREEMENT = 0.90
MAX_MEDIAN_COST = 3.0
PER_JOB_CAP = 3.0
WEEKLY_CAP = 25.0
MAX_CONSECUTIVE_FAILURES = 2


def parse_shadow_verdict(body: str) -> Optional[str]:
    match = _VERDICT_RE.search(body or "")
    return match.group(1) if match else None


def agrees(muse: str, binding: str) -> bool:
    return (muse, binding) in {
        ("WOULD-APPROVE", "APPROVE"),
        ("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES"),
    }


def is_false_approval(muse: str, binding: str) -> bool:
    return muse == "WOULD-APPROVE" and binding == "REQUEST_CHANGES"


def upgrade_decision(rows: list, cap_hit: bool = False) -> dict:
    """rows: resolved shadow reviews (dicts with pr_number, agreement, false_approval, cost_usd, resolved_at)."""
    ordered = sorted(rows, key=lambda r: r["resolved_at"])
    reset_at = None
    for r in ordered:
        if r["false_approval"]:
            reset_at = r["resolved_at"]
    window = [r for r in ordered if reset_at is None or r["resolved_at"] > reset_at]
    distinct = len({r["pr_number"] for r in window})
    agreement = (sum(r["agreement"] for r in window) / len(window)) if window else 0.0
    median_cost = statistics.median(r["cost_usd"] for r in window) if window else 0.0
    eligible = (len(window) >= MIN_REVIEWS and distinct >= MIN_DISTINCT_PRS
                and agreement >= MIN_AGREEMENT and median_cost <= MAX_MEDIAN_COST)
    status = "eligible" if eligible else ("insufficient evidence" if cap_hit else "not yet")
    return {"eligible": eligible, "status": status, "reviews": len(window), "distinct_prs": distinct,
            "agreement": agreement, "median_cost": median_cost, "window_reset_at": reset_at}


def shadow_budget_ok(week_spend: float, job_estimate: float, consecutive_failures: int) -> bool:
    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
        return False
    if job_estimate > PER_JOB_CAP:
        return False
    return week_spend + job_estimate <= WEEKLY_CAP


def assert_reviewable(implementer_harness: str) -> None:
    """Shadow review must never cover Muse-authored PRs (self-review)."""
    if (implementer_harness or "").strip().lower() == "muse":
        raise ValueError("refusing muse-authored PR: shadow review cannot cover muse's own work")


def build_brief(pr_number: int, head_sha: str, diff: str, binding_review_text: str = "") -> str:
    """Build the Muse shadow-review prompt.

    Never includes the binding reviewer's text: the shadow verdict must be
    independent of the binding decision it will later be compared against.
    """
    del binding_review_text  # accepted for call-site symmetry, never rendered
    return (
        f"{SHADOW_PREFIX} review PR #{pr_number} at {head_sha} as a non-binding exercise.\n"
        "\n"
        "Checklist:\n"
        "- Does the diff implement what the PR description claims?\n"
        "- Are there correctness risks (wrong behavior, data loss, broken callers)?\n"
        "- Are there missing or inadequate tests for the changed behavior?\n"
        "\n"
        "Diff under review:\n"
        f"{diff}\n"
        "\n"
        f"Start your review with exactly: {SHADOW_PREFIX}\n"
        "End your review with exactly one line of the form: VERDICT: WOULD-APPROVE\n"
        "where the token is one of WOULD-APPROVE or WOULD-REQUEST-CHANGES\n"
        "(use WOULD-MERGE or WOULD-NOT-MERGE only when the PR is explicitly about merging)."
    )


def record_shadow_review(conn, pr_number: int, head_sha: str, implementer: tuple,
                         muse_verdict: str, review_url: str, cost_usd: float,
                         job_id: str) -> int:
    """Insert a shadow review row at dispatch time; returns the row id."""
    harness, model = implementer
    assert_reviewable(harness)
    cur = conn.execute(
        "INSERT INTO shadow_reviews (pr_number, head_sha, implementer_harness, implementer_model,"
        " muse_verdict, muse_review_url, cost_usd, job_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (pr_number, head_sha, harness, model, muse_verdict, review_url, cost_usd, job_id,
         datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    return cur.lastrowid


def resolve_shadow_review(conn, row_id: int, binding_verdict: str, binding_reviewer: str) -> None:
    """Fill in the binding verdict and derived agreement/false-approval flags."""
    row = conn.execute(
        "SELECT muse_verdict FROM shadow_reviews WHERE id = ?", (row_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"no shadow review with id {row_id}")
    muse_verdict = row[0]
    conn.execute(
        "UPDATE shadow_reviews SET binding_verdict = ?, binding_reviewer = ?, agreement = ?,"
        " false_approval = ?, resolved_at = ? WHERE id = ?",
        (binding_verdict, binding_reviewer, int(agrees(muse_verdict, binding_verdict)),
         int(is_false_approval(muse_verdict, binding_verdict)),
         datetime.now(timezone.utc).isoformat(), row_id),
    )
    conn.commit()


def _resolved_rows(conn) -> list:
    cols = ["pr_number", "agreement", "false_approval", "cost_usd", "resolved_at"]
    return [dict(zip(cols, row)) for row in
            conn.execute(
                "SELECT pr_number, agreement, false_approval, cost_usd, resolved_at"
                " FROM shadow_reviews WHERE resolved_at IS NOT NULL"
            ).fetchall()]


def cmd_shadow_review_run(pr_number: int, job_estimate: float = 1.0) -> int:
    """Dispatch a Muse shadow-review job for a PR. Disabled until the P5-A shim refusal ships."""
    if os.environ.get("SYNLYNK_SHADOW_REVIEW_ENABLED") != "1":
        print("shadow review is disabled until the shim refusal ships"
              " (set SYNLYNK_SHADOW_REVIEW_ENABLED=1 to run)")
        return 1
    from synlynk.dispatch import dispatch_agent

    print(f"estimated_cost={job_estimate}")
    if not shadow_budget_ok(week_spend=0.0, job_estimate=job_estimate, consecutive_failures=0):
        print("shadow review budget exceeded")
        return 1
    brief = build_brief(pr_number=pr_number, head_sha="", diff="")
    dispatch_agent("muse", brief, task_type="review", pr=pr_number)
    return 0


def cmd_shadow_review_resolve(pr_number: int, verdict: Optional[str] = None,
                              reviewer: Optional[str] = None) -> int:
    """Fill shadow rows for a PR with the binding verdict read from GitHub reviews."""
    from synlynk import _get_db

    if verdict is None:
        proc = subprocess.run(
            ["gh", "pr", "view", str(pr_number), "--json", "reviews",
             "--jq", ".reviews | map(select(.state != \"COMMENTED\")) | last // empty"],
            capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            print(f"could not read binding verdict for PR #{pr_number} from GitHub reviews", )
            return 1
        data = json.loads(proc.stdout)
        verdict = {"APPROVED": "APPROVE", "CHANGES_REQUESTED": "REQUEST_CHANGES"}.get(
            data.get("state", ""), data.get("state", ""))
        reviewer = (data.get("author") or {}).get("login", reviewer or "")
    conn = _get_db()
    rows = conn.execute(
        "SELECT id FROM shadow_reviews WHERE pr_number = ? AND resolved_at IS NULL",
        (pr_number,),
    ).fetchall()
    for (rid,) in rows:
        resolve_shadow_review(conn, rid, binding_verdict=verdict, binding_reviewer=reviewer or "")
    print(f"resolved {len(rows)} shadow review(s) for PR #{pr_number} with {verdict}")
    return 0


def cmd_shadow_review_report() -> int:
    """Print the upgrade decision over resolved shadow reviews."""
    from synlynk import _get_db

    conn = _get_db()
    decision = upgrade_decision(_resolved_rows(conn))
    print(json.dumps(decision, indent=2))
    return 0
