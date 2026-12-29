"""Observe terminal labels against independently collected, three-valued evidence."""

import hashlib
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

from synlynk.eval_trace import EVAL_WINDOWS, record_finding, record_stage_event
from synlynk.job_truth import STATUS_ALIASES, TERMINAL_STATUSES
from synlynk.jobs import STATUS_PENDING_VERIFICATION, TERMINAL_JOB_STATUSES
from synlynk.sentinel import capture_process_identity


def pr_exists(pulls):
    return None if pulls is None else bool(pulls)


def branch_pushed(remote_refs):
    return None if remote_refs is None else bool(remote_refs.strip())


def commits_present(pull, local_count):
    if pull is not None and "commits" in pull:
        return bool(pull["commits"])
    return None if local_count is None else int(local_count) > 0


def _timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def review_posted(reviews, actor, started_at, completed_at, head_oid):
    if reviews is None or not (actor and started_at and completed_at):
        return None
    start = _timestamp(started_at)
    end = _timestamp(completed_at)
    return any(
        review.get("submittedAt")
        and start <= _timestamp(review["submittedAt"]) <= end
        and (review.get("author") or {}).get("login", "").removesuffix("[bot]").casefold()
        == actor.removesuffix("[bot]").casefold()
        and (not head_oid or (review.get("commit") or {}).get("oid") == head_oid)
        for review in reviews
    )


def process_exited(pid_present, expected_start, observed_start, process_state):
    if pid_present is False:
        return True
    if expected_start and observed_start:
        return expected_start != observed_start
    return True if process_state == "stopped_verified" else None


def _read(*args, cwd):
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def _pid_present(pid):
    if not pid or pid < 1:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _observe(job, repo, read):
    branch = job["worktree_branch"]
    target = job["pr_number"]
    if not target and job["kind"] in {"github_review", "github_pr_merge", "github_pr_open"}:
        target = job["target"]
    fields = "number,state,commits,reviews"
    pulls = None
    if target:
        raw = read("gh", "pr", "view", "--json", fields, "--", str(target), cwd=repo)
        pulls = [json.loads(raw)] if raw is not None else None
    elif branch:
        raw = read("gh", "pr", "list", "--state", "all", "--head", branch,
                   "--json", fields, cwd=repo)
        pulls = json.loads(raw) if raw is not None else None
    pull = pulls[0] if pulls and len(pulls) == 1 else None
    refs = read("git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}",
                cwd=repo) if branch else None
    local_count = None
    if job["worktree_path"] and branch and (pull is None or target):
        local_count = read("git", "rev-list", "--count",
                           f"refs/remotes/origin/main..refs/heads/{branch}", "--",
                           cwd=job["worktree_path"])
    pid = job["pid"]
    present = _pid_present(pid)
    expected = json.loads(job["pid_identity"] or "{}") or {}
    current = (capture_process_identity(pid) or {}) if present and expected else {}
    return {
        "pr_exists": pr_exists(pulls),
        "pr_state": pull["state"] if pull else None,
        "branch_pushed": branch_pushed(refs),
        "commits_present": commits_present(pull if not target else None, local_count),
        "review_posted": review_posted(
            pull.get("reviews") if pull else None, job["expected_actor"],
            job["started_at"], job["completed_at"], job["head_oid"],
        ),
        "process_exited": process_exited(
            present, expected.get("start_time"), current.get("start_time"), job["process_state"],
        ),
    }, pull["number"] if pull else None


def _compare(job, outcome):
    label = job["status"]
    canonical = STATUS_ALIASES.get(label, label)
    claims = {}
    if canonical in {"completed", "completed_without_changes", "failed_noop_denied", "timed_out"}:
        claims["process_exited"] = True
    if canonical in {"completed_without_changes", "failed_noop_denied"}:
        claims["commits_present"] = False
    if label == "unpushed_branch":
        claims["branch_pushed"] = False
    if canonical == "completed" or label == "succeeded_gh_write_failed":
        if job["purpose"] == "review" or job["kind"] == "github_review":
            claims["review_posted"] = canonical == "completed"
        elif job["kind"] == "github_pr_open":
            claims["pr_exists"] = canonical == "completed"
        elif job["kind"] == "github_pr_merge":
            claims["pr_merged"] = canonical == "completed"
    state = outcome["pr_state"]
    observed = {**outcome, "pr_merged": None if state is None else state == "MERGED"}

    contradictions = [
        field for field, expected in claims.items()
        if observed[field] is not None and observed[field] != expected
    ]
    if contradictions:
        return "mismatch", contradictions, claims
    if claims and all(observed[field] is not None for field in claims):
        return "match", [], claims
    return "unknown", [], claims


def evaluate_terminal_jobs(conn, repo, *, read=_read, window="7d", now=None):
    """Collect one sample per terminal job and record proven contradictions.

    Missing probes remain unknown. The caller supplies a migrated connection
    and the checkout for this job database's repository. Only jobs that
    reached a terminal label inside ``window`` are sampled.
    """
    statuses = sorted((TERMINAL_JOB_STATUSES | TERMINAL_STATUSES | STATUS_ALIASES.keys())
                      - {"unknown", "verifying", "pending_verification"})
    placeholders = ", ".join("?" for _ in statuses)
    cutoff = window_cutoff(window, now)
    cursor = conn.execute(
        f"""SELECT j.job_id, j.story_id, j.status, j.purpose, j.worktree_branch,
                   j.worktree_path, j.started_at, j.completed_at, j.enqueued_at,
                   j.pid, j.pid_identity, j.process_state,
                   c.kind, c.target, c.expected_actor, r.pr_number, r.head_oid
            FROM daemon_jobs AS j
            LEFT JOIN job_effect_contract AS c ON c.job_id = j.job_id
            LEFT JOIN review_attempts AS r ON r.job_id = j.job_id
            WHERE j.status IN ({placeholders})
              AND COALESCE(j.completed_at, j.enqueued_at) >= ?
            ORDER BY j.job_id""",
        (*statuses, cutoff),
    )
    columns = [column[0] for column in cursor.description]
    results = []
    for row in cursor.fetchall():
        job = dict(zip(columns, row))
        outcome, number = _observe(job, repo, read)
        verdict, contradictions, claims = _compare(job, outcome)
        evidence = {
            "job_id": job["job_id"], "stored_label": job["status"],
            "verified_outcome": outcome, "verdict": verdict,
            "contradictions": contradictions, "pr_number": number,
        }
        results.append({
            **evidence,
            "error_kinds": classify_contradictions(claims, contradictions),
        })
        record_stage_event(
            conn, story_id=job["story_id"] or job["job_id"], stage="job_terminal",
            ts=job["completed_at"] or job["enqueued_at"], source="github",
            job_id=job["job_id"], pr_number=number, attrs=evidence,
        )
        if verdict == "mismatch":
            digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
            finding_id = f"label-eval-{window}-{digest}"
            try:
                record_finding(conn, kind="label_mismatch", subject=job["job_id"],
                               window=window, evidence=evidence, finding_id=finding_id)
            except sqlite3.IntegrityError:
                if not conn.execute("SELECT 1 FROM eval_finding WHERE id = ?",
                                    (finding_id,)).fetchone():
                    raise
    return results


def summarize_terminal_labels(conn, repo, *, read=_read, window="7d", now=None):
    """Count observe-only samples and label contradictions for a window.

    Returns the full per-label report; `format_label_eval_report` reads only
    the headline keys, so existing callers are unaffected.
    """
    return summarize_label_accuracy(conn, repo, read=read, window=window, now=now)


def format_label_eval_report(summary) -> str:
    return (
        f"label-eval window={summary['window']} samples={summary['samples']} "
        f"contradictions={summary['contradictions']} "
        f"mismatch_rate={summary['mismatch_rate']:.3f}"
    )


def cmd_jobs_label_eval(conn, repo, *, read=_read, window="7d") -> int:
    """Print the observe-only terminal label report. Does not change job status."""
    print(format_label_eval_report(
        summarize_terminal_labels(conn, repo, read=read, window=window)
    ))
    return 0


# --- window handling ----------------------------------------------------------

# Derived from eval_trace.EVAL_WINDOWS so the reportable windows and the
# windows `record_finding` accepts cannot drift apart.
_WINDOW_DAYS = {window: int(window.removesuffix("d")) for window in EVAL_WINDOWS}


def window_cutoff(window: str, now=None) -> str:
    """Return the inclusive date floor for a rolling window.

    Day granularity on purpose: `daemon_jobs` timestamps are a mix of
    date-only and full ISO-8601 strings, and a date-only floor compares
    correctly against both as a string prefix.
    """
    if window not in _WINDOW_DAYS:
        raise ValueError(
            f"invalid window {window!r}; expected one of "
            f"{', '.join(sorted(_WINDOW_DAYS))}"
        )
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(days=_WINDOW_DAYS[window])).strftime("%Y-%m-%d")


def classify_contradictions(claims, contradictions) -> list:
    """Name each contradiction as an over-claim or an under-claim.

    A label that asserted an effect the verifier did not observe is a false
    positive; a label that denied an effect the verifier did observe is a
    false negative.
    """
    kinds = {
        "false_positive" if claims[field] else "false_negative"
        for field in contradictions
    }
    return sorted(kinds)


# --- per-label accuracy report (gh:#6171 Phase 1 step 3) ----------------------


def _empty_label_counts() -> dict:
    return {
        "samples": 0,
        "decided": 0,
        "matches": 0,
        "mismatches": 0,
        "false_positives": 0,
        "false_negatives": 0,
    }


def _rate(count: int, total: int) -> float:
    return (count / total) if total else 0.0


def summarize_label_accuracy(conn, repo, *, read=_read, window="7d", now=None) -> dict:
    """Per-label false-positive and false-negative rates over a window.

    Rates are reported over *decided* samples — those where every claim the
    label makes had observable evidence. Undecided samples are counted and
    reported separately rather than silently deflating a rate.
    """
    now = now or datetime.now(timezone.utc)
    results = evaluate_terminal_jobs(conn, repo, read=read, window=window, now=now)

    labels: dict = {}
    for row in results:
        counts = labels.setdefault(row["stored_label"], _empty_label_counts())
        counts["samples"] += 1
        if row["verdict"] == "unknown":
            continue
        counts["decided"] += 1
        if row["verdict"] == "match":
            counts["matches"] += 1
            continue
        counts["mismatches"] += 1
        if "false_positive" in row["error_kinds"]:
            counts["false_positives"] += 1
        if "false_negative" in row["error_kinds"]:
            counts["false_negatives"] += 1

    for counts in labels.values():
        decided = counts["decided"]
        counts["false_positive_rate"] = _rate(counts["false_positives"], decided)
        counts["false_negative_rate"] = _rate(counts["false_negatives"], decided)

    samples = len(results)
    decided = sum(counts["decided"] for counts in labels.values())
    contradictions = sum(counts["mismatches"] for counts in labels.values())
    return {
        "window": window,
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "samples": samples,
        "decided": decided,
        "contradictions": contradictions,
        "mismatch_rate": _rate(contradictions, samples),
        "labels": dict(sorted(labels.items())),
        "oldest_pending_verification": oldest_pending_verification(conn, now=now),
    }


def format_label_accuracy_report(report) -> str:
    """Headline line (unchanged format) followed by one line per label."""
    lines = [
        format_label_eval_report(report),
        f"  decided={report['decided']} labels={len(report['labels'])} "
        f"generated_at={report['generated_at']}",
        "  " + format_pending_verification(report["oldest_pending_verification"]),
    ]
    for label, counts in report["labels"].items():
        lines.append(
            f"  label={label} samples={counts['samples']} "
            f"decided={counts['decided']} match={counts['matches']} "
            f"mismatch={counts['mismatches']} fp={counts['false_positives']} "
            f"fn={counts['false_negatives']} "
            f"fp_rate={counts['false_positive_rate']:.3f} "
            f"fn_rate={counts['false_negative_rate']:.3f}"
        )
    return "\n".join(lines)


# --- persisted run record for a daily scheduled run ---------------------------

#: `eval_finding.kind` for a recorded report. Distinct from `label_mismatch`
#: so TPM-sweep intake can read findings without seeing run records.
LABEL_EVAL_RUN_KIND = "label_eval_run"


def record_label_eval_run(conn, report, *, run_date=None):
    """Persist one report in `eval_finding`; return (finding_id, created).

    Idempotent per (window, day) so a daily scheduled run can re-run — after
    a crash, or twice in one day — without duplicating history. Recorded with
    status `acknowledged`: a run record is measurement, not actionable intake.
    """
    run_date = run_date or report["generated_at"][:10]
    finding_id = f"label-eval-run-{report['window']}-{run_date}"
    try:
        record_finding(
            conn,
            kind=LABEL_EVAL_RUN_KIND,
            subject=f"window:{report['window']}",
            window=report["window"],
            evidence=report,
            status="acknowledged",
            finding_id=finding_id,
            created_at=report["generated_at"],
        )
    except sqlite3.IntegrityError:
        if not conn.execute(
            "SELECT 1 FROM eval_finding WHERE id = ?", (finding_id,)
        ).fetchone():
            raise
        return finding_id, False
    return finding_id, True


def run_daily_label_eval(conn, repo, *, read=_read, window="7d", now=None):
    """One scheduled run: measure the window, persist the record.

    Returns (report, finding_id, created). Changes no job label.
    """
    report = summarize_label_accuracy(conn, repo, read=read, window=window, now=now)
    finding_id, created = record_label_eval_run(conn, report)
    return report, finding_id, created


def latest_label_eval_run(conn, *, window=None):
    """Most recently recorded report, or None when no run has been recorded."""
    sql = (
        "SELECT evidence_json FROM eval_finding WHERE kind = ?"
        + (' AND "window" = ?' if window else "")
        + " ORDER BY created_at DESC, id DESC LIMIT 1"
    )
    params = (LABEL_EVAL_RUN_KIND, window) if window else (LABEL_EVAL_RUN_KIND,)
    row = conn.execute(sql, params).fetchone()
    if not row or not row[0]:
        return None
    return json.loads(row[0])


# --- pending_verification visibility (gh:#6171 Phase 1 step 4) ----------------


def oldest_pending_verification(conn, *, now=None):
    """Oldest job still sitting in `pending_verification`, or None.

    Read-only: this is the HUD's view of unresolved verification debt, not a
    reconciliation pass.
    """
    row = conn.execute(
        """SELECT job_id, COALESCE(started_at, enqueued_at) AS since
           FROM daemon_jobs WHERE status = ?
           ORDER BY since ASC, job_id ASC LIMIT 1""",
        (STATUS_PENDING_VERIFICATION,),
    ).fetchone()
    if not row:
        return None
    job_id, since = row
    age_days = None
    if since:
        try:
            age_days = ((now or datetime.now(timezone.utc)) - _timestamp(since)).days
        except ValueError:
            age_days = None
    return {"job_id": job_id, "since": since, "age_days": age_days}


def format_pending_verification(oldest) -> str:
    if not oldest:
        return "pending_verification oldest=none"
    age = "unknown" if oldest["age_days"] is None else f"{oldest['age_days']}d"
    return (
        f"pending_verification oldest={oldest['job_id']} "
        f"since={oldest['since']} age={age}"
    )


def label_eval_hud_payload(conn, *, window=None, now=None) -> dict:
    """Read-only HUD data: the last recorded run and current verification debt."""
    return {
        "last_run": latest_label_eval_run(conn, window=window),
        "oldest_pending_verification": oldest_pending_verification(conn, now=now),
    }


def format_label_eval_hud(conn, *, window=None, now=None) -> list:
    """HUD lines for `synlynk status`. Reads records; never probes GitHub."""
    payload = label_eval_hud_payload(conn, window=window, now=now)
    last = payload["last_run"]
    if last is None:
        headline = (
            "label-eval no recorded run - run `synlynk eval labels --record`"
        )
    else:
        headline = (
            f"label-eval last_run={last.get('generated_at', 'unknown')} "
            f"window={last.get('window', 'unknown')} "
            f"samples={last.get('samples', 0)} "
            f"contradictions={last.get('contradictions', 0)} "
            f"mismatch_rate={last.get('mismatch_rate', 0.0):.3f}"
        )
    return [
        headline,
        format_pending_verification(payload["oldest_pending_verification"]),
    ]


def cmd_eval_labels(
    conn, repo, *, read=_read, window="7d", record=False, json_output=False, now=None
) -> int:
    """`synlynk eval labels` - observe-only per-label accuracy report."""
    report = summarize_label_accuracy(conn, repo, read=read, window=window, now=now)
    if record:
        record_label_eval_run(conn, report)
    print(json.dumps(report, indent=2) if json_output
          else format_label_accuracy_report(report))
    return 0
