# Strategic Architecture: Synlynk Multi-Layer Packs, Managed Autonomous Projects (MAPs), & Core Boundaries

**Status:** Open / Active Long-Term Strategy  
**Date:** 2026-11-30  
**Authors:** Conductor & Agent Fleet (Claude, Codex, Agy, Grok)  
**Associated Decisions:**
- [2026-11-29-domain-pack-schema-v2-1-extending-domain](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-29-domain-pack-schema-v2-1-extending-domain.md)
- [2026-11-29-domain-pack-schema-v2-1-addition-ingesti](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-29-domain-pack-schema-v2-1-addition-ingesti.md)
- [2026-11-30-multi-domain-pack-interoperability-compo](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-30-multi-domain-pack-interoperability-compo.md)
- [2026-11-30-synlynk-multi-layer-pack-architecture-in](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-30-synlynk-multi-layer-pack-architecture-in.md)
**Tracking Goals:**
- **Area A (Managed Service / MAPs):** `goal-256d17d6` (*Synlynk.com Managed Autonomous Projects & Hosted Swarms*)
- **Area B (Multi-Layer Packs):** `goal-pack-taxonomy` (*Industry-Core, Domain, Provider, and Tool Pack Framework*)
- **Area C (Core Architecture & Boundaries):** `goal-core-boundary` (*Synlynk Core Micro-Orchestrator, Abstract Capability Contracts & Token Budgets*)

---

## 1. Executive Summary & Strategic Intent

Following the release of **v0.40.0 (Domain Pack Framework v2.0 & Tri-Graph Architecture)**, Synlynk has expanded beyond simple code-heuristic injection into a true **two-axis platform architecture**:

1. **The Semantic Axis (Knowledge Packs):** Inert, structured domain priors (`industry_core` and `domain` packs) that supply ontologies, standards, competencies, and bounded prompt sub-slices ($\le 1,500$ tokens).
2. **The Execution Axis (Capability Packs):** Permissioned runtime adapters (`infra_provider` and `business_tool` packs) that fulfill abstract capability contracts (clouds, GPUs, storage, SaaS APIs) via sandboxed MCPs, skills, and CLIs.

This architecture cleanly delineates **Synlynk Core** from domain extensions, and models deployment targets as governance profiles across **Self-Hosted Workspaces** (Personal, Team, Enterprise) and the **Synlynk.com Managed Autonomous Projects (MAPs)** commercial cloud tier.

```mermaid
flowchart TD
    subgraph Axis1["1. Semantic Knowledge Packs (Declarative)"]
        IC["Industry Core Pack<br/>(e.g., media_core, biopharma_core)"]
        DP1["Domain Pack: broadcast_ott_video"]
        DP2["Domain Pack: video_editing_nle"]
        IC --> DP1
        IC --> DP2
    end

    subgraph Core["Synlynk Core Orchestration Engine"]
        Orch["Policy Engine & Merge Authority (policy.json)<br/>Tri-Graph Compiler (domaingraph.py)<br/>Context Pack Token Ceiling (<= 1500 Tokens)<br/>Agent Studio & Roadmap Studio (state.db)"]
    end

    subgraph Axis2["2. Capability & Infrastructure Packs (Adapters)"]
        IP["Infra Provider Packs<br/>(AWS, GCP, Cloudflare, OnPrem / Slurm)"]
        BP["Business Tool Packs<br/>(MixPanel, HubSpot, Jira, GitHub)"]
    end

    subgraph Deploy["Governance & Deployment Profiles"]
        SH["Self-Hosted Workspaces<br/>(Personal, Team, Enterprise)"]
        MAP["Synlynk.com MAPs<br/>(Managed Autonomous Projects Tier)"]
    end

    Axis1 -->|Semantic Guidance| Core
    Axis2 -->|Abstract Capabilities| Core
    Core --> SH
    Core --> MAP
```

---

## 2. Area A: Synlynk.com Managed Autonomous Projects (MAPs)

**Tracking Goal:** `goal-256d17d6`  
*Intent: Platform vision expansion into a managed autonomous service tier operating fleets, swarms, and projects on behalf of enterprises and founders.*

### Core Principles of the MAPs Tier
* **Governance Profiles, Not Forked Code:** Personal, Team, Enterprise, and MAPs are runtime governance profiles over the identical Synlynk engine.
* **Hard Multi-Tenant Isolation:** Zero shared memory, isolated git worktrees, ephemeral micro-VM execution (via Fly Dev Boost / Hetzner runners), and strict network sandboxing.
* **Curated & Cryptographically Signed Registry:** MAPs only execute signed, version-pinned packs from Synlynk's official registry. Community or untested third-party packs are prohibited on production swarms.
* **Irreversible Action Separation:** In MAPs, autonomous agents can propose, implement, test, and package release candidates; however, destructive infrastructure changes or live customer production merges require cryptographic tenant authorization.
* **FinOps & Wallet Governance:** Multi-tenant billing, token spend caps, per-task margins, and hard budget circuit-breakers (extending `goal-9897a44d`).

---

## 3. Area B: Multi-Layer Pack Taxonomy (Semantic & Capability Shaped)

**Tracking Goal:** `goal-pack-taxonomy`  
*Intent: Establish an open, composable standard for domain intelligence and external capability integrations.*

### The 4 Pack Types
1. **`industry_core` (Semantic Axis):**
   * Foundational domain constants shared across an entire industry without workflow bias.
   * *Example:* `media_core.json` defines SMPTE drop-frame math, standard broadcast frame rates (23.976 to 60fps), color matrix spaces (BT.709, BT.2020, ACES), and EIDR asset IDs.
2. **`domain` (Semantic Axis):**
   * Specific functional workflows, pipelines, rules, and task verification oracles.
   * *Examples:* 
     * `broadcast_ott_video.json`: Closed-GOP alignment, CMAF chunked packaging, SCTE-35 dynamic ad insertion, and multimodal video reasoning.
     * `video_editing_nle.json`: Timeline sequences, rough cuts, ripple edits, OTIO markers, proxy-to-mezzanine conform.
3. **`infra_provider` (Capability Axis):**
   * Adapters that satisfy abstract compute, storage, and networking needs without hardcoding vendors into domain code.
   * *Examples:* `infra-aws` (S3, EC2 G5/L4, MediaConvert), `infra-gcp` (GCS, Vertex AI), `infra-onprem` (MinIO, PCIe GPUs, Slurm).
4. **`business_tool` (Capability Axis):**
   * Lightweight pointers to SaaS, CRM, analytics, and project tracking APIs via MCPs or skills.
   * *Examples:* `tool-mixpanel`, `tool-hubspot`, `tool-jira`.
   * *Security Invariant:* Credential references only (`env_var` or vault paths); zero embedded secrets.

### Multi-Domain Pack Interoperability
* **Composition Boundary:** Adjacent domain packs (e.g., `video_editing_nle` and `broadcast_ott_video`) compose strictly via typed standard interfaces (e.g., **OpenTimelineIO / OTIO**, SMPTE timecodes).
* **Interface-Only Slices:** When an editor agent runs, it receives only editorial rules; delivery and encoding rules are not injected into prompt context.
* **Token Budget Guarantee:** Total composed prompt context remains strictly bounded by the $\le 1,500$ token ceiling.

---

## 4. Area C: Synlynk Core Architecture & Boundary Protection

**Tracking Goal:** `goal-core-boundary`  
*Intent: Keep Synlynk Core lean, unpolluted by domain or vendor specifics, and focused on robust orchestration.*

### Strict Architectural Boundaries
* **The Zero-Domain Core Invariant:** Synlynk Core contains **zero** video codecs, healthcare vocabularies, or cloud SDKs.
* **Core Responsibilities:**
  * **Abstract Capability Broker:** Mediates between domain pack requests (e.g., `requires: "blob_storage"`) and provider pack fulfillment (e.g., `provides: "s3"`).
  * **Policy & Merge Authority:** Enforces non-author review gates, GOVERNS goal linkages, and branch protections (`synlynk/policy.json`).
  * **Deterministic Tri-Graph Compiler:** Compiles workspace code ASTs, documentation nodes, and domain packs into `.synlynk/domaingraph.json`.
  * **Presentation Services:** Powers Agent Studio and Roadmap Studio over SQLite `state.db` without hardcoding domain assumptions.

---

## 5. Implementation Roadmap & Milestones

```mermaid
flowchart LR
    M1["Milestone 1: Multi-Layer Schema v2.1<br/>- Typed Manifests<br/>- Abstract Capability Contracts"] --> M2["Milestone 2: Inaugural M&E Suite<br/>- media_core<br/>- broadcast_ott_video<br/>- video_editing_nle"]
    M2 --> M3["Milestone 3: Provider & Tool Layer<br/>- infra-aws pointer<br/>- MCP permission gating"]
    M3 --> M4["Milestone 4: MAPs Governance Pilot<br/>- Curated Signed Registry<br/>- Ephemeral Burst Runners"]
```

1. **Phase 1 (Schema & Engine):** Update `synlynk/domain_pack_schema.py` to validate `industry_core`, `domain`, `infra_provider`, and `business_tool` manifests.
2. **Phase 2 (M&E Reference Suite):** Ship `media_core.json`, `broadcast_ott_video.json`, and `video_editing_nle.json` with OTIO cross-indexing.
3. **Phase 3 (Capabilities & Discovery):** Implement `synlynk domain install <pack>` and automatic provider detection during `synlynk scan`.
4. **Phase 4 (MAPs Readiness):** Formalize the cryptographically signed registry and multi-tenant isolation profile.
