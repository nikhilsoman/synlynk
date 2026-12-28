---
status: implemented
---

# Code Graph Release Fidelity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repo, implementation is routed through `synlynk dispatch` (one story per dispatch), not generic subagents.

**Goal:** Make every graph-derived answer (impact, pack, context cache, domain graph) state which snapshot it came from, its coverage, and its status — and make the extractor→consumer path actually work.

**Architecture:** Fix the verified producer/consumer contract breaks first (Phase 1), put all graph reads behind one versioned adapter with explicit status states (Phase 2), then bind graphs to an immutable, atomically published generation with a manifest (Phase 3), and guard it with reconciliation and CI (Phase 4).

**Tech Stack:** Python 3 stdlib only (project rule), pytest, Graphify 0.9.67 (external CLI, pinned), git.

**Spec:** `docs/superpowers/specs/2026-12-01-code-graph-release-fidelity-design.md` (merged, PR #5614)
**Tracking:** gh:#5612 · goal `goal-f9979a60` · phase 50 / arc v0.41.2

---

## Dependency-Ranked Task List

Rank = earliest wave a task can start. Tasks in the same rank touch disjoint files and may be dispatched in parallel. A task may start only when every task in its "Needs" column has **merged**. The "Files touched" column was rebuilt from the task bodies after the DECIDE review (`project-docs/decisions/2026-12-01-decide-review-gh-5612-goal-f9979a60-code.md`).

| Rank | Task | Story | Needs | Files touched | Parallel with |
|------|------|-------|-------|---------------|---------------|
| 0 | **T1** Path/import fix, `--out` repair, migration, version pin | `story-d9e34938` | — | `scan.py`, `_constants.py`, `tests/test_graph_path_contract.py`, `tests/test_scan_graphify_auto.py` | T3 |
| 0 | **T3** `graph_schema` adapter + validation | `story-cf5d456f` | — | new `graph_schema.py`, `tests/test_graph_schema.py` | T1 |
| 1 | **T2** Real-extractor producer contract tests | `story-d9e34938` | T1 | `tests/graphify_fixture.py`, `tests/test_graphify_producer_contract.py` | T4, T5 |
| 1 | **T4** Migrate `impact.py` (calls-only + separate inferred) | `story-cf5d456f` | T3 | `impact.py`, impact tests | T2, T5 |
| 1 | **T5** Migrate `pack.py`, `graph_cache.py`, `domaingraph.py` | `story-cf5d456f` | T3 | those 3 files + test | T2, T4 |
| 2 | **T6** 100% coverage, independent stale/partial flags, status API | `story-f211e819` | T1, T3 | `scan.py`, `graph_schema.py` (`resolve_graph_path`), new `graph_coverage.py`, `graph_status.py`, `tests/test_scan_graphify_auto.py` | — |
| 3 | **T7** Consumer contract tests (real Graphify → all four consumers) | `story-f211e819` | T2, T4, T5, T6 | tests only | — |
| 4 | **T8** Generation manifest, fingerprint, clean-worktree identity | `story-ac301bfb` | T6, T7 | new `graph_generation.py` | — |
| 5 | **T9** Immutable publication, whole-build lock, hash-verified fail-closed reads | `story-ac301bfb` | T8 | `graph_generation.py`, `graph_schema.py`, `scan.py`, `tests/graphify_fixture.py`, T1 tests (`test_graph_path_contract.py`, `test_scan_graphify_auto.py`), `test_graph_refresh_api.py`, `test_graph_currency.py`, `test_dispatch.py` | — |
| 6 | **T10** Provenance on every answer path | `story-ac301bfb` | T9 | `graph_generation.py`, `impact.py`, `pack.py`, `graph_cache.py`, `domaingraph.py`, `dispatch.py`, `tests/test_graph_traversal_cache.py`, `tests/test_pack*.py`, `tests/test_impact*.py`, `tests/test_domaingraph.py`, `tests/test_dispatch_sub3k_gate.py` | T11 |
| 6 | **T11** Reconciliation incl. node/edge attributes | `story-c0847ed9` | T9 | new `graph_reconcile.py` | T10 |
| 7 | **T12** CI workflow, no-silent-skip, concurrency fixtures | `story-c0847ed9` | T11 (and T9 lock) | `.github/workflows/`, tests | T13 |
| 7 | **T13** DocGraph published inside the same generation | `story-70b38216` | T10 **and** gh:#4937 scope decisions | `scan.py`, `docgraph.py`, `graph_generation.py`, `graph_schema.py` (`resolve_artifact_path`), `tests/test_docgraph.py`, tests | T12 |

**Phase gates (verify before dispatching the next rank):**
- After T2 → spec P1 acceptance: D1, D2 closed; every in-scope tracked file accounted for on this repo (T2 Step 4). Any gap is a finding to file, not a threshold to lower.
- After T7 → spec P2 acceptance: D3, D4, D5, D6 closed; inferred relations exposed separately.
- After T10 → spec P3 acceptance: every answer path (impact, both packs, traversal cache, domain graph) prints generation id, snapshot, coverage, status.
- After T12 → spec P4 acceptance; concurrency test proves the whole build is serialized.
- After T13 → the shared-generation (code + DocGraph) criterion of spec §6. **Do not claim it before this gate.**

**Critical path:** T1 → T2 → T7 → T8 → T9 → T10 → T13. T3/T4/T5 run alongside T1/T2; T11/T12 alongside T10/T13.

**Dispatch notes (from project memory):** one story per dispatch; put `pytest -q` (never `-v`) in task text; stack with `--base`, not worktree flags; dispatch worktrees are sparse (no `.github/`) so T12's workflow edit needs a full checkout; verify every job via `gh pr view`, not the status label; reviewer must differ from implementer in harness **and** model; Grok's balance is exhausted (402) so use Codex/Agy until topped up.

**Contracts fixed by the DECIDE review (every task must honour these):**
1. `current` means **100% of the declared in-scope inventory is accounted for** (a file is accounted for if it has a graph node, or is empty/whitespace-only), the graph validates, the snapshot matches HEAD, and the worktree was clean in scope. Ratified by Nikhil 2026-12-01.
2. `stale` and `partial` are independent flags; the label precedence is `unavailable` > `stale` > `partial` > `current`, but both flags and all reasons are always reported.
3. Inventory failure, zero in-scope files, a corrupt graph, a hash mismatch, or a broken pointer is `unavailable` — never `current`, never a silent legacy fallback.
4. Published generations are immutable and content-addressed; one lock covers extraction through publication.
5. Every graph-derived answer carries provenance; the plan's gates name the paths.

---

## File Structure

| File | Status | Responsibility |
|------|--------|----------------|
| `synlynk/_constants.py` | modify (T1) | `SUPPORTED_GRAPHIFY_VERSIONS` pin |
| `synlynk/scan.py` | modify (T1, T6, T9, T13) | extraction orchestration only; delegates validation/status/publication |
| `synlynk/graph_schema.py` | create (T3), modify (T9) | the **only** place that knows Graphify's JSON shape: normalize, validate, load, resolve + hash-verify the published graph |
| `synlynk/graph_coverage.py` | create (T6) | in-scope file inventory + coverage vs a graph (shared by status and manifest) |
| `synlynk/graph_status.py` | create (T6) | `GraphStatus` enum + `evaluate_graph()` |
| `synlynk/graph_generation.py` | create (T8), modify (T9, T10, T13) | manifest build, fingerprint, generation dir, whole-build lock, atomic pointer, provenance |
| `synlynk/graph_reconcile.py` | create (T11) | incremental vs clean-rebuild comparison |
| `synlynk/impact.py`, `pack.py`, `graph_cache.py`, `domaingraph.py` | modify (T4, T5, T10) | consume `graph_schema.load_repo_graph()` instead of raw JSON |
| `tests/graphify_fixture.py` | create (T2) | fixture repo builder + real-Graphify runner + skip marker |
| `tests/test_graph_*.py`, `tests/test_graphify_producer_contract.py`, `tests/test_graph_consumer_contract.py` | create | per task below |
| `.github/workflows/graph-fidelity.yml` | create (T12) | CI matrix on pinned Graphify |

No new CLI command is added (avoids `COMMAND_TAXONOMY`/README sync gates); `graph_reconcile` is invoked by tests and CI as a module.

**Verified facts the code below relies on** (checked 2026-12-01 against Graphify 0.9.67 on a toy repo):
- `graphify extract <repo> --code-only --out <repo>/.synlynk` writes `<repo>/.synlynk/graphify-out/graph.json` — exactly the path every consumer reads. The bug is passing `.synlynk/graphify-out` as `--out`, which nests one level deeper.
- Nodes carry `source_file` (repo-relative) and `source_location` (`"L4"`); edges are under `links` with a `relation` key; `calls` edges serialize `source=caller, target=callee`.
- Graph JSON has **no schema-version field** (`graph: {}`), so schema safety comes from structural validation plus the pinned Graphify version recorded in the manifest.
- Graphify's own `manifest.json` is a per-file hash map; Synlynk's current code stamps `built_at_commit` into it. Phase 3 writes a separate `generation.json` and stops overloading that file.

---

## Existing-test impact inventory

Swept 2026-12-01 with `grep -rln "_run_graphify_extract\|built_at_commit\|graphify-out\|ensure_docgraph\|locate_graph_artifact\|docgraph.json" tests/`. Every existing test this plan would break, and the task that must fix it. A task's regression step runs the whole group below, not only its own new tests.

| Existing test | Broken by | Required change | Owner |
|---|---|---|---|
| `tests/test_scan_graphify_auto.py`: every test calling `_run_graphify_extract` for real (`when_installed`, `auto_installs_if_missing`, `install_fails`, `subprocess_error`, `failed_extract_emits_graphify_sentinel`) | T1 (`--out`, artifact check); T9 (lock, version gate, fingerprint) | T1 Step 3b: `_fake_extract` side_effect and new argv. T9 Step 4: real git repo and `graphify_version` patched in **all** of them, because the failure tests assert sentinel text the version gate would otherwise change | T1, T9 |
| `tests/test_graph_refresh_api.py::test_run_graphify_extract_stamps_built_at_commit` | T1 (the mock creates `manifest.json` but never `graph.json`); T9 | T1 Step 3b: also create `graph.json` in setup. T9 Step 4: real git repo, patch `graphify_version`, delegate git calls to real `subprocess.run`, expect the real `HEAD` instead of the mocked `_get_head_commit` value. The mirror keeps both stamps (T9 `_mirror_legacy`) | T1, T9 |
| `tests/test_graph_currency.py::test_run_graphify_extract_stamps_both_manifest_and_graph` | T9 | same T9 changes as the row above (real repo, git delegated, expect real `HEAD`); both-file stamp assertion shape unchanged. The `_graph_needs_refresh` tests in the same file are untouched | T9 |
| `tests/test_graph_traversal_cache.py::test_pack_bad_graph_json_records_context_sentinel` | T5 (drops the sentinel call); T10 (provenance line instead of `""`) | T5 renames it `..._returns_empty` and removes the sentinel assertions; T10 relaxes to `pack == "" or "unavailable" in pack` | T5, T10 |
| `tests/test_scan_graphify_auto.py::test_ensure_graph_for_head_noop_when_stamp_matches` | T6 (`evaluate_graph` needs a real git repo, bare `tmp_path` is `unavailable`) | rebuild on `make_fixture_repo` with the real `HEAD` stamp; keep `assert_not_called()` | T6 |
| `tests/test_graph_traversal_cache.py` (the `lookup_traversal` tests) | T10 (`lookup_traversal` stricter) | none, by construction: the generation-bound rule applies only when a generation pointer exists, legacy caches keep the legacy rule (T10 Step 3). T10 Step 4 runs the file to prove it | T10 (verify) |
| `tests/test_pack*.py`, `tests/test_impact*.py` | T4, T5, T10 (provenance header, new key) | assertions comparing whole output or token budgets account for the header; T10 Step 4 runs them | T4, T5, T10 |
| `tests/test_dispatch.py::test_format_prompt_for_agent_extracts_graph_when_missing` (uses `no_stub_graphify_extract`, patches `subprocess.run` globally, asserts `assert_called_once()` and `args[0] == "graphify"`) | T9 (lock, `fingerprint` and coverage run `git` through the same patched `subprocess.run`; bare `tmp_path` is an `InventoryError`) | build the repo with `make_fixture_repo(tmp_path)`, patch `synlynk.scan.graphify_version` to `"0.9.67"`, give `mock_run` a `side_effect` that runs `git` commands for real and writes the artifact on the `extract` call, and assert on the extract call found in `mock_run.call_args_list` (the one whose `argv[:2] == ["graphify", "extract"]`) instead of `assert_called_once()` / `call_args` | T9 |
| `tests/test_pack.py::test_synthesize_context_pack_returns_empty_when_no_graph` and the dispatch sub-3k to full-pack fallback | T10 (header-only pack is truthy) | `pack_body()` helper and `dispatch.py` / `cmd_pack` fallback conditions (T10) | T10 |
| `tests/test_domaingraph.py::test_compile_domain_graph_reuses_graph_until_manifest_changes` | T10 (`graph` key on the returned dict) | provenance attached at return only, never persisted; test compares without the `graph` key | T10 |
| `tests/test_graph_consumer_contract.py` (new in T7) | T9, T10 | corruption test already tolerant of both layouts (T7) | T7 |
| `tests/test_docgraph.py::test_ensure_docgraph_creates_sidecar` | T13 | replaced (T13 Step 3 item 5) | T13 |
| `tests/test_discovery_graphify.py`, `test_heal_orphans.py`, `test_lifecycle_graph_sweep.py`, `test_viz_graphify.py` (and the other `graphify-out` readers: `test_heal_cycles`, `test_maintainer`, `test_mesh_*`, `test_multirepo_graph`, `test_worktree_sparse_ast`, `test_intent_capture`, `test_dispatch_model_routing`) | none | they hand-write fixtures straight into the legacy `graphify-out/` layout and read it back; T9's mirror keeps that layout and no task changes those readers (`test_maintainer.py` and `test_intent_capture.py` also read `.synlynk/docgraph.json` directly; T13 mirrors it, so they are unaffected). Checked 2026-12-01: none call `_run_graphify_extract`, `ensure_docgraph` or `locate_graph_artifact`) | none |
| `tests/test_dispatch.py`, `conftest.py` autouse | none | they patch `_run_graphify_extract` wholesale | none |
| `tests/test_watch_graph_drift.py::test_watch_detects_head_drift_and_triggers_extract` | T6 (`ensure_graph_for_head` now re-evaluates and returns `True` only for `current`/`partial`) | needs a real git repo (inventory is `git ls-files`) and a fake extractor that writes a graph covering the in-scope file; patching `_run_graphify_extract` alone is not enough | T6 |

**Regression group** (run with `-q`, never `-v`): `tests/test_scan_graphify_auto.py tests/test_graph_refresh_api.py tests/test_graph_currency.py tests/test_graph_traversal_cache.py tests/test_docgraph.py tests/test_dispatch.py tests/test_pack.py tests/test_domaingraph.py tests/test_dispatch_sub3k_gate.py`.

**Traced, no change needed (2026-12-01 targeted pass):** callers of `ensure_graph_for_head` (`maintainer.py`, `watch.py`, `daemon.py`, `scan.py`) all keep the bool contract and their tests patch it wholesale; `tests/test_lifecycle_graph_sweep.py` and `test_maintainer_graph_sweep.py` patch or hand-write legacy stamps; `test_impact*.py` / `test_pr_check_impact.py` assert on named keys, not whole dicts; `test_graph_traversal_cache.py::test_empty_graph_writes_no_paths` expects `built_at_commit == ""` and gets it from the legacy-mode fallback.

---

## Task 1: Contract repair — `--out` path, `Path` import, migration, version pin

**Story:** `story-d9e34938` · **Rank 0** · Closes D1, D2 (anchor).

**Files:**
- Modify: `synlynk/_constants.py` (append)
- Modify: `synlynk/scan.py` (imports at lines 1-17; `_read_git_head_commit_direct` at 244; `_run_graphify_extract` at 289)
- Create: `tests/test_graph_path_contract.py`
- Modify: `tests/test_scan_graphify_auto.py` (expected `--out`; mocked extract must create `graph.json`)
- Modify: `tests/test_graph_refresh_api.py` (`test_run_graphify_extract_stamps_built_at_commit` must create `graph.json`)

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_graph_path_contract.py
import os
import subprocess
from unittest.mock import MagicMock, patch

from synlynk import scan


def _git_repo(path):
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    (path / "a.py").write_text("def a():\n    return 1\n")
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
        cwd=path, check=True,
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_read_git_head_commit_direct_returns_real_sha(tmp_path):
    expected = _git_repo(tmp_path)
    assert scan._read_git_head_commit_direct(str(tmp_path)) == expected


def test_extract_passes_store_dir_not_graphify_out_as_out(tmp_path):
    out_dir = tmp_path / ".synlynk" / "graphify-out"
    out_dir.mkdir(parents=True)
    (out_dir / "graph.json").write_text('{"nodes": [], "links": []}')
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return MagicMock(returncode=0, stdout="", stderr="")

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("subprocess.run", side_effect=fake_run), \
         patch("synlynk.graph_cache.write_traversal_cache"):
        assert scan._run_graphify_extract(str(tmp_path)) is True

    cmd = captured["cmd"]
    assert cmd[cmd.index("--out") + 1] == str(tmp_path / ".synlynk")


def test_extract_removes_nested_graphify_out_from_old_layout(tmp_path):
    nested = tmp_path / ".synlynk" / "graphify-out" / "graphify-out"
    nested.mkdir(parents=True)
    (nested / "graph.json").write_text("{}")
    outer = tmp_path / ".synlynk" / "graphify-out"
    (outer / "graph.json").write_text('{"nodes": [], "links": []}')

    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")), \
         patch("synlynk.graph_cache.write_traversal_cache"):
        scan._run_graphify_extract(str(tmp_path))

    assert not nested.exists()


def test_extract_fails_loudly_when_artifact_missing(tmp_path):
    with patch("synlynk.scan.is_tool_available", return_value=True), \
         patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")), \
         patch("synlynk.scan._emit_graphify_extract_failed") as emitted:
        assert scan._run_graphify_extract(str(tmp_path)) is False
    assert "no graph" in emitted.call_args.args[1]


def test_locate_graph_artifact_requires_file(tmp_path):
    store = tmp_path / ".synlynk"
    (store / "graphify-out").mkdir(parents=True)
    import pytest
    with pytest.raises(FileNotFoundError):
        scan.locate_graph_artifact(str(store))
    (store / "graphify-out" / "graph.json").write_text("{}")
    assert scan.locate_graph_artifact(str(store)).endswith("graphify-out/graph.json")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_graph_path_contract.py -q`
Expected: 5 FAIL (`Path` NameError swallowed → `""`; `--out` equals the `graphify-out` dir; `locate_graph_artifact` undefined).

- [ ] **Step 3: Implement**

`synlynk/_constants.py` (append):
```python
# Graphify versions whose output schema the graph adapter has been verified against.
SUPPORTED_GRAPHIFY_VERSIONS = ("0.9.67",)
```

`synlynk/scan.py` imports (after `import os`/`import re` block, keep alphabetical):
```python
import shutil
from pathlib import Path
```

Add helper above `_run_graphify_extract`:
```python
GRAPHIFY_OUT_DIRNAME = "graphify-out"


def locate_graph_artifact(store_dir: str) -> str:
    """Return the graph.json Graphify wrote under ``store_dir`` (its ``--out`` dir).

    Graphify writes ``<out>/graphify-out/graph.json``. Never fall back to any
    other location: a silent fallback is how a stale outer file was read as current.
    """
    path = os.path.join(store_dir, GRAPHIFY_OUT_DIRNAME, "graph.json")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"graphify produced no graph at {path}")
    return path
```

In `_run_graphify_extract`, replace the block from `out_dir = ...` through the `subprocess.run(...)` call, and add the artifact check immediately after `if res.returncode == 0:`:
```python
    store_dir = os.path.join(repo_root, ".synlynk")
    out_dir = os.path.join(store_dir, GRAPHIFY_OUT_DIRNAME)
    os.makedirs(out_dir, exist_ok=True)
    # One-time migration: the old layout passed out_dir as --out, which made
    # Graphify write a second graphify-out/ inside the first. Drop that copy.
    nested = os.path.join(out_dir, GRAPHIFY_OUT_DIRNAME)
    if os.path.isdir(nested):
        shutil.rmtree(nested, ignore_errors=True)
    try:
        res = subprocess.run(
            ["graphify", "extract", repo_root, "--code-only", "--out", store_dir],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode == 0:
            try:
                locate_graph_artifact(store_dir)
            except FileNotFoundError as exc:
                _emit_graphify_extract_failed(repo_root, str(exc))
                return False
            manifest_file = os.path.join(out_dir, "manifest.json")
            graph_file = os.path.join(out_dir, "graph.json")
            # ... existing stamping block continues unchanged ...
```

`_read_git_head_commit_direct`: the function's final handler is a bare `except Exception: pass`. Replace it with:
```python
    except OSError:
        pass
    except Exception as exc:  # unexpected: surface it, still degrade to ""
        print(f"  ⚠ git HEAD read failed ({type(exc).__name__}: {exc})", file=sys.stderr)
    return ""
```

- [ ] **Step 3b: Update `tests/test_scan_graphify_auto.py`** — it asserts the old `--out <repo>/.synlynk/graphify-out`, and its mocked extractor never creates `graph.json`, which `locate_graph_artifact` now requires. In `test_run_graphify_extract_when_installed` and `test_run_graphify_extract_auto_installs_if_missing`, make the mock stand in for the real extractor:

```python
def _fake_extract(cmd, **kwargs):
    if "extract" in cmd:                                   # only the graphify call writes the artifact
        out = cmd[cmd.index("--out") + 1]
        os.makedirs(os.path.join(out, "graphify-out"), exist_ok=True)
        with open(os.path.join(out, "graphify-out", "graph.json"), "w") as fh:
            fh.write('{"nodes": [], "links": []}')
    return MagicMock(returncode=0, stdout="", stderr="")
```
Use `patch("subprocess.run", side_effect=_fake_extract)` and change the expected argv in `test_run_graphify_extract_when_installed` to `["graphify", "extract", str(tmp_path), "--code-only", "--out", os.path.join(str(tmp_path), ".synlynk")]` (assert on the extract call, not `assert_called_once_with`, if other `subprocess.run` calls occur). In `tests/test_graph_refresh_api.py::test_run_graphify_extract_stamps_built_at_commit`, add `(out_dir / "graph.json").write_text('{"nodes": [], "links": []}')` to the setup: the mock creates only `manifest.json`, and the new `locate_graph_artifact` check would fail the run.

- [ ] **Step 4: Run tests to verify they pass, plus neighbours**

Run: `python3 -m pytest tests/test_graph_path_contract.py tests/test_graph_currency.py tests/test_scan_graphify_auto.py tests/test_graph_refresh_api.py -q`
Expected: all PASS. (`test_run_graphify_extract_stamps_both_manifest_and_graph` pre-creates `graph.json` at the outer path, so the new existence check passes.)

- [ ] **Step 5: Commit**

```bash
git add synlynk/_constants.py synlynk/scan.py tests/test_graph_path_contract.py tests/test_scan_graphify_auto.py tests/test_graph_refresh_api.py
git commit -m "fix(graph): pass store dir as graphify --out, import Path, fail on missing artifact (gh:#5612)"
```

---

## Task 2: Real-extractor producer contract tests

**Story:** `story-d9e34938` · **Rank 1** (needs T1) · Closes D6 at the producer boundary.

**Files:**
- Create: `tests/graphify_fixture.py`
- Create: `tests/test_graphify_producer_contract.py`

- [ ] **Step 1: Write the shared fixture helper**

```python
# tests/graphify_fixture.py
"""Build a tiny git repo and run the REAL graphify on it. Used by contract tests."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from synlynk._constants import SUPPORTED_GRAPHIFY_VERSIONS


def graphify_version() -> str:
    exe = shutil.which("graphify")
    if not exe:
        return ""
    out = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout
    return out.strip().split()[-1] if out.strip() else ""


_VERSION = graphify_version()
if os.environ.get("SYNLYNK_REQUIRE_REAL_GRAPHIFY") == "1" and _VERSION not in SUPPORTED_GRAPHIFY_VERSIONS:
    # CI sets this so a missing/unsupported extractor is a red build, never a silent skip.
    raise RuntimeError(f"SYNLYNK_REQUIRE_REAL_GRAPHIFY=1 but graphify is {_VERSION or 'missing'}")
requires_real_graphify = pytest.mark.skipif(
    _VERSION not in SUPPORTED_GRAPHIFY_VERSIONS,
    reason=f"real graphify {SUPPORTED_GRAPHIFY_VERSIONS} required (found {_VERSION or 'none'})",
)

FILES = {
    "pkg/__init__.py": "",
    "pkg/m.py": "def b():\n    return 1\n\n\ndef a():\n    return b()\n",
    "pkg/n.py": "from pkg.m import a\n\n\ndef c():\n    return a()\n",
    "tests/test_m.py": "from pkg.m import a\n\n\ndef test_a():\n    assert a() == 1\n",
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.strip()


def make_fixture_repo(root: Path, files: dict = None) -> Path:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    for rel, text in (files or FILES).items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    return repo


def run_real_extract(repo: Path) -> dict:
    """Run synlynk's own extraction path (not a hand-built command) and load the graph."""
    from synlynk.scan import _run_graphify_extract

    assert _run_graphify_extract(str(repo)) is True
    graph_path = repo / ".synlynk" / "graphify-out" / "graph.json"
    return json.loads(graph_path.read_text())
```

- [ ] **Step 2: Write the failing contract tests**

```python
# tests/test_graphify_producer_contract.py
import json

import pytest

from tests.graphify_fixture import (
    make_fixture_repo, requires_real_graphify, run_real_extract,
)

pytestmark = [requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]  # tests/conftest.py autouse stub would otherwise replace the real extractor


def test_artifact_is_at_the_path_consumers_read(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    assert (repo / ".synlynk" / "graphify-out" / "graph.json").is_file()
    assert not (repo / ".synlynk" / "graphify-out" / "graphify-out").exists()


def test_node_and_edge_schema(tmp_path):
    repo = make_fixture_repo(tmp_path)
    graph = run_real_extract(repo)
    assert isinstance(graph["nodes"], list) and isinstance(graph["links"], list)
    sample = next(n for n in graph["nodes"] if n.get("source_file") == "pkg/m.py")
    assert sample["source_location"].startswith("L")
    assert {e["relation"] for e in graph["links"]} >= {"calls", "contains", "imports_from"}


def test_calls_edges_run_caller_to_callee(tmp_path):
    repo = make_fixture_repo(tmp_path)
    graph = run_real_extract(repo)
    ids = {n["id"]: n for n in graph["nodes"]}
    calls = [(ids[e["source"]]["label"], ids[e["target"]]["label"])
             for e in graph["links"] if e["relation"] == "calls"]
    assert ("a()", "b()") in calls
    assert ("b()", "a()") not in calls


def test_every_tracked_source_file_has_a_node(tmp_path):
    repo = make_fixture_repo(tmp_path)
    graph = run_real_extract(repo)
    covered = {n.get("source_file") for n in graph["nodes"]}
    assert {"pkg/m.py", "pkg/n.py", "tests/test_m.py"} <= covered


def test_synlynk_store_is_not_scanned_into_the_graph(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    graph = run_real_extract(repo)  # second run: .synlynk now exists inside the repo
    assert not [n for n in graph["nodes"] if str(n.get("source_file", "")).startswith(".synlynk")]


def test_stale_outer_node_does_not_survive_reextract(tmp_path):
    repo = make_fixture_repo(tmp_path)
    out = repo / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps({
        "nodes": [{"id": "STALE", "label": "stale()", "source_file": "gone.py"}],
        "links": [],
    }))
    graph = run_real_extract(repo)
    assert "STALE" not in {n["id"] for n in graph["nodes"]}


def test_deleted_file_disappears_after_reextract(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    (repo / "pkg" / "n.py").unlink()
    from tests.graphify_fixture import git
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "rm n")
    graph = run_real_extract(repo)
    assert "pkg/n.py" not in {n.get("source_file") for n in graph["nodes"]}
```

- [ ] **Step 3: Run tests**

Run: `python3 -m pytest tests/test_graphify_producer_contract.py -q`
Expected: PASS on a machine with graphify 0.9.67 (these run against the Task 1 fix). If `test_synlynk_store_is_not_scanned_into_the_graph` or `test_deleted_file_disappears_after_reextract` FAILS, **that is a real finding** (Graphify incremental cache keeping stale/own-store nodes): stop, record it on gh:#5612, and add the mitigation to Task 6 (clean-rebuild flag) rather than weakening the test. Without graphify the module is skipped with an explicit reason.

- [ ] **Step 4: Phase 1 acceptance check on this repo (record output in the PR)**

Run:
```bash
python3 - <<'EOF'
import json, subprocess
from synlynk.scan import _run_graphify_extract
assert _run_graphify_extract(".")
g = json.load(open(".synlynk/graphify-out/graph.json"))
tracked = subprocess.run(["git","ls-files","synlynk/*.py"],capture_output=True,text=True).stdout.split()
covered = {n.get("source_file") for n in g["nodes"]}
print(len([t for t in tracked if t in covered]), "/", len(tracked))
EOF
```
Expected: `345 / 345` (D1 evidence was 140/345 before the fix). Empty files such as `__init__.py` may have no node; T6 accounts for those explicitly, so also list any non-empty uncovered file — each is a genuine finding to file on gh:#5612, not a reason to lower the bar.

- [ ] **Step 5: Commit**

```bash
git add tests/graphify_fixture.py tests/test_graphify_producer_contract.py
git commit -m "test(graph): real-graphify producer contract tests with negative controls (gh:#5612)"
```

---

## Task 3: `graph_schema` adapter and validation

**Story:** `story-cf5d456f` · **Rank 0** · Foundation for D3/D4/D5. (Prototype of the core below was run against real Graphify output: 5 nodes / 7 edges, 2 `calls`, `file`/`line` populated, 3 bad shapes rejected.)

**Files:**
- Create: `synlynk/graph_schema.py`
- Create: `tests/test_graph_schema.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_graph_schema.py
import json

import pytest

from synlynk.graph_schema import (
    CALL_RELATIONS, GraphSchemaError, edges_with_relation, load_graph,
    load_repo_graph, normalize_graph,
)

REAL = {
    "nodes": [
        {"id": "pkg_m_a", "label": "a()", "source_file": "pkg/m.py", "source_location": "L4"},
        {"id": "pkg_m_b", "label": "b()", "source_file": "pkg/m.py", "source_location": "L1"},
    ],
    "links": [
        {"source": "pkg_m_a", "target": "pkg_m_b", "relation": "calls"},
        {"source": "pkg_m_a", "target": "pkg_m_b", "relation": "contains"},
    ],
    "built_at_commit": "abc",
}


def test_normalizes_source_file_and_location():
    g = normalize_graph(REAL)
    assert g.nodes[0]["file"] == "pkg/m.py"
    assert g.nodes[0]["line"] == 4
    assert g.built_at_commit == "abc"


def test_legacy_file_line_nodes_pass_through():
    g = normalize_graph({"nodes": [{"id": "x", "file": "a.py", "line": 7}], "edges": []})
    assert g.nodes[0]["file"] == "a.py" and g.nodes[0]["line"] == 7


def test_legacy_kind_becomes_relation():
    g = normalize_graph({"nodes": [{"id": "x"}, {"id": "y"}],
                         "edges": [{"source": "x", "target": "y", "kind": "calls"}]})
    assert g.edges[0]["relation"] == "calls"


def test_calls_filter_excludes_structural_edges():
    g = normalize_graph(REAL)
    assert [e["relation"] for e in edges_with_relation(g, CALL_RELATIONS)] == ["calls"]


def test_dangling_edge_is_reported_not_raised():
    g = normalize_graph({"nodes": [{"id": "a"}], "links": [{"source": "a", "target": "zz", "relation": "calls"}]})
    assert any("missing nodes" in p for p in g.problems)


@pytest.mark.parametrize("bad", [[], {}, {"nodes": 1, "links": []}, {"nodes": [], "links": "x"}])
def test_bad_shapes_raise(bad):
    with pytest.raises(GraphSchemaError):
        normalize_graph(bad)


def test_load_graph_rejects_corrupt_and_missing(tmp_path):
    p = tmp_path / "graph.json"
    p.write_text("{not json")
    with pytest.raises(GraphSchemaError):
        load_graph(p)
    with pytest.raises(GraphSchemaError):
        load_graph(tmp_path / "absent.json")


def test_load_repo_graph_returns_none_when_unusable(tmp_path):
    assert load_repo_graph(str(tmp_path)) is None
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(REAL))
    assert load_repo_graph(str(tmp_path)).nodes[0]["file"] == "pkg/m.py"
    (out / "graph.json").write_text("{corrupt")
    assert load_repo_graph(str(tmp_path)) is None
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_schema.py -q`
Expected: collection error — `ModuleNotFoundError: synlynk.graph_schema`.

- [ ] **Step 3: Implement**

```python
# synlynk/graph_schema.py
"""The only module that knows Graphify's JSON shape.

Consumers call ``load_repo_graph`` and get normalized nodes (``file``, ``line``)
and edges (``relation``). Graphify graphs carry no schema version, so safety is
structural validation here plus the pinned extractor version recorded in the
generation manifest (see ``synlynk._constants.SUPPORTED_GRAPHIFY_VERSIONS``).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ADAPTER_VERSION = 1
CALL_RELATIONS = frozenset({"calls"})
INFERRED_RELATIONS = frozenset({"indirect_call", "references"})
KNOWN_RELATIONS = frozenset(
    {"calls", "contains", "imports", "imports_from", "rationale_for", "references", "indirect_call"}
)


class GraphSchemaError(ValueError):
    """The file is not a usable Graphify graph."""


@dataclass
class Graph:
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    built_at_commit: str = ""
    problems: list[str] = field(default_factory=list)


def _line_number(location: Any) -> int | None:
    text = str(location or "").lstrip("Ll")
    return int(text) if text.isdigit() else None


def normalize_graph(data: Any) -> Graph:
    if not isinstance(data, dict):
        raise GraphSchemaError("graph document is not an object")
    raw_nodes = data.get("nodes")
    raw_edges = data["edges"] if "edges" in data else data.get("links")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise GraphSchemaError("graph needs list-valued 'nodes' and 'links'/'edges'")
    nodes: list[dict[str, Any]] = []
    for raw in raw_nodes:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        node = dict(raw)
        if not node.get("file") and node.get("source_file"):
            node["file"] = str(node["source_file"])
        if node.get("line") is None:
            node["line"] = _line_number(node.get("source_location"))
        nodes.append(node)
    edges: list[dict[str, Any]] = []
    for raw in raw_edges:
        if not isinstance(raw, dict):
            continue
        edge = dict(raw)
        if not edge.get("relation") and edge.get("kind"):
            edge["relation"] = edge["kind"]  # legacy fixtures/graphs
        edges.append(edge)
    ids = {str(n["id"]) for n in nodes}
    dangling = sum(
        1 for e in edges if str(e.get("source")) not in ids or str(e.get("target")) not in ids
    )
    problems = [f"{dangling} edge(s) reference missing nodes"] if dangling else []
    return Graph(nodes, edges, str(data.get("built_at_commit") or ""), problems)


def load_graph(path: str | Path) -> Graph:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8", errors="ignore"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GraphSchemaError(f"cannot read graph: {exc}") from exc
    return normalize_graph(data)


def repo_graph_path(repo_root: str) -> str:
    """Where consumers read the graph. Task 9 repoints this at the published generation."""
    return os.path.join(repo_root, ".synlynk", "graphify-out", "graph.json")


def load_repo_graph(repo_root: str) -> Graph | None:
    """Consumer entry point: the repo's graph, or None when missing/corrupt."""
    try:
        return load_graph(repo_graph_path(repo_root))
    except GraphSchemaError:
        return None


def edges_with_relation(graph: Graph, relations: frozenset[str]) -> list[dict[str, Any]]:
    return [e for e in graph.edges if e.get("relation") in relations]
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_graph_schema.py -q`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/graph_schema.py tests/test_graph_schema.py
git commit -m "feat(graph): versioned graph_schema adapter with validation (gh:#5612)"
```

---

## Task 4: Migrate `impact.py` — calls-only traversal

**Story:** `story-cf5d456f` · **Rank 1** (needs T3) · Closes D3 (impact), D4.

**Files:**
- Modify: `synlynk/impact.py` (three identical load blocks in `calculate_impact` ~L43, `slice_1hop_impact` ~L172, `export_topological_features` ~L287)
- Modify: `tests/test_impact.py`, `tests/test_impact_slice.py` (fixtures lacking a relation)
- Create: `tests/test_impact_relations.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_impact_relations.py
import json

from synlynk.impact import calculate_impact


def _write(tmp_path, graph):
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(graph))


def test_real_schema_file_query_finds_nodes(tmp_path):
    _write(tmp_path, {
        "nodes": [
            {"id": "m_b", "label": "b()", "source_file": "pkg/m.py", "source_location": "L1"},
            {"id": "m_a", "label": "a()", "source_file": "pkg/m.py", "source_location": "L4"},
            {"id": "n_c", "label": "c()", "source_file": "pkg/n.py", "source_location": "L4"},
        ],
        "links": [
            {"source": "m_a", "target": "m_b", "relation": "calls"},
            {"source": "n_c", "target": "m_a", "relation": "calls"},
        ],
    })
    report = calculate_impact(str(tmp_path), "pkg/m.py")
    assert {n["label"] for n in report["upstream_callers"]} == {"c()"}


def test_inferred_relations_are_reported_separately_and_labeled(tmp_path):
    _write(tmp_path, {
        "nodes": [
            {"id": "t", "label": "target()", "source_file": "pkg/m.py"},
            {"id": "d", "label": "dyn()", "source_file": "pkg/n.py"},
        ],
        "links": [{"source": "d", "target": "t", "relation": "indirect_call"}],
    })
    report = calculate_impact(str(tmp_path), "target()")
    assert report["upstream_callers"] == []
    assert [(n["label"], n["relation"]) for n in report["inferred_callers"]] == [("dyn()", "indirect_call")]
    assert all(n["inferred"] is True for n in report["inferred_callers"])


def test_structural_edges_are_not_callers(tmp_path):
    _write(tmp_path, {
        "nodes": [
            {"id": "mod", "label": "m.py", "source_file": "pkg/m.py"},
            {"id": "fn", "label": "fn()", "source_file": "pkg/m.py"},
        ],
        "links": [{"source": "mod", "target": "fn", "relation": "contains"}],
    })
    report = calculate_impact(str(tmp_path), "fn()")
    assert report["upstream_callers"] == []
```

Check the report key names first: `grep -n "upstream\|inbound\|callers" synlynk/impact.py | head` and use the actual keys from `empty_report` (lines 26-40) in the assertions above.

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_impact_relations.py -q`
Expected: FAIL — first test finds nothing (nodes have no `file`); second reports `mod` as a caller.

- [ ] **Step 3: Implement** — in all three functions replace the load block

> **Also (`calculate_impact`'s `empty_report` literal only, `impact.py` ~L35-41):** add `"inferred_callers": []` so `calculate_impact` returns the same keys whether or not a target matched, and add a test asserting `set(empty.keys()) == set(matched.keys())` for `calculate_impact`. `slice_1hop_impact` keeps its own key set and its `empty_report` (~L164) is unchanged.

Old (identical in each function, return value differs: `empty_report` / `default_features`):
```python
    graph_path = Path(repo_root) / ".synlynk" / "graphify-out" / "graph.json"
    if not graph_path.is_file():
        return empty_report

    try:
        data = json.loads(graph_path.read_text(errors="ignore"))
    except Exception:
        return empty_report

    nodes = [n for n in (data.get("nodes") or []) if isinstance(n, dict)]
    edges = [e for e in (data.get("edges") or data.get("links") or []) if isinstance(e, dict)]
```
New:
```python
    graph = load_repo_graph(repo_root)
    if graph is None:
        return empty_report
    nodes = graph.nodes
    edges = edges_with_relation(graph, CALL_RELATIONS)
```
(use `default_features` as the return value in `export_topological_features`). Add at the top of the file:
```python
from synlynk.graph_schema import CALL_RELATIONS, edges_with_relation, load_repo_graph
```
In `calculate_impact` also build the separate, labeled inferred list (semantics of `indirect_call`/`references` are unverified, so they are never merged into `upstream_callers`; the spec's own wording is "reported separately and labeled inferred"):
```python
    inferred = edges_with_relation(graph, INFERRED_RELATIONS)
    # 1-hop sources of inferred edges that point at any matched target node
    inferred_callers = [
        {"label": by_id[str(e["source"])].get("label"), "file": by_id[str(e["source"])].get("file"),
         "relation": e["relation"], "inferred": True}
        for e in inferred
        if str(e.get("target")) in matched_ids and str(e.get("source")) in by_id
    ]
```
(`by_id` = `{str(n["id"]): n for n in nodes}` and `matched_ids` = the ids the function already resolved for the query; reuse the existing local names if they differ.) Add `"inferred_callers": inferred_callers` to the returned report and import `INFERRED_RELATIONS` from `graph_schema`. Remove now-unused `json`/`Path` imports only if nothing else in the file uses them (`grep -n "json\.\|Path(" synlynk/impact.py`).

- [ ] **Step 4: Run, then repair legacy fixtures**

Run: `python3 -m pytest tests/test_impact_relations.py tests/test_impact.py tests/test_impact_slice.py -q`
Expected: new tests PASS. Any legacy test whose edges have neither `kind` nor `relation` now finds no callers — fix the **fixture** by adding `"relation": "calls"` to those edges (the old behavior treated every edge as a call, which is D4). Do not weaken the filter. Re-run until green.

- [ ] **Step 5: Commit**

```bash
git add synlynk/impact.py tests/test_impact_relations.py tests/test_impact.py tests/test_impact_slice.py
git commit -m "fix(impact): read normalized graph, traverse calls edges only (gh:#5612)"
```

---

## Task 5: Migrate `pack.py`, `graph_cache.py`, `domaingraph.py`

**Story:** `story-cf5d456f` · **Rank 1** (needs T3, parallel with T4) · Closes D3 for the remaining consumers.

**Scope guard:** these consumers get the **same data through the adapter**; no ranking or output-format change. Edges stay unfiltered (`graph.edges`) here because pack scoring and the traversal cache are *adjacency* consumers, not call-semantics consumers — an explicit, tested decision (DECIDE review), with a one-line comment `# adjacency, not call semantics` at each edge loop. Cache freshness is fixed in T10, not here.

**Files:**
- Modify: `synlynk/pack.py` (`synthesize_context_pack` ~L278, `synthesize_sub3k_context_pack` ~L464)
- Modify: `synlynk/graph_cache.py` (`write_traversal_cache` L26)
- Modify: `synlynk/domaingraph.py` (~L164-173)
- Modify: `tests/test_graph_traversal_cache.py` (`test_pack_bad_graph_json_records_context_sentinel`)
- Create: `tests/test_graph_consumers_real_schema.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_graph_consumers_real_schema.py
import json

from synlynk.graph_cache import write_traversal_cache
from synlynk.pack import synthesize_context_pack

REAL = {
    "nodes": [
        {"id": "m_a", "label": "a()", "source_file": "pkg/m.py", "source_location": "L4"},
        {"id": "m_b", "label": "b()", "source_file": "pkg/m.py", "source_location": "L1"},
    ],
    "links": [{"source": "m_a", "target": "m_b", "relation": "calls"}],
    "built_at_commit": "abc",
}


def _repo(tmp_path):
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(REAL))
    (out / "manifest.json").write_text(json.dumps({"built_at_commit": "abc", "lifecycle": "brownfield"}))
    return str(tmp_path)


def test_pack_shows_file_for_real_schema_nodes(tmp_path):
    pack = synthesize_context_pack(_repo(tmp_path), "change m_a")   # shipped in #5629; "change a()" reduces to {'change'} and matches nothing
    assert "pkg/m.py" in pack


def test_cache_paths_are_adjacency_not_call_semantics():
    # Pack/cache deliberately rank by ANY structural relation (documented decision, not an
    # oversight): swapping the relation label must not change the paths.
    from synlynk.graph_cache import _build_paths
    nodes = [{"id": c, "label": c, "file": f"{c}.py"} for c in "abc"]
    contains = [{"source": "a", "target": "b", "relation": "contains"}, {"source": "b", "target": "c", "relation": "contains"}]
    calls = [dict(e, relation="calls") for e in contains]
    assert _build_paths(nodes, contains) == _build_paths(nodes, calls)


def test_traversal_cache_builds_from_real_schema(tmp_path):
    cache = write_traversal_cache(_repo(tmp_path))
    assert cache["built_at_commit"] == "abc"
    assert cache["lifecycle"] == "brownfield"
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_consumers_real_schema.py -q`
Expected: `test_pack_shows_file_for_real_schema_nodes` FAILS (`file` absent so no `[pkg/m.py]` suffix). The cache test may already pass; keep it as a regression guard.

- [ ] **Step 3: Implement**

`pack.py`, both functions — replace the load block:
```python
    graph = load_repo_graph(repo_root)
    if graph is None:
        return ""
    nodes = graph.nodes
    edges = graph.edges
```
(the existing `_warn_context_build_failure("graph pack", ...)` call for unreadable graphs is dropped; a corrupt graph now yields `""` the same as a missing one, and Task 6's status makes the reason visible). **Update `tests/test_graph_traversal_cache.py::test_pack_bad_graph_json_records_context_sentinel`** in this task: keep the `assert pack == ""`, delete the `sentinel.md` / `CONTEXT_BUILD_DEGRADED` assertions and rename it `test_pack_bad_graph_json_returns_empty`. Task 10 relaxes the first assertion again. Add `from synlynk.graph_schema import load_repo_graph` at the top.

`graph_cache.py` `write_traversal_cache`:
```python
    from synlynk.graph_schema import load_repo_graph

    graph = load_repo_graph(repo_root)
    manifest = _read_json(os.path.join(repo_root, ".synlynk", "graphify-out", "manifest.json"))
    nodes = graph.nodes if graph else []
    edges = graph.edges if graph else []
```
(keep the rest of the function; it already guards `if nodes`).

`domaingraph.py` ~L164: replace the `ast_path`/`json.loads` block with:
```python
    from synlynk.graph_schema import load_repo_graph

    ast_graph = load_repo_graph(str(root))
    for node in ast_graph.nodes if ast_graph else []:
        if not node.get("file"):
            continue
        relative = _normalise(str(node["file"]))
        metadata = result.get(relative)
        if metadata and node.get("id"):
            result[str(node["id"])] = dict(metadata, file=relative)
    return result
```

- [ ] **Step 4: Run, plus every neighbouring suite**

Run: `python3 -m pytest tests/test_graph_consumers_real_schema.py tests/test_graph_traversal_cache.py tests/test_domaingraph.py tests/test_impact_slice.py -q && python3 -m pytest -q -k "pack"`
Expected: PASS. Fixtures that used legacy `file`/`line`/`edges` keep working (adapter passes them through).

- [ ] **Step 5: Commit**

```bash
git add synlynk/pack.py synlynk/graph_cache.py synlynk/domaingraph.py tests/test_graph_consumers_real_schema.py tests/test_graph_traversal_cache.py
git commit -m "fix(graph): route pack, traversal cache, domaingraph through graph_schema (gh:#5612)"
```

---

## Task 6: 100% coverage, independent stale/partial flags, status API

**Story:** `story-f211e819` · **Rank 2** (needs T1, T3) · Closes D5.

Status model (spec §6, amended): `current` | `stale` | `partial` | `unavailable`. **Ratified by Nikhil 2026-12-01: `current` requires 100% of the declared in-scope inventory to be accounted for** — a file is accounted for when it has a graph node **or** is empty/whitespace-only (Graphify emits no node for those). Anything else missing makes the graph `partial` and is listed. File coverage does not prove symbol or edge completeness; that is what T7/T11 test.

`stale` and `partial` are **independent flags** (a graph can be both). The label precedence is `unavailable` > `stale` > `partial` > `current`, but both flags and every reason are always reported.

**Files:**
- Create: `synlynk/graph_coverage.py`, `synlynk/graph_status.py`
- Modify: `synlynk/scan.py` (`ensure_graph_for_head` at 165)
- Modify: `tests/test_scan_graphify_auto.py` (`test_ensure_graph_for_head_noop_when_stamp_matches`)
- Create: `tests/test_graph_status.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_graph_status.py
import json
import subprocess

from synlynk.graph_status import GraphStatus, evaluate_graph


def _repo(tmp_path, files=("a.py", "b.py")):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for f in files:
        (tmp_path / f).write_text("def f():\n    return 1\n")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
                   cwd=tmp_path, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path,
                          capture_output=True, text=True, check=True).stdout.strip()


def _graph(tmp_path, stamp, covered=("a.py", "b.py"), raw=None):
    out = tmp_path / ".synlynk" / "graphify-out"
    out.mkdir(parents=True, exist_ok=True)
    doc = raw if raw is not None else {
        "nodes": [{"id": f"n{i}", "source_file": f} for i, f in enumerate(covered)],
        "links": [], "built_at_commit": stamp,
    }
    (out / "graph.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))


def test_current_when_valid_matching_and_fully_covered(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, head)
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.CURRENT and not r.stale and not r.partial


def test_stale_when_stamp_differs(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, "old")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE and r.stale and not r.partial


def test_stale_and_partial_are_both_reported(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, "old", covered=["a.py"])
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.STALE and r.stale and r.partial
    assert any("missing from graph" in x for x in r.reasons) and any("built at" in x for x in r.reasons)


def test_matching_stamp_is_not_enough_if_files_are_missing(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, head, covered=["a.py"])
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.PARTIAL and r.coverage.missing == ["b.py"]


def test_one_missing_file_in_ten_is_partial_not_current(tmp_path):
    names = [f"m{i}.py" for i in range(10)]
    head = _repo(tmp_path, files=names); _graph(tmp_path, head, covered=names[:9])
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.PARTIAL   # 90% is not current


def test_empty_source_file_is_accounted_for(tmp_path):
    head = _repo(tmp_path)
    (tmp_path / "pkg").mkdir(); (tmp_path / "pkg" / "__init__.py").write_text("")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "e"], cwd=tmp_path, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()
    _graph(tmp_path, head)                                   # no node for the empty __init__.py
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.CURRENT


def test_unavailable_when_graph_missing(tmp_path):
    head = _repo(tmp_path)
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.UNAVAILABLE


def test_corrupt_graph_is_unavailable_even_with_matching_stamp(tmp_path):
    head = _repo(tmp_path); _graph(tmp_path, head, raw="{corrupt")
    r = evaluate_graph(str(tmp_path), head)
    assert r.status is GraphStatus.UNAVAILABLE and "cannot read graph" in r.reasons[0]


def test_inventory_failure_is_unavailable_not_current(tmp_path):
    # not a git repo -> git ls-files fails; must never read as "0 files, 100% covered"
    _graph(tmp_path, "x", raw={"nodes": [], "links": [], "built_at_commit": "x"})
    r = evaluate_graph(str(tmp_path), "x")
    assert r.status is GraphStatus.UNAVAILABLE and "inventory" in r.reasons[0]


def test_zero_in_scope_files_is_unavailable(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"], cwd=tmp_path, check=True)
    _graph(tmp_path, "x", raw={"nodes": [], "links": [], "built_at_commit": "x"})
    assert evaluate_graph(str(tmp_path), "x").status is GraphStatus.UNAVAILABLE


def test_dangling_edges_make_graph_partial(tmp_path):
    head = _repo(tmp_path)
    _graph(tmp_path, head, raw={"nodes": [{"id": "n", "source_file": "a.py"}, {"id": "m", "source_file": "b.py"}],
                                "links": [{"source": "n", "target": "ghost", "relation": "calls"}],
                                "built_at_commit": head})
    assert evaluate_graph(str(tmp_path), head).status is GraphStatus.PARTIAL


def test_skip_env_never_asserts_current_and_reports_truth(tmp_path, monkeypatch):
    head = _repo(tmp_path)
    monkeypatch.setenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", "1")
    from synlynk.scan import ensure_graph_for_head, ensure_graph_status_for_head
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.UNAVAILABLE   # no graph: truth
    assert ensure_graph_for_head(str(tmp_path)) is True                                    # legacy opt-out bool only
    _graph(tmp_path, head)
    assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.CURRENT       # skip only suppresses rebuild


def test_missing_extractor_leaves_status_truthful(tmp_path, monkeypatch):
    head = _repo(tmp_path); _graph(tmp_path, "old")
    monkeypatch.delenv("SYNLYNK_SKIP_GRAPHIFY_EXTRACT", raising=False)
    from unittest.mock import patch
    from synlynk.scan import ensure_graph_status_for_head
    with patch("synlynk.scan.is_tool_available", return_value=False):
        assert ensure_graph_status_for_head(str(tmp_path)).status is GraphStatus.STALE
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_status.py -q`
Expected: collection error (`synlynk.graph_status` missing).

- [ ] **Step 3: Implement**

```python
# synlynk/graph_coverage.py
"""In-scope source inventory and coverage of a graph against it."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".rb", ".c", ".h", ".cpp")
EXCLUDE_PREFIXES = (".synlynk/", "node_modules/", "vendor/", "docs/archive/", "website/", "scratch/")
EXCLUDE_RULES = {"suffix_allowlist": SOURCE_SUFFIXES, "path_prefixes": EXCLUDE_PREFIXES}


class InventoryError(RuntimeError):
    """The in-scope file inventory could not be established (e.g. git failed)."""


@dataclass
class Coverage:
    total: int
    covered: int
    missing: list[str] = field(default_factory=list)
    empty_accounted: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.missing


def _in_scope(path: str) -> bool:
    return path.endswith(SOURCE_SUFFIXES) and not path.startswith(EXCLUDE_PREFIXES)


def _git(repo_root: str, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=repo_root, capture_output=True, text=True)
    if res.returncode != 0:
        raise InventoryError(res.stderr.strip() or f"git {' '.join(args)} failed")
    return res.stdout


def tracked_in_scope_files(repo_root: str) -> list[str]:
    return sorted(p for p in _git(repo_root, "ls-files").splitlines() if _in_scope(p))


def dirty_in_scope_paths(repo_root: str) -> list[str]:
    """Modified, deleted or untracked in-scope files — Graphify reads the working tree."""
    paths = []
    for line in _git(repo_root, "status", "--porcelain", "--untracked-files=all").splitlines():
        path = line[3:].split(" -> ")[-1].strip('"')
        if _in_scope(path):
            paths.append(path)
    return sorted(set(paths))


def _is_blank(repo_root: str, rel: str) -> bool:
    try:
        return not (Path(repo_root) / rel).read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return False


def compute_coverage(repo_root: str, nodes: list[dict]) -> Coverage:
    in_scope = tracked_in_scope_files(repo_root)
    seen = {str(n.get("file")) for n in nodes if n.get("file")}
    absent = [p for p in in_scope if p not in seen]
    empty = [p for p in absent if _is_blank(repo_root, p)]
    missing = [p for p in absent if p not in set(empty)]
    return Coverage(len(in_scope), len(in_scope) - len(missing), missing, empty)
```

```python
# synlynk/graph_status.py
"""current / stale / partial / unavailable — the only vocabulary consumers may use."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from synlynk.graph_coverage import Coverage, InventoryError, compute_coverage
from synlynk.graph_schema import GraphSchemaError, load_graph, resolve_graph_path


class GraphStatus(str, Enum):
    CURRENT = "current"
    STALE = "stale"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


@dataclass
class GraphEvaluation:
    status: GraphStatus
    reasons: list[str] = field(default_factory=list)
    coverage: Coverage | None = None
    built_at_commit: str = ""
    stale: bool = False
    partial: bool = False


def _unavailable(reason: str) -> GraphEvaluation:
    return GraphEvaluation(GraphStatus.UNAVAILABLE, [reason])


def _generation_manifest(graph_path: str) -> dict:
    manifest = Path(graph_path).with_name("generation.json")
    try:
        return json.loads(manifest.read_text()) if manifest.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def evaluate_graph(repo_root: str, head: str) -> GraphEvaluation:
    try:
        path = resolve_graph_path(repo_root)
        if not os.path.isfile(path):
            return _unavailable("graph file missing")
        graph = load_graph(path)
    except GraphSchemaError as exc:
        return _unavailable(str(exc))
    try:
        coverage = compute_coverage(repo_root, graph.nodes)
    except InventoryError as exc:
        return _unavailable(f"inventory failed: {exc}")
    if coverage.total == 0:
        return _unavailable("no in-scope source files")
    manifest = _generation_manifest(path)
    reasons = list(graph.problems)
    partial = bool(graph.problems) or bool(coverage.missing) or bool(manifest.get("extraction_errors"))
    if coverage.missing:
        reasons.append(f"{len(coverage.missing)} of {coverage.total} in-scope files missing from graph")
    reasons += [f"extraction error: {e}" for e in manifest.get("extraction_errors", [])]
    stamp = str(manifest.get("commit") or graph.built_at_commit)
    stale = (not head) or stamp != head or manifest.get("worktree_clean") is False
    if stale:
        why = "built from a dirty worktree" if manifest.get("worktree_clean") is False else \
            f"built at {stamp or 'unknown'}, head {head or 'unknown'}"
        reasons.append(why)
    status = GraphStatus.STALE if stale else GraphStatus.PARTIAL if partial else GraphStatus.CURRENT
    return GraphEvaluation(status, reasons, coverage, stamp, stale, partial)
```

`synlynk/graph_schema.py` (T3 file) gains `resolve_graph_path` now so status has one entry point; T9 later makes it generation-aware and hash-verifying. Replace T3's `repo_graph_path` with:
```python
def resolve_graph_path(repo_root: str) -> str:
    """Where consumers read the graph. T9 extends this to the verified published generation."""
    return os.path.join(repo_root, ".synlynk", "graphify-out", "graph.json")


repo_graph_path = resolve_graph_path  # T3 name kept until all callers move
```

`synlynk/scan.py` — add and rewire (keep `ensure_graph_for_head` bool for existing callers):
```python
def ensure_graph_status_for_head(repo_root: str):
    """Rebuild if the graph is not current (unless skipped), then report the TRUE status."""
    from synlynk.graph_status import GraphStatus, evaluate_graph

    if classify_workspace(repo_root) == "greenfield":
        write_greenfield_skeleton(repo_root)       # legacy-only skeleton; never published as a generation
        ensure_docgraph(repo_root)
        return evaluate_graph(repo_root, "")       # no in-scope files -> unavailable, never current
    head = _read_git_head_commit_direct(repo_root)
    result = evaluate_graph(repo_root, head)
    # Rebuild only when a rebuild can help. PARTIAL at a matching HEAD is permanent for a repo that
    # cannot reach 100% (this one: 60 of 1,078 in-scope files absent), so rebuilding it would re-run
    # `graphify extract` on every call from watch/daemon/maintainer. (Amended after the T6 qa review.)
    if result.status in (GraphStatus.STALE, GraphStatus.UNAVAILABLE) and os.environ.get("SYNLYNK_SKIP_GRAPHIFY_EXTRACT") != "1":
        _run_graphify_extract(repo_root)
        result = evaluate_graph(repo_root, head)
    ensure_docgraph(repo_root)
    return result


def ensure_graph_for_head(repo_root: str) -> bool:
    """Legacy bool. SYNLYNK_SKIP_GRAPHIFY_EXTRACT=1 is an explicit operator opt-out that keeps
    returning True (tests/e2e depend on it); it makes NO claim about currency — use
    ensure_graph_status_for_head() for the truth."""
    from synlynk.graph_status import GraphStatus

    result = ensure_graph_status_for_head(repo_root)
    if os.environ.get("SYNLYNK_SKIP_GRAPHIFY_EXTRACT") == "1":
        return True
    if classify_workspace(repo_root) == "greenfield":
        return True  # the skeleton write succeeded; callers (maintainer, watch) treat False as failure
    return result.status in (GraphStatus.CURRENT, GraphStatus.PARTIAL)
```
The old manifest-SHA body of `ensure_graph_for_head` is deleted. `greenfield` stays on its legacy writer on purpose (scan.py ~L137); it is covered by the `unavailable` result above and gets a regression test in Step 4.

- [ ] **Step 4: Run, plus callers' suites**

Run: `python3 -m pytest tests/test_graph_status.py tests/test_scan_graphify_auto.py tests/test_graph_currency.py tests/test_graph_refresh_api.py -q`
Expected: new tests PASS. Existing tests that mock `_get_head_commit` and assert the old manifest-SHA behavior must be rebuilt with the `_graph()` helper pattern — do not reintroduce the manifest-only check. **Named case:** `tests/test_scan_graphify_auto.py::test_ensure_graph_for_head_noop_when_stamp_matches` uses a bare `tmp_path` (no git repo), which `evaluate_graph` now classifies `unavailable` via `InventoryError`, so `mock_extract.assert_not_called()` would fail. Rebuild it on `make_fixture_repo(tmp_path)` with a manifest whose commit is the real `HEAD` (read it with `git rev-parse HEAD`) and a graph covering every tracked in-scope file, then keep `mock_extract.assert_not_called()`. Add one more test in `tests/test_graph_status.py`: a greenfield repo (`classify_workspace` → "greenfield") yields `GraphStatus.UNAVAILABLE`.

- [ ] **Step 5: Commit**

```bash
git add synlynk/graph_coverage.py synlynk/graph_status.py synlynk/graph_schema.py synlynk/scan.py tests/test_graph_status.py tests/test_scan_graphify_auto.py
git commit -m "feat(graph): 100%-coverage status with independent stale/partial flags, fail-closed inventory (gh:#5612)"
```

---

## Task 7: Consumer contract tests (real Graphify → every consumer)

**Story:** `story-f211e819` · **Rank 3** (needs T2, T4, T5, T6) · Closes D6. **Phase 2 gate.**

**Files:**
- Create: `tests/test_graph_consumer_contract.py`

- [ ] **Step 1: Write the tests**

```python
# tests/test_graph_consumer_contract.py
import json

import pytest

from synlynk.graph_status import GraphStatus, evaluate_graph
from synlynk.graph_cache import write_traversal_cache
from synlynk.impact import calculate_impact
from synlynk.pack import synthesize_context_pack
from tests.graphify_fixture import git, make_fixture_repo, requires_real_graphify, run_real_extract

pytestmark = [requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]  # tests/conftest.py autouse stub would otherwise replace the real extractor


def _built(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    return repo


def test_status_is_current_after_real_extract(tmp_path):
    repo = _built(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    assert evaluate_graph(str(repo), head).status is GraphStatus.CURRENT


def test_impact_finds_file_query_and_only_calls_produce_callers(tmp_path):
    repo = _built(tmp_path)
    report = calculate_impact(str(repo), "pkg/m.py")
    labels = {n["label"] for n in report["upstream_callers"]} | {n["label"] for n in report["associated_tests"]}
    assert "c()" in labels                      # n.py::c calls a()
    assert "test_a()" in labels                 # test nodes classified as tests
    assert "m.py" not in labels                 # the module node is a `contains` parent, not a caller


def test_pack_references_real_files(tmp_path):
    repo = _built(tmp_path)
    # shipped in #5655: _extract_keywords drops tokens under 3 chars, so "change a()" reduces to {'change'}
    pack = synthesize_context_pack(str(repo), "change function a in pkg/m.py")
    assert "pkg/m.py" in pack
    import re

    paths = set(re.findall(r"\[([^\]:]+\.py):L\d+\]", pack))
    assert paths, "pack named no source locations"
    assert all((repo / p).is_file() for p in paths), paths   # every referenced path is a real file


def test_traversal_cache_builds_and_is_stamped_with_a_real_commit(tmp_path):
    repo = _built(tmp_path)
    cache = write_traversal_cache(str(repo))
    head = git(repo, "rev-parse", "HEAD")
    assert cache["built_at_commit"] and cache["built_at_commit"] == head   # empty stamp must fail


def test_domaingraph_consumer_resolves_real_graph_nodes(tmp_path):
    # Exercise the real consumer (domaingraph._build_code_index via compile_domain_graph), not the adapter.
    # Build `pack` exactly as tests/test_domaingraph.py does (grep: compile_domain_graph) and point its
    # stack globs at pkg/*.py, then:
    repo = _built(tmp_path)
    from synlynk.domaingraph import compile_domain_graph
    graph = compile_domain_graph(str(repo), _make_pack_for(["pkg/*.py"]))   # _make_pack_for is defined in this module (see Step 1b)
    assert any(key.startswith("pkg_") or key == "pkg/m.py" for key in graph.get("code", graph))


def test_corrupt_graph_makes_consumers_degrade_and_status_unavailable(tmp_path):
    repo = _built(tmp_path)
    for graph in (repo / ".synlynk").rglob("graph.json"):   # legacy path now; legacy mirror + active generation after T9
        graph.write_text("{corrupt")
    head = git(repo, "rev-parse", "HEAD")
    assert evaluate_graph(str(repo), head).status is GraphStatus.UNAVAILABLE
    pack = synthesize_context_pack(str(repo), "x")
    assert pack == "" or "unavailable" in pack     # "" before T10; the explicit unavailable header after T10
    assert calculate_impact(str(repo), "pkg/m.py")["upstream_callers"] == []
```

- [x] **Step 1b: SUPERSEDED (shipped in #5655).** No shared helper is added to `tests/test_domaingraph.py`. The helper that shipped is the private `_make_pack_for(globs)` defined in `tests/test_graph_consumer_contract.py`; later tasks import it from there. The tightened assertion shipped as `code_index["pkg_m_a"]["file"] == "pkg/m.py"`.

- [ ] **Step 2: Run**

Run: `python3 -m pytest tests/test_graph_consumer_contract.py -q`
Expected: PASS. Verify the report keys against `empty_report` in `impact.py`; adjust the assertions' key names (not their meaning) if they differ. A failure in `test_impact_finds_file_query...` means T4 or T5 is incomplete — fix there, not here.

- [ ] **Step 3: Phase 2 gate** — run the full defect checklist and paste results into the PR:
```bash
python3 -m pytest -q tests/test_graph_consumer_contract.py tests/test_graphify_producer_contract.py tests/test_graph_status.py tests/test_graph_schema.py
```
Expected: D3, D4, D5, D6 each have at least one test above that failed before T1–T6 and passes now.

- [ ] **Step 4: Commit**

```bash
git add tests/test_graph_consumer_contract.py
git commit -m "test(graph): real-graphify contract tests through every consumer (gh:#5612)"
```

---

## Task 8: Generation manifest, fingerprint, clean-worktree identity

**Story:** `story-ac301bfb` · **Rank 4** (needs T6, T7).

The manifest is a **new file** (`generation.json`); Graphify's own `manifest.json` stays untouched. Release identity is only trustworthy if the inputs were the committed snapshot, so the manifest records whether the in-scope worktree was clean, and a `fingerprint` (HEAD + in-scope file hashes + dirty list) lets the caller prove nothing changed during extraction (T9).

**Files:**
- Create: `synlynk/graph_generation.py`
- Create: `tests/test_graph_generation_manifest.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_graph_generation_manifest.py
import json
import subprocess

from synlynk.graph_generation import build_manifest, fingerprint, generation_id


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("def a():\n    return 1\n")
    (tmp_path / "docs").mkdir(); (tmp_path / "docs" / "x.md").write_text("# x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"], cwd=tmp_path, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()


def _graph(tmp_path, files, name="graph.json"):
    p = tmp_path / name
    p.write_text(json.dumps({"nodes": [{"id": f"n{i}", "source_file": f} for i, f in enumerate(files)], "links": []}))
    return p


def test_manifest_binds_snapshot_coverage_and_hashes(tmp_path):
    head = _repo(tmp_path)
    m = build_manifest(str(tmp_path), _graph(tmp_path, ["a.py"]), extractor="graphify 0.9.67", release_id="v0.0.1")
    assert m["commit"] == head and m["release_id"] == "v0.0.1" and m["worktree_clean"] is True
    assert m["extractor"] == "graphify 0.9.67" and m["adapter_version"] == 1
    assert m["coverage"] == {"total": 1, "covered": 1, "missing": [], "empty_accounted": []}
    assert len(m["artifacts"]["graph.json"]) == 64
    assert m["files"]["a.py"] and "docs/x.md" not in m["files"]
    assert m["exclude_rules"]["path_prefixes"]


def test_missing_files_are_listed_not_dropped(tmp_path):
    _repo(tmp_path)
    m = build_manifest(str(tmp_path), _graph(tmp_path, []), extractor="g", release_id="x")
    assert m["coverage"]["missing"] == ["a.py"]


def test_in_scope_edit_or_untracked_file_marks_worktree_dirty(tmp_path):
    _repo(tmp_path)
    g = _graph(tmp_path, ["a.py"])
    (tmp_path / "docs" / "y.md").write_text("irrelevant")          # out of scope: still clean
    assert build_manifest(str(tmp_path), g, extractor="g", release_id="x")["worktree_clean"] is True
    (tmp_path / "new.py").write_text("x = 1\n")                     # untracked in-scope: Graphify would scan it
    assert build_manifest(str(tmp_path), g, extractor="g", release_id="x")["worktree_clean"] is False


def test_fingerprint_changes_when_an_untracked_in_scope_file_is_edited(tmp_path):
    _repo(tmp_path)
    (tmp_path / "new.py").write_text("x = 1\n")
    before = fingerprint(str(tmp_path))
    (tmp_path / "new.py").write_text("x = 2\n")        # same path list, different content
    assert fingerprint(str(tmp_path)) != before


def test_fingerprint_changes_when_an_in_scope_file_changes(tmp_path):
    _repo(tmp_path)
    before = fingerprint(str(tmp_path))
    assert fingerprint(str(tmp_path)) == before
    (tmp_path / "a.py").write_text("def a():\n    return 2\n")
    assert fingerprint(str(tmp_path)) != before


def test_generation_id_includes_graph_content_and_inputs(tmp_path):
    head = _repo(tmp_path)
    g1 = _graph(tmp_path, ["a.py"])
    m1 = build_manifest(str(tmp_path), g1, extractor="g", release_id="x")
    assert generation_id(m1) == generation_id(build_manifest(str(tmp_path), g1, extractor="g", release_id="x"))
    assert generation_id(m1).startswith(head[:12])
    g2 = _graph(tmp_path, [])                                        # same files/commit, different graph content
    assert generation_id(build_manifest(str(tmp_path), g2, extractor="g", release_id="x")) != generation_id(m1)
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_generation_manifest.py -q`
Expected: `ModuleNotFoundError: synlynk.graph_generation`.

- [ ] **Step 3: Implement**

```python
# synlynk/graph_generation.py
"""Immutable graph generations: manifest, fingerprint, whole-build lock, atomic pointer."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from synlynk.graph_coverage import (
    EXCLUDE_RULES, compute_coverage, dirty_in_scope_paths, tracked_in_scope_files,
)
from synlynk.graph_schema import ADAPTER_VERSION, load_graph

MANIFEST_NAME = "generation.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _head(repo_root: str) -> str:
    res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else ""


def _file_hashes(repo_root: str) -> dict:
    return {rel: _sha256(Path(repo_root) / rel) for rel in tracked_in_scope_files(repo_root)
            if (Path(repo_root) / rel).is_file()}


def fingerprint(repo_root: str) -> str:
    """HEAD + in-scope file hashes + dirty list. Equal before and after extraction => inputs were stable."""
    dirty = {rel: (_sha256(Path(repo_root) / rel) if (Path(repo_root) / rel).is_file() else None)
             for rel in dirty_in_scope_paths(repo_root)}   # CONTENT of untracked/modified files, not just paths
    payload = [_head(repo_root), _file_hashes(repo_root), dirty]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def build_manifest(repo_root: str, graph_path: Path, *, extractor: str, release_id: str,
                   errors: list[str] | None = None) -> dict:
    graph = load_graph(graph_path)
    coverage = compute_coverage(repo_root, graph.nodes)
    return {
        "schema": 1,
        "adapter_version": ADAPTER_VERSION,
        "extractor": extractor,
        "release_id": release_id,
        "commit": _head(repo_root),
        "worktree_clean": not dirty_in_scope_paths(repo_root),
        "include_rules": "git-tracked source files",
        "exclude_rules": {k: list(v) for k, v in EXCLUDE_RULES.items()},
        "files": _file_hashes(repo_root),
        "coverage": {"total": coverage.total, "covered": coverage.covered,
                     "missing": coverage.missing, "empty_accounted": coverage.empty_accounted},
        "extraction_errors": list(errors or []),
        "artifacts": {"graph.json": _sha256(Path(graph_path))},
    }


def generation_id(manifest: dict) -> str:
    digest = hashlib.sha256(json.dumps(
        [manifest["commit"], manifest["files"], manifest["extractor"], manifest["adapter_version"],
         manifest["artifacts"], manifest["worktree_clean"]],
        sort_keys=True).encode()).hexdigest()
    return f"{manifest['commit'][:12]}-{digest[:8]}"
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_graph_generation_manifest.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/graph_generation.py tests/test_graph_generation_manifest.py
git commit -m "feat(graph): generation manifest binds snapshot, cleanliness, coverage, hashes (gh:#5612)"
```

---

## Task 9: Immutable publication, whole-build lock, hash-verified fail-closed reads

**Story:** `story-ac301bfb` · **Rank 5** (needs T8).

Layout: `.synlynk/graph/generations/<id>/{graph.json,generation.json}`, pointer `.synlynk/graph/current.json` (`{"generation": "<id>"}`, replaced with `os.replace`). Rules from the DECIDE review:
- **Immutable, content-addressed.** The id includes the graph hash (T8), so an existing id is by definition identical; publication never deletes or rewrites a published generation.
- **One lock for the whole build** (fingerprint → extract → manifest → publish), not just the pointer switch. `fcntl.flock` is POSIX-only: on platforms without it `writer_lock` raises `RuntimeError` (fail closed; supported hosts are macOS and Linux — stated, not assumed).
- **Fail closed on read.** If a pointer exists but its generation is missing, unreadable, or fails the manifest hash check, consumers get `unavailable`. The legacy path is used **only** when no pointer exists (pre-migration repos).
- **Inputs must be stable.** If the fingerprint changes between start and end of extraction, nothing is published and the prior generation stays (status becomes `stale`).
- **Legacy mirror** (`.synlynk/graphify-out/graph.json`) is a stopgap for ~29 modules not yet on `graph_schema`. It is written after the pointer switch via tmp + `os.replace`, with a `GENERATION` marker beside it; a mirror failure is non-fatal and warned (the generation is already authoritative). It is **not** atomic with the pointer — a crash between the two leaves legacy readers one generation behind, which the marker makes detectable. Step 6 inventories those readers and files the removal ticket.
- **Unsupported Graphify version** (not in `SUPPORTED_GRAPHIFY_VERSIONS`) → extraction refused, nothing published.

**Files:**
- Modify: `synlynk/graph_generation.py`, `synlynk/graph_schema.py` (`resolve_graph_path`), `synlynk/scan.py` (`_run_graphify_extract`), `tests/graphify_fixture.py`, `tests/test_graph_path_contract.py`, `tests/test_scan_graphify_auto.py`, `tests/test_graph_refresh_api.py`, `tests/test_graph_currency.py`, `tests/test_dispatch.py`
- Create: `tests/test_graph_publication.py`

- [ ] **Step 1: Add the shared staging helper to `tests/graphify_fixture.py`**

```python
# append to tests/graphify_fixture.py
import hashlib

GOOD_GRAPH = {"nodes": [{"id": "n", "source_file": "a.py"}], "links": []}


def stage_generation(root: Path, name: str, graph=None, manifest=None) -> Path:
    """Write a staging dir with a correct artifact hash (tests tamper with it deliberately)."""
    graph = GOOD_GRAPH if graph is None else graph
    d = root / ".synlynk" / "graph" / "generations" / f"{name}.staging"
    d.mkdir(parents=True)
    gpath = d / "graph.json"
    gpath.write_text(json.dumps(graph))
    m = dict(manifest or {})
    m.setdefault("commit", name)
    m["artifacts"] = {"graph.json": hashlib.sha256(gpath.read_bytes()).hexdigest()}
    (d / "generation.json").write_text(json.dumps(m))
    return d
```

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_graph_publication.py
import json
import multiprocessing

import pytest

from synlynk import graph_generation
from synlynk.graph_generation import current_generation, publish_generation, writer_lock
from synlynk.graph_schema import GraphSchemaError, load_repo_graph, resolve_graph_path
from tests.graphify_fixture import GOOD_GRAPH, stage_generation


def _publish(root, name, **kw):
    with writer_lock(str(root)):
        return publish_generation(str(root), stage_generation(root, name, **kw), name)


def test_publish_switches_pointer_and_consumers_follow(tmp_path):
    _publish(tmp_path, "g1")
    assert current_generation(str(tmp_path)) == "g1"
    assert json.loads(open(resolve_graph_path(str(tmp_path))).read()) == GOOD_GRAPH
    assert (tmp_path / ".synlynk/graphify-out/graph.json").is_file()       # legacy mirror
    assert (tmp_path / ".synlynk/graphify-out/GENERATION").read_text().strip() == "g1"


def test_publish_requires_the_writer_lock(tmp_path):
    with pytest.raises(RuntimeError, match="lock"):
        publish_generation(str(tmp_path), stage_generation(tmp_path, "g1"), "g1")


def test_republishing_same_id_never_deletes_the_published_generation(tmp_path):
    _publish(tmp_path, "g1")
    final = tmp_path / ".synlynk/graph/generations/g1"
    marker = final / "keep.txt"; marker.write_text("x")
    _publish(tmp_path, "g1")                      # identical content-addressed id: staging discarded
    assert marker.exists() and current_generation(str(tmp_path)) == "g1"


def test_failed_validation_keeps_prior_generation(tmp_path):
    _publish(tmp_path, "g1")
    with pytest.raises(ValueError):
        _publish(tmp_path, "g2", graph={"nodes": "x", "links": []})
    assert current_generation(str(tmp_path)) == "g1"
    assert not (tmp_path / ".synlynk/graph/generations/g2").exists()


def test_tampered_graph_fails_closed(tmp_path):
    _publish(tmp_path, "g1")
    (tmp_path / ".synlynk/graph/generations/g1/graph.json").write_text(json.dumps({"nodes": [], "links": []}))
    with pytest.raises(GraphSchemaError, match="hash"):
        resolve_graph_path(str(tmp_path))
    assert load_repo_graph(str(tmp_path)) is None


def test_pointer_to_missing_generation_does_not_fall_back_to_legacy(tmp_path):
    _publish(tmp_path, "g1")
    import shutil
    shutil.rmtree(tmp_path / ".synlynk/graph/generations/g1")
    with pytest.raises(GraphSchemaError):
        resolve_graph_path(str(tmp_path))
    assert load_repo_graph(str(tmp_path)) is None    # legacy mirror still exists, must NOT be used


def test_legacy_path_used_only_when_no_pointer_exists(tmp_path):
    out = tmp_path / ".synlynk/graphify-out"; out.mkdir(parents=True)
    (out / "graph.json").write_text(json.dumps(GOOD_GRAPH))
    assert resolve_graph_path(str(tmp_path)).endswith("graphify-out/graph.json")
    assert load_repo_graph(str(tmp_path)) is not None


def test_unsupported_platform_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_generation, "fcntl", None)
    with pytest.raises(RuntimeError, match="POSIX"):
        with writer_lock(str(tmp_path)):
            pass


def _hold(path, q):
    with writer_lock(path, timeout=5):
        q.put("held"); q.get()


def test_second_process_times_out_while_lock_held(tmp_path):
    q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_hold, args=(str(tmp_path), q)); p.start()
    assert q.get(timeout=5) == "held"
    with pytest.raises(TimeoutError):
        with writer_lock(str(tmp_path), timeout=0.3):
            pass
    q.put("release"); p.join(5)
```

- [ ] **Step 3: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_publication.py -q`
Expected: ImportError for `publish_generation`/`writer_lock`.

- [ ] **Step 4: Implement**

Append to `synlynk/graph_generation.py`:
```python
import contextlib
import os
import shutil
import sys
import time

try:
    import fcntl
except ImportError:  # non-POSIX
    fcntl = None

from synlynk.graph_schema import GraphSchemaError, load_graph as _load_graph

_HELD: set[str] = set()


def _store(repo_root: str) -> Path:
    return Path(repo_root) / ".synlynk" / "graph"


@contextlib.contextmanager
def writer_lock(repo_root: str, timeout: float = 120.0):
    """Serializes the WHOLE build (fingerprint -> extract -> manifest -> publish)."""
    if fcntl is None:
        raise RuntimeError("graph generations require a POSIX flock (macOS/Linux)")
    store = _store(repo_root)
    store.mkdir(parents=True, exist_ok=True)
    handle = open(store / "lock", "w")
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("graph writer lock busy")
                time.sleep(0.05)
        _HELD.add(repo_root)
        yield
    finally:
        _HELD.discard(repo_root)
        handle.close()


def current_generation(repo_root: str) -> str:
    try:
        return json.loads((_store(repo_root) / "current.json").read_text()).get("generation", "")
    except (OSError, json.JSONDecodeError):
        return ""


def publish_generation(repo_root: str, staging: Path, gen_id: str) -> Path:
    """Validate ``staging``, move it to generations/<id>, atomically repoint ``current``.

    The caller MUST hold writer_lock. Published generations are never deleted or rewritten.
    Raises ValueError (staging discarded, prior generation untouched) on invalid graphs.
    """
    if repo_root not in _HELD:
        raise RuntimeError("publish_generation requires the graph writer lock")
    staging = Path(staging)
    try:
        _load_graph(staging / "graph.json")
        manifest = json.loads((staging / MANIFEST_NAME).read_text())
        for name, expected in manifest["artifacts"].items():   # every artifact, incl. docgraph.json (T13)
            if not (staging / name).is_file() or _sha256(staging / name) != expected:
                raise GraphSchemaError(f"staged {name} does not match its manifest hash")
    except (GraphSchemaError, OSError, KeyError, json.JSONDecodeError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(f"generation {gen_id} failed validation: {exc}") from exc
    final = _store(repo_root) / "generations" / gen_id
    if final.exists():
        shutil.rmtree(staging, ignore_errors=True)   # content-addressed: identical by construction
    else:
        os.replace(staging, final)
    tmp = _store(repo_root) / f"current.json.tmp{os.getpid()}"
    tmp.write_text(json.dumps({"generation": gen_id}))
    os.replace(tmp, _store(repo_root) / "current.json")
    _mirror_legacy(repo_root, final, gen_id)
    return final


def _mirror_legacy(repo_root: str, generation_dir: Path, gen_id: str) -> bool:
    """Stopgap for readers not yet on graph_schema. Non-fatal; not atomic with the pointer."""
    legacy = Path(repo_root) / ".synlynk" / "graphify-out"
    try:
        legacy.mkdir(parents=True, exist_ok=True)
        tmp = legacy / f"graph.json.tmp{os.getpid()}"
        shutil.copyfile(generation_dir / "graph.json", tmp)
        os.replace(tmp, legacy / "graph.json")
        commit = json.loads((generation_dir / "generation.json").read_text()).get("commit", "")
        for name in ("manifest.json", "graph.json"):  # readers still compare these stamps
            target = legacy / name
            try:
                doc = json.loads(target.read_text()) if target.is_file() else {}
            except (OSError, ValueError):
                doc = {}
            if isinstance(doc, dict):
                doc["built_at_commit"] = commit
                tmp2 = legacy / f"{name}.tmp{os.getpid()}"
                tmp2.write_text(json.dumps(doc))
                os.replace(tmp2, target)
        (legacy / "GENERATION").write_text(gen_id + "\n")
        return True
    except OSError as exc:
        print(f"  ⚠ legacy graph mirror failed ({exc}); generation {gen_id} is still authoritative", file=sys.stderr)
        return False
```

Replace `resolve_graph_path` in `synlynk/graph_schema.py` (and keep `repo_graph_path = resolve_graph_path`):
```python
import hashlib


def resolve_graph_path(repo_root: str) -> str:
    """The published, hash-verified graph. Fails closed once a pointer exists.

    No pointer  -> legacy .synlynk/graphify-out/graph.json (pre-migration repos only).
    Pointer     -> that generation, or GraphSchemaError (never a silent legacy fallback).
    """
    pointer = Path(repo_root, ".synlynk", "graph", "current.json")
    if not pointer.exists():
        return os.path.join(repo_root, ".synlynk", "graphify-out", "graph.json")
    try:
        gen = json.loads(pointer.read_text()).get("generation")
        gdir = Path(repo_root, ".synlynk", "graph", "generations", str(gen))
        manifest = json.loads((gdir / "generation.json").read_text())
        graph = gdir / "graph.json"
        digest = hashlib.sha256(graph.read_bytes()).hexdigest()
    except (OSError, json.JSONDecodeError, AttributeError) as exc:
        raise GraphSchemaError(f"published generation unreadable: {exc}") from exc
    if manifest.get("artifacts", {}).get("graph.json") != digest:
        raise GraphSchemaError("published graph.json hash does not match its manifest")
    return str(graph)
```
Make `load_repo_graph` catch `GraphSchemaError` from `resolve_graph_path` too (it already wraps `load_graph`; move the `resolve_graph_path` call inside the `try`).

`synlynk/scan.py` — add the version helper and put the whole build under the lock. Keep the existing early returns (skip env, tool availability) **before** the lock; then:
```python
def graphify_version() -> str:
    out = subprocess.run(["graphify", "--version"], capture_output=True, text=True).stdout.strip()
    return out.split()[-1] if out else ""


def _run_graphify_extract(repo_root: str) -> bool:
    # ... existing skip-env and is_tool_available checks stay here, unchanged ...
    from synlynk._constants import SUPPORTED_GRAPHIFY_VERSIONS
    from synlynk.graph_generation import writer_lock

    version = graphify_version()
    if version not in SUPPORTED_GRAPHIFY_VERSIONS:
        _emit_graphify_extract_failed(repo_root, f"unsupported graphify version {version or 'unknown'}")
        return False
    try:
        with writer_lock(repo_root):
            return _extract_and_publish_locked(repo_root, version)
    except TimeoutError:
        _emit_graphify_extract_failed(repo_root, "another graph build holds the lock")
        return False
```
Move the rest of the existing `_run_graphify_extract` body (store dir, nested cleanup from T1, the `graphify extract` call, stamping) into `_extract_and_publish_locked(repo_root, version)` and extend it:
```python
def _extract_and_publish_locked(repo_root: str, version: str) -> bool:
    from synlynk.graph_generation import (
        MANIFEST_NAME, build_manifest, fingerprint, generation_id, publish_generation,
    )

    before = fingerprint(repo_root)
    # ... T1 body: store_dir, nested cleanup, graphify extract, locate_graph_artifact check ...
    if fingerprint(repo_root) != before:
        _emit_graphify_extract_failed(repo_root, "worktree changed during extraction; nothing published")
        return False
    graph_path = Path(locate_graph_artifact(store_dir))
    manifest = build_manifest(repo_root, graph_path, extractor=f"graphify {version}",
                              release_id=_resolve_release_id(repo_root))
    gen_id = generation_id(manifest)
    staging = Path(store_dir) / "graph" / "generations" / f"{gen_id}.staging"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    shutil.copyfile(graph_path, staging / "graph.json")
    (staging / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2))
    try:
        publish_generation(repo_root, staging, gen_id)
    except ValueError as exc:
        _emit_graphify_extract_failed(repo_root, str(exc))
        return False
    from synlynk.graph_cache import write_traversal_cache
    write_traversal_cache(repo_root)
    return True
```
**Keep stamping the legacy mirror.** The in-place `built_at_commit` stamp into `manifest.json`/`graph.json` is read by `dispatch._graph_needs_refresh`, discovery and the daemon refresh check (and pinned by `tests/test_graph_currency.py`, `tests/test_graph_refresh_api.py`, `tests/test_graph_traversal_cache.py::test_daemon_matching_built_at_commit_does_not_refresh`). After the pointer switch, `_mirror_legacy` writes the mirror's `manifest.json` and `graph.json` with `built_at_commit` set to the generation manifest's `commit`, and nothing else stamps them. The generation manifest stays the authority; the mirror stamp disappears with the mirror, in the Step 7 follow-up.

Update T1's `tests/test_graph_path_contract.py` **and** `tests/test_scan_graphify_auto.py`. After T9, `_run_graphify_extract` takes the lock, fingerprints the repo (needs a real git repo with tracked in-scope files) and publishes, so a bare `tmp_path` raises `InventoryError`. For every test that calls it: (a) build the repo with `make_fixture_repo(tmp_path)` from `tests.graphify_fixture` (or the file's own `_git_repo` helper) instead of a bare `tmp_path`; (b) patch `synlynk.scan.graphify_version` to return `"0.9.67"`; (c) keep `subprocess.run` mocked but give it a `side_effect` that writes the graph artifact (as in T1 Step 3b) so publication has something to hash. **Do not** patch `_extract_and_publish_locked` in `test_extract_passes_store_dir_not_graphify_out_as_out`, `test_extract_removes_nested_graphify_out_from_old_layout` or `test_extract_fails_loudly_when_artifact_missing`: they assert behaviour inside it (`--out`, nested-dir cleanup, `locate_graph_artifact`). Patching it is allowed only in tests of the version gate or the lock wrapper. The same change applies to `tests/test_graph_refresh_api.py::test_run_graphify_extract_stamps_built_at_commit` and `tests/test_graph_currency.py::test_run_graphify_extract_stamps_both_manifest_and_graph`, with two differences. (a) Their `_fake_extract` must delegate every non-`extract` command (`git ls-files`, `git rev-parse`, `git status`) to the real `subprocess.run`, because `fingerprint`, `compute_coverage` and `build_manifest` shell out to git and an all-`MagicMock` replacement yields an empty inventory and an empty commit. (b) The stamp now comes from the generation manifest (the real fixture-repo `HEAD`), not from `synlynk.discovery._get_head_commit`, so drop that monkeypatch and change the expected value from `"commithash9999"` / `"head_commit_xyz_999"` to `head`, read with `git rev-parse HEAD`. The assertion shape (both `manifest.json` and `graph.json` stamped) is unchanged. Every `_run_graphify_extract` test in `tests/test_scan_graphify_auto.py` gets it too, including `install_fails`, `subprocess_error` and `failed_extract_emits_graphify_sentinel`, since the version gate would otherwise change the sentinel text they assert. All of these files are re-run as T9's acceptance (Step 5) together with `tests/test_graph_consumer_contract.py`.

- [ ] **Step 5: Run, plus regression**

Run: `python3 -m pytest tests/test_graph_publication.py tests/test_graph_status.py tests/test_graph_path_contract.py tests/test_graphify_producer_contract.py tests/test_graph_consumer_contract.py tests/test_scan_graphify_auto.py tests/test_graph_refresh_api.py tests/test_graph_currency.py tests/test_graph_traversal_cache.py tests/test_dispatch.py -q`
Expected: PASS. Add one real-Graphify test to `tests/test_graphify_producer_contract.py`: after `run_real_extract`, `current_generation` is non-empty, `resolve_graph_path` points inside it, and `evaluate_graph(...)` is `CURRENT` for a clean repo.

- [ ] **Step 6: Release identity** — implement `_resolve_release_id(repo_root)`: `git describe --tags --exact-match` when HEAD is tagged, else `importlib.metadata.version("synlynk")` when running from site-packages, else the 12-char commit. Test with `monkeypatch` on `subprocess.run` for the tag case.

- [ ] **Step 7: Inventory legacy readers and file the follow-up**

```bash
grep -rln "graphify-out" synlynk bin | sort > /tmp/legacy_readers.txt && wc -l /tmp/legacy_readers.txt
synlynk gh --role pm -- issue create --title "Migrate remaining graphify-out readers to graph_schema; remove legacy graph mirror (gh:#5612 follow-up)" \
  --body "T9 keeps a non-atomic compat mirror at .synlynk/graphify-out/graph.json (+ GENERATION marker) for readers not on graph_schema.load_repo_graph(). Reader inventory attached from the grep above. Migrate each, then delete _mirror_legacy(). Mirror failure is non-fatal and warned. Parent: #5612."
```
Paste the reader list into the PR description and the issue.

- [ ] **Step 8: Commit**

```bash
git add synlynk/graph_generation.py synlynk/graph_schema.py synlynk/scan.py tests/graphify_fixture.py tests/test_graph_publication.py tests/test_graph_path_contract.py tests/test_scan_graphify_auto.py tests/test_graph_refresh_api.py tests/test_graph_currency.py tests/test_dispatch.py
git commit -m "feat(graph): immutable generations, whole-build lock, hash-verified fail-closed reads (gh:#5612)"
```

---

## Task 10: Provenance on every answer path

**Story:** `story-ac301bfb` · **Rank 6** (needs T9). **Phase 3 gate.**

Every graph-derived answer path states which graph it used: `calculate_impact`, `slice_1hop_impact`, `synthesize_context_pack`, `synthesize_sub3k_context_pack`, the traversal cache, and the domain graph. **Exempt, with reason:** `export_topological_features` returns numeric features for a model, not an answer to a person; it still reads through the adapter (T4) and is covered by the status API. The exemption is recorded in a test docstring.

**Files:**
- Modify: `synlynk/graph_generation.py` (add `graph_provenance`), `synlynk/impact.py`, `synlynk/pack.py`, `synlynk/graph_cache.py`, `synlynk/domaingraph.py`, `synlynk/dispatch.py` (pack fallback, ~L3190-3194), `tests/test_graph_traversal_cache.py`, `tests/test_pack.py`, `tests/test_domaingraph.py`, `tests/test_dispatch_sub3k_gate.py`, plus any other `tests/test_pack*.py` / `tests/test_impact*.py` whose assertions the header changes
- Create: `tests/test_graph_provenance.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_graph_provenance.py
import json

import subprocess
from pathlib import Path

from synlynk.graph_cache import lookup_traversal, write_traversal_cache
from synlynk.graph_generation import graph_provenance, publish_generation, writer_lock
from synlynk.graph_status import GraphStatus
from synlynk.impact import calculate_impact, slice_1hop_impact
from synlynk.pack import synthesize_context_pack, synthesize_sub3k_context_pack
from tests.graphify_fixture import stage_generation

MANIFEST = {"commit": "abc123", "release_id": "v1", "worktree_clean": True,
            "coverage": {"total": 1, "covered": 1, "missing": [], "empty_accounted": []},
            "extractor": "graphify 0.9.67", "extraction_errors": []}
GRAPH = {"nodes": [{"id": "n", "label": "n()", "source_file": "a.py"}], "links": []}


def _published(tmp_path, name="g1"):
    """A real git repo (evaluate_graph needs a tracked inventory) plus a generation published at its HEAD.
    On a bare tmp_path `evaluate_graph` returns `unavailable` and provenance is empty."""
    if not (tmp_path / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        (tmp_path / "a.py").write_text("def n():\n    return 1\n")
        subprocess.run(["git", "add", "a.py"], cwd=tmp_path, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
                       cwd=tmp_path, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True,
                          check=True).stdout.strip()
    manifest = {**MANIFEST, "commit": head}
    with writer_lock(str(tmp_path)):
        publish_generation(str(tmp_path), stage_generation(tmp_path, name, graph=GRAPH, manifest=manifest), name)
    return head


def _cache_path():
    return {"kind": "entrypoint", "keywords": ["n", "a"], "nodes": [{"id": "n", "label": "n()", "file": "a.py"}]}


def test_provenance_reports_generation_snapshot_coverage_status_flags(tmp_path):
    head = _published(tmp_path)
    prov = graph_provenance(str(tmp_path))
    assert prov["generation"] == "g1" and prov["commit"] == head and prov["release_id"] == "v1"
    assert prov["coverage"] == "1/1" and prov["extractor"] == "graphify 0.9.67"
    assert prov["status"] in {s.value for s in GraphStatus}
    assert set(prov) >= {"stale", "partial", "reasons"}


def test_provenance_unavailable_without_graph(tmp_path):
    assert graph_provenance(str(tmp_path))["status"] == "unavailable"


def test_provenance_unavailable_when_published_graph_is_tampered(tmp_path):
    _published(tmp_path)
    (tmp_path / ".synlynk/graph/generations/g1/graph.json").write_text("{}")
    assert graph_provenance(str(tmp_path))["status"] == "unavailable"


def test_impact_answers_carry_provenance(tmp_path):
    _published(tmp_path)
    assert calculate_impact(str(tmp_path), "n()")["graph"]["generation"] == "g1"
    assert slice_1hop_impact(str(tmp_path), "n()")["graph"]["generation"] == "g1"


def test_both_packs_carry_a_provenance_header(tmp_path):
    _published(tmp_path)
    for fn in (synthesize_context_pack, synthesize_sub3k_context_pack):
        text = fn(str(tmp_path), "change n()")
        assert "graph:" in text and "g1" in text, fn.__name__


def test_unavailable_graph_is_stated_in_packs_not_hidden(tmp_path):
    text = synthesize_context_pack(str(tmp_path), "x")
    assert "unavailable" in text


def test_header_only_pack_has_an_empty_body(tmp_path):
    from synlynk.pack import pack_body
    text = synthesize_context_pack(str(tmp_path), "x")
    assert text and pack_body(text) == ""        # truthy pack, no symbols
    assert pack_body("> graph: current · generation g1 · coverage 3/3\n## Task Context Pack\nrun_loop") .startswith("## Task Context Pack")


def test_dispatch_still_falls_back_to_full_pack_when_sub3k_is_header_only(tmp_path):
    from unittest.mock import patch
    import synlynk.dispatch as dispatch_mod
    with patch("synlynk.pack.synthesize_sub3k_context_pack", return_value="> graph:unavailable@- -"), \
         patch("synlynk.pack.synthesize_context_pack", return_value="## Task Context Pack\nrun_loop") as full:
        prompt = dispatch_mod._format_prompt_for_agent(
            "codex", "", "story-1", "do the thing", "", "", cwd_hint=str(tmp_path), full_context=False)
    assert full.called and "run_loop" in prompt


def test_traversal_cache_is_stamped_and_bound_to_the_generation(tmp_path):
    _published(tmp_path)
    cache = write_traversal_cache(str(tmp_path))
    assert cache["generation"] == "g1" and cache["built_at_commit"]
    cache["paths"] = [_cache_path()]                # a real, servable path: an empty cache would pass trivially
    (tmp_path / ".synlynk/graph-cache/traversals.json").write_text(json.dumps(cache))
    assert lookup_traversal(str(tmp_path), ["n", "a"]) is not None     # served while g1 is current
    _published(tmp_path, "g2")                      # new generation published -> old cache must not be served
    assert lookup_traversal(str(tmp_path), ["n", "a"]) is None


def test_cache_with_empty_stamps_is_never_served(tmp_path):
    _published(tmp_path)
    path = tmp_path / ".synlynk/graph-cache"; path.mkdir(parents=True)
    (path / "traversals.json").write_text(json.dumps({"schema": 1, "built_at_commit": "", "generation": "", "paths": [_cache_path()]}))
    assert lookup_traversal(str(tmp_path), ["n", "a"]) is None         # would be served today: ""=="" on both stamps


def test_domain_graph_carries_provenance(tmp_path):
    from synlynk.domaingraph import compile_domain_graph
    from tests.test_graph_consumer_contract import _make_pack_for as make_pack_for   # shipped in #5655
    _published(tmp_path)
    graph = compile_domain_graph(str(tmp_path), make_pack_for(["*.py"]))
    assert graph["graph"]["generation"] == "g1" and graph["graph"]["status"] in {s.value for s in GraphStatus}


def test_domain_graph_states_unavailable_when_no_graph(tmp_path):
    from synlynk.domaingraph import compile_domain_graph
    from tests.test_graph_consumer_contract import _make_pack_for as make_pack_for
    assert compile_domain_graph(str(tmp_path), make_pack_for(["*.py"]))["graph"]["status"] == "unavailable"
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_provenance.py -q`
Expected: ImportError `graph_provenance`.

- [ ] **Step 3: Implement**

Append to `synlynk/graph_generation.py`:
```python
def graph_provenance(repo_root: str) -> dict:
    """Printable statement of which graph an answer came from, and how far to trust it."""
    from synlynk.graph_status import evaluate_graph

    result = evaluate_graph(repo_root, _head(repo_root))
    gen = current_generation(repo_root)
    manifest: dict = {}
    if gen and result.status.value != "unavailable":
        try:
            manifest = json.loads((_store(repo_root) / "generations" / gen / MANIFEST_NAME).read_text())
        except (OSError, json.JSONDecodeError):
            manifest = {}
    cov = manifest.get("coverage") or {}
    return {
        "generation": gen if manifest else "",
        "commit": manifest.get("commit", ""),
        "release_id": manifest.get("release_id", ""),
        "coverage": f"{cov.get('covered', 0)}/{cov.get('total', 0)}" if cov else "",
        "extractor": manifest.get("extractor", ""),
        "status": result.status.value,
        "stale": result.stale,
        "partial": result.partial,
        "reasons": result.reasons,
    }


def provenance_line(prov: dict, *, compact: bool = False) -> str:
    gen = prov["generation"][:12] or "-"
    if compact:   # sub-3k pack has a hard token ceiling
        return f"> graph:{prov['status']}@{gen} {prov['coverage'] or '-'}"
    line = f"> graph: {prov['status']} · generation {gen} · coverage {prov['coverage'] or '-'}"
    if prov["status"] != "current":
        line += f"\n> ⚠ graph is {prov['status']} ({'; '.join(prov['reasons']) or 'no detail'}); treat results as unverified"
    return line
```

`impact.py`: add `"graph": graph_provenance(repo_root)` to the dicts returned by `calculate_impact` (including its early-return `empty_report`) and `slice_1hop_impact`; in `cmd_impact` print `graph: <status> generation=<id> commit=<sha12> coverage=<c/t>` plus the ⚠ line when not `current`. Leave `export_topological_features` unchanged (exempt, see above).

`pack.py`: in both `synthesize_context_pack` and `synthesize_sub3k_context_pack`, compute `prov = graph_provenance(repo_root)` and put `provenance_line(prov)` (compact variant in the sub-3k pack) as the **first** line, **including when the graph is missing/unavailable** (never return a bare `""` for an unavailable graph — return the header line only). Re-check the sub-3k hard token ceiling tests: the compact header is ~15 tokens and must come out of the pack's own budget, not push it over.

**Header-only packs must not defeat "no match" handling.** Three consumers branch on an empty pack: `pack.cmd_pack` (`if not pack:` falls back from the sub-3k pack to the full pack, then prints "No matching knowledge graph symbols found"), `dispatch._format_prompt_for_agent` (`if not pack_text:` falls back from sub-3k to the full pack; `if pack_text:` injects into the prompt) and `tests/test_pack.py`. A header-only string is truthy, so both fallbacks would silently stop running. Add to `synlynk/pack.py`:
```python
def pack_body(pack: str) -> str:
    """The pack minus its leading provenance lines. "" means no symbols matched."""
    lines = (pack or "").splitlines()
    while lines and (lines[0].startswith("> graph:") or lines[0].startswith("> ⚠ graph")):
        lines = lines[1:]
    return "\n".join(lines).strip()
```
and change the three fallback conditions to `if not pack_body(pack):` (`cmd_pack` ~L643-660, `dispatch.py` ~L3190-3194). In `cmd_pack`, when the body is empty print the existing "No matching…" message **followed by** the provenance line, so an unavailable graph is still stated. `dispatch.py` still injects a header-only pack (a truthy `pack_text`) so the agent is told the graph is unavailable, but only after the sub-3k to full fallback has run.

`graph_cache.py`: `write_traversal_cache` stamps `"generation": current_generation(repo_root)` and `"built_at_commit"` from the generation manifest (fall back to graph stamp only when no pointer exists). `lookup_traversal` has two modes, chosen by whether a generation pointer exists. **Pointer present:** refuse (`None`) unless the cache's `generation` equals `current_generation(repo_root)` and both `generation` and `built_at_commit` are non-empty. **No pointer (legacy repo):** keep today's rule unchanged: both stamps non-empty and equal to the legacy `manifest.json` stamp. This keeps every cache built by `tests/test_graph_traversal_cache.py` (stamp `abc123`, no `generation`) valid, so that file needs no change; T10 Step 4 runs it to prove so.

`domaingraph.py`: `compile_domain_graph` has a cache branch (`_load_fresh`) and a build branch. Attach `"graph": graph_provenance(workspace_root)` **at return time in both branches and never write it to `.synlynk/domaingraph.json`**: a persisted block would go stale when the graph changes but the manifest mtimes do not, and `tests/test_domaingraph.py::test_compile_domain_graph_reuses_graph_until_manifest_changes` compares the reused return value with the file's payload (`reused == first_payload`). Update that test to `assert {k: v for k, v in reused.items() if k != "graph"} == first_payload` and add `assert reused["graph"]["status"]` to prove the block is present. Callers: `grep -rn "compile_domain_graph" synlynk tests` shows only `tests/test_domaingraph.py`, so no consumer iterates the dict.

- [ ] **Step 4: Run, plus pack/impact/cache/domain suites**

Run: `python3 -m pytest tests/test_graph_provenance.py tests/test_impact.py tests/test_impact_relations.py tests/test_graph_traversal_cache.py tests/test_domaingraph.py -q && python3 -m pytest -q -k "pack"`
`synthesize_context_pack` has **three** exits besides the normal one and every one must carry the header: the `not keywords` early return, the `not top_nodes` early return, and the `render_cached_pack(cached, ...)` cache-hit branch (`pack.py` ~L316-320). `synthesize_sub3k_context_pack` has the same three (`not nodes`, `not keywords`, `not top_nodes`) and gets the compact line. Wrap them with one `_with_provenance(text, repo_root, compact)` helper rather than editing each `return`; add one test per exit (empty query, query matching no node, a served cache hit) asserting `"graph:" in text`.

In `tests/test_pack.py::test_synthesize_context_pack_returns_empty_when_no_graph` replace `assert pack == ""` with `assert pack_body(pack) == "" and "unavailable" in pack` (import `pack_body` from `synlynk.pack`). The other `tests/test_pack*.py` write only the legacy `graphify-out/graph.json` into a bare `tmp_path`; they still find symbols through the adapter's legacy-path fallback, and now also see the header as the first line, so assertions of the form `"## Task Context Pack" in pack` are unaffected. `tests/test_pack_sub3k.py`'s `len(pack) // 4 <= 3000` must still hold: the compact header counts against the ceiling (the plan's ceiling note above), so it needs no change if the ceiling logic reserves the header.

In `tests/test_graph_traversal_cache.py::test_pack_bad_graph_json_returns_empty` (renamed in T5) change the assertion to `assert pack == "" or "unavailable" in pack`, because an unreadable graph now returns the provenance line instead of `""`.

Also run the regression group from the *Existing-test impact inventory* plus `tests/test_pack*.py tests/test_impact*.py tests/test_graph_traversal_cache.py -q`.

Expected: PASS. Pack tests asserting exact output or budgets get the header accounted for. Both domain-graph tests are written out in Step 1 (no stub); each must fail on a branch without the `domaingraph.py` change.

- [ ] **Step 5: Commit**

```bash
git add synlynk/graph_generation.py synlynk/impact.py synlynk/pack.py synlynk/graph_cache.py synlynk/domaingraph.py synlynk/dispatch.py tests/test_graph_provenance.py tests/test_graph_traversal_cache.py tests/test_domaingraph.py tests/test_dispatch_sub3k_gate.py tests/test_pack*.py tests/test_impact*.py
git commit -m "feat(graph): provenance on every answer path; cache bound to generation (gh:#5612)"
```

---

## Task 11: Incremental-vs-clean reconciliation (including attributes)

**Story:** `story-c0847ed9` · **Rank 6** (needs T9).

Comparing ids and edge triples alone misses changed locations, labels and files, so the diff covers every attribute a consumer reads: node `source_file`, `source_location`, `label`; edge `relation` (+ `source_location` when present).

**Files:**
- Create: `synlynk/graph_reconcile.py`, `tests/test_graph_reconcile.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_graph_reconcile.py
import pytest

from synlynk.graph_reconcile import diff_graphs, reconcile
from tests.graphify_fixture import git, make_fixture_repo, requires_real_graphify, run_real_extract


def _g(nodes, links=()):
    return {"nodes": [{"id": i, "source_file": f, "source_location": loc, "label": i} for i, f, loc in nodes],
            "links": [{"source": s, "target": t, "relation": "calls"} for s, t in links]}


def test_identical_graphs_have_no_diff():
    g = _g([("a", "a.py", "L1")])
    assert diff_graphs(g, g).clean


def test_reports_missing_extra_nodes_and_edges():
    inc = _g([("a", "a.py", "L1"), ("old", "gone.py", "L1")], [("a", "old")])
    full = _g([("a", "a.py", "L1"), ("new", "n.py", "L1")])
    d = diff_graphs(inc, full)
    assert d.extra_nodes == ["old"] and d.missing_nodes == ["new"] and not d.clean
    assert d.extra_edges == [("a", "old", "calls")]


def test_changed_location_is_drift_even_when_ids_match():
    d = diff_graphs(_g([("a", "a.py", "L1")]), _g([("a", "a.py", "L9")]))
    assert d.changed_nodes == ["a"] and not d.clean


def test_absolute_root_prefix_is_normalized():
    inc = _g([("/tmp/x/a", "a.py", "L1")])
    full = _g([("/var/y/a", "a.py", "L1")])
    assert diff_graphs(inc, full, roots=("/tmp/x/", "/var/y/")).clean


@requires_real_graphify
@pytest.mark.usefixtures("no_stub_graphify_extract")   # conftest autouse stub would otherwise replace run_real_extract
def test_incremental_refresh_matches_clean_rebuild_after_edit_delete_rename(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    (repo / "pkg" / "m.py").write_text("def b():\n    return 2\n\n\ndef a():\n    return b() + 1\n")
    (repo / "pkg" / "n.py").rename(repo / "pkg" / "k.py")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "edit+rename")
    result = reconcile(str(repo))
    assert result.clean, result
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_graph_reconcile.py -q`
Expected: ImportError.

- [ ] **Step 3: Implement**

```python
# synlynk/graph_reconcile.py
"""Compare the incrementally refreshed graph with a clean full rebuild."""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

NODE_ATTRS = ("source_file", "source_location", "label")


@dataclass
class GraphDiff:
    missing_nodes: list[str] = field(default_factory=list)
    extra_nodes: list[str] = field(default_factory=list)
    changed_nodes: list[str] = field(default_factory=list)
    missing_edges: list[tuple] = field(default_factory=list)
    extra_edges: list[tuple] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not (self.missing_nodes or self.extra_nodes or self.changed_nodes
                    or self.missing_edges or self.extra_edges)


def _strip(value: str, roots) -> str:
    for root in roots:
        value = value.replace(root, "")
    return value


def _index(doc: dict, roots):
    nodes = {_strip(str(n["id"]), roots): tuple(_strip(str(n.get(a, "")), roots) for a in NODE_ATTRS)
             for n in doc.get("nodes", [])}
    edges = {(_strip(str(e["source"]), roots), _strip(str(e["target"]), roots), str(e.get("relation", "")))
             for e in doc.get("links", doc.get("edges", []))}
    return nodes, edges


def diff_graphs(incremental: dict, full: dict, roots=()) -> GraphDiff:
    inc_n, inc_e = _index(incremental, roots)
    full_n, full_e = _index(full, roots)
    return GraphDiff(
        missing_nodes=sorted(set(full_n) - set(inc_n)),
        extra_nodes=sorted(set(inc_n) - set(full_n)),
        changed_nodes=sorted(k for k in set(inc_n) & set(full_n) if inc_n[k] != full_n[k]),
        missing_edges=sorted(full_e - inc_e),
        extra_edges=sorted(inc_e - full_e),
    )


def reconcile(repo_root: str) -> GraphDiff:
    """Refresh incrementally, then rebuild in a scratch copy with no cache and diff."""
    from synlynk.scan import _run_graphify_extract
    from synlynk.graph_schema import resolve_graph_path

    if not _run_graphify_extract(repo_root):
        raise RuntimeError("incremental refresh failed")
    incremental = json.loads(Path(resolve_graph_path(repo_root)).read_text())
    with tempfile.TemporaryDirectory() as tmp:
        clean_root = Path(tmp) / "clean"
        shutil.copytree(repo_root, clean_root, ignore=shutil.ignore_patterns(".synlynk", ".git"))
        (clean_root / ".git").symlink_to(Path(repo_root) / ".git")
        if not _run_graphify_extract(str(clean_root)):
            raise RuntimeError("clean rebuild failed")
        full = json.loads(Path(resolve_graph_path(str(clean_root))).read_text())
    return diff_graphs(incremental, full, roots=(f"{repo_root}/", f"{clean_root}/"))
```

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_graph_reconcile.py -q`
Expected: PASS. A real-Graphify failure means incremental refresh genuinely diverges — that is the bug this task exists to catch; file it, do not loosen the diff.

- [ ] **Step 5: Commit**

```bash
git add synlynk/graph_reconcile.py tests/test_graph_reconcile.py
git commit -m "feat(graph): reconcile incremental refresh vs clean rebuild incl. attributes (gh:#5612)"
```

---

## Task 12: CI workflow and failure/concurrency fixtures

**Story:** `story-c0847ed9` · **Rank 7** (needs T11; verifies T9's whole-build lock). **Phase 4 gate.** Needs a full checkout (dispatch worktrees are sparse and lack `.github/`).

**Files:**
- Create: `.github/workflows/graph-fidelity.yml`
- Create: `tests/test_graph_fixtures_matrix.py`

- [ ] **Step 1: Write the matrix tests**

```python
# tests/test_graph_fixtures_matrix.py
import json
from unittest.mock import patch

import pytest

from synlynk.graph_generation import current_generation
from synlynk.graph_status import GraphStatus, evaluate_graph
from tests.graphify_fixture import FILES, git, make_fixture_repo, requires_real_graphify, run_real_extract

pytestmark = [requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]  # tests/conftest.py autouse stub would otherwise replace the real extractor


def test_add_edit_delete_rename_keep_status_current(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    (repo / "pkg" / "new.py").write_text("def z():\n    return 0\n")
    (repo / "pkg" / "m.py").write_text("def b():\n    return 9\n")
    (repo / "pkg" / "n.py").unlink()
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "churn")
    run_real_extract(repo)
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.CURRENT


def test_gitignored_and_excluded_paths_are_reported_not_scanned(tmp_path):
    files = dict(FILES, **{"website/x.js": "function x(){}\n"})
    repo = make_fixture_repo(tmp_path, files)
    graph = run_real_extract(repo)
    gen = current_generation(str(repo))
    manifest = json.loads((repo / ".synlynk" / "graph" / "generations" / gen / "generation.json").read_text())
    assert "website/x.js" not in manifest["files"]
    assert manifest["exclude_rules"]["path_prefixes"]


def test_failed_extraction_leaves_prior_generation_published(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    before = current_generation(str(repo))
    (repo / "pkg" / "m.py").write_text("def b():\n    return 3\n")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "edit")
    from synlynk.scan import _run_graphify_extract
    with patch("subprocess.run", side_effect=RuntimeError("boom")):
        assert _run_graphify_extract(str(repo)) is False
    assert current_generation(str(repo)) == before
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.STALE


def test_concurrent_refresh_leaves_one_valid_generation(tmp_path):
    repo = make_fixture_repo(tmp_path)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: run_real_extract_safe(repo), range(2)))
    assert any(results)
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.CURRENT


def test_whole_build_is_serialized_not_just_publication(tmp_path, monkeypatch):
    """Two overlapping extractions must never run graphify at the same time."""
    import threading, time
    from synlynk import scan
    repo = make_fixture_repo(tmp_path)
    active, peak, guard = [0], [0], threading.Lock()
    real = scan.subprocess.run

    def spying(cmd, *a, **kw):
        if cmd and cmd[0] == "graphify" and "extract" in cmd:
            with guard:
                active[0] += 1; peak[0] = max(peak[0], active[0])
            time.sleep(0.3)
            try:
                return real(cmd, *a, **kw)
            finally:
                with guard:
                    active[0] -= 1
        return real(cmd, *a, **kw)

    monkeypatch.setattr(scan.subprocess, "run", spying)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: run_real_extract_safe(repo), range(2)))
    assert peak[0] == 1


def test_dirty_in_scope_worktree_is_never_current(tmp_path):
    repo = make_fixture_repo(tmp_path)
    (repo / "pkg" / "m.py").write_text("def b():\n    return 42\n")        # uncommitted in-scope edit
    run_real_extract(repo)
    r = evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD"))
    assert r.status is GraphStatus.STALE and any("dirty" in x for x in r.reasons)


def run_real_extract_safe(repo):
    from synlynk.scan import _run_graphify_extract
    try:
        return _run_graphify_extract(str(repo))
    except Exception:
        return False
```

- [ ] **Step 2: Run**

Run: `python3 -m pytest tests/test_graph_fixtures_matrix.py -q`
Expected: PASS. The concurrency test is the likely real finding: if two overlapping extracts corrupt the shared `graphify-out` (Graphify itself is not lock-aware; our lock only covers publication), serialize the whole extract in `_run_graphify_extract` by wrapping it in `writer_lock`. Do that rather than relaxing the assertion.

- [ ] **Step 3: Write the workflow**

```yaml
# .github/workflows/graph-fidelity.yml
name: graph-fidelity
# Upgrade procedure: bump SUPPORTED_GRAPHIFY_VERSIONS in synlynk/_constants.py and the matrix
# below in ONE PR; the contract, consumer, matrix and reconcile suites must pass on the new
# version before merge. Never widen the pin without running them.
on:
  pull_request:
    paths:
      - "synlynk/scan.py"
      - "synlynk/graph_*.py"
      - "synlynk/impact.py"
      - "synlynk/pack.py"
      - "synlynk/domaingraph.py"
      - "tests/*graph*"
      - ".github/workflows/graph-fidelity.yml"
  schedule:
    - cron: "17 6 * * 1"
jobs:
  contract:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        graphify: ["0.9.67"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: echo "SYNLYNK_REQUIRE_REAL_GRAPHIFY=1" >> "$GITHUB_ENV"   # missing/unsupported graphify = red build, never a skip
      - run: pip install pytest "graphifyy==${{ matrix.graphify }}"   # package name per synlynk/tool_installer.py; no fallback
      - run: test "$(graphify --version | awk '{print $NF}')" = "${{ matrix.graphify }}"
      - run: graphify --version
      - run: python3 -m pytest -q tests/test_graphify_producer_contract.py tests/test_graph_consumer_contract.py tests/test_graph_fixtures_matrix.py tests/test_graph_reconcile.py
```
**Before committing:** the package name `graphifyy` is confirmed from `synlynk/tool_installer.py`; keep exactly one install line (no `||` fallback) and the version assertion. Check `git ls-files .github/workflows | head` to match the repo's existing action versions.

- [ ] **Step 4: Phase 4 gate** — push the branch and confirm the new job is green on the PR (`gh pr checks <pr>`), including once with a deliberately broken fixture to see it go red (revert after).

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/graph-fidelity.yml tests/test_graph_fixtures_matrix.py
git commit -m "ci(graph): fixture matrix and reconciliation on pinned graphify (gh:#5612)"
```

---

## Task 13: DocGraph is published inside the same generation

**Story:** `story-70b38216` · **Rank 7** · **Needs T10 and the gh:#4937 scope decisions** (parsing and scope rules stay #4937's; this task only changes *how DocGraph is published and read*). Spec §6 requires code and document artifacts to publish as **one** generation — a sidecar stamp does not meet that, so this task does not stamp a separate file.

**Files:**
- Modify: `synlynk/scan.py` (`_extract_and_publish_locked`, `ensure_docgraph` at 190), `synlynk/docgraph.py` (build entry near L344: add an optional output path), `synlynk/graph_generation.py` (extra artifacts in manifest/staging), `synlynk/graph_schema.py` (`resolve_artifact_path`)
- Modify: `tests/test_docgraph.py` (`test_ensure_docgraph_creates_sidecar` asserts the old build-on-demand behaviour)
- Create: `tests/test_docgraph_generation.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_docgraph_generation.py
import json
import subprocess

import pytest

from synlynk.graph_generation import current_generation, writer_lock
from synlynk.scan import _extract_and_publish_locked, ensure_docgraph
from tests.graphify_fixture import requires_real_graphify, make_fixture_repo, git

pytestmark = [requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]  # tests/conftest.py autouse stub would otherwise replace the real extractor


def test_docgraph_is_an_artifact_of_the_same_generation(tmp_path):
    repo = make_fixture_repo(tmp_path)
    (repo / "README.md").write_text("# hi\n"); git(repo, "add", "-A"); git(repo, "commit", "-qm", "doc")
    with writer_lock(str(repo)):
        assert _extract_and_publish_locked(str(repo), "0.9.67")
    gen = current_generation(str(repo))
    gdir = repo / ".synlynk/graph/generations" / gen
    manifest = json.loads((gdir / "generation.json").read_text())
    assert (gdir / "docgraph.json").is_file()
    assert set(manifest["artifacts"]) >= {"graph.json", "docgraph.json"}


def test_docgraph_read_follows_the_pointer_and_fails_closed_on_tamper(tmp_path):
    repo = make_fixture_repo(tmp_path)
    with writer_lock(str(repo)):
        _extract_and_publish_locked(str(repo), "0.9.67")
    gen = current_generation(str(repo))
    (repo / ".synlynk/graph/generations" / gen / "docgraph.json").write_text("{}")
    assert ensure_docgraph(str(repo)) is False        # hash mismatch -> not current, triggers rebuild path


def test_docgraph_head_anchor_is_real(tmp_path):
    repo = make_fixture_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    with writer_lock(str(repo)):
        _extract_and_publish_locked(str(repo), "0.9.67")
    gen = current_generation(str(repo))
    doc = json.loads((repo / ".synlynk/graph/generations" / gen / "docgraph.json").read_text())
    assert doc["built_at_commit"] == head
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_docgraph_generation.py -q`
Expected: FAIL (`docgraph.json` absent from the generation).

- [ ] **Step 3: Implement**

1. `grep -n "def build_docgraph\|built_at_commit" synlynk/docgraph.py` and give the builder an optional `output_path` argument (default: today's `.synlynk/docgraph.json`, so existing callers are unchanged).
2. In `_extract_and_publish_locked`, after the code graph is staged and before `publish_generation`, build the DocGraph **into the staging directory** and record it in the manifest:
```python
    from synlynk.docgraph import build_docgraph
    build_docgraph(repo_root, output_path=str(staging / "docgraph.json"))
    manifest["artifacts"]["docgraph.json"] = _sha256(staging / "docgraph.json")
    (staging / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2))
```
   Because `generation_id` already hashes `manifest["artifacts"]`, compute the id **after** this step (reorder: stage graph → build docgraph → finalize manifest → `generation_id` → rename staging to `<id>.staging` if needed → publish).
3. `publish_generation` verifies every artifact listed in the manifest (loop over `manifest["artifacts"]`, not only `graph.json`); `graph_schema.resolve_graph_path` stays graph-only, add `resolve_artifact_path(repo_root, name)` that applies the same pointer + hash rules for any artifact.
4. `ensure_docgraph` reads via `resolve_artifact_path(repo_root, "docgraph.json")`; returns `True` only when the artifact verifies **and** the generation's commit equals HEAD **and** `worktree_clean` is true; on any failure it returns `False` (never silently serves the legacy `.synlynk/docgraph.json`). Keep writing the legacy `.synlynk/docgraph.json` copy as a mirror for unmigrated readers, same non-fatal rule as the graph mirror.
5. Replace `tests/test_docgraph.py::test_ensure_docgraph_creates_sidecar`. It calls `ensure_docgraph` on a bare `tmp_path` and expects `.synlynk/docgraph.json` to be created, the old build-on-demand behaviour that item 4 removes. The build path is covered by `test_docgraph_is_an_artifact_of_the_same_generation`; replace the old test with:
```python
def test_ensure_docgraph_is_false_without_a_published_generation(tmp_path):
    from synlynk.scan import ensure_docgraph
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.md").write_text("# Documentation Index\nContents.", encoding="utf-8")
    assert ensure_docgraph(str(tmp_path)) is False            # reads never build, never fall back to a legacy sidecar
    assert not (tmp_path / ".synlynk" / "docgraph.json").exists()
```
Grep the other tests in `tests/test_docgraph.py` for `ensure_docgraph(` and update any that relied on building (`grep -n "ensure_docgraph" tests/test_docgraph.py`).
6. #4937 coordination: before starting, read #4937's latest scope decision and link it in the PR; if #4937 has not settled the docgraph build entry point, stop and report instead of guessing.

- [ ] **Step 4: Run, plus docgraph suite**

Run: `python3 -m pytest tests/test_docgraph.py tests/test_docgraph_generation.py tests/test_graph_publication.py tests/test_scan_graphify_auto.py tests/test_graph_refresh_api.py tests/test_graph_currency.py tests/test_graph_traversal_cache.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add synlynk/scan.py synlynk/docgraph.py synlynk/graph_generation.py synlynk/graph_schema.py tests/test_docgraph.py tests/test_docgraph_generation.py
git commit -m "feat(docgraph): publish DocGraph inside the shared generation, hash-verified (gh:#5612, #4937)"
```

---

## Self-Review

**1. Spec coverage** (spec amended 2026-12-01 per the DECIDE review; see "Amendments")

| Spec item | Task |
|-----------|------|
| D1 `--out` nesting / locate helper / migration | T1 |
| D2 `Path` import, narrowed except | T1; DocGraph HEAD anchor proven end-to-end in T13 |
| D3 `source_file`/`source_location` consumers | T3, T4, T5 |
| D4 calls-only impact; inferred relations reported separately and labeled | T3, T4 (`inferred_callers`, never merged) |
| D5 validation + status; skip never asserts current | T6 (independent flags; inventory failure / zero files / corrupt = `unavailable`) |
| D6 producer + consumer contract tests incl. real domain consumer | T2, T7 |
| Coverage rule | T6: 100% of declared in-scope inventory accounted for (empty files accounted), ratified 2026-12-01 |
| Release identity: clean snapshot, stable inputs | T8 (`worktree_clean`, `fingerprint`), T9 (before/after check) |
| Immutable generations, whole-build lock, hash-verified fail-closed reads | T9 |
| Provenance on every answer path | T10 (impact ×2, both packs, cache, domain graph; features export exempt with reason) |
| Reconciliation incl. attributes; CI matrix; no silent skip; serialized build proven | T11, T12 |
| Code + DocGraph as one generation | T13 (claimed only at its gate) |

**2. Placeholder scan:** no TBD/TODO steps. Two spots intentionally say "build it exactly as the existing test does" (`make_pack_for` (resolved: private `_make_pack_for` shipped in #5655), `build_docgraph` signature in T13) because the exact construction lives in files this plan only names; each gives the grep that locates it and the assertion to make.

**3. Type consistency:** `Graph`, `GraphSchemaError`, `load_graph`, `load_repo_graph`, `resolve_graph_path` (T3/T6/T9), `CALL_RELATIONS`/`INFERRED_RELATIONS`, `Coverage`/`InventoryError`/`dirty_in_scope_paths` (T6), `GraphStatus`/`GraphEvaluation`(`stale`,`partial`)/`evaluate_graph` (T6), `build_manifest`/`fingerprint`/`generation_id` (T8), `writer_lock`/`publish_generation`/`current_generation` (T9), `graph_provenance`/`provenance_line` (T10), `stage_generation`/`GOOD_GRAPH` fixtures (T9) are used with the same names and signatures downstream. `repo_graph_path` is kept as an alias of `resolve_graph_path` until T9.

## Amendments from the DECIDE review

Panel: Codex + Agy (Grok unavailable: 402 billing exhausted). Record: `project-docs/decisions/2026-12-01-decide-review-gh-5612-goal-f9979a60-code.md`. Verdict: **proceed with changes**; each blocker is folded in as follows.

| Finding | Resolution |
|---------|------------|
| Dirty/changing worktree labelled as exact release | T8 `worktree_clean` + `fingerprint`; T9 refuses to publish if inputs changed; dirty ⇒ `stale` |
| Inventory failure / zero files reads as 100% | T6 `InventoryError` ⇒ `unavailable`; zero in-scope ⇒ `unavailable` |
| Lock covered only publication; greenfield bypass | T9 lock wraps the whole build; greenfield stays legacy-only and evaluates `unavailable` (T6) |
| Pack/cache relation semantics implicit; cache freshness used empty stamps | T5 documents + tests adjacency; T10 binds cache to generation, refuses empty stamps |
| Inferred relations deferred (spec drift) | T4 implements separate labeled `inferred_callers` |
| T10 incomplete; T7 tested the adapter not the consumer | T10 lists every path; T7 uses the real domain consumer and strict cache stamp |
| T13 used a sidecar, not the shared pointer | T13 rewritten: DocGraph is an artifact of the same generation |
| T9 deleted a live generation; id omitted graph content | T9/T8 immutable, content-addressed ids |
| Hash verification, fail-closed pointer | T9 `resolve_graph_path` |
| Status ordering masked staleness | T6 independent `stale`/`partial` flags |
| Skip env boolean | T6 documents the legacy opt-out; status API tells the truth; tests assert both |
| Spec header said DRAFT | spec header corrected (this PR) |
| T11 compared ids only | T11 compares attributes |
| Agy formal review (823856bc): T10 fixture had no git repo; cache tests passed trivially; T1/T9/T7/T13 left existing tests broken | T10 `_published` builds a real repo; cache tests use a servable path; T1 Step 3b, T9 Step 4, T7 corruption test and T13 Step 3 item 5 update the affected tests; rank-table files completed |
| Agy re-review (eac34a5a): T4 note contradicted `slice_1hop_impact`; T9 file lists and commands omitted tests it edits; `test_graph_refresh_api.py` and `test_graph_currency.py` stamp tests unhandled | Repo-wide sweep added the *Existing-test impact inventory*; T4 note narrowed to `calculate_impact`; T9 keeps stamping the legacy mirror (readers still depend on it) and lists every test it edits; T10 `lookup_traversal` has an explicit legacy mode so `test_graph_traversal_cache.py` needs no change |
| Agy re-review #3 (47b2a501): `test_pack_bad_graph_json_records_context_sentinel` broken by T5/T10; `test_ensure_graph_for_head_noop_when_stamp_matches` broken by T6; `_mirror_legacy` lacked the stamp code its prose promised; stamp tests mock `_get_head_commit` and `subprocess.run` | Both tests added to the inventory and to T5/T10/T6 `Files:`, pytest and `git add`; `_mirror_legacy` now stamps `built_at_commit` from `generation.json`; the two stamp tests delegate git to the real `subprocess.run` and expect the real fixture `HEAD`; rank-table file lists completed |
| Targeted pass (own trace of every test touching changed code, after Agy #3) | Header-only packs made `pack_body()` necessary: `cmd_pack` and `dispatch` fallbacks branch on an empty pack and would have stopped running (T10); `compile_domain_graph` provenance attached at return, never persisted, so the cache-reuse test holds (T10); `test_dispatch.py` real-extract test rebuilt for T9; regression group widened |
| Rank-table file lists wrong | rebuilt; T13 moved to rank 7 (it shares `graph_generation.py` with T10) |
| Legacy mirror non-atomic; platform; version pin | T9: marker file, non-fatal+warned, reader inventory, POSIX guard + test, runtime version refusal; T12: `SYNLYNK_REQUIRE_REAL_GRAPHIFY`, upgrade procedure |

## Open Questions (carry into reviews)

1. **Resolved 2026-12-01:** coverage threshold → 100% of declared in-scope inventory (Nikhil).
2. **`indirect_call`/`references` semantics** remain unverified; they are exposed only as labeled `inferred_callers`, so no claim is made about their meaning. Verify before ever promoting them.
3. **Legacy mirror** — stopgap until the reader inventory (T9 Step 7) is migrated; removal ticket filed there.
4. **Platform:** macOS/Linux only (POSIX flock); other platforms fail closed. Confirm acceptable.
5. **Graphify drift:** pin in `_constants.SUPPORTED_GRAPHIFY_VERSIONS`; upgrade procedure lives in the T12 workflow header.
6. **Dirty-worktree generations** stay out of scope (spec §9): a dirty in-scope tree builds but is `stale`, never `current`.
7. **Symbol/edge completeness** is not proven by file coverage; T7/T11 are the only evidence for it.

## Amendments from implementation review (T1-T6, 2026-12-02)

| Finding | Resolution |
|---|---|
| T2 review: `pytestmark = requires_real_graphify` alone is defeated by the autouse `stub_graphify_extract` in `tests/conftest.py` | Every test that runs the real extractor uses it: T2 (`test_graphify_producer_contract.py`), T7 (`test_graph_consumer_contract.py`), T11 (`test_incremental_refresh_matches_clean_rebuild`, as a decorator), T12 (`test_graph_fixtures_matrix.py`), T13 (`test_docgraph_generation.py`); the module-level form is `[requires_real_graphify, pytest.mark.usefixtures("no_stub_graphify_extract")]` |
| T4 CI: `test_calculate_dispatch_impact_reads_graphify_reports` fixture edge had no `relation`, so calls-only traversal skipped it | Fixture edge gets `"relation": "calls"` (shipped in #5627); add the file to the impact inventory when a legacy-shape edge is fed to `impact.py` |
| T6 CI: `test_watch_graph_drift` used a non-git tmp dir and a manifest-only fake extractor | Fixture rewritten as a real git repo with a covering fake graph (shipped in #5646); inventory row added |
| T6 review 1: rebuild on every non-`current` status re-extracts forever for a repo that cannot reach 100% | `ensure_graph_status_for_head` rebuilds only on `stale` or `unavailable` |
| T6 review 2: greenfield made `ensure_graph_for_head()` return `False`, so `maintainer.py` exited 1 | Legacy bool stays `True` on the greenfield skeleton path; status stays `unavailable` |
| T6 review 3: an untracked or dirty in-scope file can still read `current` | Deferred to T8 (generation manifest, clean-worktree identity), gh:#5648; `dirty_in_scope_paths` wired there |
| T5 review: a corrupt `graph.json` yields an empty pack with no warning | Accepted until T6/T10 surface status and provenance; do not skip T10 |
| T1 review: dead `graphify-out/graphify-out` fallback at `intent.py:80`; `SUPPORTED_GRAPHIFY_VERSIONS` unused until T9 | Remove the fallback in T9; wire the constant in T9 |
| T10: `cmd_pack` provenance print | Guard with `if pack:` |
| T5/T7: plan's pack query `"change a()"` (T5 L867, T7 L1346; T5 shipped `"change m_a"`, T7 shipped below) reduces to `{'change'}` (`_extract_keywords` drops tokens under 3 chars), so the pack is empty on a real graph | Shipped #5655 with `"change function a in pkg/m.py"` plus an all-cited-paths-are-real-files assertion. Fixture symbols a/b/c cannot be searched by name alone |
| T7 review N1: `assert "m.py" not in labels` cannot fail (`calculate_impact(repo, "pkg/m.py")` seeds every node in that file, including the module node) | Follow-up: query a symbol (`pkg/m.py::a`), not the whole file, so adding `contains` to `CALL_RELATIONS` fails a test; fold into T11 |
| T7 review N2: plan Step 1b asked for a shared module-level `make_pack_for` in `tests/test_domaingraph.py`; #5655 defines a private `_make_pack_for` | Step 1b marked superseded; T9/T11 snippets now import `_make_pack_for` from `tests.test_graph_consumer_contract` |
| T7 review N3: `pack.py` renders `imports`/`contains` edges as "Inbound Callers" on real graphs while `impact.py` filters to `CALL_RELATIONS` | Filed gh:#5658; T10 touches `pack.py` provenance, so fix the edge filter there or in its own PR |

| T8 review 1 (blocker): `evaluate_graph` reports `STALE` for a dirty in-scope tree (gh:#5648), but a rebuild cannot cure dirtiness, so `ensure_graph_status_for_head` re-extracted on every call and `ensure_graph_for_head` returned `False` (maintainer exit 1, watch skipped `_write_cache`) | Shipped in #5659: `GraphEvaluation.dirty_paths`; dirty-only `STALE` re-extracts only when `fingerprint()` changed (marker `.synlynk/graph/dirty-fingerprint.json`, ignored by `.gitignore`, fail-safe to re-extract); `ensure_graph_for_head` is `True` for dirty-only `STALE` after a successful extract, still `False` for commit-mismatch or uncovered-file `STALE`. **T9 must reuse this marker/fingerprint rather than add a second skip mechanism** |
| T8 review 2 (nit): `generation_id` ignored untracked/dirty content because only tracked files are hashed into `files` | `build_manifest` now stores `fingerprint` and `generation_id` folds it in (shipped #5659). Plan T8 snippet is otherwise as written; `MANIFEST_NAME` stays unused until T9 |
| T8 review 3 (nit): `_write_dirty_fingerprint_marker` writes in place, not temp file + `os.replace` | Fail-safe (a torn marker forces a re-extract). Filed as tech-debt; T9's atomic-publication helper should be reused for it |

## Amendments from implementation review (T9-T13, 2026-12-03 to 2026-12-05)

| Finding | Resolution |
|---|---|
| T9 CI: `test_session_hooks.py::test_stop_incremental_append_is_fast_on_a_realistic_large_transcript` failed a 0.2 s wall-clock bound at 0.28 s (and 0.257 s on #5711); passed on rerun | Unrelated timing flake; gh:#5716. Rerun at most twice, third failure means stop |
| T9 follow-up: `writer_lock` release on exception and on a killed holder was untested | Closed by T12 `tests/test_graph_writer_lock_lifecycle.py` (gh:#5705) |
| T10 review: `pack.py` inbound callers rendered `imports`/`contains` edges as callers | Fixed in T10 by filtering to `CALL_RELATIONS` (gh:#5658, closed) |
| T11 review 1 (blocker): reconcile used raw `json.loads`, leaking `KeyError`/`JSONDecodeError`, and `_strip` was unanchored | Loads via `graph_schema.load_graph(..., strict=True)`; new `normalize_graph(data, *, strict=False)` used only by reconcile; malformed input raises `GraphSchemaError`; `_strip` prefix-anchored |
| T11 review 2: the node-missing-id test false-passed (matched "inval-id", so the `strict=False` mutant survived) | Match strings anchored; clean-rebuild bad-node test added; round 3 approved |
| T12 dispatch: Agy credits exhausted (`RESOURCE_EXHAUSTED` 429, non-retryable) | Implemented by Codex (user decision); Agy is not a dependable lane until credits are restored |
| T12 push: workflow files need the `workflows` App permission; `pm` was refused | `dev` already holds it and pushed and updated the branch. `pm` and `qa` deliberately not widened (smaller audit surface); `qa` cannot update-branch on a PR that contains workflow changes |
| T12 review F1 (blocker): the failed-extraction test patched `_extract_and_publish_locked` wholesale, so deleting `return False` after a non-zero graphify exit survived all 79 tests | Test now patches only the graphify subprocess (exit 1) and asserts extract is False, the prior generation is unchanged and no `*.staging` remains; the wholesale case is kept for the except-handler |
| T12 review F2 (blocker): both lock-lifecycle tests passed with `fcntl.flock` removed | Exclusion is asserted from a second process while the lock is held, before release |
| T12 review N1-N6 | Concurrent-refresh asserts one generation and no residue; dirty test asserts `dirty_paths` and the exact reason; serialization negative window starts after the child signals; path filters add `_constants.py` etc.; Python matrix 3.10 and 3.12; `timeout-minutes` and a `concurrency` group |
| T13 review B1 (blocker): the "worktree changed during extraction" guard had no test (a `pass` mutant survived 44 tests) | Parametrized test (untracked and tracked mutation during the docgraph build) asserts nothing publishes, the prior generation stays current, no staging residue |
| T13 review B2: the legacy `.synlynk/docgraph.json` was written only on publish, so `intent.py` and `maintainer.py` silently lost doc signal on greenfield, `SYNLYNK_SKIP_GRAPHIFY_EXTRACT=1` and missing-graphify paths | Decision (Nikhil, option 1): a labelled non-fatal `_build_legacy_docgraph_sidecar` runs on those no-publish paths; `ensure_docgraph` stays read-only and never consults it. Migration of the two readers tracked in gh:#5730 |
| T13 review N1-N6 | Dead `ensure_docgraph()` calls and unused `force` removed; a stray file or symlink at `.building.staging` no longer wedges builds; non-`ValueError`/`OSError` errors are reported with their type; the first snapshot is inside the `try`; comments on `built_at` (HEAD committer date) and the in-scope-vs-whole-tree cleanliness asymmetry |
| Arc verification (clean clone of main 02b548df, real graphify 0.9.67): `evaluate_graph` verifies only `graph.json`, so a tampered `docgraph.json` leaves the generation `CURRENT` while `ensure_docgraph` returns False | Spec section 6 says a hash mismatch is `unavailable`; gh:#5732 |
| Arc verification: main `Tests` (3.12) red on `test_release_docs_pr_mode.py::test_pr_mode_rejects_count_drift_when_readme_is_touched` since at least 42b86229 | gh:#5731 |
| Arc verification: `test_mesh_conflict.py::test_cmd_multirepo_mesh_conflicts_json` fails on the maintainer host with `UnicodeDecodeError` at `mesh.py:369` | Unrelated to the graph; gh:#5733 |
