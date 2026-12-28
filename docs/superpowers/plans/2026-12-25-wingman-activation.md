---
status: in-progress
---

# WINGMAN Activation Implementation Plan

**Status:** approved by the owner in an interactive session on 2026-12-25 (recorded on #6155). Stories are created next and held from dispatch until the prerequisite below lands. Spec: #6083 (amended 2026-12-25). Parent: #6074. Related: #5355, #5929, #6154.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox syntax. Implementation goes to non-Claude harnesses via `synlynk dispatch`, with cross-harness review.

**Goal:** Activate WINGMAN for Core+Personal with an L1-by-default autonomy ladder, grant-bounded capabilities, a promotable approve grant, onboarding discovery, and a no-admin local-only mode.

**Architecture:** Extend what already exists rather than add new machinery. `synlynk/autonomy.py` already has L1/L2/L3 levels, human-only promotion and a `workspace_agents.autonomy_level` column (default `L1_ADVISORY`). `capability_grants` in `.synlynk/policy.json` is introduced by the planning plan (#6082 plan, Task 8). `synlynk/ux_nudges.py` already has a dismissible nudge mechanism. `synlynk/team.py::_build_app_manifest_url` already builds App manifest links.

**Tech Stack:** Python 3 stdlib, SQLite (`state.db`), pytest.

## Prerequisite and ordering
Starts only after tasks 1-8 of `docs/superpowers/plans/2026-12-21-issue-first-planning-workflow.md` land (Task 8 creates the `capability_grants` block and the `plan:publish` vocabulary). This plan only adds WINGMAN entries to that block.

## File structure
| File | Responsibility |
|---|---|
| `synlynk/autonomy.py` (modify) | harness-count default level, WINGMAN L3 eligibility, promotion evidence gate |
| `synlynk/wingman_grants.py` (create) | grant lookup by level, never-granted set, approve-grant check |
| `synlynk/wingman_evidence.py` (create) | the 5-sample promotion evidence rule over `capability_ratings` / `cost_entries` |
| `.synlynk/policy.json` (modify) | `capability_grants` entries for `wingman` |
| `.synlynk/charters/wingman.json` (modify) | `autonomy_level` default text and boundary wording |
| `synlynk/identity_roles.py`, `synlynk/team.py` (modify) | declare the `wingman` role, reuse the manifest link |
| `synlynk/wingman_onboarding.py` (create) | onboarding step, admin-rights detection, three-way offer |
| `synlynk/wingman_local_mode.py` (create) | local-only mode (branches, worktrees, prepared PR text) |
| `synlynk/ux_nudges.py`, `synlynk/status.py`, `synlynk/doctor.py` (modify) | one-line soft nudge with recorded dismissal |
| `tests/test_wingman_*.py` (create) | one file per module above |

## Task 1: Level default from harness count
**Files:** modify `synlynk/autonomy.py`; test `tests/test_wingman_autonomy_default.py`.

- [ ] **Step 1: Failing test**
```python
from synlynk.autonomy import AutonomyLevel, default_level_for_harness_count

def test_solo_harness_defaults_to_l1():
    assert default_level_for_harness_count(1) == AutonomyLevel.L1_ADVISORY

def test_second_harness_defaults_to_l2():
    assert default_level_for_harness_count(2) == AutonomyLevel.L2_GATED

def test_zero_harnesses_is_l1():
    assert default_level_for_harness_count(0) == AutonomyLevel.L1_ADVISORY
```
- [ ] **Step 2:** `pytest -q tests/test_wingman_autonomy_default.py` — expect ImportError.
- [ ] **Step 3: Implement** in `synlynk/autonomy.py`:
```python
def default_level_for_harness_count(count: int) -> AutonomyLevel:
    """L2 is the default only when a second harness exists for non-authoring review."""
    return AutonomyLevel.L2_GATED if count >= 2 else AutonomyLevel.L1_ADVISORY
```
- [ ] **Step 4:** run the test — expect 3 passed.
- [ ] **Step 5:** commit `feat(autonomy): level default from harness count (gh:#6083)`.

**Revision (review of #6156), applies to Tasks 1-2: eligible, not installed.** The input to the default is the count of harnesses *eligible and available* to review and merge independently of the implementer (installed, authenticated, and passing the review-capability probe), not the raw installed count. Rename the argument to `eligible_review_harnesses`. Add a test: two harnesses installed where the second is not review-capable resolves to L1. The charter's `autonomy_level` text and Task 9 carry the same conditional default.

## Task 2: Count installed harnesses and seed the wingman row
**Files:** modify `synlynk/autonomy.py`; test `tests/test_wingman_seed.py`.

- [ ] **Step 1: Failing test** — with a temp DB, `seed_wingman_agent(conn, harness_count=1)` inserts one `workspace_agents` row with `role='wingman'` and `autonomy_level='L1_ADVISORY'`; with `harness_count=2` it inserts `L2_GATED`; calling it twice does not overwrite an owner-promoted level (insert-or-ignore).
- [ ] **Step 2:** run, expect failure.
- [ ] **Step 3: Implement**
```python
def seed_wingman_agent(conn, harness_count: int, workspace_id: str = "default") -> AutonomyLevel:
    level = default_level_for_harness_count(harness_count)
    conn.execute(
        "INSERT OR IGNORE INTO workspace_agents (agent_id, workspace_id, role, autonomy_level) "
        "VALUES ('wingman', ?, 'wingman', ?)",
        (workspace_id, level.value),
    )
    conn.commit()
    return get_agent_autonomy_level("wingman", conn)
```
Harness count is passed in by the caller (onboarding, Task 7) from the existing harness probe; this task adds no new probe.
- [ ] **Step 4:** run, expect pass. **Step 5:** commit.

**Revision (review of #6156), applies to Task 3: the gate also covers L1 to L2.** Task 3's evidence rule applies to every promotion (L1 to L2 and L2 to L3), not only L3. Define `load_wingman_evidence(conn, level)`: select `capability_ratings` rows with `agent='wingman'`, a merged PR, and a role/stage matching the current level, then take the median of `pr_review_cycles` and per-PR `cost_entries_effective.total_cost_usd`; the baseline is the same medians over non-WINGMAN rows for the same task type over the same window. `promote_agent_autonomy` records the owner decision (decision id) when it succeeds. The baseline must also match the harness: filter on `actual_harness` as well as task type and window, so jobs from other harnesses are never pooled. Tests: a baseline job from another harness with otherwise matching task type and window is excluded; L1 to L2 with 4 jobs raises; L1 to L2 with 5 qualifying jobs and `authorized_by="human"` succeeds and stores the decision id; the loader ignores unmerged and other-role rows.

## Task 3: WINGMAN may reach L3 only with evidence
**Files:** create `synlynk/wingman_evidence.py`; modify `synlynk/autonomy.py` (`promote_agent_autonomy`); test `tests/test_wingman_evidence.py`.

Rule from the spec: at least 5 completed, merged WINGMAN jobs at the current level, median PR review cycles and cost no worse than the harness baseline, read from `capability_ratings` and `cost_entries`. The owner still ticks (`authorized_by == "human"` already enforced).

- [ ] **Step 1: Failing tests**
```python
from synlynk.wingman_evidence import promotion_evidence

def test_fewer_than_five_jobs_is_insufficient():
    ev = promotion_evidence(jobs=[{"review_cycles": 1, "cost": 0.4}] * 4, baseline={"review_cycles": 2, "cost": 1.0})
    assert not ev.sufficient and ev.reason == "need 5 merged jobs, have 4"

def test_five_jobs_no_worse_than_baseline_is_sufficient():
    ev = promotion_evidence(jobs=[{"review_cycles": 1, "cost": 0.5}] * 5, baseline={"review_cycles": 2, "cost": 1.0})
    assert ev.sufficient

def test_worse_median_cost_is_insufficient():
    ev = promotion_evidence(jobs=[{"review_cycles": 1, "cost": 2.0}] * 5, baseline={"review_cycles": 2, "cost": 1.0})
    assert not ev.sufficient and "cost" in ev.reason
```
- [ ] **Step 2:** run, expect ImportError.
- [ ] **Step 3: Implement**
```python
from dataclasses import dataclass
from statistics import median

MIN_SAMPLES = 5

@dataclass
class Evidence:
    sufficient: bool
    reason: str

def promotion_evidence(jobs, baseline) -> Evidence:
    if len(jobs) < MIN_SAMPLES:
        return Evidence(False, f"need {MIN_SAMPLES} merged jobs, have {len(jobs)}")
    if median(j["review_cycles"] for j in jobs) > baseline["review_cycles"]:
        return Evidence(False, "median review cycles worse than baseline")
    if median(j["cost"] for j in jobs) > baseline["cost"]:
        return Evidence(False, "median cost worse than baseline")
    return Evidence(True, "ok")
```
- [ ] **Step 4:** in `promote_agent_autonomy`, replace the TPM-only L3 check with `L3_ELIGIBLE_ROLES = {"tpm", "wingman"}`; for `wingman` additionally call `load_wingman_evidence(conn)` (a query helper in `wingman_evidence.py` that selects merged WINGMAN rows from `capability_ratings`/`cost_entries_effective` and the harness baseline) and raise `PermissionError(reason)` when not sufficient. Add a test that promoting `wingman` to L3 with 4 jobs raises, and with 5 qualifying jobs and `authorized_by="human"` succeeds.
- [ ] **Step 5:** `pytest -q tests/test_wingman_evidence.py tests/test_autonomy_ladder.py tests/test_autonomy_dial.py tests/test_tpm_autonomy.py` — all pass (existing TPM tests prove no regression). Commit.

## Task 4: Grants by level, with a hard never-granted set
**Files:** create `synlynk/wingman_grants.py`; modify `.synlynk/policy.json`; test `tests/test_wingman_grants.py`.

- [ ] **Step 1: Failing tests**
```python
import pytest
from synlynk.wingman_grants import grants_for, assert_grantable, NEVER_GRANTED

L2 = {"intent_capture", "surgical_edit", "run_tests", "clean_worktree", "log_cost", "plan:publish"}

def test_l1_has_no_write_grants():
    assert grants_for("L1_ADVISORY") == {"intent_capture"}

def test_l2_grants():
    assert grants_for("L2_GATED") == L2

def test_l3_adds_dispatch_and_review_request():
    assert grants_for("L3_AUTONOMOUS") == L2 | {"dispatch", "review_request"}

@pytest.mark.parametrize("cap", ["merge", "deploy", "release"])
def test_never_granted_cannot_be_added(cap):
    with pytest.raises(PermissionError):
        assert_grantable(cap)

def test_approve_off_unless_owner_granted():
    assert "approve" not in grants_for("L3_AUTONOMOUS")
    assert "approve" in grants_for("L3_AUTONOMOUS", owner_granted={"approve"})
```
- [ ] **Step 2:** run, expect ImportError.
- [ ] **Step 3: Implement**
```python
NEVER_GRANTED = frozenset({"merge", "deploy", "release"})
_L2 = frozenset({"intent_capture", "surgical_edit", "run_tests", "clean_worktree", "log_cost", "plan:publish"})
_BY_LEVEL = {
    "L1_ADVISORY": frozenset({"intent_capture"}),
    "L2_GATED": _L2,
    "L3_AUTONOMOUS": _L2 | {"dispatch", "review_request"},
}

def assert_grantable(cap: str) -> None:
    if cap in NEVER_GRANTED:
        raise PermissionError(f"capability {cap!r} is never granted to WINGMAN")

def grants_for(level: str, owner_granted=frozenset()) -> set:
    for cap in owner_granted:
        assert_grantable(cap)
    extra = {"approve"} & set(owner_granted)   # only approve is promotable
    return set(_BY_LEVEL[level]) | extra
```
- [ ] **Step 4:** in `.synlynk/policy.json`, extend the `capability_grants` block (created by the planning plan) so `"plan:publish"` stays as is and add `"dispatch": ["wingman"]` and `"review_request": ["wingman"]`; loading policy must call `assert_grantable` for every capability and reject any file listing `merge`, `deploy` or `release` under `wingman`. Add a test that such a file raises.
- [ ] **Step 5:** run the tests, expect pass. Commit.

**Revision (review of #6156), applies to Task 4: grants are enforced at the operation guards, not by a static allowlist.** Route every WINGMAN operation through one guard, `wingman_guard.require(cap, ctx)`, called from the existing entry points: `dispatch` (rejects unless `dispatch` is granted and the job estimate is at most $3), `review request` (needs `review_request`), and policy-file writes (always rejected for WINGMAN; the owner identity only). Make the L3 opt-in explicit: `_BY_LEVEL["L3_AUTONOMOUS"]` is `_L2` only, and `dispatch` and `review_request` are added only by `owner_granted` (recorded in `wingman_owner_grants`, owner tick, same table as Task 5). Tests: at L3 before opt-in both dispatch and review request are rejected; after the owner opts in each is allowed, and the $3 cap still applies. Tests call the real entry points with a WINGMAN identity: dispatch over $3 fails, dispatch without the grant fails, a policy edit fails at every level.

## Task 5: Approve grant is promotable only with evidence and never on own PRs
**Files:** modify `synlynk/wingman_grants.py`; test `tests/test_wingman_approve.py`.

- [ ] **Step 1: Failing tests** — `grant_approve(conn, authorized_by="human", evidence=Evidence(True,"ok"))` records the grant; `authorized_by="agent"` raises `PermissionError`; insufficient evidence raises; `can_approve_pr(pr_author_role="wingman", approver_role="wingman", grants={"approve"})` is False (own PR); a PR by `dev` approved by `wingman` with the grant and a different harness than the implementer is True.
- [ ] **Step 2:** run, expect failure.
- [ ] **Step 3: Implement** `grant_approve` (human-only, evidence-sufficient, writes an owner-granted row to a new `wingman_owner_grants` table via an additive migration) and `can_approve_pr` (false when author role equals approver role, false without the grant). Because the eval framework (#5929) is not built, `load_wingman_evidence` returns insufficient for `approve` until it lands; the test uses an injected `Evidence`.
- [ ] **Step 4:** run, expect pass. **Step 5:** commit.

**Revision (review of #6156), applies to Task 5: solo-reviewer path and harness information.** `can_approve_pr` takes `pr_author_harness`, `approver_harness` and `grants`; it is false when roles match or the harnesses match, regardless of model (model is not an input). Test: different roles on the same harness with different models is False. Add the solo workflow: with one eligible harness, WINGMAN PRs are reviewed by the owner, recorded as `reviewer_kind="owner_solo"` on the PR record, and the level stays L1. Tests: two different roles on the same harness is False; a different harness with the grant is True; in a multi-harness setup the owner's approval is still required before merge (merge authority stays owner-only).

## Task 6: Role App for wingman, manifest reuse
**Files:** modify `synlynk/identity_roles.py`, `synlynk/team.py`; test `tests/test_wingman_identity.py`.

- [ ] **Step 1: Failing test** — `load_declared_roles()` for a workspace that declares `wingman` includes it, and `_build_app_manifest_url` for role `wingman` returns a URL whose manifest name is `wingman` and whose permissions exclude `pull_requests: write` merge scope and `contents` admin scopes. (Read the existing qa/dev manifest test in `tests/` for the fixture shape and copy it.)
- [ ] **Step 2:** run, expect failure. **Step 3:** add `wingman` to the declarable roles and the manifest permission map with least-privilege scopes only (issues, pull_requests, contents: write on branches; no admin, no merge). **Step 4:** run, expect pass. **Step 5:** commit.

**Revision (review of #6156), applies to Task 6: manifest scopes and where the merge boundary actually lives.** GitHub App manifests have no separate merge permission and no branch-only contents scope, so the manifest test asserts only what a manifest can express: `contents: write` and `pull_requests: write` with no `administration`, no `workflows`, and no `members` scopes. The owner-only merge boundary is enforced by (a) branch protection applied through `synlynk policy sync-branch-protection` (required review, no bypass for the wingman App) and (b) the operation guards in Task 5. Add a test that sync-branch-protection output for a repo with a wingman App has no bypass entry for it, and that `policy check-merge --role wingman` exits non-zero.

## Task 7: Onboarding step, admin detection, local-only mode
**Files:** create `synlynk/wingman_onboarding.py`, `synlynk/wingman_local_mode.py`; test `tests/test_wingman_onboarding.py`.

- [ ] **Step 1: Failing tests**
```python
from synlynk.wingman_onboarding import offer_options

def test_admin_can_create_app():
    assert offer_options(can_create_app=True) == ["create_app", "local_only", "skip"]

def test_non_admin_gets_manifest_link_first():
    assert offer_options(can_create_app=False) == ["manifest_link_for_admin", "local_only", "skip"]
```
plus: `local_only` mode never reads a GitHub token, writes branch and worktree only, and writes prepared PR text to `.synlynk/wingman/pr-<branch>.md`; assert no subprocess call to `gh` is made (monkeypatch `subprocess.run` to fail).
- [ ] **Step 2:** run, expect failure.
- [ ] **Step 3: Implement** `offer_options`, a `can_create_app()` probe that calls the GitHub API with a role token only (never the personal token; if no role token exists, return False), and `local_mode.prepare_pr_text(branch, summary)`. Onboarding calls `seed_wingman_agent` (Task 2) with the harness count from the existing harness probe.
- [ ] **Step 4:** run, expect pass. **Step 5:** commit.

**Revision (review of #6156), applies to Task 7: entry point and all three paths.** The onboarding hook lives in `init()` (`synlynk/__init__.py`) and the recommendations list in `coldstart.get_onboarding_recommendations()`: add a WINGMAN step to both. `wingman_onboarding.py` implements all three paths: `create_app` (role App creation via `identity init --role wingman`), `manifest_link_for_admin` (calls `team._build_app_manifest_url("wingman", ...)` and prints the prefilled link), and `local_only`. Use the declared module name `synlynk/wingman_local_mode.py` everywhere and define `prepare_pr_text(branch, summary)` to write `.synlynk/wingman/pr-<slug>.md`, where `<slug>` is the branch name with `/` replaced by `--` (test with `feat/ph1-x`). Tests cover each path's output, including that the manifest link contains the wingman name.

## Task 8: Soft nudge with recorded dismissal
**Files:** modify `synlynk/ux_nudges.py`, `synlynk/status.py`, `synlynk/doctor.py`; test `tests/test_wingman_nudge.py`.

- [ ] **Step 1: Failing tests** — `pending_wingman_nudge()` returns a `NudgeData` while no `wingman` row exists and the id is not in `config["nudges"]["dismissed_ids"]`; returns None once the row exists or the id is dismissed; after a dismissal, a capability-version bump (a new `WINGMAN_NUDGE_VERSION`) changes the nudge id, so it returns again; `synlynk status` output and `synlynk doctor` each show exactly one line.
- [ ] **Step 2:** run, expect failure.
- [ ] **Step 3: Implement** `WINGMAN_NUDGE_ID = f"ux-tip-wingman-v{WINGMAN_NUDGE_VERSION}"` following the existing `TUI_TIP_ID` pattern in `ux_nudges.py`; wire the single line into `status.py` and `doctor.py`, and add it to the session-start instruction text.
- [ ] **Step 4:** run, expect pass. **Step 5:** commit.

**Revision (review of #6156), applies to Task 8: session-start integration.** Add `synlynk/ux_nudges.py` output to the session-start instruction text in `synlynk/instructions.py` (the session-start instruction generator), appending the nudge line there; the link target is `docs/guides/wingman.md`, created by the docs-only PR that accompanies Task 9; add `tests/test_wingman_session_start.py` asserting the generated session-start text contains one WINGMAN line with the docs link while pending and none after dismissal or once the row exists. Also add that line and link assertion to `tests/test_wingman_nudge.py` for status and doctor.

## Task 9: Grant boundary tests, charter wording (docs in a separate PR)
**Files:** test `tests/test_wingman_boundary.py`; modify `.synlynk/charters/wingman.json`.

- [ ] **Step 1:** write the boundary test: a WINGMAN token's effective grant set at every level never contains `merge`, `deploy` or `release`, and contains `approve` only after `grant_approve`; promotion by `authorized_by="agent"` raises at every level.
- [ ] **Step 2:** run, expect pass (all earlier tasks done).
- [ ] **Step 3 (separate docs PR):** update the charter boundary to "Never approves its own PRs; approve is granted only by recorded owner tick with eval evidence" and set `autonomy_level` text to L1 by default. Docs-only changes never bundle with code.
- [ ] **Step 4:** commit.

## Spec coverage
Design 1 (level default): Tasks 1-2. Design 2 (grants): Task 4. Approve grant and evidence bar: Tasks 3 and 5. Design 3 (review): Task 5 plus existing cross-harness gate; solo setups stay L1 via Task 1. Design 5 (discovery): Task 8. Design 6 (no-admin): Task 7. Design 7 (routing): deferred by owner decision, no task. Design 8 (durability and memory): no code, deferred to #6154. Role App identity: Task 6.

## Open questions for the owner
1. **Routing (spec Design 7): decided 2026-12-25, dropped from the first release.** WINGMAN is a role, not a harness; revisit separately if needed.
2. **Existing default: decided 2026-12-25.** Other roles keep the old mode-driven fallback in `get_agent_autonomy_level` (L2 in default mode when no row exists). Only WINGMAN changes, via the explicit seeded row in Task 2. Add a regression test in Task 2 that a non-WINGMAN role with no row still resolves to L2 in default mode.
3. **Memory taxonomy.** `docs/superpowers/specs/2026-08-17-agent-roles-phase2-memory-gated-learning-design.md` already covers durable memory for roles; #6154 should start from it.

## Stories
Not created. Per protocol, GOVERNS-linked stories are created once this plan is committed and approved.



