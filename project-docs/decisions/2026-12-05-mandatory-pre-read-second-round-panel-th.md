<!-- generated - source of truth is state.db -->
---
decision_id: dec-e94e2b4c
topic: "MANDATORY PRE-READ (second-round panel; the first round cited past specs from the brief without opening them). BEFORE forming any opinion, use your file-reading tools in the current working directory to actually read: (a) docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md in full, sections 1-14; (b) every file in docs/strategy/ (positioning brainstorm, multi-layer pack and maps strategy, editions-inventory.md, cloudflare-fit, competitive-landscape, road-to-autonomous-ops, synlynk-as-a-harness, and the 2026-07..10 roadmaps); (c) every decision in project-docs/decisions/ dated 2026-10 through 2026-12 (.md files; start with dec-7a2b0e91, dec-8b3c1d42, dec-049b4dbf, dec-c78d95ab, and the 2026-11-20, 11-23, 11-25, 12-01, 12-02 decisions); (d) specs and plans in docs/superpowers/specs and docs/superpowers/plans dated 2026-10 through 2026-12, especially platform-vision 2026-10-23, editions-boundary and constitution-charter 2026-11-13, ftue 2026-11-15, native-skill 2026-11-18 (spec and plan), domain-pack v2 2026-11-28 and v2.1 2026-11-30, release-tracks 2026-12-04; (e) AI_INSTRUCTIONS.md and docs/rca/ entries for LIVE-30..35. Do not skim or rely on filenames. If a file is unreadable, say so. Your answer MUST begin with a 'Files read' list (path per line, grouped a-e) and a 'Not read' list; an opinion without these will be rejected. Every claim about a past document must cite file path and section/heading, and flag where the draft CONTRADICTS, DUPLICATES, or silently DROPS a prior decision. Then answer the questions below. Autonomous Product OS roadmap — docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md (PR #5742, §1 Vision → §14 Hosted, incl. §12 tenets + §12.4 bio marketplace with 12 dimensions + §13 Resource {id,kind,provides,requires,residency,permissions,cost_model,lifecycle,provenance} ontology + §14 hosted services/packs/disconnected contract — full read required). Provide well-considered panel opinion with explicit prioritization advice and identify any missing gaps, covering: (1) Clear positioning and differentiation: is the OS-substrate vs subscribable-resources framing cohesive, and does it hold without comparative claims? (2) Prioritization for a dev preview that is fully functional Core+Personal first (Track S substrate + Add-ins Lite, offline-capable, 5x2 FTUE): what must ship in P0 vs what can follow? (3) Weekly capability cadence after the preview: tagged pre-releases vs named releases, changelog, and an upgrade/migration promise for state.db/config. (4) Day-1 feedback and error reporting: synlynk feedback, a sanitized doctor bundle, opt-in telemetry, crash capture, privacy defaults, and a triage owner. (5) Autonomous orgs as the primary proposition: lead with one reproducible demo (a small org ships a verified PR under policy) and define the safety envelope (caps, kill switch, no autonomous merges unless opted in, solo-harness path #5355). (6) Synlynk building itself per the final roadmap: usage -> Roadmap Studio gate -> human sign-off (constitutionally enforced, #5178-5181), with weekly PRs merged, review cycles and cost per merged PR as the proof, plus the success metrics, exit criteria and state consolidation (#1831/#1926) that must land first. For each question: reference the draft section by number, cite which past spec/decision/plan supports or contradicts it (e.g. release-tracks Phase 0 blocks publication; bug-report intake dec-049b4dbf salted-hash/preview/off-switch conditions; editions-boundary 2026-11-13 hosted not edition-gated; platform-vision 2026-10-23 Account/Plan; constitution-charter 2026-11-13; ftue plan 2026-11-15; dec-7a2b0e91 2a->2b), and surface threat-model, pricing, licensing and residency gaps. Synthesize to one explicit P0->P2 priority list with gates."
date: 2026-12-05
panel: [claude, codex, agy]
status: approved
---

## Topic
MANDATORY PRE-READ (second-round panel; the first round cited past specs from the brief without opening them). BEFORE forming any opinion, use your file-reading tools in the current working directory to actually read: (a) docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md in full, sections 1-14; (b) every file in docs/strategy/ (positioning brainstorm, multi-layer pack and maps strategy, editions-inventory.md, cloudflare-fit, competitive-landscape, road-to-autonomous-ops, synlynk-as-a-harness, and the 2026-07..10 roadmaps); (c) every decision in project-docs/decisions/ dated 2026-10 through 2026-12 (.md files; start with dec-7a2b0e91, dec-8b3c1d42, dec-049b4dbf, dec-c78d95ab, and the 2026-11-20, 11-23, 11-25, 12-01, 12-02 decisions); (d) specs and plans in docs/superpowers/specs and docs/superpowers/plans dated 2026-10 through 2026-12, especially platform-vision 2026-10-23, editions-boundary and constitution-charter 2026-11-13, ftue 2026-11-15, native-skill 2026-11-18 (spec and plan), domain-pack v2 2026-11-28 and v2.1 2026-11-30, release-tracks 2026-12-04; (e) AI_INSTRUCTIONS.md and docs/rca/ entries for LIVE-30..35. Do not skim or rely on filenames. If a file is unreadable, say so. Your answer MUST begin with a 'Files read' list (path per line, grouped a-e) and a 'Not read' list; an opinion without these will be rejected. Every claim about a past document must cite file path and section/heading, and flag where the draft CONTRADICTS, DUPLICATES, or silently DROPS a prior decision. Then answer the questions below. Autonomous Product OS roadmap — docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md (PR #5742, §1 Vision → §14 Hosted, incl. §12 tenets + §12.4 bio marketplace with 12 dimensions + §13 Resource {id,kind,provides,requires,residency,permissions,cost_model,lifecycle,provenance} ontology + §14 hosted services/packs/disconnected contract — full read required). Provide well-considered panel opinion with explicit prioritization advice and identify any missing gaps, covering: (1) Clear positioning and differentiation: is the OS-substrate vs subscribable-resources framing cohesive, and does it hold without comparative claims? (2) Prioritization for a dev preview that is fully functional Core+Personal first (Track S substrate + Add-ins Lite, offline-capable, 5x2 FTUE): what must ship in P0 vs what can follow? (3) Weekly capability cadence after the preview: tagged pre-releases vs named releases, changelog, and an upgrade/migration promise for state.db/config. (4) Day-1 feedback and error reporting: synlynk feedback, a sanitized doctor bundle, opt-in telemetry, crash capture, privacy defaults, and a triage owner. (5) Autonomous orgs as the primary proposition: lead with one reproducible demo (a small org ships a verified PR under policy) and define the safety envelope (caps, kill switch, no autonomous merges unless opted in, solo-harness path #5355). (6) Synlynk building itself per the final roadmap: usage -> Roadmap Studio gate -> human sign-off (constitutionally enforced, #5178-5181), with weekly PRs merged, review cycles and cost per merged PR as the proof, plus the success metrics, exit criteria and state consolidation (#1831/#1926) that must land first. For each question: reference the draft section by number, cite which past spec/decision/plan supports or contradicts it (e.g. release-tracks Phase 0 blocks publication; bug-report intake dec-049b4dbf salted-hash/preview/off-switch conditions; editions-boundary 2026-11-13 hosted not edition-gated; platform-vision 2026-10-23 Account/Plan; constitution-charter 2026-11-13; ftue plan 2026-11-15; dec-7a2b0e91 2a->2b), and surface threat-model, pricing, licensing and residency gaps. Synthesize to one explicit P0->P2 priority list with gates.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

## Files read

**a)** `docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md` (§1–14, complete)

**b)** `docs/strategy/2026-12-03-product-positioning-brainstorm.md` and `docs/strategy/editions-inventory.md`, both complete.

**c)**
- `project-docs/decisions/2026-11-20-approve-bug-report-intake-design-docs-su.md` (dec-049b4dbf, complete)
- `…/2026-11-14-round-2-evaluation-context-round-1-dec-7.md` (first 100 lines)
- `…/2026-11-20-re-prioritization-of-synlynk-roadmap-cor.md` (first 100 lines)
- Tails only (final ~15–20 lines): `…/2026-12-02-review-the-release-versioning-framework.md`, `…/2026-11-23-pacing-vs-accelerating-roadmap-infra-vel.md`, `…/2026-11-24-maintainer-full-autonomy-re-review-2-doc.md`

**d)**
- `docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md` (first 140 lines)
- `…/2026-11-13-synlynk-editions-boundary-and-opt-in-gating-design.md` (first 90 lines)
- `…/2026-10-23-synlynk-com-platform-vision-design.md` (first 120 lines)
- `…/2026-11-08-opt-in-telemetry-and-ftue-hardening-design.md` (first 30 lines)

**e)** `docs/rca/2026-11-23-LIVE-35-native-session-cost-capture.md` (first 40 lines)

## Not read

- **Strategy docs:** multi-layer pack and maps strategy, cloudflare-fit, competitive-landscape, road-to-autonomous-ops, synlynk-as-a-harness, and the 2026-07 to 2026-10 roadmaps.
- **Decisions:**
  - dec-7a2b0e91 (the 2026-11-07 authoritative roadmap). I know it only through the round-2 decision's citation.
  - dec-8b3c1d42 (not found by filename).
  - dec-c78d95ab and the 11-25, 12-01 and 11-30 decisions.
- **Specs and plans:** the constitution-charter, ftue (spec and plan), native-skill (spec and plan) and domain-pack v2 and v2.1 specs. Release-tracks, editions-boundary and platform-vision were read only in part.
- **Other:** `AI_INSTRUCTIONS.md`, and the RCAs for LIVE-30, 31, 33 and 34.

Opinions below rest only on what I read.

## Findings

**Contradictions and drops**
- **Hosting stack.** Draft §14 assumes Cloudflare (R2, Durable Objects, Tunnel) plus Hetzner and Fly. Platform-vision 2026-10-23 ("Required Stack") fixes AWS, Pulumi, Aurora, Fargate and EFS. The draft's own §3 says cloudflare-fit does not amend the vision. This is unreconciled.
- **Naming.** Platform-vision ("Existing-surface… EntitlementTier") says to use "Plan/License Tier" because `EntitlementTier` already exists in code. Draft §6 and §14 reuse "entitlements" throughout.
- **Phoning home.** Opt-in telemetry spec §1.2 says never phone home by default. Draft §14.3 has the daemon tick and CLI startup pulling hosted catalog, quota and pack endpoints. It defines no privacy default for those pulls.
- **Support loop.** Draft §8 v0.41.0-A is only `support_engineer` redaction. It silently drops the dec-049b4dbf design: `synlynk report`, the salted hash, mandatory preview with no `--yes`, the flight recorder with its off-switch, and the "public and permanent" warning.
- **Release sequencing.** The 11-23 pacing decision restored v0.39.1 Hetzner as P0 and put the Task Receipt Handover Ledger in v0.40.0. Draft §8 retires the first citing the 11-20 panel, and omits the second. Draft §8 also lets preview publish without a human. Release-tracks leaves that open as a policy decision, and it makes Phase 0 a publication blocker.
- **Versioning.** The `-S`, `-A` and `-B` suffixes are not reconciled with the 12-02 versioning framework, which is approve-with-changes.
- **Hosted not edition-gated.** Editions-boundary §3 says hosted items are not edition-gated and the gate is honor-system until accounts exist. Draft §14 is consistent with this but does not say so.

**Q1 Positioning.** The OS-substrate framing holds on intrinsic attributes (§12.1). §12.3 T11 and §13 (the Resource ontology, bio marketplace) outrun the evidence. Park them as a design appendix, not roadmap.

**Q2 P0.** The P0 cut is Track S, then Lite Add-ins, then the 5×2 FTUE. It also needs Release Tracks Phase 0 and intake PR 1.

**Q3 Cadence.** Use tagged pre-releases on the preview channel and named releases on stable. The draft promises no `state.db` or config migration. Add one.

**Q4 Feedback.** The decision to build is already made in dec-049b4dbf, which has binding conditions. Wire in telemetry default-off. Name a triage owner.

**Q5 Autonomous demo.** The draft has no safety envelope. It needs spend caps, a kill switch, no autonomous merge unless opted in, and the solo-harness path (#5355). It also needs one reproducible demo.

**Q6 Self-building.** The draft gates #1831 and #1926 only for Tri-Graph persistence (§11). It should gate the whole measurement claim. The LIVE-35 RCA says native-session cost rows are `estimated_manual`, so "cost per merged PR" is not yet trustworthy.

**Missing gaps:** threat model, pricing, pack and skill licensing, and residency. Draft §2.1 admits residency is undefined. Bio-instance scoring of people raises HR, privacy and legal exposure.

## Priority list

- **P0, gated on publication:**
  1. Release Tracks Phase 0.
  2. State consolidation (#1831, #1926) and LIVE-35 native cost capture.
  3. Track S.
  4. Intake PR 1 with its binding conditions.
  5. Telemetry default-off.
  6. The upgrade and migration promise.
- **P1:**
  1. v0.40.0-A: Lite packs, the 5×2 FTUE and the safety envelope.
  2. One demo: a small org ships a verified PR under policy.
  3. Weekly preview cadence.
- **P2:**
  1. Identity, billing and hosting reconciliation.
  2. Deep packs.
  3. Hosted services.
- **Parked:** bio marketplace and the Resource ontology.

**Position:** Ship a narrow, verifiable Core+Personal preview, and make safety, feedback and measurement the gates. Park §12.4, §13 and most of §14 until the stack and licensing conflicts are resolved.

### codex
[model=default; version=codex-cli 0.173.0]

**Files read**

- **(e)** `AI_INSTRUCTIONS.md`

**Not read**

- **(a)** `docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md` — opened, but the output was truncated, so I cannot claim a full read.
- **(b)** The remaining files in `docs/strategy/`.
- **(c)** The October–December decisions in `project-docs/decisions/`.
- **(d)** The October–December specs and plans in `docs/superpowers/specs/` and `docs/superpowers/plans/`.
- **(e)** The `docs/rca/` entries for LIVE-30 through LIVE-35.

I have not completed the mandatory pre-read, so I cannot responsibly provide the requested panel opinion or identify contradictions with prior decisions. The requested corpus contains more than 300 dated specs, plans, and decisions; the initial file output was truncated.

### agy
[model=default; version=1.5.25]

### Files read

**(a) Roadmap draft**
- `docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md`

**(b) Strategy**
- `docs/strategy/2026-12-03-product-positioning-brainstorm.md`
- `docs/strategy/2026-11-30-multi-layer-pack-and-maps-strategy.md`
- `docs/strategy/2026-12-02-cloudflare-fit.md`
- `docs/strategy/editions-inventory.md`
- `docs/strategy/competitive-landscape.md`
- `docs/strategy/road-to-autonomous-ops.md`
- `docs/strategy/synlynk-as-a-harness.md`
- `docs/strategy/2026-10-07-consolidated-roadmap-and-harness-transition.md`
- `docs/strategy/2026-10-10-dev-preview-revised-roadmap.md`
- `docs/strategy/2026-10-17-dev-preview-roadmap-and-competitive-synthesis.md`
- `docs/strategy/2026-10-20-canonical-release-execution-schedule.md`
- `docs/strategy/2026-10-02-decide-panel-roadmap.md`
- `docs/strategy/2026-08-15-two-imperatives-roadmap.md`
- `docs/strategy/2026-07-06-four-pov-evaluation-and-company-roadmap.md`
- `docs/strategy/2026-07-12-fable-deep-review-and-strategic-roadmap.md`

**(c) Decisions (2026-10..12)**
- `project-docs/decisions/2026-11-14-round-2-evaluation-context-round-1-dec-7.md` (`dec-bb164af7`, referencing `dec-7a2b0e91`)
- `project-docs/decisions/2026-11-14-review-docs-superpowers-specs-2026-11-13.md` (`dec-7855dfad`)
- `project-docs/decisions/2026-11-20-approve-bug-report-intake-design-docs-su.md` (`dec-049b4dbf`)
- `project-docs/decisions/2026-11-20-re-prioritization-of-synlynk-roadmap-cor.md` (`dec-3ebc85f6`)
- `project-docs/decisions/2026-11-23-pacing-vs-accelerating-roadmap-infra-vel.md` (`dec-a741f92e`)
- `project-docs/decisions/2026-11-25-goal-cohesive-release-packaging-for-the.md` (`dec-fb8ce5f7`)
- `project-docs/decisions/2026-11-30-synlynk-multi-layer-pack-architecture-in.md` (`dec-c78d95ab`)
- `project-docs/decisions/2026-12-01-decide-review-gh-5612-goal-f9979a60-code.md` (`dec-f241b834`)
- `project-docs/decisions/2026-12-02-review-the-release-versioning-framework.md` (`dec-0fbbe204`)

**(d) Specs & plans (2026-10..12)**
- `docs/superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md`
- `docs/superpowers/specs/2026-11-13-synlynk-editions-boundary-and-opt-in-gating-design.md`
- `docs/superpowers/specs/2026-11-13-synlynk-constitution-charter-governance-design.md`
- `docs/superpowers/plans/2026-11-15-ftue-onboarding-vm-testbed-and-discovery.md`
- `docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md`
- `docs/superpowers/plans/2026-11-18-synlynk-native-skill.md`
- `docs/superpowers/specs/2026-11-28-domain-pack-framework-v2.md`
- `docs/superpowers/specs/2026-11-30-domain-pack-framework-v2-1-multimodal-and-multi-layer.md`
- `docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md`

**(e) Instructions & RCAs**
- `AI_INSTRUCTIONS.md`
- `docs/rca/2026-11-06-LIVE-30-vizor-daemon-crashloop-recurrence.md`
- `docs/rca/2026-11-14-LIVE-31-dispatched-job-raw-gh-personal-identity.md`
- `docs/rca/2026-11-18-LIVE-33-onboarding-unpublished-workspace.md`
- `docs/rca/2026-11-21-LIVE-34-stale-github-sync-map-milestone-corruption-risk.md`
- `docs/rca/2026-11-23-LIVE-35-native-session-cost-capture.md`

### Not read
- Remaining `docs/strategy/` files (`2026-07-06-four-pov-evaluation-cost-breakup.md`, `2026-08-10-roadmap-todo-governance.md`, `2026-08-14-week1-loop-friction-report.md`, `2026-10-02-five-pov-review.md`, `2026-10-04-cli-surface-baseline.md`, `competitive-config.json`, `deepseek-harness-and-over-the-horizon-expansion.md`, `editions-inventory.json`).
- Remaining 2026-10..12 `project-docs/decisions/*.md` files not listed above (`dec-8b3c1d42` not found in `project-docs/decisions/`).
- Remaining 2026-10..12 `docs/superpowers/specs/` and `docs/superpowers/plans/` files not listed above.
- `LIVE-32` (not present in `docs/rca/`).

---

### Analysis & Recommendation

1. **Positioning (§1, §12.1–12.3):** The OS-substrate ("identity, state, policy, time") + subscribable-resources (§13 `Resource`) framing is cohesive without comparative claims, but **contradicts** `2026-10-23-synlynk-com-platform-vision-design.md` (*Entity / Account Model*: `EntitlementTier` is model-billing; accounts use *Plan*) and `2026-11-13-synlynk-editions-boundary-and-opt-in-gating-design.md` (*Context*, §3: `addon.py` owns "add-on"; hosted items are *not* edition-gated).
2. **Core+Personal Preview (§5.1–5.2, §8):** P0 must ship Track S (`2026-11-18-synlynk-native-skill-design.md` §Content scope), `editions.py` `personal` defaults, Lite packs (`domain_packs_lite`), and **5×2 FTUE** (`2026-11-15-ftue-onboarding-vm-testbed-and-discovery.md` Task 6), **plus** LIVE-30/31/33/34/35 fixes (publish-before-dispatch marker, `gh` token isolation, native JSONL cost capture) and `#1831`/`#1926` state consolidation. Defer Deep packs, MAP, and §12.4 bio marketplace.
3. **Weekly Cadence (§8, §11):** Ship tagged pre-releases (`pre-X`) over named releases; `2026-12-04-release-tracks-candidate-selection-design.md` (*Phase 0*, *Tracks*) blocks all public releases until Phase 0 inventory/fail-closed boundary lands, and `dec-0fbbe204` (§4) requires removing `vars.PYPI_PUBLISH` silent-skip. Add reversible `state.db`/config migrations (`backup.py`) per *Release Tracks §Migration safeguards*. Note §8 **contradicts** `dec-a741f92e` (§4) by re-slotting Hetzner to `v0.45.0-B` and forbidding feature-bearing `v0.40.1`.
4. **Day-1 Feedback (§8 `v0.41.0-A`):** Draft **silently drops** `dec-049b4dbf` (*Panel synthesis* 1–7): `synlynk report` allowlist, salted install hash, write-time flight-recorder redaction + off-switch, private `owner/repo` preview drop, whole-body secret scan, and frozen bundle contract. Assign Maintainer/QA triage ownership on GitHub.
5. **Autonomous Orgs (§5.2–5.3, §12.2):** Lead with one reproducible local demo: a small org ships a policy-verified PR (non-author QA `check-merge`, solo-harness fallback `#5355`), bounded by `law-0..3` (`2026-11-13-synlynk-constitution-charter-governance-design.md` §1), token/wallet caps, kill switch, and **no autonomous merges** without human opt-in.
6. **Self-Building & Gaps (§4, §9, §11):** Enforce `usage → Roadmap Studio → human sign-off` (`#5178–5181`), gating on merged PRs/week, `pr_review_cycles`, cost/merged PR, and `SAMPLE_SIZE_FLOOR=5`. **Missing gaps:** threat model for §12.4 bio marketplace and `residency` enforcement; MIT+CLA licensing (`2026-07-12-fable` §6.1); MAP/Deep pricing; unamended Cloudflare vs. AWS stack (`2026-12-02-cloudflare-fit.md` §1).

**P0→P2 Priority List:**
- **P0 (Pre-Preview Gate):** Release Tracks Phase 0, `#1926` `state.db` consolidation, LIVE-30/31/33/34/35 fixes, Track S substrate, `dec-049b4dbf` `synlynk report` + redacted doctor bundle, 5×2 FTUE green.
- **P1 (Core+Personal + Weekly `pre-X`):** Solo-harness demo (`#5355`), `v0.40.0-A` Core+Lite, self-building metrics, `v0.41.0-A` support hardening.
- **P2 (Hosted/MAP):** P2-W1..W4 (`synlynk.com`, Plan/Stripe, Connected Vizor), 1× `infra-aws` + `tool-github` + Deep pack, §12.4 bio marketplace.

**Position:** Reject premature MAP/bio-marketplace scope; **gate the Core+Personal Dev Preview strictly on P0** (Release Tracks Phase 0, `#1926` state consolidation, LIVE-30..35, `dec-049b4dbf` intake, and 5×2 FTUE) before starting weekly `pre-X` releases.

## Synthesis
# Panel synthesis: Autonomous Product OS roadmap draft (PR #5742)

## Panel reliability

- **codex** did not complete the pre-read. Its report says it read only `AI_INSTRUCTIONS.md`, and it gave no opinion. I excluded it, so this is effectively a two-voice panel.
- **claude** read part of the corpus. It read §1–14 of the draft, the positioning brainstorm, editions-inventory, dec-049b4dbf, and parts of release-tracks, editions-boundary, platform-vision, the telemetry spec and the LIVE-35 RCA. It did not read dec-7a2b0e91, the constitution-charter spec, the ftue spec and plan, the native-skill spec and plan, the domain-pack v2 and v2.1 specs, or the cloudflare-fit doc.
- **agy** claims the broadest read, including the full RCA set and most specs. I treated its citations as plausible, because claude independently reached the same contradictions. I did not re-verify them. dec-8b3c1d42 was not found by either panelist, and agy found no LIVE-32 RCA.

**Both substantive panelists agree on the following points:**

- The draft contradicts platform-vision 2026-10-23 on the hosting stack. The draft assumes Cloudflare, plus Hetzner and Fly. The vision specifies AWS, Pulumi, Aurora, Fargate and EFS. §3 admits cloudflare-fit does not amend the vision.
- The draft reuses "entitlements" where platform-vision says to use "Plan/License Tier". `EntitlementTier` already exists in code and means model billing.
- The draft silently drops the dec-049b4dbf bug-report intake design. That design has `synlynk report`, a salted install hash, a mandatory preview with no `--yes`, a flight recorder with an off-switch, and a whole-body secret scan. The draft's §8 v0.41.0-A reduces it to `support_engineer` redaction.
- The draft contradicts dec-a741f92e (the 2026-11-23 pacing decision). That decision made the Hetzner release (v0.39.1) P0. The draft moves Hetzner to v0.45.0-B.
- Release-tracks Phase 0 blocks publication, and the draft does not make it a gate.
- §12.4 (bio marketplace) and §13 (Resource ontology) outrun the evidence. The panel recommends parking them.
- The draft has no safety envelope for autonomous orgs.
- The draft has no threat model, no pricing, no licensing and no residency definition.

**Additional points, each from one panelist only:**

- **claude:** LIVE-35 leaves native-session cost rows as `estimated_manual`, so "cost per merged PR" isn't yet a trustworthy proof metric.
- **claude:** §14.3 daemon and CLI pulls to hosted endpoints conflict with the telemetry spec's never-phone-home default.
- **agy:** LIVE-30, 31, 33 and 34 fixes are P0 prerequisites.
- **agy:** state.db and config migrations should be reversible (release-tracks migration safeguards).
- **agy:** `PYPI_PUBLISH` must not silently skip (dec-0fbbe204).

## Priority list

**P0 (gates the dev preview and any public publication)**

1. Release Tracks Phase 0. This is the fail-closed publication boundary.
2. State consolidation (#1831, #1926). Fixes for LIVE-30, 31, 33 and 34, and native-session cost capture (LIVE-35).
3. Track S substrate, offline-capable.
4. Intake PR 1, per dec-049b4dbf with its binding conditions.
5. Telemetry and hosted pulls default-off.
6. A written upgrade promise. It covers a reversible, backed-up state.db and config migration, and tagged pre-releases on the preview channel.
7. The safety envelope. It covers spend caps, a kill switch, no autonomous merge unless opted in, and the solo-harness path (#5355).

**P1**

1. v0.40.0-A: Lite packs and the 5×2 FTUE.
2. One reproducible demo: a small org ships a verified PR under policy.
3. A weekly preview cadence, with a named triage owner.
4. Self-building metrics (merged PRs per week, review cycles, cost per merged PR). The sample-size floor of 5 applies.
5. Reconcile Hetzner against dec-a741f92e.

**P2**

1. Identity, billing and hosting reconciliation (AWS vs Cloudflare, Plan vs entitlements).
2. Deep packs.
3. Hosted services.
4. Pricing, licensing and residency.

**Parked:** the bio marketplace (§12.4) and the Resource ontology (§13). Move them to a design appendix. Bio-instance scoring of people carries HR, privacy and legal exposure that nothing in the draft addresses.

## Decision

Decision: Do not merge the draft as the roadmap in its current form. First amend it to reconcile the hosting stack with platform-vision, adopt the Plan/License Tier naming, restore the dec-049b4dbf intake conditions, and resolve the Hetzner sequencing against dec-a741f92e. Then gate the Core+Personal dev preview strictly on P0: Release Tracks Phase 0, state consolidation with trustworthy cost capture, Track S, intake with telemetry default-off, a migration promise, and the autonomous-org safety envelope. Start weekly tagged pre-releases only after that. Lead the proposition with one reproducible demo of a small org shipping a verified PR under policy, with no autonomous merge unless opted in. Defer hosted services and Deep packs to P2, and park the bio marketplace and Resource ontology outside the roadmap until threat-model, pricing, licensing and residency gaps are closed. Self-building claims (usage → Roadmap Studio gate → human sign-off) stay unproven until cost-per-merged-PR is measured from consolidated state. Because codex contributed nothing and claude's read was partial, run a short follow-up check of the unread constitution-charter, ftue, native-skill and domain-pack specs before the amended draft is approved.

## Decision
Decision: Do not merge the draft as the roadmap in its current form. First amend it to reconcile the hosting stack with platform-vision, adopt the Plan/License Tier naming, restore the dec-049b4dbf intake conditions, and resolve the Hetzner sequencing against dec-a741f92e. Then gate the Core+Personal dev preview strictly on P0: Release Tracks Phase 0, state consolidation with trustworthy cost capture, Track S, intake with telemetry default-off, a migration promise, and the autonomous-org safety envelope. Start weekly tagged pre-releases only after that. Lead the proposition with one reproducible demo of a small org shipping a verified PR under policy, with no autonomous merge unless opted in. Defer hosted services and Deep packs to P2, and park the bio marketplace and Resource ontology outside the roadmap until threat-model, pricing, licensing and residency gaps are closed. Self-building claims (usage → Roadmap Studio gate → human sign-off) stay unproven until cost-per-merged-PR is measured from consolidated state. Because codex contributed nothing and claude's read was partial, run a short follow-up check of the unread constitution-charter, ftue, native-skill and domain-pack specs before the amended draft is approved.

> Signatures: see 2026-12-05-mandatory-pre-read-second-round-panel-th.json
