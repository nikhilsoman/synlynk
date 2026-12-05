<!-- generated - source of truth is state.db -->
---
decision_id: dec-917fa515
topic: "Autonomous Product OS roadmap — docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md (PR #5742, §1 Vision → §14 Hosted, incl. §12 tenets + §12.4 bio marketplace with 12 dimensions + §13 Resource {id,kind,provides,requires,residency,permissions,cost_model,lifecycle,provenance} ontology + §14 hosted services/packs/disconnected contract — full read required). Provide well-considered panel opinion with explicit prioritization advice and identify any missing gaps, covering: (1) Clear positioning and differentiation: is the OS-substrate vs subscribable-resources framing cohesive, and does it hold without comparative claims? (2) Prioritization for a dev preview that is fully functional Core+Personal first (Track S substrate + Add-ins Lite, offline-capable, 5x2 FTUE): what must ship in P0 vs what can follow? (3) Weekly capability cadence after the preview: tagged pre-releases vs named releases, changelog, and an upgrade/migration promise for state.db/config. (4) Day-1 feedback and error reporting: synlynk feedback, a sanitized doctor bundle, opt-in telemetry, crash capture, privacy defaults, and a triage owner. (5) Autonomous orgs as the primary proposition: lead with one reproducible demo (a small org ships a verified PR under policy) and define the safety envelope (caps, kill switch, no autonomous merges unless opted in, solo-harness path #5355). (6) Synlynk building itself per the final roadmap: usage -> Roadmap Studio gate -> human sign-off (constitutionally enforced, #5178-5181), with weekly PRs merged, review cycles and cost per merged PR as the proof, plus the success metrics, exit criteria and state consolidation (#1831/#1926) that must land first. For each question: reference the draft section by number, cite which past spec/decision/plan supports or contradicts it (e.g. release-tracks Phase 0 blocks publication; bug-report intake dec-049b4dbf salted-hash/preview/off-switch conditions; editions-boundary 2026-11-13 hosted not edition-gated; platform-vision 2026-10-23 Account/Plan; constitution-charter 2026-11-13; ftue plan 2026-11-15; dec-7a2b0e91 2a->2b), and surface threat-model, pricing, licensing and residency gaps. Synthesize to one explicit P0->P2 priority list with gates. Note: this is a 3-member panel (claude, codex, agy); grok unavailable (402 balance exhausted)."
date: 2026-12-05
panel: [claude, codex, agy]
status: approved
---

## Topic
Autonomous Product OS roadmap — docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md (PR #5742, §1 Vision → §14 Hosted, incl. §12 tenets + §12.4 bio marketplace with 12 dimensions + §13 Resource {id,kind,provides,requires,residency,permissions,cost_model,lifecycle,provenance} ontology + §14 hosted services/packs/disconnected contract — full read required). Provide well-considered panel opinion with explicit prioritization advice and identify any missing gaps, covering: (1) Clear positioning and differentiation: is the OS-substrate vs subscribable-resources framing cohesive, and does it hold without comparative claims? (2) Prioritization for a dev preview that is fully functional Core+Personal first (Track S substrate + Add-ins Lite, offline-capable, 5x2 FTUE): what must ship in P0 vs what can follow? (3) Weekly capability cadence after the preview: tagged pre-releases vs named releases, changelog, and an upgrade/migration promise for state.db/config. (4) Day-1 feedback and error reporting: synlynk feedback, a sanitized doctor bundle, opt-in telemetry, crash capture, privacy defaults, and a triage owner. (5) Autonomous orgs as the primary proposition: lead with one reproducible demo (a small org ships a verified PR under policy) and define the safety envelope (caps, kill switch, no autonomous merges unless opted in, solo-harness path #5355). (6) Synlynk building itself per the final roadmap: usage -> Roadmap Studio gate -> human sign-off (constitutionally enforced, #5178-5181), with weekly PRs merged, review cycles and cost per merged PR as the proof, plus the success metrics, exit criteria and state consolidation (#1831/#1926) that must land first. For each question: reference the draft section by number, cite which past spec/decision/plan supports or contradicts it (e.g. release-tracks Phase 0 blocks publication; bug-report intake dec-049b4dbf salted-hash/preview/off-switch conditions; editions-boundary 2026-11-13 hosted not edition-gated; platform-vision 2026-10-23 Account/Plan; constitution-charter 2026-11-13; ftue plan 2026-11-15; dec-7a2b0e91 2a->2b), and surface threat-model, pricing, licensing and residency gaps. Synthesize to one explicit P0->P2 priority list with gates. Note: this is a 3-member panel (claude, codex, agy); grok unavailable (402 balance exhausted).

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Panel opinion (claude). I read the full draft. The past-spec citations come from the panel brief and the draft's own references. I did not re-open those specs.**

**1. Positioning (§1, §12.1, §13).** The OS framing holds without comparisons: identity, state, policy and time (§12.1). T11 and the §13 `Resource` schema are the strongest part. The weakness is scope. §12.4 (12-dimension bio marketplace) and §14.1 (13 hosted services) are outside what a preview can prove. They dilute the pitch and contradict the draft's own §8 sequencing, since Track B and the Team/Enterprise tiers come after launch. Move them to an appendix labelled "direction, not roadmap."

**2. P0 for the dev preview (§5.1, §8 v0.39–0.40, §9).**
- Fix state consolidation (#1831/#1926) first. §11 already says Tri-Graph persistence must not land before it.
- Release-tracks Phase 0, the fail-closed publish boundary, blocks any publication.
- The Track S substrate comes next: manifests, `using-synlynk`, `instruction_sync`.
- Then the v0.40.0-A FTUE: 5×2 matrix, offline, Lite packs.
- The §14.3 offline contract must be enforced and tested, with a test that dispatch never touches the network.
- Defer everything in Track B, the bio marketplace, and the hosted endpoints.

**3. Weekly cadence.** The draft is silent on this. Use preview-channel tags weekly, which fits the release-tracks model of a QA receipt with no human required. Cut named releases when themed. Add a changelog, a `state.db` migration with a tested backup-then-migrate step, and a stated N-1 config compatibility promise. The doctor should block on a failed migration.

**4. Feedback and errors (not in the draft).** Build `synlynk feedback`, a sanitized doctor bundle, and crash capture. Per dec-049b4dbf, apply the salted-hash, preview-before-send and off-switch conditions. Telemetry is opt-in and off by default, and one named person triages. §14.4 and v0.41 defer support hardening until after the preview. That is too late. Day-1 feedback belongs in P0.

**5. Lead with the autonomous org demo (§5.2, §12.2).** The demo is a small org that ships one verified PR under policy. Define the safety envelope in the draft: spend caps via the circuit breaker (the #1937 cost-inflation precedent), a kill switch, and no autonomous merges unless the user opts in. The solo-harness review path (#5355) is an unresolved hole that the preview will hit immediately, so it must be closed first.

**6. Self-hosting (§10).** Usage feeds the Roadmap Studio gate, then human sign-off, enforced constitutionally (#5178–5181). Proof is the weekly merged PRs, plus review cycles and cost per merged PR, with the §9 sample floor of 5.

**Gaps.**
- There is no threat model: pack-signing key custody, a malicious Deep pack, and prompt injection through intents.
- Pricing and licensing are undefined: the Lite/Deep split, bio-instance pricing, and Apache-versus-BSL terms.
- Residency is undefined. The editions-boundary decision of 2026-11-13 says hosted is not edition-gated, but §14 gates it through entitlements, so the two conflict.
- Bio marketplace calibration raises labour-law and privacy questions.

**Priority list.**
- **P0:** consolidate state; Phase 0 publish boundary; substrate; feedback and telemetry; offline contract; FTUE 5×2; the demo with its safety envelope.
- **P1:** weekly cadence plus the migration promise; the intent semantic upgrade; the Release Studio ticket; the solo-harness path.
- **P2:** website; identity and billing; the Deep pack registry.
- **Later:** Hosted Relay and swarms, bio marketplace, Team and Enterprise.

**Position:** Ship a narrow, offline, demo-led preview gated on state consolidation and Phase 0. Add feedback and safety to P0. Quarantine §12.4 and §14 as direction until the threat-model, pricing and licensing gaps are filled.

### codex
[model=default; version=codex-cli 0.173.0]

**Codex panel position:** Approve the direction with a narrower, evidence-led preview. Sections 1, 12–14 form a cohesive proposition: the workspace owns durable state, policy and intent; resources supply capabilities under those constraints. Lead with what Synlynk demonstrably does, without comparative claims. The §13 ontology is a useful design target, not evidence that every resource is governed today.

- **P0 — functional Core + Personal preview (§§4–5, 8–9):** Ship Track S, usable Lite add-ins, offline local workflows, and the [5×2 greenfield/brownfield FTUE matrix](docs/superpowers/plans/2026-11-15-ftue-onboarding-vm-testbed-and-discovery.md). Lead with one reproducible small organization producing a verified PR under policy, including the solo-harness path #5355. Enforce budget/action caps, a kill switch and human approval for merges unless explicitly opted in. Prove offline operation with a local harness; hosted models still require connectivity. Consolidate state (#1831/#1926) and test backup, restore and migration first. Publication is blocked until [release-tracks Phase 0](docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md) closes every publisher path.

- **P0 — feedback and learning (§§8, 11):** Provide `synlynk feedback`, a sanitized doctor bundle and a named triage owner. Telemetry is opt-in; crash capture stays local by default. [Decision dec-049b4dbf](project-docs/decisions/2026-11-20-approve-bug-report-intake-design-docs-su.md) requires allowlisting, per-install salted hashes, write-time redaction, an off-switch, whole-body secret scanning and a mandatory public-submission preview.

- **P1 — weekly capability cadence (§8):** Publish gated, tagged pre-releases with a changelog; reserve named stable releases for candidate-specific QA and human approval. Promise tested `state.db` and config migrations, pre-upgrade backups, explicit failure and documented recovery. Prove Synlynk building itself: usage → Roadmap Studio gate → constitutional human sign-off (#5178–5181), measured by weekly merged PRs, review cycles and cost per merged PR. Set numeric success thresholds and exit criteria before claiming success; [constitution/charter](docs/superpowers/specs/2026-11-13-synlynk-constitution-charter-governance-design.md) and [dec-7a2b0e91](project-docs/decisions/2026-11-07-authoritative-roadmap-for-public-release-and-two-paradigms.md) anchor governance and the 2a→2b progression.

- **P2 — hosted and marketplace (§§6–7, 12.4, 14):** Gate on a threat model, tenant isolation, residency and data-flow guarantees, pricing and licensing. Reconcile [editions-boundary](docs/superpowers/specs/2026-11-13-synlynk-editions-boundary-and-opt-in-gating-design.md): hosted services are purchasable across editions; [platform vision](docs/superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md) uses Account/Plan. Defer the 12-dimensional human marketplace until consent, bias, appeals and labor/privacy risks are resolved.

My vote is **approve the vision, conditional on these gates**. The preview earns the autonomous-organization claim through one repeatable, safely governed outcome; hosted expansion follows measured proof.

### agy
[model=default; version=1.5.25]

**(1) Positioning (§1, §12–13):** The OS-substrate vs. subscribable-`Resource` framing is cohesive without comparative claims: the OS owns identity, state, policy, and time, while harnesses, infra, tools, data, capital, and synthetic/bio agents subscribe under `{id,kind,provides,requires,residency,permissions,cost_model,lifecycle,provenance}` subordinate to `laws 0–3` and `goal_id` (`constitution-charter` 2026-11-13). However, §12.4’s 12-dimension `bio_capability_ratings` marketplace stretches `platform-vision` (2026-10-23 Account/Org/Plan) and `editions-boundary` (2026-11-13: hosted is not edition-gated) prematurely.

**(2) Dev Preview P0 (§5.1–5.2, §8):** Ship P0 as **Track S + Track A Core+Personal only**: `v0.39.0-S` Native Skill substrate (`using-synlynk`, `instruction_sync.py`, `SessionStart`), `release-tracks` Phase 0 (blocks silent publication, `df992a9d`), `v0.40.0-A` 5×2 FTUE (`ftue` plan 2026-11-15, `personal` default, Lite Add-ins `≤1.5K`, offline §14.3 contract). Defer Deep packs, MAP, and §12.4 bio marketplace to P2.

**(3) Weekly Cadence (§8, §11):** Run weekly `pre-X` tagged pre-releases (auto-advance on independent QA receipt) and human-approved `X` stable releases bound to `(commit/tree, manifest digest, QA receipt)` on one Release ticket (`release-tracks`), backed by a changelog and a `state.db`/config migration promise (pre-upgrade `backup.py` snapshot + tested forward/rollback).

**(4) Day-1 Feedback (§8 `v0.41.0-A`):** Ship `synlynk feedback` with sanitized `doctor` bundle, opt-in telemetry, and default-on local flight recorder strictly enforcing `dec-049b4dbf`: per-install salted hash, write-time redaction, documented off-switch, mandatory preview (no `--yes`), and comment-only triage owned by `Support Engineer`.

**(5) Autonomous Orgs & Safety (§5.2, §9, §12–13):** Lead with one reproducible local demo—a small org (and solo-harness path `#5355`) shipping a verified PR under `policy.json`—guarded by `Law 3` 200k-token/wallet caps, a kill switch, and non-author `qa` review with no autonomous merges unless explicitly opted in.

**(6) Self-Building & Gaps (§8–11, §14):** Enforce human sign-off at the Roadmap Studio gate (`#5178–5181`), land `state.db` consolidation (`#1831/#1926`) before `Tri-Graph` persistence, and prove velocity via weekly merged PRs, `pr_review_cycles`, and `cost_usd`/merged PR (`SAMPLE_SIZE_FLOOR=5`). **Gaps:** threat model (malicious/unsigned §14.2 packs, bio-calibration gaming), MAP/bio pricing unit economics, Core-vs-Deep/Enterprise licensing boundaries, and enforceable `residency` isolation.

**Priority List & Position:** **P0:** `#1831/#1926` state consolidation → `release-tracks` Phase 0 → `v0.39.0-S` → `v0.40.0-A` (5×2 FTUE + solo-harness `#5355` demo) + `v0.41.0-A` (`dec-049b4dbf` intake). **P1:** Weekly `pre-X`/stable cadence, `state.db` migration guarantee, `#5178–5181` Studio gate, `#5353` adherence verification. **P2:** `v0.42–0.46-B` (`platform-vision` Website/Identity/Wallets, Connected Vizor, Deep Packs, §12.4 Bio Marketplace), then `v0.47+` Team/Enterprise. **Position:** Approve the roadmap *conditionally*—lock P0 strictly to Core+Personal offline substrate and `dec-049b4dbf` intake, and gate all §12.4/§14 hosted expansion behind P0 verification and explicit threat, pricing, licensing, and residency specs.

## Synthesis
# Panel synthesis: Autonomous Product OS roadmap (PR #5742)

Claude, codex and agy agree on the direction and on most of the ordering. Grok was unavailable (402), so this is a 3-member panel. Claude said it didn't re-open the past specs, and the other two panelists' citations also come from the brief and the draft. Treat the spec citations as unverified until someone checks them against the files.

## Consensus (all three)

1. **Positioning (§1, §12.1, §13).** The framing holds without comparative claims. The OS owns identity, state, policy and time. Everything else is a `Resource` subscribed under the constitution (§13).
2. **Scope problem.** §12.4 (12-dimension bio marketplace) and §14.1 (13 hosted services) are outside what a preview can prove. They contradict the draft's own §8 sequencing and should be labelled "direction, not roadmap."
3. **P0 is narrow.** It is Core + Personal only, offline, with Track S and Lite add-ins, and the preview is led by one reproducible demo.
4. **Hard gates before P0 work.** State consolidation (#1831/#1926) comes first. The release-tracks Phase 0 publish boundary blocks any publication.
5. **Day-1 feedback is P0.** Everything in `dec-049b4dbf` applies:
   - allowlisting
   - per-install salted hashes
   - write-time redaction
   - an off-switch
   - a mandatory preview with no `--yes`
   - opt-in telemetry
   - a named triage owner
6. **Safety envelope for the demo.** Spend and action caps, a kill switch, and no autonomous merges unless opted in. The solo-harness path (#5355) is an unresolved hole and must be closed before the demo.
7. **Cadence is P1.** Weekly tagged pre-releases, with named releases bound to a QA receipt and human approval. It also needs a changelog and a tested backup-then-migrate promise for `state.db` and config.
8. **Self-build proof.** Usage feeds the Roadmap Studio gate, then human sign-off (#5178–5181). Proof is weekly merged PRs, review cycles and cost per merged PR, with a sample floor of 5. The draft must add numeric thresholds and exit criteria.

## Disagreements and resolutions

- **Where feedback sits relative to the roadmap.** Claude says §14.4 and v0.41 defer support work to after the preview, and that this is too late. Agy places the intake work in P0 as `v0.41.0-A`. I side with both: pull intake into P0, whatever the version label.
- **Gate order.** Agy puts state consolidation, then Phase 0, then `v0.39.0-S`, then `v0.40.0-A`. Claude and codex agree on the first two gates but are looser about order. I adopt agy's explicit order.
- **Hosted vs. editions.** Claude and codex flag a conflict. Editions-boundary (2026-11-13) says hosted is not edition-gated, but §14 gates it through entitlements, and platform-vision (2026-10-23) uses Account/Plan. The draft must reconcile these before P2. This is a spec task, not a code task.

## Gaps the draft must close

- **Threat model:**
  - pack-signing key custody
  - malicious or unsigned Deep packs (§14.2)
  - prompt injection through intents
  - bio-calibration gaming
- **Pricing and licensing:**
  - the Lite/Deep split
  - bio-instance and hosted unit economics
  - the Core vs. Deep/Enterprise boundary
- **Residency:** `residency` is a field in §13, but nothing says how it is enforced.
- **Bio marketplace:** consent, bias, appeals, and labour and privacy law.
- **Missing from the draft entirely:** cadence and the migration promise, and a feedback and crash-capture design.

## Priority list with gates

**P0 (preview). Each gate blocks the next.**
1. State consolidation (#1831/#1926), including a tested backup, restore and migrate path.
2. Release-tracks Phase 0: every publisher path closed fail-closed.
3. `v0.39.0-S`: Track S substrate (`using-synlynk`, `instruction_sync`, SessionStart).
4. `v0.40.0-A`: 5×2 FTUE, Lite add-ins, with a test proving dispatch never touches the network (§14.3).
5. Intake per `dec-049b4dbf`: `synlynk feedback`, sanitized doctor bundle, opt-in telemetry, local crash capture, named triage owner.
6. Solo-harness review path (#5355), then the autonomous-org demo: a small org ships a verified PR under policy, with caps, kill switch and opt-in merges only.

**P1 (after preview)**
- Weekly `pre-X` tags and approved named releases, a changelog, and the N-1 config and `state.db` migration promise. The doctor blocks on a failed migration.
- Roadmap Studio human-sign-off gate (#5178–5181), with the success metrics and exit criteria written down as numbers.
- Specs for the threat model, pricing and licensing, and residency.

**P2**
- Website, identity, billing and wallets, and connected Vizor.
- Deep pack registry, only after the threat model is accepted.
- Reconcile editions-boundary with §14 hosted entitlements.

**Later**
- Hosted relay and swarms, the §12.4 bio marketplace, and Team/Enterprise.

Decision: Approve the roadmap's vision, conditional on a narrowed P0. P0 is Core + Personal only, offline, in this gate order: state consolidation, then Phase 0, then Track S, then the 5×2 FTUE with Lite add-ins. It also includes day-1 feedback intake per `dec-049b4dbf`. The preview is led by one reproducible autonomous-org demo that runs inside a stated safety envelope, with the solo-harness path (#5355) closed before it ships. Move §12.4 and §14 into a "direction, not roadmap" appendix. Make weekly cadence and the migration promise P1. Keep all hosted, marketplace and Deep-pack work in P2 or later, until the threat-model, pricing, licensing and residency specs exist and the editions-boundary conflict is resolved.

## Decision
Decision: Approve the roadmap's vision, conditional on a narrowed P0. P0 is Core + Personal only, offline, in this gate order: state consolidation, then Phase 0, then Track S, then the 5×2 FTUE with Lite add-ins. It also includes day-1 feedback intake per `dec-049b4dbf`. The preview is led by one reproducible autonomous-org demo that runs inside a stated safety envelope, with the solo-harness path (#5355) closed before it ships. Move §12.4 and §14 into a "direction, not roadmap" appendix. Make weekly cadence and the migration promise P1. Keep all hosted, marketplace and Deep-pack work in P2 or later, until the threat-model, pricing, licensing and residency specs exist and the editions-boundary conflict is resolved.

> Signatures: see 2026-12-05-autonomous-product-os-roadmap-docs-strat-2.json
