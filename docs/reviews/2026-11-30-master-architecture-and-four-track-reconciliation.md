# Strategic Review: Synlynk Master Roadmap Architecture & Four-Track Foundation (Levels 1–3)

**Document ID:** `rev-2026-11-30-master-architecture`  
**Date:** 2026-11-30  
**Status:** Approved Reference  
**Scope:** Comprehensive reconciliation of 19 strategy documents, 120 decide panel decisions, 349 specs, and 151 goals / 2,658 stories in `state.db`.

---

## 1. Executive Summary

Following the release of **v0.40.0 (Domain Pack Framework v2.0 & Tri-Graph Architecture)**, Synlynk has consolidated its entire operational history and forward roadmap into **Four Master Tracks**. 

This document serves as the permanent, authoritative reference mapping all historical capabilities, living decisions, in-flight work, and forward roadmap arcs across three levels of depth:
- **Level 1:** The Four Master Tracks.
- **Level 2:** Architectural Subsystems & Feature Clusters.
- **Level 3:** Constituent Capabilities, Deliverables, State, and Canonical Goal Linkages.

```mermaid
flowchart TD
    subgraph T1["Track 1: Intent-Based Product Development (IBPD & PMEO)"]
        direction TB
        T1_1["1.1 Intent Capture & Decomposition (IB-PMEO)"]
        T1_2["1.2 Autonomous Products at Large (rxcc, vdowrx, hitchcock)"]
        T1_3["1.3 Multi-Modal Autonomy Dial & Background Daemons"]
    end

    subgraph T2["Track 2: Workspace Agents, Charters & Edition Boundaries"]
        direction TB
        T2_1["2.1 SFIA Role Charters v3.0 & Invariants"]
        T2_2["2.2 The 5 Canonical Roles (PM, Architect, TPM, Dev, QA)"]
        T2_3["2.3 Edition Dial: Personal (Wingman) vs Team vs Enterprise"]
    end

    subgraph T3["Track 3: Multi-Layer Context Packs & Knowledge Mesh"]
        direction TB
        T3_1["3.1 AST Knowledge Graph & Sub-3k Token Ceiling"]
        T3_2["3.2 Multi-Layer Packs (Industry-Core, Domain, Provider, Tool)"]
        T3_3["3.3 Tri-Graph Compilation & Dynamic Context Assembler"]
    end

    subgraph T4["Track 4: Autonomous Delivery Ladder & Synlynk.com MAPs"]
        direction TB
        T4_1["4.1 Commercial Trust Ladder (Tiers 1, 2, 3)"]
        T4_2["4.2 Synlynk.com MAPs (Managed Service & Ephemeral Swarms)"]
        T4_3["4.3 Control Planes (Curses TUI, Vizor HUD, Async GitHub)"]
    end

    T1 --> T2
    T2 --> T3
    T3 --> T4
```

---

## 2. Track 1: Intent-Based Product Development (IBPD) & Autonomous Operations

*The paradigm shift from mechanical ticket execution to captured human intent transformed into governed, verified outcomes.*

### 1.1 Intent Capture, Classification & Decomposition (`IB-PMEO`)
* **Core Concept:** Capturing natural language intent and passing it through a 3-axis taxonomy (Functional Ownership $\times$ Activity Blocks $\times$ Archetype Allocation) into governed execution.
* **Constituents & State:**
  * **Intent Capture Engine:** Spec `2026-11-13-intent-based-engineering-and-roadmap-drift-governance-design.md` `[SHIPPED]`. Ingests spoken/typed intent and maps to GOVERNS goals.
  * **IB-PMEO Pass 1 & Pass 2:** Specs `2026-11-14-ib-pmeo-activity-taxonomy` & `2026-11-14-ib-pmeo-pass2-generalized-intent-pipeline` (`story-issue-5259`, `story-issue-5260`) `[IN PROGRESS]`. Standardizes activity blocks across engineering, architecture, and PM.
  * **Dynamic Proposal Studio:** `synlynk/maintainer_proposals.py` `[SHIPPED in v0.39.6]`. Synthesizes intent into multi-source proposal lanes with live interactive status cards.
  * **Proposal Execution Continuity Invariant:** Decision `2026-11-29` and PR #5582 / #5583 `[SHIPPED]`. Eliminates conversational turn-taking: operator `/approve` comments on GitHub or Vizor immediately auto-promote and dispatch.

### 1.2 Autonomous Products at Large (The Target Fleet)
* **Core Concept:** Proving Synlynk’s capability by delegating continuous, autonomous engineering to three distinct founder-owned product codebases.
* **Constituents & State:**
  * **`rxcc` (Clinical Research / Biopharma):** Spec `2026-11-14-rxcc-autonomy-pass1-design.md` under `phase-goal-75CE74B9` `[PLANNED for v0.41.0]`. Autonomous clinical trial data validation and regulatory audit pipeline.
  * **`vdowrx` / `cc-videoreframing` (Media & Video):** Spec `2026-11-14-cc-videoreframing-ops-autonomy-pass1-design.md` under `phase-goal-721333D7` `[PLANNED for v0.41.0]`. Autonomous horizontal-to-vertical AI video reframing and saliency processing.
  * **`hitchcock` (Creative Media Production):** Specs `2026-11-14-hitchcock-agent-staffed-creative-roles-design.md` and `hitchcock-business-ops-layer` under `phase-goal-5D639C7A` `[PLANNED for v0.41.0]`. Creative script-to-storyboard generation and production business ops.

### 1.3 Multi-Modal Autonomy Dial & Autonomous Daemons
* **Core Concept:** A calibrated slider (Levels 0–5) governing how much autonomy the daemon exercises over backlog ingestion, sprint planning, and dispatching.
* **Constituents & State:**
  * **The Autonomy Dial Framework:** Decision `dec-7a2b0e91` & `goal-cb4e9769` `[SHIPPED]`. Classifies Driver $\times$ Operating Boundary $\times$ Oversight Posture.
  * **Daemon Autonomous Wake Loop:** `synlynk/daemon.py` & `synlynk/scheduler.py` (`goal-bd5eaa14`) `[SHIPPED in v0.38.0 / v0.39.6]`. Background daemon running 60s passes for backlog triage, auto-promotion, maintainer proposals, and GitHub comment polling.
  * **Autonomous Healing & Sentinel Circuit-Breakers:** `synlynk/heal.py` `[SHIPPED]`. Detects testbed degradation, disk leakages, and runaway agent loops; automatically logs Sentinel alerts.

---

## 3. Track 2: Workspace Agents, Charters & Edition Boundaries

*Moving beyond generic LLM prompts into specialized, legally governed synthetic roles.*

### 2.1 SFIA Role Charters v3.0 & Constitutional Invariants
* **Core Concept:** Role definitions stored as strict YAML schemas (`charter_core`) binding SFIA capability levels, SOPs, and constitutional invariants.
* **Constituents & State:**
  * **Charter v3.0 Schema & Strict Parser:** Spec `2026-11-24-charter-v3-schema-design.md` (`goal-a222b393`) `[SHIPPED in v0.41.1]`. YAML parser for scalar, nested, and list mappings with zero-import guards.
  * **Migration Engine:** `synlynk charter migrate` `[SHIPPED]`. Automatically migrates legacy v1/v2 charters to v3.0 format across PM, TPM, Architect, Dev, and QA.
  * **Constitutional Invariants (Asimov Laws 0–3 + Intent Invariant):** `synlynk/constitution.py` `[SHIPPED in v0.34.0]`. Law 0 (Sandboxing), Law 1 (Identity & Co-authored attribution), Law 2 (Non-author PR review), Law 3 (FinOps spend bounds).

### 2.2 The 5 Canonical Workspace Roles (The Fleet)
* **Core Concept:** Specialization beats generalism. Dispatched agents assume unambiguous functional hats.
* **Constituents & State:**
  * **`pm` (Product Manager):** Owns problem framing, user stories, and specs (`docs/superpowers/specs/`). Forbidden from touching code.
  * **`architect` (System Architect):** Owns interface contracts, multi-agent Decide Panels (`synlynk/team.py`), and tech debt triage.
  * **`tpm` (Technical Program Manager):** Owns story dependency trees, sweep passes, and sprint velocity.
  * **`dev` (Software Engineer):** Dispatched headlessly into isolated worktrees (`worktrees/job-*`) following strict Test-Driven Development (TDD).
  * **`qa` (Quality Assurance):** Owns verification contracts (`synlynk pr check`), merge policy checks (`synlynk policy check-merge --role qa`), and exclusive squash-merge authority (`synlynk gh --role qa -- pr merge`).

### 2.3 Edition Boundaries (Personal vs Team vs Enterprise)
* **Core Concept:** Personal is not "crippled Enterprise"—it is an optimized, zero-friction developer experience.
* **Constituents & State:**
  * **The Editions Boundary Engine:** `synlynk/editions.py` & Decision `dec-3ebc85f6` (`goal-ecffdaaf`) `[SHIPPED]`.
  * **Personal Edition (Paradigm 2a: The Full-Stack Builder):**
    * Zero GOVERNS blocking gates: goal linkage is soft-suggested, not required.
    * Single-operator "Wingman" posture: local repo detection, zero cloud dependencies.
    * Dark Studio default: Agent Studio and heavy governance stay off until explicitly enabled (`synlynk enable governs`).
  * **Team & Enterprise Edition (Paradigm 2b: The Autonomous Organization):**
    * Multi-human + synthetic fleet collaboration.
    * Hard GOVERNS enforcement: unlinked dispatches fail closed.
    * Cross-harness review gates: non-authoring agents must attest and approve PRs before CI squash-merge.

---

## 4. Track 3: Multi-Layer Context Packs & Knowledge Mesh

*Guaranteeing that agents receive dense, mathematically bounded domain prior without blind web searches or context bloat.*

### 3.1 AST Knowledge Graph & Sub-3k Token Ceiling
* **Core Concept:** Extracting structural code reality via AST parsing and binding it into an ultra-lean prompt pack.
* **Constituents & State:**
  * **Graphify AST Knowledge Graph:** `synlynk/graphify/` & `goal-2a05ef8a` `[SHIPPED]`. Maps code symbols, callers, callees, and test targets.
  * **Sub-3k Context Packager:** `synlynk/pack.py` (`tests/test_pack.py`) `[SHIPPED in v0.39.0]`. Synthesizes symbol signatures, 1-hop impact blast radius, and suggested tests under a strict 3,000 token budget.
  * **Task Boundary Context Compaction:** Spec `2026-10-31-harness-context-compaction-protocol-design.md` `[SHIPPED in v0.26.8 / v0.39.3]`. Automatically manages context window growth to prevent model hallucination loops.

### 3.2 Multi-Layer Pack Taxonomy (The Two-Axis Model)
* **Core Concept:** Decoupling semantic domain knowledge from execution capability adapters.
* **Constituents & State:**
  * **Domain Pack Framework v2.0 & Tri-Graph:** `synlynk/domain_pack_schema.py` & `synlynk/domaingraph.py` (`goal-4459c851`) `[SHIPPED in v0.40.0]`. Bidirectional reverse indexes (`code_to_domain`, `doc_to_domain`).
  * **Industry-Core Packs (`industry_core`):** Decision `2026-11-30` (`goal-pack-taxonomy`) `[DESIGNED]`. Shared constants across an entire vertical (e.g. `media_core.json` with SMPTE timecodes, broadcast frame rates, color spaces).
  * **Domain Packs (`domain`):** Reference packs `mobile_applications.json`, `software_generic.json` `[SHIPPED]`; `broadcast_ott_video.json` and `video_editing_nle.json` `[DESIGNED]`.
  * **Capability Packs (`infra_provider` & `business_tool`):** Abstract capability contracts (`blob_storage`, `gpu_accelerator`, `event_analytics`) satisfied by provider adapters (AWS, GCP, MixPanel, Jira).

### 3.3 Dynamic Context Assembler & Tri-Graph Compiler
* **Core Concept:** On-demand compilation linking workspace files to domain rules without modifying user source code.
* **Constituents & State:**
  * **Tri-Graph Sidecar:** `.synlynk/domaingraph.json` `[SHIPPED in v0.40.0]`. Offline, deterministic compilation with lazy mtime staleness caching.
  * **Prompt Sub-Slice Injection:** `extract_domain_context_slice()` in `synlynk/pack.py` `[SHIPPED in PR #5590]`. Injects task-relevant rules, verification commands, and tool bindings within a hard $\le 1,500$ token budget.
  * **CLI Surface:** `synlynk domain list`, `inspect`, and `status` (`synlynk/domain_cli.py`) `[SHIPPED in PR #5591]`.

---

## 5. Track 4: Autonomous Delivery Ladder & Synlynk.com MAPs

*The operational and commercial infrastructure transforming Synlynk into a managed autonomous software service.*

### 4.1 The 3-Tier Commercial Delivery Ladder
* **Core Concept:** A trust ladder transitioning customers from self-hosted tools to fully managed outcome delivery without platform migrations.
* **Constituents & State:**
  * **Tier 1 — Self-Serve:** Customer fleet, customer credentials, customer machine. Free open-source Core (`Personal` / `Team` / `Enterprise`).
  * **Tier 2 — Assisted Self-Serve:** Customer fleet augmented by Synlynk domain packs, role charter playbooks, and strategic on-demand `synlynk decide --panel` consulting sessions.
  * **Tier 3 — Fully Managed (Synlynk.com MAPs):** Outcome-based delivery where Synlynk swarms autonomously build, test, and package PRs against customer repos.

### 4.2 Synlynk.com MAPs & Distributed Swarm Infrastructure
* **Core Concept:** Low-latency, scale-to-zero compute runners operating swarms on demand.
* **Constituents & State:**
  * **Hetzner Cloud Swarm Runner Driver:** `synlynk/runners/hetzner.py` & Spec `2026-11-18-swarm-execution-infrastructure` (`goal-256d17d6`, `arc-goal-01C3FA0F`) `[SHIPPED in v0.39.1]`. Automated provisioning, Vertical Swarm Host striping, and 3-layer idle watchdogs.
  * **Fly Dev Boost Ephemeral Execution:** `arc-goal-130E3DBC` (`phase-goal-4203FF4B`, `phase-goal-A99399A0`) `[PLANNED for v0.40.1]`. Sub-second micro-VM burst runners for parallel task execution.
  * **FinOps Wallet & Margin Governance:** `synlynk/billing.py` (`goal-9897a44d`) `[SHIPPED in v0.38.0]`. Dual-ledger token attribution, workspace wallets, Stripe rails, and spend caps.
  * **Cryptographically Signed Registry & Tenant Isolation:** Decision `2026-11-30` (`goal-256d17d6`) `[DESIGNED]`. MAPs execute only signed, pinned packs in isolated multi-tenant sandboxes.

### 4.3 Control Planes (Visibility & Interaction Surfaces)
* **Core Concept:** Ensuring the human conductor maintains effortless oversight across local and cloud executions.
* **Constituents & State:**
  * **Curses Multi-Pane TUI (`synlynk tui`):** `synlynk/tui.py` `[EXISTING - CANDIDATE FOR RECAST]`. Curses terminal surface rendering Fleet, Jobs, and Costs panels against `uxcore.py`.
  * **Vizor Web HUD (Mission Control):** `synlynk/viz.py` & `synlynk/vizor/` `[SHIPPED]`. Real-time browser HUD displaying Fleet activity, Gantt schedules, Proposal Studio lanes, and Sentinel health alerts.
  * **Asynchronous GitHub Control Plane:** GitHub issue tracking, milestone synchronization (`gh_sync_backfill.py`), and `/approve` comment triggers.
  * **Diagnostic Flight Recorder:** `synlynk report` (`goal-61dece02`) `[SHIPPED in v0.39.0]`. Generates sanitized, redacted bug reports and session traces with one command.

---

## 6. Strategic Alignment Matrix

| Strategic Track | Canonical Goal ID | Key Historical Decisions | Deliverable State |
| :--- | :--- | :--- | :--- |
| **Track 1: Intent & Autonomy** | `goal-4459c851`, `goal-cb4e9769`, `goal-bd5eaa14` | `dec-7a2b0e91`, `2026-11-29-continuity` | **SHIPPED (v0.39.6 / v0.40.0)**; Target product pipelines in progress. |
| **Track 2: Agents & Editions** | `goal-a222b393`, `goal-ecffdaaf` | `dec-3ebc85f6`, `dec-a741f92e` | **SHIPPED (v0.41.1)**; Personal edition gating codified. |
| **Track 3: Context & Packs** | `goal-pack-taxonomy`, `goal-core-boundary` | `2026-11-29-v2-1`, `2026-11-30-multi-layer` | **SHIPPED v2.0 (v0.40.0)**; Multi-layer Schema v2.1 designed. |
| **Track 4: Delivery & MAPs** | `goal-256d17d6`, `arc-goal-01C3FA0F`, `goal-9897a44d` | `dec-7a2b0e91`, `2026-11-30-maps` | **SHIPPED Hetzner (v0.39.1)**; Fly Dev Boost planned for v0.40.1. |
