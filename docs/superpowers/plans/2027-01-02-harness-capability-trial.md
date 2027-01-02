# Headless Harness Capability Trial Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure which headless invocations reliably complete five task types across Claude, Codex, Agy, Grok and Muse.

**Architecture:** An opt-in runner uses versioned capability profiles and existing harness adapters to run isolated fixtures. Trial telemetry feeds a standalone matrix and rating report. Production routing, eligibility, permissions and rating inputs stay unchanged.

**Tech Stack:** Python, JSON profiles, Git worktrees, GitHub CLI, Synlynk dispatch adapters and telemetry, pytest.

**Spec:** [Issue #6499](https://github.com/nikhilsoman/synlynk/issues/6499), [DECIDE panel synthesis](https://github.com/nikhilsoman/synlynk/issues/6499#issuecomment-8298310188), [owner approval with Muse revision](https://github.com/nikhilsoman/synlynk/issues/6499#issuecomment-8298597521), story-de9ba875.

## Global Constraints

- Use disposable fixtures and worktrees. Grant worktree write and local test execution for implement, test and pm/docs, enforce read-only review, and scope GitHub writes to a dedicated trial repository using an authorized role App. Verify actor, repository scope and artifact. Keep GitHub write authority, role identity and independent review as separate gates.
- Verify flags against installed versions. Compare instruction files, native skills and hybrid loading where supported. Keep fixture revisions and acceptance criteria fixed across comparable runs.
- Set per-run and cumulative cost ceilings before live execution. Reuse dispatch metering and job evidence. One tuned retry per failed cell, within budget and only for a safe, non-quarantined configuration. Record both attempts.
- Store credentials by reference. Public files, fixtures, reports and PR text must omit customer, host, key, model ID, user and personal details. Keep exact machine-local evidence in access-controlled telemetry and render public output from allowlisted fields.
- Production routing and production telemetry consumers receive no trial inputs. Treat future routing changes as a separate approval, gated on at least five scored attempts per rating key and a verified permission profile. Use cost, then review cycles, to break rating ties.

## Review Focus

- Installed version drift invalidates previously verified flags.
- Wrong actor or repository halts a write trial and quarantines the profile on a confirmed breach.
- A failed attempt remains visible and scored after a successful retry.
- Quota blocks leave cells unrun and preserve the sample count.
- Replaying telemetry cannot duplicate a scored attempt or expose private fields.

### Task 1 — Define capability profiles

**Files:** Create `.synlynk/harness-capabilities/{claude,codex,agy,grok,muse}.json`, `synlynk/harness_trial_profiles.py` and `tests/test_harness_trial_profiles.py`. Read adapter interfaces in `synlynk/harness_adapters/`.

**Interfaces:** `load_profile(path: Path) -> TrialProfile`; `verify_profile(profile: TrialProfile, installed: InstalledHarness) -> ProfileVerification`. Each verified profile has a stable ID and revision digest.

- [ ] Add tests for five distinct profile IDs, missing required fields, unresolved references, installed version drift and unverified flags.
- [ ] Define harness and model version fields, exact invocation as an ordered argv template, instruction and skill loading, sandbox and approval settings, MCP or API setup, role and repository requirements, and known failure modes. Use references for machine-local values, including model identifiers. Resolve exact argv and versions in restricted evidence. Represent unverified combinations explicitly and prevent them from executing.
- [ ] Run `pytest -q tests/test_harness_trial_profiles.py` and commit. Acceptance requires all five profiles to validate and drift to invalidate verification before launch.

### Task 2 — Build the staged matrix and fixtures

**Files:** Create `synlynk/harness_trial_matrix.py`, `tests/fixtures/harness_trial/` and `tests/test_harness_trial_matrix.py`.

**Interfaces:** `build_matrix() -> tuple[TrialCell, ...]`. Each cell carries harness, task type, invocation route, mode, permission profile, fixture revision and stage.

- [ ] Test 25 baseline harness/task pairs across implement, test, review, pm/docs and gh-write. Assert stage 1 starts with Codex role-App gh-write, Agy read-only review and a paired Claude implement-and-test pilot. Track the Claude implementation and test verdicts separately. Assert the remaining baseline cells include Muse and that Grok cells stay visible when quota blocks execution.
- [ ] Build a synthetic patch with a deterministic test gate, a separate test-writing fixture with a known regression, a read-only review fixture with a seeded finding, a docs fixture with a content checklist, and an App-authored disposable PR fixture with exact head and base checks. Reuse each fixture across harnesses. Schedule remaining headless baselines after pilot evidence review, then compare supported loading routes and tuned flags as budget permits.
- [ ] Run `pytest -q tests/test_harness_trial_matrix.py` and commit. Acceptance requires fixed task-specific pass criteria and a deterministic execution order.

### Task 3 — Run isolated trials and capture attempt evidence

**Files:** Create `synlynk/harness_trial_runner.py` and `tests/test_harness_trial_runner.py`. Reuse `synlynk/dispatch.py` and `synlynk/harness_adapters/` through a trial-only execution entry point.

**Interfaces:** `run_cell(cell: TrialCell, profile: TrialProfile, *, budget: TrialBudget) -> tuple[TrialAttempt, ...]`. An attempt carries run and attempt IDs, cell key, profile revision, fixture revision, status, failure class, permission verdict, cost, review cycles and a restricted evidence reference.

- [ ] Test stubbed dispatch for quota and budget admission, version drift, isolated worktrees, read-only review, role App and repo preflight, artifact checks, breach quarantine, bounded retry and durable attempt evidence across interruption. Assert zero production rating or routing writes.
- [ ] Add explicit trial execution with a dry-run preview. Preflight permissions and quota, run via the harness adapter within the verified boundary, validate the fixture outcome independently and persist each terminal outcome. Quarantine a profile on any permission breach and block further runs under that revision. Keep flag, sandbox, auth and gateway defects distinct from task failures. Record quota blocks as `unrun` with a reason, including Grok while its balance is exhausted.
- [ ] Run `pytest -q tests/test_harness_trial_runner.py tests/test_agent_cli.py` and commit. Acceptance requires safe failure before a write on actor or repo mismatch and no automatic retry after a breach or ambiguous write outcome.

### Task 4 — Score and report trial results

**Files:** Create `synlynk/harness_trial_report.py`, `tests/test_harness_trial_report.py` and `docs/harness-capability-trial-results.md` when evidence is available.

**Interfaces:** `build_report(cells: Sequence[TrialCell], attempts: Sequence[TrialAttempt]) -> TrialReport`. Group ratings by task type, harness, invocation route, session mode and permission profile revision.

- [ ] Test empty cells, quota-blocked cells, profile defects, a task failure followed by a pass, duplicate evidence records, profile revision changes, the five-attempt floor and public-field redaction.
- [ ] Compute `(passes - 2 * task_failures) / (passes + task_failures + 5)` for groups with scored attempts. A failure followed by a pass yields `-1/7`. Track failure counts by class and exclude profile defects and unrun records from the rating denominator. Report scheduled cells alongside outcomes, permission verdicts, sample counts, cost and review cycles. Show cells without scored outcomes with their actual status and no measured rating.
- [ ] Run `pytest -q tests/test_harness_trial_report.py tests/test_capability_scoring.py`. With an authorized trial repository and budget, run the pilot first, check the evidence and then run the remaining available baseline cells. Publish a redacted matrix with verified outcomes and explicit unrun reasons. Acceptance requires reproducible ratings and zero production routing changes.

### Task 5 — Publish the plan and decision record

**Files:** This plan, including the decision record below. Complete publication before Tasks 1–4.

- [ ] Check the staged plan with `git diff --cached --check` and compare its scope with the owner approval and DECIDE synthesis. Apply the pytest gates during implementation. This publication changes zero pytest files.
- [ ] Commit with `Co-Authored-By: Codex <noreply@openai.com>`. Push only the dispatch branch and open one docs PR against `main` using `gh pr create`. Include decision, verification and rollout impact.
- [ ] Verify base, head and changed files using `gh pr view`. Record the GitHub write exit status and leave the PR open for independent review.

## Decision Record — #6499

On 2027-01-02 the owner approved Approach B and added Muse to the core headless trial because it had the most available capacity. The panel proposed the pilot order to surface identity, sandbox and implementation failures early. The trial measures repeatable configurations before any routing proposal and leaves production policy in place.

Follow-up scope covers interactive harness sessions, OpenRouter- and Bifrost-style gateways with Codex as harness, and the same gateway routes with Synlynk calling chat APIs directly. Aider is an optional later trial for patch tasks. These routes, additional task types and any production routing changes require separate follow-up.
