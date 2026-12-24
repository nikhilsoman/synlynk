<!-- generated - source of truth is state.db -->
---
decision_id: dec-1d961130
topic: "Owner direction: arc-25 Charter v3 must be redesigned as one part of a cohesive control plane that unifies the per-GOVERNS-stage workspace Studios, the continuous eval/measurement system, and the constitution. Mapping: measurement = built-in platform service on state.db for every workspace; improvement rules = Skills (Native Skill); authority and who acts = Agent Charters (TPM and MAINTAINER own the retrospective sweep); per-domain metrics and thresholds = Domain Packs with the v4 eval gate; when the loop fires = GOVERNS Stage Studios; observe-to-enforce promotion = human-gated autonomy L1-L3. First read docs/superpowers/specs/2026-11-24-charter-v3-schema-design.md, 2026-11-13-synlynk-constitution-charter-governance-design.md, 2026-12-16-continuous-eval-framework-design.md, 2026-10-18-governs-autonomy-control-plane-design.md, 2026-11-18-synlynk-native-skill-design.md, 2026-11-15-roadmap-studio-visual-proposal-ui-design.md and 2026-12-18-domain-pack-v4-grounding-graph-design.md. Question: what is the unified architecture, what is Charter v3's role in it, which pieces already exist, and what staged order of stories follows? Do not propose any code."
date: 2026-12-24
panel: [claude, agy, codex]
status: approved
---

## Topic
Owner direction: arc-25 Charter v3 must be redesigned as one part of a cohesive control plane that unifies the per-GOVERNS-stage workspace Studios, the continuous eval/measurement system, and the constitution. Mapping: measurement = built-in platform service on state.db for every workspace; improvement rules = Skills (Native Skill); authority and who acts = Agent Charters (TPM and MAINTAINER own the retrospective sweep); per-domain metrics and thresholds = Domain Packs with the v4 eval gate; when the loop fires = GOVERNS Stage Studios; observe-to-enforce promotion = human-gated autonomy L1-L3. First read docs/superpowers/specs/2026-11-24-charter-v3-schema-design.md, 2026-11-13-synlynk-constitution-charter-governance-design.md, 2026-12-16-continuous-eval-framework-design.md, 2026-10-18-governs-autonomy-control-plane-design.md, 2026-11-18-synlynk-native-skill-design.md, 2026-11-15-roadmap-studio-visual-proposal-ui-design.md and 2026-12-18-domain-pack-v4-grounding-graph-design.md. Question: what is the unified architecture, what is Charter v3's role in it, which pieces already exist, and what staged order of stories follows? Do not propose any code.

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Basis:** I read the opening sections of the Charter v3, continuous-eval and autonomy specs. I did not read the constitution, Native Skill, Roadmap Studio or Domain Pack v4 specs, so their pieces below come from your mapping and need checking.

**Unified architecture.** I'd call it a closed improvement loop, with one owner for each question:

- **Measure:** a platform service on `state.db`. The eval spec already defines it: `eval_stage_event`, `rsi_evaluations` and a metric-health grader.
- **Improve:** Skills (Native Skill) carry the improvement rules.
- **Authorize and act:** Agent Charters. TPM and MAINTAINER own the retrospective sweep.
- **Judge per domain:** Domain Packs hold metrics and thresholds, and the v4 eval gate applies them.
- **Trigger:** GOVERNS Stage Studios decide when the loop fires. Roadmap Studio is the first one.
- **Promote:** the human-gated L1–L3 autonomy ladder moves things from observe to enforce.
- **Constitution:** it constrains all of the above and does not take part in the loop.

**Charter v3's role.** It is the authority and binding layer. It should not be a standalone product, which means Charter v3 should do three things:

1. Declare which loop duties a role owns. For example, TPM and MAINTAINER own the sweep.
2. Declare which Skills and which eval or Domain Pack gates that role is bound by. The v3 `constitution_binding` and `governance.evidence_contracts` blocks are the hook for this.
3. Declare the role's autonomy ceiling. Today that is `sfia_mapping.autonomy_level`.

Harness choice stays out of charters, per the 2026-10-04 policy. The spec already calls for removing the hardcoded `harness_bindings`.

**What exists.**

- Charter v3 schema: proposed only. It is not approved, and three live charter shapes still exist.
- Eval framework: designed but unapproved. The writers for `rsi_evaluations` and `job_lifecycle_event` have never fired, so both tables have 0 rows. `pr_review_cycles` is effectively empty.
- Autonomy: `autonomy.py` L1–L3 and `promote_agent_autonomy(authorized_by="human")` exist.
- Evidence tables: `policy_gate_events`, `review_attempts` and `capability_ratings` exist.
- Roadmap Studio, Native Skill and Domain Pack v4: unverified by me.

**Staged order.**

1. Make measurement trustworthy. Fix the dead writers and the empty `pr_review_cycles`, then ship the metric-health grader. Every later stage depends on this.
2. Eval Phase 1: the trace layer and promotion evidence, observe-only.
3. Charter v3 foundation: the schema, a migration of the 11 roles, and removing the rogue `harness_bindings` and the dead Markdown validator.
4. Add the loop-ownership and gate-binding fields to Charter v3. That needs a short unified control-plane spec, which doesn't exist yet.
5. Skills as improvement rules, with Domain Pack v4 gates reading the same measurement service.
6. Wire the Stage Studios as triggers, starting with Roadmap Studio.
7. Run the retrospective sweep under the TPM and MAINTAINER charters, in observe mode first. Human-gated promotion moves each gate to enforce.

**Position:** Make Charter v3 the authority layer of one control plane. Sequence measurement first, because the eval tables are empty today and a charter that binds role duties to unreliable metrics would give false assurance. Before any code, write one unifying spec, which should be the control-plane spec this panel feeds. Charter v3 should not be approved or built as a standalone schema until that spec exists.

### agy
[model=default; version=1.6.3]

### Unified Control-Plane Architecture

The seven specs converge on a single, decoupled **control plane** with six non-overlapping layers:

1. **Measurement (`state.db` platform service):** The Continuous Eval Framework joins existing telemetry (`T_trk`) and verification (`V_har`) into a rebuilt stage-event trace, change annotations, and pure-function graders (`dwell`, `loops`, `autonomy`, `gate_quality`, `role_yield`, `status_fidelity`, `metric_health`).
2. **Improvement rules (Native Skill):** A single canonical skill tree (`skills/synlynk/`) delivers ceremonies and synlynk SOPs once across all harnesses, replacing duplicated markdown rules.
3. **Authority & actors (Agent Charters v3.0):** Charters declare *who* may act, their `identity`, `governance` (tools/credentials/evidence), typed `coordination.handoffs[]`, `requirements` (never hardcoded harness bindings), and structural `constitution_binding`. `TPM` and `MAINTAINER` own the retrospective sweep over eval findings.
4. **Domain metrics & thresholds (Domain Pack v4):** Graph-first grounding packs supply per-domain/per-stage nodes, citations, tools, and the blind A/B + retrieval eval gate.
5. **Loop cadence (GOVERNS Stage Studios):** Visual studios (e.g., Roadmap Studio, Agent Studio) act as thin human-facing surfaces over `state.db` proposals and charter schemas, triggering loops without creating parallel sources of truth.
6. **Promotion gate (Human-gated L1–L3 autonomy):** Evals recommend `promote`/`hold`/`demote`; the non-self-interested ledger records outcomes; flipping `observe` → `enforce` or promoting autonomy remains a human act.

### Charter v3's Role

Charter v3 is the **contractual authority spine**, not the measurement engine, router, or skill store. It binds each role's actions (`sop`, `handoffs[]`, high-risk `tools[]`) to constitutional laws (`law_refs[]` + `evidence_ref` attributed to `identity.app_ref`), hands off routing to `LiveQueryRouter` via `requirements`, and stays extraction-ready with zero `synlynk`-package imports in its core schema.

### What Already Exists

- **Constitution:** Four laws (`law-0`–`law-3`) already enforced in `synlynk/tpm_sweep.py` (`evaluate_asimov_invariants()`).
- **Eval substrate:** `daemon_jobs`, `job_terminal_decision`, `policy_gate_events`, `flow_control_events`, `review_attempts`, `capability_ratings`, `rsi_evaluations`, and `autonomy.py` (L1–L3, human-gated promotion). Note: `rsi_evaluations` and `job_lifecycle_event` have writers but 0 production rows, and `pr_review_cycles` is nearly empty.
- **Studios & sweeps:** `tpm_sweep.py` proposal/comment grammar, Roadmap Studio design, and Agent Studio phase 1.
- **Charters:** 7 v1 JSON charters, 2 v2.0 SFIA charters (`tpm`, `wingman`), and `charter_schema.py` (currently validating an unused Markdown format).

### Staged Order of Stories

1. **Foundation & Truth:** Land Charter v3.0 schema core + deterministic migration + delete `harness_bindings` and dead Markdown validation; concurrently fix `metric_health` / empty-writer gaps and Domain Pack v4 schema (`G0`–`G1`).
2. **Measurement & Grounding:** Ship `eval_stage_event`, change annotations, Phase-1 graders, and `eval promotion` report; ship Domain Pack `pack query` and eval gate (`G2`–`G4`).
3. **Convergence:** Bind `TPM`/`MAINTAINER` retrospective sweeps to `eval_finding` and `rsi_evaluations`, regenerate Agent Studio from Charter v3 JSON Schema, and wire Native Skill pointers so harness instructions cite the same laws.
4. **Enforce:** Only after 14-day mature evidence floors are met, bring individual gates, sweeps, and `constitution_gate.py` before the human owner for `observe` → `enforce` promotion.

### Position

**Approve the redesign direction.** arc-25 should treat Charter v3 strictly as the declarative authority and constitutional-binding spine inside this six-layer control plane—leaving measurement on `state.db`, improvement rules in Native Skill, domain thresholds in Domain Pack v4, triggers in Stage Studios, and every `observe` → `enforce` flip behind human-gated L1–L3 autonomy. Do not expand Charter v3 into a runtime, router, or eval store, and do not flip any gate to `enforce` until Phase-1 graders report mature, non-empty evidence.

### codex
[model=default; version=codex-cli 0.179.0]

Synlynk should have one control plane per workspace. The constitution defines the invariants and reserves promotion authority for humans. The GOVERNS Stage Studios define when the improvement loop fires and surface its evidence and proposals. A built-in measurement service uses the workspace’s `state.db` to turn trajectories, gate verdicts, costs, and outcomes into independent evidence. Native Skills define how to diagnose, propose, probe, compare, and revert improvements. Domain Packs supply domain-specific metrics and thresholds. The v4 gate qualifies a particular pack revision for activation, while continuous eval measures what happens in operation.

Charter v3 is the versioned authority contract. It identifies the accountable principal, binds delegated scope and handoffs to constitutional laws and audit evidence, and assigns retrospective sweeps to TPM and MAINTAINER. Agent Studio is the authoring surface. Harness selection remains empirical. L1 observes and proposes, L2 permits action after the human gate, and L3 permits bounded autonomous action subject to reserved approvals. Eval can recommend hold, promote, or demote.

The checkout already contains constitution checks and a charter adapter, Charter v3 schema and migration components, the Agent Studio phase-one editor documented in the spec, Roadmap and Release Studio surfaces, Native Skills, TPM and MAINTAINER sweep paths, and the L1–L3 ladder. Continuous eval can reuse Sentinel, the RSI ledger, and existing telemetry and verdicts. Domain Pack v4 query, evaluation, and activation components also exist. These are foundations for the unified loop, whose end-to-end operation remains to be demonstrated.

I recommend **rechartering arc-25 around demonstrated control-plane integration**, in four story groups:

1. Ratify the shared authority, evidence, and stage-trigger contracts. Reconcile Charter v3 migration and Agent Studio against them.
2. Establish advisory measurement in every workspace. In parallel, qualify one Domain Pack revision through the v4 gate.
3. Pilot one Sustain retrospective with TPM and MAINTAINER, using Native Skills and the existing proposal protocol. Trace one approved improvement back through GOVERNS and measure its outcome.
4. Extend the pattern to other Studios. Promote a bounded action only after mature evidence, independent review, and explicit human approval.

## Synthesis
## Synthesis

**Where the three inputs agree**
- Charter v3 is the authority and binding layer of the control plane. It is not a measurement engine, router, skill store or eval store.
- Charters bind roles to laws, evidence and handoffs, and TPM and MAINTAINER own the retrospective sweep. Harness choice stays out of charters and stays empirical.
- Measurement is a `state.db` platform service. Skills hold the improvement rules. Domain Packs with the v4 gate hold per-domain thresholds. Stage Studios decide when the loop fires. The constitution constrains the loop and does not take part in it.
- Every observe-to-enforce flip stays a human-gated L1–L3 promotion. Eval can only recommend promote, hold or demote.

**Where they differ**
- **Sequencing:**
  - Claude puts measurement first, because the eval tables are empty.
  - Agy runs the Charter v3 foundation and the measurement fixes together.
  - Codex starts by ratifying shared contracts.
  - I resolve this by taking the unifying contract spec first, with measurement repair running in parallel from day one. Charter v3 gets no loop-ownership fields until the spec exists.
- **What exists:**
  - Codex describes the Charter v3 schema, migration and the Roadmap, Skill and Domain Pack v4 pieces as already in the checkout.
  - Claude says Charter v3 is only proposed and not approved.
  - Agy says the real charter shapes are mixed, and that the Markdown validator checks a format nothing uses.
  - I could not reconcile these from the panel text alone, so the first story must audit the checkout against these claims.
- **Evidence gaps:**
  - Claude and Agy both report that `rsi_evaluations` and `job_lifecycle_event` have 0 production rows, and that `pr_review_cycles` is nearly empty. Codex treats Sentinel, the RSI ledger and telemetry as reusable. Both can be true, since reusable infrastructure can still have no data in it.
  - Claude did not read the constitution, Native Skill, Roadmap Studio or Domain Pack v4 specs, so I treat its claims about those pieces as unverified.

**Unified architecture:** one control plane per workspace, with six layers and one owner per question.

| Question | Owner |
|---|---|
| What is true? | Measurement service on `state.db` |
| How to improve? | Native Skills |
| Who may act? | Charter v3 (TPM and MAINTAINER own the sweep) |
| What counts as good in this domain? | Domain Pack v4 gate |
| When does the loop fire? | GOVERNS Stage Studios |
| What may be enforced? | Human-gated L1–L3 autonomy |

**Staged story order** (these are stories to write, not code):
1. **Reconcile and ratify.**
   - Audit what actually exists against the three inputs.
   - Write the single control-plane contract spec covering authority, evidence and stage-trigger contracts.
   - Get owner sign-off on it before any stage 3 work starts.
2. **Make measurement trustworthy (observe-only).**
   - Fix the dead writers and the empty `pr_review_cycles`.
   - Ship the metric-health grader, the trace layer and the promotion evidence report.
   - In parallel, qualify one Domain Pack revision through the v4 gate.
3. **Charter v3 foundation.**
   - Approve the schema and migrate the existing charter shapes.
   - Remove `harness_bindings` and the dead Markdown validator.
   - Reconcile Agent Studio against the schema.
   - Add the loop-ownership and gate-binding fields only once stage 1 has landed.
4. **Pilot one retrospective.**
   - Run a single Sustain retrospective with TPM and MAINTAINER, using Native Skills and the existing proposal protocol.
   - Trace one approved improvement through GOVERNS to its measured outcome.
5. **Generalize and promote.** Extend the pattern to the other Studios. Bring individual gates to the owner for enforce-promotion only after the evidence is mature, a non-author review has happened and the owner has explicitly approved.

Decision: Approve rechartering arc-25 as the authority layer of one unified control plane. Charter v3 stays a declarative contract, with no runtime, router or eval store. Order the work so that a reconcile-and-ratify control-plane spec comes first, and measurement repair runs alongside it from the start. Charter v3 is neither approved nor extended with loop-ownership fields until that spec is signed off. No gate flips from observe to enforce until measurement shows mature, non-empty evidence, a non-author review has happened and the owner has approved the promotion. The first story is an audit that settles the conflicting claims about what already exists.

## Decision
Decision: Approve rechartering arc-25 as the authority layer of one unified control plane. Charter v3 stays a declarative contract, with no runtime, router or eval store. Order the work so that a reconcile-and-ratify control-plane spec comes first, and measurement repair runs alongside it from the start. Charter v3 is neither approved nor extended with loop-ownership fields until that spec is signed off. No gate flips from observe to enforce until measurement shows mature, non-empty evidence, a non-author review has happened and the owner has approved the promotion. The first story is an audit that settles the conflicting claims about what already exists.

> Signatures: see 2026-12-24-owner-direction-arc-25-charter-v3-must-b.json
