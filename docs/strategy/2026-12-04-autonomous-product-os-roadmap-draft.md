# Autonomous Product OS — Roadmap Draft

**Date:** 2026-12-04
**Status:** Draft for review — not approved, not scheduled. Builds on [2026-12-03 Product Positioning Brainstorm](./2026-12-03-product-positioning-brainstorm.md) and the inspected 6-layer audit (2026-12-04).
**Authors:** Synthesized from inspected code + specs (`synlynk-native-skill`, `release-tracks`, `domain-pack v2`, `constitution/charter`, `routing`, `intent`) — no new implementation authorized.
**Prior decision anchors:** `goal-483f99a3` (native skill, 24 tasks), release-tracks `commit df992a9d` (stable/preview + Maintainer/QA/human separation), multi-layer pack `dec-c78d95ab` (two-axis model).
**Panel review (2026-12-05):** `dec-917fa515` (claude+codex+agy, brief-only), `dec-e94e2b4c` (pre-read round; codex produced no opinion) and `dec-ebfb719d` (amendment review, approve-with-changes, applied). The corrections below were each checked against the cited source file before being applied; two panel claims were found overstated and are noted in §8 and §14.
**Terminology (per platform-vision 2026-10-23, "Entitlement" collision):** wherever this draft says *entitlement*, read **Plan / License Tier**. `EntitlementTier` in `synlynk/models.py` is the unrelated per-model billing enum and must not be reused for account-level gating in code or docs. A mechanical rename of this draft is a follow-up.

---

## 1. Vision recap

> **Synlynk is the locally controlled operating system for AI-powered product development. It turns product intent into coordinated work performed by a governed team of workspace agents, using suitable available harnesses, models, and domain expertise, with decisions, execution, and evidence connected throughout the product lifecycle.**

Short line: *From product intent to accountable outcomes.*

6-layer operating model (positioning § product operating model):

| # | Layer | Question | Synlynk concept |
|---|-------|----------|-----------------|
| 1 | **Intent** | What outcome, why? | Goals + intent-based PM (capture → associate → approve → link) |
| 2 | **Organization** | Who is responsible, what authority? | Workspace agents, charters, constitution (laws 0-3), invariants |
| 3 | **Planning** | What happens, in what order? | Roadmap Studio, goals→stories→deps→decisions→arcs |
| 4 | **Intelligence** | Which harness/model should do it? | Capability/cost/availability/policy-aware dispatch |
| 5 | **Expertise** | What domain practices/tools? | Domain packs + contextual knowledge (two-axis: knowledge vs capability) |
| 6 | **Accountability** | What happened, evidence? | Lifecycle records, verification, review, provenance, release gates |

This roadmap gets that model from **mechanism exists** to **autonomous experience provable** for two delivery modes:

- **(4a) Core + Personal Edition** — green/brown-field project **initiated locally by the user**; autonomy runs on their machine/workstation.
- **(4b) Managed Autonomous Product (MAP)** — user supplies **intent on synlynk.com**; Synlynk transforms/builds and **operates the product** (hosted execution, billed, observable via Vizor).

Team & Enterprise tenancy/governance is explicitly **deferred** (see §7).

---

## 2. Gap inventory — what hasn't been brainstormed / designed / planned / implemented

Audited 2026-12-04 against `synlynk/*.py` (253 modules), `docs/superpowers/specs/*.md` (358), `tests/*.py`, and `state.db` schema. Categories per layer.

### 2.1 By maturity stage

| Stage | Meaning | Examples (by layer) |
|-------|---------|---------------------|
| **Not brainstormed** | No agenda/charter exists | End-to-end **intent-only creation** for MAP: user writes “build me a fintech ledger with Stripe + Postgres” on synlynk.com and a managed product repo + infra appears — no spec defines that onboarding, scoping, or budget-consent UX. Cross-domain composition at runtime (fintech core + payments domain + AWS + Jira stacking order) is decided (`dec-c78d95ab` = two-axis) but **not brainstormed as a running UX**. **Residency / data-boundary** product choice for MAP local-control claim — undefined. |
| **Brainstormed, not designed** | Agenda exists, no approved spec | **Intent semantic association**: `intent.py` uses token overlap; LLM-enriched association + human confirm/reject UX is not brainstormed. **Offline local-control proof**: which data leaves machine per pack/harness is not designed. **Managed product cost-metering UX** (FinOps wallets) — no approved UX spec. |
| **Designed, not planned** | Spec approved (Draft or Approved), no implementation plan committed | **Release Tracks** ([2026-12-04-release-tracks-candidate-selection-design.md](../superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md)) — approved 2026-12-04 but Phase 0 not planned ticket-by-ticket; **Multi-layer pack 2-axis** (`dec-c78d95ab` approved) and **Domain Pack Framework v2 + Tri-Graph** (schemas shipped, composition not planned); **Constitution/charter v2** binding to dispatch injection — designed, loader not in dispatch path. |
| **Planned, not implemented** | Plan committed, stories not merged | **Native Skill Stage 0** (`skills/synlynk/`, 13 forked + 4 new skills, `instruction_sync.py`, manifests, `SessionStart` hook — [native-skill design](../superpowers/specs/2026-11-18-synlynk-native-skill-design.md) + [plan](../superpowers/plans/2026-11-18-synlynk-native-skill.md), 24 stories, 0 merged). **Harness routing manifest mechanics** (§2 of that design). **Release Tracks Phase 0** inventory + publication boundary — planned in design, no PRs. **Vizor interactive HUD + `state.db` DR snapshot/restore** (`goal-70317121`) — spec only. |
| **Implemented, not robust** | Code + tests exist, gates in observe / sample floors unmet | **Intent capture** ([intent.py](../..//synlynk/intent.py)) — heuristic, not verified semantic; **Routing** ([routing.py](../..//synlynk/routing.py) `SAMPLE_SIZE_FLOOR=5`) — mostly round-robin in prod; **Policy gates** (`require_linked_goal_mode`, `require_roadmap_placement_mode=observe`) — advisory; **Domain packs** (`domain_packs/*.json` 1.5K skeletons + `packs/mobile_applications.json`) — schema ready, content thin; **Provenance** ([provenance.py](../..//synlynk/provenance.py) requires `local-cli` + `attested_by`) — legacy jobs un-backfilled; **Vizor Gantt** — renders `goals` but no single-issue release ticket yet. |

### 2.2 Layer-by-layer gaps

**L1 Intent:** No non-interactive `synlynk intent capture` → auto `goal create` → human approve loop; threshold for auto-link (`>0.6` token score) not calibrated; GitHub issue intent capture (`capture_github_intents`) exists but not wired to FTUE for MAP.

**L2 Organization:** Only `Support Engineer` durable via cron; `TPM`/`Release`/`PM` wake cycles spec'd but not durable per-project fleets; `Agent Charter` dataclass exists but charter→dispatch injection is file-based, not policy-enforced; floor-of-5 exception for capability routing not yet measured.

**L3 Planning:** `story_dependencies` table exists but Roadmap Studio has no drag/reorder with cycle detection; `decisions → goals → arcs` drift gate exists but requires `synlynk decide --record` linking to pass — not yet a normal FTUE step; `release_split_approvals` not surfaced.

**L4 Intelligence:** Live router ready, empirical data thin (cost_entries/capability_ratings below floor); quota/availability comes from `quota_capture.py` but not from live harness probes; sub_floor `deploy/infra` guard defaults `observe`.

**L5 Expertise:** Two-axis decided, only knowledge-axis skeletons shipped; infra-provider pack (AWS thin interface `provision/deploy/secrets/observe`) and business-tool pack (GitHub/Jira least-privilege adapter) not shipped; Tri-Graph compiler (`domaingraph.py`) computes `code_to_domain`/`doc_to_domain` but no pack-selects-charter binding.

**L6 Accountability:** Ledger is SQLite `state.db` + `wal_ledger`; no signed channel record linking `(track, version, commit/tree, artifact digest)`; `release_vscode.yml` / `release_pypi.yml` not yet under common coordinator; cost attribution per MAP tenant not designed.

---

## 3. Improvements already planned (or needing a plan)

| Theme | Planned via | What it fixes | Needs a new plan? |
|-------|-------------|---------------|-------------------|
| **Native Skill Stage 0** — `skills/synlynk/` (13 ceremonies forked from superpowers + `using-synlynk`, `using-agent-studio`, `using-github`, `managing-work-items`, `using-memory-and-devlogs`), `instruction_sync.py` collapsing `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`/`.cursorrules`, per-harness manifests + `SessionStart` hook | [native-skill design](../superpowers/specs/2026-11-18-synlynk-native-skill-design.md) + [24-task plan](../superpowers/plans/2026-11-18-synlynk-native-skill.md) — **not yet implemented** | Harness parity + instruction adherence (the 18% constitution not drifting from 82% generic craft) — prerequisite for claiming “governed team behaves same everywhere” | **No** — plan exists, needs execution (split per §3 of this doc for Core vs MAP) |
| **Harness Routing Manifest Mechanics** | Same design §2, `harness_manifest.py`, live router `SAMPLE_SIZE_FLOOR=5` | Deterministic harness→task_type eligibility + capability fallback | No — task 24 of native-skill plan |
| **Instruction Adherence Verification** | Deferred issue #5353 (“Spec B”, harness-parity thread) — **no design yet** | Proves agents actually loaded `using-synlynk` vs claimed it | **Yes — needs brainstorm → spec** (defer until Stage 0 lands) |
| **Structured Receipt Evidence** | #4327; draft spec/plan PR #5725; implementation PR #5750; related #5236 and #5723. The spec header is stale: Nikhil approved the reviewed design and subsequently approved proceeding with the plan in the session | Distinguishes first *captured* output from a final-response self-report and from missing or unverifiable evidence; neither proves comprehension or provides tamper resistance | **Park for later pickup** alongside Instruction Adherence Verification (#5353) after Stage 0. PR #5750 has changes requested; resolve container-path ambiguity, re-review and satisfy policy before integration. Observe-only, disabled by default; ledger and reconciliation remain subsequent work. Separate merge enforcement under #5236. |
| **Release Tracks Phase 0–1** — immutable candidates, Maintainer/QA/human separation, probe-before-retry, stable/preview channels | [release-tracks design](../superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md), `release_authority.py`, `release_candidate.py`, `release_packaging.py` | “Accountability” pillar: promotion is evidence-bound, not branch-name magic; required for both Core (local release) and MAP (hosted publish) | **Yes — break Design § Phase 0/1 into a 6-task plan** (inventory → publication boundary → inventory gate → coordinator → single-issue Release Studio) |
| **Domain Pack v2 + Multi-Layer (two-axis) → Lite vs Deep** — `DomainPackV2` schema, `domain_pack_loader.py` precedence, Lite = Add-in (≤1.5K, no host, `domain_packs_lite`), Deep = Opt-in per Industry/Domain (verified `TaskDefinition` + `StackDefinition.tools` + Tri-Graph, `domain_packs_deep`/signed MAP registry; see 2026-11-30 strategy amendment) | [domain-pack-framework-v2](../superpowers/specs/2026-11-28-domain-pack-framework-v2.md) + [v2.1](../superpowers/specs/2026-11-30-domain-pack-framework-v2-1-multimodal-and-multi-layer.md) + [`dec-c78d95ab` + 2026-11-30 Lite/Deep amendment](../strategy/2026-11-30-multi-layer-pack-and-maps-strategy.md) | **Expertise** pillar: Lite bundled with Personal (heuristics), Deep billed per vertical with permissioned infra + audit | Amended — Lite to ship as the [A1] Add-in (the shipped v0.40.0 delivered the schema, loader and CLI only), Deep validated as a Track B Opt-in with one AWS + one GitHub pack first |
| **Intent Semantic Upgrade** | Not yet planned — gap in §2.1 | L1 token overlap → LLM-enriched + human confirm | **Yes — small spec** (keep heuristic as fallback, add optional LLM scorer behind flag) |
| **MAINTAINER Charter Expansion & Workspace Node Health** — nightly `L1/L2/L3` worktree hygiene, per-stage `24h` cycle SLA (paused on quota exhaustion), and least-privilege disk/env health (`pytest` retention, `daemon.log` rotation, `$TMPDIR` guards) | [maintainer-charter-node-health-design](../superpowers/specs/2026-12-07-maintainer-charter-node-health-design.md) (PR #5768) | Prevents worktree bloat (`405+`), `$TMPDIR` exhaustion (`92.3 GB`), and unbounded `Goal → Merge` cycle stalls across both Core and MAP | **Yes — break spec into implementation plan after spec review** |
| **Cloudflare edges (non-runner)** | [cloudflare-fit](../strategy/2026-12-02-cloudflare-fit.md) (exploratory, not amending platform vision) | MAP relay: Tunnel+Access fronting NATS hub, Worker as webhook witness, DO fan-out for Vizor — supports “local discovery with Tunnel” without replacing runner | No — treat as MAP Pillar 3 options, not Core prerequisite |

---

## 4. What must be made more robust to **prove** the claims

Positioning doc § *Message pillars and evidence required* already says: do not claim governance/intelligence/domain value/local-control without demonstrated coverage. Robustness checklist (each becomes a release gate):

**Governance (L2/L6):**
- Charter scoping + invariant violated → blocked, with **independently attributable review** visible in one workflow (spec → plan → dispatched implement vs non-author reviewer → `synlynk policy check-merge` provenance). Gate in `enforce` not `observe` for Core.
- `synlynk doctor` distinguishes **enforced vs advisory** and where gaps remain; no false green.

**Intelligence (L4):**
- Show routing inputs → selection → sample size → cost estimate vs actual for every dispatched story; publish `capability_ratings`/`cost_entries` sample floor and cold-start round-robin explicitly. Never promise optimal/cheapest without comparative evidence.

**Intent→Roadmap continuity (L1/L3):**
- Demo **objective → goal → stories → chartered role → dispatch → review → evidence → release → operation** in one connected journey, with incomplete/unplaced work and human decision points visible in Roadmap Studio. Goal-to-candidate links are many-to-many; closing a release does not auto-close a goal.

**Domain packs (L5 — Lite Add-in vs Deep Opt-in):**
- **Lite (Add-in, pre-Launch):** Prove with an actual Lite pack per Industry/Domain (e.g., `broadcast_ott_video` Lite, `fintech_core` Lite) — deterministic `core < industry_core < domain(Lite) < project` precedence, ≤1.5K, selection visible in `domain_packs_lite` (Personal-bundled). No host, no verification.
- **Deep (Opt-in, post-Launch with Hosted):** Prove with one Deep variant per vertical (Lite + `TaskDefinition.verification_command` + `StackDefinition.tools`) — requires `domain_packs_deep` (+ `infra-aws`/`tool-github` fulfilment), permission grant + audited path, signed registry for MAPs, metered. Deep’s verification runs as a tool, not a slice, so the ceiling holds.

**Local control & traceability (L1–L6):**
- Table of what workspace controls locally (rules, context, data, harness choice, execution settings) vs where data leaves machine (hosted harness TX even when “local”). Full provenance is a goal until coverage demonstrated.

**Release integrity (L6):**
- Candidate = `(repo, track, version, commit/tree, artifact manifest digest, required targets, policy version, QA receipt)`. Human stable approval bound to that tuple; new commit or new digest → new revision → fresh soak/QA. Build-once in trusted CI → promote same files (no rebuild); CI verifies authorization+hashes before upload. Upgrade verifies signed channel record; missing record → preserve installed version, never silent fallthrough.

Each robustness item maps to a **falsifiable test** in `tests/` (see release-tracks § Verification contract — parallel freeze, snapshot fidelity, channel selection, soak/severity/target gates, no duplicate publish, work-start approval ≠ release-cut).

---

## 5. Dual-track delivery — (4a) Core + Personal and (4b) Managed Autonomous Product

### 5.1 Shared substrate (both tracks)

- **Native Skill substrate slice** (harness parity + instruction adherence) — the only thing both tracks need before anything else. Without it, “governed team” diverges per harness.
- **Release Tracks Phase 0** — non-publish blocking boundary (inventory branch/tag protections, roles, publisher paths, `skip-existing` trap) so autonomous operation cannot silently publish.
- **Policy profile `personal` default** — `require_linked_goal_mode`/`require_roadmap_placement_mode` gated via `editions.py`, clean `init` output, `governs_enabled` flag opt-in per `dec-XXX` editions spec.
- **Lite Domain Packs (Add-in substrate)** — `domain_packs_lite` bundled with Personal (inert knowledge packs ≤1.5K). Lite is the Expertise add-in; Deep is not substrate — it is a Hosted opt-in (see §5.3 + strategy amendment).
- **MAINTAINER node & cycle hygiene** — nightly `L1/L2/L3` worktree cleanup, per-stage `24h` cycle SLA (paused on quota exhaustion), and least-privilege disk/environment safeguards (`pytest` retention, `daemon.log` rotation, `$TMPDIR` thresholds) shared by Core local workspaces and MAP ephemeral nodes ([2026-12-07 spec](../superpowers/specs/2026-12-07-maintainer-charter-node-health-design.md)).

### 5.2 Track A: Core + Personal — green/brown-field autonomous experience initiated by the user

**User outcome:** `synlynk init` (greenfield) or `synlynk init --brownfield` on a local repo → **autonomous product loop** runs locally: intent capture → `synthesize_greenfield_goals` / `synthesize_brownfield_goals` → human approves goals → `using-synlynk` drives brainstorm→spec→plan→GOVERNS-linked stories → capability-aware dispatch to any **one or more** of Claude/Codex/Agy/Grok (or single harness) → non-author review → candidate → human-approved `stable` (local). No accounts, no cloud.

**Needs (from §3):** Native Skill substrate + harnessed FTUE + **Lite Domain Packs as Add-in**. Deep packs and hosted infra deferred.

**Key specs to wire:** `greenfield_blueprints.py` + `brownfield_synthesizer.py` + `intent.py` (semantic upgrade) + `routing.py` + `roadmap_studio.py` (Studio as local evidence ledger) + `first_win.py`/`first_win_loop.py` + `domain_pack_loader.py` (`domain_packs_lite` bundled, no host).

**Add-in bundle (pre-Launch, Personal-bundled):** GOVERNS + Agent/Roadmap/Release Studios + **Lite Domain Pack per Industry/Domain** (e.g., `media_core` + `broadcast_ott_video` Lite — ≤1.5K, curated, no credentials). This is the §B.2 Lite tier per strategy amendment.

**FTUE gate (per editions spec):** 5 harnesses × (greenfield + brownfield) VM matrix, all green, zero GOVERNS strings in output when personal. `synlynk doctor` warns, never blocks. Lite pack selection visible (`domain_packs_lite` loaded) but not required for green first-run. Wingman/companion fenced behind explicit opt-in (`synlynk enable companion`), leaves no residual state if declined.

### 5.3 Track B: Managed Autonomous Product — intent → product built & operated by synlynk.com

**User outcome:** On **synlynk.com** user provides intent (“build an X with Y constraints”) → platform **synthesizes a product workspace** (goals, roadmap, charters), provisions an **ephemeral MAP workspace** (Fleet Templates → Hetzner host via `synlynk swarm lease` / Fly runner), dispatches through the same governed loop, surfaces live progress in **Vizor** (Gantt + state.db snapshot), and on stable promotion **publishes + operates** the product (artifacts, channel, rollback) under a billed tenant.

**Needs (from §3 + §5.1):** Everything in Track A **plus** Website + Platform + Payments + Hosted execution (see §6) + **Deep Domain Packs (Opt-in per Industry/Domain)**. MAPs are **permissioned**: signed, version-pinned packs from a **curated registry** only (per `dec-c78d95ab` + Lite/Deep amendment).

**Opt-in bundle (with Hosted Infra, per Industry/Domain):** Hosted Infra (Relay → Hetzner Node → Fly Swarms) **and** **Deep Domain Packs** (`domain_packs_deep` — Lite + verified `TaskDefinition` + `StackDefinition.tools` + Tri-Graph, e.g., `broadcast_ott_video` Deep with CMAF oracle). Deep runs as a permissioned tool (not a prompt slice), requires `domain_packs_deep` entitlement (billed), at least one `infra_provider` fulfilment, metered per tenant. MAP DIY consumes Lite+Deep from registry; MAP Outcome-based adds outcome-verification on top.

**MAP-specific design still missing (must be brainstormed before spec):**
- MAP workspace lifecycle (intent form → scoped goal synthesis → human goal approval → auto dispatch consent + budget ceiling).
- Deep pack selection + consent UX per Industry/Domain (which Lite is bundled vs which Deep is opt-in + priced).
- Tenant isolation, secrets boundary, and data residency choice UX.
- Hosted runner contract (Hetzner VM vs Fly ephemeral vs future BYO-cloud) behind provider-neutral `provision/deploy/secrets/observe`.
- Cost attribution + budget-cap enforcement (wallets) per tenant — blocks “operate” claim.

**Forgotten-items check (2026-12-04, per editions-inventory):** All other capabilities slot cleanly: `capability_pack` export / SWE Oracle → Core (export) with signed attestation as Hosted; `context compaction` / `autonomous_tpm_daemon` / `greenfield_genesis` / `organogram_canvas` → Core; `vizor_local` / `mcp_server_local` → Core add-ins; `audit_retention`/`sso`/`rbac`/`data_residency`/`swarm_cloud_provisioning`/`ibpd_tier2/3` → deferred to Team/Enterprise (see §7) or Hosted opt-in. No new pillar needed beyond Lite/Deep split above.

---

## 6. Website, Platform + Payments — required for (4b)

All from **Synlynk.com Platform Vision** ([2026-10-23-synlynk-com-platform-vision-design.md](../superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md), approved 2026-10-23). Phased to avoid blocking Core:

| Phase | Ships | Connects to | Why order matters |
|-------|-------|-------------|-------------------|
| **P2-W1 Website** | `synlynk.com` off GitHub Pages (Eleventy static), Eleventy + login shell (public narrative — “operating system” pitch + docs) | No identity dep; can ship in parallel with Core hardening | No `accounts` yet — static site is the only piece with no identity dependency (per 2026-11-20 panel) |
| **P2-W2 Platform Identity + Entitlements** | Accounts, orgs, entitlements, discovery (Phase 1 per vision) | Replaces honor-system `edition` string; `editions.py` becomes entitlement-checked | Must precede billing and any hosted publish — entitlement gating is the MAP control plane |
| **P2-W3 Billing + Metering** | Stripe usage plans, plan-aware capability gating, metering layer (FinOps wallets lite) | Every paid MAP needs metering (per `dec-c78d95ab` trust model: MAP requires strongest controls) | Billing before paid add-ons — relay/nodes/swarms otherwise run without attribution |
| **P2-W4 Connected Vizor + State Backup** | Interactive HUD (local Vizor projecting workspace state) + cloud `state.db` snapshot/restore ([disaster-recovery runbook](../runbooks/state-db-disaster-recovery.md), `goal-70317121`) | Requires linked identity from W2; Agent Studio opt-in appears here | Vizor is MAP observability; snapshot is the “your workspace survives machine loss” proof for local-control claim |

**Status today:** All P2 specs **approved**, none published as a live platform — treat as **deferred until after Core FTUE green** (see §8 sequencing).

---

## 7. Deferred — Team & Enterprise dependencies

Explicitly out of the Autonomous Product OS scope; track but do not design/plan yet:

- **Team:** Multi-seat licensing, shared runner pools, org-level RBAC over roles, collaborative Roadmap Studio (concurrent architects/PMs), team-level cost wallets and budget arbitration.
- **Enterprise:** SSO, residency guarantees, audit retention + export, policy-as-code charter enforcement at org scale, sovereignty/air-gap edition, portable execution-provider contracts.
- **Research horizontals:** Multi-repo mesh (federated polyrepo swarms), sovereign recovery phrases, decentralized verification marketplace, community marketplace (platform Phase 5), model-cost optimization beyond metering.

These are **blocked on P2-W2/W3** (identity + billing) — no team seat can exist without an `org` and an entitlement. Attempting them before Core FTUE + MAP Wallets outruns measurement (`capability_ratings`/`cost_entries` floor).

---

## 8. Phased roadmap draft (sequence, not dates)

Uses the panel’s pillar order + the approved **stable/preview + immutable-candidate** release model (no long-lived `unstable`→`staging` soak as branch promotion; soak is **candidate-specific evidence**). `pre-X` is preview channel, `X` is stable.

```
Track S (Substrate) ──────────────────────────────────────────────────────────────
  v0.41.0  [Track S] Harness Substrate (narrow slice of goal-483f99a3) — next numbered release
    From 24-task tree: manifest adapters (claude/codex/cursor/gemini) + using-synlynk
    meta-skill + instruction_sync.py + SessionStart hook only. Add-ins below (GOVERNS,
    Studios, Lite packs) stay behind the opt-in gate and ride the FTUE release [A1].
    Gate: 4-harness FTUE can render instruction pointers without drift; spec adherence
    is structurally possible.
    Depends on: harness-routing-manifest mechanics (§2 of native-skill design).
    Validation dependency: harness-specific permission/dispatch guidance must be checked
    against #5728 findings (grant translation, enforcement, denial) under Full Fleet
    Harness Parity (#5054) before it is finalized; a declared scope is not proof of
    enforcement (PR #5729, draft, docs-only note on the native-skill spec and plan).

Track A (Core + Personal Autonomous OS — Add-ins bundled) ─────────────────────
  [A1]  Core + Personal FTUE — the autonomous loop locally + Lite Add-ins
    Unified init (greenfield blueprint + brownfield synthesizer) → intent capture
    (heuristic now, LLM scorer behind flag) → goal synthesis → human approve →
    GOVERNS-linked stories → live-routed dispatch (5-harness, single-harness proven) →
    non-author review → doctor checks.
    Add-ins bundled (Personal): GOVERNS + Agent/Roadmap/Release Studios + Lite Domain
    Pack per Industry/Domain (≤1.5K, `domain_packs_lite`, no host — e.g. media_core +
    broadcast_ott_video Lite). Fenced Wingman opt-in. Editions gate (personal default).
    Gate (P0 publication acceptance criterion; implementation is P1 work): VM matrix 5×2 all green, 100% first-run, zero GOVERNS strings when declined;
    Lite pack selection visible but not required for green first-run. This is the “prove
    one connected journey” release per positioning.
  [A2]  Day-1 Feedback + Support Loop (bridge to platform) — implements `dec-049b4dbf`
    `synlynk report` (allowlisted bundle) with a salted install hash (no raw ids),
    write-time redaction in the flight recorder with a user-visible off-switch, mandatory
    preview with no `--yes` bypass, whole-body secret scan, private `owner/repo` shown in the
    preview and user-droppable, a public-permanence warning, fingerprint normalization, a
    default-on recorder with a no-create guard, and a frozen bundle contract (formal
    conditions: salted hash + write-time redaction; the rest are `dec-049b4dbf` recommendations). Then
    `support_engineer.py` redaction audit + trace-attach UX + diagnostic plan on the issue.
    Telemetry stays default-off (`2026-11-08` opt-in spec). Named triage owner (QA role).
    Lite packs remain Add-ins; no Deep/hosted yet.
    Gate: both formal `dec-049b4dbf` conditions and every adopted recommendation test-covered; redacted bundle + plan on a live
    issue, no secrets leaked.

Working with synlynk (CLI-harness users: Claude, Codex, Agy, Grok) ─────────────
  Sequenced AFTER Track A core; does not gate Launch. Benefits anyone driving synlynk
  from a third-party CLI harness, where the harness owns the session and its compaction.
  [W1]  Task-boundary context management — gh:#5118, goal-e79062e8,
    spec 2026-12-07-task-boundary-context-management-design.md, panel dec in
    project-docs/decisions/2026-12-07-task-boundary-context-management-gh-5118.md
    Order (panel-revised): S0 scoped audit of the unlanded October slices -> S1 `context
    budget` + minimal in-task checkpoint -> S3 pack content (live git/DB state) -> S2
    boundary nudges -> thin S4 Claude hooks (PreCompact writes a pack; SessionStart on
    clear|compact), capped ~20% of effort. Pack = re-grounding aid, never a replacement
    for harness compaction. The `using-synlynk` skill is advisory; CLI/hooks are
    authoritative and correct without skill compliance.
    Depends on: Track S (v0.41.0 SessionStart hook, instruction_sync, using-synlynk), and
    LIVE-35 cost capture (occupancy and cost-per-task metrics).
    Gate: replay of a real mid-task compaction recovers story, open PRs and rescue
    bullets with zero lost open threads; cost-per-task before/after on >=5 tasks (a
    signal, not proof).
    Carry-over: boundary records, pack format and readers survive a synlynk-owned TUI /
    interactive Vizor loop; the hint and hook plumbing are the harness-hosted bridge.

────────────────────────────────────  Launch  ────────────────────────────────────
  Public promise = Track A (Core + Add-ins). Hosted Opt-ins available self-serve,
  not required for the announcement. Soak/waiver authority for stable not yet enforced.

Track B (Managed Autonomous Projects — Opt-ins, per Industry/Domain) ────────────
  Requires Track A green + §6. Hosted infra + Deep packs are Opt-ins, not defaults.
  v0.42.0-B  Public Surface (website) — synlynk.com off GitHub Pages
    New marketing surface (platform vision Phase 0). No account dep. Parallelizable.
  v0.43.0-B  Identity + Monetization — accounts/orgs/entitlements + Stripe + metering
    + domain_packs_lite vs domain_packs_deep entitlements.
    Replaces edition string; FinOps metering lands here. Gate: entitlement check gates
    any MAP or Deep action; reuse editions.py interface.
  v0.44.0-B  Connected Vizor + State Backup — HUD + cloud state.db snapshot/restore
    Requires linked identity (v0.43). Studios opt-in appears here post-onboarding.
  v0.45.0-B  Managed Execution + Deep Packs — Hosted Relay (NATS hub) → Hetzner Node
    (arc-goal-01C3FA0F) → Fly Dev Boost + Deep Domain Pack Opt-ins per Industry/Domain
    (Lite + TaskDefinition oracle + Stack.tools, signed registry, metered — e.g.
    broadcast_ott_video Deep with CMAF check). Validated with 1× infra-aws + 1×
    tool-github first. Relay → node → boost because relay extends GitHub flow, nodes
    need isolation proven, swarms need caps.
  v0.46.0-B  Hosted Swarms + Wallets — AWS/GCP swarm drivers + wallet UX + budget caps
    (platform Phase 4, goal-9897a44d) + MAP DIY → Outcome-based split: DIY = user steers
    each goal, Outcome-based = user declares outcome, Synlynk verifies delivery against
    Deep’s oracle. Caps mandatory (cost-inflation precedent).

Post-Launch ladder (each needs its own spec + measurement):
  v0.47+ Team — expansion of Personal to Team (multi-seat, shared runners, collaborative
           Studio, org RBAC — reuses MAP’s org + wallet).
  v0.48+ Enterprise — SOC 2 + approved Cloud/Local Infra (residency, audit retention/export,
           SSO, policy-as-code, approved infra lists, on-prem — blocked on wallet isolation).
```

**Version note (corrected 2026-12-05):**
- **Hetzner:** `v0.39.1` is **not retired** — the Hetzner Cloud Swarm Runner Driver shipped (#5464, with #5493/#5494 follow-ups; `synlynk swarm lease`). The 2026-11-20 panel's "withdraw/re-theme" was superseded by the 2026-11-23 pacing decision (`dec-a741f92e`), which restored it as P0. `v0.45.0-B` below is the *hosted* Hetzner **node** (managed, metered), a different deliverable from the shipped runner driver.
- **Numbering decision (owner, 2026-12-05):** `v0.40.0` is already taken (shipped 2026-11-30 as the Domain Pack v2 foundation), so **`v0.41.0` is the next numbered release** and is assigned to Track S. Later releases ([A1], [A2], and the Track B slots) are **unnumbered slot labels**; each gets its number when it is cut, under the release & versioning framework (`dec-0fbbe204`, approve-with-changes). Until then this section is a sequence, not a schedule. Intake ordering: [A2]'s `dec-049b4dbf` conditions must be met before any *public preview announcement*, even though [A2] is sequenced after [A1].
- **`v0.40.1` Fly Dev Boost** (from `dec-a741f92e`) conflicts with the rule that patch versions carry no features; it is carried here as part of the Track B hosted-execution slot, not as a patch. Whether a feature-bearing patch is ever allowed is a separate decision to settle with `dec-0fbbe204`.
- **`.45.0 native skills`** is reconciled into Track S above (per the 2026-11-20 panel).

**Channel cadence (per release-tracks):** Preview advances when its gates pass (no human required if policy allows, still needs independent QA receipt); stable needs **explicit human approval** of the exact `(repo, track, version, commit/tree, manifest digest, targets, QA receipt)` on **one GitHub Release ticket** (Release Studio links to it, does not proxy the approval). New `integration` commits do not invalidate an approved stable candidate; new `candidate` digest does.

---

## 9. Cross-cutting gates before any “Autonomous Product OS” claim

- **Release Tracks Phase 0** inventory done (branch/tag protections, publisher paths, roles/credentials, `skip-existing` trap) and the common **fail-closed publication boundary** enforced at every publisher (including TPM/`--post-release`) before any hosted publish is enabled.
- **Native-skill triage** complete: 24 tasks binned “substrate / post-launch / drop” per the FTUE-dependency cut rule — post-launch tasks (GOVERNS-coupled ceremonies, Vizor skill) re-slotted to v0.45+, not blocking Core.
- **Knowledge-pack composition (Lite Add-in vs Deep Opt-in)** proven with `Core < industry_core < domain(Lite) < domain(Deep) < infra < tool < project` precedence: one Lite Add-in (≤1.5K, Personal) + one Deep Opt-in (per Industry/Domain, permissioned, signed) + one infra (AWS) + one tool (GitHub) before MAP widens to GCP/Cloudflare/on-prem — otherwise token ceiling + trust asymmetry are unproven.
- **Measurement floors**: no harness×task_type pair claims “capability-optimal” below 5 merged samples; no Deep/hosted entitlement claimed without Lite provenance; wallets/caps not claimed before one rehearsal with fake package/GitHub endpoints.
- **Day-1 intake** meets the two formal `dec-049b4dbf` conditions (salted install hash, write-time redaction) and adopts its recommendations (off-switch, mandatory preview with no `--yes`, whole-body secret scan, public-permanence warning, fingerprint normalization, no-create guard, frozen bundle contract) before any public preview announcement.
- **Trustworthy self-build metrics:** `state.db` consolidation (`#1831`/`#1926`) **and** native-session cost capture (LIVE-35: historical native rows are `estimated_manual`) must land before “cost per merged PR” or “synlynk builds itself” is claimed — not only before Tri-Graph persistence (§11).
- **Upgrade promise:** a written, tested, reversible (backed-up) `state.db`/config migration path exists before weekly preview releases begin.
- **Autonomy safety envelope:** hard spend caps, a kill switch, no autonomous merge unless the user opts in, and a working single-harness review path (`#5355`) — all demonstrable in one reproducible “small org ships a verified PR under policy” run.
- **Offline-by-default pulls:** every hosted pull in §14.3 is disabled until the user opts in to connected mode or runs an explicit `sync`. Carve-outs: traffic the GitHub-based journey and package installs inherently need, and **signed-pack revocation checks** (a revoked pack must not stay trusted offline-forever; define the check's cadence and what it discloses). The Core+Personal preview must be fully operable with no hosted-synlynk.com egress.
- **Unresolved product gaps (no spec exists):** threat model, pricing, pack/skill licensing, and residency/data-boundary (see §2.1). §12.4 and §13 are **not scheduled in §8** and stay design direction until these close; bio-instance scoring of people carries HR/privacy/legal exposure that nothing here addresses.

### 9.1 Dev-preview prioritization (from `dec-917fa515` / `dec-e94e2b4c`; amendment reviewed by `dec-ebfb719d`)

*The gates added to §9 above (metrics trust, upgrade promise, safety envelope, offline pulls) are **proposals** backed by panel consensus, not conclusions established by prior specs.*

- **P0 — gates any public preview:** Release Tracks Phase 0 (fail-closed publication boundary) → state consolidation + LIVE-35 cost capture (gates *metric claims*; confirm whether it also gates publication) → Track S (v0.41.0) → `dec-049b4dbf` intake with telemetry default-off → written upgrade promise → autonomy safety envelope incl. the one reproducible org demo → offline-by-default pulls → **5×2 FTUE matrix green as the publication acceptance criterion**.
- **P1 — the preview's implementation work:** Lite Add-ins and FTUE build-out; weekly **tagged pre-release** cadence on the preview channel with a named triage owner; self-build metrics with the sample floor of 5. **Task-boundary context management** — roadmap slot [W1] in §8 ("Working with synlynk", after core, not a launch gate; [spec](../superpowers/specs/2026-12-07-task-boundary-context-management-design.md), gh:#5118, `goal-e79062e8`). Panel order: S0 scoped audit → S1 measure + minimal checkpoint → S3 pack content → S2 nudges → thin S4.
- **P2:** website, identity/billing (Plan/License Tier), connected Vizor, Deep pack registry, hosted services, reconciling hosted architecture with platform-vision.
- **FTUE placement (resolved by amendment review):** the 5×2 matrix is an explicit release gate in §8, so it is a **P0 acceptance criterion**; building the FTUE and Lite Add-ins is P1 work. The earlier "P1 content" reading did not reconcile with §8.

---

## 10. What to brainstorm / design / plan next — concrete asks

1. **Brainstorm: MAP intent-only creation UX** (user gives intent on synlynk.com → scoped product workspace + budget consent + auto-dispatch authorization, including Lite vs Deep pack choice per Industry/Domain). Output: charter + UX flow. Owner: architect + PM. Blocks v0.45.0-B.
2. **Spec: Release Tracks Phase 0 inventory plan** — turn design §§ Phase 0/1 into a 6-task plan (inventory → boundary → coordinator → verification → Release Studio ticket lifecycle). Owner: architect. Blocks any hosted publish.
3. **Spec: Instruction Adherence Verification (#5353, Spec B)** — how `using-synlynk` injection is proven (not just `CLAUDE.md` exists). Owner: architect. Blocks claiming “instruction adherence” pillar.
3a. **Resume: Structured Receipt Evidence (#4327; PRs #5725 and #5750)** — design and plan were approved in the session; update the stale spec status during pickup. Sequence after Stage 0 and alongside #5353. First resolve PR #5750's container-path review finding using its current head, then independent QA and policy checks; follow with the observe-only ledger and historical #5723 evidence reconciliation. Keep #5236 enforcement separate. Owner: architect/QA. Schedule through normal roadmap prioritization, without blocking ongoing planning or execution on a release.
4. **Plan slice: Native Skill substrate** — execute v0.41.0 / Track S (manifests + `using-synlynk` + `instruction_sync.py` + SessionStart) before Core FTUE. Owner: TPM + codex.
5. **Spec: Domain pack Lite vs Deep** — tiered validation in `domain_pack_schema.py` (`Lite` subset vs `Deep` extension), `domain_packs_lite` vs `domain_packs_deep` entitlements, and Deep’s Tri-Graph + verification-oracle binding that runs as a permissioned tool (not a slice). Blocks Expertise proof for both Core Add-ins and Hosted Opt-ins.
6. **Spec: Domain pack loader → dispatch binding (Lite add-in slice)** — how `load_domain_pack` precedence + `domaingraph` selection becomes a ≤1.5K prompt prior in `dispatch_pipeline.py`. Owner: architect. Thin slice; deep verification follows after wallet isolation proven.
6a. **Validate: harness permission parity (#5728 under #5054)** — complete the investigation before finalizing per-harness guidance in the native-skill spec/plan (PR #5729 records the dependency). Gates Track S v0.41.0 guidance, not its manifests. Owner: architect.
7. **Plan: Task-boundary context management ([W1])** — turn [the 2026-12-07 spec](../superpowers/specs/2026-12-07-task-boundary-context-management-design.md) into a plan in the panel order (S0 scoped audit → S1 `context budget` + minimal checkpoint → S3 pack readers → S2 nudges → thin S4 hooks). Owner: TPM + codex. P1, sequenced after Track A core; consolidates gh:#2603, #2574, #2822 under gh:#5118.
8. **Defer explicitly:** Team/Enterprise SSO/RBAC/residency, community marketplace, multi-repo mesh — file as `Later` bucket, no spec work until MAP wallets have one measured cycle.

---

## 11. Risks & open decisions (still unresolved)

- **Cut rule for FTUE vs substrate:** if native-skill substrate or support MVP isn’t ready, [A1] still ships as technical release but **public launch announcement waits for [A2]** — patch-versioning policy forbids feature-bearing `v0.40.1`.
- **Website vs accounts order:** website has no identity dep, so it can parallelize with Core hardening — but public launch should not promise accounts before `entitlements` replace the edition string.
- **Soak/waiver authority** for stable channel (48-hour proposal is historical, not enforced) and **preview auto-publish policy** — must be explicitly approved before preview channel enabled.
- **TRI-Graph persistence** on top of `state.db` consolidation risk (`#1926` spread + shard sprawl `#1831`) — persistence for `domaingraph.json`/`graphify-out/graph.json` should not land before storage consolidation is reconciled.

---

## 12. Foundational tenets — the future bio-agent experience

*Added 2026-12-05 per owner direction: north-star addendum for the front-end consolidation brainstorm. This section defines Synlynk from first principles, not from SOTA comparison (SOTA evolved by copying biological agent behaviours/preferences — chat → thread → tool → review). It anchors the OS and the autonomous-product-org vision: the org recruits synthetic & biological agents and subscribes to harnesses/infra as resources; no resource outranks the product's constitution and intent.*

### 12.1 Uniqueness as an OS — intrinsic attributes (not comparative)

Synlynk is not a harness, IDE, or orchestrator. A harness runs a model; an IDE edits files; an orchestrator runs tasks. An **OS** owns four things across reboots and provider churn: **identity, state, policy, and time.**

| Attribute | What it means | Capability |
|---|---|---|
| **Product as durable organism** | A product is a **workspace** that survives sessions, worktrees, and model replacements — with its own `.synlynk/state.db`, `workspace.json`, `docgraph.json`, `viz-cache`. | Clone a product and its `goals→stories→jobs→provenance` comes with it. Laptop dies → `state.db` DR restores the organism. No harness holds product memory. |
| **Intent as executable primitive** | Intent is not a prompt. It is a typed `goal {outcome, criterion, deadline, kind}` with lifecycle (`open→active→done/shipped`) and a `goal_id` every downstream artifact must reference. | `intent capture → associate → synthesize → approve` yields a machine-routable goal. A dispatch without `goal_id` is a policy violation. |
| **Organization as constitution** | Roles are not system prompts. They are **charters** with mandate, authorities, escalation triggers, and `durability` bound to a constitution (laws 0–3 + GOVERNS invariants) injected via `SessionStart`. | Workspace agents are **accountable**, not helpful. Authority is bounded, auditable, revocable (`policy check-merge`, `editions.py`). |
| **Planning as studio** | Roadmap is not a queue. It is **Roadmap Studio** — arcs/phases/goals/stories/deps/decisions as a navigable, verifiable graph with drift gates. | `goal→arc→phase→story→job→candidate→release` with `release_split_approvals` and `candidate→human approval (commit/tree/digest)` as first-class. |
| **Intelligence as measurable allocation** | Harness/model is not “which LLM”. It is **capability evidence** (`capability_ratings`, `cost_entries`, `quota_capture`, sample floors) + availability + policy, scored per `harness×task_type`. | `routing.py SAMPLE_SIZE_FLOOR=5` — eligible harness with evidence wins, else round-robin. Cost is provenance, not estimate. |
| **Expertise as composable packs** | Knowledge is not `CLAUDE.md` bloat. It is **Lite vs Deep packs** composed `Core<industry_core<domain(Lite)<domain(Deep)<infra<tool<project` with entitlements `domain_packs_lite`/`domain_packs_deep`. | Lite = inert ≤1.5K slice (Personal). Deep = verified `TaskDefinition` + `StackDefinition.tools` + Tri-Graph as a permissioned tool (`run:shell`-style), signed for MAPs. |
| **Accountability as ledger** | Evidence is not logs. It is **lifecycle records + verification + review provenance + signed release receipts** (`ledger`, `provenance attestation`, `release tracks` candidate `commit/tree/manifest digest + QA receipt + human auth`). | A merged PR without provenance is not “done”. Rollback is a ledger transition, not a tag delete. |
| **Local control as default** | Workspace is local-first; hosted is opt-in. `vizor_daemon` on `:33333`, `state.db` on-disk, `GH_CONFIG_DIR` isolated per role, secrets are vault refs. | Audit every row, kill the daemon, air-gap a workspace, still dispatch. Hosted (Relay→Hetzner→Fly) projects the same local Vizor, not a migration. |

### 12.2 Future of Autonomous Product Management & MAPs — bio-agent experience

Bio agents are not prompt-typers. They are in 4 durable roles, each experiencing the same OS differently (same 6 layers, different renderer):

| Bio role | Job | Future experience | Primary surface & cadence |
|---|---|---|---|
| **Originator** (founder/PM) | Declares outcome — “fintech ledger that clears T+1 with SOC 2” — and approves the shaped product. | **Intent studio, not issue creation.** Types 1 paragraph in Roadmap Studio (local or `app.synlynk.com`), watches Synlynk synthesize 3–5 goals + arcs + chartered fleet, drags a dependency or rejects a goal. No ticket writing. | **Synlynk.com intent capture → Roadmap Studio** (visual, drag). Same view in local Vizor. **Episodic** — few goal approvals/week; OS runs continuously between. |
| **Steward** (tech lead) | Guards policy, quality, budget, residency. | **Ambient governance.** `companion.py` `[Signal][Context][Nudge][Deep Links]` surfaces a `[Nudge]` only when a GOVERNS invariant or wallet cap would be violated, with one-tap `Deep Link` to Approve/Hold on the Release ticket. No polling. | **TUI bell + Vizor toast + Slack DM** → deep-link → Workspace API. **Interrupt-driven.** `notify` in GOVERNS means the OS pages you. |
| **Maker** (builder) | Shapes a story's spec/plan. | **Studio handoff, not chat handoff.** Opens `Agent Studio` in Vizor, sees mandate + authorities + `skills/synlynk` that will be injected, edits charter or Lite/Deep choice, hits Dispatch — OS streams `uxcore` live. Maker never picks a model. | **VSCode webview = hosted Vizor** (same `/api/v1/*`) + **TUI** `a`/`k`. **Bursty** — a story at a time, async. |
| **Witness** (auditor/operator/customer) | Trusts what shipped. | **Provenance as product.** Opens a **Release receipt** — candidate `commit/tree + artifact digest + QA receipt + human auth + cost provenance` + Deep oracle output. | **Synlynk.com release page + Vizor Efficiency + state.db export**. **On-release**, immutable. |

MAP DIY→Outcome is Steward tightening the loop: DIY = Originator approves each goal charter; Outcome = Originator approves **outcome contract + budget ceiling once**, Steward holds waiver authority for `verification_command` failures and residency choices.

### 12.3 Foundational tenets for the future product OS

*Durability doctrine — governs the uber-goal: build the autonomous product org that recruits synthetic & biological agents and subscribes to harnesses/infra as subscribable resources; every resource is usable and has a place; nothing outranks the product's constitution and intent.*

**T1 — Intent is the system of record, not conversation.** A goal exists before a ticket. Tickets/PRs/jobs are *contributions* to a goal (`goal_contributions`), not the goal. Roadmap Studio is the source of intent, GitHub/Jira mirrors.

**T2 — Workspace is the organism; harnesses are organs.** Product survives a session, provider sunset, or laptop loss. Harnesses are replaceable backends with measured `capability×cost` — product memory never lives in a harness.

**T3 — Governance is ambient, not gated.** Policy (`editions.py`, `policy.json`) is enforced in-path (`preflight`, `check-merge`, `release candidate`), not taught. `synlynk doctor` distinguishes enforced vs advisory and never false-greens. A block explains the next human action.

**T4 — Studios over queues.** Planning (Roadmap), org (Agent), release (Release) are studios — whiteboards to see/drag/approve — not queues to triage. `intent→visible plan→chartered role→explained dispatch→evidence→release→operation` is one traceable thread.

**T5 — Lite Add-in, Deep Opt-in — per vertical, per pack.** Knowledge (Lite, ≤1.5K, Personal) bundled; verified expertise (Deep, oracle+tools+Tri-Graph, `domain_packs_deep`) opt-in, signed, metered, per Industry/Domain. No vertical is first-class because it ships a prompt; it is first-class because its Deep verification is trusted.

**T6 — The same Vizor, two origins.** Local `http://localhost:33333/w/<slug>` and hosted `https://app.synlynk.com/w/<slug>` are **the same app + same `/api/v1/*`**. Hosted does not reimplement local; it projects it. CLI, TUI, VSCode, Slack are renderers of the same `uxcore` over that API.

**T7 — One writer, many readers.** `state.db`/`wal_ledger` is the only writer; TUI, Vizor, synlynk.com, Jira are readers (or API writers). No second truth, no “which merge wins”.

**T8 — Provenance is the interface.** Every effect carries `(who, with-what-harness/model, at-what-cost, under-which-goal, verified-by-whom)`. Cost, review cycles, verification state are first-class UI, not `--json` flags.

**T9 — Async by default, sync by consent.** Default cadence is **pulse** (daemon heartbeat 15s, `poll_once`, SSE, `ensure` backoff), not poll. Humans are interrupted only on `need_approval`, `need_decision`, or `cap/budget breach` — via Companion `[Signal]→Deep Link`. Everything else is inspectable, not interruptive.

**T10 — Teams scales the organism, Enterprise hardens it.** Teams = same organism, more seats + shared runners + collaborative Studios. Enterprise = same organism, hardened boundaries (SSO, `sso`/`rbac`/`audit_retention`/`data_residency`, approved infra lists, on-prem). Neither forks the OS.

**T11 — Every resource is subscribable; constitution is supreme.** Synthetic agents, bio agents, harnesses (Claude/Codex/Agy/Grok), infra (Hetzner/Fly/AWS), tools (Jira/Slack), data, and capital are all **first-class subscribable resources** with a typed contract (`provides`/`requires`, cost, residency, permissions). The product's **constitution + intent** outranks every resource — no harness capability, infra convenience, or agent preference can violate a constitutional invariant or a human-approved goal.

**IA & cadence summary (for front-end spec):** IA `Intent → Goals (Roadmap Studio) → Agents/Charters (Agent Studio) → Pack Tray (Lite vs Deep) → Dispatch → Review → Release (Release Studio) → Operate (Vizor Gantt + Efficiency)` — same IA in TUI (keys `1–6`), Vizor (tabs), VSCode (sidebar). Cadence `Pulse (15s daemon) → Nudge (on invariant/budget) → Inspect (when curious) → Approve (on release, human-bound commit/tree/digest) → Operate (snapshot/rollback)` — OS busy continuously; bio agent busy rarely, intentionally.

### 12.4 Biological agent capability marketplace — synlynk.com instance catalog for bio resources

*Added 2026-12-05 per owner direction: bio resources are first-class subscribable resources on synlynk.com, like an AWS/GCP instance list — not a static team roster. Each bio instance has a typed capability profile measurable via onboarding/calibration tests and continuously scored from contributed work.*

**Why a marketplace, not a roster:** The uber-goal requires the product org to **recruit** bio agents the same way it subscribes to a harness or an infra node — with a contract, cost, residency, and measurable `capability × cost`. A roster says “Alice is on the team”; a marketplace says “`bio-deep-product-8xlarge` provides `domain_depth: fintech=0.9, context_width: 7` at `$X/hr` with `residency: EU` and `verified: true`”. MAP Outcome-based needs this to price and staff a managed product without hand-matching people.

**Marketplace shape (synlynk.com):** `synlynk.com/marketplace/bio` lists **Bio Instance Types** (e.g., `bio-lite-general-2x`, `bio-deep-fintech-8x`, `bio-steward-soc2-4x`) — each is a *role + capability profile*, not a named person. A product subscribes to an instance type; the platform binds a verified human (or a bio-agent pool) that satisfies the profile, same as `infra-aws` satisfies `requires: gpu`. Instance types are versioned and priced; Deep packs require Deep bio instances.

**Capability dimensions (measurable, scored):**

*Owner-suggested core (4) + 8 complementary — all scored 0.0–1.0 via calibration + live work, not self-assessed.*

| Dimension | What it measures | How it is calibrated (onboarding) | How it is scored live |
|---|---|---|---|
| **Context width** *(owner)* | How many concurrent contexts/domains the bio can hold without loss (e.g., 3 parallel product threads). | Multi-context synthesis exercise: synthesize 3 conflicting product briefs into one roadmap in 30 min; scored on coherence vs drop. | `context_width_live = f(active goals + stories handled concurrently, without rework)` from `state.db` (stories touched in parallel without `blocked` churn). |
| **Context depth** *(owner)* | Depth of hold inside one context (can reconstruct the full intent chain 3 decisions deep). | Deep-recall test: given a prior `goal→decision→story` chain, reproduce rationale + rejected alternatives; scored on intent fidelity. | `context_depth_live = trace reconstruction accuracy` on jobs they approve — does their review catch drift from the approved goal? |
| **Domain depth** *(owner)* | Expertise depth in a vertical (e.g., fintech ledger vs generic CRUD). | Domain pack calibration: Lite vs Deep verification tasks per Industry/Domain (e.g., fintech double-entry oracle, media `ffmpeg -check_cmaf`). Pass rate → depth. | `domain_depth_live = Deep verification pass rate` on their stories + `protons` from domain packs they author. |
| **Domain graph distance** *(owner)* | Ability to work across adjacent domains (fintech → payments is 1 hop, fintech → broadcast is 3). | Cross-domain transfer test: solve a story that composes two domains via their **interface** (e.g., OTIO between `video_editing_nle` ↔ `broadcast_ott_video`). Scored on interface-only correctness. | `domain_graph_live = success rate on stories spanning >1 domain pack` vs single-domain baseline (Tri-Graph distance as ground truth). |
| **Deliberation depth** | Rigor vs speed — tendency to ask one more “why” vs ship. | Gated decision exercise: time-boxed spec review with planted ambiguity; scored on `questions_asked × decision_quality / time`. | `deliberation_live = rework rate` (low deliberation → high rework; high → high `pr_review_cycles` but low `bug reopen`). |
| **Synthesis breadth** | Combines distant signals into one outcome (the Originator skill). | Synthesis exercise: merge 4 stakeholder intents into 1 outcome + criterion; scored on criterion testability. | `synthesis_live = goal approval rate` (goals they author that survive Decide panel vs dropped). |
| **Communication bandwidth** | Precision × empathy in reviews, charters, nudges. | Charter-writing + review-writing calibration: write a charter and a `pr review` comment; scored by 2 reviewers blind. | `comm_live = review acceptance rate` + `nudge_adopt_rate` from Companion telemetry. |
| **Decision latency** | Time to approve/hold a Release ticket or governance gate. | Timed approval simulation: 3 release tickets with varying `soak`/`severity`; scored on `correctness / latency`. | `latency_live = median `need_approval → decision` hours` from `release candidate` ledger. |
| **Governance sensitivity** | Detects constitution/invariant tension before it ships. | Invariant-violation spotting test: 5 diffs, 2 plant a `law-0` (secrets) or `law-1` (identity) violation; scored on catch rate. | `governance_live = `drift gate` catches` on their watched workspaces. |
| **Tool fluency** | Effective use of the full surface (CLI, TUI, Vizor Studio, GitHub, packs). | Tool-belt exercise: complete `init → intent → goal → Studio → dispatch` using each surface once; scored on path completion without CLI escape. | `fluency_live = surface coverage` (did they approve via TUI `a`, Vizor drag, *and* CLI `pr check` at least once). |
| **Reliability / consistency** | Variance of above scores over time. | N/A (baseline from calibration suite). | `reliability = 1 - stddev(scores_last_20_stories)` — low variance is a first-class dimension, not a footnote. |
| **Learning rate** | Improvement slope after feedback. | Retake one failed calibration task after feedback; `delta = score_retake - score_first`. | `learning_rate = slope` of any dimension over last 10 stories (positive = invests). |

**Scoring & lifecycle:** Each dimension is **0.0–1.0**, measured twice:

1. **Onboarding / calibration** — a short, pack-aware test battery (30–60 min total, per Industry/Domain + role) run on `synlynk.com` via `synlynk bio calibrate --pack fintech --role steward` — produces a **Bio Capability Profile** (like `capability_ratings` for harnesses, but for bio). This is the “instance spec” that the marketplace shows.
2. **Ongoing live scoring** — every dispatched job they touch (author, review, approve, steward) emits `contributed effort` → updates the same dimensions in `state.db` + `cost_entries` (bio cost is time × rate, not tokens). Reconciliation matches the harness pattern: `capability_ratings` for synthetic, `bio_capability_ratings` for bio — same `SAMPLE_SIZE_FLOOR=5` floor before “capability-optimal” is claimed. Degraded scores surface as a **Companion Nudge**, not a dashboard.

**Instance catalog examples:**

*   `bio-lite-general-2x` — `context_width 0.6, depth 0.5, domain_depth 0.4, graph 0.5` — batched triage, light governance — `$` Personal.
*   `bio-deep-fintech-8x` — `domain_depth fintech 0.92, context_depth 0.85, governance 0.9, deliberation 0.8` — MAP fintech Outcome-based, SOC 2 hold authority — `$$` — requires `domain_packs_deep: fintech`.
*   `bio-steward-soc2-4x` — `governance 0.95, latency 0.8 (fast but correct), reliability 0.9` — Enterprise `audit_retention` gate approver.

**Implications for the roadmap:** Bio marketplace is a **Platform + Enterprise** capability (needs `accounts/orgs`, `bio_capability_ratings` table, metered billing per bio-instance-hour, and `synlynk.com` catalog UI) — so it slots **with P2-W2/W3 Identity + Billing** and **Wallets (MAP) / RBAC (Teams)**. Lite bio profiles can be *Add-ins* (self-assessed, local), but **marketplace-verified Deep bio instances are Opt-ins per Industry/Domain** (like Deep packs) — same `signed registry, version-pinned, billed` discipline. Nothing outranks constitution — a bio Deep fintech instance cannot approve a goal that violates `law-0` even if its `domain_depth` is 0.95.

---

## 13. Resource ontology — every type of resource is subscribable; constitution is supreme

*Added 2026-12-05: closes the remaining gap under the uber-goal — the autonomous product org recruits synthetic & biological agents and subscribes to harnesses, infra, tools, data, and capital as typed resources. This section makes that first-class and makes T11 testable: no resource request can violate the product's constitution or its approved intent.*

**One `Resource` contract for every subscribable type.** A product does not “configure a harness” or “add a team member”. It **subscribes** to a `Resource` with one schema: `{ id, kind, provides, requires, residency, permissions, cost_model, lifecycle, provenance }`. All kinds share metering, residency, and policy checks in-path.

| `kind` | Examples (`provides` / `requires`) | Marketplace on synlynk.com | Lifecycle (`subscribe → provision → meter → scale → decommission`) |
|---|---|---|---|
| **Synthetic agent** | `arch: charter-bound Claude`, `provides: {role: architect, durability: durable}`, `requires: {harness: claude, pack: fintech-lite}` | `synthetic-arch-fin-4x` (charter + `capability_ratings` profile), `synthetic-build-2x` | Charter bind → `capability_backfill` → dispatched → `pr_review_cycles` scored → reputation accrues → charter retired. Same `SAMPLE_SIZE_FLOOR=5`. |
| **Biological agent** | `bio-deep-fintech-8x` (see §12.4), `provides: {context_depth:0.85, governance:0.9}`, `requires: {pack: fintech-deep}` | `synlynk.com/marketplace/bio` instance types — see §12.4 dimensions (12 dims 0.0–1.0, `bio_capability_ratings`). | `synlynk bio calibrate` → profile → product subscribes to instance type → platform binds verified human → live scored per story → `bio_capability_ratings`. |
| **Harness / model** | `harness: codex:pro`, `provides: {model: gpt-5, ctx: 200k}`, `requires: {cap: capability_aware}` | `harness-codex-pro`, `harness-claude-sonnet` — like an EC2 instance family | Subscribed per product (or per story via `routing.py`), `quota_capture` metered, fallback `openrouter` if unavailable. |
| **Infra / compute** | `infra: hetzner-cx33`, `provides: {cpu:4, ram:16, disk:80, residency: eu}`, `requires: {cap: gpu?}` | `infra-hetzner`, `infra-fly`, `infra-aws:g5` — each with `provision/deploy/secrets/observe` neutral contract. | `synlynk swarm lease` → ephemeral VM/container → `wal_ledger` heartbeat → torn down. |
| **Tool / SaaS adapter** | `tool: jira`, `provides: {api: issue.write}`, `requires: {infra: hosted_relay}` | `tool-jira`, `tool-slack`, `tool-mixpanel` (MCP/skill, vault ref, no embedded secret). | Credential vault → permissioned `run:shell`-style grant → audited path → safe disable if unavailable. |
| **Data / artifact** | `data: graphify-out`, `provides: {graph: domaingraph.json, lineage: commit→artifact}`, `requires: {residency: eu}` | `data:state-db-snapshot`, `data:docgraph` — with `lineage: source→commit→artifact digest`. | Snapshot → version-pinned → residency-checked → consumed as `requires: data` by a Deep pack oracle. |
| **Capital / budget** | `budget: wallet-7`, `provides: {usd: 200, cap: 50/day}`, `requires: {org: acme}` | `wallet` per `product × resource_type` (MAP, Teams, Enterprise). | `FinOps wallets` + `cost_entries` + `circuit_breaker` — spend of every other `kind` debits here; breach → `need_approval` Nudge, not silent overrun. |

**Constitution supremacy is a gate, not guidance.** Every `subscribe` and every `provision` is checked in-path against `laws 0–3 + GOVERNS invariants` and the `product intent` (`goals` with human approval `commit/tree/digest`). A request that would violate `law-0` (secrets) or dispatch without a `goal_id` is rejected with `need_approval` and an explicit human action, even if the resource is “cheaper” or “more capable”. This is the same preflight that blocks `dispatch` today, lifted to every `kind` — T11 is not a value statement, it is a `policy check` with a test.

**Why this closes the uber-goal gap:** With one `Resource` contract, the product org is not “a team with tools”. It is an org that **recruits** (synthetic + bio via charters + bio marketplace) and **subscribes** (harnesses, infra, tools, data, capital) as the same operation — each with cost, residency, and provenance — and no operation can outrank the constitution + intent it serves. Teams scales the org (more `Resource` subscriptions, shared wallet, collaborative Studios); Enterprise hardens it (SSO, `audit_retention`, approved infra lists, on-prem) — neither forks the OS.

---

## 14. Hosted services, exported packs, and disconnected operation — synlynk.com as a subscribable resource plane

*Added 2026-12-05 per owner direction: inventory every hosted endpoint synlynk.com will operate, every pack it distributes, every core service that pulls those endpoints, and how the product stays operable offline — so §14 can be folded into the roadmap and the front-end consolidation spec.*

> **Status caveat (added 2026-12-05):** Cloudflare-specific items below (R2, Durable Objects, Tunnel+Access) are **options from the exploratory [cloudflare-fit](./2026-12-02-cloudflare-fit.md)**, which explicitly does *not* amend the approved platform stack. The platform vision (2026-10-23) locks Phase 0 hosting and the account datastore to AWS (S3, CloudFront, Lambda, Aurora Serverless v2, Fargate, EFS). Read “R2 vs S3” and any D1/datastore reference as contingent on a future spec that amends that choice. Tunnel+Access and Durable-Object relay/fan-out are edge uses cloudflare-fit §5 permits *without* amending the AWS plan, and the hosted-runner nodes (Hetzner/Fly) are consistent with both documents. §14 is design direction, not scheduled work (§8 does not slot it before Track B).

### 14.1 Hosted services synlynk.com will operate

All are **governance profiles over one engine**, not forks (per multi-layer pack `dec-c78d95ab` + T11). Each has a metered, version-pinned, residency-aware contract. Track where each gates in the roadmap (§8): Identity/Billing gates everything.

| Hosted service | What it serves | Roadmap gate | API shape today (code) |
|---|---|---|---|
| **Identity & Entitlements** — accounts, orgs, `discovery`, `edition` replacement | Who the product org is, which `hosted` keys and `domain_packs_lite/_deep` entitlements are active. | P2-W2 (blocks Teams/MAP) — `editions.py` becomes entitlement-checked. | `.synlynk/config.json` `edition`/`hosted` → future `GET /api/entitlements` (synlynk.com). Stubbed via `editions_inventory.json`. |
| **Billing & Wallets / FinOps** — Stripe plans, metered `cost_entries`, per-`product×resource_type` wallet + `circuit_breaker` | Capital as a subscribable resource (§13). Every other `kind` debits here. | P2-W3 — blocks MAP metering. | `synlynk/costs.py` + `finops_dual_ledger` + `cost_entries` local; hosted `POST /api/wallets/charge` + `GET /api/wallets/:id`. |
| **Model Catalog — harness_models** — live `harness, model_id, provider, rate_card, context_window, discovered_at` | Live-validated `model_id` per harness (Codex, Agy, Grok, Claude, Muse, local). | Continuous (pre-dispatch) — fail-fast `synlynk dispatch --model` check. | `synlynk/models.py` `run_model_catalog_discovery()` + `harness_models` table `(harness_name, model_id, provider)` PK + `is_model_catalog_stale()` 24h → `maybe_trigger_staleness_checks()` daemon tick. Hosted `GET /api/catalog/models` (curated fallback). |
| **Pricing / Rate Catalog** — `pricing.py` `input/output/cache_read` per Mtok | USD pricing for `price_usd()` / cost attribution per job. | Continuous — jobs `cost_entries` → provenance. | `synlynk/pricing.py` `_rates()` local `rates.json`; hosted `GET /api/pricing` (versioned rate card). |
| **Capability & Cost Index** — `capability_ratings`/`cost_entries` aggregation → `capability_pack` | Measurable `harness×task_type → pr_review_cycles + total_cost_usd` with `SAMPLE_SIZE_FLOOR=5`. | P4 Intelligence — “capability-optimal” claim. | `synlynk/capability*.py`, `capability_pack.py: export_capability_pack()` + `pack-latest.json` (used by `website/index-oracle/app.js` quota strip). Hosted `GET /api/capability/index` (published pack, SHA-256). |
| **Token Quota Index by model & harness** — `harness_quotas` + `quota_snapshots` | `limit_tokens/used_tokens` per `harness, model, quota_type (5h/daily/weekly/monthly), unit` + `staleness_seconds`. | Continuous — dispatch preflight (`quota_exhausted → queued`). | `synlynk/quota*.py`, `quota_capture/registry.json` (`claude -p "/usage"`, `codex` rate-limits, `grok` logs), `maybe_calibrate_quota()` / `poll_once`. Hosted `GET /api/quotas` federated, plus `GET /api/quotas/stream` for Vizor quota strip. |
| **Domain Pack Registry — Lite vs Deep** — `DomainPackV2` + `industry_core`/`domain` Lite (`≤1.5K`) & Deep (oracle+tools) validation | Expertise as Add-in (Lite, Personal) vs Opt-in (Deep, per Industry/Domain, billed, signed). | P2-Phase1 schema → Phase2 Lite Add-ins → Phase3 Deep Opt-ins (1× `infra-aws` + 1× `tool-github` first). | `synlynk/domain_pack_schema.py` + `domain_pack_loader.py` precedence `workspace→cache→builtin` + `synlynk domain install`. Hosted `GET /api/packs/{id}` (signed, version-pinned, `packs/*.json`), `POST /api/packs/validate`. |
| **Capability Pack Registry** — `capability_pack.py` + `quota_advisories` | Exportable `harness_models + capability_ratings + quotas` snapshot with metadata + SHA-256. | P4 Intelligence — empirical routing proof. | `synlynk capability export-pack` → `pack-latest.json` local. Hosted `GET /api/packs/capability/latest` (used by `index-oracle` demo). |
| **Bio Marketplace & Calibration Service** — `bio_capability_ratings` (12 dims 0.0–1.0) | Bio instance catalog §12.4 (`bio-lite-general-2x` … `bio-steward-soc2-4x`) + calibration battery. | Platform+Enterprise — slots with Identity/Billing + Wallets/RBAC. | `synlynk bio calibrate --pack fintech --role steward` (planned) → `bio_capability_ratings` table mirror of `capability_ratings`. Hosted `GET /api/bio/marketplace` + `POST /api/bio/calibrate`. |
| **Release Channel Registry** — `stable/preview` artifact hashes, `commit/tree/manifest digest + QA receipt + human auth` | Immutable candidates per release-tracks `commit df992a9d` (build-once, promote same files). | Phase 1 (post-Core) — `stable` requires human `commit/tree/digest` binding. | Local `release_candidate` ledger → hosted `GET /api/releases/channels/{stable,preview}` signed channel record (bootstrap trust, key rotation, offline verify). |
| **State Snapshot & DR** — `state.db` snapshot/restore | Laptop-loss recovery for the durable organism (T2). | P2-W4 Vizor+Backup — `goal-70317121`. | `synlynk/backup.py` local snapshot → hosted `POST /api/workspaces/:slug/snapshot` (R2 vs S3 choice per `cloudflare-fit`, Turnstile+Email for invite). |
| **Hosted Relay / NATS Hub** — JetStream, durable cursors, 1 MB preview rule | Relay broker for Teams/MAP without NAT traversal. | Hosted Infra Opt-in `Relay` (first, extends GitHub workflow). | `synlynk/relay_hub.py` `devices.json` + Tunnel+Access (per `cloudflare-fit`) + Durable Object fan-out for Vizor live. `is_durable_hub_entry` / `hosted_vizor_placeholder` are stubs today. |
| **Workspace Sync & Vizor Projection** — `vizor_daemon` heartbeat, `workspace_render_context` mutex, SSE `GET /api/daemon/stream` | Single `Vizor` that is the same app locally (`:33333`) and hosted (`app.synlynk.com/w/<slug>`). | P2-W4 — hosted Vizor fan-out. | `synlynk/vizor_daemon.py` `poll_once` 15s + `build_workspace_routing_handler()` — hosted via Durable Object per `cloudflare-fit §3.3`. |

### 14.2 Exported packs and their distribution strategy

All packs share **one manifest shape** (`DomainPackV2` validation + `capability` contract) — distribution differs by tier.

| Pack family | What is exported | Tier | Distribution | Signing & pinning |
|---|---|---|---|---|
| **Domain Lite** — `industry_core` always Lite + `domain` Lite per Industry/Domain (e.g., `media_core`, `broadcast_ott_video` Lite, `fintech_core` Lite) | Inert ≤1.5K slices (`competencies` heuristics only) | **Add-in** — Personal-bundled, curated. | Builtin `synlynk/domain_packs/*.json` + `packs/*.json` → `domain_pack_loader.py` resolves `workspace→~/.synlynk/cache/packs→builtin`. Cached at `~/.synlynk/cache/packs/{id}.json`, mirrored to `.synlynk/packs/{id}.json` on `synlynk domain install`. Disconnected: fully bundled; hosted only for updates. | SHA-256, `schema_version 2.0` validated, unsigned locally is fine; hosted updates are signed (`pack.metadata.hash`). |
| **Domain Deep** — per Industry/Domain (`broadcast_ott_video` Deep with CMAF oracle, `video_editing_nle` Deep with OTIO check) | Lite + `StackDefinition.tools` + `TaskDefinition.verification_command` + Tri-Graph heavier indexes | **Opt-in per Industry/Domain** — `domain_packs_deep`, billed, metered, requires `infra_provider` fulfilment. | **Curated signed registry only** (`GET /api/packs/{id}?tier=deep`). `synlynk domain install --tier deep` → `~/.synlynk/cache/packs` → local. Hosted registry is **required for MAPs** (production swarms reject unsigned/untested packs). Offline: cached copy must be present before going disconnected; no silent fallback to Lite. | Signed, version-pinned, `SHA-256` in release receipt; `entitlement: domain_packs_deep` + metered per tenant (see FinOps). |
| **Infra / Tool capability packs** — `infra-aws` (`S3/EC2 G5/MediaConvert`), `infra-gcp`, `tool-jira`, `tool-mixpanel` | Thin `provision/deploy/secrets/observe` adapter + MCP/skill pointer (vault ref, no embedded secret). | Capability Opt-in — permissioned (`run:shell`-style), audited path. | Same cache/validate path as Deep packs; `MCP permission gating` per `editions_inventory`. 1× AWS + 1× GitHub first, then expand after wallet isolation proven. | Signed capability tier, separate validator from knowledge packs (per `dec-c78d95ab` trust asymmetry). |
| **Capability & Cost pack** — `capability_pack` (`harness_models + capability_ratings + quota_advisories + metadata + hash`) | Empirical routing snapshot (used by `index-oracle/pack-latest.json` quota strip). | Exportable Add-in — `synlynk capability export-pack`. | Local `export_capability_pack(conn)` → `pack-latest.json` → hosted `GET /api/packs/capability/latest` (shared with `website/index-oracle`). Cache at `~/.synlynk/cache/packs/capability-*.json`. | SHA-256 integrity hash in `pack.metadata`, `source_version` pinned. |
| **Bio instance packs** — `bio-lite-general-2x` … `bio-steward-soc2-4x` (§12.4, 12 dims) | `bio_capability_ratings` profile (calibration battery + live scores). | Lite bio = Add-in (self-assessed, local); Deep bio = Opt-in per Industry/Domain (marketplace-verified, billed). | Same registry + cache as Deep packs: `GET /api/bio/marketplace` + `POST /api/bio/calibrate` → `~/.synlynk/cache/bio/{instance}.json`. | Signed Deep bio, `bio_capability_ratings` versioned like harness ratings. |

Distribution rules: `synlynk domain install <pack> [--tier lite|deep]` is the only writer to `~/.synlynk/cache/packs`; `domain_pack_loader.py` **never** network-fetches inside a dispatch — it resolves cache/builtin only. Packs are **workspace-mirrored** to `.synlynk/packs/{id}.json` on install for reproducibility.

### 14.3 Synlynk core services that pull hosted endpoints — with local fallbacks (disconnected operation)

Design: **every hosted read has a local fallback; no dispatch blocks on network.** Hosted is the **authoritative updater**, local is the **operable cache**. **After the user opts in to connected mode (or runs an explicit `sync`)**, hosted sync runs on **daemon tick (15s), CLI startup, and `sync --daily`**, never inside the dispatch hot path. **Before opt-in, no hosted pull fires at all** (see the privacy default below); only *local* probes and staleness checks run on tick and startup.

**Privacy default (added 2026-12-05):** the opt-in telemetry spec (2026-11-08 §1.2, itself still draft pending sign-off) says synlynk never phones home unless the user opts in. That text governs outbound *reporting*; these are inbound *pulls*, but they still reveal install presence and version. Proposed rule: **until the user opts in to connected mode (or runs an explicit `sync`), none of the pulls below fire on tick or startup**, and no request carries workspace, repo or user identifiers. Needs owner confirmation.

| Core service | Hosted endpoint it pulls | Local fallback when disconnected | Sync & cache |
|---|---|---|---|
| **`domain_pack_loader.py`** | `GET /api/packs/{id}` (Lite/Deep, signed) + `POST /api/packs/validate` | `~/.synlynk/cache/packs/{id}.json` → `synlynk/domain_packs/*.json` builtin + `packs/*.json` | `synlynk domain install` caches to `~/.synlynk/cache` + mirrors to `.synlynk/packs/`. `domain_pack_schema.validate_pack_dict()` works offline (pure JSON). Deep without cached signed copy **fails closed** (no silent Lite downgrade). |
| **`models.run_model_catalog_discovery()`** | `GET /api/catalog/models` (curated fallback when probe omits prices — `CONFIGURED_GATEWAY_PROVIDERS`) | Local live-CLI probing (`claude -p "/usage"`, `agy …`, `codex` rate-limits), curated static seed `models.json`, stale-mark for absent models. | Local probing and staleness checks (`maybe_trigger_staleness_checks()`, spawned in `spawn_staleness_check_thread()`) run on daemon tick + CLI startup regardless; the **hosted** catalog pull runs only after connected-mode opt-in or an explicit `sync`. `is_model_catalog_stale(threshold_hours=24)` gates refresh; `resolve_tier_model()` reads live `harness_models` catalog first, static seed only on fresh install. |
| **`capability_watch._run_model_catalog_refresh()`** | Same catalog above | Same local probing | Once per due window (`is_model_catalog_stale` boundary), `maybe_calibrate_quota` derives delta from local `quota_snapshots` + `cost_entries`. |
| **`quota_capture` / `quota.poll_once()`** | `GET /api/quotas` federated + `GET /api/quotas/stream` (Vizor quota strip) | `harness_quotas` + `quota_snapshots` + `quota_burn_rate_weights` local tables; `load_registry()` in `quota_capture.json` (`claude`/`agy`/`codex`/`grok` with `cli_usage_cmd` / `log_scrape jq_filter`). `window_status()` works offline. | `schedule_boundary_capture` + `on_exec_finished` / `on_job_terminal` / `capture_harness` hooks; federated rows include registry gaps + 7-day cost. Fallback is **fail-closed, not hard-block** — unknown quota does not block dispatch (degraded `quota_exhausted → queued` only when rows exist). |
| **`pricing._rates()` / `price_usd()`** | `GET /api/pricing` (versioned rate card) | Local `rates.json` (`input/output/cache_read/cache_write/tool-use` per Mtok, default fallback). `price_usd` returns `None` for unknown model instead of hallucinating. | Versioned catalog row persisted per `cost_audit` link — known model priced with catalog version, unknown stays unpriced (visible, not estimated). |
| **`capability_pack.export_capability_pack()`** | `GET /api/packs/capability/latest` (SHA-256) | Local aggregation from `harness_models + capability_ratings + quota_advisories` → `pack-latest.json` (website oracle reads this file directly). | Export is local; hosted publish is a signed mirror. `SAMPLE_SIZE_FLOOR=5` floor governs “capability-optimal” claim, not network. |
| **`bio calibrate` / `bio marketplace`** | `GET /api/bio/marketplace` + `POST /api/bio/calibrate` | Local calibration battery (`synlynk bio calibrate --pack fintech --role steward` runs Lite/Deep verification tasks offline) → `bio_capability_ratings` table (mirror of harness ratings). | Bio profiles cached at `~/.synlynk/cache/bio/{instance}.json`; live scored per story into `cost_entries` (bio cost = `time × rate`). No network required after first calibrate. |
| **`release channel registry`** | `GET /api/releases/channels/{stable,preview}` (signed channel record: `version → commit/tree/manifest digest + targets`) | Local `release_candidate` ledger (`commit/tree/manifest digest + QA receipt + human auth` tuple). | Channel sync verifies `signature + pin`; offline `release --local` works from local ledger; hosted is required only to publish/promote. Bootstrap trust via pinned channel pubkey + offline verify. |
| **`backup / state snapshot`** | `POST /api/workspaces/:slug/snapshot` (R2 vs S3 `cloudflare-fit` §3.6) | Local `synlynk/backup.py` snapshot to disk / R2 egress-free cache. | Periodic *local* `state.db` snapshot on daemon tick; the hosted upload happens only after connected-mode opt-in. Hosted is a durable copy, not the source. Hosted restore requires explicit `need_approval`. |
| **`vizor_daemon` / Workspace API** | `GET /api/daemon/stream` SSE + `build_workspace_routing_handler()` | Same binary runs locally on `:33333` with `workspace_render_context` mutex; hosted is the same app fanned via Durable Object (per `cloudflare-fit §3.3`), not a different codebase. | Local is the source; hosted is the projection. No network needed for local Vizor. |
| **`viz / roadmap_studio`** | Same Workspace API above | Local `.synlynk/viz-cache/` HTML + `docgraph.json` / `graphify-out/graph.json` | `vizor_daemon.poll_once(15s)` + `maybe_trigger_staleness_checks()` — local only; works fully offline and makes no hosted pull before opt-in. |

**Disconnected contract:** Workspaces must be **fully operable offline** after one `synlynk domain install` + one `bio calibrate` + one successful `viz` render. Hosted endpoints are **updated and locally cached only after connected-mode opt-in or an explicit `sync`** (then on daemon tick, CLI startup, `sync --daily`), never required inside a `dispatch` — dispatch reads only `state.db` + `~/.synlynk/cache`. Going disconnected degrades to **stale-but-signed** cached packs (Deep stays valid until expiry) and **local live probes** for models/quotas; it never silently upgrades to an unsigned newer pack.

### 14.4 Other similar propositions already in the tree (so no new pillar)

*   **Harness adapter registry** — `harness_adapters/registry` + `capability_registry` (native vs local) — same pack-resolution pattern, already covered by the Model Catalog row.
*   **Taxonomy & SFIA standards** — `taxonomy_standards.py` / `sfia.py` (SFIA 8/9 skill taxonomy) — inert, versioned, bundled; hosted would be a curated `GET /api/taxonomy` with same validate-or-fallback as packs (not yet hosted, but identical distribution).
*   **Gateway registry** — `registry.json` `gateways.openrouter` + `synlynk gateway probe` + `configure_openrouter` — `openrouter` is the zero-harness-change fallback; hosted would be `GET /api/gateways` with same cache.
*   **GC / prune** — `synlynk registry prune` — local, no hosted needed.

---

*Next step remains the front-end consolidation spec (§12 IA) — it should reference this §14 for the “which pack/index/price the control plane reads” and reuse the same cache-mirror discipline for every future hosted endpoint.*
