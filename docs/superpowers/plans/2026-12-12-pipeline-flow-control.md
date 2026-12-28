---
status: implemented
---

# Pipeline Flow Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the dispatch-to-merge pipeline from clogging: prune finished worktrees automatically, cap open dispatch PRs, close stale PRs with a decision, and retry reviews that never posted.

**Architecture:** Four independent PRs (spec section 9), each behind its own `flow_control.<item>.mode` switch (`observe` first, then `enforce`). A small `synlynk/flow_control.py` module reads settings and records observe-mode events. Existing mechanisms (`_cleanup_noop_worktree`, `check_dispatch_worktree_circuit_breaker`, `gh_write_expect=review_posted`) are extended, not replaced.

**Tech Stack:** Python 3 stdlib, SQLite (`state.db`), `git worktree`, `gh` via `synlynk gh --role <role>`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-pipeline-flow-control-design.md` (merged `f032df6a`). Decision: `dec-257295f2`. The spec text wins over this plan if they ever disagree.

**Order and branches:** PR-A (3.1) first, PR-B (3.4), PR-C (3.2), PR-D (3.3). Each is one branch off current `origin/main`, one worktree, TDD, cross-harness review. Never `pytest -v` for the full suite (use `-q`). A guard test forbids raw `FROM cost_entries` reads; this plan does not need any.

**Verified facts this plan relies on (checked against main at `f032df6a`):**
- `synlynk/jobs.py:1116 _cleanup_noop_worktree(job)` compares `HEAD` to `origin/main` with `git diff --quiet`, copies the job log to the central log dir, runs `git worktree remove`, then `git branch -d`. The job dict carries `id`, `worktree_path`, `worktree_branch`, `base_sha`, `log_file`/`log_path`, `task_type`.
- `synlynk/dispatch_circuit_breaker.py:69 check_dispatch_worktree_circuit_breaker(repo_root, min_free_gb=20.0, max_worktrees=150, free_gb_override=None, worktree_count_override=None)` returns `{allowed, reason, free_gb, worktree_count}`. Callers: `dispatch.py` around 3985 and 4831.
- `synlynk/worktree_hygiene.py:372 _is_protected_entry(entry)` protects names, the vscode design path and active leases.
- `synlynk/db.py:263 _review_job_for_pr` reads `daemon_jobs` rows with `purpose='review'`, `gh_write_expect='review_posted'`, `gh_write_target='pr:N'`, columns `gh_write_author`, `started_at`, `completed_at`.
- `synlynk/gh_verify.py:247 gh_write_verified(...)` already checks `review_posted` effects; `_parse_iso8601` and `_gh_logins_match` are reusable.
- `synlynk/__init__.py:1575 load_config()` composes settings from `.synlynk/workspace.json`, `billing.json` and policy. The spec says `.synlynk/config.json`; Task A0 settles where `flow_control` actually lives and pins it with a test.


## Resolve before implementing (open review findings, 2026-12-12)

Five static review rounds (Codex) found these items still open when the plan was accepted for merge. The implementer of each task MUST resolve its items, and the implementation PR's reviewer must confirm. Where this list and a recipe disagree, this list wins.

- **A1:** never run `git branch -d` in A1's paths (spec 3.1: flow-control cleanup never deletes branches); define `repo_root` before its use in `_cleanup_noop_worktree` (a moved head currently raises at jobs.py ~L1165); the positive test must exercise the main-based fallback and assert the branch outcome (kept); update the existing branch-deletion assertion in `tests/test_noop_worktree_cleanup.py` (L18-30) accordingly, not only `base_sha`.
- **A2:** add rule 3.1(b) (merged-PR ancestry, PR identity loaded with the job) and the ledger's full terminal-state set; apply the push-ref rule to `implement` and `fix` only; fetch/verify the push ref fresh in enforce mode and re-read the job row from `state.db` immediately before each removal, not the cached dict.
- **A3:** in enforce mode honour a configured `worktrees.max` even below today's cap (e.g. 90 at count 100) and when `prune_on_preflight` is false; capture the mode once before pruning and reuse it in the exception handler so a second config read cannot turn an observe error into a dispatch error.
- **B2:** carry enforce-only escalation, the `review.exclusion_days` read, and the head/eligibility re-read before retry or escalation into the recipe steps themselves.
- **D1:** the enforce sweep entry is `synlynk pr stale` without `--dry-run`; add `test_renewed_activity_resets_notice` covering a PR that goes idle again after fresh activity.
- **A1 (more):** the main-based fallback requires recorded main-base provenance (the recorded `base_sha` must be an ancestor of `origin/main`); its positive test must use a worktree whose HEAD differs from the recorded base but has no diff vs `origin/main`.
- **A2 (more):** after preserving a job log centrally and before removing the worktree, update `daemon_jobs.log_path` to the central copy; test that the path points at the copy after removal.
- **A3 (more):** add a regression test for a configured cap below 150 with `prune_on_preflight` false in enforce mode (the cap still applies).
- **B1/B2 (more):** the next review attempt on the same PR (any head) bounds the previous attempt's attribution window; the retry budget stays keyed to the head.
- **All tasks:** record the red and green test runs in the PR; settle the `workspace.json` vs `config.json` location with the user's acknowledgement in the PR thread; section 9 metrics and out-of-repo sweep migration are follow-ups, not part of these PRs.

---

# PR-A: 3.1 Worktree lifecycle

### Task A0: flow_control settings helper

**Files:**
- Create: `synlynk/flow_control.py`
- Test: `tests/test_flow_control_settings.py`

- [ ] **Step 1: Write the failing test**

```python
from synlynk import flow_control


def test_defaults_when_unset(monkeypatch):
    monkeypatch.setattr(flow_control, "_load_config", lambda: {})
    assert flow_control.setting("worktrees.max", 150) == 150
    assert flow_control.mode("worktrees") == "observe"


def test_reads_nested_values_at_use_time(monkeypatch):
    cfg = {"flow_control": {"worktrees": {"max": 90, "mode": "enforce"}}}
    monkeypatch.setattr(flow_control, "_load_config", lambda: cfg)
    assert flow_control.setting("worktrees.max", 150) == 90
    assert flow_control.mode("worktrees") == "enforce"


def test_bad_mode_falls_back_to_observe(monkeypatch):
    monkeypatch.setattr(
        flow_control, "_load_config",
        lambda: {"flow_control": {"worktrees": {"mode": "yolo"}}},
    )
    assert flow_control.mode("worktrees") == "observe"


def test_record_event_returns_without_raising_when_no_db(monkeypatch):
    monkeypatch.setattr(flow_control, "_get_db", lambda: None)
    assert flow_control.record_event("worktrees", "would_prune", {"n": 1}) is False
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_flow_control_settings.py`
Expected: FAIL, `ModuleNotFoundError: synlynk.flow_control`.

- [ ] **Step 3: Implement**

```python
"""Settings and observe-mode event log for pipeline flow control (spec 3.5)."""
from __future__ import annotations

import json
from typing import Any

VALID_MODES = ("observe", "enforce")


def _load_config() -> dict:
    from synlynk import load_config
    return load_config()


def _get_db():
    from synlynk import _get_db
    return _get_db()


def setting(path: str, default: Any) -> Any:
    """Read ``flow_control.<path>`` at call time; ``path`` is dotted."""
    node: Any = _load_config().get("flow_control") or {}
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def mode(item: str) -> str:
    value = setting(f"{item}.mode", "observe")
    return value if value in VALID_MODES else "observe"


def record_event(item: str, kind: str, detail: dict) -> bool:
    """Append one flow-control event to ``state.db``. Never raises."""
    try:
        conn = _get_db()
        if conn is None:
            return False
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS flow_control_events ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "ts TEXT DEFAULT CURRENT_TIMESTAMP, item TEXT, kind TEXT, detail TEXT)"
            )
            conn.execute(
                "INSERT INTO flow_control_events (item, kind, detail) VALUES (?,?,?)",
                (item, kind, json.dumps(detail, sort_keys=True)),
            )
            conn.commit()
            return True
        finally:
            conn.close()
    except Exception:
        return False
```

- [ ] **Step 4: Verify the config location.** Run `python3 -c "from synlynk import load_config; print(load_config().get('flow_control'))"` in a scratch repo after writing `{"flow_control":{"worktrees":{"max":90}}}` to `.synlynk/workspace.json`. If it prints `None`, add `flow_control` to the keys `load_workspace()` passes through (find them with `grep -n "def load_workspace" synlynk/__init__.py`) and add a test `test_flow_control_survives_load_config` that writes the file and asserts `load_config()["flow_control"]["worktrees"]["max"] == 90`. The spec says `.synlynk/config.json`; `load_config()` composes `workspace.json`, `billing.json` and policy and only reads `config.json` as a legacy fallback. Decide in this task: store `flow_control` in `.synlynk/workspace.json` (the live composed file) and record in the PR AND in the devlog (spec 3.5 requires config changes to be logged) that this supersedes the spec wording; get the user's acknowledgement in the PR thread before merging. Wrap all `flow_control.setting`/`mode` reads inside the preflight and observe paths in the same exception guard as the prune call so a config read failure keeps today's decision. Also wire every spec 3.5 setting through `flow_control.setting`, with these defaults: `worktrees.max` 150, `worktrees.prune_on_preflight` true, `wip.soft` 15, `wip.hard` 30, `wip.cache_minutes` 5, `wip.stale_cache_minutes` 30, `review.max_attempts` 3, `stale.days` 14, `stale.grace_days` 7, `<item>.min_observe_days` 7 and `review.exclusion_days` 7.

- [ ] **Step 5: Run tests, commit**

Run: `pytest -q tests/test_flow_control_settings.py` — Expected: PASS.
```bash
git add synlynk/flow_control.py tests/test_flow_control_settings.py
git commit -m "feat(flow): settings helper for flow_control (gh:#<story>)"
```

### Task A1: base-SHA no-op test

Replaces the `origin/main`-only comparison in `_cleanup_noop_worktree` with: clean tree AND a RECORDED `base_sha` AND either (a) `HEAD` == `base_sha` (any base, including a PR branch) or (b) the job is main-based (`base_sha` is an ancestor of `origin/main`) and has no diff vs `origin/main`. A job with no recorded base is always kept. Branch handling: the branch is deleted with `git branch -d` only on path (b); on path (a) it is kept. A failed `branch -d` after the worktree is gone is a warning and the function still returns True.

**Files:**
- Modify: `synlynk/jobs.py` (new helper above `_cleanup_noop_worktree`, then use it at the diff check, lines ~1141-1152)
- Test: `tests/test_noop_worktree_cleanup.py`

- [ ] **Step 1: Write the failing tests** (append; reuse the file's `_git`, `_job_worktree` and the `git_worktree_repo` fixture)

```python
def test_review_worktree_at_recorded_base_is_removed(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    # a PR-head commit that differs from main
    _git(repo, "checkout", "-q", "-b", "pr-head")
    (repo / "pr.txt").write_text("x")
    _git(repo, "add", "pr.txt")
    _git(repo, "commit", "-q", "-m", "pr work")
    pr_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "checkout", "-q", "-")
    path = repo / "worktrees" / "rev1"
    _git(repo, "worktree", "add", "-b", "dispatch/codex/rev1", str(path), "pr-head")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    job = {"id": "job-rev1", "worktree_path": str(path),
           "worktree_branch": "dispatch/codex/rev1", "base_sha": pr_sha}

    assert jobs._cleanup_noop_worktree(job) is True
    assert not path.exists()
    # the branch is preserved: it is not merged into main, so branch -d must not be required
    assert _git(repo, "show-ref", "--verify", "refs/heads/dispatch/codex/rev1").returncode == 0


def test_main_equivalent_worktree_without_recorded_base_is_kept(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo, "dispatch/codex/nobase")   # branched from main, no changes
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    job = {"id": "job-nobase", "worktree_path": str(path),
           "worktree_branch": "dispatch/codex/nobase"}     # NO base_sha

    assert _git(path, "diff", "--quiet", "origin/main", "HEAD").returncode == 0  # truly main-equivalent
    assert jobs._cleanup_noop_worktree(job) is False
    assert path.exists()


def test_main_based_noop_with_base_is_removed_and_branch_deleted(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo, "dispatch/codex/mainbased")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    job = {"id": "job-mb", "worktree_path": str(path),
           "worktree_branch": "dispatch/codex/mainbased", "base_sha": base}

    assert jobs._cleanup_noop_worktree(job) is True
    assert not path.exists()


def test_head_moved_past_base_is_kept(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo, "dispatch/codex/moved")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    (path / "new.txt").write_text("work")
    _git(path, "add", "new.txt")
    _git(path, "commit", "-q", "-m", "work")
    job = {"id": "job-moved", "worktree_path": str(path),
           "worktree_branch": "dispatch/codex/moved", "base_sha": base}

    assert jobs._cleanup_noop_worktree(job) is False
    assert path.exists()
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_noop_worktree_cleanup.py`
Expected: the first test FAILS (worktree kept because it differs from main); the others pass or fail only where the recorded-base requirement is new (`test_main_equivalent_worktree_without_recorded_base_is_kept` FAILS against today's code, which removes main-equivalent trees without a base). Existing tests in this file whose job dicts lack `base_sha` and expect removal must be given a `base_sha` equal to the worktree's starting HEAD.

- [ ] **Step 3: Implement.** Add above `_cleanup_noop_worktree`:

```python
def _worktree_matches_recorded_base(worktree_path: str, base_sha: Optional[str]) -> bool:
    """True when HEAD equals the commit recorded at dispatch (spec 3.1)."""
    recorded = (base_sha or "").strip()
    if not recorded:
        return False
    try:
        head = subprocess.run(
            ["git", "-C", worktree_path, "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False,
        ).stdout.strip()
        base = subprocess.run(
            ["git", "-C", worktree_path, "rev-parse", "--verify", f"{recorded}^{{commit}}"],
            capture_output=True, text=True, check=False,
        ).stdout.strip()
    except Exception:
        return False
    return bool(head) and head == base
```

Add a second helper next to it:

```python
def _base_is_main_based(repo_root: str, base_sha: Optional[str]) -> bool:
    """True when the recorded base is reachable from origin/main (a main-based job)."""
    recorded = (base_sha or "").strip()
    if not recorded:
        return False
    r = subprocess.run(
        ["git", "-C", repo_root, "merge-base", "--is-ancestor", recorded, "origin/main"],
        capture_output=True, text=True, check=False,
    )
    return r.returncode == 0
```

Then in `_cleanup_noop_worktree`, replace the block that runs `git diff --quiet origin/main HEAD` and returns False on `diff.returncode != 0` with:

```python
    base_sha = (job.get("base_sha") or "").strip()
    if not base_sha:
        return False  # no recorded base: never prove no-op from main equivalence alone
    at_base = _worktree_matches_recorded_base(worktree_path, base_sha)
    if not at_base:
        if not _base_is_main_based(repo_root, base_sha):
            return False
        try:
            diff = subprocess.run(
                ["git", "-C", worktree_path, "diff", "--quiet", "origin/main", "HEAD"],
                capture_output=True, text=True, check=False,
            )
        except Exception:
            return False
        if diff.returncode != 0:
            return False
```

Then replace the `deleted = subprocess.run(... "branch", "-d" ...)` block (after the worktree is removed) with:

```python
    if at_base:
        print(f"  🧹 removed no-op worktree; kept branch {branch}")
    else:
        deleted = subprocess.run(
            ["git", "-C", repo_root, "branch", "-d", branch],
            capture_output=True, text=True, check=False,
        )
        if deleted.returncode != 0:
            # the worktree is already gone; report the leftover branch, do not report failure
            print(f"  ⚠ removed worktree but could not delete branch {branch}: {(deleted.stderr or '').strip()}")
```

Keep the lease release and the final `return True` after it.

- [ ] **Step 4: Run tests, commit**

Run: `pytest -q tests/test_noop_worktree_cleanup.py` — Expected: PASS.
```bash
git add synlynk/jobs.py tests/test_noop_worktree_cleanup.py
git commit -m "fix(jobs): treat a worktree at its recorded base as no-op (gh:#<story>)"
```

### Task A2: branch-preserving removal function

**Files:**
- Create: `synlynk/worktree_flow_prune.py`
- Test: `tests/test_worktree_flow_prune.py`

Contract: `prune_safe_worktrees(repo_root, *, apply: bool, jobs: dict) -> dict` returns `{"candidates": [...], "removed": [...], "kept": {path: reason}}`. A candidate is a job worktree that is clean, not protected, not running, and either (a) at its recorded base (review jobs) or (b) fix/implement with `HEAD` reachable from its own push ref (`refs/remotes/origin/<branch>`) or `HEAD` an ancestor of the merged PR's final head. It never runs `git branch` or `git push`. It copies the job log and exit receipt out of the worktree first (same method as `_cleanup_noop_worktree`) and keeps the worktree if that copy fails.

- [ ] **Step 1: Write the failing tests**

```python
import subprocess
from synlynk import worktree_flow_prune as wfp


def _git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True)


def _wt(repo, name, start="HEAD"):
    path = repo / "worktrees" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-b", f"dispatch/codex/{name}", str(path), start)
    return path


def test_dry_run_removes_nothing(git_worktree_repo):
    repo = git_worktree_repo
    path = _wt(repo, "a")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    jobs = {str(path): {"id": "job-a", "task_type": "review", "base_sha": base,
                        "worktree_branch": "dispatch/codex/a", "status": "completed"}}
    out = wfp.prune_safe_worktrees(str(repo), apply=False, jobs=jobs)
    assert str(path) in out["candidates"] and out["removed"] == []
    assert path.exists()


def test_apply_removes_worktree_but_keeps_branch(git_worktree_repo):
    repo = git_worktree_repo
    path = _wt(repo, "b")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    jobs = {str(path): {"id": "job-b", "task_type": "review", "base_sha": base,
                        "worktree_branch": "dispatch/codex/b", "status": "completed"}}
    out = wfp.prune_safe_worktrees(str(repo), apply=True, jobs=jobs)
    assert out["removed"] == [str(path)]
    assert not path.exists()
    assert _git(repo, "show-ref", "--verify", "refs/heads/dispatch/codex/b").returncode == 0


def test_dirty_and_running_and_unpushed_are_kept(git_worktree_repo):
    repo = git_worktree_repo
    dirty = _wt(repo, "c")
    (dirty / "x.txt").write_text("dirty")
    running = _wt(repo, "d")
    unpushed = _wt(repo, "e")
    (unpushed / "u.txt").write_text("u")
    _git(unpushed, "add", "u.txt")
    _git(unpushed, "commit", "-q", "-m", "unpushed")
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    jobs = {
        str(dirty): {"id": "j-c", "task_type": "review", "base_sha": base, "status": "completed"},
        str(running): {"id": "j-d", "task_type": "review", "base_sha": base, "status": "running"},
        str(unpushed): {"id": "j-e", "task_type": "implement", "base_sha": base,
                        "worktree_branch": "dispatch/codex/e", "status": "completed"},
    }
    out = wfp.prune_safe_worktrees(str(repo), apply=True, jobs=jobs)
    assert out["removed"] == []
    assert set(out["kept"]) == {str(dirty), str(running), str(unpushed)}


def test_log_preservation_failure_keeps_worktree(git_worktree_repo, monkeypatch):
    repo = git_worktree_repo
    path = _wt(repo, "f")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    jobs = {str(path): {"id": "j-f", "task_type": "review", "base_sha": base, "status": "completed"}}
    monkeypatch.setattr(wfp, "_preserve_job_log", lambda job, path: False)
    out = wfp.prune_safe_worktrees(str(repo), apply=True, jobs=jobs)
    assert out["removed"] == [] and path.exists()
```

- [ ] **Step 2: Run to verify failure** — `pytest -q tests/test_worktree_flow_prune.py` → FAIL, module missing.

- [ ] **Step 3: Implement.** Create `synlynk/worktree_flow_prune.py`:

```python
"""Branch-preserving worktree pruning for pipeline flow control (spec 3.1).

The only destructive step is ``git worktree remove``. Branches are never
deleted here; that stays under the Worktree Hygiene Protocol.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional

TERMINAL = {"completed", "failed", "cancelled", "canceled", "noop", "no-op"}


def _git(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, check=False)


def _clean(path: str) -> bool:
    res = _git(path, "status", "--short", "--untracked-files=all")
    return res.returncode == 0 and not res.stdout.strip()


def _head(path: str) -> str:
    return _git(path, "rev-parse", "HEAD").stdout.strip()


def _at_base(path: str, base_sha: Optional[str]) -> bool:
    base = (base_sha or "").strip()
    if not base:
        return False
    resolved = _git(path, "rev-parse", "--verify", f"{base}^{{commit}}").stdout.strip()
    return bool(resolved) and resolved == _head(path)


def _reachable_from_push_ref(path: str, branch: Optional[str]) -> bool:
    if not branch:
        return False
    ref = f"refs/remotes/origin/{branch}"
    if _git(path, "rev-parse", "--verify", ref).returncode != 0:
        return False
    return _git(path, "merge-base", "--is-ancestor", "HEAD", ref).returncode == 0


def _preserve_job_log(job: dict, path: str) -> bool:
    log_path = job.get("log_file") or job.get("log_path")
    if not log_path or not os.path.isfile(log_path):
        return True
    try:
        from synlynk.daemon import _daemon_state_path

        central = _daemon_state_path("logs", os.path.basename(log_path))
        os.makedirs(os.path.dirname(central), exist_ok=True)
        if os.path.abspath(log_path) != os.path.abspath(central):
            shutil.copy2(log_path, central)
            if os.path.isfile(log_path + ".exit"):
                shutil.copy2(log_path + ".exit", central + ".exit")
        return True
    except Exception:
        return False


def _protected(path: str, branch: Optional[str]) -> bool:
    from synlynk.worktree_hygiene import WorktreeEntry, _is_protected_entry

    return _is_protected_entry(WorktreeEntry(path=path, branch=branch or "", head=""))


def classify(path: str, job: dict) -> Optional[str]:
    """Return None when removable, else the reason it is kept."""
    if (job.get("status") or "").lower() not in TERMINAL:
        return "job not terminal"
    if not os.path.isdir(path):
        return "path missing"
    if not _clean(path):
        return "dirty"
    if _protected(path, job.get("worktree_branch")):
        return "protected"
    if (job.get("task_type") or "").lower() == "review":
        return None if _at_base(path, job.get("base_sha")) else "review not at base"
    if _reachable_from_push_ref(path, job.get("worktree_branch")):
        return None
    return "commits not on a push ref"


def prune_safe_worktrees(repo_root: str, *, apply: bool, jobs: dict) -> dict:
    """``jobs`` maps worktree path -> job dict (id, task_type, status, base_sha, ...)."""
    out = {"candidates": [], "removed": [], "kept": {}}
    for path, job in jobs.items():
        reason = classify(path, job)
        if reason:
            out["kept"][path] = reason
            continue
        out["candidates"].append(path)
        if not apply:
            continue
        # Re-check immediately before removal (spec 3.1).
        if classify(path, job):
            out["kept"][path] = "changed before removal"
            continue
        if not _preserve_job_log(job, path):
            out["kept"][path] = "log not preserved"
            continue
        res = subprocess.run(
            ["git", "-C", repo_root, "worktree", "remove", path],
            capture_output=True, text=True, check=False,
        )
        if res.returncode == 0:
            out["removed"].append(path)
        else:
            out["kept"][path] = f"remove failed: {(res.stderr or '').strip()}"
    return out
```

Check `WorktreeEntry`'s real constructor with `grep -n "class WorktreeEntry" -A8 synlynk/worktree_hygiene.py` and adjust the `_protected` call to match its fields; the test `test_dirty_and_running_and_unpushed_are_kept` exercises this path.

Also add `load_jobs_by_worktree(conn)` in the same module: `SELECT job_id, worktree_path, worktree_branch, base_sha, task_type, status, log_path FROM daemon_jobs WHERE worktree_path IS NOT NULL`, returning the dict `prune_safe_worktrees` expects. Confirm the column names with `PRAGMA table_info(daemon_jobs)` first and fix the SELECT to match; add a test that inserts two rows into a temp db and asserts the dict keys.

- [ ] **Step 4: Run tests, commit**

Run: `pytest -q tests/test_worktree_flow_prune.py` — Expected: PASS.
```bash
git add synlynk/worktree_flow_prune.py tests/test_worktree_flow_prune.py
git commit -m "feat(flow): branch-preserving worktree prune (gh:#<story>)"
```

### Task A3: prune before block, with observe/enforce

**Files:**
- Modify: `synlynk/dispatch_circuit_breaker.py:69` (add `prune_first` handling), `synlynk/dispatch.py` (both call sites, ~3985 and ~4831)
- Test: `tests/test_circuit_breaker.py`

Behaviour: when `worktree_count >= max_worktrees` and `flow_control.worktrees.prune_on_preflight` is true, run `prune_safe_worktrees`. In `observe` mode: log `would_prune` with the candidate list and still block on the actual count. In `enforce` mode: prune with `apply=True`, recount, block only if still at or over the limit. `max_worktrees` defaults from `flow_control.worktrees.max` (150). A block is reported with sentinel `PREFLIGHT_BLOCKED`.

- [ ] **Step 1: Write the failing tests**

```python
from synlynk import dispatch_circuit_breaker as cb


def test_observe_mode_still_blocks_and_logs(monkeypatch):
    events = []
    monkeypatch.setattr(cb, "_flow_mode", lambda: "observe")
    monkeypatch.setattr(cb, "_prune", lambda root, apply: {"candidates": ["a", "b"], "removed": []})
    monkeypatch.setattr(cb, "_record", lambda kind, detail: events.append(kind))
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    res = cb.check_dispatch_worktree_circuit_breaker(
        "/r", free_gb_override=100, max_worktrees=150)
    assert res["allowed"] is False and "would_prune" in events


def test_config_read_error_in_observe_keeps_baseline(monkeypatch):
    monkeypatch.setattr(cb, "_flow_mode", lambda: (_ for _ in ()).throw(RuntimeError("cfg")))
    monkeypatch.setattr(cb, "_record", lambda kind, detail: None)
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    res = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100, max_worktrees=150)
    assert res["allowed"] is False  # baseline decision, no exception


def test_observe_mode_swallows_prune_errors_and_keeps_baseline(monkeypatch):
    events = []
    monkeypatch.setattr(cb, "_flow_mode", lambda: "observe")
    monkeypatch.setattr(cb, "_prune", lambda root, apply: (_ for _ in ()).throw(RuntimeError("db")))
    monkeypatch.setattr(cb, "_record", lambda kind, detail: events.append(kind))
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    res = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100, max_worktrees=150)
    assert res["allowed"] is False  # same decision as today's cap
    assert "prune_error" in events


def test_enforce_mode_prunes_recounts_and_allows(monkeypatch):
    counts = iter([150, 148])
    monkeypatch.setattr(cb, "_flow_mode", lambda: "enforce")
    monkeypatch.setattr(cb, "_prune", lambda root, apply: {"candidates": ["a", "b"], "removed": ["a", "b"], "kept": {}})
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: next(counts))
    monkeypatch.setattr(cb, "_record", lambda kind, detail: None)
    res = cb.check_dispatch_worktree_circuit_breaker(
        "/r", free_gb_override=100, max_worktrees=150)
    assert res["allowed"] is True and res["worktree_count"] == 148


def test_enforce_still_blocks_when_prune_frees_nothing(monkeypatch):
    monkeypatch.setattr(cb, "_flow_mode", lambda: "enforce")
    monkeypatch.setattr(cb, "_prune", lambda root, apply: {"candidates": [], "removed": [], "kept": {"/w": "dirty"}})
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 150)
    monkeypatch.setattr(cb, "_record", lambda kind, detail: None)
    res = cb.check_dispatch_worktree_circuit_breaker("/r", free_gb_override=100, max_worktrees=150)
    assert res["allowed"] is False and res["sentinel"] == "PREFLIGHT_BLOCKED"


def test_below_limit_never_prunes(monkeypatch):
    monkeypatch.setattr(cb, "_count_git_worktrees", lambda root: 10)
    called = []
    monkeypatch.setattr(cb, "_prune", lambda *a, **k: called.append(1) or {"candidates": [], "removed": [], "kept": {}})
    res = cb.check_dispatch_worktree_circuit_breaker(
        "/r", free_gb_override=100, max_worktrees=150)
    assert res["allowed"] is True
    assert called == []  # a swallowed AssertionError cannot hide a wrong call
```

- [ ] **Step 2: Run to verify failure** — `pytest -q tests/test_circuit_breaker.py` → new tests FAIL (`_flow_mode` missing).

- [ ] **Step 3: Implement.** In `dispatch_circuit_breaker.py` add module-level seams and wire them:

```python
def _flow_mode() -> str:
    from synlynk import flow_control
    return flow_control.mode("worktrees")


def _record(kind: str, detail: dict) -> None:
    from synlynk import flow_control
    flow_control.record_event("worktrees", kind, detail)


def _prune(repo_root: str, apply: bool) -> dict:
    from synlynk import worktree_flow_prune as w
    from synlynk import _get_db

    conn = _get_db()
    try:
        jobs = w.load_jobs_by_worktree(conn)
    finally:
        conn.close()
    return w.prune_safe_worktrees(repo_root, apply=apply, jobs=jobs)
```

In `check_dispatch_worktree_circuit_breaker`, wrap EVERY flow-control read (settings, mode) and the prune in one guard, so a config or prune error in observe mode leaves today's decision untouched:

```python
    effective_max = max_worktrees          # today's cap by default
    if worktree_count_override is None and worktree_count >= max_worktrees:
        try:
            from synlynk import flow_control
            mode = _flow_mode()
            if flow_control.setting("worktrees.prune_on_preflight", True):
                apply = mode == "enforce"
                result = _prune(repo_root, apply)
                if not apply:
                    _record("would_prune", {"candidates": result["candidates"],
                                            "projected_count": worktree_count - len(result["candidates"]),
                                            "count": worktree_count})
                else:
                    _record("pruned", {"removed": result["removed"], "kept": result.get("kept", {})})
                    worktree_count = _count_git_worktrees(repo_root)
                    effective_max = int(flow_control.setting("worktrees.max", max_worktrees))
        except Exception as exc:
            try:
                _record("prune_error", {"error": str(exc)})
            except Exception:
                pass
            if _safe_mode() == "enforce":
                raise
            # observe (or unknown mode): fall through with the baseline count and cap
```

where `_safe_mode()` is a helper that returns `_flow_mode()` and returns `"observe"` if that call itself raises. Use `effective_max` in the existing limit comparison. and add `"sentinel": "PREFLIGHT_BLOCKED" if reasons else None` to the returned dict. The configured `worktrees.max` is applied only inside the guarded enforce branch above (`effective_max`), never in observe. Add a test that with mode `observe` and a configured max of 90 and 100 worktrees, the result is still allowed (default 150 applies). The block message should include the pruned count and the reasons candidates were kept (from `result["kept"]`). Both block paths must carry the `PREFLIGHT_BLOCKED` sentinel into the jobs outcome: where `dispatch.py` raises `RuntimeError(f"Dispatch circuit breaker tripped: ...")` prefix the message with `PREFLIGHT_BLOCKED:`, and where the structured preflight return (`dispatch.py` ~L4831-4837, `result["sentinel"]`) is turned into a failed job, store the same prefix in the job's error/outcome text, and and make sure `synlynk jobs` shows that string for a job that failed this way (find where the failed job status is rendered with `grep -n "circuit breaker tripped" synlynk/*.py` and add a test asserting the prefix).

- [ ] **Step 4: Run tests, then the wider suite**

Run: `pytest -q tests/test_circuit_breaker.py tests/test_noop_worktree_cleanup.py tests/test_worktree_flow_prune.py tests/test_flow_control_settings.py` — Expected: PASS.
Run: `pytest -q` — Expected: all pass.

- [ ] **Step 5: Update CLAUDE.md protocol note and commit**

In the Worktree Hygiene Protocol section add one line: "Dispatch preflight now prunes terminal, clean, pushed worktrees automatically (`flow_control.worktrees`); it never deletes branches." Commit and open the PR (blog stub not required; per-PR blog convention is retired).
```bash
git add synlynk/dispatch_circuit_breaker.py synlynk/dispatch.py tests/test_circuit_breaker.py CLAUDE.md
git commit -m "feat(flow): prune safe worktrees before blocking dispatch (gh:#<story>)"
```

---

# PR-B: 3.4 Review fallback

**Files:** Create `synlynk/review_fallback.py`, `tests/test_review_fallback.py`. Modify the reconcile path that sees a terminal review job (find it with `grep -n "gh_write_expect" synlynk/jobs.py synlynk/dispatch.py`; the hook point is where a terminal job with `gh_write_expect='review_posted'` is verified).

### Task B1: verify the effect

Signature: `review_posted_for_attempt(reviews, *, head_oid, expected_author, started_at, completed_at, next_attempt_started_at=None, now=None)`. The hook obtains `head_oid` from the head recorded on the `review_attempts` row at dispatch time (store it there, do not re-read it later) and `next_attempt_started_at` from the next `review_attempts` row for the same PR and head, if any. Add `from datetime import datetime, timezone` to the module.

- [ ] **Step 1: Failing tests** for `review_posted_for_attempt(reviews, *, head_oid, expected_author, started_at, completed_at, next_attempt_started_at=None, now=None)` which returns one of `"posted"`, `"review_not_posted"` (the full signature, including `now=None`, is given above). Verify `_parse_iso8601`'s actual signature at `gh_verify.py` L121 first; if it has no `naive_as` keyword, implement the local-naive handling in a small wrapper in `review_fallback.py` with a test:

```python
from synlynk import review_fallback as rf

T0, T1 = "2026-12-12T10:00:00Z", "2026-12-12T10:05:00Z"
REV = {"author": {"login": "synlynk-synlynk-qa"}, "state": "APPROVED",
       "submittedAt": "2026-12-12T10:03:00Z", "commit": {"oid": "abc"}}

def test_posted_when_head_author_and_window_match():
    assert rf.review_posted_for_attempt([REV], head_oid="abc", expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=T1) == "posted"

def test_old_head_fails():
    assert rf.review_posted_for_attempt([REV], head_oid="zzz", expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=T1) == "review_not_posted"

def test_outside_window_fails():
    late = dict(REV, submittedAt="2026-12-12T11:00:00Z")
    assert rf.review_posted_for_attempt([late], head_oid="abc", expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=T1) == "review_not_posted"

def test_no_completed_at_uses_next_attempt_bound():
    assert rf.review_posted_for_attempt([REV], head_oid="abc", expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=None,
                                        next_attempt_started_at=T1) == "posted"

def test_review_after_upper_bound_is_rejected_even_when_same_author_and_head():
    late = dict(REV, submittedAt="2026-12-12T10:30:00Z")
    assert rf.review_posted_for_attempt([late], head_oid="abc", expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=None,
                                        next_attempt_started_at=T1) == "review_not_posted"

def test_malformed_next_start_falls_back_to_now_and_rejects_late_review():
    from datetime import datetime, timezone
    late = dict(REV, submittedAt="2026-12-12T10:30:00Z")
    now = datetime(2026, 12, 12, 10, 5, tzinfo=timezone.utc)
    assert rf.review_posted_for_attempt([late], head_oid="abc", expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=None,
                                        next_attempt_started_at="not-a-time", now=now) == "review_not_posted"

def test_missing_head_or_start_is_not_posted():
    assert rf.review_posted_for_attempt([REV], head_oid=None, expected_author="synlynk-synlynk-qa",
                                        started_at=T0, completed_at=T1) == "review_not_posted"

def test_wrong_author_fails():
    assert rf.review_posted_for_attempt([REV], head_oid="abc", expected_author="someone-else",
                                        started_at=T0, completed_at=T1) == "review_not_posted"
```

- [ ] **Step 2: Run** `pytest -q tests/test_review_fallback.py` → FAIL.
- [ ] **Step 3: Implement** using `synlynk.gh_verify._parse_iso8601` and `_gh_logins_match`:

```python
from synlynk.gh_verify import _gh_logins_match, _parse_iso8601


def review_posted_for_attempt(reviews, *, head_oid, expected_author, started_at,
                              completed_at, next_attempt_started_at=None, now=None):
    if not head_oid or not expected_author or not started_at:
        return "review_not_posted"
    # Same local-naive timestamp semantics as the ledger (see gh_verify.py L121-129).
    start = _parse_iso8601(started_at, naive_as="local")
    if start is None:
        return "review_not_posted"  # unparsable start fails closed
    end = None
    for candidate in (completed_at, next_attempt_started_at):
        if candidate:
            parsed = _parse_iso8601(candidate, naive_as="local")
            if parsed is not None:   # a malformed bound is treated as absent, never as open-ended
                end = parsed
                break
    if end is None:
        end = now if now is not None else datetime.now(timezone.utc)
    for rev in reviews or []:
        if (rev.get("commit") or {}).get("oid") != head_oid:
            continue
        if not _gh_logins_match((rev.get("author") or {}).get("login"), expected_author):
            continue
        submitted = _parse_iso8601(rev.get("submittedAt"))
        if not submitted or (start and submitted < start):
            continue
        if end and submitted > end:
            continue
        return "posted"
    return "review_not_posted"
```

- [ ] **Step 4: Run, commit** (`feat(flow): verify a review job's effect (gh:#<story>)`).

### Task B2: retry on the next eligible harness

- [ ] **Step 1: Failing tests** for `next_attempt(state, *, eligible, author_harness, head_oid)` where `state` is `{"head_oid", "attempts": [{"harness","status"}]}` and `eligible` is a list of harness names (already filtered by the existing cross-harness+model rule and quota). Cases: returns the first eligible harness not in `attempts` and not the author; returns `("escalate","no_eligible")` when empty (zero attempts reported when none made); returns `("escalate","attempts_exhausted")` after 3 attempts; a changed `head_oid` resets the budget; a quota-exhausted harness (`status == "quota"`) is skipped without consuming an attempt; a preflight block is not an attempt.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**:

```python
def max_attempts() -> int:
    from synlynk import flow_control
    return int(flow_control.setting("review.max_attempts", 3))


def next_attempt(state, *, eligible, author_harness, head_oid):
    attempts = state.get("attempts", []) if state.get("head_oid") == head_oid else []
    counted = [a for a in attempts if a["status"] not in ("quota", "preflight_blocked")]
    if len(counted) >= max_attempts():
        return ("escalate", "attempts_exhausted")
    tried = {a["harness"] for a in attempts if a["status"] not in ("quota", "preflight_blocked")}
    for harness in eligible:
        if harness != author_harness and harness not in tried:
            return ("dispatch", harness)
    return ("escalate", "no_eligible")
```

- [ ] **Step 4: Persist and escalate.** Add `review_attempts(pr_number, head_oid, job_id, harness, status, reason, started_at, completed_at)` where `head_oid` and `started_at` are written by the code that DISPATCHES the review (at dispatch time, from the PR head read at that moment), `completed_at` and `status` are written at the terminal-job hook, and the next attempt's `started_at` for the same PR and head is what B1 receives as `next_attempt_started_at`. A quota failure discovered while dispatching is written as status `quota` (not counted, see `next_attempt`) and the harness is excluded from eligibility on the immediate re-pick. Add to `state.db` through the project's migration mechanism (copy the pattern of the latest file under `synlynk/migrations/`; add the migration plus a schema test), and `escalate(pr_number, outcomes, reason)` which, using `synlynk gh --role pm`, adds label `needs-human-review`, posts a comment listing the attempts actually made (zero to three) and the reason, and records a 7-day sweep-exclusion row. Test with a stubbed gh runner that the comment lists exactly the recorded attempts and that a solo-harness PR (eligible empty before attempt 1) reports zero attempts.
- [ ] **Step 5: Wire in observe mode.** At the terminal-job hook, call `review_posted_for_attempt`; on `review_not_posted` in `observe` mode record `review_not_posted` and the harness it would try next (via `flow_control.record_event("review", ...)`) and dispatch nothing; in `enforce` mode dispatch the retry with `synlynk dispatch <harness> --role qa --task-type review --force-harness --requires-gh-write` built by the existing dispatch helper. A gh API error records `review_check_unavailable` and triggers no retry (test it).
- [ ] **Step 6: Full suite, commit.** `pytest -q`; commit `feat(flow): review fallback retry and escalation (gh:#<story>)`.

---

# PR-C: 3.2 WIP limit

**Files:** Create `synlynk/wip_limit.py`, `tests/test_wip_limit.py`; modify the preflight in `dispatch.py` near the circuit-breaker call (~4829) and the CLI dispatch parser to add `--override-wip "<reason>"`.

### Task C1: count and decide

- [ ] **Step 1: Failing tests** for `count_open_dispatch_prs(prs)` (counts non-draft PRs authored by a role App and not labelled `parked`, `held`, `release`, `keep-open`) and `decide(count, task_type, *, soft=15, hard=30)` returning `"allow"`, `"defer"` or `"refuse"`:

```python
from synlynk import wip_limit as w

def test_counts_only_role_app_non_draft_unlabelled():
    prs = [
        {"user": {"login": "synlynk-synlynk-dev[bot]"}, "draft": False, "labels": []},   # REST shape
        {"user": {"login": "synlynk-synlynk-dev[bot]"}, "draft": True, "labels": []},
        {"user": {"login": "nikhilsoman"}, "draft": False, "labels": []},
        {"user": {"login": "synlynk-synlynk-dev[bot]"}, "draft": False, "labels": [{"name": "parked"}]},
        {"author": {"login": "app/synlynk-synlynk-dev"}, "isDraft": False, "labels": []},  # gh pr shape
    ]
    assert w.count_open_dispatch_prs(prs) == 2

def test_thresholds():
    assert w.decide(14, "implement") == "allow"
    assert w.decide(15, "implement") == "defer"
    assert w.decide(30, "implement") == "refuse"

def test_review_fix_docs_always_allowed_at_hard():
    for t in ("review", "fix", "docs", "merge"):
        assert w.decide(99, t) == "allow"
```

- [ ] **Step 2: Implement** both functions (role-App detection: login starts with `synlynk-synlynk-`; confirm against `synlynk gh --role dev -- api user --jq .login` output in a scratch run and note it in the PR).
- [ ] **Step 3: Count source with cache.** `current_count()` reads open PRs through `synlynk gh --role qa -- api --paginate repos/nikhilsoman/synlynk/pulls?state=open&per_page=100` (paginate fully; a fixed 200-item cap can omit qualifying PRs when earlier results are excluded). The role App login GitHub returns for PR authors is `app/synlynk-synlynk-dev` in `gh pr` output and `synlynk-synlynk-dev[bot]` in the REST API; the detector reads `user.login` or `author.login`, `draft` or `isDraft`, strips a trailing `[bot]` and a leading `app/`, then matches the `synlynk-synlynk-` prefix; the fixture above covers both payload shapes, caches the count 5 minutes in `state.db` or a small JSON under `.synlynk/`; on gh failure reuse a cache younger than 30 minutes, else return `None` (fail open with a printed warning). Tests: fresh cache avoids a gh call; stale-but-under-30-min used on failure; no cache and failure returns `None`.
- [ ] **Step 4: Wire preflight.** Dispatch preflight does NOT defer. In preflight: observe mode records `would_refuse` for implement work at the hard limit; enforce mode refuses implement work at the hard limit with the count and threshold. Soft deferral (`would_defer`/`defer`) and review/merge priority are applied only by the sweep and wake paths in C1b. `--override-wip "<reason>"` bypasses and writes an audit event through `flow_control.record_event("wip", "override", {"reason": ...})`; refuse an empty reason. Tests for each branch, including that the override writes the event.
- [ ] **Step 5: Full suite, commit** (`feat(flow): WIP limit on open dispatch PRs (gh:#<story>)`).

---

# PR-D: 3.3 Staleness rule

**Files:** Create `synlynk/pr_staleness.py`, `tests/test_pr_staleness.py`; the sweep entry point is wherever the MAINTAINER sweep runs today (find with `grep -rn "maintainer" synlynk/*.py | grep -i sweep`; if the sweep tooling is outside the repo, the spec filed moving it in as separate work, so ship `pr_staleness.classify` plus a `synlynk pr stale --dry-run` CLI that the sweep calls).

### Task D1: classification

- [ ] **Step 1: Failing tests** for `classify(pr, *, now, main_contains_change, mode)` returning one of `skip`, `notice`, `close`, `close_superseded`, `observe_log`:

```python
from datetime import datetime, timedelta, timezone
from synlynk import pr_staleness as ps

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)

def pr(**kw):
    base = {"labels": [], "files": ["docs/a.md"], "last_activity": NOW - timedelta(days=20),
            "conflicts": True, "approved_on_head": False, "stale_notice_at": None}
    base.update(kw)
    return base

def test_exempt_labels_never_closed():
    for lab in ("release", "parked", "held", "keep-open", "security"):
        assert ps.classify(pr(labels=[lab]), now=NOW, main_contains_change=False, mode="enforce") == "skip"

def test_policy_and_version_files_exempt():
    for f in (".synlynk/policy.json", "VERSION", ".github/workflows/ci.yml"):
        assert ps.classify(pr(files=[f]), now=NOW, main_contains_change=False, mode="enforce") == "skip"

def test_approved_head_exempt_even_if_superseded():
    assert ps.classify(pr(approved_on_head=True), now=NOW, main_contains_change="abc1234", mode="enforce") == "skip"

def test_fresh_pr_skipped():
    assert ps.classify(pr(last_activity=NOW - timedelta(days=3)), now=NOW,
                       main_contains_change=False, mode="enforce") == "skip"

def test_first_pass_is_notice():
    assert ps.classify(pr(), now=NOW, main_contains_change=False, mode="enforce") == "notice"

def test_second_pass_after_grace_closes():
    p = pr(stale_notice_at=NOW - timedelta(days=8))
    assert ps.classify(p, now=NOW, main_contains_change=False, mode="enforce") == "close"

def test_activity_after_notice_clears_countdown():
    p = pr(stale_notice_at=NOW - timedelta(days=8), last_activity=NOW - timedelta(days=1))
    assert ps.classify(p, now=NOW, main_contains_change=False, mode="enforce") == "skip"

def test_superseded_skips_notice_in_enforce():
    assert ps.classify(pr(conflicts=False), now=NOW, main_contains_change="abc1234", mode="enforce") == "close_superseded"

def test_observe_mode_never_closes():
    assert ps.classify(pr(), now=NOW, main_contains_change="abc1234", mode="observe") == "observe_log"

def test_unknown_state_is_not_closed():
    assert ps.classify(pr(conflicts=None), now=NOW, main_contains_change=None, mode="enforce") == "skip"

def test_no_conflict_not_superseded_is_not_stale():
    assert ps.classify(pr(conflicts=False), now=NOW, main_contains_change=False, mode="enforce") == "skip"
```

`main_contains_change` is `None` (unknown), `False` or a landing SHA string. Add this test, which would fail if `classify` compared with `is True`:

```python
def test_superseded_uses_sha_truthiness_and_returns_it():
    assert ps.classify(pr(conflicts=False), now=NOW, main_contains_change="abc1234",
                       mode="enforce") == "close_superseded"
    assert ps.landing_sha_for_comment("abc1234") == "abc1234"
```

`classify` must test `bool(main_contains_change)`, never identity with `True`; the sweep passes the SHA to `apply(action, pr, landing_sha=...)`.

- [ ] **Step 2: Implement** `classify` with `EXEMPT_LABELS`, `EXEMPT_PATHS` (`.synlynk/policy.json`, `VERSION`, `pyproject.toml`, anything under `.github/`), days and grace from `flow_control.stale.days` (14) and `flow_control.stale.grace_days` (7), `None` for unknown conflict/supersession meaning skip. A PR is stale only when idle beyond the days AND (`conflicts is True` OR `bool(main_contains_change)`).
- [ ] **Step 3: Activity clock.** `last_activity(pr_events, bot_login)` takes the max timestamp of commits, reviews and comments excluding comments by the bot whose body contains the marker `<!-- synlynk:stale-notice -->`. Test that the bot's own notice does not reset the clock and that a human comment does.
- [ ] **Step 4: Actions.** `apply(action, pr, landing_sha=None)`: `notice` adds label `stale` and posts the 7-day notice comment (marker included) via `synlynk gh --role pm`; `close` and `close_superseded` close with a comment naming the reason (for superseded, the landing commit) via the `pm` role and keep the branch. Test with a stubbed gh runner: the branch is never deleted, the comment text contains the reason and, for superseded, a commit SHA, and observe mode posts the notice only and never closes.
- [ ] **Step 5: Supersession check.** `main_contains_change(pr_files_patch, repo)` returns the landing commit SHA (a string, truthy) only when every changed file's patch already applies as a no-op on `origin/main` (`git apply --check -R` succeeds on the PR diff; find the SHA with `git log -1 --format=%H -S<marker> origin/main -- <file>`), `False` when it does not, and `None` when the diff cannot be fetched. `classify` takes this value as `main_contains_change`, and `apply('close_superseded')` puts the SHA in the closing comment. Test with a temp repo where the same change landed under another commit.
- [ ] **Step 6: Full suite, commit** (`feat(flow): stale PR classification and closing (gh:#<story>)`).

---

# Cross-cutting tasks

### Task X1: Promotion evidence and status display (follow-up, separate PR)

Out of this plan's four PRs per spec section 9: showing throughput, queue age and worktree count in `synlynk status`, and the weekly metrics issue. File them as tickets labelled `tech-debt` when PR-A merges; do not bundle.

### Task X2: Promotion from observe to enforce

Owned by the TPM role. Each item moves to `enforce` only after BOTH the tunable seven-day minimum observe duration (`<item>.min_observe_days`) AND the applicable clean streak in spec section 5 are met, with the evidence (queries against `flow_control_events`, `review_attempts` and GitHub) recorded in the promotion PR. No plan task is needed beyond the setting flip.

---

## Self-review

- **Spec coverage:** 3.1 → A0-A3 (base-SHA test, branch-preserving removal, log preservation, prune-before-block, `PREFLIGHT_BLOCKED`, settings). 3.2 → C1 (counted set, thresholds, override audit, cache and fail-open). 3.3 → D1 (activity clock, exemptions, supersession, grace, observe). 3.4 → B1-B2 (effect verification, attempt budget 3, eligibility, escalation, observe). 3.5 → A0. Rollout modes → `flow_control.mode`. Spec 3.1 rule (b) is covered by task A2c.
- **Placeholders:** `gh:#<story>` in commit subjects is filled from the story ids generated after this plan is committed. Steps that say "find with grep" name the exact command because the symbol locations were not all verified at plan time (migration pattern, sweep entry point, `WorktreeEntry` fields, `daemon_jobs` columns); each has a test that fails if the guess is wrong.
- **Type consistency:** `prune_safe_worktrees(repo_root, *, apply, jobs)` and `load_jobs_by_worktree(conn)` are used with the same signatures in A2 and A3; `flow_control.mode(item)` and `flow_control.setting(path, default)` are used the same way in every PR; `review_posted_for_attempt` and `next_attempt` keep their keyword names across B1/B2.

---

## Review round 1 amendments (Codex review of this plan, head `65e62457`)

Fixed inline above: the A1 positive test now asserts the branch is kept and no longer depends on `branch -d`; the A3 observe test no longer uses the count override that bypasses pruning; observe-mode prune errors are contained and the configured cap applies only in enforce; B1 gains an upper bound (`now` fallback), required-field guards, local-naive timestamps and a late-review test; preflight-blocked attempts no longer count as tried; WIP counting paginates and accepts both role-App login formats; supersession returns the landing SHA; settings location and every spec 3.5 key are pinned in A0; X2 requires both the observe floor and the clean streak; the `prune_safe_worktrees` contract lists `jobs`.

Added steps (each follows the same red-run, implement, green-run, commit cycle; every task in C1 and D1 must show a failing run before implementation):

- **A2b, prune safety.** In `prune_safe_worktrees` (a) in ENFORCE mode only, run `git fetch --quiet origin <branch>` (best effort) before trusting `refs/remotes/origin/<branch>`, treat a failed fetch as "keep"; in OBSERVE mode never fetch or touch refs: candidate discovery is read-only and uses the refs already present; (b) restrict the push-ref rule to `implement`, `fix` and `test` task types and keep everything else; (c) re-read the job row from `state.db` immediately before removal (not the cached dict) and keep the worktree if the status changed; (d) after copying the log, update `daemon_jobs.log_path` to the central copy, as `_cleanup_noop_worktree` does. One test per point.
- **A2c, spec 3.1 rule (b).** Add the merged-PR rule: keep unless `gh pr view --json state,headRefOid` shows MERGED and local `HEAD` is an ancestor of the PR's final head; a local descendant of the PR head is kept. Stub the gh runner in tests.
- **A3b, observe recount.** In observe mode record the projected recount (`worktree_count - len(candidates)`) in the `would_prune` event.
- **B2b, wiring.** All escalation side effects (the `needs-human-review` label, the comment, the sweep exclusion row, the zero-attempt path) are gated on `enforce`; in observe they only record events. Add a test that observe mode never labels, comments or excludes a PR, and a test where a quota-exhausted harness would otherwise be selected and is skipped without spending the attempt.  Persist attempts in the sweep path (including the zero-attempt solo-harness path that never reaches a terminal-job hook), re-read the PR head and recompute eligibility immediately before each retry and before escalation, and consume the 7-day sweep exclusion. Test each.
- **C1b, wiring.** Remove soft deferral from dispatch preflight in C1 (preflight only hard-refuses implement work in enforce mode); deferral lives only in sweep and wake.  Soft deferral applies in sweep and wake and gives review/merge work priority; hard refusal applies only to implement preflight. Test the three task-type paths.
- **D1b, wiring.** Thread roadmap placement into `classify`: unknown placement prevents closing, missing placement flags for review. Define observe mode as posting the notice comment only (no label, no close). Add the concrete sweep integration (`synlynk pr stale --dry-run` plus the sweep call site found by the grep in D1) and test it.

## Review round 3 amendments (Codex review at `48251262`)

Scope: the stray cost-archive files that a prior commit swept in were reverted; the PR diff is the plan file only.

Additional required tests and contracts (each needs a red run before its implementation step):

- **A1:** the main-diff fallback applies only when the job has a recorded base equal to `origin/main`; a main-equivalent worktree with NO recorded base is kept (test it). Its `branch -d` path is unchanged and only reached for main-based jobs.
- **A2b/A2:** the push-ref rule covers `implement` and `fix` task types only (not `test`); terminal states come from the ledger's full terminal-state set including failed and no-op review outcomes; the loader joins the PR identity needed by A2c.
- **A3:** every `flow_control.mode/setting` read in the preflight path sits inside the same guard as the prune call, and the structured preflight return (dispatch.py ~L4831) maps to the jobs outcome with the `PREFLIGHT_BLOCKED` sentinel, as the exception path does. Test: with `flow_control` raising, the decision equals the baseline.
- **B1:** a malformed `next_attempt_started_at` is treated as absent and falls to `now`, never unbounded. Test it. B1 tests pass `now` explicitly.
- **B2:** quota discovered during dispatch is recorded as `quota` (not counted) and feeds eligibility on the next attempt; `review.exclusion_days` is read through `flow_control.setting`.
- **C1:** C1 contains no preflight deferral; C1b adds deferral in sweep and wake only. Reconcile any remaining C1 wording to this.
- **D1:** add `test_renewed_activity_resets_notice`: a PR with a persisted notice whose `last_activity` is newer than the notice is classified from scratch (notice invalidated, label removed, 7-day grace restarts). The enforce sweep entry is `synlynk pr stale` without `--dry-run`; `--dry-run` stays the observe-safe default.
- **X1/X2:** X1 also shows the spec 3.5 settings alongside measured values; X2 records every promotion edit in the devlog.

**Round 4 note:** the A1 recipe and intro, the A3 guarded code, the B1 end-of-window code and tests, the B2 persistence step, and the C1 preflight step were rewritten in place so the recipe text itself matches these amendments. Where an amendment above and a recipe disagree, the recipe is now authoritative and the amendment is explanatory.
