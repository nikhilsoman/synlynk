# TPM Story Reconciliation Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reconcile every in-progress story against job, branch and PR evidence during TPM sweeps.

**Architecture:** Approach B adds `synlynk story reconcile` as a deterministic report with an explicit `--apply` path. The CLI and TPM share an evidence collector and classifier. TPM starts in observe mode and records decisions through the sweep ledger.

**Tech Stack:** Python, Git, GitHub CLI, existing story APIs and sweep recorder, pytest.

**Spec:** [Issue #6489](https://github.com/nikhilsoman/synlynk/issues/6489), [owner approval of Approach B](https://github.com/nikhilsoman/synlynk/issues/6489#issuecomment-8297110538), story-c858b038.

## Global Constraints

- Scan all `in_progress` stories. Report-only is the default and leaves story state unchanged.
- Require a merged PR in the target repository with an exact, attributable story-job head branch and positive evidence of complete story scope for a move to `done`. Include the PR number in the transition audit.
- Move a failed or stranded story to `ready` only when independent branch, PR and claim evidence confirms it is safe to retry. Job status alone authorizes neither transition.
- Use the existing story APIs for transitions and the sweep ledger for audit. Keep test state temporary and run all pytest commands with outbound networking disabled at the runner boundary. Stub GitHub and process observations and use synthetic data.
- Ship sweep wiring in observe mode. Keep later automated mutation behind a separately authorized guard and rollout decision.

## Review Focus

- A merged PR with an unrelated, reused or fork-owned branch cannot establish delivery.
- A branch-matched merge with partial scope requires human review even when the job is terminal.
- An open PR or live claim protects outstanding work from requeue.
- Failed or incomplete evidence collection protects both transitions.
- Concurrent or repeated apply attempts cannot duplicate a transition.

### Task 1 — Collect evidence and classify stories

**Files:** Create `synlynk/story_reconcile.py` and `tests/test_story_reconcile.py`. Reuse story readers in `synlynk/db.py` and job and branch evidence in `synlynk/jobs.py`.

**Interfaces:** Add `collect_story_evidence(story_id: str) -> StoryEvidence` and pure `classify_story(evidence: StoryEvidence) -> StoryDecision`. Decisions carry story ID, class, reason code, proposed status, and supporting job IDs, branch refs and PR identifiers.

- [ ] Add table-driven cases for full-scope merged, running job, active claim, open PR, confirmed failed or abandoned work, terminal success without delivery evidence, unrelated or reused branch, partial scope, conflicting scope, missing branch history and failed or truncated GitHub lookup. Assert both classification and proposed status.
- [ ] Run `pytest -q tests/test_story_reconcile.py` offline for the red gate.
- [ ] Collect every explicitly linked job, its recorded branch and available head or lineage evidence, local and remote branch observations, claim state and all-state PR results for the attributable heads. Match target repository and source repository plus exact head ref. Treat ambiguous branch reuse and incomplete lookups as unknown. Resolve coverage against the approved story scope using linked acceptance criteria and verified PR evidence. A title, story mention or branch match alone is insufficient. Flag partial or unverified scope for human review.
- [ ] Classify verified complete merges as delivered. Classify remaining stories with positive running, claim or open-PR evidence as live, retaining any ambiguity flag. Classify a story as failed-or-stranded only with terminal or abandoned job evidence and independently verified absence of live claims, open PRs, merged candidates and recoverable branch work. Treat all other cases as unknown. Propose `done` for delivered and `ready` for failed-or-stranded. Sort decisions and evidence by stable identifiers.
- [ ] Rerun `pytest -q tests/test_story_reconcile.py` offline and commit the collector and classifier with passing tests.

### Task 2 — Add report and guarded apply

**Files:** Modify `synlynk/cli.py`, `synlynk/story_reconcile.py` and the story API in `synlynk/db.py`. Extend `tests/test_story_reconcile.py` and create `tests/test_cli_story_reconcile.py`.

**Interfaces:** Add `reconcile_stories(*, apply: bool = False, recorder=None) -> ReconcileReport`. Register `synlynk story reconcile [--apply]` under the existing story parser.

- [ ] Test all four counts including zero buckets, proposed changes and review reasons, stable output under reordered input, no story writes by default, evidence-bearing apply, failed transitions, stale snapshots, competing claims and duplicate apply. Assert both the final state and ledger events.
- [ ] Run `pytest -q tests/test_story_reconcile.py tests/test_cli_story_reconcile.py` offline for the red gate.
- [ ] Print counts and stable per-story proposals and human-review reasons. On explicit apply, refresh evidence before each proposed move. Use the existing story API with a conditional transition from `in_progress` that checks for a competing claim or newer work. Extend the story API with a backward-compatible guard if needed. Keep update, lease handling and transition receipt consistent across failures and retries. Abort the affected move when evidence changes or the audit path is unavailable.
- [ ] Use the existing sweep recorder for CLI apply and accept the caller's recorder for TPM. Record story, previous and proposed statuses, sanitized reason, supporting job/branch/PR identifiers and outcome. Use a stable transition key and preserve enough durable evidence to recover an interrupted audit without reapplying the transition. Surface skipped and failed moves separately from applied moves.
- [ ] Run `pytest -q tests/test_story_reconcile.py tests/test_cli_story_reconcile.py tests/test_story_lifecycle.py tests/test_mark_story_done_after_merge.py` offline and commit on success.

### Task 3 — Wire TPM observation into the wake cycle

**Files:** Modify `synlynk/tpm_sweep.py`, `.synlynk/charters/tpm.json` and the TPM wake-cycle SOP in `docs/superpowers/specs/2026-10-13-finalize-workspace-agent-charters-design.md`. Extend `tests/test_tpm_sweep.py` and `tests/test_tpm_l1_advisory.py`.

- [ ] Test one reconciliation report per wake including advisory-only wakes, forwarded counts and review flags, zero story mutations and continued sweep operation when reconciliation evidence is unavailable.
- [ ] Run `pytest -q tests/test_tpm_sweep.py tests/test_tpm_l1_advisory.py` offline for the red gate.
- [ ] Run the shared reconciliation service once with `apply=False` in the common recorded wake path, before the autonomy-level branch. Add its report to the sweep summary and share the recorder without increasing story transition effect counts. Expose missing evidence and ambiguous scope through the existing human-review reporting path.
- [ ] Add reconciliation ownership, evidence requirements, ledger fields and review responsibilities to the TPM charter and wake-cycle SOP. Document the progression from observation to guarded explicit apply. Require a human rollout decision before any automatic apply and document reverting to report-only operation.
- [ ] Run the combined offline gate and commit the wiring and docs on success.

  ```sh
  pytest -q tests/test_story_reconcile.py tests/test_cli_story_reconcile.py \
    tests/test_story_lifecycle.py tests/test_mark_story_done_after_merge.py \
    tests/test_tpm_sweep.py tests/test_tpm_l1_advisory.py
  ```

### Task 4 — Publish the plan and decision record

**Files:** This plan, including the decision record below. This publication task can be completed before Tasks 1–3 begin.

- [ ] Verify the plan against the owner approval and run `git diff --check` on the staged plan using `git diff --cached --check`. The docs-only publication changes no pytest files. The offline test gates above apply to implementation.
- [ ] Commit the plan on the dispatch branch with `Co-Authored-By: Codex <noreply@openai.com>`. Open one docs PR with `gh pr create` and include the decision, verification and rollout impact in its body.
- [ ] Verify the PR with `gh pr view` and link it from #6489 using `gh issue comment`. Record both write exit codes and leave the PR open for review.

## Decision Record — #6489

On 2027-01-02 the owner approved Approach B. Manual reconciliation had found stories whose board status lagged behind merged work and other stories whose terminal jobs left them stranded. Approach B pairs the TPM charter and SOP duty with a deterministic command so each sweep reports against delivery evidence and leaves an audit trail. The initial sweep observes. Explicit apply can close fully evidenced delivery or requeue independently verified failed or stranded work. Ambiguous and partial delivery stays with human review.
