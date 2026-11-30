<!-- generated - source of truth is state.db -->
---
decision_id: dec-ad59ed74
topic: "Domain Pack Schema v2.1: Extending domain definitions with typed ontologies, external citations, MCP/skill bindings, authoritative blogs/papers, and performance/financial benchmarks for OTT & Broadcaster Video Processing."
date: 2026-11-29
panel: [codex, claude]
status: approved
---

## Topic
Domain Pack Schema v2.1: Extending domain definitions with typed ontologies, external citations, MCP/skill bindings, authoritative blogs/papers, and performance/financial benchmarks for OTT & Broadcaster Video Processing.

## Panel Inputs

### codex
[model=default; version=codex-cli 0.172.0]

A v2.1 domain pack should be treated as a governed knowledge contract, not simply a richer metadata file. For OTT and broadcaster video processing, typed ontologies can make terms such as asset, rendition, entitlement, QC event, latency, and playout window machine-actionable across vendors and workflows. External citations and authoritative papers/blogs should establish traceability for technical claims, while MCP/skill bindings can turn the pack into an executable interface for discovery, validation, analysis, and operational runbooks.

The key design risk is mixing stable domain truth with volatile commercial or operational assertions. Define a small required core—versioned entities, relationships, identifiers, provenance, and applicability—and place optional material in separately versioned modules: citations, tool bindings, benchmark datasets, and financial metrics. Every claim should carry source URL/identifier, publisher, publication date, retrieval date, jurisdiction or market, confidence, and an explicit validity period. Benchmark records should specify workload, content class, codec, resolution, hardware/cloud region, measurement method, unit economics, and sample size; otherwise comparisons of encode performance, cost per output hour, or QoE are misleading.

MCP and skill bindings should be declarative and permission-scoped: describe inputs, outputs, authentication class, rate/cost implications, and fallback behavior, but do not embed secrets or make a tool binding the sole authority for a business fact. Add schema validation, compatibility rules, deprecation fields, and conformance fixtures before broad adoption.

My position: approve Schema v2.1, conditionally. Adopt a modular, provenance-first schema with a stable typed core and strict benchmark/citation requirements; defer any mandatory proprietary financial benchmarks or executable bindings until governance, licensing, refresh cadence, and access controls are formally defined.

### claude
[model=sonnet; version=2.1.332 (Claude Code)]

**Analysis**

Schema v2.1 is directionally right, but five new facets in one release is too much. Each one has a different failure mode, so I'd split them by how they behave.

**Typed ontologies: adopt, but keep them thin.** For OTT/broadcast (codecs, containers, ladders, DRM, SCTE-35, CMAF/HLS/DASH, loudness standards), typed entities and relations are what the Tri-Graph compilation and the prompt sub-slice injection need. They should be typed against a small closed core set (Entity, Standard, Metric, Tool). Domain packs would extend that set with `x-` prefixed types. Open-ended ontologies make cross-pack indexing brittle.

**External citations and authoritative blogs/papers: adopt as provenance, not as injected content.** Every citation needs `url`, `retrieved_at`, a content hash and a `claim_ids[]` field linking it to specific ontology nodes. These fields should never be injected into prompts under the hard token ceiling. They exist for audit and refresh. Links rot, so a `synlynk domain verify` pass should check them and warn rather than fail.

**MCP/skill bindings: adopt, with declarative pins only.** A binding names a capability, a transport, a version range and a permission scope (`run:shell`, network). It must not auto-install anything. This ties into the existing permission grants and the policy gate. A pack that can silently attach an MCP server is a supply-chain risk, so bindings stay inert until the operator opts in.

**Performance/financial benchmarks: adopt cautiously.** VMAF targets, encode cost per ladder rung, and $/stream-hour all go stale and depend on context. Every benchmark needs `as_of`, `methodology`, `source_citation_id`, `units` and a `confidence` field. Financial figures are the highest-risk part, because a stale number injected as fact misleads an agent. I'd mark these `advisory: true` and exclude them from default injection.

**Process points:**
- Use a `schema_version` field with a v2.0→v2.1 migration that is additive only, so existing packs like `software_generic` and `mobile_applications` keep validating without edits.
- Ship OTT as the reference pack, since it exercises every facet.
- The number of benchmark and citation fields should be driven by what the injection and verify code actually consume. Don't speculate beyond that.
- Per the Brainstorm-First policy, this needs a committed spec and a GOVERNS-linked goal before any dispatch.

**Position:** Adopt v2.1 as an additive, phased extension. Phase 1 is typed ontologies plus citations with provenance fields. Phase 2 is inert, opt-in MCP/skill bindings. Phase 3 is benchmarks, marked advisory and time-stamped, and kept out of default prompt injection. Citations, bindings and benchmarks stay as audit and refresh metadata and never enter the token-ceiling budget by default. Don't bundle all five into one PR.

## Synthesis
Schema v2.1 should be a governed, provenance-first knowledge contract with a stable, additive core—not an undifferentiated metadata expansion. The core should cover typed entities, relationships, identifiers, applicability, versioning, and provenance. Keep the ontology deliberately thin and closed around common concepts such as `Entity`, `Standard`, `Metric`, and `Tool`; domain packs may extend it through namespaced `x-` types to preserve cross-pack indexing.

Citations, papers, and blogs should support auditable claims rather than prompt content. Each source should include a URL or durable identifier, publisher, publication and retrieval dates, content hash, jurisdiction/market where relevant, validity period, confidence, and explicit `claim_ids` links to ontology nodes. A verification command should check availability and freshness, warning on link rot rather than invalidating the pack. These materials should remain outside default prompt injection and its token budget.

MCP and skill bindings should be inert, declarative, version-pinned, and permission-scoped. They may describe capability, transport, inputs/outputs, authentication class, required permissions, rate/cost implications, and fallback behavior, but must never embed secrets, auto-install dependencies, silently attach MCP servers, or become the sole authority for a business fact. Activation remains an explicit operator decision subject to existing policy gates.

Performance and financial benchmarks are valuable but highly contextual and fast-moving. Require workload and content class, codec, resolution, ladder/output definition, hardware or cloud region, measurement methodology, units, sample size, source citation, `as_of` date, validity period, and confidence. Mark them advisory, exclude them from default injection, and separately version their datasets so claims such as encode performance, cost per output hour, or QoE are not presented as universal facts.

Implement this as an additive v2.0-to-v2.1 migration with compatibility and deprecation rules, schema validation, conformance fixtures, and an OTT reference pack that exercises each facet. Deliver in phases: first ontologies plus provenance; then opt-in tool bindings; finally advisory benchmarks. Governance must define licensing, refresh cadence, access controls, and treatment of proprietary financial data before those portions become mandatory.

Decision: Approve Domain Pack Schema v2.1 conditionally as a modular, provenance-first, phased extension. Adopt typed ontologies and citation traceability now; introduce MCP/skill bindings only as inert opt-in declarations; and defer mandatory financial or executable benchmark requirements until their governance, licensing, freshness, and access-control policies are formally established.

## Decision
Decision: Approve Domain Pack Schema v2.1 conditionally as a modular, provenance-first, phased extension. Adopt typed ontologies and citation traceability now; introduce MCP/skill bindings only as inert opt-in declarations; and defer mandatory financial or executable benchmark requirements until their governance, licensing, freshness, and access-control policies are formally established.

> Signatures: see 2026-11-29-domain-pack-schema-v2-1-extending-domain.json
