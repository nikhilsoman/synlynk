# Positioning and UX Shape — Brainstorm, Restarted

**Status:** Open brainstorm. Round 1 from the first pass still stands. Rounds 2–6 of that pass are withdrawn.
**Date:** 2026-12-02
**Branch:** `docs/grok/positioning-ux-brainstorm`
**Supersedes:** the skill-first door and the "hide the graphs" recommendation in the first pass of this same file. The evidence appendix at the bottom still holds.

---

## 0. Why this restarts

The first pass answered a category complaint (skill vs. OpenCode-class IDE) by proposing a new front door. The guardrails below aim at something smaller: use the studios and setup we already ship, in lifecycle order, so a person can see three capabilities that are already in the ledger and the engine.

The public sentence from Round 1 stays the acquisition sentence:

> Synlynk runs product work across the agents you already use. You see what was asked, who did it, what changed, and what it cost.

The restart decides how that sentence is **shown**, under a minimal diff.

---

## 1. Guardrails

These constrain every later round. A proposal that breaks one is out.

1. **Minimal change.** The target is a guided path through existing setup and Vizor rooms. New screens, a new visual system, and a new command set are out of scope. A change is allowed only where a lifecycle stage has no existing visual, or where an existing visual does not show one of the three proofs.
2. **Three proofs, on every stage.** The walk exists to show:
   - **Context** — what was packed, from which graph, under which ceiling (code graph, doc/intent graph, domain slice).
   - **Competency** — which harness and model fit this unit of work, at task-type granularity, from measured ratings rather than a static table.
   - **Cost** — what this stage has spent and what ceiling it sits under.
3. **One project story.** The walk is either a greenfield project or a brownfield project. The stages are the same. The entry differs.
4. **Fixed lifecycle order.**
   1. Intent: discovery, capture, decomposition, classification.
   2. Translation: intent into design, then into a plan.
   3. Delivery: execution, validation, release, sustenance.
5. **The rooms we show, in this order.** Synlynk Setup. Industry and domain mapping. Graph population by sweeps. Domain packs chosen in onboarding or config. Roadmap / Proposal Studio. Agent Studio. Infra fleets. Cost and competency stay visible inside those rooms, not as a separate tour.
6. **Laws and invariants stay in force and off the script.** Effect-verified completion, the spend breaker, fail-closed routing, one ledger, human attribution, and linked intent do not get redesigned. The walk shows their outcomes (a diff that was checked, a ceiling, a named agent, a goal).

---

## 2. What "minimal" maps onto

Vizor already has the rooms. The nav in `synlynk/viz/home.py` is Overview, Board, Gantt, Roadmap Studio, Architect Map, Infra View, Product / Logical / World, Effort & Cost, Efficiency, Observatory, Agent Roles. Proposal Studio is generated as `proposal_studio.html` (`synlynk/viz/roadmap_studio.py`) and generalizes the roadmap board across TPM and maintainer sources. Agent Studio is `roles.html` plus the role-operations panel. Efficiency already draws a fleet card (mode, attached count). Effort & Cost is the spend room. Graph refresh is already a write route.

Greenfield already has the lifecycle in the terminal (`synlynk/greenfield/orchestrator.py`):

| Stage | What it does today | Where it is visible |
|---|---|---|
| 0 Fleet discovery | Probe harnesses on PATH | Terminal banner |
| 1 Product definition | PM turns raw intent into a thesis, arc, and goal | Files on disk |
| 2 Architecture | Architect drafts a design and isolates one dilemma | Files on disk |
| 3 Decide | Panel records a decision | Decision file |
| 4 Breakdown | TPM writes the plan and the task list | Files on disk |
| 5 First win | Dev and QA produce a checked scaffold | Terminal, then files |

Brownfield already has scan, `init --brownfield`, the code graph, the doc sidecar, and the v0.40 tri-graph. Domain choice is `synlynk domain` and pack JSON, not a Vizor page. Intent capture exists as `POST /api/intent/capture` and as 255 GitHub-sourced rows in this workspace's ledger. Swarm lease exists as a CLI and has **zero** rows in that ledger.

So the gap is not missing studios. The gap is that the lifecycle and the three proofs are not one path. Greenfield's stages 0–5 never open Vizor. Domain, context receipts, and granular competency are real in the engine and weak or absent in the nav.

---

## 3. The walk

One stepper. Same seven beats for both entries. Each beat names the existing room, the proof that beat must show, and the smallest change that makes the proof visible. "None" means the beat can be demonstrated by navigation and seed data alone.

| Beat | Lifecycle | Room we already have | Proof that beat is responsible for | Smallest change |
|---|---|---|---|---|
| 1 | Intent discovery and capture | Setup, then the intent action that already posts to `/api/intent/capture` | Context: the words captured, and the repo or blank canvas they attach to. Cost: $0 so far, ceiling shown. | Put the existing intent capture on the setup completion screen. Greenfield stage 1 already writes the thesis; show that thesis, do not write a second one. |
| 2 | Decomposition and classification | Roadmap / Proposal Studio columns, fed by the TPM breakdown (greenfield stage 4, or a brownfield sweep) | Competency: each classified unit shows the task type and the harness×model the ratings would pick. | A line on each existing proposal card: task type, recommended harness, model, and the sample count behind the rating. Read `capability_ratings`. Do not add a new router. |
| 3 | Industry / domain mapping | Onboarding or config, then `synlynk domain` | Context: which pack, which slice, token count against the 1,500 ceiling. | One block on the setup screen that calls the existing domain status. No new pack editor. |
| 4 | Graph population | Architect Map, plus Product / Logical / World after a sweep (`synlynk scan`, graph refresh) | Context receipt: code nodes, doc nodes, domain nodes, and the packed token total against the 3,000 ceiling. | A receipt panel on Architect Map fed by the existing graph manifest and `synlynk context pack`. No new graph. |
| 5 | Design and plan | The design and plan greenfield already writes, opened beside Proposal Studio | Context: which docs and symbols the plan was allowed to see. Cost: estimate for the proposed stories. | Deep-link the existing spec and plan paths from the proposal. Estimates already live on cost rows and proposal packaging. |
| 6 | Execution and validation | Agent Studio (`roles.html`) for who ran it; Board for the work; proof is the effect check | Competency: who was assigned vs. who was recommended. Context: the pack that run used. Validation: verified diff, or an honest non-success. | Assignment and result lines on the existing role card and board card. Status vocabulary stays the ledger's. |
| 7 | Release and sustenance | Proposal Studio gestures that already exist (`approve`, `hold`, `revise`, `drop`, `reorder`, `pin`). Infra View for where it can run. Effort & Cost for the bill. | Cost: actual vs. estimate for the released slice, and the capacity ceiling. Competency: a one-line update to the rating from that run. Sustenance: the maintainer proposal source already on Proposal Studio. | Label the existing approve gesture as the release gate. Add the actual-vs-estimate pair to Effort & Cost for this project only. Infra View always includes a lease panel: local fleet, lease status, and the existing lease limits. Zero leased machines renders as "No machine leased. Capacity is local." The panel does not invent running servers. |

Beats 3 and 4 are where deep context is shown. Beat 2 and beat 6 are where granular competency is shown. Beats 1, 5, and 7 are where cost is shown. Every beat still carries the other two proofs as a single strip, so the three never become three different products.

### The strip

One persistent strip on the rooms in the table, not a new information architecture:

- **Context** — sources and token counts.
- **Competency** — harness, model, task type, n, and the reason the rating won.
- **Cost** — spent, estimate, ceiling.

If a number is missing, the strip says it is not measured yet. It does not invent a score. This matches the ledger we already read: most terminal effects are unverified, many jobs have no role, and review-cycle averages are not yet a useful signal. The walk is not allowed to hide that.

### What we will not build for this

- A skill-shaped product, a new IDE shell, or a sixth lifecycle stage.
- A graph browser that is separate from Architect Map.
- A swarm map or a second infra product. The lease panel lives on the existing Infra View. It is always visible, including when nothing is leased.
- A second intent store. Capture stays `intent_captures`.
- New constitution copy on these screens.

---

## 4. Greenfield and brownfield

The rail is the same. The seed is not.

**Greenfield** (`synlynk new`, stages 0–5). Intent is the whole beginning, because there is no code yet. Graphs are thin until stage 5 writes files. Competency is "who is on PATH, and who we would route to." Cost is an estimate until the first-win run. This entry is the right filmed story when the audience is a founder with a blank canvas.

**Brownfield** (scan, brownfield init, existing repo). Intent is a change against a populated graph. Context is the proof that matters: sweeps fill Architect Map, the doc sidecar, and the domain slice, and the receipt shows a real token cut. Competency and cost can use history if the repo has been run under Synlynk; on a stranger's repo they start unmeasured and the strip says so. This entry is the right filmed story when the audience needs to believe the context claim.

**Recommendation.** Script **brownfield first**. The guardrail that asks us to show off deep context cannot be satisfied by an empty canvas. Greenfield stays the second entry on the same stepper, with stage 0–5 as the intent and design beats and with the graphs filling only after files exist. We do not maintain two UIs.

---

## 5. Approaches

### A — Script only

A written click-path over today's nav. No product change. Setup, domain CLI, scan, Architect Map, Proposal Studio, Agent Roles, Infra, Effort & Cost.

This respects minimalism and misses the guardrail. The three proofs are not on the rooms. A narrator has to say them. That is a demo, and it will fall over the moment someone clicks without the narrator.

### B — One strip, existing rooms (recommended)

Add the strip and the few lines in the table (card recommendation, domain block on setup, receipt on Architect Map, actual-vs-estimate on Effort & Cost, release label on the existing approve control). Deep-link greenfield's existing files into Proposal Studio. No new room.

This is the smallest change that makes the walk true when someone drives it alone. It reuses ratings, cost rows, graph manifests, domain status, and proposal gestures that are already implemented.

### C — A new Journey Studio

One new canvas that embeds the other rooms. Easier to make pretty, and it is a new product surface. That violates guardrail 1 while the rooms we would embed already exist.

---

## 6. How this meets the sentence we already locked

Round 1 asked for a studio where you see what was asked, who did it, what changed, and what it cost. The restarted walk is that studio, told in lifecycle order:

- What was asked: beats 1 and 2 (intent and classified units).
- Who did it: beats 2 and 6 (recommendation and assignment, by harness and model).
- What changed: beat 6 (verified effect) and beat 4 (the graph the change was made against).
- What it cost: the strip, with Effort & Cost as the place the numbers are allowed to get detailed.

The earlier recommendation to finish a personal skill first is withdrawn. A skill can deep-link into this walk later. It is not the thing we change first.

---

## 7. Rounds still open

Answer these in order. Each answer is a sentence in the decision log. If an answer needs a new subsystem, it fails guardrail 1 and we pick the smaller option.

1. **Entry.** Brownfield first (recommended), or greenfield first.
2. **Strip contents.** Confirm the three fields, and confirm that missing measurements render as "not measured yet."
3. **Beat 2 card line.** Task type, harness, model, and sample count from `capability_ratings`. Confirm we do not invent a score when n is small. Suggested floor: show the rating only at n≥5, otherwise show "unmeasured, round-robin eligible," which is the routing rule already in the tree.
4. **Release gesture.** The existing Proposal Studio approve control is the release gate for this walk. Confirm we do not add a separate release wizard.
5. **Infra honesty.** Decided: the lease panel is always on Infra View. Empty means no machine is leased, and the copy says capacity is local.

After those five are signed, the spec to write is a thin one: the strip, the setup blocks, the card line, the receipt panel, and the deep links. Not a new studio.

---

## 8. Decision log

| Round | Decision | Date | Who |
|---|---|---|---|
| 1 Category | **Stands.** P2 studio. Sentence: "Synlynk runs product work across the agents you already use. You see what was asked, who did it, what changed, and what it cost." | 2026-12-02 | Nikhil |
| Prior rounds 2–6 | **Withdrawn.** Skill-first door, hidden graphs, and parked swarm no longer match the guardrails. | 2026-12-02 | Restart |
| Entry | **Brownfield first.** Script one existing repo through the seven beats. Greenfield (`synlynk new`, stages 0–5) is the same stepper afterward, with graphs filling only once files exist. One rail, two seeds. | 2026-12-02 | Nikhil |
| Strip | **Not measured stays visible.** Every beat shows context (sources and token counts), competency (harness, model, task type, sample size), and cost (spent, estimate, ceiling). A missing figure is labeled not measured yet. The strip does not invent a score and does not hide an empty proof. | 2026-12-02 | Nikhil |
| Competency floor | **n≥5.** A rating is shown only when that harness×task-type pair has at least five samples, matching the live-routing floor already in the tree. Below that, the card and the strip say "unmeasured, round-robin eligible." | 2026-12-02 | Nikhil (included in the strip choice) |
| Release gesture | **Proposal Studio approve.** The existing approve control is the release gate for this walk. Hold, revise, drop, reorder, and pin stay as they are. No separate release wizard. | 2026-12-02 | Nikhil |
| Infra honesty | **Lease panel always.** Infra View shows the local fleet and a lease panel on every walk, including a fresh brownfield repo with zero `swarm_runners` rows. Empty state copy is "No machine leased. Capacity is local." The panel shows real lease status and the existing limits. It does not draw machines that are not leased. | 2026-12-02 | Nikhil |

### Signed path

- Brownfield first, one existing repo, seven beats. Greenfield reuses the same stepper later.
- One proof strip on those beats: context, competency, cost. Missing numbers say not measured yet.
- Competency names a harness and model only at n≥5. Below that: unmeasured, round-robin eligible.
- Release is the existing Proposal Studio approve control.
- Infra View always shows a lease panel. An empty lease is an empty lease.
- No new studio, no skill product, no invented scores, no invented servers.

---

## 9. Evidence the guardrails rely on

Condensed from the first pass. Source: tags `v0.1.0` (2026-05-14) through `v0.40.0` (2026-11-30), and a read-only pass over `~/.synlynk/workspaces/synlynk/state.db` on 2026-12-02.

- The engine that makes the three proofs possible is already shipped: context pack and graph currency (v0.32), doc graph (v0.32.1), tri-graph and domain packs with a 1,500-token slice (v0.40), live routing from `capability_ratings` (v0.38.3), cost ledger and Effort & Cost, circuit breaker (Invariant 2), effect check (Invariant 1).
- Dogfood volume is real: 5,199 jobs, 4,602 cost rows, about $5,641, 4,444 ratings. Codex, Claude, Agy, and Grok all have enough jobs to talk about competency. Local (63) and Muse (33) do not.
- The same ledger is why the strip must be allowed to say "not measured" or "not verified": 159 of 2,815 terminal decisions have `effect_state=verified`. 2,082 jobs have no role. `swarm_runners` is empty. Intent capture has 255 rows, all from GitHub.
- Invariant 5 asked for a smaller default surface. This restart does not add commands. It sequences rooms that already exist. That is the minimal reading of the invariant that still lets us show the work.

## 10. Sources

- `synlynk/viz/home.py` nav, `synlynk/viz/roadmap_studio.py` (Proposal Studio), `synlynk/viz/role_ops_panel.py`, `synlynk/viz/efficiency.py` fleet card, `synlynk/greenfield/orchestrator.py` stages 0–5
- `docs/strategy/2026-11-30-multi-layer-pack-and-maps-strategy.md`
- `docs/superpowers/specs/2026-11-13-synlynk-constitution-charter-governance-design.md`
- Invariant specs `docs/superpowers/specs/2026-09-27-invariant-{1,2,3,4,5}-*-design.md`
- First-pass ledger queries, 2026-12-02, recorded in the previous revision of this file
