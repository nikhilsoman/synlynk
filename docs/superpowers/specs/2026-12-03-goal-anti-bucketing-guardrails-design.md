# Goal Anti-Bucketing & Label-Based Iteration Guardrails — Design Spec

**Date:** 2026-12-03
**Status:** Draft — awaiting sign-off
**Author:** AGY (Gemini)
**Scope:** Lightweight, zero-migration guardrails for `governs_engine.py`, `goal create`, and `GOAL_BUCKET_DRIFT` detection

---

## 1. Problem

Goals are meant to represent **destinations we want to reach** (*"user delight"*, *"high-performance"*, *"scalability"*) across an indeterminate horizon, potentially via multiple incremental steps or competing/sequential A/B pathways.

In practice, several goals drifted into **convenience buckets** (`goal-eacab0dc`: 841 stories; `goal-079e2f37`: 317 stories; `goal-e3840370` [`shipped`]: 23 active stories; `goal-85656c82` [`done`]: 15 active stories). This corrupts cost attribution, capability measurement, and release packaging (`release_packaging.goal_story_ceiling: 30`).

Root causes observed in code:
1. **`derived_keyword` zero-stopword matching (`synlynk/governs_engine.py:119-191`):** `_words()` extracts every 2+ character token with no stopwords (`in`, `to`, `for`, `and`, `the`, `synlynk`, `workspace`, `governs`), and `resolve_goal_for_story()` links any story with `>= 2` overlapping tokens to `max(keyword_hits)` — systematically routing unrelated stories to wordy macro goals.
2. **No terminal-goal exclusion:** `scoped_goals()` and `resolve_goal_for_story()` allow attaching new stories to `done` / `shipped` / `archived` goals.
3. **No bucket-drift detection or criterion requirement:** Vague category goals without a measurable `criterion` can be created and accumulate 30+ active stories indefinitely without alerting.

---

## 2. Non-Goals

- **No SQLite schema migration:** No new tables or columns (`Increment`, `Pathway`, etc.) at this stage.
- **No `governs_authority` gate relaxation:** `require_linked_goal_mode: enforce` stays intact.

---

## 3. Design

### 3.1 Label-Based Structure on Existing Schema
Without adding columns, existing fields carry the full Goal → Step → Pathway structure:
- **Goal (`goals.outcome`, `goals.criterion`, `goals.kind`):**
  - `outcome`: the destination to reach.
  - `criterion`: falsifiable/measurable success condition (required on `synlynk goal create`).
  - `kind`: `destination` (long-lived macro goal) vs `milestone` / `loop`.
- **Incremental Steps (`stories.phase` or `step:<target>` tag in `stack_tags` / `org_domain_tags`):**
  - Groups stories into finite shippable increments under a Goal; future steps stay `draft` until ready for release packaging.
- **A/B or Sequential Pathways (`pathway:<name>` + `pathway:adopted|abandoned` tag in `stack_tags` / `org_domain_tags`):**
  - Allows cost and capability queries (`cost_entries`, `capability_ratings`) to slice by approach without a new foreign key.

### 3.2 Guardrail 1 — Harden `derived_keyword` (`synlynk/governs_engine.py`)
1. Add a stopword set to `_words()` covering common English function words (`the`, `and`, `for`, `with`, `in`, `to`, `of`, `every`, `from`, `that`, `this`, `into`, `over`, etc.) and generic Synlynk terms (`synlynk`, `workspace`, `governs`, `goal`, `story`, `task`, `issue`, `agent`, `dispatch`, `pr`, `fix`, `feat`).
2. Require **`>= 3` non-stopword hits** (and `>= 20%` overlap with the story's non-stopword tokens) before `derived_keyword` infers a match; otherwise return `GoalResolution(None, "unresolved", "unresolved")` rather than guessing a bucket.
3. Exclude goals with `status IN ('done', 'shipped', 'archived', 'cancelled')` from `derived_keyword` and `workspace_alias` inference.

### 3.3 Guardrail 2 — Require `criterion` & Reject Terminal-Goal Attachment
1. **`synlynk goal create`:** Require a non-empty `--criterion` (fail with a clear message if missing or identical to `--outcome`), preventing vague topic-bucket goals.
2. **Story attachment (`associate_story` / `story create`):** Reject linking new stories to goals whose status is `done`, `shipped`, `archived`, or `cancelled` (unless `--override` is explicitly passed).

### 3.4 Guardrail 3 — `GOAL_BUCKET_DRIFT` Sentinel Check
1. In `synlynk doctor` / `governs audit` (and `maintainer` wake): check active story count (`status NOT IN ('done', 'archived')`) per `goal_id`.
2. If any non-`loop` goal exceeds `release_packaging.goal_story_ceiling` (default `30`), emit a `WARN` sentinel alert `GOAL_BUCKET_DRIFT` naming the `goal_id`, active story count, and recommended action (split into a new target goal or archive stale stories).

---

## 4. Verification Plan
1. Unit tests in `tests/test_governs_engine.py`:
   - Stopword-only overlap (`synlynk workspace governs in the`) does **not** trigger `derived_keyword` matching.
   - `done` / `shipped` goals are excluded from `derived_keyword` resolution and rejected on new story association.
2. Unit tests in `tests/test_goal_create.py` / `tests/test_governs_cli.py`:
   - `goal create` rejects missing/empty `--criterion`.
   - `GOAL_BUCKET_DRIFT` fires when an active non-loop goal has `> 30` active stories.
