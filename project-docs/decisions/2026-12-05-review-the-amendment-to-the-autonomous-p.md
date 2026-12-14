<!-- generated - source of truth is state.db -->
---
decision_id: dec-ebfb719d
topic: "Review the AMENDMENT to the Autonomous Product OS roadmap draft (docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md, PR #5742). Do NOT re-review the whole corpus. Scope is narrow: the diff is at /private/tmp/claude-501/-Users-nikhilsoman-dev-synlynk/9c48d081-4501-4e91-8d4c-366e61fe1b29/scratchpad/draft-amendment.diff (about 60 lines). Read that diff first, then ONLY these files to check each changed claim: docs/superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md (naming + AWS stack), docs/strategy/2026-12-02-cloudflare-fit.md, project-docs/decisions/2026-11-20-approve-bug-report-intake-design-docs-su.md (dec-049b4dbf), project-docs/decisions/2026-11-23-pacing-vs-accelerating-roadmap-infra-vel.md (dec-a741f92e), docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md (Phase 0), docs/superpowers/specs/2026-11-08-opt-in-telemetry-and-ftue-hardening-design.md, docs/rca/2026-11-23-LIVE-35-native-session-cost-capture.md, CHANGELOG.md (v0.40.0 entry). Answer: (1) is each amended statement accurate against its source, with file+section citations; (2) did the amendment introduce any new contradiction or drop something; (3) is the 9.1 P0/P1/P2 list internally consistent with section 8 and section 9, and is the P0-vs-P1 placement of the 5x2 FTUE reconcilable the way 9.1 proposes; (4) which of the proposed rules (offline-by-default pulls, renumbering open decision) should the owner approve, reject, or change; (5) approve / approve-with-changes / reject the amended draft as a roadmap baseline. List the files you actually read and any you did not. Keep the answer under 500 words."
date: 2026-12-05
panel: [claude, codex, agy]
status: approved
---

## Topic
Review the AMENDMENT to the Autonomous Product OS roadmap draft (docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md, PR #5742). Do NOT re-review the whole corpus. Scope is narrow: the diff is at /private/tmp/claude-501/-Users-nikhilsoman-dev-synlynk/9c48d081-4501-4e91-8d4c-366e61fe1b29/scratchpad/draft-amendment.diff (about 60 lines). Read that diff first, then ONLY these files to check each changed claim: docs/superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md (naming + AWS stack), docs/strategy/2026-12-02-cloudflare-fit.md, project-docs/decisions/2026-11-20-approve-bug-report-intake-design-docs-su.md (dec-049b4dbf), project-docs/decisions/2026-11-23-pacing-vs-accelerating-roadmap-infra-vel.md (dec-a741f92e), docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md (Phase 0), docs/superpowers/specs/2026-11-08-opt-in-telemetry-and-ftue-hardening-design.md, docs/rca/2026-11-23-LIVE-35-native-session-cost-capture.md, CHANGELOG.md (v0.40.0 entry). Answer: (1) is each amended statement accurate against its source, with file+section citations; (2) did the amendment introduce any new contradiction or drop something; (3) is the 9.1 P0/P1/P2 list internally consistent with section 8 and section 9, and is the P0-vs-P1 placement of the 5x2 FTUE reconcilable the way 9.1 proposes; (4) which of the proposed rules (offline-by-default pulls, renumbering open decision) should the owner approve, reject, or change; (5) approve / approve-with-changes / reject the amended draft as a roadmap baseline. List the files you actually read and any you did not. Keep the answer under 500 words.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Files read:** the diff, platform-vision (grep of the naming and AWS sections only), cloudflare-fit (grep), dec-a741f92e (grep), dec-049b4dbf (grep), release-tracks spec (Phase 0 grep), telemetry spec (grep), the LIVE-35 RCA (grep), and the CHANGELOG v0.40.0 header. I did not read these in full. I did not read the PR #5464/#5493/#5494 sources, so the "Hetzner shipped" claim rests on the draft and the CHANGELOG. I also did not open the full draft, so I did not check section 8 or section 14.3 directly.

**(1) Accuracy of the amended claims**
- **Entitlement vs Plan/License Tier:** accurate. Platform-vision §"Entitlement collision" (lines 30–32) says `EntitlementTier` is the per-model billing enum and that the new concept should be called Plan/License Tier.
- **AWS lock and cloudflare-fit:** accurate. Cloudflare-fit line 3 says "Does not amend the approved platform stack". Line 14 says AWS (S3, CloudFront, Lambda, Aurora Serverless v2, Fargate, EFS) is locked. The vision's Phase 0 stack at lines 91–96 matches.
- **dec-049b4dbf:** the salted hash, write-time redaction, off-switch, no `--yes`, whole-body scan, and dropping the private `owner/repo` all appear in the decision text (lines 22–37). One gap: line 37 says only the salted hash and write-time redaction are *conditions*. The off-switch and the "this is public" warning are recommendations to add to the spec. The draft's phrase "frozen bundle/fingerprint contract" is a loose paraphrase of the fingerprint point.
- **dec-a741f92e and Hetzner:** the decision restores v0.39.1 as P0. It also lists `v0.40.1: Fly Dev Boost` (line 73), which matches the draft.
- **v0.40.0:** CHANGELOG confirms v0.40.0 dated 2026-11-30 with the DomainPackV2 schema.
- **Telemetry:** §1.2 line 22 matches the draft's "phones home" quote.
- **LIVE-35:** the RCA confirms native rows are `estimated_manual`.

**(2) Contradictions or dropped content**
- The amendment assumes Hetzner shipped, but the decision text I read only shows scaffolding in #5361/#5362. This needs a source check.
- It says §8 does not slot §14 before Track B, and that §12.4/§13 are unscheduled. I could not verify this without the full draft.
- The retired `.45.0 native skills` slot now reads as "reconciled into Track S" and also "post-launch re-slotted to v0.45+" (existing text). That is a mild tension.

**(3) Consistency of 9.1**
- P0 puts Release Tracks Phase 0, Track S, and the intake in the gating list. This is consistent with the "gates any preview" bullets. The release-tracks spec says Phase 0 blocks real releases, which supports its P0 placement.
- The FTUE reconciliation (P0 = publication gates, P1 = preview content) is sound. However, the v0.40.0-A gate in the same section still says "VM matrix 5×2 all green". If the FTUE is P1, that gate should not be a P0 blocker. State this explicitly.
- Dependency order: the P0 list puts the upgrade promise before the safety envelope, with no stated reason.

**(4) Proposed rules**
- **Offline-by-default pulls:** approve. It follows the telemetry spec's intent. Add one change: signed-pack revocation checks are the one pull that may need to stay on, so say how that case is handled.
- **Renumbering open decision:** approve as an open item. Require it to be resolved before any "schedule" language is used. v0.40.1 as a feature release also violates the patch rule, and that conflict should be called out as its own decision.

**(5) Verdict: approve with changes.** Fix these before using it as a baseline: (a) confirm the Hetzner shipped claim against the PRs; (b) separate the dec-049b4dbf conditions from its recommendations; (c) align the FTUE gate wording with P1; (d) add the revocation exception to the offline rule.

### codex
[model=default; version=codex-cli 0.173.0]

**Recommendation: approve with changes.** The amendment corrects several material errors, but §8–§9.1 still gives conflicting release gates.

- **Supported:** Plan/License Tier resolves the naming collision (platform vision, “Naming collisions”); Cloudflare is exploratory and AWS remains the approved stack (Cloudflare fit, §§1, 5). Hetzner was restored as P0 (pacing decision, §§1, 4); the shipped lease path is confirmed by Cloudflare fit, §2. v0.40.0 shipped on November 30 as Domain Pack v2 groundwork (CHANGELOG, v0.40.0). LIVE-35 identifies historical native rows as `estimated_manual` and proposes capture/backfill (RCA, findings and action items). Release Tracks Phase 0 requires a fail-closed boundary (release-tracks, “Phase 0”).
- **Intake needs correction:** The decision calls for showing private `owner/repo` in preview and letting users remove it; it does not mandate dropping it outright. Restore the public-permanence warning, fingerprint normalization and preview, default-on recorder/no-create guard, and staged delivery details (dec-049b4dbf, “Synthesis”). The other listed privacy controls are supported.
- **Qualification:** Telemetry default-off is supported, but its spec is **draft/pending sign-off** (§1.2). The amendment’s new metric, migration, safety and offline gates are proposals, not conclusions established by those sources. The panel attribution, versioning framework, native-skill reconciliation, and claims that gaps have no spec were not independently verified within the permitted sources. Cloudflare fit §5 permits Tunnel/Access and Durable Objects without amending AWS; the caveat is too broad.

§8 places intake after FTUE, while §9.1 makes intake a prerequisite to any public preview. §9 requires a working org demonstration as part of the safety gate; §9.1 places the demo in P1. The 5×2 matrix is explicitly a §8 release gate, so calling it merely P1 content does **not** reconcile the disagreement. Make it a P0 publication acceptance criterion; implementation may be P1 work. Clarify whether consolidation and cost capture gate publication or only metric claims.

Approve offline-by-default pulls **with changes**: define explicit sync consent, identifier handling, and necessary GitHub/package traffic; “no egress beyond harnesses” conflicts with the GitHub-based journey. Approve an open renumbering decision; replace version-shaped slot labels and verify the patch rule separately.

Files consulted: the diff, roadmap §§8–9 and 14, all eight requested source files (relevant sections), including CHANGELOG v0.40.0. No requested file was omitted. **Approve with changes** after the owner resolves those gates and corrections.

### agy
[model=default; version=1.5.25]

**1. Accuracy vs. sources:** Every amended claim checks out:
- **Entitlement naming:** [platform-vision](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md#L30-L32) (*Entity / Account Model*) confirms `EntitlementTier` in `synlynk/models.py` is per-model billing and mandates **Plan / License Tier**.
- **Day-1 intake (`v0.41.0-A`, §9):** [dec-049b4dbf](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/project-docs/decisions/2026-11-20-approve-bug-report-intake-design-docs-su.md#L91-L112) (*Panel synthesis* 1–7) confirms salted hash, write-time redaction with off-switch, no-`--yes` preview, whole-body secret scan, and frozen bundle/fingerprint contract. [opt-in telemetry spec](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/superpowers/specs/2026-11-08-opt-in-telemetry-and-ftue-hardening-design.md#L22) (§1.2) confirms default-off outbound reporting.
- **Version notes (§8):** [CHANGELOG.md](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/CHANGELOG.md#L18-L60) confirms `v0.39.1` Hetzner runner driver shipped (`#5464`, `synlynk swarm lease`) and `v0.40.0` shipped 2026-11-30 (Domain Pack v2). [dec-a741f92e](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/project-docs/decisions/2026-11-23-pacing-vs-accelerating-roadmap-infra-vel.md#L73-L101) (§4) confirms `v0.39.1` P0 restoration and `v0.40.1` Fly Dev Boost.
- **LIVE-35 (§9):** [LIVE-35 RCA](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/rca/2026-11-23-LIVE-35-native-session-cost-capture.md#L34-L58) (*Findings → Missing* #4, *Impact*) confirms historical native rows are `estimated_manual`.
- **Phase 0 (§9.1):** [release-tracks design](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/superpowers/specs/2026-12-04-release-tracks-candidate-selection-design.md#L123-L128) (*Phase 0*) confirms the common fail-closed publication boundary.
- **Cloudflare caveat (§14):** [cloudflare-fit](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/strategy/2026-12-02-cloudflare-fit.md#L14-L23) (§1–2, §5) and [platform-vision](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/superpowers/specs/2026-10-23-synlynk-com-platform-vision-design.md#L100-L110) (*Required Stack*) confirm AWS is locked (S3, CloudFront, Lambda, Aurora Serverless v2, Fargate, EFS) and Hetzner/Fly nodes are consistent.

**2. Contradictions / drops:** No substantive drops (`support_engineer.py` and `.45.0 native skills` remain). One minor tightening: `v0.41.0-A` says private `owner/repo` is "dropped," whereas `dec-049b4dbf` #4 says "show in preview and let the user drop it individually." The `entitlement` → `Plan / License Tier` rename is explicitly deferred.

**3. §9.1 consistency & 5×2 FTUE:** §9.1 aligns with §8/§9 except it omits §9's "offline-by-default pulls" gate from P0. Reconciling 5×2 FTUE as P1 (preview *content*) gated by P0 (*publication/safety gates*, including `dec-049b4dbf` before public preview announcement per §11) is sound.

**4. Proposed rules:** **Approve** offline-by-default pulls (preserving `2026-11-08` §1.2's local-first invariant). **Approve/execute** renumbering `-S`/`-A`/`-B` under `dec-0fbbe204` before treating §8 as a schedule.

**5. Position:** **Approve with minor changes** as the roadmap baseline: (a) add offline-by-default pulls explicitly to §9.1 P0, (b) soften `v0.41.0-A` to "user-droppable private `owner/repo`", and (c) execute the mechanical `entitlement` → `Plan / License Tier` rename and slot renumbering as follow-ups.

**Files read:** [draft-amendment.diff](file:///private/tmp/claude-501/-Users-nikhilsoman-dev-synlynk/9c48d081-4501-4e91-8d4c-366e61fe1b29/scratchpad/draft-amendment.diff), [2026-12-04-autonomous-product-os-roadmap-draft.md](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/feat+strategy+autonomous-tenets/docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md), and all 8 requested source files (with `CHANGELOG.md` and `2026-11-08` read only in the relevant sections). None skipped.

## Synthesis
**Synthesis of the three panel inputs**

All three reviewers return **approve with changes**. Most amended claims check out against their sources. The disagreements are narrow, and Codex's are the most specific.

**Verified as accurate:**
- Plan/License Tier resolves the `EntitlementTier` naming collision (platform-vision, naming-collisions section).
- AWS stays locked and Cloudflare is exploratory only (cloudflare-fit §§1, 5).
- v0.39.1 was restored as P0, and v0.40.1 is Fly Dev Boost (dec-a741f92e §4).
- v0.40.0 shipped 2026-11-30 as Domain Pack v2 (CHANGELOG).
- LIVE-35 historical native rows are `estimated_manual` (RCA).
- Release Tracks Phase 0 is a fail-closed publication boundary.

**Corrections required:**
1. **dec-049b4dbf intake.** All three flagged this, and Codex and Agy cite the same source point. The decision says to *show* the private `owner/repo` in the preview and let the user drop it. It does not say to drop it unconditionally, so the draft's "dropped" overstates it. Claude also noted that only the salted hash and write-time redaction are formal *conditions*. The off-switch and the public-permanence warning are recommendations. Codex says to restore the public-permanence warning, fingerprint normalization and preview, default-on recorder/no-create guard, and staged delivery details.
2. **5×2 FTUE placement.** Claude and Codex both found that "P1 content" does not reconcile with §8, where the 5×2 VM matrix is an explicit release gate. Agy accepted the P0/P1 split. I side with Claude and Codex. Make the matrix a **P0 publication acceptance criterion**. The FTUE implementation work can stay P1. Likewise, §9's org demonstration is a safety-gate item but sits in P1, so one of those two placements has to change.
3. **Intake ordering.** §8 places intake after FTUE, while §9.1 makes it a prerequisite to any public preview. State which one holds.
4. **Hetzner "shipped".** Agy and Codex confirm it through the CHANGELOG (#5464) and cloudflare-fit §2. Claude could not verify it. I treat it as confirmed, with a low-priority note to cite the PRs.
5. **Telemetry spec status.** The telemetry spec is draft and pending sign-off (§1.2). The amendment must not cite it as settled authority.
6. **Cloudflare caveat.** Codex says it is too broad, since §5 permits Tunnel, Access and Durable Objects without amending AWS. Narrow the wording.
7. **Offline-by-default pulls.** Agy says it is missing from the P0 list. Claude says signed-pack revocation checks may need an exception. Codex says "no egress beyond harnesses" conflicts with the GitHub-based user journey.

**Proposed rules:**
- **Offline-by-default pulls: approve with changes.** Define explicit sync consent and identifier handling. Allow necessary GitHub and package traffic. Add the revocation exception. Add it to P0.
- **Renumbering open decision: approve as an open item.** It must be resolved before §8 is read as a schedule. Replace version-shaped slot labels such as `-S`/`-A`/`-B` and `v0.40.1` until then. Raise the patch-rule conflict with a feature release at v0.40.1 as a separate decision.

**Minor tensions to note:** the `.45.0 native skills` slot is both "reconciled into Track S" and "re-slotted to v0.45+", and P0 puts the upgrade promise before the safety envelope with no reason given. Claude also could not verify the §8/§14 scheduling claims. The remaining two reviewers read the full draft, and neither raised an issue there.

**Files:** between them the reviewers read the diff and all eight requested sources. Claude read several only by grep, and I did not open any file myself.

Decision: **Approve with changes.** Accept the amended draft as the roadmap baseline once these are fixed:
1. Reword the v0.41.0-A intake item so the private `owner/repo` is shown in the preview and user-droppable. Split the formal conditions from the recommendations, and restore the public-permanence warning.
2. Make the 5×2 FTUE matrix a P0 publication acceptance criterion with implementation staying P1, and resolve the §8 vs §9.1 ordering of intake and the org demo.
3. Mark the telemetry spec as pending sign-off, and narrow the Cloudflare caveat.
4. Approve offline-by-default pulls, with consent, GitHub/package-traffic and revocation carve-outs, and add it to P0.
5. Approve the renumbering as an open decision to be settled before any schedule language, and track the v0.40.1 patch-rule conflict separately.

## Decision
Decision: **Approve with changes.** Accept the amended draft as the roadmap baseline once these are fixed:

> Signatures: see 2026-12-05-review-the-amendment-to-the-autonomous-p.json
