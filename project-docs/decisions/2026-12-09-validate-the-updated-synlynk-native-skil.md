<!-- generated - source of truth is state.db -->
---
decision_id: dec-c2381de2
topic: "Validate the updated synlynk native-skill design. Read these files if you can, and use this brief if you cannot:

- Original (approved 2026-11-18, fork-and-adapt, 13 ceremonies + 4 unique skills): docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md
- Audit of what that inventory missed: docs/superpowers/specs/2026-12-09-native-skill-surface-audit.md
- Updated design under review: docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md

The workspace copy is the git worktree at .worktrees/docs-grok-native-skill-surface on branch docs/grok/native-skill-surface-design. Paths above are relative to that worktree.

Decision already settled, do not reopen: fork Superpowers ceremonies into skills/synlynk/, thin generated pointers for CLAUDE.md/AGENTS.md/GEMINI.md/.cursorrules, Stage 0 shell-outs to the installed CLI, no new runtime, no domain-pack authoring in this cut.

Proposal under review: add six skills (setting-up-synlynk, dispatching-work, using-proposal-studio, using-capability-and-cost, using-context, using-vizor). Keep the original four, but move the GOVERNS preflight to dispatching-work and the ratings floor plus cost ledger to using-capability-and-cost. Fold intent into managing-work-items. Put decide, live-issues, and the effect check inside existing ceremonies. Do not add one skill per command. Leave marketing, testbed, relay, media, editions, backup, and spike eval out of the pack.

Question: adopt this updated inventory as the Stage 0 skill tree, adopt it with named cuts, or reject it and keep the original 13+4 inventory?

In 200-400 words, say what you would cut or merge if the six new skills are too many, and whether Proposal Studio, the capability/cost matrix, and single-job dispatch are correctly separate skills. End with a paragraph that starts with "Decision:" and states adopt, adopt-with-cuts, or reject.

Panel note: agy was convened first and returned RESOURCE_EXHAUSTED (HTTP 429, credits exhausted, retryable false). This sitting is claude, codex, and grok. Do not invent an agy vote. Say in the Decision line that agy did not sit."
date: 2026-12-09
panel: [claude, codex, grok]
status: approved
---

## Topic
Validate the updated synlynk native-skill design. Read these files if you can, and use this brief if you cannot:

- Original (approved 2026-11-18, fork-and-adapt, 13 ceremonies + 4 unique skills): docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md
- Audit of what that inventory missed: docs/superpowers/specs/2026-12-09-native-skill-surface-audit.md
- Updated design under review: docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md

The workspace copy is the git worktree at .worktrees/docs-grok-native-skill-surface on branch docs/grok/native-skill-surface-design. Paths above are relative to that worktree.

Decision already settled, do not reopen: fork Superpowers ceremonies into skills/synlynk/, thin generated pointers for CLAUDE.md/AGENTS.md/GEMINI.md/.cursorrules, Stage 0 shell-outs to the installed CLI, no new runtime, no domain-pack authoring in this cut.

Proposal under review: add six skills (setting-up-synlynk, dispatching-work, using-proposal-studio, using-capability-and-cost, using-context, using-vizor). Keep the original four, but move the GOVERNS preflight to dispatching-work and the ratings floor plus cost ledger to using-capability-and-cost. Fold intent into managing-work-items. Put decide, live-issues, and the effect check inside existing ceremonies. Do not add one skill per command. Leave marketing, testbed, relay, media, editions, backup, and spike eval out of the pack.

Question: adopt this updated inventory as the Stage 0 skill tree, adopt it with named cuts, or reject it and keep the original 13+4 inventory?

In 200-400 words, say what you would cut or merge if the six new skills are too many, and whether Proposal Studio, the capability/cost matrix, and single-job dispatch are correctly separate skills. End with a paragraph that starts with "Decision:" and states adopt, adopt-with-cuts, or reject.

Panel note: agy was convened first and returned RESOURCE_EXHAUSTED (HTTP 429, credits exhausted, retryable false). This sitting is claude, codex, and grok. Do not invent an agy vote. Say in the Decision line that agy did not sit.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Position on the six new skills:** the audit gap is real, but six is a little too many for a Stage 0 tree. I'd cut or defer two and keep four.

**Cuts and merges**
- **Defer `using-vizor`.** It is a read-only HUD whose data contract is `synlynk status --json`. It's an observer, not a ceremony, and one paragraph in `using-context` or `setting-up-synlynk` covers it. A dedicated skill adds trigger noise and no discipline.
- **Merge `using-context` into `setting-up-synlynk`.** Both run at session start and orient the agent: install, `init`, context injection, session lifecycle. Keeping them apart means two skills fire in the same moment. Split later only if the merged skill outgrows roughly 150 lines.
- **Keep the rest:** `dispatching-work`, `using-proposal-studio`, `using-capability-and-cost`, and `setting-up-synlynk` with context folded in.

**Are the three separations correct?** Yes, because each has a different trigger, actor, and gate.
- **Single-job dispatch (`dispatching-work`)** is imperative and per-task. It runs the GOVERNS preflight, picks a harness, and ends in a PR. It should own the preflight, since that gate fires at dispatch time. It is also the skill agents invoke most often.
- **Proposal Studio** is a different lifecycle. It covers milestone and release-proposal review, with granular approve/hold/revise/drop/reorder actions on stories, and it is human-gated. Folding it into dispatch would mix a batch approval ceremony with a per-job action, and the approval-gates-dispatch distinction from the 2026-11-18 decision would blur.
- **Capability/cost** is a measurement and reporting concern: the ≥5-sample floor, `capability_ratings`, and the cost ledger. It is read-mostly and runs on a cadence, not per task. Its trigger is "should I reroute, or what did this cost," which is neither of the other two. Keep it separate. It is also where the empirical-assessment policy lives, so it shouldn't be buried in dispatch.

**Smaller points**
- Folding intent into `managing-work-items`, and putting decide, live-issues, and the effect check inside existing ceremonies, is right. One skill per command would bloat the tree.
- Excluding marketing, testbed, relay, media, editions, backup, and spike eval is correct for this cut.
- Moving the preflight and the ratings floor out of the original four also reduces duplication.

Decision: adopt-with-cuts. Adopt the updated inventory as the Stage 0 skill tree. Defer `using-vizor` and merge `using-context` into `setting-up-synlynk`, which leaves four new skills. Keep Proposal Studio, capability/cost, and single-job dispatch as three separate skills. Agy did not sit: it returned RESOURCE_EXHAUSTED (HTTP 429), so this is the claude, codex, and grok panel, with no agy vote counted.

### codex
[model=default; version=codex-cli 0.174.0]

The updated inventory addresses real gaps in the original 13+4 tree. The original covered development ceremonies and policy clusters, but left an agent without a clear path for one dispatch, proposal handling, context preparation, or interpreting capability and cost evidence. Those are recurring tasks with distinct triggers, so six additions are defensible.

**Single-job dispatch should be separate.** It has an end-to-end sequence and failure conditions that fan-out does not: establish the work link, check GOVERNS where enforced, prepare context, select an eligible harness, monitor the job, and verify its effect. The parallel-dispatch ceremony should point to it rather than duplicate it.

**Capability and cost belong together as a separate skill.** Selection depends on both measured performance and available resources. The five-sample floor, eligible-set constraint, breaker, and distinction between estimated and actual costs form a coherent decision procedure. Agent Studio can identify the accountable role without duplicating that procedure.

**Proposal Studio also merits a separate skill.** Reviewing and releasing a packaged proposal is a human-facing gate with actions distinct from creating goals and stories. Its skill should make the approval boundary explicit: a recorded panel decision is not itself implementation authorization.

If the pack must be smaller, the first cut is to merge `using-vizor` into the thin `using-synlynk` room map, with links to the skills owning each room’s procedure. Its proposed content is primarily navigation. I would retain setup and context as separate task-oriented skills: their entry conditions and outputs differ. The excluded command families can remain discoverable through CLI help.

Acceptance should prompt revision of the stale implementation plan, including checks that each moved gate has one authoritative home and that pointers reach it across harnesses. It should not be treated as implementation approval.

Decision: **adopt** the updated Stage 0 inventory; `using-vizor` is the named first merge if the pack needs trimming. This is my Codex panel position; agy did not sit.

### grok
[model=default; version=grok 1.0.92 (b06756fd6256) [stable]]

I'll read the original design, the audit, and the updated inventory so the recommendation is grounded in those three documents.

I'll count the draft against the 200–400 word limit and check that the Decision line names the cut and records that agy did not sit.

The audit is right that the 2026-11-18 inventory taught a harness how to plan, test, and review, and left the Synlynk control plane as shell-out examples. Stage 0 still has to be one tree of task-shaped skills. The updated inventory keeps that rule: decide, live issues, and the effect check stay inside ceremonies; intent stays in managing-work-items; GOVERNS moves to the moment it fires; marketing, testbed, relay, media, editions, backup, and spike eval stay out.

Five of the six additions are real tasks with their own trigger and a failure mode the original tree could not name.

setting-up-synlynk is the greenfield and brownfield entry. It has to stay its own skill. Folding init, doctor, and quickstart into using-synlynk would fatten the SessionStart map the original spec kept thin.

dispatching-work is correctly separate from dispatching-parallel-agents. One linked unit — goal, pack, measured harness, dispatch, jobs, and an effect that is not exit 0 — is a different task from fan-out. The GOVERNS preflight belongs on that path. Swarm lease is correctly a last section of the same skill.

using-proposal-studio is correctly separate from managing-work-items. Stories, backlog, and the drift gate are how an agent makes a unit dispatchable. Approve, hold, revise, drop, reorder, and pin are the human release gate. Those gestures should not be restated inside the Vizor index.

using-capability-and-cost is correctly separate from using-agent-studio. Roles and fleet staffing answer who is accountable. The ledger answers whether a harness-model-task pair has five samples, whether the pair is unmeasured, and whether the breaker, quota, or actual-versus-estimate line stops the run. Cost stays in that skill. Dispatch should point at it and not restate the matrix.

using-context stays. Pack, impact, domain status, and the two token ceilings are used when no job is being dispatched. Dispatch should call the skill, not absorb it.

The sixth skill is the cut. using-vizor is a room index: every room delegates to a skill that already exists, and the cross-repo map already lives in finishing-a-development-branch. A skill that only points recreates the fragmentation the fork was meant to end. Put the room list in using-synlynk, next to the bearings card, and open rooms with synlynk viz from there.

Decision: adopt-with-cuts. Keep setting-up-synlynk, dispatching-work, using-proposal-studio, using-capability-and-cost, and using-context. Cut using-vizor and fold its room map into using-synlynk. Proposal Studio, the capability and cost ledger, and single-job dispatch stay separate skills. Agy did not sit.

## Synthesis
**Panel synthesis (claude, codex, grok; agy did not sit)**

**Where the panel agrees**
- **The audit gap is real.** The original 13+4 inventory taught harnesses to plan, test and review, but it left the Synlynk control plane as shell-out examples. Adding skills for it is justified.
- **`using-vizor` is the weakest addition.** It is a room index, and every room delegates to a skill that already exists. All three panelists named it as the first cut or merge. Its room map goes into the thin `using-synlynk` skill, next to the bearings card, and rooms open with `synlynk viz` from there. A pointer-only skill would recreate the fragmentation the fork is meant to end.
- **The three contested separations are correct.**
  - **Single-job dispatch (`dispatching-work`)** is a per-task sequence: GOVERNS preflight, measured harness choice, dispatch, and an effect check that is more than exit 0. It stays distinct from `dispatching-parallel-agents`, which is fan-out. It should own the GOVERNS preflight, since that gate fires at dispatch time.
  - **Proposal Studio (`using-proposal-studio`)** is the human release gate: approve, hold, revise, drop, reorder and pin. It must stay apart from `managing-work-items`, which makes a unit dispatchable. Keeping them apart also preserves the rule that approval gates dispatch of a story, not its creation.
  - **Capability and cost (`using-capability-and-cost`)** is a read-mostly decision procedure: the ≥5-sample floor, the eligible set, the breaker, and estimated versus actual cost. It is separate from `using-agent-studio`, which answers who is accountable.
- **Smaller calls were endorsed as written.** Intent folds into `managing-work-items`. Decide, live-issues and the effect check live inside existing ceremonies. Marketing, testbed, relay, media, editions, backup and spike eval stay out.

**Where the panel split**
Claude would also merge `using-context` into `setting-up-synlynk`. Codex and grok would keep them separate. Their reasons: the entry conditions and outputs differ, and context (pack, impact, domain status, token ceilings) is used when no job is being dispatched. I side with the majority. Revisit only if `setting-up-synlynk` stays small and `using-context` proves to be mostly a session-start orientation.

**Follow-through, per codex**
Acceptance should trigger a revision of the stale implementation plan. That revision should check that each moved gate has exactly one authoritative home and that the generated pointers reach it on every harness. Acceptance is not implementation approval.

Decision: adopt-with-cuts. Adopt the updated inventory as the Stage 0 skill tree, with `using-vizor` cut and its room map folded into `using-synlynk`. That keeps five new skills: `setting-up-synlynk`, `dispatching-work`, `using-proposal-studio`, `using-capability-and-cost` and `using-context`. Proposal Studio, the capability and cost matrix, and single-job dispatch stay as three separate skills. The `using-context` merge, proposed by claude alone, is not adopted. The vote is claude and grok for adopt-with-cuts and codex for adopt, with all three agreeing on the `using-vizor` cut. Agy did not sit: it returned RESOURCE_EXHAUSTED (HTTP 429), and no agy vote is counted.

## Decision
Decision: adopt-with-cuts. Adopt the updated inventory as the Stage 0 skill tree, with `using-vizor` cut and its room map folded into `using-synlynk`. That keeps five new skills: `setting-up-synlynk`, `dispatching-work`, `using-proposal-studio`, `using-capability-and-cost` and `using-context`. Proposal Studio, the capability and cost matrix, and single-job dispatch stay as three separate skills. The `using-context` merge, proposed by claude alone, is not adopted. The vote is claude and grok for adopt-with-cuts and codex for adopt, with all three agreeing on the `using-vizor` cut. Agy did not sit: it returned RESOURCE_EXHAUSTED (HTTP 429), and no agy vote is counted.

> Signatures: see 2026-12-09-validate-the-updated-synlynk-native-skil.json
