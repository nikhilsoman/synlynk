<!-- generated - source of truth is state.db -->
---
decision_id: dec-c1910819
topic: "Approve docs/superpowers/specs/2026-12-16-archive-lookup-design.md (gh:#5922): queryable archive of pruned worktree work with schema v2, archive lookup/backfill/recover commands, and an advisory dispatch preflight hint"
date: 2026-12-16
panel: [claude, codex, muse]
status: approved
---

## Topic
Approve docs/superpowers/specs/2026-12-16-archive-lookup-design.md (gh:#5922): queryable archive of pruned worktree work with schema v2, archive lookup/backfill/recover commands, and an advisory dispatch preflight hint

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Analysis**

The spec is well scoped. It solves a real problem: about 100 archived patches hold commits that exist nowhere else, and today only a human reading the manifest can find them. The design is additive. It is advisory, read-only against `state.db`, and rolls out in small PRs. Nothing changes dispatch behaviour until step 3, and that step ships behind a flag that defaults to `off`.

**Strengths**
- Append-only archive sets and an idempotent backfill are safe.
- Recording `unlinked` instead of guessing a link keeps the data honest.
- Preflight calls the library function, not the CLI, and has a 2-second timeout. That keeps dispatch latency bounded.
- The hint needs a story or goal match, or at least two overlapping files. That limits noise.
- Logging the hint in the job record lets a reviewer check whether the agent saw prior work. That gives you a way to measure whether the feature pays off.

**Concerns to fix before or during implementation**
1. **Link coverage is the main risk.** Shard databases leave `cost_entries` coverage partial. If most of the 139 entries end up `unlinked`, the story and goal match path does almost nothing and the hint rests on the file-overlap heuristic alone. Rollout step 4 already gates the hint on a coverage report. I'd make that gate a stated threshold, for example "enable `observe` only if at least X% of entries are linked or the path-only precision has been spot-checked".
2. **The file source for the hint is weak.** "File paths named by the story's plan or task text" depends on parsing free text. Specify the extraction rule, or the hint will vary from story to story.
3. **`--check` cost.** Running `git apply --3way --check` in a throwaway worktree for 100+ entries is slow, and the preflight uses it too. State that preflight runs it only on the top 3 matches and only inside the timeout. Otherwise `clean` in the example output is unsupported.
4. **The `superseded` rule is fuzzy.** A later merged PR touching the same files with the same story does not prove the archived work was absorbed. Default to operator-set. Suggest it automatically if you want, but don't set it automatically.
5. **Cost reporting.** `spent_cost_usd` in the hint will encourage agents to recover work. Recovered patches should still count in cost accounting as new work, but I would not charge the original spend again.

**Answers to the open questions**
- Threshold: keep 2 files, but exclude a denylist of common files (README, lockfiles, taxonomy). Path-only matches should print a weaker hint.
- `superseded`: operator-set at first.
- Budget: recovered patches don't count against the budget, which treats the original spend as sunk.

**Position**

Approve with amendments. The design is sound, low-risk and reversible. Before merging, I'd add a numeric coverage gate for step 4, a defined path-extraction rule, and a cap on `--check` in preflight. I'd also make `superseded` operator-set. These are small spec edits, not reasons to delay. The step 1 PR can start once they are in.

### codex
[model=default; version=codex-cli 0.174.0]

The archive is worth making queryable. The December 16 manifest records 139 worktrees, including 106 in the class with commits and no PR. Stable archive IDs and lookup by story, goal, path, or job would make that work discoverable even when historical telemetry is incomplete. The staged rollout gives operators a chance to measure link coverage and verify recovery before enabling dispatch hints. [Proposed design](docs/superpowers/specs/2026-12-16-archive-lookup-design.md) · [Archive README](docs/archive/worktree-triage-2026-12/README.md)

The prune rule needs an explicit correction. The archive README requires a merged archive PR and confirmation that the story is done or superseded by a merged PR. The spec restates the rule as merge plus patch presence on `origin/main`, dropping the story condition. Preserve that condition and the existing owner approval gate. The spec also calls manifests append-only while defining in-place backfill and status updates. Define which metadata may change, where recovery status becomes authoritative across worktrees, and what happens if patch application succeeds but recording recovery fails. Test conflict cleanup and retry behavior. [Archive README](docs/archive/worktree-triage-2026-12/README.md) · [Proposed design](docs/superpowers/specs/2026-12-16-archive-lookup-design.md)

Keep explicit CLI filters conjunctive and give preflight its own predicate: story match, goal match, or at least two distinct overlapping paths. Start with that threshold in observe mode. Use metadata-only matching on a hard deadline and omit the sample’s `clean` label unless an applicability check actually ran. Reserve `superseded` for operator confirmation, since shared files and story IDs cannot establish that a merged PR incorporated the archived work. Treat historical spend as sunk cost and charge any new recovery work to the current job.

**My vote is revise before approval.** I support schema v2, the three archive commands, and a default-off advisory hint. Preserve the prune safeguards and make recovery state and preflight behavior unambiguous before approving #5922 for implementation.

### muse
[model=default; version=Muse Code 1.5.0 (1.5.0-R11039.1)]

Analysis of `docs/superpowers/specs/2026-12-16-archive-lookup-design.md` (gh:#5922):

**Problem framing is strong.** 138 worktrees pruned on 2026-12-16 with ~100 unique commits now only discoverable via manual manifest reading is a clear sunk-cost risk. Making the archive queryable by story/goal/path rather than blocking dispatch or auto-applying patches is the right advisory boundary.

**Design quality is high.** Schema v2 is additive and append-only, which preserves the v1 invariant that prunes never rewrite history. Replacing the capped `dirty_files` with a complete `files` list parsed from patch headers fixes matching for large changes. Backfill resolution order (`cost_entries` > branch name > PR) is well-ordered, idempotent, and correctly records `unlinked` instead of guessing — honest about partial `cost_entries` coverage due to shards. The lookup CLI (`--story/--goal/--path/--job` with AND semantics, `--json` stable contract, `--check` via `git apply --3way --check` in a detached worktree) separates human and machine consumers cleanly. Preflight hint integration is appropriately constrained: at most 3 lines, requires story/goal equality or >=2 file overlaps to suppress README noise, 2s timeout with silent fallback, and logging to the job record for audit.

**Risks are bounded but need tightening.** Reading every `docs/archive/*/manifest.json` will scale linearly; acceptable now but needs a note on pagination/caching later. `status: superseded/recovered` implies a lifecycle; auto-setting `superseded` from merged PRs could be brittle — operator-only initially is safer. `recover` marking via follow-up commit creates manifest churn that needs conflict handling. The 2-file threshold remains arbitrary.

**Tests and rollout are exemplary.** Fixture coverage for linked/unlinked/superseded/recovered, patch parsing with renames/binary, check states, and preflight negative cases is thorough. Four-step rollout keeping dispatch untouched until step 3 and defaulting `archive.hint` to `off` then `observe` de-risks deployment.

**Position: I vote to APPROVE**, conditional on resolving open questions as: threshold requires story/goal link or >=2 files, `superseded` operator-only for now, and recovered reuse stays free of budget.

## Synthesis
Synthesis of the three panel inputs on the archive-lookup spec (gh:#5922):

**Where they agree (all three):**
- The problem is real. About 100 archived patches hold commits that exist nowhere else, and only a human reading the manifest can find them today.
- Schema v2, the lookup/backfill/recover commands, and a default-`off` advisory preflight hint are the right shape. The rollout is staged and dispatch is untouched until step 3.
- The preflight hint should fire only on a story match, a goal match, or at least 2 overlapping files. Explicit CLI filters stay conjunctive (AND).
- `superseded` is operator-set only. Shared files and story IDs can't prove that a merged PR absorbed the archived work.
- Historical spend is sunk cost. Recovered patches don't count against the budget, and any new recovery work is charged to the current job.

**Concerns to resolve (claude and codex raised them; muse partly):**
1. **Link coverage.** Shard databases leave `cost_entries` coverage partial. The step-4 gate should have a numeric threshold, or a spot-check of path-only precision. Without one, the story/goal path may do almost nothing.
2. **Preflight cost and honesty.** Preflight uses metadata-only matching under the 2s deadline. It runs `--check` on at most the top 3 matches, and only inside the timeout. The example output must not show `clean` unless an applicability check actually ran.
3. **Path extraction.** The spec must define how file paths are taken from story plan or task text, and add a denylist of noisy files (README, lockfiles, taxonomy). Path-only matches get a weaker hint.
4. **Prune safeguards (codex).** The spec restates the archive README's prune rule without its story-done-or-superseded condition. It must keep that condition and the owner approval gate.
5. **Recovery state (codex).** The spec calls manifests append-only but defines in-place backfill and status updates. It must say which fields may change. It must say where recovery status is authoritative across worktrees. It must say what happens if the patch applies but recording the recovery fails. It also needs tests for conflict cleanup and retry.
6. **Scale (muse).** Reading every manifest scales linearly. This is fine now, but add a note on caching or pagination for later.

Votes were: claude approve-with-amendments, codex revise-before-approval, muse approve-conditional. All three want the same amendments, and none of them are architectural. The disagreement is about whether to approve before or after the spec edits land. Codex's two items (the dropped prune condition and the append-only contradiction) are real spec defects. They are cheap to fix, and fixing them first costs one small commit.

Decision: Approve gh:#5922 conditionally. Amend the spec in this branch before the step-1 PR (schema v2 and backfill) starts, and do not approve it as written. The amendments are:
- keep the archive README's prune safeguards and the owner approval gate;
- define which manifest fields are mutable, where recovery status is authoritative, and how a failed recovery write is handled and tested;
- set a numeric link-coverage gate for step 4;
- specify the path-extraction rule and the file denylist;
- cap `--check` at the top 3 matches inside the 2s timeout, and never print `clean` unless the check ran;
- make `superseded` operator-set only;
- treat spend as sunk cost and charge recovery work to the current job.

The `archive.hint` flag stays default `off` and moves to `observe` only after the coverage gate passes. I will make the spec edits and commit them to `docs/archive-lookup-spec` once you confirm.

## Decision
Decision: Approve gh:#5922 conditionally. Amend the spec in this branch before the step-1 PR (schema v2 and backfill) starts, and do not approve it as written. The amendments are:

> Signatures: see 2026-12-16-approve-docs-superpowers-specs-2026-12-1-2.json
