"""synlynk capability sweep -- periodic calibration of harness/model capability baselines."""

import json
import os
import subprocess
import sys

from synlynk._constants import HARNESS_CAPABILITY_BASELINES
from synlynk.costs import _model_rate_for_version
from synlynk.pricing import load_rate_table
from synlynk.taxonomy_standards import SFIA_CODES

_ESTIMATED_TOKENS_PER_CALL = {"input": 500, "output": 500}
_CALLS_PER_COMBINATION = 2
_DEFAULT_SWEEP_COST_CAP_USD = 10.0
_CALIBRATION_SKILLS = [skill for skill in ("PROG", "TEST", "REQM") if skill in SFIA_CODES]
_SKILL_TO_DISCIPLINE = {"PROG": "backend", "TEST": "testing", "REQM": "architecture"}


def _discover_models(conn=None) -> dict:
    """Discover available models per harness CLI, consulting the active database catalog first."""
    if conn is None:
        try:
            conn = _get_db()
        except Exception:
            conn = None

    discovered = {}
    for harness, baseline in HARNESS_CAPABILITY_BASELINES.items():
        if harness == "local":
            continue

        models = []
        if conn is not None:
            try:
                from synlynk.db import get_active_harness_models
                active = get_active_harness_models(conn, harness=harness)
                if active:
                    harness_model_prefixes = {
                        "claude": ("claude-",),
                        "codex": ("gpt-",),
                        "agy": ("gemini-",),
                        "grok": ("grok-",),
                        "muse": ("muse-",),
                    }
                    prefixes = harness_model_prefixes.get(harness, ())
                    prefix_models = [
                        row["model_id"]
                        for row in active
                        if any(row["model_id"].startswith(p) for p in prefixes)
                    ]
                    chosen = list(dict.fromkeys(prefix_models if prefix_models else [row["model_id"] for row in active]))
                    models = chosen[:2]
            except Exception:
                models = []

        if not models:
            cli = baseline["cli"]
            try:
                result = subprocess.run(
                    [cli, "--help"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=10,
                )
                help_text = (result.stdout or "") + (result.stderr or "")
                if "--model" in help_text:
                    models = _fallback_models_for_harness(harness)
            except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
                models = _fallback_models_for_harness(harness)

        if not models:
            models = _fallback_models_for_harness(harness)

        discovered[harness] = models
    return discovered



def _fallback_models_for_harness(harness: str) -> list:
    """Return fallback model names for a harness from the tracked rates table."""
    harness_model_prefixes = {
        "claude": ("claude-",),
        "codex": ("gpt-",),
        "agy": ("gemini-",),
        "grok": ("grok-",),
        "muse": ("muse-",),
    }
    prefixes = harness_model_prefixes.get(harness, ())
    return [
        model
        for model in load_rate_table()["models"]
        if any(model.startswith(prefix) for prefix in prefixes)
    ]


def _estimate_sweep_cost(discovered: dict, skills: list) -> float:
    """Estimate total USD cost for all discovered harness/model/skill combinations."""
    total = 0.0
    for harness, models in discovered.items():
        for model in models:
            rate = _model_rate_for_version(model, agent=harness)
            per_call_cost = (
                (_ESTIMATED_TOKENS_PER_CALL["input"] / 1000.0) * rate["input"]
                + (_ESTIMATED_TOKENS_PER_CALL["output"] / 1000.0) * rate["output"]
            )
            total += per_call_cost * _CALLS_PER_COMBINATION * len(skills)
    return float(total)


def cmd_capability_sweep(cost_cap_override: float = None, harness: str = None, story_id: str = None) -> None:
    """Run the calibration sweep after enforcing a cost guardrail."""
    from synlynk import load_config

    cfg = load_config()
    cost_cap = cost_cap_override
    if cost_cap is None:
        cost_cap = cfg.get("capability_sweep", {}).get("cost_cap_usd", _DEFAULT_SWEEP_COST_CAP_USD)

    discovered = _discover_models()
    if harness:
        if harness not in discovered:
            print(
                f"  Error: harness '{harness}' not found in discovered models ({list(discovered.keys())})",
                file=sys.stderr,
            )
            raise SystemExit(1)
        discovered = {harness: discovered[harness]}

    estimated_cost = _estimate_sweep_cost(discovered, _CALIBRATION_SKILLS)

    total_models = sum(len(models) for models in discovered.values())
    print(
        f"  Capability sweep: {len(discovered)} harnesses, {total_models} models, "
        f"{len(_CALIBRATION_SKILLS)} SFIA skills",
        flush=True,
    )
    cap_display = "unlimited" if cost_cap is None else f"${cost_cap:.2f}"
    print(f"  Estimated cost: ${estimated_cost:.4f} (cap: {cap_display})", flush=True)

    if cost_cap is not None and estimated_cost > cost_cap:
        print(
            f"  Aborting: estimated cost ${estimated_cost:.4f} exceeds cap ${cost_cap:.2f} "
            "Re-run with a higher --cost-cap to override",
            file=sys.stderr,
        )
        raise SystemExit(1)

    completed = _run_sweep(discovered, _CALIBRATION_SKILLS, cost_cap=cost_cap, story_id=story_id)
    if completed is False:
        print("  Capability sweep incomplete: running cost cap reached.", file=sys.stderr)
        raise SystemExit(1)
    from synlynk.capability_watch import mark_capability_sweep_run
    if completed:
        mark_capability_sweep_run(_get_db())



def _pick_verifier_harness(executor_harness: str, available_harnesses: list) -> str:
    """Picks a verifier harness that is not the executor - genuine independence,
    fixing the #353 self-attestation gap for the seeded portion of the ledger.
    """
    candidates = [harness for harness in available_harnesses if harness != executor_harness]
    if not candidates:
        raise ValueError(
            f"No independent verifier available for executor {executor_harness}; "
            "need at least 2 configured harnesses to run the calibration sweep"
        )
    override = os.environ.get("SYNLYNK_VERIFIER_HARNESS")
    if override and override in candidates:
        return override
    if executor_harness == "grok" and "codex" in candidates:
        return "codex"
    return candidates[0]


def _get_db():
    from synlynk import _get_db as _real_get_db
    return _real_get_db()


def _extract_task_cost_usd(result: dict) -> float:
    if not isinstance(result, dict):
        return 0.0
    fence = result.get("fence")
    if fence is not None:
        if hasattr(fence, "cost_usd"):
            return float(getattr(fence, "cost_usd") or 0.0)
        if isinstance(fence, dict) and "cost_usd" in fence:
            return float(fence.get("cost_usd") or 0.0)
    return float(result.get("cost_usd", 0.0) or 0.0)


def cmd_capability_sweep_for_harness_model(harness_name: str, model_id: str, conn=None, story_id: str = None) -> None:
    """Auto-triggered single-(harness,model) sweep against the full
    difficulty-graded task pool for every charter role (#786 Plan B).
    Reuses the existing dispatch/verify pair and cost-cap guardrail that
    _run_sweep() already uses for its 3-skill baseline sweep."""
    import uuid
    from datetime import datetime, timezone
    from synlynk import load_config

    if conn is None:
        conn = _get_db()
    cfg = load_config()
    cost_cap = cfg.get("capability_sweep", {}).get("cost_cap_usd", _DEFAULT_SWEEP_COST_CAP_USD)

    tasks = conn.execute(
        "SELECT task_id, role, skill, difficulty, prompt_template FROM capability_calibration_tasks"
    ).fetchall()
    conn.commit()
    available_agents = [a for a in HARNESS_CAPABILITY_BASELINES if a != "local" and a != harness_name]

    total_cost = 0.0
    now = datetime.now(timezone.utc).isoformat()
    for task_id, role, skill, difficulty, template in tasks:
        if cost_cap is not None and total_cost >= cost_cap:
            print(
                f"  Calibration sweep for {harness_name}/{model_id} stopped: "
                f"running cost ${total_cost:.2f} reached cap ${cost_cap:.2f}",
                file=sys.stderr,
            )
            break
        prompt = template.format(context=f"a {skill} scenario at {difficulty} difficulty")
        executor_result = _dispatch_calibration_task(
            harness_name, prompt, model=model_id, db_conn=conn, story_id=story_id
        )
        _require_successful_calibration_job(executor_result)
        cost_usd = _extract_task_cost_usd(executor_result)
        total_cost += cost_usd
        verifier_agent = _pick_verifier_agent(harness_name, available_agents)
        verifier_kwargs = {"story_id": story_id} if story_id is not None else {}
        verdict = _verify_calibration_result(verifier_agent, harness_name, model_id, skill, executor_result, **verifier_kwargs)
        total_cost += float(verdict.get("cost_usd", 0.0) or 0.0)
        conn.execute(
            "INSERT INTO capability_calibration_results "
            "(result_id, harness_name, model_id, task_id, score, cost_usd, verified_by, run_at, quality_verified) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                harness_name,
                model_id,
                task_id,
                verdict["quality"] / 10.0,
                cost_usd,
                verifier_agent,
                now,
                1 if verdict["quality_verified"] else 0,
            ),
        )
        if cost_cap is not None and total_cost >= cost_cap:
            print(
                f"  Calibration sweep for {harness_name}/{model_id} stopped: "
                f"running cost ${total_cost:.2f} reached cap ${cost_cap:.2f}",
                file=sys.stderr,
            )
            break
    conn.commit()


def _pick_verifier_agent(executor_agent: str, available_agents: list) -> str:
    """Picks a verifier harness that is not the executor - genuine independence,
    fixing the #353 self-attestation gap for the seeded portion of the ledger.
    """
    candidates = [agent for agent in available_agents if agent != executor_agent]
    if not candidates:
        raise ValueError(
            f"No independent verifier available for executor {executor_agent}; "
            "need at least 2 configured agents to run the calibration sweep"
        )
    override = os.environ.get("SYNLYNK_VERIFIER_HARNESS")
    if override and override in candidates:
        return override
    if executor_agent == "grok" and "codex" in candidates:
        return "codex"
    return candidates[0]


def _extract_log_text(raw_log: str) -> str:
    """Extract human/LLM readable text from a raw job log."""
    if not raw_log:
        return ""
    trimmed = raw_log.strip()
    if trimmed.startswith("{") and trimmed.endswith("}"):
        try:
            data = json.loads(trimmed)
            if isinstance(data, dict):
                if "result" in data and isinstance(data["result"], str):
                    return data["result"]
                if "text" in data and isinstance(data["text"], str):
                    return data["text"]
        except Exception:
            pass
    lines = [line.strip() for line in raw_log.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("{") and line.endswith("}"):
            try:
                data = json.loads(line)
                if isinstance(data, dict):
                    if "result" in data and isinstance(data["result"], str):
                        return data["result"]
            except Exception:
                pass
    return raw_log


def _await_calibration_job(job: dict, timeout_s: int = 120) -> dict:
    """Wait synchronously for a dispatched calibration job to exit, reconcile
    it, and populate job['output'] from its log file (gh:#2350).
    """
    import os
    import signal
    import time

    pid = job.get("pid")
    if pid:
        deadline = time.time() + timeout_s
        timed_out = False
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except (ProcessLookupError, PermissionError):
                break
            time.sleep(0.5)
        else:
            timed_out = True

        if timed_out:
            try:
                os.kill(pid, signal.SIGTERM)
                time.sleep(0.5)
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            job["status"] = "timeout"

    try:
        from synlynk.jobs import _load_jobs, _reconcile_jobs

        _reconcile_jobs()
        if job.get("status") != "timeout" and job.get("job_id"):
            for record in _load_jobs():
                if record.get("id") == job["job_id"]:
                    job["status"] = record.get("status")
                    job["exit_code"] = record.get("exit_code")
                    break
    except Exception:
        pass

    if not job.get("cost_usd") and job.get("job_id"):
        try:
            conn = _get_db()
            row = conn.execute(
                "SELECT COALESCE(SUM(total_cost_usd), 0.0) "
                "FROM cost_entries_effective WHERE job_id=?",
                (job["job_id"],),
            ).fetchone()
            job["cost_usd"] = float(row[0] or 0.0) if row else 0.0
            conn.close()
        except Exception:
            pass

    if "output" not in job or not job["output"]:
        from synlynk.jobs import _read_job_log

        worktree_path = job.get("worktree_path")
        diff_text = ""
        if worktree_path and os.path.exists(worktree_path):
            try:
                base_sha = (job.get("base_sha") or "").strip()
                if not base_sha:
                    # Fallback only (gh:#2567): no recorded base_sha available, so
                    # recompute against origin/main / main as before. Preferring
                    # the job's own recorded base_sha avoids leaking the
                    # dispatching process's own branch history into the
                    # reconstructed diff when that process is running ahead of
                    # origin/main.
                    base_ref = "origin/main"
                    mb_res = subprocess.run(
                        ["git", "-C", worktree_path, "merge-base", "HEAD", base_ref],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=5,
                    )
                    base_sha = (mb_res.stdout or "").strip()
                    if not base_sha:
                        mb_res = subprocess.run(
                            ["git", "-C", worktree_path, "merge-base", "HEAD", "main"],
                            capture_output=True,
                            text=True,
                            check=False,
                            timeout=5,
                        )
                        base_sha = (mb_res.stdout or "").strip()

                if base_sha:
                    res = subprocess.run(
                        ["git", "-C", worktree_path, "diff", base_sha],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=5,
                    )
                    diff_text = (res.stdout or "").strip()
                else:
                    res = subprocess.run(
                        ["git", "-C", worktree_path, "diff", "HEAD"],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=5,
                    )
                    diff_text = (res.stdout or "").strip()
            except Exception:
                diff_text = ""

        log_file = job.get("log_file")
        log_text = _read_job_log(log_file) if log_file else ""
        extracted_text = _extract_log_text(log_text)
        if diff_text:
            job["output"] = f"### Changes (git diff):\n{diff_text}\n\n### Execution log summary:\n{extracted_text[:2000]}"
        else:
            job["output"] = extracted_text

    return job


def _dispatch_calibration_task(harness: str, task: str, **kwargs) -> dict:
    """Dispatch one calibration task through dispatch_agent behind a test seam,
    then await completion and populate job output (gh:#2350).
    """
    from synlynk.dispatch import dispatch_agent

    dispatch_kwargs = dict(kwargs)
    timeout_s = dispatch_kwargs.pop("timeout_s", 120)
    story_id = dispatch_kwargs.get("story_id")
    if not story_id:
        raise RuntimeError("Calibration dispatch requires a linked GOVERNS story")
    from synlynk.governs_gate import story_governs_linkage
    conn = dispatch_kwargs.get("db_conn") or _get_db()
    if not story_governs_linkage(conn, story_id).get("linked"):
        raise RuntimeError("Calibration dispatch requires a linked GOVERNS story")
    if any(dispatch_kwargs.get(flag) for flag in ("skip_preflight", "skip_permissions", "force_agent")):
        raise RuntimeError("Calibration dispatch cannot bypass preflight or permissions")
    dispatch_kwargs["pin_harness"] = True
    dispatch_kwargs["_startup_failover"] = False
    job = dispatch_agent(harness, task, **dispatch_kwargs)
    result = _await_calibration_job(job, timeout_s=timeout_s)
    if result.get("agent") and result["agent"] != harness:
        raise RuntimeError(f"Calibration routed to {result['agent']!r}, not requested harness {harness!r}")
    return result



def _require_successful_calibration_job(job: dict) -> None:
    if job.get("job_id") and (job.get("status") != "completed" or job.get("exit_code") != 0):
        raise RuntimeError(
            f"Calibration job {job['job_id']} did not complete successfully "
            f"(status={job.get('status')}, exit_code={job.get('exit_code')})"
        )


def _verify_calibration_result(
    verifier_harness: str,
    executor_harness: str,
    model: str,
    skill: str,
    executor_output: dict,
    story_id: str = None,
) -> dict:
    """Ask a different harness to score the executor output and parse its verdict.

    ``quality_verified`` distinguishes a real parsed verdict from the 5.0/True
    fallback (gh:#2170) so callers do not treat a fallback as a real score.
    """
    label = SFIA_CODES.get(skill, {}).get("label", skill)
    verify_task = (
        f"Review this {label} calibration task output from another harness and score it "
        "0-10 for quality.\n"
        "IMPORTANT: Evaluate the code and diff based SOLELY on the provided text below. "
        "DO NOT inspect your local filesystem or git status — the executor's changes were produced in "
        "an isolated worktree and are not present in your local environment. "
        "Evaluate the code design, correctness, and test quality directly from the diff and log below.\n\n"
        "Respond with a line '# synlynk-meta' followed by 'quality=<N>' "
        "and 'correct=<true|false>'.\n\n"
        f"Executor harness: {executor_harness}\n"
        f"Executor model: {model}\n"
        f"Verifier harness: {verifier_harness}\n\n"
        f"Output to review:\n```\n{executor_output.get('output', '')}\n```"
    )
    result = _dispatch_calibration_task(
        verifier_harness,
        verify_task,
        role="qa",
        task_type="review",
        requires_gh_write=False,
        story_id=story_id,
    )
    _require_successful_calibration_job(result)
    from synlynk.costs import extract_verifier_meta

    raw_output = result.get("output", "")
    meta = extract_verifier_meta(raw_output) or {}
    quality_verified = "quality" in meta

    if not quality_verified:
        print(
            f"  [sweep] WARNING: verifier {verifier_harness} output for "
            f"{executor_harness}/{model} ({skill}) had no parseable "
            "'# synlynk-meta' quality block — falling back, marking unverified.\n"
            "  --- raw verifier output (first 2000 chars) ---\n"
            f"{raw_output[:2000]}\n"
            "  --- end raw verifier output ---",
            file=sys.stderr,
        )

    return {
        "quality": float(meta.get("quality", 5.0)),
        "correct": bool(meta.get("correct", True)),
        "quality_verified": quality_verified,
        "cost_usd": _extract_task_cost_usd(result),
    }


def _run_sweep(discovered: dict, skills: list, cost_cap: float = None, story_id: str = None) -> bool:
    """Dispatches one calibration task per (harness, model, skill), scored by a
    different harness (never the executor), and writes a baseline_seed row with
    a phantom sample_count (3-5) per result - light enough that real organic
    jobs quickly dominate the weighted average once several accumulate.

    NOTE (spec dependency, issue #353): the blend between this phantom
    sample_count and real organic data assumes _DB_SCORES_VIEW's weighted
    average is sample-count-aware.
    As of 2026-07-18 it is not (decay cancellation bug) - this function writes
    correct, independently-verified rows regardless, but the *speed* at which
    organic data overtakes the seed is best-effort until #353 lands.
    """
    import synlynk as sl

    conn_get = sl._get_db
    # Independent verifier must be selected from all available configured harnesses,
    # so single-harness sweeps have an independent verifier available.
    available_harnesses = [h for h in HARNESS_CAPABILITY_BASELINES if h != "local"]
    running_cost = 0.0
    for harness, models in discovered.items():
        for model in models:
            for skill in skills:
                if cost_cap is not None and running_cost >= cost_cap:
                    return False
                label = SFIA_CODES.get(skill, {}).get("label", skill)
                task = f"Write a minimal example demonstrating {label} for a small Python function."
                executor_result = _dispatch_calibration_task(
                    harness, task, model=model, role="dev", task_type="calibration", requires_gh_write=False, story_id=story_id
                )
                _require_successful_calibration_job(executor_result)
                running_cost += _extract_task_cost_usd(executor_result)
                if cost_cap is not None and running_cost >= cost_cap:
                    return False
                verifier_harness = _pick_verifier_harness(harness, available_harnesses)
                verifier_kwargs = {"story_id": story_id} if story_id is not None else {}
                verdict = _verify_calibration_result(
                    verifier_harness, harness, model, skill, executor_result, **verifier_kwargs
                )
                running_cost += float(verdict.get("cost_usd", 0.0) or 0.0)


                conn = conn_get()
                # capability_ratings.story_id is a NOT NULL FK to stories.story_id,
                # and foreign_keys=ON - ensure the shared placeholder story exists
                # before inserting (same fix as _seed_capability_ledger_from_baseline
                # in Task 5; harmless no-op after the first call via INSERT OR IGNORE).
                conn.execute(
                    "INSERT OR IGNORE INTO stories (story_id, title) VALUES (?, ?)",
                    ("__baseline_seed__", "Capability baseline seed (synthetic, not a real story)"),
                )
                discipline_value = _SKILL_TO_DISCIPLINE.get(skill, "backend")
                phantom_sample_count = 4
                for _ in range(phantom_sample_count):
                    conn.execute(
                        """INSERT INTO capability_ratings
                           (story_id, agent, model_version, discipline, org_domain, industry, phase,
                            signal_source, quality, quality_auto, verifier_agent, correct, quality_verified)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            "__baseline_seed__",
                            harness,
                            model,
                            discipline_value,
                            "platform",
                            "unknown",
                            "build",
                            "baseline_seed",
                            verdict["quality"],
                            verdict["quality"],
                            verifier_harness,
                            1 if verdict.get("correct", True) else 0,
                            1 if verdict.get("quality_verified", True) else 0,
                        ),
                    )
                conn.commit()
                conn.close()
                print(
                    f"  [sweep] {harness} / {model} / {skill}: quality={verdict['quality']} "
                    f"(verified by {verifier_harness})"
                )
                if cost_cap is not None and running_cost >= cost_cap:
                    return False
    return True


def _seed_capability_ledger_from_baseline(conn) -> None:
    """Seed capability_ratings from the bundled capability_baseline.json when empty."""
    existing = conn.execute("SELECT COUNT(*) FROM capability_ratings").fetchone()[0]
    if existing > 0:
        return

    baseline_path = os.path.join(os.path.dirname(__file__), "capability_baseline.json")
    if not os.path.exists(baseline_path):
        return

    with open(baseline_path) as f:
        rows = json.load(f)

    if not rows:
        return

    conn.execute(
        "INSERT OR IGNORE INTO stories (story_id, title) VALUES (?, ?)",
        ("__baseline_seed__", "Capability baseline seed (synthetic, not a real story)"),
    )

    for row in rows:
        for _ in range(row["sample_count"]):
            conn.execute(
                """INSERT INTO capability_ratings
                   (story_id, agent, model_version, discipline, org_domain, industry, phase,
                    signal_source, quality, quality_auto, correct)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    row["story_id"],
                    row["agent"],
                    row["model_version"],
                    row["discipline"],
                    row["org_domain"],
                    row["industry"],
                    row["phase"],
                    row["signal_source"],
                    row["quality"],
                    row["quality"],
                    1,
                ),
            )

    conn.commit()


_ROLE_TASK_TEMPLATES = {
    "pm": {
        "basic": "Write a 3-bullet status update summarizing a completed feature.",
        "intermediate": "Triage this bug report into a GitHub issue with severity and repro steps: {context}",
        "advanced": "Draft a roadmap section reconciling two conflicting stakeholder priorities: {context}",
    },
    "architect": {
        "basic": "List the trade-offs between two database indexing strategies for {context}.",
        "intermediate": "Design a data model for {context} with at least 2 tables and their relationships.",
        "advanced": "Review this system design for a race condition and propose a fix: {context}",
    },
    "tpm": {
        "basic": "Break a 3-step feature into a dependency-ordered task list.",
        "intermediate": "Identify the critical path across 4 parallel workstreams: {context}",
        "advanced": "Reconcile a slipping deadline against two blocked dependencies: {context}",
    },
    "dev": {
        "basic": "Write a minimal Python function demonstrating {context}.",
        "intermediate": "Fix a failing test given this stack trace: {context}",
        "advanced": "Refactor this function to remove duplication while preserving behavior: {context}",
    },
    "designer": {
        "basic": "Describe a simple 3-field form layout for {context}.",
        "intermediate": "Propose a navigation structure for a 5-page app: {context}",
        "advanced": "Resolve a usability conflict between mobile and desktop layouts: {context}",
    },
    "qa": {
        "basic": "Write 3 test cases for {context}.",
        "intermediate": "Identify an edge case this test suite misses: {context}",
        "advanced": "Design a regression test strategy for a flaky integration test: {context}",
    },
    "marketing": {
        "basic": "Write a 1-sentence pitch for {context}.",
        "intermediate": "Draft a changelog entry for a breaking change: {context}",
        "advanced": "Reconcile messaging across two conflicting positioning statements: {context}",
    },
    "synlynk-bot": {
        "basic": "Summarize a devlog entry in 2 sentences.",
        "intermediate": "Detect drift between two versions of a roadmap doc: {context}",
        "advanced": "Reconcile a merge conflict in a union-merged markdown file: {context}",
    },
}


def _seed_calibration_tasks(conn) -> None:
    """Idempotently seed capability_calibration_tasks with the 24 role x
    difficulty baseline templates (#786 Plan B)."""
    import uuid
    from datetime import datetime, timezone
    existing = {
        (row[0], row[1])
        for row in conn.execute("SELECT role, difficulty FROM capability_calibration_tasks").fetchall()
    }
    now = datetime.now(timezone.utc).isoformat()
    for role, by_difficulty in _ROLE_TASK_TEMPLATES.items():
        for difficulty, template in by_difficulty.items():
            if (role, difficulty) in existing:
                continue
            conn.execute(
                "INSERT INTO capability_calibration_tasks "
                "(task_id, role, skill, difficulty, prompt_template, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), role, "general", difficulty, template, now),
            )
    conn.commit()


def _measured_sample_count(
    conn,
    agent: str | None = None,
    *,
    lookback_days: int | None = None,
    as_of: str | None = None,
) -> int:
    """Return count of empirical capability_ratings samples gating routing decisions.

    gh:#2547 Workstream E: rows with signal_source='baseline_seed' are synthetic
    calibration seeds and must never count toward the n>=5 sample threshold that
    gates routing decisions.
    """
    conditions = ["signal_source != 'baseline_seed'"]
    params: list = []

    if agent is not None:
        conditions.append("agent = ?")
        params.append(agent)

    if as_of:
        conditions.append("ts <= ?")
        params.append(as_of)
        if lookback_days is not None:
            conditions.append("ts > datetime(?, ?)")
            params.append(as_of)
            params.append(f"-{int(lookback_days)} days")
    elif lookback_days is not None:
        conditions.append("ts > datetime('now', ?)")
        params.append(f"-{int(lookback_days)} days")

    where_clause = " AND ".join(conditions)
    row = conn.execute(
        f"SELECT COUNT(*) FROM capability_ratings WHERE {where_clause}",
        params,
    ).fetchone()
    return int(row[0]) if row and row[0] is not None else 0

