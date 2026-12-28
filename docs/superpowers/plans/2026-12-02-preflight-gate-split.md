---
status: implemented
---

# Preflight Gate Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split dispatch's GOVERNS preflight gate so that "a goal is linked at all" (`GOVERNS_LINKAGE_MISSING`) and "the linked goal has a placed roadmap phase" (`GOVERNS_PHASE_MISSING`) are governed by two independent mode flags, with placement-blocking opt-in (default `observe`) instead of inheriting `require_linked_goal_mode`'s `enforce` default.

**Architecture:** Add a new `gate_mode_default_observe()` helper in `synlynk/policy_gates.py` (same contract as the existing `gate_mode()`, but defaults to `"observe"` when the override key is absent/invalid). Wire a new `.synlynk/policy.json` key `governs_authority.require_roadmap_placement_mode` through it. Change `synlynk/dispatch.py::_preflight_dispatch`'s `GOVERNS_PHASE_MISSING` branch to consult this new key instead of reusing `require_linked_goal_mode`. `GOVERNS_LINKAGE_MISSING` is untouched — it always fails closed.

**Tech Stack:** Python stdlib, sqlite3, pytest. No new dependencies.

Spec reference: `docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md` §6.

---

### Task 1: Add `gate_mode_default_observe()` to `policy_gates.py`

**Files:**
- Modify: `synlynk/policy_gates.py:20-24` (next to existing `gate_mode()`)
- Test: `tests/test_policy_gates.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_policy_gates.py`, directly after `test_gate_mode_reads_governs_authority_independently`:

```python
def test_gate_mode_default_observe_defaults_to_observe_when_key_absent(tmp_path, monkeypatch):
    from synlynk.policy_gates import gate_mode_default_observe
    _write_policy(tmp_path, {"governs_authority": {"require_linked_goal": True}})
    monkeypatch.chdir(tmp_path)
    assert gate_mode_default_observe("governs_authority", "require_roadmap_placement_mode") == "observe"


def test_gate_mode_default_observe_defaults_to_observe_when_policy_file_missing(tmp_path, monkeypatch):
    from synlynk.policy_gates import gate_mode_default_observe
    monkeypatch.chdir(tmp_path)
    assert gate_mode_default_observe("governs_authority", "require_roadmap_placement_mode") == "observe"


def test_gate_mode_default_observe_reads_explicit_enforce_value(tmp_path, monkeypatch):
    from synlynk.policy_gates import gate_mode_default_observe
    _write_policy(tmp_path, {"governs_authority": {"require_roadmap_placement_mode": "enforce"}})
    monkeypatch.chdir(tmp_path)
    assert gate_mode_default_observe("governs_authority", "require_roadmap_placement_mode") == "enforce"


def test_gate_mode_default_observe_rejects_invalid_value(tmp_path, monkeypatch):
    from synlynk.policy_gates import gate_mode_default_observe
    _write_policy(tmp_path, {"governs_authority": {"require_roadmap_placement_mode": "bogus"}})
    monkeypatch.chdir(tmp_path)
    assert gate_mode_default_observe("governs_authority", "require_roadmap_placement_mode") == "observe"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_policy_gates.py -k gate_mode_default_observe -v`
Expected: 4 FAIL with `ImportError: cannot import name 'gate_mode_default_observe'`

- [ ] **Step 3: Implement `gate_mode_default_observe()`**

In `synlynk/policy_gates.py`, immediately after the existing `gate_mode()` function (line 24):

```python
def gate_mode_default_observe(gate_section: str, mode_key: str) -> str:
    """Return 'enforce' or 'observe' (default) for an opt-in gate's mode flag.

    Unlike gate_mode(), an absent or invalid override defaults to 'observe' —
    for gates that must be explicitly opted into enforcement (gh:#5647/§6).
    """
    overrides = _read_repo_policy_overrides()
    value = overrides.get(gate_section, {}).get(mode_key)
    return value if value in ("enforce", "observe") else "observe"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_policy_gates.py -k gate_mode_default_observe -v`
Expected: 4 PASS

- [ ] **Step 5: Commit**

```bash
git add synlynk/policy_gates.py tests/test_policy_gates.py
git commit -m "feat: add gate_mode_default_observe() for opt-in gate flags (gh:#5647/§6)"
```

---

### Task 2: Wire `require_roadmap_placement_mode` into `.synlynk/policy.json`

**Files:**
- Modify: `.synlynk/policy.json:225-229`

- [ ] **Step 1: Edit the config**

Current block:

```json
    "governs_authority": {
      "require_linked_goal": true,
      "require_linked_goal_mode": "enforce",
      "note": "100% GOVERNS adherence required per Nikhil's 2026-10-04 hardening — every dispatched job must link a GOVERNS goal/story. Hard-fail enforcement shipped via gh:#1990 and gh:#5119."
    },
```

Replace with:

```json
    "governs_authority": {
      "require_linked_goal": true,
      "require_linked_goal_mode": "enforce",
      "require_roadmap_placement_mode": "observe",
      "note": "100% GOVERNS adherence required per Nikhil's 2026-10-04 hardening — every dispatched job must link a GOVERNS goal/story. Hard-fail enforcement shipped via gh:#1990 and gh:#5119. require_roadmap_placement_mode (gh:#5647/§6) is independent and defaults to observe: a linked goal with no placed roadmap phase is recorded, not blocked, unless explicitly set to enforce."
    },
```

- [ ] **Step 2: Verify the file still parses**

Run: `python3 -c "import json; json.load(open('.synlynk/policy.json'))"`
Expected: no output, exit code 0

- [ ] **Step 3: Commit**

```bash
git add .synlynk/policy.json
git commit -m "chore: add require_roadmap_placement_mode policy key, default observe (gh:#5647/§6)"
```

---

### Task 3: Split the `GOVERNS_PHASE_MISSING` branch in `_preflight_dispatch`

**Files:**
- Modify: `synlynk/dispatch.py:4521-4537`
- Test: `tests/test_agent_cli.py`

- [ ] **Step 1: Write the failing/changed tests**

In `tests/test_agent_cli.py`, replace `test_governs_dispatch_preflight_enforce_blocks_unplaced_phase` (currently asserts `require_linked_goal_mode="enforce"` alone blocks on a missing phase) with:

```python
def test_governs_dispatch_preflight_enforce_linked_goal_does_not_block_unplaced_phase_by_default(tmp_path, monkeypatch, capsys):
    """gh:#5647/§6 — require_linked_goal_mode=enforce no longer implies placement blocking."""
    from synlynk.dispatch import _preflight_dispatch

    _write_governs_mode(tmp_path, "enforce")
    monkeypatch.chdir(tmp_path)
    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', NULL, 'unplaced')")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    output = capsys.readouterr().out
    assert result["passed"] is True
    assert "OBSERVE MODE — not blocking" in output
    assert "goal has no placed roadmap phase" in output
```

Then add a new helper and test directly below it:

```python
def _write_placement_mode(tmp_path, mode):
    policy_path = tmp_path / ".synlynk" / "policy.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(policy_path.read_text()) if policy_path.exists() else {"overrides": {}}
    data["overrides"].setdefault("governs_authority", {})["require_roadmap_placement_mode"] = mode
    policy_path.write_text(json.dumps(data))


def test_governs_dispatch_preflight_placement_enforce_blocks_unplaced_phase(tmp_path, monkeypatch):
    """gh:#5647/§6 — require_roadmap_placement_mode=enforce blocks explicitly, independent of require_linked_goal_mode."""
    from synlynk.dispatch import _preflight_dispatch

    _write_governs_mode(tmp_path, "enforce")
    _write_placement_mode(tmp_path, "enforce")
    monkeypatch.chdir(tmp_path)
    db = _governs_gate_db()
    db.execute("INSERT INTO goals VALUES ('goal-1', NULL, 'unplaced')")
    db.execute("INSERT INTO stories VALUES ('story-1', 'goal-1')")
    db.commit()
    result = _preflight_dispatch("unknown", [], db_conn=db, story_id="story-1")
    assert result["passed"] is False
    assert result["sentinel"] == "GOVERNS_PHASE_MISSING"
```

Leave `test_governs_dispatch_preflight_observe_does_not_block_unplaced_phase`, `test_governs_dispatch_preflight_observe_still_blocks_a_missing_goal`, `test_governs_dispatch_preflight_hard_fails_without_story_goal`, and `test_governs_dispatch_preflight_hard_fails_without_story_id` unchanged — they cover `GOVERNS_LINKAGE_MISSING`, which this task does not touch.

- [ ] **Step 2: Run the new/changed tests to verify they fail**

Run: `python3 -m pytest tests/test_agent_cli.py -k "governs_dispatch_preflight" -v`
Expected: `test_governs_dispatch_preflight_enforce_linked_goal_does_not_block_unplaced_phase_by_default` FAILs (`result["passed"]` is `False`, not `True` — current code still blocks on `require_linked_goal_mode=enforce` alone). `test_governs_dispatch_preflight_placement_enforce_blocks_unplaced_phase` FAILs too (placement mode key is read nowhere yet, so this currently still blocks for the wrong reason — verify by checking the assertion passes coincidentally only if you read the diff; if it coincidentally passes already, that's fine, Step 3 must not regress it).

- [ ] **Step 3: Edit `_preflight_dispatch`**

In `synlynk/dispatch.py`, the current block (lines ~4521-4537):

```python
    elif story_id is not None or _task_hint or harness_name not in HARNESS_CAPABILITY_BASELINES:
        from synlynk.governs_gate import dispatch_governs_linkage

        governs_gate = dispatch_governs_linkage(db_conn, story_id)
        if not governs_gate["passed"]:
            # gh:#5020 — an unplaced phase follows require_linked_goal_mode.
            # A missing story or goal still fails closed.
            if (
                governs_gate.get("sentinel") == "GOVERNS_PHASE_MISSING"
                and governs_mode == "observe"
            ):
                print(
                    "  ⚠ [OBSERVE MODE — not blocking] "
                    f"{governs_gate.get('reason')}"
                )
            else:
                return governs_gate
```

Replace with:

```python
    elif story_id is not None or _task_hint or harness_name not in HARNESS_CAPABILITY_BASELINES:
        from synlynk.governs_gate import dispatch_governs_linkage
        from synlynk.policy_gates import gate_mode_default_observe

        governs_gate = dispatch_governs_linkage(db_conn, story_id)
        if not governs_gate["passed"]:
            # gh:#5647/§6 — placement blocking is its own opt-in gate,
            # independent of require_linked_goal_mode. A missing story or
            # goal (GOVERNS_LINKAGE_MISSING) still fails closed unconditionally.
            if governs_gate.get("sentinel") == "GOVERNS_PHASE_MISSING":
                placement_mode = gate_mode_default_observe(
                    "governs_authority", "require_roadmap_placement_mode"
                )
                if placement_mode == "enforce":
                    return governs_gate
                print(
                    "  ⚠ [OBSERVE MODE — not blocking] "
                    f"{governs_gate.get('reason')}"
                )
            else:
                return governs_gate
```

Note: the `governs_mode` variable (from `gate_mode("governs_authority", "require_linked_goal_mode")` at line 4498) is still used unchanged by the earlier `GOVERNS_LINKAGE_MISSING` branch around line 4506 — do not remove it.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_agent_cli.py -k "governs_dispatch_preflight" -v`
Expected: all PASS (6 tests: `passes_for_linked_story_goal`, `observe_does_not_block_unplaced_phase`, `enforce_linked_goal_does_not_block_unplaced_phase_by_default`, `placement_enforce_blocks_unplaced_phase`, `observe_still_blocks_a_missing_goal`, `hard_fails_without_story_goal`, `hard_fails_without_story_id`)

- [ ] **Step 5: Run the full dispatch and policy_gates test files to check for regressions**

Run: `python3 -m pytest tests/test_agent_cli.py tests/test_policy_gates.py tests/test_dispatch_rejection_taxonomy.py -v`
Expected: all PASS. `test_dispatch_rejection_taxonomy.py::test_every_dispatch_rejection_site_has_a_taxonomy_entry` must still pass — `GOVERNS_PHASE_MISSING` is a string comparison inside `_preflight_dispatch`, not a literal `ast.Dict` construction, so it was never subject to that AST scan and this edit does not change that.

- [ ] **Step 6: Commit**

```bash
git add synlynk/dispatch.py tests/test_agent_cli.py
git commit -m "fix: split GOVERNS_PHASE_MISSING blocking from require_linked_goal_mode (gh:#5647/§6)"
```

---

### Task 4: Full-suite verification and PR

- [ ] **Step 1: Run the full test suite**

Run: `python3 -m pytest -q`
Expected: all PASS, 0 failures (do not use `-v`, this floods output — see gh:#2240)

- [ ] **Step 2: Push and open PR**

```bash
git push -u origin chore/release-framework-spec
gh pr create --title "fix: split GOVERNS placement gate from linkage gate (gh:#5647/§6)" --body "$(cat <<'EOF'
## Summary
- Adds `gate_mode_default_observe()`, defaulting to `observe` unlike the existing enforce-defaulting `gate_mode()`.
- Adds `governs_authority.require_roadmap_placement_mode` (default `observe`) to `.synlynk/policy.json`, independent of `require_linked_goal_mode`.
- `_preflight_dispatch`'s `GOVERNS_PHASE_MISSING` branch now reads the new key instead of `require_linked_goal_mode` — placement blocking is opt-in, not inherited from linkage enforcement. `GOVERNS_LINKAGE_MISSING` is unchanged and still fails closed unconditionally.

Part 1/3 of the release-versioning-framework rollout, gh:#5647 §6.

## Test plan
- [ ] `pytest tests/test_policy_gates.py tests/test_agent_cli.py tests/test_dispatch_rejection_taxonomy.py -q`
- [ ] `pytest -q` (full suite)
EOF
)"
```

---

## Self-Review Notes

- **Spec coverage:** §6's two requirements — (a) independent mode key, (b) opt-in-not-opt-out default — are both covered (Tasks 1-3). `GOVERNS_LINKAGE_MISSING`'s unconditional fail-closed behavior (also specified in §6) is explicitly preserved and tested (unchanged tests + Task 3 Step 1 note).
- **Placeholder scan:** none found — all steps show complete code.
- **Type consistency:** `gate_mode_default_observe(gate_section: str, mode_key: str) -> str` matches `gate_mode`'s signature exactly; call sites in Task 3 match.
