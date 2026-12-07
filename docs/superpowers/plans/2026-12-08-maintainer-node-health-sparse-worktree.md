# MAINTAINER Node Health, Cycle SLAs & 10× Sparse-Worktree Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the `L1/L2/L3` `MAINTAINER` node-health and cycle-SLA governance system (`#5768`) together with the 10× sparse-worktree footprint reduction and Approach 3 pre-dispatch disk/worktree circuit breaker (`#5778`).

**Architecture:** Decompose the work into focused, independently testable modules: schema/charter updates, tiered worktree hygiene with zero-loss quarantine bundles, quota-aware per-stage cycle SLA tracking, user-space node disk/log/pytest cleanup, sparse-worktree graph-cache symlinking + `--no-cone` scoping + pre-dispatch circuit breaker, and final integration into `synlynk/maintainer.py:run_maintainer_wake_cycle`. All autonomous mutations are gated by `get_agent_autonomy_level("maintainer")` from `synlynk/autonomy.py`.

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
- Modify: `synlynk/config_schema.py`
- Test: `tests/test_config_schema_node_health.py`

**Interfaces:**
- Produces: schema keys `maintainer`, `cycle_sla`, `node_health` validated by `synlynk.config_schema.validate_workspace_config(data: dict) -> list[str]`.

- [ ] **Step 1: Write the failing test**

```python
from synlynk.config_schema import WORKSPACE_SCHEMA, validate


def test_workspace_schema_accepts_maintainer_cycle_sla_and_node_health():
    sample = {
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
    errors = validate(sample, WORKSPACE_SCHEMA)
    assert errors == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_config_schema_node_health.py::test_workspace_schema_accepts_maintainer_cycle_sla_and_node_health -v`
Expected: FAIL with unknown schema keys or validation error if strict, or missing expected schema definitions.

- [ ] **Step 3: Add `maintainer`, `cycle_sla`, and `node_health` to `WORKSPACE_SCHEMA` in `synlynk/config_schema.py` and update `.synlynk/charters/maintainer.json`**

Add the `maintainer`, `cycle_sla`, and `node_health` field specs to `WORKSPACE_SCHEMA` in `synlynk/config_schema.py` and add nightly worktree hygiene, per-stage cycle SLA enforcement, and disk health to `autonomous_authorities` and `wake_cycle_sop` in `.synlynk/charters/maintainer.json`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_config_schema_node_health.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/config_schema.py .synlynk/charters/maintainer.json tests/test_config_schema_node_health.py
git commit -m "feat(maintainer): extend workspace schema and maintainer charter for node health"
```

---

### Task 2: `L1`/`L2`/`L3` Tiered Worktree Cleanup & Zero-Loss Quarantine

**Files:**
- Create: `synlynk/worktree_hygiene.py`
- Test: `tests/test_worktree_hygiene.py`

**Interfaces:**
- Consumes: `synlynk.autonomy.AutonomyLevel`, `synlynk.autonomy.get_agent_autonomy_level`
- Produces:
  - `BOOKKEEPING_NOISE_FILES: tuple[str, ...]`
  - `quarantine_worktree(repo_root: str, worktree_path: str, branch: str, quarantine_dir: str) -> dict`
  - `run_tiered_worktree_hygiene(repo_root: str, autonomy_level: AutonomyLevel, stale_ttl_days: int = 7, quarantine_root: str | None = None) -> dict`

- [ ] **Step 1: Write the failing tests**

```python
from pathlib import Path
from synlynk.autonomy import AutonomyLevel
from synlynk.worktree_hygiene import quarantine_worktree, run_tiered_worktree_hygiene


def test_quarantine_worktree_creates_bundle_and_patch(tmp_path):
    # Initialize a temporary git repo + dirty unmerged worktree
    repo = tmp_path / "repo"
    repo.mkdir()
    import subprocess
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_worktree_hygiene.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.worktree_hygiene'`

- [ ] **Step 3: Implement `synlynk/worktree_hygiene.py`**

Implement `quarantine_worktree` (creates `commits.bundle` for `main..HEAD`, `working.patch` for `git diff HEAD`, copies untracked files, writes `manifest.json`) and `run_tiered_worktree_hygiene` enforcing `L1_ADVISORY` (report only), `L2_GATED` (discard bookkeeping noise on merged worktrees and remove), and `L3_AUTONOMOUS` (quarantine & remove stale unmerged worktrees older than `stale_ttl_days`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_worktree_hygiene.py -v`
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
- Consumes: `synlynk.autonomy.AutonomyLevel`
- Produces:
  - `compute_effective_elapsed_seconds(started_at: float, now: float, pause_intervals: list[tuple[float, float]]) -> float`
  - `evaluate_stage_sla(stage: str, started_at: float, now: float, pause_intervals: list[tuple[float, float]], config: dict, autonomy_level: AutonomyLevel) -> dict`

- [ ] **Step 1: Write the failing tests**

```python
from synlynk.autonomy import AutonomyLevel
from synlynk.cycle_sla import compute_effective_elapsed_seconds, evaluate_stage_sla


def test_quota_pause_intervals_subtracted_from_sla_clock():
    # 30h wall time, 10h paused due to quota exhaustion -> 20h effective (< 24h SLA)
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

Run: `pytest tests/test_cycle_sla.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.cycle_sla'`

- [ ] **Step 3: Implement `synlynk/cycle_sla.py`**

Compute clamped overlap between `[started_at, now]` and merged `pause_intervals`, compare against `per_stage_hours[stage] * 3600`, and cap `breach_action` by `AutonomyLevel` (`L1_ADVISORY` -> `alert_only`, `L2_GATED` -> `alert_only`/`auto_nudge`, `L3_AUTONOMOUS` -> `reroute_or_park`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_cycle_sla.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/cycle_sla.py tests/test_cycle_sla.py
git commit -m "feat(sla): add per-stage cycle SLA evaluator with quota-exhaustion pause"
```

---

### Task 4: Node Disk Health, `daemon.log` Rotation & Safe `$TMPDIR/pytest-of-*` Guard

**Files:**
- Create: `synlynk/node_health.py`
- Test: `tests/test_node_health.py`

**Interfaces:**
- Consumes: `synlynk.autonomy.AutonomyLevel`
- Produces:
  - `check_pytest_ini_retention(repo_root: str) -> dict`
  - `rotate_daemon_log(log_path: str, max_bytes: int = 20 * 1024 * 1024) -> bool`
  - `prune_stale_pytest_tmp(tmp_root: str, is_pytest_running_fn=None) -> list[str]`
  - `run_node_health_check(repo_root: str, synlynk_home: str, autonomy_level: AutonomyLevel, free_pct: float | None = None) -> dict`

- [ ] **Step 1: Write the failing tests**

```python
from synlynk.node_health import check_pytest_ini_retention, prune_stale_pytest_tmp, rotate_daemon_log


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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_node_health.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.node_health'`

- [ ] **Step 3: Implement `synlynk/node_health.py`**

Implement `check_pytest_ini_retention`, `rotate_daemon_log` (retains latest `max_bytes`), `prune_stale_pytest_tmp` (refuses to delete when `is_pytest_running_fn()` or `pgrep -f pytest` is true), and `run_node_health_check` applying `<20%` warn, `<15%` cleanup (`L2`/`L3`), and `<10%` emergency cache cleanup (`L3` only).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_node_health.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/node_health.py tests/test_node_health.py
git commit -m "feat(node-health): add disk threshold checks, log rotation, and pytest tmp guard"
```

---

### Task 5: 10× Sparse-Worktree Footprint Reduction & Dispatch Disk/Worktree Circuit Breaker (#5778)

**Files:**
- Modify: `synlynk/worktree_sparse.py`
- Create: `synlynk/dispatch_circuit_breaker.py`
- Test: `tests/test_worktree_sparse_reduction.py`

**Interfaces:**
- Consumes: `synlynk.worktree_sparse.MANDATORY_SPARSE_CONE_DIRS`, `synlynk.worktree_sparse.create_sparse_cone_worktree`
- Produces:
  - `link_shared_graph_caches(repo_root: str, worktree_path: str) -> list[str]` (symlinks `.synlynk/graphify-out`, `.synlynk/graph`, `.synlynk/docgraph.json` when present in `repo_root/.synlynk`)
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

Run: `pytest tests/test_worktree_sparse_reduction.py -v`
Expected: FAIL (`"docs" in MANDATORY_SPARSE_CONE_DIRS`, missing `link_shared_graph_caches` and `synlynk.dispatch_circuit_breaker`)

- [ ] **Step 3: Update `synlynk/worktree_sparse.py` and create `synlynk/dispatch_circuit_breaker.py`**

Remove `"docs"` from `MANDATORY_SPARSE_CONE_DIRS` (keep `docs/` opted-in only when `scoped_paths` references `docs/...`), add `link_shared_graph_caches`, invoke it in `create_sparse_cone_worktree`, and implement `check_dispatch_worktree_circuit_breaker` in `synlynk/dispatch_circuit_breaker.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_worktree_sparse_reduction.py tests/test_worktree_sparse.py tests/test_worktree_sparse_ast.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/worktree_sparse.py synlynk/dispatch_circuit_breaker.py tests/test_worktree_sparse_reduction.py
git commit -m "perf(worktree): symlink shared graph caches, narrow sparse cones, add circuit breaker (gh:#5778)"
```

---

### Task 6: Wire Tiered Hygiene & Node Health into `run_maintainer_wake_cycle`

**Files:**
- Modify: `synlynk/maintainer.py:954-1030`
- Test: `tests/test_maintainer_node_health_integration.py`

**Interfaces:**
- Consumes: `synlynk.worktree_hygiene.run_tiered_worktree_hygiene`, `synlynk.node_health.run_node_health_check`, `synlynk.autonomy.get_agent_autonomy_level`
- Produces: `run_maintainer_wake_cycle(repo_root: str = ".") -> dict` returning `"worktree_hygiene"` and `"node_health"` summary keys.

- [ ] **Step 1: Write the failing test**

```python
from unittest.mock import patch
from synlynk.maintainer import run_maintainer_wake_cycle


def test_wake_cycle_includes_worktree_hygiene_and_node_health(tmp_path):
    with patch("synlynk.maintainer.run_tiered_worktree_hygiene", return_value={"removed": 0}) as m_wt, \
         patch("synlynk.maintainer.run_node_health_check", return_value={"status": "ok"}) as m_nh:
        res = run_maintainer_wake_cycle(str(tmp_path))
    assert m_wt.called
    assert m_nh.called
    assert "worktree_hygiene" in res
    assert "node_health" in res
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_maintainer_node_health_integration.py -v`
Expected: FAIL (`"worktree_hygiene"` / `"node_health"` not invoked or missing from result)

- [ ] **Step 3: Wire `run_tiered_worktree_hygiene` and `run_node_health_check` into `run_maintainer_wake_cycle` in `synlynk/maintainer.py`**

Import `run_tiered_worktree_hygiene`, `run_node_health_check`, and `get_agent_autonomy_level("maintainer")` inside `run_maintainer_wake_cycle`, run them non-destructively (recording any errors in the wake summary), and attach `"worktree_hygiene"` and `"node_health"` to the returned dict.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_maintainer_node_health_integration.py tests/test_maintainer.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/maintainer.py tests/test_maintainer_node_health_integration.py
git commit -m "feat(maintainer): wire tiered worktree hygiene and node health into wake cycle"
```
