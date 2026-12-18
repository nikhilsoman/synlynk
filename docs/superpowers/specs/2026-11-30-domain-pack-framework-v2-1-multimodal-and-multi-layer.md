# Domain Pack Framework v2.1: Multi-Layer Packs, Multimodal Reasoning & Video Editorial Interoperability

**Date:** 2026-11-30  
**Status:** Approved Specification  
**Governing Strategy:** [docs/strategy/2026-11-30-multi-layer-pack-and-maps-strategy.md](file:///Users/nikhilsoman/dev/synlynk/docs/strategy/2026-11-30-multi-layer-pack-and-maps-strategy.md)  
**Governing Review:** [docs/reviews/2026-11-30-master-architecture-and-four-track-reconciliation.md](file:///Users/nikhilsoman/dev/synlynk/docs/reviews/2026-11-30-master-architecture-and-four-track-reconciliation.md)  
**Associated Decision Records:**
1. [2026-11-29-domain-pack-schema-v2-1-extending-domain](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-29-domain-pack-schema-v2-1-extending-domain.md)
2. [2026-11-29-domain-pack-schema-v2-1-addition-ingesti](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-29-domain-pack-schema-v2-1-addition-ingesti.md)
3. [2026-11-30-multi-domain-pack-interoperability-compo](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-30-multi-domain-pack-interoperability-compo.md)
4. [2026-11-30-synlynk-multi-layer-pack-architecture-in](file:///Users/nikhilsoman/dev/synlynk/docs/decisions/2026-11-30-synlynk-multi-layer-pack-architecture-in.md)

---

## 1. Executive Summary & Problem Framing

Following the release of **v0.40.0** (which established the baseline `DomainPackV2` dataclass, fingerprint scanning, and Tri-Graph AST compilation), this specification expands the domain pack architecture to **Version 2.1**.

### Core Breakthroughs in v2.1:
1. **The Two-Axis Multi-Layer Pack Taxonomy:** Decouples **Semantic Knowledge Packs** (`industry_core`, `domain`) from **Permissioned Capability Packs** (`infra_provider`, `business_tool`).
2. **Multimodal Semantic Video Reasoning Stage:** Embeds temporal scene boundaries, visual saliency, speaker-diarized dialogue transcripts, musical sentiment, and vector embedding spaces into media processing pipelines.
3. **Cross-Domain Editorial Composition:** Formalizes OpenTimelineIO (OTIO) as the typed contract between editorial non-linear editing (`video_editing_nle`) and broadcast delivery/transcoding (`broadcast_ott_video`).
4. **Declarative Core vs. Opt-In Execution:** Synlynk Core remains lean and unbloated by model weights, storing only declarative contracts, lineage graphs, and verification oracles. Heavy inference runs via opt-in containerized MCPs or plugins.

```mermaid
flowchart TD
    subgraph Axis1["1. Semantic Knowledge Packs (Declarative)"]
        IC["Industry Core: media_core.json<br/>(Timecodes, Frame Rates, Color Spaces, Base Math)"]
        DP1["Domain: broadcast_ott_video.json<br/>(Ingest, Multimodal Saliency, ABR Transcode, SSAI)"]
        DP2["Domain: video_editing_nle.json<br/>(Timelines, Sequences, Ripple Cuts, Rough Cuts)"]
        IC --> DP1
        IC --> DP2
    end

    subgraph Boundary["Typed Cross-Domain Contract"]
        OTIO["OpenTimelineIO (OTIO) Interchange<br/>Semantic Markers & Mezzanine Relink Spec"]
    end

    subgraph Axis2["2. Capability & Infrastructure Packs (Adapters)"]
        IP["Infra Providers: infra-aws, infra-gcp, infra-onprem<br/>(S3/GCS, EC2 GPU, Cloudflare CDN)"]
        BP["Business Tools: tool-mixpanel, tool-hubspot, tool-jira"]
    end

    DP1 <-->|OTIO Markers & Renders| OTIO
    OTIO <-->|Editorial Cuts| DP2
    Axis1 -->|Requests Capabilities| Core["Synlynk Core Orchestrator"]
    Axis2 -->|Fulfills Capabilities| Core
```

---

## 2. Multi-Layer Pack Taxonomy

### 2.1 The 4 Pack Types (`pack_type`)
Every pack manifest conforms to a single extensible schema, distinguished by `pack_type`:

| Pack Type | Axis | Purpose | Example Artifacts |
| :--- | :--- | :--- | :--- |
| **`industry_core`** | Semantic | Foundational vertical constants, mathematical conversions, and standards shared by all domains in an industry. | `synlynk/packs/media_core.json`, `biopharma_core.json` |
| **`domain`** | Semantic | Functional workflows, pipeline stages, competencies, rules, anti-patterns, and task verification oracles. | `broadcast_ott_video.json`, `video_editing_nle.json` |
| **`infra_provider`**| Capability | Permissioned adapters satisfying abstract compute, storage, GPU, and networking requests. | `infra-aws.json`, `infra-gcp.json`, `infra-onprem.json` |
| **`business_tool`** | Capability | Credential-referenced integrations into SaaS, CRM, analytics, and ticketing platforms via sandboxed MCPs. | `tool-mixpanel.json`, `tool-hubspot.json`, `tool-jira.json` |

### 2.2 Strict Boundary Invariant
* **Synlynk Core contains ZERO domain code or cloud vendor SDKs.**
* Domain packs declare **abstract capability requirements** (e.g. `requires: [{ "type": "blob_storage", "features": ["signed_urls"] }]`).
* Provider packs declare **capabilities provided** (e.g. `provides: [{ "type": "blob_storage", "provider": "aws_s3" }]`).
* Synlynk Core mediates the binding and gates execution via `.synlynk/policy.json`.

---

## 3. Multimodal Semantic Video Reasoning Specification

### 3.1 Pipeline Insertion Point
In `broadcast_ott_video.json`, a dedicated stage is positioned immediately following initial ingest:

```json
{
  "id": "semantic_reasoning_and_metadata",
  "name": "Multimodal Semantic Reasoning & Asset Enrichment",
  "position_after": "ingest_and_contribution",
  "description": "Extracts frame-level visual saliency, audio stem separation, speaker-attributed dialogue transcripts, musical sentiment, and temporal vector embeddings."
}
```

### 3.2 Modality Contracts & Downstream Lineage
The pack formalizes a strict **Lineage Triad** to prevent unverified hallucinations:
1. **Observed Evidence:** Exact SMPTE timecode boundaries, audio spectrogram features, OCR bounding boxes, raw dialogue text.
2. **Inferred Labels:** Model ID (e.g., `openai/whisper-large-v3`, `google/siglip-so400m`), confidence score ($0.0 \to 1.0$), and classification tags.
3. **Downstream Decisions:** Specific operational actions triggered by the evidence:
   * **Contextual SSAI:** Placing SCTE-35 `time_signal` ad cues at narrative pause boundaries and brand-safe scene cuts.
   * **Content-Aware Encoding:** Generating ROI saliency maps to allocate bitrate to focal characters while compressing static backgrounds.
   * **Next-Gen MAM Indexing:** Emitting vector embeddings into OpenSearch/Qdrant for natural language video retrieval.

---

## 4. Video Editing & NLE Domain Pack (`video_editing_nle.json`)

### 4.1 Domain Ownership
* **Primary Entity:** The **Timeline / Sequence** (Clips, tracks, transitions, ripple edits, audio tracks).
* **Target Runtimes (Deployment Profiles):**
  * *Bare-Metal Workstations:* Adobe Premiere Pro (ExtendScript/UXP), DaVinci Resolve (Python API), Final Cut Pro (FCPXML).
  * *Modern Portable/WASM:* Lightweight Rust-based headless timeline engines (`otio-rs`, `wgpu`).
  * *Cloud Collaboration:* Frame.io, LucidLink, AWS Nimble render farms.

### 4.2 Cross-Domain Interoperability via OpenTimelineIO (OTIO)
* When `broadcast_ott_video` analyzes a broadcast master, it exports **OTIO Markers** containing semantic metadata (speaker tags, highlights, ad breaks).
* `video_editing_nle` ingests the OTIO sequence, allowing human editors or synthetic assembly agents to generate derivative cuts (e.g. 9:16 vertical social cutdowns).
* Approved sequences export an OTIO/EDL conform manifest back to `broadcast_ott_video` for master ABR transcoding and CMAF packaging.
* **Token Insulation:** An editing agent receives only the editorial sub-slice ($\le 1,500$ tokens); delivery, GOP, and DRM rules remain isolated.

---

## 5. Implementation Roadmap & Verification

1. **Schema Extension (`synlynk/domain_pack_schema.py`):**
   * Extend `DomainPackV2` dataclass to validate `pack_type`, `ontology`, `authoritative_sources`, `ecosystem_extensions`, `benchmarks_and_financials`, and `modalities`.
   * Add schema validation test suite in `tests/test_domain_pack_schema_v21.py`.
2. **Reference Pack Suite (`synlynk/packs/`):**
   * Commit `media_core.json`.
   * Commit `broadcast_ott_video.json`.
   * Commit `video_editing_nle.json`.
   * Commit `infra_aws.json`.
3. **Tri-Graph & Packager Updates (`synlynk/domaingraph.py`, `synlynk/pack.py`):**
   * Support multi-pack dependency resolution (`media_core` + domain pack).
   * Ensure combined prompt slice stays under the hard $\le 1,500$ token ceiling.
4. **Distribution CLI (`synlynk domain install`):**
   * Enable pulling packs from remote GitHub repositories into `~/.synlynk/cache/packs/`.
