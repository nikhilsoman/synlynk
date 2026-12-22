# Native skill surface — audit

**Date:** 2026-12-09
**Audited design:** [`docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md`](2026-11-18-synlynk-native-skill-design.md)
**Response:** [`docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md`](2026-12-09-synlynk-native-skill-surface-design.md)

This audit checks the original skill inventory against the native surface a harness has to share if every Synlynk user is to get the same experience. It does not reopen the original decision to fork Superpowers ceremonies into one tree and to turn `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, and `.cursorrules` into thin pointers.

## What was checked

- The original architecture tree: 13 ceremony skills, `using-synlynk`, and four unique skills (`using-agent-studio`, `using-github`, `managing-work-items`, `using-memory-and-devlogs`). `using-vizor` was deferred.
- The command tree in `synlynk/cli.py` and the trigger registry in `AI_INSTRUCTIONS.md`.
- Vizor rooms in `synlynk/viz/home.py` and Proposal Studio in `synlynk/viz/roadmap_studio.py` (`proposal_studio.html`).

The original tree took the Superpowers ceremony list as the spine and added four policy clusters. That covers how a session writes a plan, tests, and a review. It does not cover the Synlynk surface those ceremonies call, and it does not cover the surface that exists only in Synlynk.

## Gaps

| Native surface | What the original tree said | What was missing |
|---|---|---|
| Dispatch | A shell-out example. Routing mentioned inside `dispatching-parallel-agents`. The GOVERNS gate mentioned inside `using-agent-studio`. | The one-job procedure: link, pack, choose a measured harness, dispatch, watch `jobs`, and refuse to call an unverified effect done. Fan-out is a different task. |
| Proposal / Roadmap Studio | `managing-work-items` mentioned `roadmap.md` as a generated file and the drift gate. | The studio itself: multi-source proposals and approve, hold, revise, drop, reorder, pin. `synlynk tpm` and `synlynk maintainer` never appear. |
| Capability and cost | Floor of 5 named as a property of the allocation table inside `using-agent-studio`. `cost log` appears once in a shell-out list. | `synlynk capability report`, `synlynk score`, the rule that fewer than 5 samples is unmeasured, the breaker, actual versus estimate, and quota headroom (`synlynk quota`). |
| Context | Not named. | `synlynk scan`, `synlynk pack`, `synlynk context pack`, `synlynk impact`, graph refresh, domain status, the two token ceilings. |
| Intent, goals, stories | Goals folded into `managing-work-items` in one clause. The live instruction file suggests `goal create` at the end of a spec. | `synlynk intent capture`, backlog triage, and story claim, ready, and done as the path from a sentence to a dispatchable unit. |
| Decide | Not named. | `synlynk decide`, including the rule that a recorded panel is not execution approval. |
| Vizor | Deferred, and only for the cross-repo map update. | Agent Studio, Proposal Studio, Architect Map, Effort & Cost, Efficiency, Infra View. `synlynk viz` is how a harness opens them. |
| Setup | Not named. | `init`, `new`, `start`, `quickstart`, `scan`, `doctor`, `onboard`. Greenfield and brownfield are different entries. |
| Constitution in session | Not named. | `synlynk bearings`. Laws stay out of skill titles. The card still has to load on every harness. |
| Live issues | Not named. | The Sev1, Sev2, and Sev3 SOP in `AI_INSTRUCTIONS.md` has no skill to land in. |
| Swarm lease | Not named. | `synlynk swarm lease`, `status`, and `destroy`. Real capacity control, and easy to invent stories about when the ledger is empty. |
| Domain packs | Deferred as a future registry of industry skills. | `synlynk domain list`, `inspect`, and `status` are already a core read. Authoring a pack is still future work. Reading the active pack is not. |

## What this audit does not ask for

One skill per command. The original spec refused that, because it recreates the duplicated-instruction problem at skill granularity. Marketing ceremony, testbed, relay and mesh operations, media generation, edition and quote commands, credit grants, backup, and spike eval are real CLI surface and are not part of the shared experience this pack unifies.

## Disposition

The updated design answers this table with five new skills (`setting-up-synlynk`, `dispatching-work`, `using-proposal-studio`, `using-capability-and-cost`, `using-context`), tighter boundaries on `using-agent-studio` and `managing-work-items`, and four subsections inside ceremonies that already exist (`brainstorming`, `systematic-debugging`, `verification-before-completion`, `dispatching-parallel-agents`). `using-synlynk` gains bearings and the Vizor room map. A sixth skill, `using-vizor`, was proposed from the Vizor row and cut by decide panel `dec-c2381de2`: the room map stays, the skill does not. GOVERNS, goals, intent, cost, swarm, and domain reads stay folded into the skills named above.
