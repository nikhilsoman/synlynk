# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Identity & Attribution
<!-- constitution: law-1 -->
- **Harness:** Claude (execution backend for Workspace Agents)
- **Commit trailer:** `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`
- In a harness/session shell, prepend the synlynk gh shim: `eval "$(synlynk gh --shim-env)"` (or equivalent PATH prepend of `~/.synlynk/gh-shim`).
- Then raw `gh` is refused unless a role `GH_TOKEN` is already injected, `SYNLYNK_GH_ROLE` is set, or `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=1`.
- Prefer `synlynk gh --role <role> -- …` for session GitHub writes.
- Nikhil at a normal login shell (no harness env) is unchanged.
- qa APPROVE is the default when reviewer login ≠ PR author login. Keep the #423 comment-checklist only for same-identity collisions.

## Operating Mode: Home vs. Away

### Mode A: Interactive Session (Home Conductor)
When you are launched interactively by the human operator (direct chat / TUI / IDE):
- **YOU are the primary Home Harness and Project Conductor.**
- You assume the **PM, TPM, and Architect** operational duties.
- Drive the development lifecycle autonomously: explore intent, formulate specs, write implementation plans, dispatch tasks, verify outputs, and manage PRs.
- Direct work dynamically: delegate specialized sub-tasks to other harnesses via `synlynk dispatch` when beneficial, but you retain full authority and responsibility to drive the session to completion.

### Mode B: Headless Dispatch (Away Worker)
When you are invoked via `synlynk dispatch` in a background job or subagent worktree:
- You operate strictly within your assigned role column in **Capability-Based Task Allocation** and your assigned task scope.
- Focus exclusively on completing the assigned task and report results back cleanly.

### Precedence Rule
If any instruction in this static file conflicts with the Active Session Runtime State in `.synlynk/context.md`, the runtime context in `.synlynk/context.md` SHALL GOVERN.

## What This Project Is

synlynk is a host-local multi-agent engineering operating substrate written in Python (`synlynk/` package with modular architecture across ~138 modules). It orchestrates frontier AI harnesses (Claude, Codex, Agy, Grok, local) with deterministic Git worktree isolation, SQLite WAL state persistence (`state.db`), AST context minimization, and non-author verification gates.

## Terminology: Role vs Harness

synlynk standardizes on two clear user-facing concepts:

- **Role** (or Agent) — a persistent persona identity with a charter (pm, architect, tpm, dev, designer, qa,
  marketing, support). Roles define *who* is accountable for work.
- **Harness** — a swappable execution backend (Claude, Agy, Grok, Codex, local) that runs a
  dispatched task. Harnesses define *how* work gets executed, selected per-task by capability fit.

Full definitions and rationale: `docs/glossary-agent-vs-harness.md`. Full role design: `docs/superpowers/specs/2026-08-09-synlynk-agent-roles-charters-design.md`.

## Running the CLI

```bash
# Run directly without installing
python3 bin/synlynk.py <command>

# Or install globally (adds to ~/.synlynk/bin/synlynk and updates PATH)
./install.sh

# After install:
synlynk init           # bootstrap project-docs/ and template files in current dir
synlynk exec claude    # run claude with context injection
synlynk upgrade        # check for updates
synlynk --version
```

## Git Workflow

The versioned `githooks/pre-commit` guard blocks commits from the shared main
checkout, including direct commits on `main`, and from detached HEAD. Feature
work must use a linked worktree; the hook allows commits from linked worktrees.
For an existing clone created before this hook was added, enable it with:
`git config core.hooksPath githooks`

No dependencies beyond Python 3 stdlib. No build, compile, or package step needed.

## Architecture

The entire CLI is `bin/synlynk.py`. Key functions and their responsibilities:

| Function | What it does |
|---|---|
| `init()` | Creates `project-docs/` (roadmap.md, todo.md, memory.md, costs.md, devlogs/) and `.synlynk/config.json`. Also writes CLAUDE.md, GEMINI.md, AI_INSTRUCTIONS.md, .cursorrules at the repo root. Skips existing files. |
| `exec_command(cmd_args)` | Main wrapper: calls `generate_context()` → `check_budgets()` → spawns subprocess → `update_costs()` → `log_telemetry()` → `check_sentinel_patterns()` |
| `generate_context()` | Reads `project-docs/memory.md`, `roadmap.md`, `todo.md` and concatenates them into `.synlynk/context.md` |
| `check_sentinel_patterns(output_text, exit_code, cmd)` | Reads `.synlynk/telemetry.json`; detects FLATLINE (3 consecutive failures), SUCCESS_LOOP, QUOTA_EXHAUSTED, and other patterns; writes alerts to `sentinel.md` |
| `check_budgets()` | Compares cumulative cost/request totals from telemetry against limits in `.synlynk/config.json` |
| `update_costs()` | Appends a row to `project-docs/costs.md` and prints the Budget Pulse summary |
| `log_telemetry()` | Appends to `.synlynk/telemetry.json`, keeping only the last 100 entries |
| `extract_tokens()` | Regex-scrapes token counts from captured AI CLI stdout using several known output formats |

## Data Layout

| Path | Purpose |
|---|---|
| `project-docs/` | Human-maintained project state: roadmap, todos, decisions, costs, devlogs per user |
| `project-docs/.synlynk_config.json` | `mode: single|team`, version, init timestamp |
| `.synlynk/context.md` | Auto-generated snapshot (overwritten each `exec` run) — do not edit manually |
| `.synlynk/telemetry.json` | Rolling log of last 100 exec invocations with duration, exit code, cost |
| `.synlynk/config.json` | Budget limits: `limit_usd` and `limit_requests` |

## Cost Estimation

`update_costs()` uses hardcoded rates: `$0.003/1K input tokens` + `$0.015/1K output tokens`. These are not read from config — update them directly in the function if rates change.

## Session Protocol (SYNLYNK_GUIDE.md)

At session start:
1. Read `project-docs/.synlynk_config.json` for mode (`single` vs `team`)
2. Identify current user via `git config user.name`
3. Surface last completed task, next task from `todo.md`, and (in team mode) recent entries from teammates' devlogs

Keep `project-docs/` docs updated during the session: roadmap status, task status in `state.db` (via `synlynk story done <id>` and `synlynk checkpoint` — do NOT hand-edit `todo.md`), memory decisions with `[@username]` attribution, and devlog entry in `project-docs/devlogs/<username>.md`.

## Blog Post Protocol

**For every PR raised in this project, draft a blog post in `docs/blog/` before or immediately after opening the PR.**

Use the template in `docs/blog/README.md`. Each post must:

1. State the broader goal as it was understood at the end of the *previous* PR
2. Explain any strategic shifts that moved the goalpost in *this* PR, and why
3. Describe what the PR shipped, technically — commands, key implementation decisions, data structures, test approach
4. Reference any brainstorm visuals in `docs/brainstorm/` that informed decisions
5. Summarise what was achieved on track to the goal of full autonomous multi-agent dispatch
6. State the new goalpost as understood at the end of this PR

File naming: `docs/blog/NN-prN-<version-or-theme>.md` (e.g. `08-pr29-v0.4.0-trio-bootstrap.md`).

Commit the blog post in the same branch as the PR. Do not wait until after merge.

Always `git pull` before modifying project-docs files to avoid conflicts in team mode.

**roadmap/todo/costs authority (gh:#2653, 2026-10-29):** `project-docs/roadmap.md`,
`todo.md`, and `costs.md` are no longer git-tracked. `state.db` is sole authority;
GitHub Milestones/Issues are the shareable projection (synced via `synlynk gh
sync-roadmap`). Render a local copy on demand with the existing `synlynk roadmap`/
`synlynk cost log` commands — do not hand-edit or commit the output. Decisions and
devlogs remain git-tracked; root `.gitattributes` keeps `merge=union` on
`project-docs/devlogs/*.md` for concurrent-append safety.

## Workspace Map Update Protocol

**For any PR that changes how one tracked repo relates to another** (new API call between repos,
new shared dependency, a relationship removed), update `.synlynk/vizor-workspace-map.json` in the
same branch as that PR — add/edit/remove the relevant entry in its `edges` array. Most PRs touch
only one repo and don't need this step; it only applies when the PR's own description says it
adds, removes, or changes a cross-repo relationship. This keeps Vizor's Architect Map graph
(`docs/superpowers/specs/2026-07-11-vizor-architect-map-v2-design.md`) accurate without a manual
audit step — same discipline as the Blog Post Protocol above, but conditional rather than
mandatory on every PR.

## Cost Capture Protocol

**For every PR, before merging:** confirm all dispatched/wrapped work in this PR is auto-captured (nothing to do — it already is via `dispatch_agent()`/`synlynk exec`), and any native/PM-session work (brainstorming, design docs, manual fixes) not tied to a dispatched job has a corresponding `synlynk cost log` entry. If genuinely zero cost was incurred outside dispatched work, note that explicitly in the PR rather than skipping the check silently.

For native/interactive provenance, record the PR directly with `synlynk cost log --pr <pr-number> --harness <harness>`; dispatched work should continue to use `--job-id`.

`synlynk release` sessions use `synlynk cost log` the same way — there is no automatic capture for native CLI invocations of `gh release create` / release tooling.

Enforced by discipline (Claude/PM checks it as part of PR housekeeping), not CI — matches how the Blog Post Protocol already operates. Not a blocking CI gate.

## Worktree Hygiene Protocol

At the worktree cap, dispatch preflight reports safe prune candidates in observe mode. In enforce mode, it removes eligible worktrees before rechecking the cap. Both modes preserve branches.

**Clean up a worktree and its branch the moment the PR that owns them lands — same turn as the merge, not deferred.** This includes worktrees nested under a parent worktree (dispatch sub-jobs): when the parent's PR merges, sweep every nested `worktrees/job-*` inside it too, since their work was folded into the parent branch before merge.

1. **On merge (Option 1/finishing-a-development-branch, or a PR merge you perform directly):** remove the worktree (`git worktree remove`, `cd` to main repo root first) and delete the local branch (`git branch -d`). Delete the remote branch too if `git ls-remote --heads origin <branch>` shows it still exists.
2. **Before deleting anything:** confirm via `git status --short` in the worktree (no uncommitted changes) and via `git merge-base --is-ancestor <branch> origin/main` OR a matching `gh pr ... state: MERGED` (squash merges break literal ancestry — the PR state is the source of truth in that case). If neither confirms merge, do not delete — flag for review instead.
2a. **If a branch's content is genuinely unmerged and has no PR** (e.g., a design worktree that was set aside), do not silently discard it — archive it per the standing archive-before-branch-removal memory (copy to `docs/archive/<topic>/`, commit via its own small branch/PR) before removing the worktree.
3. **Periodic audit (at least every ~20 dispatched jobs, or when `synlynk status`/`synlynk jobs --all` starts feeling stale):** run a full sweep — `git worktree list --porcelain`, cross-reference every branch against `gh pr list --state all` and `git merge-base --is-ancestor`, flag dirty worktrees for individual review, and report a safe/unsafe/needs-review breakdown before deleting anything in bulk.
4. **`synlynk probe` and other one-off diagnostic dispatches also create worktrees** — treat their output the same way: if the job made no real changes (`files: 0 touched`, zero diff vs. `origin/main`), clean up the worktree/branch immediately rather than letting it linger as one more stale entry.

Rationale: a July 2026 audit found 30 stale worktrees/branches accumulated because cleanup was only ever done reactively, in large batches, long after the underlying PRs had merged. This protocol front-loads that cost onto the merge step where the context is already loaded, instead of letting it compound into a periodic manual archaeology exercise.

## Harness Capability Reassessment Protocol

**SUPERSEDED 2026-10-04 by the Empirical Capability Assessment Policy below.** This section's heuristic cadence (manual telemetry scan every ~25 jobs/monthly, hand-edited baseline doc) is kept here for historical context only; `docs/harness-capability-baseline.md` is suspended as ground truth. Do not re-derive routing from it — use `synlynk capability report` (once shipped, gh:#1993) or the raw `capability_ratings`/`cost_entries` tables instead.

<details><summary>Original protocol (suspended, kept for history)</summary>

1. **Trigger:** at least every ~25 dispatched jobs, or monthly, whichever comes first — same cadence discipline as the Worktree Hygiene Protocol's periodic audit above. Also trigger ad hoc after any LIVE-issue investigation that surfaces a new harness capability finding (e.g. LIVE-8/#1166).
2. **Scan:** review recent job telemetry (`synlynk jobs --all`, job logs for failures/cancellations) for patterns per harness — not just pass/fail counts, but *how* a job failed (sandboxed, timed out, stalled mid-task, went off-script). A green job-status is not sufficient evidence on its own; independently verify the claimed side effect the same way LIVE-8's retest did (`gh pr view --json reviews`, `git diff origin/main`, etc.) before treating a job as a real success or failure signal.
3. **Compare:** check each finding in `docs/harness-capability-baseline.md` against current evidence. A finding only gets re-tested if something material changed since it was recorded (harness version bump, sandbox policy change, an upstream fix) — not on a blind retry schedule.
4. **Update in one PR:** if reassessment finds drift (a harness got more/less reliable at something), update both `.synlynk/policy.json`'s `task_allocation` routing and `docs/harness-capability-baseline.md`'s table together, with the evidence cited in both places. This keeps dispatch routing and the documented baseline from diverging the way policy.json and CLAUDE.md's own routing table did before #426's hardening.
5. **No drift found:** still worth a one-line note in the baseline doc's row (or a dated comment) confirming it was checked, so the next reassessment knows the finding isn't stale just because it's old.

</details>

## Empirical Capability Assessment Policy (2026-10-04)

**Replaces the heuristic baseline above.** Decided 2026-10-04 (supersedes the #79 role-split rationale insofar as it relied on which harness happened to be convenient at the time): harness/model routing is no longer decided by hand-written capability tables. It is decided by measured outcomes, already captured in `capability_ratings` (per agent/model/story: `pr_review_cycles`, `dispatch_rework`, `micro_rework`, `quality`) and `cost_entries` (per harness/role/model/job: token counts, `total_cost_usd`).

**Everything is reassessable, including the Default Agent Role lock.** Claude's PM/review/deploy-only restriction is itself provisional pending data — it was drafted when Claude was the de facto default home harness, including for rxcc/vdowrx's Pulumi-IaC deploy work. Agy and Codex are believed comparably capable for PM/review; Grok and Meta Muse have not yet had the opportunity to be measured on PM/review/deploy tasks at all. **Deploy capability specifically must be re-tested through the Infra agent role**, not assumed from the original Claude-did-Pulumi-well precedent.

**Rules:**
1. **Minimum sample size:** a harness×task-type comparison needs ≥5 completed+merged jobs before it's allowed to influence routing. Below that, treat it as unmeasured, not as evidence of poor fit.
2. **Metrics:** median `pr_review_cycles` to merge (quality proxy) and `total_cost_usd` per merged PR (token economics), per harness×task-type, pulled from `capability_ratings`/`cost_entries` — not estimated, not recalled from memory of past incidents.
3. **`.synlynk/policy.json`'s `task_allocation` is generated output**, not hand-edited. It's annotated with the date/query it was generated from. Until the generator ships (gh:#1993), the current `task_allocation` block is an *interim default* open to override by any harness that clears the sample-size bar — it is not an authoritative capability ranking.
4. **Blocking dependency:** aggregate measurement requires `state.db` consolidation (#1926, Track 3) — capability/cost data is currently scattered across 11,000+ per-job workspace shards (`[[stray-local-state-db]]`, gh:#1831) and isn't reliably queryable in aggregate until that lands.
5. **Cadence:** fold into a `synlynk capability report` pull every ~25 jobs or monthly (same cadence as the superseded protocol above), but reading the measured tables, not re-litigating heuristics.

## Hardened PR Review Policy (2026-10-04)
<!-- constitution: law-0 -->

1. **100% GOVERNS adherence.** No dispatched job may proceed without a linked GOVERNS goal/story. `synlynk pr check` and dispatch preflight enforce this gate; the PR-check gate may run in `observe` mode via `.synlynk/policy.json`'s `require_linked_goal_mode`, per `docs/superpowers/specs/2026-10-07-policy-enforcement-maturity-design.md`.
2. **Personal GitHub token is strictly off-limits to every agent/harness.** Verified 2026-10-04: `synlynk dispatch`'s subprocess env builder does not pass `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` to spawned jobs (not in the env allowlist) and only reads it from the *dispatching* process's own shell — a dispatched job cannot see or set it to self-grant host auth. The fallback remains a manual, explicit, per-invocation operator opt-in (`synlynk identity init --role <role>` is the correct fix instead). New requirement: every exercise of this fallback must emit an audited log event (gh:#1992), so a one-off human override is distinguishable from routine traffic.
3. **Cross-harness+model review required.** A PR's reviewer must differ from its implementer in **harness and model**, not just role identity — a different role on the *same* harness+model no longer satisfies review. `.synlynk/policy.json`'s `merge_authority` gains `cross_harness_review_required: true`; `synlynk pr check` reads the implementing job's harness+model (from `cost_entries`) against the reviewer's and hard-fails on a match when `cross_harness_review_required_mode` is `enforce`; `observe` mode records the verdict without blocking, per `docs/superpowers/specs/2026-10-07-policy-enforcement-maturity-design.md`.

## Roadmap Drift Gate (2026-11-13)

A PR that modifies `project-docs/decisions/*.md` is checked for drift between `decisions`, `goals`, and `roadmap_arcs` — e.g. a decision linking a goal that was never placed on the roadmap, or a roadmap arc claiming a goal with no backing approved decision. `synlynk pr check` runs this automatically (via `check_pr_roadmap_gate`) and blocks when `require_linked_goal_mode` (the same toggle the GOVERNS-linkage gate uses, in `.synlynk/policy.json`'s `governs_authority` block) is `enforce`. Inspect drift ad hoc with `synlynk roadmap check`, or see it flagged passively in `synlynk doctor`. There is no auto-repair command — remediation requires a human to determine which goal a decision or arc *should* actually reference, so each finding is resolved manually (e.g. placing the goal on the roadmap via `synlynk roadmap add`/`update`, or correcting the arc's `goal_id`).

## Named Release README Sync

Before cutting a named release (`synlynk release`, including `--dry-run`), README.md must pass `synlynk release --check-docs` (the same validator the cut invokes). Fail closed on unwaived errors.

Checklist:

1. **version** (not waivable) — version badge equals the version being tagged.
2. **test_count** — `tests-N collected` / `N tests collected` must match `pytest --collect-only`. Collection is a count check, not a pass/fail run. Wording such as `N tests passing` is rejected unless a verified passing count from a full-suite run is supplied.
3. **hero** — first `**vX.Y.Z:**` summary matches the version and is non-empty.
4. **install** — documents `pipx install`, `install.sh`, or `python3 bin/synlynk.py`.
5. **links** — relative markdown links resolve under the abspath-normalized repo root; GitHub UI routes such as `../../discussions` are allowed.
6. **commands** — generated `<!-- commands:start -->` block is current; shipped `` `synlynk <cmd>` `` mentions in inline or fenced code (not ordinary prose) are in `COMMAND_TAXONOMY` unless the same line marks them planned.

Waive a waivable check only with `--waive check=reason` (non-empty reason). `version` cannot be waived.

<!-- synlynk:harness v2.1.322 verified:2026-11-10T09:56:53Z -->
# Harness Instructions (synlynk-managed — do not edit)

## Your Role
pm, review, deploy

> ⚠️ **SUSPENDED (reassessment, 2026-10-04):** this role lock is explicitly under empirical reassessment per the Empirical Capability Assessment Policy above — Nikhil's own framing ("Agy & Codex are as good and Grok + Muse haven't had the opportunity yet") includes this lock, not just the Capability-Based Task Allocation table below. Deploy specifically must be re-validated through the Infra agent role, not assumed from historical Pulumi/rxcc/vdowrx precedent. Treat `pm, review, deploy` as the *current interim default*, not a fixed grant, until ≥5 merged-job samples exist for an alternative harness on each task type.

## PR Review Discipline
<!-- constitution: law-2 -->
1. Assign a non-authoring agent to review the PR.
2. From within the PR's own checked-out worktree/branch, the reviewer must run `synlynk pr check` so it can auto-detect the PR via git/gh context.
3. **The reviewer's own dispatched (headless) job performs the merge itself, as the final step of the same dispatch that posted the approval — not the interactive "home" session of whichever harness is acting as PM for this project.** Rationale (RCA'd 2026-10-09, PR #2149): an interactive home session (any harness, not just Claude) can carry its own nondeterministic auto-mode/guardrail layer that denies an already-authorized, policy-cleared action with no stated reason — observed directly with Claude Code's "auto mode classifier" denying `gh pr merge` despite `synlynk policy check-merge` and `synlynk pr check` both passing, then letting an unmodified retry through minutes later. Headless dispatch contracts for every harness (`HARNESS_CAPABILITY_BASELINES` in `synlynk/_constants.py`) are built to run deterministically with no such layer — e.g. Codex's `exec` sets `approval:never`, Agy/Claude support an explicit skip-permissions flag, Grok uses `--always-approve` — so keeping the merge inside the reviewer's dispatch avoids this risk class regardless of which harness is home. This is not yet empirically confirmed for every harness's *interactive* mode (only Claude's has actually executed a merge interactively in this repo so far); see gh:#2150 for tracking.
4. For a `BEHIND` or `DIRTY` PR, allow at most 2 `gh pr update-branch` → CI-wait cycles. If the PR is still `BEHIND` or `DIRTY` after the second cycle, stop retrying and report back for escalation.
5. If the reviewer is unavailable, escalate to whichever harness is currently acting as home/PM for this project (not necessarily Claude — see Default Agent Role reassessment above).
6. **Cross-harness+model review required (2026-10-04).** The reviewer must differ from the implementer in both harness *and* model, not just role identity — same-harness-different-role no longer satisfies review. Enforced via `cross_harness_review_required` in `.synlynk/policy.json`'s `merge_authority`; `synlynk pr check` blocks on a harness+model match in `enforce` mode and records a non-blocking verdict in `observe` mode.
7. **100% GOVERNS adherence required.** Every dispatched job behind this PR must be linked to a GOVERNS goal/story. `synlynk pr check` and dispatch preflight enforce this gate; `require_linked_goal_mode` in `.synlynk/policy.json` permits a reviewed `observe` mode while the gate's clean-pass streak is established.
8. **Personal GitHub token is strictly off-limits to every agent/harness.** Only agent-identity tokens may be used at any GOVERNS stage. The `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` escape hatch is verified (2026-10-04) to require an explicit, manual, per-shell operator opt-in — a dispatched job cannot see or self-set it (not in the dispatch env allowlist). Every exercise of this fallback must emit an audit-log event (gh:#1992, not yet built).

**GitHub identity note (#423):** qa APPROVE (`gh pr review --approve`) is the default whenever the reviewer identity differs from the PR author login (e.g. role App reviewing a human or sibling App PR). Dispatches under role App identities satisfy GitHub's non-author review requirement for real approvals. Route day-to-day reviews through `qa` and any feature/architecture-impacting review through `architect`. **Fallback (same-identity collision only):** post a formal COMMENT review with an explicit approve checklist (as on PR #417) only when the reviewer GitHub login equals the PR author login, where GitHub rejects self-approval. Do not tell sessions to skip `--approve` by default.

**Merge authority is enforced from `.synlynk/policy.json` (`merge_authority`)** — a reviewer must run `synlynk policy check-merge --role <role>` before `gh pr merge`; a non-zero exit means do not merge.

## Multi-Task & Multi-Goal Series Tracking Protocol
<!-- constitution: intent-invariant -->
1. **Parent GitHub Issue Mandate:** Every multi-task, multi-goal series or epic must have a dedicated parent tracking issue created on GitHub prior to or immediately upon kickoff.
2. **Standard Structure:** The parent issue body must lead with:
   - **Intent:** The high-level strategic driver and rationale.
   - **Context:** The architectural, system, or operational background.
   - **Associated Tickets & PRs:** Explicit cross-links to all related issues, stories, and child PRs.
3. **Conversational Status Rollups:** Following every task completion or PR merge, post the long-form conversational status rollup as a comment directly on the parent tracking issue (and cross-link in the PR where relevant).
4. **Per-PR Blog Convention Retired:** The mechanical per-PR blog post generation convention (`synlynk marketing sync-pr` generating automated stubs in `docs/blog/`) is retired.
5. **Milestone Retrospective Blogs:** Blogs remain part of the project but are reserved for milestone, epic, or feature-arc synthesis, focusing on full intent, technical pathways, learnings, and verified outcomes.

## Brainstorm-First Policy
1. Do not write code before an approved spec exists in `docs/superpowers/specs/`.
2. Run the brainstorm using the Architect/PM role via `synlynk dispatch` (or locally if running in Home Conductor mode).
3. Spec is approved only when committed to the branch and Nikhil signs off.

## Design → Plan → Build Sequence
1. Design: `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`
2. Plan: `docs/superpowers/plans/YYYY-MM-DD-<topic>.md`
3. Build: Code implementation
- Spec not committed = do not write plan.
- Plan not committed = do not dispatch tasks.
- **Plan committed → generate GOVERNS-linked stories for every task immediately and autonomously; this does not require separate user approval.** The milestone/release-proposal review (Roadmap Studio) is the approval gate, and it acts granularly on these stories (approve/hold/revise/drop/reorder/pin) — they must already exist for that review to have anything to act on. Approval gates *dispatch* of a story, not its creation. (Decided 2026-11-18, harness-parity redesign thread, gh:#5341.)

## Capability-Based Task Allocation

> ⚠️ **SUSPENDED as authoritative, 2026-10-04 — advisory/interim-default only.** This table was hand-authored heuristically and is superseded by the Empirical Capability Assessment Policy above. It remains the *current interim default* only until a harness clears the ≥5-merged-job sample-size bar on a given task type with better median `pr_review_cycles`/`total_cost_usd` than the incumbent. Grok and Meta Muse are explicitly flagged as not-yet-calibrated across every task type below, not excluded. `deploy` is now modeled as a task type in `.synlynk/policy.json`'s `task_allocation` (interim default: claude, fallback agy/codex) but carries zero empirical samples — it still needs to be tested via the Infra agent role before any harness (including Claude) can claim it empirically.

**Note:** "Harness" below means the execution backend (Claude/Agy/Grok/Codex) that runs a 
task, not the Agent (role) doing the work
- See `docs/glossary-agent-vs-harness.md`

| Role | Harness | Tasks |
| :--- | :--- | :--- |
| pm / review / deploy / brainstorm | Claude | pm, review, deploy, brainstorm |
| implement / test / css / templates / content / subpages | Agy | implement, test, css, templates, content, subpages |
| implement / test / canvas / js / infra | Grok | implement, test, canvas, js, infra |
| implement / test / refactor / cli-plumbing | Codex | implement, test, refactor, cli-plumbing |

**Live routing note:** the table above is the binding eligibility/default authority for every task type. When a dispatch resolves `agent="auto"` and the task does not route to `local`, `synlynk/routing.py`'s `LiveQueryRouter` picks among the table's primary harness + its `fallback` list for that task type, ranked by live `capability_ratings`/`cost_entries` data once a harness×task_type pair reaches 5 samples; below that floor it round-robins across the same eligible set instead of defaulting to one hardcoded harness. This changes *which eligible harness* auto-dispatch picks — it never adds or removes a harness from a task type's eligibility, which stays governed by this table.

Do not start a task outside your role column without explicit approval from Claude.

**GitHub write routing (#426):** Route any task that requires GitHub write actions to **Codex by default**, then Grok, Claude, and Agy (measured 2026-10-14, `capability_ratings` 14-day `AVG(quality)`, n≥5: codex 9.04 n=410, grok 8.55 n=176, claude 8.19 n=170, agy 7.58 n=89; local n=2 and muse n=1 excluded). `_GH_WRITE_HARNESS_PRIORITY` is `("codex", "grok", "claude", "agy")`. The pre-2026-10-04 heuristic that omitted Codex and listed Grok last is retired (PR #1271, job `job-836e13a4`).
- Grok's sandbox-deny finding is superseded (LIVE-13 fixed 2026-09-22, PRs #1734/#1735, reconfirmed gh:#2034). `capability_probe.py` keeps `CAP_GH_WRITE` true. Grok is second in the measured order, past the ≥5-sample bar. The 2026-10-04 note that listed Grok last pending more samples is retired.
- Codex receives network access only for explicit `--requires-gh-write` dispatches
- Pass `--requires-gh-write` on synlynk dispatch to enforce the routing hint automatically; it now also auto-implies the `run:shell` permission grant and fails closed with a `RuntimeError` if no role is resolvable via `--as-agent`, `--story`, or `--role` (#569)

This table is generated from `.synlynk/config.json` so it tracks the repo's own routing rather than synlynk's default fleet assumptions.

## Cost Visibility
<!-- constitution: law-3 -->
1. Log estimated_cost in the job context header before dispatch.
2. Check `synlynk status` for current burn rate.
3. Confirm all work is captured via telemetry and manual/PM work is logged via `synlynk cost log`.
4. Append actual cost to `project-docs/costs.md`.
5. **Reviewer-logged cost provenance backfill (gh:#2071, 2026-10-06).** If a reviewer sees the missing-provenance stderr hint (from `_emit_missing_provenance_hint`) or `synlynk pr check` reports "no implementing job provenance found for PR #N", backfill a `cost_entries` row before re-running `pr check`. `--tokens-in`/`--tokens-out` are required by the CLI — pull the implementing job's actual token counts from its dispatch estimate/actual line (`synlynk logs --job <job-id> | grep "dispatch estimate" -A2`, or the job's own completion summary) rather than guessing:
   ```
   synlynk cost log --pr <N> --harness <implementer-harness> --tokens-in <in> --tokens-out <out> --job-id <job-id> --note "logged by reviewer, see design spec 2026-10-06"
   ```
   Re-run `synlynk pr check` after logging. Only escalate to a manual `--admin` override if the backfill itself fails or the implementer harness/model genuinely cannot be determined (e.g. no `dispatch/<harness>/job-<id>` branch naming and no native-session record) — do not jump to `--admin` as the first response to a missing-provenance hint.

## Repo Hygiene
1. Do not commit directly to main or master.
2. Use the repo's documented task-scoped branch pattern; if none is recorded, follow the project's existing feature/fix/chore naming convention.
3. Co-Authored-By trailer is required: Claude (`Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`), Agy (`Co-Authored-By: Agy (Gemini) <noreply@antigravity.dev>`), Codex (`Co-Authored-By: Codex <noreply@openai.com>`), Grok (`Co-Authored-By: Grok <noreply@x.ai>`).
4. Use worktree per feature with `git worktree add`.
5. Run `git branch --show-current` before committing to verify branch.

## Headless Execution Contract
- Execution mode: pipe
- Non-interactive flag: --print
- Stdout flush: native
## Active Dispatch Flags
- Valid: --dangerously-skip-permissions --model --output-format
- Invalid (do not use): --always-approve --non-interactive
## Network Dependencies
- None required
## Herdr Workspace Protocol
1. At a task/session boundary, finish housekeeping (project docs, memory, cost log) before running `/clear`.
2. File a ticket — with an appropriate label (e.g. `tech-debt` for a gap surfaced mid-task, out of current scope) — for anything left open beyond the current story/goal/session, rather than letting it go untracked.
3. Launch each new session in a new Herdr tab + new pane, within the same workspace (Herdr workspace = synlynk workspace).
- Never reuse another session's pane.
4. Name each pane and tab with the synlynk session_id / job-ID / agent name so panes are identifiable at a glance.
5. When working in person via Herdr, run interactive-shell sessions for each of the 4 core harnesses (Claude, Codex, Agy, Grok) as needed — synlynk aims to be harness-agnostic, giving each harness equal "home" (interactive) and "away" (headless dispatch) airtime while cycling through implementation work across target workspaces.
- (Local harness — Ornith+Aider+oMLX — is a future extension, not yet wired up.)
6. Any new harness interactive session also gets its own new tab within the same workspace.
7. Begin every Claude session with `/rc`.
- **Precondition for all Herdr commands:** check `test "${HERDR_ENV:-}" = 1 || test -n "${HC_TERMINAL_SOCKET:-}"` before issuing any `herdr` command (the terminal CLI sets `HERDR_ENV`; the Herdr desktop app sets only `HC_*`). If neither is set, this agent is not running inside Herdr and must not attempt to control a Herdr session from outside it. When `HERDR_PANE_ID` is unset, resolve your own pane with `herdr pane current --current` and confirm it is yours before writing.
- Herdr is Apache-2.0 licensed (no NOTICE file) — free to reference/use without royalty or attribution beyond standard license retention.
- Full CLI reference: https://github.com/herdrdev/herdr/blob/v0.8.2/skills/herdr/SKILL.md
<!-- /synlynk:harness -->

<!-- synlynk:start version="0.23.0-dev" tool="claude" -->
# synlynk Claude Instructions

## Identity & Attribution
- **Engine:** claude-sonnet-4-6
- **Commit trailer:** `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`
- **Branch prefix:** `feat/claude/` or `fix/claude/`

## Branch Naming
- `feat/claude/<description>` — new functionality
- `fix/claude/<description>` — bug fixes
- `chore/<description>` — deps, docs, config

## Domain Ownership
| Domain | Owned by this agent | Notes |
|:---|:---|:---|
| TODO: fill domains for this agent | | |

## Proposal Approval Execution Continuity
Once an approved proposal authorizes continuous execution of its approved scope, carry that approval through the defined execution and verification steps.
- Do not request the same approval again or pause for turn-taking approval after execution has started.
- Preserve the approved scope, authority, budget, and gates across handoffs, compaction, retries, and harness changes.
- Stop and escalate only for a changed scope, authority, budget, or gate; a reserved approval gate; or a blocking failure requiring human direction.

## Shared synlynk Protocol

Load `AI_INSTRUCTIONS.md` for the full shared synlynk protocol, including the session lifecycle, worktree policy, live-issues SOP, document discipline, GitHub Projects workflow, and harness SOPs.

<!-- synlynk:end -->
