# synlynk-Native Skill — Design

## Status

Design approved via brainstorm, 2026-11-18. Separate spec from, and sequenced **after**,
`docs/superpowers/specs/2026-11-18-harness-routing-manifest-mechanics-design.md` (PR #5369) — does not block
and is not blocked by that work. Closes the "fold in vs. defer" question on issue #5367 (folded in, as the
structural centerpiece of this spec, not patched separately).

**Amendment 2026-12-02.** The absorb-and-fork decision stands. The skill inventory in that decision does
not cover the native surface a harness must share if every user is to get the same Synlynk. Section
"Native surface audit" is the gap list and the expanded tree. It is part of this design, not a follow-up
ticket. The 2026-11-18 plan (`docs/superpowers/plans/2026-11-18-synlynk-native-skill.md`) still describes
the original 13+4 inventory and has to be revised before implementation of the added skills.

## Problem Statement

Two related problems, both load-bearing enough to fix together:

1. **Instruction-file duplication (issue #5367).** synlynk's own SOPs/ceremonies are hand-written into
   `CLAUDE.md` and then separately, manually, hand-duplicated into `AGENTS.md`, `GEMINI.md`, `.cursorrules`.
   There is no mechanical guarantee a rule added to one reaches the others. A recent example: the
   "plan committed → generate GOVERNS-linked stories autonomously" rule (this same harness-parity thread)
   had to be hand-copied across files with no enforcement that it actually was.

2. **External dependency on `superpowers` for the ceremony/process layer.** synlynk currently relies
   entirely on the third-party `superpowers` marketplace plugin (brainstorming, writing-plans, TDD,
   debugging, worktrees, subagent-dispatch, code review) for *how work gets done*, while synlynk's own
   `CLAUDE.md`/`AI_INSTRUCTIONS.md` only govern *synlynk-specific policy* layered on top. synlynk is
   heading toward Intent-Based Product Development with its own evolving constitution and invariant set
   (Agent Studio charters, GOVERNS, empirical capability routing) that is not guaranteed to stay aligned
   with superpowers' own evolution, since the two are maintained independently with no coordination.

## Why now, and why absorb rather than depend

**Measured split (this brainstorm, by line count of content actually loaded in a synlynk session):**

| Source | Lines | Share | What it is |
|---|---|---|---|
| superpowers (14 skills) | 3,207 | ~82% | Generic, domain-agnostic SWE craft methodology (TDD mechanics, debugging method, plan format, worktree hygiene) |
| synlynk-unique (`CLAUDE.md` + `AI_INSTRUCTIONS.md`, de-duplicated) | ~697 | ~18% | Fast-evolving, non-negotiable governance (GOVERNS linkage, cross-harness+model review, cost-capture provenance, capability-based routing) |

The 82% superpowers provides is low-churn commodity craft (MIT-licensed, safe to fork) that rarely changes.
The 18% synlynk provides is small but is the part that actually constitutes synlynk's "constitution" and is
under active revision in this very PR thread. Absorbing the 82% costs little to maintain going forward;
continuing to depend on it externally risks the 82% and the 18% drifting apart with no mechanism to catch it.

**Prior evaluations checked (none directly answers this question, surfaced for the record):**
- `docs/superpowers/specs/2026-06-27-bs7-skill-pack-interoperability-design.md` (BS-7) — proposed synlynk and
  skill packs coexist at separate layers via a `git-drift` fencing tool. Never built; answers a *coexistence*
  question, not an *absorption* question.
- `project-docs/decisions/2026-11-09-decide-panel-agent-role-management-agent.md` (`dec-0d41e039`) — decided
  synlynk's *tool/control-plane* distribution surface should be a thin MCP server, not a skill pack. Answers
  the control-plane distribution question, not the instruction-loading question this spec addresses.
- `docs/strategy/deepseek-harness-and-over-the-horizon-expansion.md` — a parked, unexplored one-line mention
  of an Antigravity-IDE-only native skill pack. Too narrow to have evaluated this question.

## What makes `superpowers` universal and consistent across harnesses

Inspected directly (`~/.claude/plugins/cache/superpowers-marketplace/superpowers/5.1.0/`). Not "hooks per
verb" — five concrete, reusable mechanisms:

1. One canonical `skills/` markdown tree — content authored once.
2. Thin per-harness manifest adapters sitting side by side (`.claude-plugin/plugin.json`,
   `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `gemini-extension.json`) — each just points
   that harness's native loader at the same shared content; none duplicates it.
3. One `SessionStart` hook (`hooks/hooks.json`, firing on `startup|clear|compact`) that forcibly injects a
   single meta-skill (`using-superpowers`) establishing the hard rule "if a skill might apply, you must
   invoke it" — this is the actual adherence mechanism, not per-verb hooks.
4. A tool-name translation layer (`skills/using-superpowers/references/{codex,copilot,gemini}-tools.md`) so
   skill prose written against Claude Code's tool names still resolves on a harness with different tool
   names.
5. Root `CLAUDE.md`/`GEMINI.md` are thin pointers into the one shared tree, not separate copies.

This spec replicates mechanisms 1–5 for synlynk's own content.

## Decision: absorb, don't depend (and don't half-measure)

Considered and rejected during brainstorm: (a) complementary-only (synlynk skill covers only synlynk SOPs,
keep depending on superpowers for ceremonies) — rejected because it leaves synlynk's adherence story split
across two independently-evolving sources, the exact risk this spec exists to close; (b) thin wrappers that
delegate to superpowers' skills for anything overlapping — rejected because it only works when superpowers
happens to be installed, which is not guaranteed on every harness/marketplace.

**Decision: fork and adapt.** synlynk's own skill tree bundles its own versions of the ceremonies it
currently gets from superpowers, with synlynk's SOPs woven directly into the relevant step of each ceremony
rather than cross-referenced from a separate file. superpowers becomes optional/redundant once this ships.
superpowers is MIT-licensed; fork is legally clean. synlynk credits it as reference origin in the new tree's
top-level README.

## Architecture

One canonical tree, mirroring superpowers' proven shape:

```
skills/synlynk/
  using-synlynk/SKILL.md                    # meta-skill, forced-injection via SessionStart hook
  # --- forked ceremonies (superpowers-derived, synlynk SOPs baked in) ---
  brainstorming/SKILL.md
  writing-plans/SKILL.md                    # + GOVERNS-linkage step baked in
  writing-skills/SKILL.md
  test-driven-development/SKILL.md
  systematic-debugging/SKILL.md
  using-git-worktrees/SKILL.md              # + synlynk worktree-naming convention baked in
  subagent-driven-development/SKILL.md
  dispatching-parallel-agents/SKILL.md      # fan-out only; one job goes to dispatching-work
  finishing-a-development-branch/SKILL.md   # + worktree hygiene sweep baked in
  requesting-code-review/SKILL.md           # + cross-harness+model review rule baked in
  receiving-code-review/SKILL.md
  verification-before-completion/SKILL.md   # + effect-verified completion, not exit 0
  executing-plans/SKILL.md
  # --- synlynk-unique skills ---
  setting-up-synlynk/SKILL.md               # init / new / scan / doctor, greenfield vs brownfield
  dispatching-work/SKILL.md                 # one job: route, pack, dispatch, jobs, proof, capacity
  using-proposal-studio/SKILL.md            # proposals, approve/hold/revise/drop/reorder/pin
  using-capability-and-cost/SKILL.md        # ratings matrix, n≥5, spend, ceiling, cost log
  using-context/SKILL.md                    # scan, pack, impact, domain slice, token ceilings
  using-vizor/SKILL.md                      # which room to open; does not restate the other skills
  using-agent-studio/SKILL.md
  using-github/SKILL.md
  managing-work-items/SKILL.md              # intent, goals, stories, backlog, generated roadmap views
  using-memory-and-devlogs/SKILL.md
.claude-plugin/plugin.json
.codex-plugin/plugin.json
.cursor-plugin/plugin.json
gemini-extension.json
hooks/hooks.json                            # SessionStart → inject using-synlynk
```

### Synlynk-unique skills

Clustered by recurring task shape, not by subsystem noun. The 2026-11-18 list of four left the execution
contract, the proposal gate, the capability/cost matrix, and context packing unnamed. Those are the tasks
a harness actually performs. They are skills of their own. GOVERNS, goals, and "agents" stay folded, and
the skill that owns each one is named here so a later edit cannot drop them quietly.

**Added 2026-12-02**

- **setting-up-synlynk** — the shared first hour. Brownfield: `synlynk init` only when the repo has no
  Synlynk state, then `synlynk scan`, `synlynk doctor`, `synlynk onboard` when artifacts are broken.
  Greenfield: `synlynk new`, and do not point a blank canvas at brownfield scan as if code already existed.
  `synlynk quickstart` is the path that ends in one verified dispatch. This skill does not re-explain
  dispatch, context, or cost. It ends by pointing at those skills.
- **dispatching-work** — one unit of work. Required procedure, in order: linked goal or story (the GOVERNS
  preflight; fail closed when the workspace is in enforce mode), context pack from `using-context`,
  harness and model from `using-capability-and-cost`, `synlynk dispatch` as the role that owns the work,
  then `synlynk jobs` / `synlynk logs`. Completion language follows the effect check. Exit 0, an empty
  diff, `unknown`, and an unverified GitHub write are not success. `synlynk jobs handoff` is the stall
  path. Capacity is the last section, not a separate skill: default is the machine already in use;
  `synlynk swarm lease` is for a run that should not stay on the laptop, with idle timeout, dead-agent
  watchdog, and max duration. Never describe a leased machine that `synlynk swarm status` does not show.
  `dispatching-parallel-agents` remains the fan-out skill and must point here for a single job.
- **using-proposal-studio** — the human gate on the next slice. Open Proposal Studio (`proposal_studio.html`
  in Vizor; the nav label may still say Roadmap Studio). Proposals already exist from TPM and maintainer
  sweeps. The gestures are the ones the studio already implements: approve, hold, revise, drop, reorder,
  pin. Approve is the release gesture for a proposal. This skill does not hand-edit `roadmap.md` or
  `todo.md`, and it does not invent a second release wizard. `synlynk tpm wake` and `synlynk maintainer wake`
  are how proposals get produced. The skill tells the harness to read and act on them, not to reimplement
  the sweep.
- **using-capability-and-cost** — the matrix, read from the ledger, not from a static table in the skill
  text. Before naming a harness for a task type, run `synlynk capability report` (or `synlynk score list`
  when the question is one story). State harness, model, task type, sample count, and quality only when
  that pair has at least 5 samples. Below that, say unmeasured and leave the choice inside the eligible
  set. Cost is the same skill: `synlynk cost log` for work this session did outside a dispatched job,
  `synlynk status` for the ceiling, and stop when the circuit breaker trips. Actual versus estimate is
  reported from `cost_entries`. The skill must not invent a dollar figure or a quality score.
- **using-context** — what the run is allowed to see. `synlynk scan` refreshes the code graph and the doc
  sidecar. `synlynk pack` (and `synlynk context pack`) builds the pack. `synlynk impact` answers blast
  radius. `synlynk domain status` names the active domain pack and the slice size. Ceilings that are
  already law stay in the skill as numbers the harness must not exceed: about 3,000 tokens for the code
  pack, 1,500 for a domain slice. The skill shows a receipt (sources and counts). It does not browse the
  graph or author a new pack. Domain-pack *authoring* stays deferred, below.
- **using-vizor** — promoted out of the deferred list. Vizor is the shared visual surface, not a
  cross-repo footnote. This skill is a room index and nothing else: Proposal Studio → `using-proposal-studio`,
  Agent Roles → `using-agent-studio`, Architect Map and the product/logical/world views → `using-context`,
  Effort & Cost and Efficiency → `using-capability-and-cost`, Infra View → the capacity section of
  `dispatching-work`. Open it with `synlynk viz`. The Workspace Map update protocol stays a conditional
  step inside `finishing-a-development-branch`, which is the only place a cross-repo edge changes.

**Original four, with the gaps closed by the skills above**

- **using-agent-studio** — roles, charters, `synlynk agent`, `synlynk fleet list|apply`, and who is
  actually staffed. The allocation table and the floor of 5 are enforced in `using-capability-and-cost`.
  The GOVERNS preflight is enforced in `dispatching-work`. This skill does not restate either procedure.
  It does say which role is accountable for the dispatch.
- **using-github** — gh role-shim, non-author review, cross-harness+model review, `synlynk policy
  check-merge`, `--requires-gh-write`, personal token off limits. Unchanged in scope.
- **managing-work-items** — intent through stories. `synlynk intent capture` and `synlynk intent list`
  are the capture step. Decomposition and classification land as goals and stories (`synlynk goal`,
  `synlynk story`, `synlynk backlog`), linked before dispatch. `roadmap.md` and `todo.md` are rendered
  views from `state.db`. The drift gate stays here. The "plan committed → generate GOVERNS-linked
  stories" rule stays here. The human accept/reject of a packaged proposal is `using-proposal-studio`,
  not this skill.
- **using-memory-and-devlogs** — anti-amnesia checkpoints, devlog format, memory conventions. Unchanged.

**Required subsections inside forked ceremonies** (still not new skills):

- **brainstorming** records a real dilemma with `synlynk decide`. The ledger status `approved` means the
  panel spoke. It is not permission to implement. `--record` is used only when the operator asked to
  record.
- **systematic-debugging** carries the Live Issues SOP already in `AI_INSTRUCTIONS.md`: declare severity,
  no fix before the cause is confirmed, Sev1 gets an RCA doc. That SOP is Synlynk policy and is currently
  absent from the skill tree.
- **verification-before-completion** requires the effect check. A green job status with
  `effect_state=unknown` is not verification.
- **using-synlynk** stays a map. It also states the session rules that have no task shape of their own:
  home versus dispatched, constitutional bearings (`synlynk bearings` / `synlynk session bearings`) as
  outcomes rather than law numbers, and which of the skills above to open. It does not copy their
  procedures.

**Explicitly not separate skills:** `using-GOVERNS`, `using-goals`, `using-intent`, `using-dispatch` as a
second name beside `dispatching-work`, `using-cost` beside `using-capability-and-cost`, `using-agents`,
`using-swarm`, `using-domain`. Each of those phrases is owned by a skill named above.

**Still not in this tree** (present in the CLI, not part of the shared experience this pack unifies):
marketing ceremony, testbed, relay and mesh operations, media generation, edition and IBPD quote
commands, credit grants, backup and state quarantine, spike eval. A harness that needs one of these
reads `synlynk help`. The skill pack does not teach them.

## Native surface audit (2026-12-02)

The original tree took the Superpowers ceremony list as the spine and added four policy clusters. That
covers how a session writes a plan, tests, and a review. It does not cover the Synlynk surface those
ceremonies call, and it does not cover the surface that exists only in Synlynk. The check was the
command tree in `synlynk/cli.py`, the trigger registry in `AI_INSTRUCTIONS.md`, and the Vizor rooms in
`synlynk/viz/home.py` plus `proposal_studio.html`.

| Native surface | What the original tree said | What was actually missing |
|---|---|---|
| Dispatch | A shell-out example. Routing mentioned inside `dispatching-parallel-agents`. GOVERNS gate mentioned inside `using-agent-studio`. | The one-job procedure: link, pack, choose a measured harness, dispatch, watch `jobs`, and refuse to call an unverified effect done. Fan-out is a different task. |
| Proposal / Roadmap Studio | `managing-work-items` mentioned `roadmap.md` as a generated file and the drift gate. | The studio itself: multi-source proposals and approve, hold, revise, drop, reorder, pin. `synlynk tpm` and `synlynk maintainer` never appear. |
| Capability and cost | Floor of 5 named as a property of the allocation table inside `using-agent-studio`. `cost log` appears once in a shell-out list. | `synlynk capability report`, `synlynk score`, the rule that fewer than 5 samples is unmeasured, the breaker, actual versus estimate, and quota headroom (`synlynk quota`). |
| Context | Not named. | `synlynk scan`, `synlynk pack`, `synlynk context pack`, `synlynk impact`, graph refresh, domain status, the two token ceilings. |
| Intent, goals, stories | Goals folded into `managing-work-items` in one clause. The live `AI_INSTRUCTIONS.md` lifecycle block suggests `goal create` at the end of a spec. | `synlynk intent capture`, backlog triage, and story claim/ready/done as the path from a sentence to a dispatchable unit. |
| Decide | Not named. | `synlynk decide`, including the rule that a recorded panel is not execution approval. |
| Vizor | Deferred, and only for the cross-repo map update. | Agent Studio, Proposal Studio, Architect Map, Effort & Cost, Efficiency, Infra View. `synlynk viz` is how a harness opens them. |
| Setup | Not named. | `init`, `new`, `start`, `quickstart`, `scan`, `doctor`, `onboard`. Greenfield and brownfield are different entries. |
| Constitution in session | Not named. The spec predates treating bearings as the session card. | `synlynk bearings`. Laws stay out of skill titles. The card still has to load on every harness. |
| Live issues | Not named. | The Sev1/Sev2/Sev3 SOP in `AI_INSTRUCTIONS.md` has no skill to land in. |
| Swarm lease | Not named. | `synlynk swarm lease|status|destroy`. Real capacity control, easy to invent stories about when the ledger is empty. |
| Domain packs | Deferred as a future registry of industry skills. | `synlynk domain list|inspect|status` is already a core read. Authoring a pack is still future work. Reading the active pack is not. |

The expanded tree above is the response. Six skills were added. `using-agent-studio` and
`managing-work-items` gained explicit boundaries so they no longer silently own routing, cost, and
proposals. `using-synlynk` gained bearings and the room map. Four forked ceremonies gained one Synlynk
subsection each. Nothing else in the CLI was promoted into a skill.

## Content scope — Stage 0 (this spec's deliverable)

- Fork and adapt the 13 ceremony skills listed above, including the four required Synlynk subsections
  (decide, live issues, effect check, and the single-job pointer inside `dispatching-parallel-agents`).
- Author `using-synlynk` and the ten synlynk-unique skills listed in the architecture tree. The original
  four remain. The six from the 2026-12-02 audit are `setting-up-synlynk`, `dispatching-work`,
  `using-proposal-studio`, `using-capability-and-cost`, `using-context`, and `using-vizor`.
- `using-synlynk` + the per-harness manifest adapters + `hooks/hooks.json` replace the current
  `CLAUDE.md` "Harness Instructions" section and `AI_INSTRUCTIONS.md` as the single source of truth.
  `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`/`.cursorrules` become thin generated pointers into this tree —
  this is the structural fix for issue #5367 (closes it, not a templating patch on top of it).
- All control-plane operations referenced by any skill (`synlynk dispatch`, `synlynk pr check`,
  `synlynk cost log`, `synlynk policy check-merge`, `synlynk story done`, `synlynk checkpoint`, etc.) are
  invoked via Bash shell-outs to the already-installed `synlynk` CLI, exactly as today. **Zero new
  packaging, zero new runtime infrastructure in this spec.**
- `using-synlynk`'s own content is kept deliberately thin — a map of what skills exist and when to reach
  for them — not a copy of today's full CLAUDE.md. The deep procedural content lives in the individual
  skills, loaded on demand, which is the actual point of this migration (today's CLAUDE.md is always-loaded
  regardless of relevance; a skill tree is not).

## Deferred stages (referenced, not designed here)

- **Stage 1 — skill + registered MCP server.** Once the already-decided (`dec-0d41e039`) thin synlynk MCP
  server (dispatch/pr-check/GOVERNS/cost/charter as typed tools) exists, the same plugin manifests register
  it, upgrading shell-outs to typed tool calls where it matters. Additive; does not require redoing Stage 0.
- **Stage 2 — full control-plane bundling.** Plugin install also bootstraps the python daemon/state.db/
  worktree hooks, so "install one plugin" suffices on a fresh machine with no separate `pipx install
  synlynk` step. Most packaging-heavy stage; explicitly not critical right now per the project owner.
- **Domain/industry skill packs** (legal, fintech, healthcare, and so on, selected by charter binding).
  Same file format as the universal tree, distributed as optional registry entries, not bundled by
  default. Reading the active pack is in `using-context` (`synlynk domain status`). Authoring and
  distributing new packs is still not designed here.
- **Issue #5353** (cross-harness instruction-adherence verification, "Spec B" of the harness-parity thread) —
  out of scope here. This new mechanism is the natural thing to verify once it exists, but that verification
  design is separate future work.

## Out of scope (explicit)

- Any change to the harness-routing-manifest-mechanics work in PR #5369 — fully independent.
- Building the dynamic domain-pack discovery/charter-binding loader (considered as "Approach 2" during
  the original brainstorm, rejected for Stage 0 as the highest-risk, most build-before-value option).
  The 2026-12-02 amendment does not reverse that. `using-context` only reads pack status.
- Teaching the CLI surfaces listed under "Still not in this tree."
- Retiring or modifying the `superpowers` plugin itself — this spec forks content, it does not touch the
  installed superpowers plugin or ask users to uninstall it.

## Tech debt / follow-up tickets

- File a ticket for domain/industry skill pack design, once Agent Studio's Capability Registry is further
  along (referenced, not filed as part of this spec — no immediate action needed).
