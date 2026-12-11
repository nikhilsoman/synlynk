<!-- generated - source of truth is state.db -->
---
decision_id: dec-29b55fe1
topic: "Task-boundary context management (gh:#5118), spec docs/superpowers/specs/2026-12-07-task-boundary-context-management-design.md (read it in full, including the 'Panel questions' section at the end). Decide whether the design is right and answer: Q1 how it interacts with the harness's own compaction, especially long interactive tasks that change shape mid-implementation (in-task checkpoints vs drift boundary vs PreCompact re-grounding; pack as replacement or post-compaction aid; avoiding double summarisation; per-harness reload tiers). Q2 how it works within the synlynk native skill (Track S: using-synlynk meta-skill, instruction_sync, SessionStart hook): what belongs in the skill vs CLI/hooks, and the fallback when the agent ignores the skill. Q3 how important it is if the synlynk-native TUI / interactive Vizor becomes the primary way to operate a workspace: what to build now, what to design to carry over to a synlynk-owned session loop, what would be wasted, and whether P1 placement or slice order (S0-S4) should change. Give a recommendation, not a survey."
date: 2026-12-07
panel: [claude, agy, codex]
status: approved
---

## Topic
Task-boundary context management (gh:#5118), spec docs/superpowers/specs/2026-12-07-task-boundary-context-management-design.md (read it in full, including the 'Panel questions' section at the end). Decide whether the design is right and answer: Q1 how it interacts with the harness's own compaction, especially long interactive tasks that change shape mid-implementation (in-task checkpoints vs drift boundary vs PreCompact re-grounding; pack as replacement or post-compaction aid; avoiding double summarisation; per-harness reload tiers). Q2 how it works within the synlynk native skill (Track S: using-synlynk meta-skill, instruction_sync, SessionStart hook): what belongs in the skill vs CLI/hooks, and the fallback when the agent ignores the skill. Q3 how important it is if the synlynk-native TUI / interactive Vizor becomes the primary way to operate a workspace: what to build now, what to design to carry over to a synlynk-owned session loop, what would be wasted, and whether P1 placement or slice order (S0-S4) should change. Give a recommendation, not a survey.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Verdict:** The design is right for the harness-hosted case, but it needs three changes. The main one is to stop treating compaction as the enemy. Treat it as an event to re-ground after.

**Q1: Interaction with harness compaction**
- **Drift boundaries:** Don't build a semantic drift detector. It is speculative and has no ground truth. Use cheap proxies instead: window occupancy crossing a threshold, plus a changed diff footprint, such as a large share of files touched since the last checkpoint being new. Both are measurable from existing data. Fire the same `record_boundary` with `kind=drift` or `kind=threshold`.
- **Pack role:** The pack is a post-compaction and post-clear re-grounding aid. It never replaces harness compaction, so there is no double summarisation. The harness summarises the conversation. The pack supplies authoritative external state: story, open threads, PRs and files.
- **Staleness:** Build the pack from live state, not from the task description. That means the git diff, open PRs, jobs, and the latest rescue bullets in the devlog. A task that has changed shape is described accurately by the diff.
- **PreCompact:** `PreCompact` should do more than call `checkpoint()`. It should write a fresh pack, and `SessionStart` with source `compact` should inject it. Add `compact` to S4 as well as `clear`.
- **Reload tiers:** Claude gets hook injection. Agy and Grok reload per turn, so pointing them at the pack file works. Codex gets the hint only.

**Q2: The native skill**
- **Skill:** It carries judgment. It says when to checkpoint, to treat the pack as authoritative, and to write rescue bullets at shape changes.
- **CLI and hooks:** They carry mechanism, meaning measurement, boundary records and pack writing.
- **Fallback:** Because of gh:#5353, the hooks and CLI must be correct without skill compliance. The skill only improves timing. The nudge stays as the fallback and is not made redundant. Do not make any invariant depend on agent behaviour.

**Q3: Synlynk-native TUI**
- **Carries over:** `context_boundaries`, the boundary vocabulary, the pack format and the readers (S3), and the cost-per-task metrics all survive. In a synlynk-owned loop the pack becomes the system context directly.
- **Wasted if the TUI wins:** The hint contributor and the Stop-hook plumbing. S4 hook delivery is the most throwaway part.
- **Order:** Keep it at P1. Do S0, then S3, then S1. S3 has value in every scenario. S1 and S2 need the transcript-derived data that #5737 provides. Do S4 last and keep it minimal.
- **Cost estimate:** Because the TUI is not shipped, I would not invest more than about 20% of the total in S4.

**Position:** Keep P1. Reframe the design as a re-grounding pack that is triggered by boundaries, thresholds and `PreCompact`, and never as a replacement for compaction. Add `compact` as a SessionStart source and skip drift detection. Keep the skill advisory and the CLI and hooks authoritative. Put the shared pieces first: S0, then S3, then S1 and S2. Keep S4 hook delivery small, since it is the part a synlynk-owned session loop would discard.

### agy
[model=default; version=1.5.25]

The [design spec](file:///Users/nikhilsoman/dev/synlynk/worktrees/docs-5118/docs/superpowers/specs/2026-12-07-task-boundary-context-management-design.md) has the right core primitives—a single `record_boundary` writer, latest-turn occupancy in `context budget`, and fail-open hooks—but requires three adjustments to handle real-world interactive sessions, Track S skills, and Vizor portability.

**Q1 (Harness compaction & mutating tasks):** Treat the pack as a **post-compaction re-grounding aid**, not a replacement for harness compaction or an inferred "drift" boundary (drift heuristics are brittle). For long tasks that change shape mid-flight, combine `PreCompact` hooks with explicit in-task `checkpoint()` calls that capture current focus, avoiding double summarisation by letting the harness compress dialogue while synlynk preserves structured state (`git diff`, open PRs, decisions, and `⚠️ Compaction imminent:` open threads). Anchor S3 readers on live git/DB state rather than the initial story description so packs do not go stale. Respect R1/R2 reload tiers: Claude gets `SessionStart` injection on `clear`/`compact`, while Agy/Grok (per-turn) and Codex rely on the CLI hint and reading the pack file directly.

**Q2 (Track S skill vs. CLI/hooks):** Measurement, `context_boundaries` persistence, pack generation, and `SessionStart`/`PreCompact` hooks belong strictly in the CLI and hooks. `using-synlynk` should only instruct the agent when to run `context checkpoint`, heed the 40% threshold, and treat the pack as authoritative. Because agents ignore passive skill instructions under context pressure (gh:#5353), the skill never replaces the nudge; `fencing.py` CLI hints and `SessionStart` injection are the deterministic fallback.

**Q3 (Vizor & slice order):** `context_boundaries`, `context budget`, and S3's task-scoped readers are durable abstractions that carry directly into a synlynk-owned Vizor loop. Only S4's harness-specific hook wiring is a temporary bridge—keep it thin and skip cross-harness injection beyond text hints. Keep **P1** placement, but reorder **S3 before S2** (or ship S1 → S3 → S2 → S4): nudging users to `/clear` in S2 before S3 replaces the stub `pack()` erodes trust.

**Position:** Approve the spec as **P1**, conditioned on: (1) pairing `PreCompact` and live `checkpoint()` state with S3 so mutating tasks re-ground cleanly without double summarisation, (2) keeping Track S purely instructional with CLI/hook fallbacks, and (3) building S3 pack content before S2 nudges while keeping S4 harness hooks minimal for Vizor carryover.

### codex
[model=default; version=codex-cli 0.173.0]

The design is directionally right, but it needs an **in-task recovery path** before boundary nudges can address the main risk. A 40% threshold checked only at a boundary is not a pressure trigger: a long task may never reach one.

For long interactive tasks, use lightweight checkpoints at meaningful changes in scope, decisions, open work, or direction, with periodic prompts as a backstop. Record drift as a revision of the active task, not automatically as a completed-task boundary. Where supported, `PreCompact` should capture the latest checkpoint and re-grounding pointers; it must not depend on an expensive last-minute summary. The pack is a **post-compaction aid**, not a replacement for the harness’s compaction. Build it from current decisions, unresolved work, and repository state, with timestamps and provenance; distinguish verified facts from agent notes and flag conflicts for resolution. Avoid summarising the harness summary again. Reload only what the harness does not already retain: Claude’s per-session tier needs explicit reload after clear or compaction where supported; Agy and Grok’s per-turn tier should avoid repeatedly injecting unchanged instructions; Codex should use an explicit, capability-verified reload path rather than assume per-turn reload.

The `using-synlynk` skill should teach agents when to checkpoint, inspect budget, and consult the pack. It should treat the pack as a navigational aid, not as authority over current user instructions or live state. CLI and hooks own measurement, durable records, pack generation, and delivery; `instruction_sync` distributes the skill, while `SessionStart` reloads when supported. Keep nudges even for skill-aware agents: hooks, explicit commands, and visible status provide a fallback when instructions are ignored, without pretending adherence is guaranteed.

A synlynk-owned TUI makes the **portable state model more valuable**, not less. Build boundary and checkpoint records, versioned pack format, provenance, readers, and measured outcomes now; let a future session loop consume the same interfaces. Keep harness-specific hooks thin and avoid investing in elaborate prompt injection or a second summarisation engine.

My recommendation: **keep this P1, but revise the spec before approval**. Audit S0 without making every October re-landing a prerequisite; deliver S1 measurement alongside a minimal in-task checkpoint and pack, then S2 nudges, fuller S3 readers, and S4 harness adapters. Validate recovery from a real mid-task compaction as well as cost; five tasks are an initial signal, not proof of savings.

## Synthesis
Panel inputs are in agreement on the main points, so the decision is below. I didn't re-read the spec. This synthesis rests on the three panel responses.

**Where the panel agrees**
- **Keep P1.** The core primitives are sound: a single `record_boundary` writer, latest-turn occupancy in `context budget`, and fail-open hooks.
- **The pack aids re-grounding.** It never replaces harness compaction, so nothing gets summarised twice. The harness summarises the dialogue. The pack supplies authoritative external state: story, open threads, PRs, files and the diff.
- **Build the pack from live state.** Use the git diff, DB, open PRs and the latest rescue bullets, not the original task description. A task that changed shape mid-implementation is described accurately by its diff. Include provenance and timestamps, and treat the pack as navigational, never as authority over current user instructions.
- **Drop semantic drift detection.** It is brittle and has no ground truth. Claude's proxy is occupancy plus a changed diff footprint. Codex's alternative is to record drift as a revision of the active task, not a completed-task boundary.
- **Add in-task triggers.** Boundary-only nudges miss long tasks that never hit a boundary (Codex's point). `PreCompact` should write a fresh pack, not just call `checkpoint()`. `SessionStart` should inject it on source `compact` as well as `clear`.
- **Skill and CLI split.** The skill carries judgment: when to checkpoint, treating the pack as authoritative, and writing rescue bullets at shape changes. The CLI and hooks carry mechanism: measurement, `context_boundaries`, pack generation and delivery. Because agents ignore skills under pressure (gh:#5353), no invariant may depend on skill compliance. The nudge stays as the fallback.
- **Reload tiers.** Claude gets hook injection. Agy and Grok reload per turn, so a pointer to the pack file is enough and unchanged text shouldn't be re-injected. Codex gets the hint only, until a reload path is capability-verified.
- **TUI carry-over.** `context_boundaries`, the boundary vocabulary, the pack format and readers (S3), and the cost-per-task metrics all survive a synlynk-owned session loop. The hint contributor and the S4 hook plumbing are what would be thrown away.

**Where they differ**
- **Slice order.** Claude says S0, S3, S1, then S2 and S4. Agy says S1, S3, S2, S4. Codex says S0 audit, then S1 with a minimal checkpoint and pack, then S2, S3 and S4. All three agree S3 should come before S2 nudges, because nudging users to `/clear` while `pack()` is still a stub erodes trust. I follow Agy and Claude on that.
- **S0.** Codex says to audit it without making every October re-landing a prerequisite. Claude keeps it first. I take Codex's softer version.
- **S4 budget.** Claude suggests capping S4 at about 20% of total effort. The others only say to keep it thin. I adopt the cap as a guideline.
- **Validation.** Codex adds that recovery from a real mid-task compaction should be tested, not just cost. Five tasks are an initial signal, not proof of savings. I adopt this.

Decision: Approve the spec at P1 with revisions. First, reframe the pack as a boundary-, threshold- and `PreCompact`-triggered re-grounding aid built from live state, never a replacement for harness compaction. Second, drop semantic drift detection and use occupancy plus diff-footprint proxies through the same `record_boundary` writer. Third, have `PreCompact` write a fresh pack and add `compact` as a `SessionStart` source in S4. Fourth, keep the `using-synlynk` skill advisory (judgment only), with CLI, hooks and nudges authoritative and correct without skill compliance. Fifth, reorder the slices to S0 (a scoped audit, not a gate on every October re-landing), then S1 measurement with a minimal in-task checkpoint, then S3 pack content and readers, then S2 nudges, then a thin S4 capped at about 20% of effort. Finally, validate with at least one real mid-task compaction recovery alongside the cost metrics, and treat the first five tasks as a signal, not proof.

## Decision
Decision: Approve the spec at P1 with revisions. First, reframe the pack as a boundary-, threshold- and `PreCompact`-triggered re-grounding aid built from live state, never a replacement for harness compaction. Second, drop semantic drift detection and use occupancy plus diff-footprint proxies through the same `record_boundary` writer. Third, have `PreCompact` write a fresh pack and add `compact` as a `SessionStart` source in S4. Fourth, keep the `using-synlynk` skill advisory (judgment only), with CLI, hooks and nudges authoritative and correct without skill compliance. Fifth, reorder the slices to S0 (a scoped audit, not a gate on every October re-landing), then S1 measurement with a minimal in-task checkpoint, then S3 pack content and readers, then S2 nudges, then a thin S4 capped at about 20% of effort. Finally, validate with at least one real mid-task compaction recovery alongside the cost metrics, and treat the first five tasks as a signal, not proof.

> Signatures: see 2026-12-07-task-boundary-context-management-gh-5118.json
