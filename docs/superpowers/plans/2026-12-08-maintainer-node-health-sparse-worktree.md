---
status: implemented
---

# MAINTAINER Node Health, Cycle SLAs & 10× Sparse-Worktree Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the `L1/L2/L3` `MAINTAINER` node-health and cycle-SLA backend governance system (`#5768`) together with the 10× sparse-worktree footprint reduction and Approach 3 pre-dispatch disk/worktree circuit breaker (`#5778`).

**Architecture:** Decompose the work into focused, independently testable modules: schema/charter updates, tiered worktree hygiene with zero-loss quarantine bundles and `L1` digest, quota-aware per-stage cycle SLA tracking, user-space node disk/log/backup/`pytest` cleanup wired into `synlynk/doctor.py`, sparse-worktree graph-cache symlinking + `--no-cone` scoping + pre-dispatch circuit breaker wired into `synlynk/dispatch.py`, and final integration into `synlynk/maintainer.py:run_maintainer_wake_cycle`. All autonomous mutations are gated by `get_agent_autonomy_level("maintainer")` from `synlynk/autonomy.py`.
*(Scope note: Agent Studio UI controls in `synlynk/viz/` for `cycle_sla` and `MAINTAINER` settings are tracked as a separate Phase 2 UI follow-up outside this backend plan.)*

**Tech Stack:** Python 3.12+, `pytest`, `git` (`worktree`, `bundle`, `sparse-checkout`), JSON schema validation (`synlynk/config_schema.py`).

**Spec:** `docs/superpowers/specs/2026-12-07-maintainer-charter-node-health-design.md` (PR `#5768`) and GitHub Issue `#5778`.

## Global Constraints
- `MAINTAINER` operates strictly in user-space: allowed scopes are current workspace repo + worktrees, `.synlynk/`, `~/.synlynk/`, and `$TMPDIR/pytest-of-*`.
- Forbidden scopes: never `sudo`, never host-wide `~/Library/` or unrelated repositories, never delete unmerged code/docs without a recoverable quarantine bundle (`L3`) or explicit approval (`L2`).
- Process-safety guard: never delete `$TMPDIR/pytest-of-*` while any `pytest` process is active (`pgrep -f pytest`).
- Disk-free thresholds: warn `< 20%` free (`DISK_PRESSURE_WARN`), action `< 15%` free (`L2`/`L3`), emergency `< 10%` free (`L3` only).
- Worktree bloat target (`#5778`): share/symlink `.synlynk/graphify-out`, `.synlynk/graph`, and `.synlynk/docgraph.json` instead of duplicating `113 MB` per worktree, and exclude `docs/` from default sparse cones unless explicitly scoped.

---

### Task 1: Workspace Config Schema & `MAINTAINER` Charter Extensions

**Files:**
- Modify: `.synlynk/charters/maintainer.json`
- Modify: `synlynk/charters.py` (`DEFAULT_ROLE_CHARTERS["maintainer"]`)
- Modify: `synlynk/config_schema.py` (`WORKSPACE_SCHEMA`)
- Test: `tests/test_config_schema_node_health.py`

**Interfaces:**
- Produces: schema keys `maintainer`, `cycle_sla`, `node_health` in `WORKSPACE_SCHEMA["fields"]` validated by `synlynk.config_schema.validate(data: dict, schema: dict) -> list[str]`.

- [ ] **Step 1: Write the failing test**

```python
from synlynk.config_schema import WORKSPACE_SCHEMA, validate


def test_workspace_schema_defines_and_validates_node_health_keys():
    for key in ("maintainer", "cycle_sla", "node_health"):
        assert key in WORKSPACE_SCHEMA["fields"]

    valid = {
        "schema_version": 1,
        "maintainer": {
            "nightly_worktree_cleanup_hour": 2,
            "stale_worktree_ttl_days": 7,
            "bookkeeping_noise_files": ["GEMINI.md", "CLAUDE.md"],
        },
        "cycle_sla": {
            "pause_on_quota_exhaustion": True,
            "per_stage_hours": {
                "goal": 24,
                "spec": 24,
                "plan": 24,
                "implement": 24,
                "review": 24,
                "merge": 24,
            },
            "breach_action": "auto_nudge",
        },
        "node_health": {
            "warn_free_pct": 20,
            "cleanup_free_pct": 15,
            "emergency_free_pct": 10,
            "daemon_log_max_mb": 20,
            "log_retention_days": 14,
        },
    }
    assert validate(valid, WORKSPACE_SCHEMA) == []

    invalid = {
        "schema_version": 1,
        "cycle_sla": {"breach_action": "invalid_mode"},
        "node_health": {"warn_free_pct": "not-an-int"},
    }
    errors = validate(invalid, WORKSPACE_SCHEMA)
    assert len(errors) >= 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_config_schema_node_health.py`
Expected: FAIL (`AssertionError: 'maintainer' not in WORKSPACE_SCHEMA["fields"]`)

- [ ] **Step 3: Add `maintainer`, `cycle_sla`, and `node_health` to `WORKSPACE_SCHEMA` in `synlynk/config_schema.py` and align `.synlynk/charters/maintainer.json` + `synlynk/charters.py`**

Add nested field specs (types, bounds, and `breach_action` enum `{"alert_only", "auto_nudge", "reroute_or_park"}`) to `WORKSPACE_SCHEMA["fields"]` in `synlynk/config_schema.py`. Add nightly worktree hygiene, per-stage cycle SLA enforcement, and disk health to `autonomous_authorities` and `wake_cycle_sop` in `.synlynk/charters/maintainer.json` and `DEFAULT_ROLE_CHARTERS["maintainer"]` in `synlynk/charters.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_config_schema_node_health.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/config_schema.py synlynk/charters.py .synlynk/charters/maintainer.json tests/test_config_schema_node_health.py
git commit -m "feat(maintainer): extend workspace schema and maintainer charter for node health"
```

---

### Task 2: `L1`/`L2`/`L3` Tiered Worktree Cleanup, Digest & Zero-Loss Quarantine

**Files:**
- Create: `synlynk/worktree_hygiene.py`
- Test: `tests/test_worktree_hygiene.py`

**Interfaces:**
- Consumes: `synlynk.autonomy.AutonomyLevel`, `synlynk.autonomy.get_agent_autonomy_level`
- Produces:
  - `BOOKKEEPING_NOISE_FILES: tuple[str, ...]`
  - `quarantine_worktree(repo_root: str, worktree_path: str, branch: str, quarantine_dir: str) -> dict`
  - `build_l1_needs_review_digest(findings: list[dict]) -> str`
  - `run_tiered_worktree_hygiene(repo_root: str, autonomy_level: AutonomyLevel, stale_ttl_days: int = 7, quarantine_root: str | None = None) -> dict`

- [ ] **Step 1: Write the failing tests**

```python
import subprocess
from pathlib import Path
from synlynk.autonomy import AutonomyLevel
from synlynk.worktree_hygiene import (
    build_l1_needs_review_digest,
    quarantine_worktree,
    run_tiered_worktree_hygiene,
)


def test_quarantine_worktree_creates_bundle_and_patch(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    (repo / "README.md").write_text("base\n")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True)

    wt = tmp_path / "wt1"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-b", "dispatch/codex/job-test", str(wt), "main"], check=True)
    (wt / "feature.py").write_text("print('hi')\n")
    subprocess.run(["git", "-C", str(wt), "add", "feature.py"], check=True)
    subprocess.run(["git", "-C", str(wt), "commit", "-m", "feat"], check=True)
    (wt / "feature.py").write_text("print('dirty')\n")

    q_root = tmp_path / "quarantine"
    receipt = quarantine_worktree(str(repo), str(wt), "dispatch/codex/job-test", str(q_root))
    assert receipt["bundle_exists"] is True
    assert receipt["patch_bytes"] > 0
    assert Path(receipt["bundle_path"]).exists()
    assert Path(receipt["patch_path"]).exists()


def test_build_l1_needs_review_digest_summarizes_dirty_and_nested():
    digest = build_l1_needs_review_digest([
        {"branch": "dispatch/codex/job-1", "category": "dirty_noise", "nested_children": 2},
    ])
    assert "dispatch/codex/job-1" in digest
    assert "dirty_noise" in digest
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_worktree_hygiene.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.worktree_hygiene'`

- [ ] **Step 3: Implement `synlynk/worktree_hygiene.py`**

Implement `quarantine_worktree` (creates `commits.bundle` for `main..HEAD`, `working.patch` for `git diff HEAD`, copies untracked files, writes `manifest.json`), `build_l1_needs_review_digest` (formats daily digest markdown for dirty noise, unpushed `dispatch/*`, and nested parent blockers), and `run_tiered_worktree_hygiene` enforcing `L1_ADVISORY` (digest only), `L2_GATED` (discard bookkeeping noise on merged worktrees and remove), and `L3_AUTONOMOUS` (quarantine & remove stale unmerged worktrees older than `stale_ttl_days`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_worktree_hygiene.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/worktree_hygiene.py tests/test_worktree_hygiene.py
git commit -m "feat(worktree): add L1/L2/L3 tiered worktree hygiene with quarantine bundles"
```

---

### Task 3: Per-Stage Cycle SLA Clock & Quota-Exhaustion Pause

**Files:**
- Create: `synlynk/cycle_sla.py`
- Test: `tests/test_cycle_sla.py`

**Interfaces:**
- Consumes: `synlynk.autonomy.AutonomyLevel`, `synlynk.sentinel._write_sentinel_alert`
- Produces:
  - `compute_effective_elapsed_seconds(started_at: float, now: float, pause_intervals: list[tuple[float, float]]) -> float`
  - `evaluate_stage_sla(stage: str, started_at: float, now: float, pause_intervals: list[tuple[float, float]], config: dict, autonomy_level: AutonomyLevel) -> dict`
  - `enforce_cycle_slas(goals: list[dict], now: float, config: dict, autonomy_level: AutonomyLevel, sentinel_path: str | None = None) -> list[dict]`

- [ ] **Step 1: Write the failing tests**

```python
from synlynk.autonomy import AutonomyLevel
from synlynk.cycle_sla import compute_effective_elapsed_seconds, evaluate_stage_sla


def test_quota_pause_intervals_subtracted_from_sla_clock():
    elapsed = compute_effective_elapsed_seconds(
        started_at=0.0,
        now=30 * 3600.0,
        pause_intervals=[(5 * 3600.0, 15 * 3600.0)],
    )
    assert elapsed == 20 * 3600.0
    verdict = evaluate_stage_sla(
        stage="review",
        started_at=0.0,
        now=30 * 3600.0,
        pause_intervals=[(5 * 3600.0, 15 * 3600.0)],
        config={"per_stage_hours": {"review": 24}, "breach_action": "auto_nudge"},
        autonomy_level=AutonomyLevel.L2_GATED,
    )
    assert verdict["breached"] is False


def test_breach_action_respects_autonomy_level():
    verdict = evaluate_stage_sla(
        stage="implement",
        started_at=0.0,
        now=26 * 3600.0,
        pause_intervals=[],
        config={"per_stage_hours": {"implement": 24}, "breach_action": "auto_nudge"},
        autonomy_level=AutonomyLevel.L1_ADVISORY,
    )
    assert verdict["breached"] is True
    assert verdict["action"] == "alert_only"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_cycle_sla.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.cycle_sla'`

- [ ] **Step 3: Implement `synlynk/cycle_sla.py`**

Compute clamped overlap between `[started_at, now]` and merged `pause_intervals`, compare against `per_stage_hours[stage] * 3600`, cap `breach_action` by `AutonomyLevel` (`L1_ADVISORY` -> `alert_only`, `L2_GATED` -> `alert_only`/`auto_nudge`, `L3_AUTONOMOUS` -> `reroute_or_park`), and implement `enforce_cycle_slas` to emit `CYCLE_SLA_BREACHED` sentinel alerts via `_write_sentinel_alert` and return structured nudge/reroute actions.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_cycle_sla.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/cycle_sla.py tests/test_cycle_sla.py
git commit -m "feat(sla): add per-stage cycle SLA evaluator with quota-exhaustion pause"
```

---

### Task 4: Node Disk Health, Log/Backup Pruning & `doctor` `pytest` Retention Check

**Files:**
- Create: `synlynk/node_health.py`
- Modify: `synlynk/cli.py` / `synlynk/doctor.py` (wire `check_pytest_ini_retention` into `synlynk doctor`)
- Test: `tests/test_node_health.py`

**Interfaces:**
- Consumes: `synlynk.autonomy.AutonomyLevel`
- Produces:
  - `check_pytest_ini_retention(repo_root: str) -> dict` (checks both `pytest.ini` and `pyproject.toml`)
  - `rotate_daemon_log(log_path: str, max_bytes: int = 20 * 1024 * 1024) -> bool`
  - `prune_old_logs_and_backups(synlynk_home: str, log_retention_days: int = 14, backup_retention_days: int = 30, keep_backups: int = 2) -> dict`
  - `prune_stale_pytest_tmp(tmp_root: str, is_pytest_running_fn=None) -> list[str]`
  - `run_node_health_check(repo_root: str, synlynk_home: str, autonomy_level: AutonomyLevel, free_pct: float | None = None) -> dict`

- [ ] **Step 1: Write the failing tests**

```python
import os
import time
from synlynk.node_health import (
    check_pytest_ini_retention,
    prune_old_logs_and_backups,
    prune_stale_pytest_tmp,
    rotate_daemon_log,
)


def test_prune_stale_pytest_tmp_skips_when_pytest_active(tmp_path):
    d = tmp_path / "pytest-of-user" / "pytest-1"
    d.mkdir(parents=True)
    removed = prune_stale_pytest_tmp(str(tmp_path), is_pytest_running_fn=lambda: True)
    assert removed == []
    assert d.exists()


def test_rotate_daemon_log_truncates_to_tail(tmp_path):
    log = tmp_path / "daemon.log"
    log.write_bytes(b"a" * 2048)
    rotated = rotate_daemon_log(str(log), max_bytes=512)
    assert rotated is True
    assert log.stat().st_size == 512


def test_check_pytest_ini_retention_detects_missing_policy(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n")
    res = check_pytest_ini_retention(str(tmp_path))
    assert res["configured"] is False


def test_prune_old_logs_and_backups_keeps_latest_two_backups(tmp_path):
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    old_log = logs_dir / "old.log"
    old_log.write_text("x")
    old_ts = time.time() - 20 * 86400
    os.utime(old_log, (old_ts, old_ts))

    for i in range(3):
        bak = tmp_path / f"state.db.pre-migration-{i}.bak"
        bak.write_text("bak")
        ts = time.time() - (40 - i) * 86400
        os.utime(bak, (ts, ts))

    res = prune_old_logs_and_backups(str(tmp_path), log_retention_days=14, backup_retention_days=30, keep_backups=2)
    assert str(old_log) in res["logs_removed"]
    assert len(res["backups_removed"]) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_node_health.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.node_health'`

- [ ] **Step 3: Implement `synlynk/node_health.py` and wire `check_pytest_ini_retention` into `synlynk doctor`**

Implement `check_pytest_ini_retention` (checking `pytest.ini` and `pyproject.toml`), `rotate_daemon_log`, `prune_old_logs_and_backups` (pruning `.synlynk/logs/` >14d and `state.db.pre-migration-*.bak` >30d while keeping latest 2), `prune_stale_pytest_tmp` (skipping when `is_pytest_running_fn()` or `pgrep -f pytest` is active), and `run_node_health_check` (`<20%` warn, `<15%` cleanup for `L2`/`L3`, `<10%` emergency cache cleanup for `L3`). Wire `check_pytest_ini_retention` into `synlynk doctor`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest -q tests/test_node_health.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/node_health.py tests/test_node_health.py synlynk/doctor.py
git commit -m "feat(node-health): add disk thresholds, log/backup pruning, pytest guard, and doctor check"
```

---

### Task 5: 10× Sparse-Worktree Footprint Reduction & Dispatch Disk/Worktree Circuit Breaker (#5778)

**Files:**
- Modify: `synlynk/worktree_sparse.py`
- Modify: `synlynk/dispatch.py` (wire `check_dispatch_worktree_circuit_breaker` in `_preflight_dispatch` / `_create_job_worktree` and `link_shared_graph_caches` in sparse + fallback worktree paths)
- Create: `synlynk/dispatch_circuit_breaker.py`
- Modify: `tests/test_worktree_sparse.py:78,126` (update assertions superseded by excluding `"docs"` from default mandatory cones)
- Test: `tests/test_worktree_sparse_reduction.py`

**Interfaces:**
- Consumes: `synlynk.worktree_sparse.MANDATORY_SPARSE_CONE_DIRS`, `synlynk.worktree_sparse.create_sparse_cone_worktree`
- Produces:
  - `link_shared_graph_caches(repo_root: str, worktree_path: str) -> list[str]` (symlinks `.synlynk/graphify-out`, `.synlynk/graph`, `.synlynk/docgraph.json` when present in `repo_root/.synlynk`)
  - `create_sparse_cone_worktree(..., no_cone: bool = True)` (uses `--no-cone` for targeted graph-traversed file paths while preserving cone compatibility when needed)
  - `check_dispatch_worktree_circuit_breaker(repo_root: str, min_free_gb: float = 20.0, max_worktrees: int = 150) -> dict` (`allowed: bool`, `reason: str`, `free_gb: float`, `worktree_count: int`)

- [ ] **Step 1: Write the failing tests**

```python
from synlynk.dispatch_circuit_breaker import check_dispatch_worktree_circuit_breaker
from synlynk.worktree_sparse import MANDATORY_SPARSE_CONE_DIRS, link_shared_graph_caches


def test_docs_not_in_default_mandatory_sparse_cones():
    assert "docs" not in MANDATORY_SPARSE_CONE_DIRS


def test_link_shared_graph_caches_symlinks_heavy_artifacts(tmp_path):
    repo = tmp_path / "repo"
    wt = tmp_path / "wt"
    (repo / ".synlynk" / "graphify-out").mkdir(parents=True)
    (repo / ".synlynk" / "docgraph.json").write_text("{}")
    (wt / ".synlynk").mkdir(parents=True)

    linked = link_shared_graph_caches(str(repo), str(wt))
    assert "graphify-out" in linked
    assert (wt / ".synlynk" / "graphify-out").is_symlink()
    assert (wt / ".synlynk" / "docgraph.json").is_symlink()


def test_dispatch_circuit_breaker_trips_on_low_disk(tmp_path):
    res = check_dispatch_worktree_circuit_breaker(
        str(tmp_path), min_free_gb=20.0, max_worktrees=150,
        free_gb_override=12.5, worktree_count_override=40,
    )
    assert res["allowed"] is False
    assert "disk" in res["reason"].lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_worktree_sparse_reduction.py`
Expected: FAIL (`"docs" in MANDATORY_SPARSE_CONE_DIRS`, missing `link_shared_graph_caches` and `synlynk.dispatch_circuit_breaker`)

- [ ] **Step 3: Implement sparse-worktree reduction, circuit breaker, and dispatch wiring**

Remove `"docs"` from `MANDATORY_SPARSE_CONE_DIRS` in `synlynk/worktree_sparse.py` (keep `docs/` opted-in only when `scoped_paths` references `docs/...`), add `--no-cone` file-level sparse checkout support in `create_sparse_cone_worktree`, add `link_shared_graph_caches`, wire `link_shared_graph_caches` into both sparse and fallback worktree creation in `synlynk/dispatch.py`, implement `check_dispatch_worktree_circuit_breaker` in `synlynk/dispatch_circuit_breaker.py` (checking `shutil.disk_usage(repo_root)` / `/System/Volumes/Data` and `git worktree list`), wire it into `synlynk/dispatch.py`, and update superseded `docs/archive/old.md` assertions in `tests/test_worktree_sparse.py:78,126`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest -q tests/test_worktree_sparse_reduction.py tests/test_worktree_sparse.py tests/test_worktree_sparse_ast.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/worktree_sparse.py synlynk/dispatch_circuit_breaker.py synlynk/dispatch.py tests/test_worktree_sparse_reduction.py tests/test_worktree_sparse.py
git commit -m "perf(worktree): symlink shared graph caches, narrow sparse cones, add circuit breaker (gh:#5778)"
```

---

### Task 6: Wire Tiered Hygiene, Cycle SLAs & Node Health into `run_maintainer_wake_cycle`

**Files:**
- Modify: `synlynk/maintainer.py:1-30,954-1030`
- Test: `tests/test_maintainer_node_health_integration.py`

**Interfaces:**
- Consumes:
  - `synlynk.worktree_hygiene.run_tiered_worktree_hygiene`
  - `synlynk.cycle_sla.enforce_cycle_slas`
  - `synlynk.node_health.run_node_health_check`
  - `synlynk.autonomy.get_agent_autonomy_level`
- Produces: `run_maintainer_wake_cycle(repo_root: str = ".") -> dict` returning `"worktree_hygiene"`, `"cycle_slas"`, and `"node_health"` summary keys.

- [ ] **Step 1: Write the failing test**

```python
from unittest.mock import patch
from synlynk.autonomy import AutonomyLevel
from synlynk.maintainer import run_maintainer_wake_cycle


def test_wake_cycle_includes_worktree_hygiene_cycle_slas_and_node_health(tmp_path):
    with patch("synlynk.maintainer.get_agent_autonomy_level", return_value=AutonomyLevel.L1_ADVISORY), \
         patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed": 0}) as m_wt, \
         patch("synlynk.maintainer.enforce_cycle_slas", return_value=[]) as m_sla, \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}) as m_nh:
        res = run_maintainer_wake_cycle(str(tmp_path))
    assert m_wt.called
    assert m_sla.called
    assert m_nh.called
    assert "worktree_hygiene" in res
    assert "cycle_slas" in res
    assert "node_health" in res
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest -q tests/test_maintainer_node_health_integration.py`
Expected: FAIL (`AttributeError: <module 'synlynk.maintainer'> does not have the attribute 'run_tiered_worktree_hygiene'`)

- [ ] **Step 3: Wire module-level imports and wake-cycle calls in `synlynk/maintainer.py`**

Import `run_tiered_worktree_hygiene`, `enforce_cycle_slas`, `run_node_health_check`, and `get_agent_autonomy_level` at module level in `synlynk/maintainer.py`, call them inside `run_maintainer_wake_cycle` using `get_agent_autonomy_level("maintainer")` (recording any exceptions cleanly without crashing the wake cycle), and attach `"worktree_hygiene"`, `"cycle_slas"`, and `"node_health"` to the returned summary dict.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest -q tests/test_maintainer_node_health_integration.py tests/test_maintainer.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/maintainer.py tests/test_maintainer_node_health_integration.py
git commit -m "feat(maintainer): wire tiered worktree hygiene, cycle SLAs, and node health into wake cycle"
```
