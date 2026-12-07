# Task-Boundary Context Management — Design Spec

**GOVERNS:** `goal-e79062e8` · **Tracking issue:** [gh:#5118](https://github.com/nikhilsoman/synlynk/issues/5118)
**Status:** Draft — brainstormed 2026-12-07 (mechanism and priority decided by Nikhil, below); pending review and implementation plan.
**Supersedes / consolidates:** gh:#2603 (interactive task-boundary pack), gh:#2574 and gh:#2822 (threshold-triggered compaction engine, orphaned spec), and the unlanded October work under gh:#2243. See "Consolidation".

## Problem

Interactive home/PM sessions and headless dispatch jobs accumulate context until the harness forces a compaction. That is expensive (this PM session alone was ~134M cache-read-dominated tokens, ~$34 API-equivalent) and lossy (compaction summarises; nobody chooses what survives). synlynk already has the pieces to do better, but they are manual, partly stubbed, and the October attempt to wire them in did not reach `main`.

## State of play (verified 2026-12-07 against `origin/main`)

| Piece | State |
|---|---|
| `synlynk context checkpoint` / `context pack` (`synlynk/context_compaction.py`, 189 lines) | Shipped. `checkpoint()` is real (devlog marker keyed by story id + git head + dirty hash, idempotent). `pack()` is a stub: `_read_story_summary` returns `"Story <id>"`; `_read_recent_decisions`, `_read_open_threads`, `_read_relevant_files` return `[]`. |
| Automatic trigger | None. `pack()`'s own docstring: "there is no implicit automatic firing of either". |
| `cost_entries.compaction_event_type` | Column exists (`db.py`); nothing sets it. |
| Reload tiers per harness (gh:#2243 R1/R2) | Decided: Claude per-session, Agy and Grok per-turn, Codex no evidence of per-turn. `resolve_file_reload_tier` exists in `synlynk/instructions.py`. |
| Oct-13 PRs #2247 (phantom `GROK.md`), #2248 (SOPs to `docs/sop/`), #2249 (dispatch task-boundary trigger), #2250 (job-scoped packs) | Merged into integration branch `docs/claude/context-window-optimization`, which is gone from the remote and has no PR into `main`. On `main` there is no `docs/sop/`, no compaction code in `dispatch.py`, and root `CLAUDE.md` is still 362 lines. Treat as **not landed** until S0 proves otherwise (the gh:#1831 failure mode: merged to a side branch). |
| Context-size signal | No harness exposes a model-side "% used" (R1 finding). Wrapper-side estimates are possible. New since October: `transcript_derived` cost rows (gh:#5737) give per-session token usage in `state.db`. |
| Nudge channel | `synlynk/fencing.py` hint contributors (`register_hint_contributor`); session hooks (`synlynk/session_hooks.py`, currently `Stop` and `SessionEnd` for cost capture, Stop budget 150 ms). |

## Decisions made in brainstorm

1. **Mechanism: nudge + ready pack.** A CLI cannot clear a live session. At a detected boundary synlynk writes a task-scoped pack file and shows a hint to run `/clear` and reload it. Claude Code hooks carry it; other harnesses get the hint only. synlynk **never** auto-clears.
2. **Priority: P1, measurement slice first** (see "Roadmap placement"). The measure-and-nudge slice rides the transcript cost rows; full pack content follows.

## Goals / non-goals

**Goals:** (a) know roughly how full a session's context window is; (b) detect natural task boundaries; (c) at a boundary, produce a task-scoped pack that loses nothing important; (d) measure whether this reduced tokens and cost per task.

**Non-goals:** automatic `/clear` or model-side self-compaction; restructuring instruction files beyond re-landing the already-decided October slices; cross-harness injection beyond a text hint; replacing `generate_context()` for headless dispatch (separate, covered by the re-landed S0 work).

## Design

### Boundary definition (one shared concept)
A **boundary** is one of: `story_done` (`synlynk story done`), `pr_merged` (a merge performed through synlynk), `job_terminal` (dispatch job reaches a terminal status), `manual` (`synlynk context boundary`). One function, `synlynk/context_boundary.py::record_boundary(kind, ref, session_id)`, is the single writer. The hint, the hook, the statusline and `compaction_event_type` all read this record, so they cannot disagree.

### Data
New table `context_boundaries(id, session_id, kind, ref, window_tokens, pack_path, created_at)` via a numbered migration. `window_tokens` is nullable. `cost_entries.compaction_event_type` is set to `boundary_<kind>` on rows captured after a boundary, so cost per task before and after is queryable.

### S0 — Reconcile (prerequisite, small)
Audit what from #2247–#2250 is actually on `main`. Re-land the missing parts as fresh PRs (do not blind cherry-pick; the base branch is gone): SOPs to `docs/sop/`, the dispatch-side boundary trigger, job-scoped packs. Output: a one-page audit table in the plan, then PRs. Exit: every row "on main" or "dropped, with reason".

### S1 — Measure
`synlynk context budget [--session ID] [--json]` reports estimated window occupancy. Occupancy is the **latest turn's prompt size** (input + cache_read + cache_creation), not the cumulative sum (cumulative cache reads are a cost number, not a window size; conflating them was the easy mistake). If `turn_usage_json` does not already retain the last-turn prompt size, extend capture to store it, a small change in `native_capture.py`. Output is an estimate and labelled so. Default session resolution reuses the gh:#5759 fix (current session, not newest-by-`updated_at`).

### S2 — Detect and nudge
`record_boundary` is called from the four sources above. A hint contributor registered with `synlynk.fencing` prints, at the end of the command that caused the boundary: window estimate, the pack path, and "run `/clear`, then `synlynk context pack --story <id>`". The nudge only appears when the estimate (or its absence) justifies it: above a configurable threshold, default 40% (matches the standing `/compact at ~40%` rule), or always for `manual`.

### S3 — Pack content (fills the stubs)
Implement the four readers from `state.db` and git, bounded by the existing `apply_token_budget`:
- **story summary:** the story row + its GOVERNS goal and parent issue.
- **recent decisions:** decisions linked to the goal, newest first, titles + decision ids (link, don't inline).
- **open threads:** unresolved `⚠️ Compaction imminent:` rescue bullets from the devlog, open child issues of the parent, in-flight jobs and open PRs for the story. **Never dropped by the budget**; budget trims other sections first.
- **relevant files:** `git diff --name-only origin/main...HEAD` for the current worktree plus 1-hop graph neighbours when a graph exists.
Written to `.synlynk/context-pack/<session_id>.md` (gitignored) and recorded on the boundary row.

### S4 — Delivery
- All harnesses: the hint (S2).
- Claude Code only, opt-in: a `SessionStart` hook handler (added to `_HANDLERS`) that, when the session source is `clear` and an unconsumed pack exists, emits it as additional context, then marks it consumed. A `PreCompact` handler calls `checkpoint()` so a forced compaction still leaves a recoverable marker.
- `auto_checkpoint` defaults to **true** when a boundary triggers a pack.

### Failure and safety invariants
1. Hooks fail open: any exception is logged and exits 0; the `Stop` handler stays inside its 150 ms budget (it only enqueues; computing the pack is lazy).
2. Open threads and rescue notes are never trimmed by the budget.
3. A pack is advisory text; it cannot widen permissions or change role/identity.
4. Nothing is cleared, deleted or rewritten outside `.synlynk/context-pack/` and the `context_boundaries` table.

## Consolidation

| Ticket | Disposition |
|---|---|
| #5118 | Umbrella. Body updated to link this spec; "Done when" rewritten to the metrics below. |
| #2603 | Interactive task-boundary pack. **Subsumed by S2–S4.** Its "not a duplicate of #2574" caveat is honoured: both trigger types are specified (S2 boundary-triggered; the 40% threshold gate covers the #2574 pressure case). |
| #2574, #2822 | Duplicate "orphaned spec" tickets for the threshold engine. Subsumed by S1 + the S2 threshold. |
| #2243 | Stays as the historical record of R1/R2; S0 re-lands its unlanded slices. |
| #4943, #4935, #4922 | Decision records, left as references. |

## Testing

- Unit: boundary writer is idempotent per (session, kind, ref); `context budget` uses latest-turn size, not the sum (regression test with a fixture where the sum is 10x the last turn).
- Pack: with open-thread bullets present and a tiny budget, the output still contains every open thread (mutant: let the budget trim them, the test must fail).
- Hooks: handler failure exits 0; `Stop` stays within budget on a large `state.db`.
- Replay: take a real captured session, run boundary + pack, assert the pack names the story, the open PRs and the last rescue bullet.
- Docs: new commands appear in `COMMAND_TAXONOMY` and `docs/reference/commands.md` (repo guard).

## Success metrics ("done when", replaces #5118's current text)

1. S0 audit complete; every October slice is on `main` or explicitly dropped.
2. `context budget` and boundary hints work for Claude interactive sessions and report an estimate labelled as such.
3. After S3, a replay of a real session yields a pack with zero lost open threads.
4. Measured, from `cost_entries` with the sample floor of 5 tasks: median window tokens at boundary and API-equivalent cost per task, before vs after, reported through the #5738 spend views.

## Risks and open questions

- **Last-turn prompt size may not be in captured data** (S1 may need a capture change). Verify first in the plan.
- **Hook availability differs per harness**; only Claude Code gets auto-reload. Others get the hint, which is by design.
- **Estimate accuracy:** the number is a proxy for window size, not ground truth; the UI wording must say so.
- **Threshold default (40%)** is borrowed from the existing practice, not measured; revisit after the first 5 tasks of data.
- Whether `PreCompact` is stable enough across Claude Code versions to depend on; verify, and degrade to a no-op if the event is absent.

## Roadmap placement

Autonomous Product OS roadmap (`docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md`): **P1**, with S1+S2 (measure and nudge) first because they ride the LIVE-35 / #5737 cost capture that is already a P0 gate, and S3+S4 after. S0 is an immediate prerequisite and small enough to schedule ahead of both.
