# GEMINI.md — Agy Session Guide for synlynk

This file provides guidance to Agy (the `agy` CLI, powered by Gemini) when working in this repository.

synlynk is a Python CLI with a modular architecture across the `synlynk/` package, backed by 3,600+ tests. It coordinates the Claude, Agy/Gemini, Codex, and Grok agent CLIs through shared project state, dispatch, and verification workflows.

<!-- synlynk:start version="0.23.0-dev" tool="agy" -->
# synlynk AGY (AntiGravity) Instructions

## Identity & Attribution
<!-- constitution: law-1 -->
- **Engine:** agy-2.x
- **Commit trailer:** `Co-Authored-By: AGY <noreply@antigravity.dev>`
- **Branch prefix:** `feat/agy/` or `fix/agy/`

## Branch Naming
- `feat/agy/<description>` — new functionality
- `fix/agy/<description>` — bug fixes
- `chore/<description>` — deps, docs, config

## Domain Ownership
| Domain | Owned by this agent | Notes |
|:---|:---|:---|
| Frontend & CSS Architecture | templates, styles, HTML layouts, subpages | |
| Content & Documentation | project documentation, blogs, specs, guides | |
| Test Implementation & QA | verification tests, TDD suites, compliance suites | |
| Mode A Home Conductor | interactive orchestration, release governance, dispatch delegation | Per Empirical Capability Assessment (#2488) |

## Proposal Approval Execution Continuity
Once an approved proposal authorizes continuous execution of its approved scope, carry that approval through the defined execution and verification steps.
- Do not request the same approval again or pause for turn-taking approval after execution has started.
- Preserve the approved scope, authority, budget, and gates across handoffs, compaction, retries, and harness changes.
- Stop and escalate only for a changed scope, authority, budget, or gate; a reserved approval gate; or a blocking failure requiring human direction.

## Shared synlynk Protocol

Load `AI_INSTRUCTIONS.md` for the full shared synlynk protocol, including the session lifecycle, worktree policy, live-issues SOP, document discipline, GitHub Projects workflow, and harness SOPs.

<!-- synlynk:end -->

<!-- synlynk:harness v2.0.0 verified:2026-10-02T10:15:16Z -->
# Harness Instructions (synlynk-managed — do not edit)

## Headless Execution Contract
- Execution mode: pipe
- Non-interactive flag: -p
- Stdout flush: unbuffered (set PYTHONUNBUFFERED=1)
## Active Dispatch Flags
- Valid: --print --model --add-dir --sandbox --dangerously-skip-permissions --print-timeout --mode
- Invalid (do not use): --always-approve --non-interactive
## Network Dependencies
<!-- constitution: law-0 -->
- Required: generativelanguage.googleapis.com:443
- Required: oauth2.googleapis.com:443
## PR Review Discipline
<!-- constitution: law-2 -->
1. Assign a non-authoring agent to review the PR.
2. From within the PR's own checked-out worktree/branch, the reviewer must run `synlynk pr check` so it can auto-detect the PR via git/gh context.
3. The reviewer alone must merge the PR.
4. For a `BEHIND` or `DIRTY` PR, allow at most 2 `gh pr update-branch` → CI-wait cycles. If the PR is still `BEHIND` or `DIRTY` after the second cycle, stop retrying and report back for escalation.
5. If the reviewer is unavailable, escalate to Claude.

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

## Capability-Based Task Allocation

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
- Grok's sandbox-deny finding is superseded (LIVE-13 fixed 2026-09-22, PRs #1734/#1735, reconfirmed gh:#2034). Grok is second in the measured order.
- Codex receives network access only for explicit `--requires-gh-write` dispatches
- Pass `--requires-gh-write` on synlynk dispatch to enforce the routing hint automatically; it now also auto-implies the `run:shell` permission grant and fails closed with a `RuntimeError` if no role is resolvable via `--as-agent`, `--story`, or `--role` (#569)

This table is generated from `.synlynk/config.json` so it tracks the repo's own routing rather than synlynk's default fleet assumptions.

## Cost Visibility
<!-- constitution: law-3 -->
1. Log estimated_cost in the job context header before dispatch.
2. Check `synlynk status` for current burn rate.
3. Confirm all work is captured via telemetry and manual/PM work is logged via `synlynk cost log`.
4. Append actual cost to `project-docs/costs.md`.

## Repo Hygiene
1. Do not commit directly to main or master.
2. Use the repo's documented task-scoped branch pattern; if none is recorded, follow the project's existing feature/fix/chore naming convention.
3. Co-Authored-By trailer is required: Claude (`Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`), Agy (`Co-Authored-By: Agy (Gemini) <noreply@antigravity.dev>`), Codex (`Co-Authored-By: Codex <noreply@openai.com>`), Grok (`Co-Authored-By: Grok <noreply@x.ai>`).
4. Use worktree per feature with `git worktree add`.
5. Run `git branch --show-current` before committing to verify branch.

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
