<!-- generated - source of truth is state.db -->
---
decision_id: dec-c78d95ab
topic: "Synlynk Multi-Layer Pack Architecture: Industry-Core Packs, Domain Packs, Infra Provider Packs (AWS/GCP/Cloudflare/OnPrem), and Business Tool Packs across Self-Hosted (Personal/Team/Enterprise) and Synlynk.com Managed Autonomous Projects (MAPs)."
date: 2026-11-30
panel: [codex, claude]
status: approved
---

## Topic
Synlynk Multi-Layer Pack Architecture: Industry-Core Packs, Domain Packs, Infra Provider Packs (AWS/GCP/Cloudflare/OnPrem), and Business Tool Packs across Self-Hosted (Personal/Team/Enterprise) and Synlynk.com Managed Autonomous Projects (MAPs).

## Panel Inputs

### codex
[model=default; version=codex-cli 0.172.0]

A multi-layer architecture is the right direction, provided packs compose through narrow, versioned contracts rather than inheritance or arbitrary cross-references. The core should remain small: Synlynk orchestration primitives, policy, identity, observability, secrets boundaries, and a stable pack resolver. Above it, industry-core packs express durable concepts shared within a vertical; domain packs own specialist workflows and terminology; infrastructure-provider packs translate deployment capabilities and constraints; and business-tool packs expose integrations as adapters.

The decisive design rule is orthogonality. “AWS,” “GCP,” “Cloudflare,” and “on-prem” are deployment overlays, not separate versions of every domain pack. Likewise, personal, team, enterprise, and managed MAP operation are tenancy/governance profiles. A domain pack should request capabilities—object storage, queues, identity, GPU, private networking, audit retention—then a selected provider profile satisfies them. This avoids a combinatorial pack explosion while allowing a project to move from a self-hosted personal installation to enterprise on-prem or a managed MAP without rewriting its domain model.

Each pack needs a typed manifest declaring capabilities provided and required, permissions, supported deployment profiles, compatibility/version ranges, data residency constraints, cost signals, and an explicit prompt-slice budget. Business-tool packs should be least-privilege adapters with credential references rather than embedded secrets. MAPs additionally need organization-level policy enforcement: approved pack registries, signed artifacts, audit trails, tenant isolation, budget ceilings, human escalation paths, and a clear distinction between autonomous proposal, authorized execution, and irreversible action.

Composition should inject only relevant interface nodes and task guidance, never entire dependency trees. Shared concepts belong in compact capability fragments (for example, `media_core`), while domain-specific internals remain private. Provider and tool integrations should be independently upgradable, integrity-validated, and disabled safely when unavailable. Default autonomous adoption should be evidence-gated through controlled measurements of review cycles, reliability, latency, and cost.

My position: adopt the layered pack architecture, with Synlynk Core plus industry/domain packs as the semantic model, provider packs as capability overlays, and business tools as least-privilege adapters. Support self-hosted and MAPs through governance profiles—not forked pack ecosystems—and phase rollout behind signed manifests, compatibility checks, strict context budgets, and measurable operational benefit.

### claude
[model=sonnet; version=2.1.332 (Claude Code)]

**Analysis**

The four layers (industry-core, domain, infra-provider, business-tool) are really two different axes, and conflating them is the main architectural risk.

- **Knowledge axis** (industry-core → domain): *what* is being built and which heuristics, tri-graph schemas and prompt slices apply. This is what the existing domain-pack work (schema v2.1, multi-domain composition) already models.
- **Capability axis** (infra provider, business tool): *where and with what* work executes. These are adapters with credentials, side effects and a trust boundary. They behave much more like the existing role and harness split than like knowledge packs.

**Key tensions**

1. **Composition and precedence.** A project will stack packs, for example fintech core + payments domain + AWS + Stripe + Jira. Without a deterministic resolution order (core < domain < infra < tool < project override) and explicit conflict reporting, prompt slices collide. The hard token ceiling already shipped makes this concrete, because every pack competes for the same budget.
2. **Trust asymmetry.** Knowledge packs are inert data and can be validated by schema. Infra and tool packs carry credentials and mutating actions, so they need declared permissions, the existing run:shell-style grants and an audited execution path. They should not share a loader or signing tier with knowledge packs.
3. **Self-hosted vs. MAP.** Self-hosted tiers (Personal/Team/Enterprise) differ mainly in who controls the pack registry and its signing. MAPs are the odd case: the platform picks packs on the user's behalf and runs them unattended. That makes pack provenance, version pinning and cost attribution mandatory there, and optional locally.
4. **Provider packs multiply fast.** AWS, GCP, Cloudflare and on-prem each need separate maintenance. Defining a thin provider-neutral interface (provision, deploy, secrets, observe) that packs implement keeps the layer from turning into four forks.

**Risks of going wide now**

The roadmap-drift and GOVERNS gates assume goals link to approved decisions. Four layers across two deployment models is a large surface. Shipping all of it at once, with only one harness account's worth of cross-review, would outrun the measurement the policy requires.

**Recommendation**

Adopt a two-axis model with one shared manifest format. Knowledge packs (industry-core, domain) are data-only and composable. Capability packs (infra, business-tool) are permissioned adapters behind a provider-neutral contract. Both carry a version, provenance and token-budget declaration.

Sequence the work as follows:
1. Finish knowledge-pack composition with deterministic precedence.
2. Ship one infra pack (AWS, since it has the most precedent) and one tool pack (GitHub or Jira) to validate the capability contract.
3. Make MAPs consume only signed, version-pinned packs from a curated registry.
4. Defer GCP, Cloudflare and on-prem until the AWS contract has survived real use.

**Position:** Build the multi-layer architecture, but as two axes with different trust models, not four peer layers. Ship knowledge-pack composition first, and validate the capability contract with a single infra pack and a single tool pack before widening.

## Synthesis
The architecture should be organized along two independent axes:

- Knowledge packs: industry-core and domain packs define the project’s semantic model, terminology, schemas, heuristics, and bounded prompt guidance. They are inert, composable, and governed by deterministic precedence.
- Capability packs: infrastructure-provider and business-tool packs supply execution environments and integrations. They are permissioned adapters that sit behind stable provider-neutral interfaces and stricter trust boundaries.

Synlynk Core should stay small and stable: orchestration primitives, policy, identity, observability, secrets boundaries, a pack resolver, and capability contracts. Domain packs should request abstract capabilities such as object storage, queues, identity, GPUs, private networking, audit retention, or deployment—not name AWS, GCP, or on-prem directly. Provider packs satisfy those requests; business-tool packs expose narrowly scoped integrations using credential references rather than embedded secrets.

Use one typed manifest format across pack types, with versioning, provenance, compatibility ranges, capabilities provided and required, deployment-profile support, data-residency constraints, cost signals, and explicit context-budget declarations. However, knowledge and capability packs must have different validation and signing tiers: knowledge packs are schema-validated data, while capability packs require permission grants, audited execution paths, safe disablement, integrity validation, and least-privilege credentials.

Personal, Team, Enterprise, and managed MAPs should be governance profiles rather than separate pack ecosystems. The profiles determine registry control, signing requirements, audit depth, tenant isolation, version pinning, cost ceilings, and escalation rules. MAPs require the strongest controls: curated signed registries, organization policy enforcement, explicit separation between proposal and authorized execution, audit trails, and safeguards for irreversible actions.

Composition must be deterministic and context-bounded, for example: Core → industry-core → domain → capability overlays → project override. Conflicts should be explicit rather than silently merged, and only relevant interface fragments should enter prompts. Dependencies and provider/tool internals remain private, preventing context-budget exhaustion and cross-pack leakage.

Roll out incrementally: finish deterministic knowledge-pack composition first; validate the capability contract with one provider pack (AWS) and one business-tool pack (GitHub or Jira); restrict MAPs initially to signed, pinned packs from a curated registry; then expand to GCP, Cloudflare, and on-prem only after operational evidence shows reliable review cycles, acceptable latency, cost, and safety.

Decision: Adopt the multi-layer pack architecture as a two-axis model: industry-core and domain packs form the composable semantic layer, while infrastructure-provider and business-tool packs are permissioned capability adapters. Support self-hosted tiers and managed MAPs through governance profiles rather than forked ecosystems, and phase delivery behind signed manifests, deterministic resolution, strict context budgets, capability contracts, and evidence-gated autonomous adoption.

## Decision
Decision: Adopt the multi-layer pack architecture as a two-axis model: industry-core and domain packs form the composable semantic layer, while infrastructure-provider and business-tool packs are permissioned capability adapters. Support self-hosted tiers and managed MAPs through governance profiles rather than forked ecosystems, and phase delivery behind signed manifests, deterministic resolution, strict context budgets, capability contracts, and evidence-gated autonomous adoption.

> Signatures: see 2026-11-30-synlynk-multi-layer-pack-architecture-in.json
