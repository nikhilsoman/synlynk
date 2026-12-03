# Goal Anti-Bucketing & Label-Based Iteration Guardrails — Implementation Plan

> **Spec:** `docs/superpowers/specs/2026-12-03-goal-anti-bucketing-guardrails-design.md`
> **Goal:** Harden GOVERNS goal resolution, creation, and bucket-drift detection with zero schema migration.

---

## Task 1: Harden `derived_keyword` & Terminal-Goal Exclusion in `synlynk/governs_engine.py`

**Files:**
- Modify: `synlynk/governs_engine.py`
- Test: `tests/test_governs_engine.py`

**Steps:**
1. Write failing TDD tests in `tests/test_governs_engine.py`:
   - `test_derived_keyword_ignores_stopwords_and_generic_synlynk_terms`: verify that overlap on generic words (`synlynk`, `workspace`, `governs`, `in`, `the`, `for`, `and`) does not link to a goal (`GoalResolution(None, "unresolved", "unresolved")`).
   - `test_derived_keyword_requires_three_meaningful_hits_and_twenty_percent_overlap`: verify 2-word overlap returns `unresolved`, while `>= 3` non-stopword hits with `>= 20%` story-token overlap resolves.
   - `test_resolve_goal_excludes_terminal_goals_and_rejects_explicit_attach`: verify `done`, `shipped`, `archived`, and `cancelled` goals are skipped by `derived_keyword`/`workspace_alias`, and `associate_story()` raises `RuntimeError` when attaching to a terminal goal without `allow_terminal=True`.
2. Run `pytest tests/test_governs_engine.py -q` and confirm new tests fail.
3. Implement in `synlynk/governs_engine.py`:
   - Add `_DERIVED_KEYWORD_STOPWORDS` and filter `_words(text)` (or `_meaningful_words(text)`).
   - Update `resolve_goal_for_story()` to exclude terminal statuses (`done`, `shipped`, `archived`, `cancelled`) from `alias_hits` and `keyword_hits`, and require `len(hits) >= 3` and `len(hits) / max(len(story_tokens), 1) >= 0.20`.
   - In `associate_story()`, reject explicit/in-band attachment to terminal goals unless `allow_terminal=True`.
4. Run `pytest tests/test_governs_engine.py -q` and confirm all pass.

---

## Task 2: Require Falsifiable `criterion` on `cmd_goal_create()`

**Files:**
- Modify: `synlynk/db.py` (`cmd_goal_create` around line 5337)
- Test: `tests/test_goals.py` (or `tests/test_governs_cli.py`)

**Steps:**
1. Write failing TDD tests:
   - `cmd_goal_create("High performance", "")` raises `ValueError` (criterion required).
   - `cmd_goal_create("High performance", "High performance")` raises `ValueError` (criterion must not duplicate outcome).
2. Run focused pytest and confirm failure.
3. Update `cmd_goal_create()` in `synlynk/db.py` to validate `criterion.strip()` is non-empty and distinct from `outcome.strip()`.
4. Re-run focused pytest and confirm pass.

---

## Task 3: Add `GOAL_BUCKET_DRIFT` Check to `governs audit` & `doctor`

**Files:**
- Modify: `synlynk/governs_cli.py` (audit helper) and `synlynk/doctor.py`
- Test: `tests/test_governs_cli.py`

**Steps:**
1. Write failing TDD test `test_detect_goal_bucket_drift_flags_goals_over_ceiling`:
   - Seed a non-`loop` active goal with 31 active stories (`status NOT IN ('done', 'archived')`).
   - Assert `detect_goal_bucket_drift(conn, ceiling=30)` returns the offending `goal_id` with `count=31` and emits `WARN` `GOAL_BUCKET_DRIFT` when invoked in `governs audit` / `doctor`.
   - Verify `kind='loop'` goals and `<= 30` active stories do not trigger.
2. Run focused pytest and confirm failure.
3. Implement `detect_goal_bucket_drift(conn, ceiling=...)` reading `goal_story_ceiling` from `synlynk/release_packaging.py` / `.synlynk/policy.json` (`30` default) and wire it into `governs audit` and `doctor`.
4. Re-run `pytest tests/test_governs_engine.py tests/test_governs_cli.py tests/test_goals.py -q` and confirm all pass.
