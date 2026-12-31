# ProductOS capability review and information architecture proposal

**Date:** 2026-12-31
**Status:** Proposal for owner review — not approved. Phase 1 of the capability review authorised by the owner comment on gh:#6406 (2026-12-31) and the decisions on gh:#6399 and gh:#6396.
**Role:** pm. A designer pass (mocks, one browsable surface) is Phase 2, after the owner approves an IA.
**Scope of this document:** research and written proposal only. No code, no UI, no policy or charter change, no new issues filed. The surface sub-issues in section 5 are drafted as text, not filed.
**Goal link:** goal-84b85036 (GA v1.0.0 by 2027-01-04), story-3850a752.
**Out of scope, deferred post-GA by owner instruction:** Native Skill (gh:#5371, GA plan T27) and Domain Pack (gh:#5974) surface changes. Listed as deferred in section 6, not designed here.

---

## 0. What this is, in one paragraph

Synlynk today is a large, mature command surface with a thin and inconsistent presentation layer. 282 commands are catalogued and tiered; nine role charters exist; fifteen Vizor canvases render; a curses TUI, a fence-hint companion and a VS Code / Open VSX extension all ship. What does not exist is a single answer to "where am I, what can this do, and what do I do next" that reads the same in every one of those places. This document inventories what exists (sections 1-2), defines the six journeys that carry a user from installation to intent-based product development (section 3), proposes three information architectures with a recommendation and a shared vocabulary (section 4), drafts one sub-issue per surface (section 5), and states plainly what this adds to the 4 January plan and what it must not displace (section 6).

---

## 1. Capability inventory

### 1.1 Method and evidence

Read on 2026-12-31 at `main` `70a0210c` (v0.41.7): `synlynk/taxonomy.py` (`COMMAND_TAXONOMY`, 282 entries), `synlynk/viz/nav.py` (`VIEW_CATALOG`, 15 views), `.synlynk/charters/*.json` (9 roles), `synlynk/tui.py`, `synlynk/companion.py`, `synlynk/concierge.py`, `synlynk/intent.py`, `synlynk/ibpd.py`, `synlynk/viz/journeys.py`, `synlynk/viz/roles.py`, `synlynk/viz/data.py`, `synlynk/viz_views.py`, `synlynk/board.py`, `clients/vscode/`, `.github/workflows/release-vscode.yml`, `README.md`, `docs/quickstart.md`, `docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md`, the GA plan `docs/superpowers/plans/2026-12-26-ga-autonomy-ladder.md`, and the full issue bodies and comments of gh:#6406, gh:#6399, gh:#6396.

The FTUE state evidence in this section is **not re-derived**; it is cited from the PM reconnaissance already posted on gh:#6399 (2026-12-30), which ran a clean clone with a scratch `HOME`. Where that recon marked a finding `[temp-only]`, it is marked the same way here. Nothing in this document was verified by running an interactive surface: the TUI, `launch` and the Vizor browser views are **unverified by this job** and are marked as such.

Raw counts, for calibration:

| Measure | Value |
|---|---|
| Commands in `COMMAND_TAXONOMY` | 282 |
| By maturity tier | 0: 27, 1: 90, 2: 135, 3: 9, latent: 21 |
| By audience | human: 260, pilot: 13, hook: 9 |
| By GOVERNS stage | sustain 133, execute 50, open 35, goal 32, visualize 17, release 14, notify 1 |
| Vizor canvases in `VIEW_CATALOG` | 15, in 6 chrome categories; 7 of them reachable from the view switcher |
| Role charters | 9 (architect, designer, dev, maintainer, marketing, pm, qa, tpm, wingman) |
| Python modules in `synlynk/` | 305 |
| Design specs in `docs/superpowers/specs/` | 393 |

### 1.2 The inventory table

Capabilities are grouped by the six-layer ProductOS operating model in `docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md` section 1, because that is the positioning the IA has to reflect. Surface columns: **CLI** (`synlynk <cmd>`), **TUI** (`synlynk tui`), **Viz** (Vizor browser canvases), **Comp** (companion), **Ext** (VS Code / Open VSX extension).

Legend — surface cells: `Y` exposed and usable, `~` partial or present-but-not-discoverable, `-` not exposed. Maturity: **works** / **partial** / **missing**. GA relevance: **GA-v1** (must be right on 4 Jan) / **GA-aware** (must not be broken or misleading) / **post-GA**.

#### Layer 1 — Intent (what outcome, and why)

| Capability | CLI | TUI | Viz | Comp | Ext | Maturity | GA relevance |
|---|:--:|:--:|:--:|:--:|:--:|---|---|
| Capture an intent (`intent capture`, `intent list`) | Y | - | - | - | - | partial — CLI only, no surface shows the intent queue | GA-v1 |
| Brainstorm goals (`brainstorm`) | Y | - | - | - | - | works | GA-aware |
| Record a decision (`decide`) | Y | - | ~ | - | - | works; Vizor shows decisions only indirectly via roadmap drift | GA-aware |
| Goals (`goal create/list/status/update/link/move`) | Y | - | Y | - | Y | works | GA-v1 |
| Synthesize a proposal from answers (`concierge synthesize`) | Y | - | - | - | - | partial — 33-line template renderer, no interview flow | post-GA |
| Executive brief (`brief`) | Y | - | ~ | - | - | works (CLI); overlaps Vizor Overview with different wording | GA-aware |
| Delivery-tier quoting (`ibpd status/tiers/quote`) | Y | - | - | - | - | partial — Track B (managed) scaffolding | post-GA |

#### Layer 2 — Organization (who is accountable, with what authority)

| Capability | CLI | TUI | Viz | Comp | Ext | Maturity | GA relevance |
|---|:--:|:--:|:--:|:--:|:--:|---|---|
| Role charters (9 roles) | Y `roles`, `charter` | - | Y Agent Studio | - | - | partial — see 2.3; charter JSON carries `mandate`, the card renders a markdown `## Instructions` section | GA-v1 |
| Role identity / GitHub App provisioning | Y `identity *` (tier latent, audience pilot) | - | Y `/onboarding/roles` | - | - | partial — good machinery, no entry point from `init`/`launch`/`status` (gh:#6399) | GA-v1 |
| Constitution / laws 0-3, policy gates | Y `policy *`, `bearings` | - | - | - | - | works, but no plain-language summary of "what agents may do here" (gh:#6399 adopt item 8) | GA-v1 |
| Harness fleet (`harness list/add/probe`, `home`, `fleet`) | Y | ~ Fleet panel | Y | - | Y Fleet tree | **broken** — four surfaces reported four different fleets (gh:#6399) | GA-v1 |
| WINGMAN role | - | - | - | - | - | missing — charter file only; deferred post-GA per `ga-reorder-decisions-2026-12-31` | post-GA |
| Board / genesis chair (`board propose/sign/show`) | Y | - | - | - | - | partial, tier 3 | post-GA |

#### Layer 3 — Planning (what happens, in what order)

| Capability | CLI | TUI | Viz | Comp | Ext | Maturity | GA relevance |
|---|:--:|:--:|:--:|:--:|:--:|---|---|
| Stories (`story create/list/ready/claim/done/depend`) | Y | - | Y Board | - | Y Goals tree | works; README still labels `story`/`goal` "(planned)" | GA-v1 |
| Issue-first plans (`plan stage/seal/verify/publish/...`) | Y | - | - | - | - | partial — 9 verbs, no surface renders a plan | GA-aware |
| Roadmap and arcs (`roadmap *`, `governs *`) | Y | - | Y Board, Gantt | - | - | works | GA-v1 |
| Release proposals, granular approval (`proposal approve/hold/revise/drop/reorder/pin`) | Y | - | Y Roadmap Studio | - | - | works — this is the real approval gate and it is strong | GA-v1 |
| Backlog intake (`backlog capture/ingest/triage/auto-promote`) | Y | - | - | - | - | works, invisible | GA-aware |
| Epic branches and roll-ups (`epic open/rollup`) | Y | - | - | - | - | works | GA-aware |
| User journeys as product artefacts | - | - | ~ Journeys canvas | - | - | **missing content** — `docs/journeys/` does not exist, so `_load_journeys()` returns `[]`; a separate hardcoded fallback in `viz_views.py` invents four different journeys | GA-v1 |

#### Layer 4 — Intelligence (which harness and model should do it)

| Capability | CLI | TUI | Viz | Comp | Ext | Maturity | GA relevance |
|---|:--:|:--:|:--:|:--:|:--:|---|---|
| Dispatch (`dispatch`, `swarm dispatch`, `run`) | Y | - | ~ write routes | - | Y | works | GA-v1 |
| Capability-based routing (`capability *`, live router) | Y | - | Y Efficiency | - | - | works | GA-aware |
| Model registry and gateway (`models *`, `gateway`, `configure openrouter`) | Y | - | - | - | - | partial — GA plan T18/T19 | GA-v1 |
| Quota and cost caps (`quota *`, `credit`) | Y | ~ Costs panel | Y Effort & Cost | ~ hint | Y Fleet quotas | works | GA-v1 |
| Context packing and blast radius (`pack`, `impact`, `scan`, `mesh`) | Y | - | Y Architect Map, Graphify | - | - | works | GA-aware |
| Local harness | Y `local *` | - | - | - | - | partial — not wired for GA | post-GA |

#### Layer 5 — Expertise (domain practice and tooling)

| Capability | CLI | TUI | Viz | Comp | Ext | Maturity | GA relevance |
|---|:--:|:--:|:--:|:--:|:--:|---|---|
| Domain packs (12 verbs) | Y | - | - | - | - | **broken for a new user** — no `install` verb; `domain list` empty in a managed workspace; `activate` leaks a `FileNotFoundError` (gh:#6399) | GA-v1 for the entry point; pack *design* is post-GA |
| Native Skill / instruction fences (`instructions *`) | Y (tier latent) | - | - | - | - | partial | post-GA (T27, owner-deferred) |
| Addons, packs, connectors (`addon`, `pack`, `connector`) | Y | - | - | - | - | partial | post-GA |
| Domain vocabulary substitution | - | - | - | Y `apply_domain_vocab` | - | works, unused — the only place a domain changes wording | post-GA |

#### Layer 6 — Accountability (what happened, with what evidence)

| Capability | CLI | TUI | Viz | Comp | Ext | Maturity | GA relevance |
|---|:--:|:--:|:--:|:--:|:--:|---|---|
| Jobs and logs (`jobs`, `logs`, `shell`, `watch`) | Y | Y Jobs panel | Y Activity, Observatory | ~ | Y Jobs tree + log view | works | GA-v1 |
| PR gates (`pr check`, `policy check-merge`) | Y | ~ Review panel | - | - | Y `synlynk.prCheck` | works | GA-v1 |
| Shadow review (`shadow-review *`) | Y | - | - | - | - | partial — observe/dry-run only | post-GA |
| Cost capture and provenance (`cost *` 13 verbs, `provenance`) | Y | Y Costs panel | Y Effort & Cost, Efficiency | ~ hint | - | works | GA-v1 |
| Health and repair (`doctor`, `heal`, `report`, `selftest`) | Y | - | - | - | Y `synlynk.doctor` | **broken on a fresh install** — `doctor` exits 1 with 10 fail / 53 warn on a workspace `init` just wrote (gh:#6399) | GA-v1 |
| Status and scorecard (`status`, `score *`, `features`) | Y | - | Y Overview | - | Y status bar | partial — `status` leads a zero-job workspace with efficiency ratios and stalled-sweep warnings (gh:#6399) | GA-v1 |
| Backup, state, DR (`backup *`, `state *`) | Y | - | - | - | - | works | GA-aware |

### 1.3 The three findings that matter most for an IA

1. **There is no shared lifecycle vocabulary.** Three live, shipped namings of the same lifecycle:
   - `synlynk/board.py` `GOVERNS_STAGES` = `goal, open, visualize, execute, release, notify, sustain` (7).
   - `synlynk governs` prints "Compressed 5-Stage View" = `Plan, Build, Verify, Ship, Sustain` (5).
   - The Vizor journeys canvas styles stages as `design, plan, build, ship, sustain` (5, different set).

   A user who reads two of these sees two products. This is the concrete content of gh:#6406 Decision 2.
2. **The journeys surface exists and is empty.** `synlynk/viz/data.py::_load_journeys()` parses `docs/journeys/*.md` with a real, documented schema (`# Title`, `## Screen name`, then `route:`, `desc:`, `agent:`, `stage:` lines). `docs/journeys/` does not exist. Meanwhile `synlynk/viz_views.py` carries an independent hardcoded fallback that invents four journeys with different names. The cheapest correct fix for the whole of gh:#6406 Decision 2 is to *write the journey document into the format the product already reads*, rather than to build anything.
3. **Breadth is disclosed; depth is not introduced.** The five-tier help disclosure (9 core of 282) is ahead of the comparable tools surveyed on gh:#6399. What is missing is the one-paragraph "what this is, when to use it, first command" per capability — gh:#6399 scope item 3, proposed there as story S10. Without it the IA has nothing to put in its nodes.

---

## 2. Surfaces in detail

### 2.1 CLI — `synlynk <command>`

**Purpose.** The complete surface. Everything the product can do is a command; every other surface is a projection of a subset.

**Who uses it.** The operator in a terminal (home harness, interactive), and every dispatched job (away, headless). Both audiences are served by the same binary, which is why `audience: human | pilot | hook` is a field on every taxonomy row.

**What exists today.** 282 catalogued commands across 7 GOVERNS stages, tiered 0-3 plus `latent`, with five help groups (`core`, `packs`, `operational`, `workflow`, `advanced`, `admin`) and trigger phrases per command for natural-language routing. `synlynk --help` shows 9; `synlynk help --all` shows all 282. Dispatch, jobs, cost, policy, goal/story/roadmap and proposal verbs are the mature core.

**Gaps.**
- First-run commands fail or mislead: README quickstart step 3 fails (`No agent found matching 'dev'`), `start` tracebacks outside a git repo, `quickstart` stashes the working tree and can fail the pop, `doctor` exits 1 on a workspace `init` just created, `join` is unreachable without an invite (all gh:#6399).
- Non-TTY contract is absent: `launch` loops at EOF, `tui` prints root help and exits 0 (gh:#6399).
- No capability introductions (what/when/first command) anywhere.
- Error hygiene: the `report --last` banner fires on benign empty states; unknown subcommands dump the roughly 100-entry choice list twice.
- `intent capture`/`intent list` have no consumer: an intent cannot be seen, approved or promoted anywhere.

**What v1 for GA must be.** Not a new CLI. Three things: (a) every tier-0 command has a one-line description and a documented non-TTY behaviour; (b) one truthful fleet answer shared with the other surfaces; (c) `doctor` green after `init`. (a)-(c) are already proposed as gh:#6399 stories S2, S6, S8, S9, S10 — this review adds no new CLI work, it asks that those stories adopt the shared vocabulary from section 4.5.

### 2.2 TUI — `synlynk tui`

**Purpose.** A live local dashboard for an operator who does not want a browser.

**Who uses it.** The single operator mid-session, watching jobs land.

**What exists today.** 166 lines of stdlib `curses` in `synlynk/tui.py`: four panels keyed `1`-`4` — **Fleet**, **Jobs**, **Costs**, **Review / Capabilities** — each a pure render function over a `synlynk.uxcore` read result, testable headlessly via `curses.newpad()`. That purity is the asset: the panels can be re-skinned or re-labelled without touching data access.

**Gaps.**
- Four panel names, none of which match any Vizor category name (section 4.4 fixes this).
- No onboarding, no goals, no stories, no intent, no "what next" — a user cannot start work here, only watch it.
- Non-TTY failure is reported as help with exit 0 (gh:#6399).
- Keybindings are undocumented.
- Interactive behaviour is **unverified by this job**; the TUI framework question (Textual) is open in `docs/research/2026-12-06-tui-framework-textual-for-core-personal.md` and should stay open — switching frameworks is not a GA-week change.

**What v1 for GA must be.** The same five top-level names as every other surface, a documented non-TTY exit, and one added panel: **Now** (active goal, next ready story, one suggested action). No framework change, no redesign. Roughly: rename four panels, add a fifth that reads data `uxcore` already returns.

### 2.3 Vizor — `synlynk viz`

**Purpose.** The browser control plane and the only surface that can show a graph, a timeline or a board.

**Who uses it.** The operator reviewing, approving and auditing; later, per the Vizor strategic position note, the hosted Team/Enterprise HUD.

**What exists today.** 15 canvases in `VIEW_CATALOG`, in 6 chrome categories:

| Category | Canvases |
|---|---|
| (none) | Overview |
| STATUS | Board, Gantt |
| Personal | Activity Stream |
| TOPOLOGIES | Architect Map, Infra View, Organogram, Graphify |
| PROJECTIONS | Product View, Logical View, World View |
| TELEMETRY | Effort & Cost, Efficiency, Observatory |
| AGENTS | Agent Studio |

Plus Roadmap Studio and Release Studio modules, a role-onboarding page at `/w/<slug>/onboarding/roles`, and interactive write routes (`synlynk/viz/write_routes.py`) including inline charter editing.

**Gaps.**
- **Naming.** The view switcher exposes 7 of 15 canvases and renames five of them in transit: `product` is "Product View" in chrome and "Product Journeys" in the switcher, `gantt` is "Gantt" in chrome and "Timeline" in the switcher, `logical` is "Logical View" / "Logical Engine", `world` is "World View" / "Ecosystem Radar", `tube` is "Architect Map" over a file named `tube.html`. Eight canvases are reachable only by URL. This is the "roles screen has five names" complaint in gh:#6406 generalised: it is systemic, not specific to Agent Studio.
- **Agent Studio** (`synlynk/viz/roles.py`, just repaired in PR #6407) renders a role card from `charter_excerpt` plus a markdown `## Instructions` section, while `.synlynk/charters/*.json` stores the role's duty under `mandate` alongside `sfia_mapping`, `autonomous_authorities`, `escalation_triggers`, `behavioral_weights` and `wake_cycle_sop`. The richest structured content the product has about its own agents is not what the agent page shows. T29 is already widened to "full Agent Studio v1" in `ga-reorder-decisions-2026-12-31`, and that widening has **no spec** — the owner's own note calls it the likeliest GA item to miss.
- **Journeys canvas is empty** (finding 2 in section 1.3), with a second contradictory journey source in `viz_views.py`.
- **Empty states.** On an unregistered workspace `GET /` falls through to a bare `SimpleHTTPRequestHandler` directory listing and `/health` 404s; the designed "No registered workspaces found" page is never reached (gh:#6399 S15, partly `[temp-only]`).
- **No intent, no plan, no policy summary** anywhere in the 15.
- End-to-end behaviour is **unverified by this job**.

**What v1 for GA must be.** No new canvases. (a) One name per canvas, used in the file, the chrome category, the switcher and the docs; (b) every canvas reachable from the switcher or explicitly marked advanced; (c) the Journeys canvas populated from a real `docs/journeys/` and the `viz_views.py` fallback removed or reconciled; (d) Agent Studio showing `mandate`, authorities and escalation triggers from the charter record; (e) the empty state rendering. (d) is the substance of the widened T29 and needs the Phase 2 design pass.

### 2.4 Conversational companion — v1 now, v2 later

**Purpose.** The ambient voice of the product: it tells you what just happened and what to do next, wherever you already are.

**Who uses it.** Everyone, passively. It is the only surface that can carry vocabulary into all the others.

**What exists today (v1).** `synlynk/companion.py` registers a hint contributor into `synlynk.fencing` and appends a fixed 4-part message — `[Signal] [Context] [Nudge] [Deep Links]` — to fenced command output, with OSC-8 terminal hyperlinks, a 6-value relationship-stage model (`onboarding, companionship, sounding_board, policy_maker, recruiter, champion`), a 4-value developer-segment model (`novice, skeptic, accelerant, architect`), and `apply_domain_vocab()` for domain wording substitution. It is **off by default** (`SYNLYNK_COMPANION`, default `0`), stage and segment are read from environment variables rather than inferred from telemetry (the docstring says inference from `.synlynk/telemetry.json` is intended), and the one wired hint hardcodes its nudge text and a localhost Observatory link.

**What exists today (v2).** Nothing. "Fenced Companion v2.1: interactive CLI sounding board (`synlynk companion chat` REPL)" is story-6f97c5a0, currently in the Plan column and listed as the session's Next Task. There is no spec.

**Gaps.** Disabled by default, so no user meets it. Stage/segment inference is stubbed. The nudge is not derived from workspace state, so it cannot say "your next ready story is X". `apply_domain_vocab` — the one mechanism that could make the product speak a user's domain — has no caller.

**What v1 for GA must be.** Enable the v1 hint on a short, named allowlist of commands (`init`, `dispatch`, `jobs`, `status`), and make the `[Nudge]` line come from the same "next action" resolver the TUI **Now** panel and Vizor Overview use. That is one resolver, three consumers, and it is what makes the three surfaces feel like one product. **v2 (the REPL) is explicitly post-GA** and should not be designed in GA week.

### 2.5 VS Code and Open VSX extension

**Purpose.** Synlynk inside the editor the user already has open.

**Who uses it.** Developers in VS Code, Cursor and Windsurf.

**What exists today.** `clients/vscode/`, `package.json` version `0.41.5` against repo `VERSION` `0.41.7`. Three sidebar tree views (**Fleet Health & Quotas**, **Project Goals & Milestones**, **Dispatched Jobs & Reviews**), six commands (`dispatch`, `doctor`, `diffReview`, `prCheck`, `refreshAll`, `viewJobLog`), a status bar item, an event watcher, an error boundary, and 13 test suites. `untrustedWorkspaces: limited` — read-only inspection untrusted, dispatch requires trust. Published to both the VS Code Marketplace and Open VSX by `.github/workflows/release-vscode.yml`, gated on `scripts/release_guard.py --require-approval`, failing the job if either registry publish fails.

**Gaps.**
- Version skew with the CLI, same class of problem as the three-install-routes finding on gh:#6399.
- Zero contributed configuration keys — no way to point the extension at a workspace or a CLI path from settings.
- Three tree-view names that match neither the TUI's four panels nor Vizor's six categories.
- No goals/stories *authoring*, no approval action, no cost view, no onboarding; and nothing that opens Vizor.
- Whether the published listings are current is **unknown** — not checked by this job.

**What v1 for GA must be.** The smallest honest thing: version parity with the CLI, the shared top-level names on the three trees, and one "Open Vizor" command. Marketplace listing copy belongs to the gh:#6396 public-surface PR, not here.

---

## 3. Journeys

Six journeys. For each: the steps, the surface at each step, and the switch points. The aim of naming switch points explicitly is that a switch should always be a deliberate escalation ("I need a graph", "I need to approve"), never a dead end.

Format note: these are written to be transcribable directly into `docs/journeys/*.md` in the schema `_load_journeys()` already parses, so the Vizor Journeys canvas renders them without new code.

### J1 — First-time setup and onboarding

| # | Step | Surface | Notes |
|---|---|---|---|
| 1 | Install | CLI | One documented route that yields the tagged version (gh:#6399 S1) |
| 2 | `synlynk init` (greenfield or brownfield) | CLI | Must end with `doctor` green (S2) |
| 3 | Meet the fleet | CLI | One fleet answer (S8) |
| 4 | Provision the first role identity | CLI then **Vizor** | First switch; `/onboarding/roles` is the GitHub App flow (S19) |
| 5 | Install a domain pack | CLI | `domain install <pack>` does not exist (S13) |
| 6 | First dispatch (`--dry-run`, then real) | CLI | README step 3 currently fails (S4) |
| 7 | See the result | CLI, then TUI or Vizor | |

Switch points: step 4 (identity provisioning is browser-only), step 7 (optional).
State today: steps 1, 2, 5, 6 broken; step 3 inconsistent; step 4 works but is undiscoverable.

### J2 — Daily session start

| # | Step | Surface | Notes |
|---|---|---|---|
| 1 | Bearings — where am I, what governs me | CLI `bearings` / `session bearings` | Already a `session_start` hook |
| 2 | What is running | CLI `status` / TUI Jobs / Vizor Overview | Three different leads today |
| 3 | What needs me | — | **Missing on every surface**: no "needs you" list |
| 4 | What to do next | CLI `launch` | The strongest FTUE surface in the product (gh:#6399), TTY-only and loops at EOF |
| 5 | Open a session | CLI `session open` | Exists, never surfaced at first run |

Switch points: none required — and that is the point. J2 should be answerable without leaving the surface you started on.
State today: step 3 missing everywhere; step 2 inconsistent; step 4 strong but fragile.

### J3 — Express an intent and get it dispatched

| # | Step | Surface | Notes |
|---|---|---|---|
| 1 | Say what you want | CLI `intent capture` / `brainstorm` | Captured, then invisible |
| 2 | See it become a goal and stories | CLI `goal`/`story`; Vizor Board | Works |
| 3 | Spec and plan where required | CLI `plan *`; docs | Brainstorm-first policy; 9 plan verbs, no view |
| 4 | Approve | Vizor **Roadmap Studio** / CLI `proposal approve, hold, revise, drop, reorder, pin` | The real gate; strong |
| 5 | Dispatch | CLI `dispatch` / Ext `synlynk.dispatch` | Works |
| 6 | Watch | TUI Jobs / Vizor Activity / Ext Jobs tree | Works |

Switch points: step 4 (approval is browser-first in practice). This is the journey that carries the long-term intent-based product development goal, and it is the one with the weakest first step: an intent is a write-only record today.

### J4 — Review and approve

| # | Step | Surface | Notes |
|---|---|---|---|
| 1 | A job finishes and a PR exists | Companion hint / Ext Jobs tree | Companion off by default |
| 2 | Read the change | Ext `synlynk.diffReview` / CLI `logs`, `shell` | Works |
| 3 | Check the gates | CLI `pr check`, `policy check-merge` | Works, strong |
| 4 | Approve or request changes | CLI `gh` via role token | Works |
| 5 | Merge, then clean up | CLI; reviewer's own dispatch performs the merge | Works, well-documented |

Switch points: 1 to 2 (terminal to editor), 2 to 3 (editor back to terminal, because the extension's `prCheck` wraps the CLI).
State today: functionally the healthiest journey; its weakness is that the *arrival* of work needing review is announced on a surface that is off.

### J5 — See status and cost

| # | Step | Surface | Notes |
|---|---|---|---|
| 1 | Burn now | CLI `status` / Ext status bar / TUI Costs | Works, three layouts |
| 2 | Per job and per harness | CLI `cost *` (13 verbs) / Vizor Effort & Cost | Works |
| 3 | Efficiency and capability | Vizor Efficiency, Observatory | Vizor-only |
| 4 | Quota and caps | CLI `quota *` / Ext Fleet quotas | Works |

Switch points: step 3 is Vizor-only and has no CLI equivalent summary.
State today: the richest capability in the product, presented differently on every surface, and actively unhelpful at first run (a zero-job workspace leads with an efficiency ratio).

### J6 — Recover from a failure

| # | Step | Surface | Notes |
|---|---|---|---|
| 1 | Notice | Companion / CLI sentinel / `status` | |
| 2 | Diagnose | CLI `doctor`, `logs --job`, `report --last` | `report --last` banner is over-triggered, so it is ignored |
| 3 | Understand why | CLI `jobs`, `provenance`; Vizor Observatory | |
| 4 | Fix or retry | CLI `heal`, `repair`, re-`dispatch` | |
| 5 | Roll back | CLI `rollback`, `backup`/`state restore` | Works |

Switch points: step 3 optional.
State today: the tooling is ahead of the comparable products surveyed on gh:#6399; the signal-to-noise is behind. A banner that fires on benign empty states trains users to ignore the one that matters.

---

## 4. Information architecture proposal

### 4.1 What an IA has to satisfy here

1. Reflect the ProductOS positioning — a user should be able to see the six-layer operating model in the product's own shape.
2. Be the *same* shape in the TUI, Vizor and the companion (gh:#6406 Decision 2).
3. Be reachable incrementally from what exists: 15 canvases, 4 TUI panels, 282 commands, 3 extension trees. Nothing in GA week may require a new surface.
4. Leave room for intent-based product development to grow into it without a second restructuring.

### 4.2 Option A — Lifecycle IA ("the five stages")

Top level is the lifecycle the work moves through: **Plan, Build, Verify, Ship, Sustain**, exactly the five `synlynk governs` already prints.

- Vizor: 5 categories replacing the current 6; Board/Gantt/Roadmap Studio under Plan; Activity/Architect Map/Graphify under Build; Agent Studio and review under Verify; Release Studio under Ship; Effort & Cost/Efficiency/Observatory under Sustain.
- TUI: 5 panels, same names.
- Companion: the `[Context]` line always names the current stage.
- CLI: `governs` becomes the orientation command, and every taxonomy row's `governs_stage` is mapped to one of the five.

**Pros.** Zero invention — the names already exist and are already printed. Directly matches `governs_stage`, a field on all 282 commands, so command discovery falls out of it. Cheapest to implement: a rename plus a category remap. Works equally for greenfield and brownfield.

**Cons.** A lifecycle is about *work*, not about *the user's question*. "Where is my money going" is Sustain, which is not where anyone looks first. It also hides the organization layer: roles live under Verify only by accident. And it does not give intent a home — intent is pre-Plan, so it has nowhere to sit.

### 4.3 Option B — Operating-model IA ("the six layers")

Top level is the ProductOS model itself: **Intent, Organization, Planning, Intelligence, Expertise, Accountability**.

- Vizor: 6 categories mapping one-to-one to the layers; Agent Studio becomes the whole of Organization; Effort & Cost / Efficiency / Observatory become Accountability; a new (empty for now) Intent node holds `intent list` and the proposal queue.
- TUI: 6 panels.
- Companion: hints are tagged by layer.
- CLI: help groups realigned to the six layers.

**Pros.** It *is* the positioning — a user who reads the strategy doc and then opens the product sees the same six words. It gives Intent a first-class home, which is the long-term goal. It makes the governance story (Organization, laws 0-3, charters) visible rather than incidental, which is synlynk's actual differentiator versus the tools surveyed on gh:#6399.

**Cons.** Two of the six are nearly empty today (Intent has two CLI verbs and no view; Expertise is domain packs, which are owner-deferred post-GA), so a third of the top level would ship as scaffolding. "Intelligence" and "Expertise" are vendor words, not user words — nobody arrives asking for the Intelligence screen. And remapping 282 `governs_stage` values to a different axis is real work, not a rename.

### 4.4 Option C (recommended) — Question-first IA with a lifecycle spine

Top level is the five questions a user actually arrives with. Each maps to exactly one lifecycle stage underneath, so Option A's cheapness is retained, and each carries one ProductOS layer as its subtitle, so Option B's positioning is retained.

| Top-level name | The question it answers | Lifecycle stage | ProductOS layer shown as subtitle | Vizor canvases | TUI panel | CLI entry |
|---|---|---|---|---|---|---|
| **Intent** | What are we trying to achieve, and who approved it? | Plan | Intent + Planning | Overview, Board, Gantt, Roadmap Studio, Journeys | Intent | `governs`, `goal`, `story`, `intent`, `proposal` |
| **Team** | Who is accountable, with what authority? | Plan | Organization | Agent Studio, Organogram | Team | `roles`, `charter`, `identity`, `policy` |
| **Work** | What is running right now? | Build | Intelligence | Activity Stream, Architect Map, Graphify, Infra, Logical, World | Work | `dispatch`, `jobs`, `logs`, `watch` |
| **Evidence** | Did it actually work, and who checked? | Verify + Ship | Accountability | Observatory, Release Studio | Evidence | `pr check`, `policy check-merge`, `provenance`, `release` |
| **Cost** | What is this costing me? | Sustain | Accountability | Effort & Cost, Efficiency | Cost | `cost`, `quota`, `status`, `score` |

Plus one cross-cutting element present on every surface, not a category:

> **Now** — the active goal, the next ready story, and one suggested action, from a single resolver shared by `synlynk status`, the TUI, Vizor Overview and the companion's `[Nudge]` line.

**Pros.** Every top-level name is a user word. It absorbs the four TUI panels (Fleet to Team, Jobs to Work, Costs to Cost, Review to Evidence) and the three extension trees (Fleet to Team, Goals to Intent, Jobs to Work) with no concept left over. **Intent** is top-level from day one and is where intent-based product development grows. The **Now** element is the single highest-leverage change in this document: it is the thing that makes three surfaces feel like one product, and it is one resolver.

**Cons.** Five new labels to introduce and hold, so the vocabulary test in gh:#6406 Decision 2A becomes load-bearing immediately. It does not map one-to-one to `governs_stage`, so the CLI-help realignment is a mapping table rather than an identity. "Evidence" spans two lifecycle stages, which is a deliberate compression and will read oddly to anyone who knows the seven-stage model.

**Recommendation: Option C**, on three conditions: the five names are fixed in one document before any screen changes; the **Now** resolver ships before any renaming, because the renaming is cosmetic and **Now** is not; and the journey document is written in the `docs/journeys/*.md` schema the product already parses, so the IA is testable rather than aspirational.

### 4.5 The shared vocabulary list

The words all surfaces would adopt. Current competing terms are listed so the parity test in gh:#6406 Decision 2A has something to scan for.

**Top-level sections (5).** Intent, Team, Work, Evidence, Cost.
Replaces: Fleet / Fleet Health & Quotas / AGENTS / Agent Studio / roles (to **Team**); Jobs / Dispatched Jobs & Reviews / Activity Stream (to **Work**); Costs / Effort & Cost / TELEMETRY (to **Cost**); Review / Capabilities (to **Evidence**); Project Goals & Milestones / STATUS / PROJECTIONS (to **Intent**).

**Lifecycle stages (5, retained as the spine).** Plan, Build, Verify, Ship, Sustain.
Retires in user-facing text: the 7 `GOVERNS_STAGES` ids (`goal, open, visualize, execute, release, notify, sustain` stay as internal data values only, never shown) and the Vizor journeys set (`design, plan, build, ship, sustain` — `design` folds into Plan).

**Core nouns (fixed singular forms).** intent, goal, story, plan, decision, proposal, job, dispatch, worktree, role, charter, harness, model, gate, review, release, workspace, pack.
Notably **not** interchangeable: *role* is not *harness* (already settled in `docs/glossary-agent-vs-harness.md` — this list inherits that, it does not reopen it); *job* is not *story*; *proposal* (release packaging) is not *intent* (pre-goal capture).

**Canvas names — one per canvas, no switcher aliases.** Overview, Board, Timeline, Activity, Architect Map, Infra, Product, Logical, World, Effort & Cost, Efficiency, Observatory, Agent Studio, Organogram, Graphify, Journeys.
Resolves the five in-transit renames in section 2.3 by picking the switcher's name where it is the better word (Timeline over Gantt) and the chrome name otherwise.

**Empty-state sentence pattern.** "No <plural noun> yet. <One command or one link> creates the first one." — replaces `State: invalid` for an absent domain graph, the bare directory listing on `GET /`, and the header-with-no-rows outputs of `domain list` and `autonomy status`.

**Error sentence pattern.** "<What failed>. <What to do>." — one sentence, no `report --last` banner unless a fault was actually recorded.

---

## 5. Surface sub-issues (drafted, not filed)

Five drafts in the gh:#6197 house format: Summary with a Decision-needed line, Intent, Context, Scope, Approaches with checkboxes and pros/cons, Related, verbs at the end. **None of these has been filed.** Filing is the owner's call; if approved, they become children of gh:#6406.

---

### Draft sub-issue 1 — CLI surface: vocabulary and the Now resolver

> **Scope: GA-v1.**
>
> ## Summary
> Adopt the five shared section names in CLI output and add one shared "Now" resolver (active goal, next ready story, one suggested action) that `status`, the TUI, Vizor and the companion all read. No new commands.
>
> **Decision needed:** confirm that the CLI changes here are folded into the gh:#6399 stories already proposed (S7, S8, S9, S10) rather than tracked as separate work.
>
> ## Intent
> A user asks "what now?" on any surface and gets the same answer in the same words.
>
> ## Context
> 282 commands across 7 internal GOVERNS stages; `synlynk governs` already prints a 5-stage compressed view; `synlynk launch` is the strongest existing "what next" surface but is TTY-only and loops at EOF (gh:#6399). `status` on a zero-job workspace leads with an efficiency ratio.
>
> ## Scope
> 1. One `next_action()` resolver in a shared module, consumed by `status`, `tui`, Vizor Overview and the companion `[Nudge]`.
> 2. The five section names used in `status` and `governs` output.
> 3. The empty-state and error sentence patterns from section 4.5 applied to tier-0 commands.
> 4. Out of scope: new commands, help-group restructuring, any change to `GOVERNS_STAGES` as a data value.
>
> ## Approaches
> Decision 1: where the resolver lives. Status: **OPEN**
> - [ ] **A. A new function in `synlynk/uxcore.py`.** Pros: the TUI already reads `uxcore`, so one consumer is free. Cons: `uxcore` is a read-model, and "suggested action" is a judgement.
> - [ ] **B. A new small module `synlynk/nextaction.py`.** Pros: clean seam, easy to test, no existing module grows. Cons: one more module in a 305-module package.
> - [ ] **C. Extend `synlynk launch`'s existing logic and expose it.** Pros: reuses the best thing already built. Cons: `launch` is interactive-first; extraction is the larger part of the work.
>
> Recommendation: C's logic, extracted into B's module.
>
> ## Related
> gh:#6406, gh:#6399 (S7, S8, S9, S10), GA plan T28.
>
> ## How to respond
> Tick one box, then comment `approve`, `hold`, `revise` or `drop`.

---

### Draft sub-issue 2 — TUI surface: five panels and a non-TTY contract

> **Scope: GA-v1 (rename plus Now panel). Framework change: post-GA.**
>
> ## Summary
> Rename the TUI's four panels to the shared section names, add a fifth **Now** panel reading the shared resolver, and give the TUI a documented non-TTY behaviour. No framework change.
>
> **Decision needed:** confirm the TUI stays on stdlib `curses` for GA and that the Textual question remains open.
>
> ## Intent
> A user who works in the terminal sees the same five sections, in the same order, as a user who opens the browser.
>
> ## Context
> `synlynk/tui.py` is 166 lines of stdlib `curses` with four pure render functions (**Fleet, Jobs, Costs, Review**) over `uxcore` reads, headlessly testable via `curses.newpad()`. Without a TTY it raises `curses.error`, which the CLI swallows and reports as root help with exit 0 (gh:#6399). Keybindings are undocumented. Framework options are in `docs/research/2026-12-06-tui-framework-textual-for-core-personal.md`. Interactive behaviour is unverified.
>
> ## Scope
> 1. Panels renamed Intent, Team, Work, Evidence, Cost, with **Now** added as the default panel.
> 2. Non-TTY: a one-sentence message and a non-zero exit, with a test.
> 3. Keybindings documented in the journey document.
> 4. Out of scope: Textual or any framework migration, new data sources, colour or layout redesign.
>
> ## Approaches
> Decision 1: how much the TUI shows. Status: **OPEN**
> - [ ] **A. Rename only, keep four panels, add Now as a header line.** Pros: smallest change, least risk in GA week. Cons: Intent has no home, so the TUI still cannot start work.
> - [ ] **B. Five panels plus Now as the default panel (Recommended).** Pros: full parity with the IA; every section exists on every surface. Cons: Intent and Evidence panels need read models the TUI does not currently call.
> - [ ] **C. Defer all TUI work to the post-GA UX lane.** Pros: protects the T4-T26 order entirely. Cons: the TUI stays the surface most out of step, and gh:#6399 already scoped it into GA.
>
> Recommendation: B, with the Intent and Evidence panels allowed to ship as read-only lists.
>
> ## Related
> gh:#6406 (Decision 1 option C), gh:#6399 (S6), GA plan T28.
>
> ## How to respond
> Tick one box, then comment `approve`, `hold`, `revise` or `drop`.

---

### Draft sub-issue 3 — Vizor surface: one name per canvas, Journeys populated, Agent Studio v1

> **Scope: GA-v1 (naming, Journeys, empty states, Agent Studio v1 per widened T29). New canvases: post-GA.**
>
> ## Summary
> Give every Vizor canvas one name, group the 15 under the five shared sections, populate the Journeys canvas from a real `docs/journeys/`, fix the unregistered-workspace empty state, and define Agent Studio v1 against the charter record that actually exists.
>
> **Decision needed:** approve the Agent Studio v1 content model, since the widened T29 has no spec and is the owner's stated likeliest GA miss.
>
> ## Intent
> A user opening the browser finds the same five sections as the terminal, can reach every canvas from the switcher, and sees the project's own journeys rather than an empty panel.
>
> ## Context
> 15 canvases in `VIEW_CATALOG` across 6 chrome categories; the switcher exposes 7 and renames 5 of them in transit (Gantt/Timeline, Product View/Product Journeys, Logical View/Logical Engine, World View/Ecosystem Radar, plus the roles-screen naming raised in gh:#6406). `_load_journeys()` parses `docs/journeys/*.md` on a documented schema; the directory does not exist, and `viz_views.py` carries a second, contradictory hardcoded journey set. On an unregistered workspace `GET /` falls through to a bare directory listing and `/health` 404s (gh:#6399 S15, partly `[temp-only]`). Agent Studio renders `charter_excerpt` plus a markdown `## Instructions` section, while `.synlynk/charters/*.json` holds `mandate`, `sfia_mapping`, `autonomous_authorities`, `escalation_triggers`, `behavioral_weights` and `wake_cycle_sop`. PR #6407 repaired data and navigation; T29 is widened to "full Agent Studio v1" with no spec.
>
> ## Scope
> 1. One name per canvas; all 15 grouped under the five sections; switcher reaches all or explicitly marks advanced.
> 2. `docs/journeys/*.md` written for the six journeys; the `viz_views.py` fallback removed or reconciled to the same source.
> 3. Empty states per section 4.5; `GET /` renders the designed page; `/health` answers.
> 4. Agent Studio v1: mandate, authorities (enforced versus guidance), escalation triggers, SFIA mapping, harness assignment, and recent activity per role.
> 5. Out of scope: new canvases, redesign, Enterprise views, hosted Vizor.
>
> ## Approaches
> Decision 1: Agent Studio v1 content source. Status: **OPEN**
> - [ ] **A. Render the charter JSON record directly** (`mandate`, authorities, triggers, SFIA). Pros: shows the richest structured data the product holds about its own agents; no new data model. Cons: the markdown-charter path and the JSON path both exist and would need reconciling.
> - [ ] **B. Keep the markdown charter as the source and fix the parser only.** Pros: smallest change; PR #6407 already moved this way. Cons: leaves authorities and escalation triggers invisible, which is most of what a reviewer wants to know.
> - [ ] **C. Both: JSON record for structure, markdown for prose.** Pros: nothing is hidden. Cons: two sources to keep consistent, which is the bug class this issue exists to fix.
>
> Recommendation: A, with the markdown prose shown as the role's description field.
>
> Decision 2: scope of the renaming in GA week. Status: **OPEN**
> - [ ] **A. Rename everything now, one PR.** Pros: the vocabulary lands once; the parity test can be written immediately. Cons: touches many templates during a fix-only period.
> - [ ] **B. Rename only the canvases the five sections need, defer the rest.** Pros: smaller blast radius in GA week. Cons: a partially renamed product is harder to explain than either end state.
>
> Recommendation: A if it lands by 2 January, otherwise B.
>
> ## Related
> gh:#6406, gh:#6399 (S15, S16, S17), gh:#6373 (board model), PR #6407, GA plan T29.
>
> ## How to respond
> Tick one box under each decision, then comment `approve`, `hold`, `revise` or `drop`.

---

### Draft sub-issue 4 — Companion surface: v1 on by default on a named allowlist; v2 deferred

> **Scope: GA-v1 for the v1 hint. v2.1 REPL: post-GA.**
>
> ## Summary
> Turn the existing companion hint on for a short allowlist of commands and make its `[Nudge]` line come from the shared Now resolver instead of hardcoded text. Defer the v2.1 interactive REPL entirely.
>
> **Decision needed:** confirm that enabling the v1 hint by default on an allowlist is acceptable for GA, and that v2.1 is post-GA.
>
> ## Intent
> After every meaningful command, the product says what happened and what to do next, in the shared vocabulary — so a user is never left guessing on any surface.
>
> ## Context
> `synlynk/companion.py` implements the 4-part anatomy (`[Signal] [Context] [Nudge] [Deep Links]`) with OSC-8 hyperlinks, a 6-stage relationship model, a 4-value developer-segment model and `apply_domain_vocab()`. It is off by default (`SYNLYNK_COMPANION`, default `0`); stage and segment come from environment variables rather than the telemetry inference the docstring describes; the one wired hint hardcodes its nudge and a localhost link; `apply_domain_vocab` has no caller. "Fenced Companion v2.1: interactive CLI sounding board (`synlynk companion chat` REPL)" is story-6f97c5a0, in Plan, no spec.
>
> ## Scope
> 1. Default-on for `init`, `dispatch`, `jobs`, `status`; off elsewhere; one documented way to silence it.
> 2. `[Nudge]` from the shared Now resolver.
> 3. `[Deep Links]` resolve to the running Vizor port, not a hardcoded localhost default.
> 4. Out of scope: the v2.1 REPL, telemetry-based stage inference, domain-vocabulary activation (depends on the post-GA Domain Pack work).
>
> ## Approaches
> Decision 1: default-on scope. Status: **OPEN**
> - [ ] **A. On for the four-command allowlist (Recommended).** Pros: a new user meets the companion at exactly the moments that matter; bounded blast radius. Cons: inconsistent — the same command family behaves differently depending on the verb.
> - [ ] **B. On everywhere.** Pros: consistent. Cons: adds output to 282 commands during a fix-only week, including machine-read paths.
> - [ ] **C. Stay off; document it.** Pros: zero risk. Cons: no user meets the companion at GA, and the IA loses the one element that carries vocabulary across surfaces.
>
> Recommendation: A.
>
> ## Related
> gh:#6406, story-6f97c5a0, GA plan T28.
>
> ## How to respond
> Tick one box, then comment `approve`, `hold`, `revise` or `drop`.

---

### Draft sub-issue 5 — Editor extension surface: version parity and shared names

> **Scope: GA-v1 for parity and naming. Authoring features: post-GA.**
>
> ## Summary
> Bring the VS Code / Open VSX extension to version parity with the CLI, rename its three trees to the shared section names, and add one command that opens Vizor.
>
> **Decision needed:** confirm the extension is in GA scope at all, given it is not on the 4 January critical path.
>
> ## Intent
> A developer who meets synlynk through the editor sees the same five sections and the same version as a developer who meets it through the terminal.
>
> ## Context
> `clients/vscode/package.json` is at `0.41.5` against repo `VERSION` `0.41.7`. Three trees (Fleet Health & Quotas, Project Goals & Milestones, Dispatched Jobs & Reviews), six commands, a status bar item, an event watcher, 13 test suites, `untrustedWorkspaces: limited`. Published to the Marketplace and Open VSX by `.github/workflows/release-vscode.yml`, gated on `scripts/release_guard.py --require-approval`, failing if either publish fails. No contributed configuration keys. Whether the published listings are current was not checked.
>
> ## Scope
> 1. Version read from or asserted against `VERSION` in CI.
> 2. Trees renamed Team, Intent, Work; one `Synlynk: Open Vizor` command.
> 3. Listing copy handled by the gh:#6396 public-surface PR, not here.
> 4. Out of scope: goal/story authoring, approval actions, cost views, onboarding, configuration keys.
>
> ## Approaches
> Decision 1: GA scope. Status: **OPEN**
> - [ ] **A. Parity and naming only, in the gh:#6396 public-surface PR (Recommended).** Pros: no extra lane; the version claim is a public-text problem and that PR already owns public text. Cons: couples an extension change to a docs PR.
> - [ ] **B. Its own small story in the post-GA UX lane.** Pros: keeps the GA PRs clean. Cons: ships GA with the extension advertising a version the CLI does not have.
> - [ ] **C. Out of GA scope; document the skew.** Pros: zero GA cost. Cons: the skew is exactly the class of problem gh:#6399 flagged as blocking for install.
>
> Recommendation: A for the version assertion, B for the renaming.
>
> ## Related
> gh:#6406, gh:#6396, gh:#6399 (S1), GA plan T28.
>
> ## How to respond
> Tick one box, then comment `approve`, `hold`, `revise` or `drop`.

---

## 6. GA fit

### 6.1 What this adds to the 4 January plan

The approved order (memory `ga-reorder-decisions-2026-12-31`, gh:#6373/gh:#6406) is: **1 Jan** T4, T6, T12, T15, T21, T28, start T29; **2 Jan** T13, T14, T16, T18, T19, T17, T23, T20, T24; **3 Jan** T26, finish T29, T30; **4 Jan** T31, T32. T22 and T25 are deferred post-GA; T29 is widened to full Agent Studio v1 and has no spec.

This review adds exactly three things to that plan, and all three fit inside T28 and T29 rather than beside them:

1. **The vocabulary document** — section 4.5, one file, settles gh:#6406 Decision 2 option A. It is a docs artefact with a test that scans both surfaces for the agreed names. No lane.
2. **The journey document** — section 3, written into `docs/journeys/*.md` in the schema `_load_journeys()` already parses. This is the single highest-value-per-hour item in the document: it populates an existing empty Vizor canvas, satisfies gh:#6406's "one journey document", and gives gh:#6399's S10 capability introductions somewhere to live — with no new code. No lane.
3. **The Now resolver** — section 4.4, one small module with four consumers. This is the only item here that is genuinely new code, and it is the only one that changes how the product feels. It belongs in T28.

Everything else in section 5 is a renaming or an empty-state fix folded into T28 (CLI, TUI) and T29 (Vizor), plus the Agent Studio v1 content decision that the widened T29 needs anyway.

### 6.2 What could be cut

In cut order, matching the GA plan's own cut discipline (minimal Vizor view cuts first):

1. **Extension renaming** (draft 5 Decision 1 option B) — post-GA. The version assertion stays, because a wrong version in a public listing is the same class of defect as the three-install-routes finding.
2. **TUI fifth panel** (draft 2 option A instead of B) — rename only, Now as a header line.
3. **Vizor full renaming** (draft 3 Decision 2 option B) — rename only what the five sections require.
4. **Companion default-on** (draft 4 option C) — document it and ship it off. This is the cheapest cut and the one that costs the most in perceived coherence, so it should be the last considered, not the first.

What must not be cut: the vocabulary document, the journey document, and the Agent Studio v1 content decision. The first two are nearly free and the third is already inside T29.

### 6.3 Recommended sequencing

| When | Item | Where it sits |
|---|---|---|
| Before 1 Jan (now) | Owner answers the three questions in section 6.5 | — |
| 1 Jan, alongside T28 | Vocabulary document plus journey document committed | Docs, no lane |
| 1 Jan, inside T28 | Now resolver plus `status` first-run lead | Folds into gh:#6399 S7 |
| 1-2 Jan, inside T29 | Agent Studio v1 per draft 3 Decision 1 | The widened T29's missing spec |
| 2 Jan, inside T29 | Journeys canvas populated; empty states; canvas naming | gh:#6399 S15, S17 |
| 2 Jan, inside T28 | TUI rename plus non-TTY contract | gh:#6399 S6 |
| 2 Jan, inside gh:#6396 | Extension version assertion | Public-surface PR |
| 3 Jan, T30 | Journeys exercised as the rehearsal script | Shared with gh:#6396 |
| Post-GA | Standing UX lane (gh:#6406 Decision 1 option A), companion v2.1, Native Skill, Domain Pack surfaces, extension authoring, TUI framework decision | — |

T4-T26 are not displaced: nothing above opens a new lane. The two documents are PM/docs work, and the code items are inside T28 and T29, which are already in the approved order.

### 6.4 Explicitly deferred post-GA

Per owner instruction and the GA reorder decisions: **Native Skill** surface changes (gh:#5371, T27), **Domain Pack** surface changes (gh:#5974) beyond the `domain install` entry point already proposed as gh:#6399 S13, **WINGMAN** (T22), **adopting the owner test project** (T25), **companion v2.1** (story-6f97c5a0), **TUI framework migration**, **hosted/Team/Enterprise Vizor**, **extension authoring features**, and the **standing UX lane** itself. None of these are designed in this document.

### 6.5 The three questions the owner must answer

1. **Which IA?** Option A (five lifecycle stages), Option B (six ProductOS layers), or Option C (question-first with a lifecycle spine, recommended)?
2. **Agent Studio v1 content source** — charter JSON record (recommended), markdown charter only, or both? This unblocks the widened T29, which has no spec and is the stated likeliest GA miss.
3. **Does the companion ship on by default** for the four-command allowlist (recommended), everywhere, or off? This decides whether a GA user meets the companion at all.

A fourth, lower-stakes question if there is appetite: should the five surface sub-issues in section 5 be filed as children of gh:#6406, or folded into the existing gh:#6399 story list?

---

## 7. What is unknown or unverified

Stated plainly, per the task's instruction:

- The TUI, `synlynk launch` and every Vizor browser canvas were **not run** by this job. All behavioural claims about them are read from source or cited from the gh:#6399 recon.
- Whether the published VS Code Marketplace and Open VSX listings are current was **not checked**.
- The GA goal's story records were not enumerated: `synlynk story list` takes no `--goal` filter and `synlynk goal status` rejected a positional goal id at v0.41.7. The GA task list used here is the plan document T1-T32, not `state.db`.
- Findings marked `[temp-only]` on gh:#6399 are carried forward unchanged and still require the T30 clean-machine re-test.
- No estimate of implementation effort is offered for any item; sizing is TPM work.
- This worktree and its branch were pruned by an external sweep mid-job and recreated from `origin/main` at `70a0210c`; no work was lost, but nothing in this document predates that commit.
