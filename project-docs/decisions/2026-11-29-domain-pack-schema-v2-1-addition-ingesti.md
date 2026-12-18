<!-- generated - source of truth is state.db -->
---
decision_id: dec-59cb7054
topic: "Domain Pack Schema v2.1 Addition: Ingesting Multimodal Semantic Video Reasoning (Visual, Audio, Dialogue, Music, Vector Embeddings for Next-Gen MAM & Contextual SSAI) and Positioning: Declarative Core Specification vs Opt-In Execution Plugin."
date: 2026-11-29
panel: [codex, claude]
status: approved
---

## Topic
Domain Pack Schema v2.1 Addition: Ingesting Multimodal Semantic Video Reasoning (Visual, Audio, Dialogue, Music, Vector Embeddings for Next-Gen MAM & Contextual SSAI) and Positioning: Declarative Core Specification vs Opt-In Execution Plugin.

## Panel Inputs

### codex
[model=default; version=codex-cli 0.172.0]

A v2.1 domain pack should standardize how multimodal semantic understanding is described without requiring every deployment to run costly or vendor-specific inference. The schema should model video-derived facts across visual events/objects, OCR, audio events, speaker-attributed dialogue, music attributes/rights signals, temporal spans, provenance, confidence, model/version, and vector-embedding references. Crucially, it should express relationships: a dialogue utterance occurring during a scene, a music cue associated with sentiment, or an embedding representing a bounded segment rather than an entire asset.

This unlocks MAM search, editorial workflows, compliance review, contextual SSAI, and downstream analytics through a common contract. For SSAI, the schema should distinguish observed evidence from inferred labels and from policy decisions. An ad decisioning system can then consume brand-safety, contextual, genre, mood, audience-suitability, and temporal eligibility signals while retaining auditability. Embeddings should be references with declared modality, dimensionality, model identity, and access/retention constraints—not opaque blobs assumed to be universally comparable.

Execution should remain explicitly opt-in. The core specification needs no mandated extraction engine, embedding model, storage topology, or inference cadence. Instead, define conformance around normalized outputs, provenance, confidence semantics, privacy/rights metadata, and graceful handling of unavailable modalities. Optional execution plugins can implement ingestion pipelines, model adapters, vector-store connectors, reprocessing, and vendor-specific optimization. This preserves portability, avoids forcing inference costs on customers who only consume metadata, and prevents the schema from becoming coupled to today’s models.

My recommendation is a declarative core specification with opt-in execution plugins. Make the schema comprehensive enough to represent multimodal reasoning and its lineage, but make production inference an interchangeable capability layer. This gives the ecosystem a stable interoperability surface while allowing MAM and SSAI operators to choose models, budgets, regions, and governance policies independently.

### claude
[model=sonnet; version=2.1.332 (Claude Code)]

**Analysis**

The proposal bundles two questions: what v2.1 should *declare* about multimodal video reasoning, and where *execution* of that reasoning lives. They should be split.

**What a domain pack is.** In synlynk, a domain pack is a declarative artifact. It carries vocabulary, heuristics, graph schema, and prompt slices, and it is consumed under a hard token ceiling. Recent commits (tri-graph compilation, prompt sub-slice injection) all assume the pack is data that the substrate compiles and injects. None of them assume the pack runs code.

**Why not make execution core.**
- Visual, audio, dialogue, music, and vector-embedding pipelines need model weights, GPU or API access, media decoding, and vector stores. That conflicts with the stdlib-only, host-local substrate.
- It breaks the "nothing breaks without it" principle. A pack should still load on a machine with no video stack.
- It leaves the core schema chasing a fast-moving field. Embedding models and SSAI contexts will churn faster than schema versions.
- Execution adds cost and nondeterminism. The empirical-assessment policy needs measurable, attributable cost, and that is easier to get at a plugin boundary.

**Why not omit it either.** MAM and contextual SSAI are real target verticals. If v2.1 says nothing, each plugin invents its own incompatible schema, and pack authors can't describe modality-specific entities, such as scene segments, speaker turns, cue points, and brand-safety categories, in the tri-graph.

**Proposed shape.**
1. **Core v2.1 (declarative, additive, optional):** a `modalities` block. It declares the modalities a pack cares about (visual, audio, dialogue, music), the entity and edge types each one contributes to the graph, and temporal-span semantics (start, end, confidence, source). It also declares an `embedding_spaces` descriptor: name, dimensionality, model-family hint, distance metric, and a provenance slot. Embedding *vectors* never go in the pack, only their descriptors.
2. **Execution as an opt-in plugin:** an extractor interface with a capability declaration, so a plugin states which modalities it can ingest. Its output is validated against the core's declared entity and edge types.
3. **Compatibility:** v2.0 packs stay valid. Packs without `modalities` behave exactly as before. A plugin that is missing or incapable fails closed with a doctor warning, not a load error.
4. **Versioning:** keep v2.1 minimal. Defer the SSAI-specific placement and bidding semantics to a pack-level extension rather than the core schema.

**Recommendation**

Adopt **declarative core, opt-in execution plugin**. v2.1 adds only the optional `modalities` and `embedding_spaces` descriptors, plus a plugin contract that validates against them. All ingestion, inference, and vector computation stay outside core. This keeps the substrate lightweight and deterministic and keeps v2.0 packs valid. It also gives multimodal MAM and SSAI vendors a stable target to build to, without core taking on their maintenance burden.

## Synthesis
v2.1 should add an optional, declarative multimodal contract: modality descriptors for visual, audio, dialogue, and music; temporally bounded entities and relationships; normalized confidence, provenance, model/version, privacy, and rights metadata; and embedding-space references describing modality, model, dimensionality, metric, access, and retention. The pack stores neither raw vectors nor inference logic. It must distinguish observed evidence, inferred labels, and downstream policy decisions so MAM, compliance, analytics, and contextual SSAI can remain auditable.

Extraction, embedding generation, media processing, vector-store integration, reprocessing, and vendor optimizations belong in opt-in plugins. Plugins declare their capabilities and emit outputs validated against the core schema. Missing or incapable plugins should produce a non-blocking diagnostic, not a pack-load failure; v2.0 packs and v2.1 packs without multimodal declarations retain existing behavior. SSAI-specific bidding and placement semantics should remain a pack-level extension until mature enough for standardization.

Decision: Adopt a declarative v2.1 core with opt-in execution plugins. Standardize the portable representation and lineage of multimodal semantic video reasoning, while leaving inference models, infrastructure, cost, geography, and governance choices to interchangeable execution layers.

## Decision
Decision: Adopt a declarative v2.1 core with opt-in execution plugins. Standardize the portable representation and lineage of multimodal semantic video reasoning, while leaving inference models, infrastructure, cost, geography, and governance choices to interchangeable execution layers.

> Signatures: see 2026-11-29-domain-pack-schema-v2-1-addition-ingesti.json
