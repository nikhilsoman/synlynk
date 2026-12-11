<!-- generated - source of truth is state.db -->
---
decision_id: dec-977d461f
topic: "Assess the revised consolidated synlynk native-skill spec. Read it if you can. Otherwise use this brief.

File: docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md
Worktree: /Users/nikhilsoman/dev/synlynk/.worktrees/docs-grok-native-skill-surface
Branch: docs/grok/native-skill-surface-design
Supporting analysis: docs/superpowers/specs/2026-12-09-native-skill-cli-coverage.md
Prior panel dec-c2381de2 already cut using-vizor. Do not reopen the five-skill inventory.

This revision adds:
1. The harness fence stays as a generated contract card (flags, role, branch rule, scan). Skills replace SOP prose only. skills/ must be in the sparse worktree cone.
2. Lifecycle split: ideate and build are skills; operate is runtime plus the cost skill; sustain's always-on rules stay on the fence and in CLI gates.
3. Stage 0 also adds synlynk proposal list/approve/hold/revise/drop/reorder/pin wrapping roadmap_studio.py, --json shell-outs, edition show inside using-synlynk, heal/sentinel named in debugging, spec lint in writing-plans, autonomy ladder in agent studio.
4. Companion is the fence voice, not a skill. Nudge names one command or one skill. It must not dispatch, merge, approve, lease, or delete. Home path is the CLI fence plus companion://current. Other channels are renderers.
5. OpenUI (thesysdev/openui, OpenUI Lang) is a later Companion renderer for a closed component library (proof, cost, proposal, job cards) on web and chat. Not Stage 0. No terminal renderer exists in the reviewed docs. CLI stays text. Generated buttons may only call existing gated CLI verbs. Generative layout is allowed. Generative actions are not.

Question: adopt this revision, adopt with named cuts, or reject the revision and keep dec-c2381de2's inventory-only spec?

In 200-400 words, say whether the fence-plus-pointer split is right, whether proposal CLI verbs belong in Stage 0, and whether deferring OpenUI is right. End with a paragraph that starts with "Decision:" and states adopt, adopt-with-cuts, or reject.

Panel note: agy was probed immediately before this sitting with agy -p and returned RESOURCE_EXHAUSTED HTTP 429, retryable false. Agy did not sit. Do not invent an agy vote."
date: 2026-12-09
panel: [claude, codex, grok]
status: approved
---

## Topic
Assess the revised consolidated synlynk native-skill spec. Read it if you can. Otherwise use this brief.

File: docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md
Worktree: /Users/nikhilsoman/dev/synlynk/.worktrees/docs-grok-native-skill-surface
Branch: docs/grok/native-skill-surface-design
Supporting analysis: docs/superpowers/specs/2026-12-09-native-skill-cli-coverage.md
Prior panel dec-c2381de2 already cut using-vizor. Do not reopen the five-skill inventory.

This revision adds:
1. The harness fence stays as a generated contract card (flags, role, branch rule, scan). Skills replace SOP prose only. skills/ must be in the sparse worktree cone.
2. Lifecycle split: ideate and build are skills; operate is runtime plus the cost skill; sustain's always-on rules stay on the fence and in CLI gates.
3. Stage 0 also adds synlynk proposal list/approve/hold/revise/drop/reorder/pin wrapping roadmap_studio.py, --json shell-outs, edition show inside using-synlynk, heal/sentinel named in debugging, spec lint in writing-plans, autonomy ladder in agent studio.
4. Companion is the fence voice, not a skill. Nudge names one command or one skill. It must not dispatch, merge, approve, lease, or delete. Home path is the CLI fence plus companion://current. Other channels are renderers.
5. OpenUI (thesysdev/openui, OpenUI Lang) is a later Companion renderer for a closed component library (proof, cost, proposal, job cards) on web and chat. Not Stage 0. No terminal renderer exists in the reviewed docs. CLI stays text. Generated buttons may only call existing gated CLI verbs. Generative layout is allowed. Generative actions are not.

Question: adopt this revision, adopt with named cuts, or reject the revision and keep dec-c2381de2's inventory-only spec?

In 200-400 words, say whether the fence-plus-pointer split is right, whether proposal CLI verbs belong in Stage 0, and whether deferring OpenUI is right. End with a paragraph that starts with "Decision:" and states adopt, adopt-with-cuts, or reject.

Panel note: agy was probed immediately before this sitting with agy -p and returned RESOURCE_EXHAUSTED HTTP 429, retryable false. Agy did not sit. Do not invent an agy vote.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Fence-plus-pointer split: right.** The fence carries the hard contract: flags, role, branch rule and scan. Those are deterministic and generated, and a headless job can't afford a skill that fails to load. Skills replace only the SOP prose, which is where the token bloat and drift are. This also matches the "invariants always hold" lesson: enforcement stays structural (fence plus CLI gates) and never depends on a skill being loaded. Two conditions apply:
- `skills/` must be in the sparse cone, and a test should assert that. Dispatch worktrees already lose `.github/`, and a silently missing `skills/` would be the same failure.
- The fence must name which skill to load for each lifecycle stage. Otherwise "pointer" is only prose.

Keeping the Companion as the fence voice and not a skill is also right. It has no authority, and the nudge ban on dispatch, merge, approve, lease and delete is the correct boundary.

**Proposal verbs in Stage 0: yes, with a cut.** The skills would reference approve, hold, drop and the rest. Shipping skills that point at verbs reachable only through `roadmap_studio.py` internals would make them unusable. So the verbs belong in Stage 0, on these terms:
- Wrap existing `roadmap_studio.py` logic and add no new semantics.
- `list` and `--json` ship first. The mutating verbs (approve, hold, revise, drop, reorder, pin) go through the same role and merge-authority gates as the studio, enforced in code and tested for refusal when invoked by the wrong role or from a Companion nudge.
- Because approval gates dispatch, the approve verb gets its own named story and a cross-harness review.

Cut from Stage 0: the autonomy ladder in agent studio. It is a new concept, not a surface fix. Fold it into a later stage. Heal/sentinel naming, spec lint and `edition show` are cheap pointer edits and can stay.

**Deferring OpenUI: right.** It has no terminal renderer, and the home path is CLI text. The rule that generative layout is allowed and generative actions are not is sound. Record that rule in the spec now, as a constraint on future renderers, so it isn't relitigated. It needs a closed component schema and a spike before any commitment. Stage 0 doesn't depend on it.

Decision: adopt-with-cuts. Adopt the fence-plus-pointer split, the lifecycle split, the Companion-as-fence-voice rule and the OpenUI deferral. Keep the proposal verbs in Stage 0, but gate the mutating ones in code with refusal tests. Cut the autonomy ladder from Stage 0. Add a sparse-cone test for `skills/` and make the fence name the skill per lifecycle stage. The five-skill inventory from dec-c2381de2 stays closed. Agy did not sit and I record no vote for it.

### codex
[model=default; version=codex-cli 0.174.0]

The fence-plus-pointer split is right. The generated card carries checkout- and harness-specific facts that a static skill cannot reliably supply: role, permitted flags, branch convention and scan results. The existing marker also supports instruction receipts and maintenance commands. Skills are the right place for task procedures, while always-on constraints need runtime enforcement. Adding `skills/` to the sparse cone is necessary for the pointer to work in dispatched worktrees.

Proposal CLI parity belongs in Stage 0. Without it, the proposal skill’s human-gate workflow still depends on Vizor, weakening the CLI-first surface. Wrapping the existing studio helpers is a proportionate way to close that gap, provided the plan verifies each verb against the current studio behavior, preserves human approval and existing authorization checks, and tests both successful and refused transitions. The specification should not imply that naming a command gives Companion authority to execute it.

Deferring OpenUI is also right. The closed component library and gated-action boundary are sensible constraints for a later web or chat renderer, but they do not solve the immediate skill-delivery problem. Keeping the CLI text-based avoids making Stage 0 depend on a Node toolchain or an unverified terminal renderer. Companion’s read-only nudge should point to one owned command or skill; its presentation must not become a second action authority.

The revision is broader than an inventory update, but its additions address dependencies exposed by the coverage analysis. The implementation plan should make fence retention, sparse-worktree visibility, proposal authorization, and Companion’s action limits explicit acceptance tests. Panel approval of this revision would remain distinct from implementation approval.

Decision: **adopt** the revised spec, retaining the prior panel’s five-skill inventory decision and its cut of `using-vizor`. Agy did not sit on this panel; no Agy vote is attributed.

### grok
[model=default; version=grok 1.0.92 (b06756fd6256) [stable]]

I'll read the revised spec and the coverage note, then give a panel decision on the fence split, Stage 0 proposal verbs, and deferring OpenUI.

The fence-plus-pointer split is the right shape. The `<!-- synlynk:harness -->` marker is load-bearing: instruction status, `roles --fix`, and the receipt merge check key off it, and a second pointer marker collides with that writer. The card inside it is generated per harness and per repo — headless flags, the role line, the branch rule, and the scan — so a static skill file cannot hold it. Skills replace the long SOP prose only. Always-on rules, especially "do not commit to main" and the cost breaker, stay on the card as reminders and in CLI gates as enforcement, because a skill runs only when a model loads it. Adding `skills/` to the sparse cone is the same rule: a dispatched worktree that cannot see `skills/synlynk/` does not have the pack. For Grok, Muse, and local, Stage 0 remains the CLI plus that card until a loader exists.

Proposal verbs belong in Stage 0, ahead of any skill text that names them. The first panel removed Vizor as a skill and left the studio as a room `synlynk viz` opens. Approve, hold, revise, drop, reorder, and pin are the human gate, and today they exist only on that room. Companion may nudge one command or one skill, and it may not approve. A nudge that points at a Vizor route, or at a verb the CLI does not expose, is a second instruction channel. Thin wrappers over the existing `roadmap_studio.py` helpers, with `--json` receipts, close that hole without a new store or a new approval policy. `synlynk release` stays a different command. The other unowned commands stay CLI-only.

Deferring OpenUI is right. The reviewed docs show web and chat renderers and a closed component language, and no terminal renderer. Stage 0 is Python calling the installed CLI. OpenUI would add a Node toolchain, and a gateway key for hosted generation, before the proof, cost, proposal, and job cards have verbs to call. The constraints should land now: generative layout is allowed, generative actions are not, and any later button calls a gated CLI verb. Companion stays the fence voice — signal, context, one nudge, one command link — with `companion://current` as the home-harness read. Other channels, including a later OpenUI surface, only render that message.

Agy was probed with `agy -p` immediately before this sitting and returned `RESOURCE_EXHAUSTED` HTTP 429, `retryable false`. Agy did not sit. This vote is grok's alone.

Decision: adopt the revision. Keep the `dec-c2381de2` inventory, including the `using-vizor` cut. Accept the fence as a generated contract card plus one pointer, the ideate/build skill split with operate and sustain left on the runtime and the fence, Stage 0 `synlynk proposal` wrappers around the existing studio helpers, and OpenUI deferred behind the closed-card and no-generative-action constraints.

## Synthesis
Decision: adopt-with-cuts. All three seated voters (claude, codex, grok) agree on the core. Agy did not sit, and I record no vote for it.

**Fence plus pointer: right.** The harness fence stays as a generated contract card holding the flags, role, branch rule and scan. Those are per-harness and per-repo facts, and a static skill can't carry them. The `<!-- synlynk:harness -->` marker also drives `roles --fix`, instruction status and the receipt check, so a second pointer marker would collide with that writer. Skills replace only the SOP prose. Always-on rules stay on the card and in CLI gates, because a skill runs only when a model loads it. Two conditions came out of the panel:
- `skills/` must be in the sparse cone, with a test that asserts it. Dispatch worktrees already lose `.github/`, and a missing `skills/` would be the same silent failure.
- The fence must name which skill to load for each lifecycle stage, so the pointer is more than prose.

The Companion stays the fence voice and not a skill. Its nudge names one command or one skill. It must not dispatch, merge, approve, lease or delete.

**Proposal verbs in Stage 0: yes.** The skills would name approve, hold, revise, drop, reorder and pin. Today those verbs are reachable only through the studio and Vizor, so the skills would be unusable without them. The verbs go in as thin wrappers over `roadmap_studio.py`, with `--json` receipts and no new store or approval policy. The conditions are:
- Mutating verbs go through the same role and merge-authority gates as the studio, enforced in code.
- Refusal tests cover a wrong role and a Companion-originated call.
- Approve gets its own named story and a cross-harness review, because approval gates dispatch.

**Deferring OpenUI: right.** The reviewed docs show no terminal renderer, and it would add a Node toolchain before the cards have verbs to call. Record the constraint now so it isn't relitigated. Generative layout is allowed. Generative actions are not. Any later button calls an existing gated CLI verb.

**Named cuts:**
1. Move the autonomy ladder in agent studio out of Stage 0. It is a new concept, not a surface fix, and only claude raised it. Codex and grok did not, so you may overrule this cut.
2. Keep the heal/sentinel naming, spec lint and `edition show` in Stage 0. They are cheap pointer edits.

The `dec-c2381de2` five-skill inventory stays closed, and the `using-vizor` cut stands.

I haven't edited the spec or recorded this decision. Say if you want me to apply the cuts and run `synlynk decide --record`.

## Decision
Decision: adopt-with-cuts. All three seated voters (claude, codex, grok) agree on the core. Agy did not sit, and I record no vote for it.

> Signatures: see 2026-12-09-assess-the-revised-consolidated-synlynk.json
