<!-- generated - source of truth is state.db -->
---
decision_id: dec-63105fa9
topic: "Multi-Domain Pack Interoperability & Composition: Designing an Independent Video Editing & NLE Domain Pack (video_editing_nle) and its Cross-Domain Interactions with Video Processing (broadcast_ott_video) across Bare-Metal, Cloud, and Rust NLEs with Hybrid MAM/CMS Integration."
date: 2026-11-30
panel: [codex, claude]
status: approved
---

## Topic
Multi-Domain Pack Interoperability & Composition: Designing an Independent Video Editing & NLE Domain Pack (video_editing_nle) and its Cross-Domain Interactions with Video Processing (broadcast_ott_video) across Bare-Metal, Cloud, and Rust NLEs with Hybrid MAM/CMS Integration.

## Panel Inputs

### codex
[model=default; version=codex-cli 0.172.0]

An independent `video_editing_nle` pack should own editorial intent: timelines, sequences, bins, markers, effects decisions, review states, project interchange, proxy policy, and human-in-the-loop workflows. `broadcast_ott_video` should own media mechanics: ingest, transcode, QC, packaging, DRM-adjacent delivery hooks, captions, loudness, playout/export profiles, and distribution telemetry. The boundary should be expressed as stable contracts—not shared internal models—using immutable media asset IDs, versioned manifests, timecode-aware metadata, and job/event APIs.

For bare-metal NLEs, adapters should translate native project formats and locally mounted media into the shared contract while respecting high-bandwidth storage and offline editorial. For cloud NLEs, the same contract should emphasize signed object access, proxy/hi-res rendition relationships, elastic render jobs, and asynchronous status events. Rust NLEs are a strong candidate for a portable core: deterministic timeline evaluation, efficient media indexing, safe plugin boundaries, and WASM-compatible components; however, the pack must not assume Rust adoption by every host.

Hybrid MAM/CMS integration should treat the MAM as the system of record for asset identity, rights, retention, and technical metadata, while allowing the CMS to own publishing context, editorial copy, audience targeting, and page placement. Avoid forcing either system to become the timeline authority. A bidirectional reconciliation layer should handle metadata updates, approvals, and rendition availability, with conflict rules that favor explicit human decisions over last-write-wins.

Interchange should prioritize OTIO-like editorial timelines plus sidecar metadata, with adapters for EDL/XML/AAF where required. Event schemas must carry source timecode, frame rate, color/HDR attributes, captions, rights windows, and provenance so a conform, render, or publish action remains auditable across domains.

My position: build `video_editing_nle` as a genuinely independent editorial domain pack, integrated with `broadcast_ott_video` only through strict, versioned media and workflow contracts. This preserves NLE flexibility while enabling reliable hybrid MAM/CMS operations across on-premises, cloud, and Rust-native environments.

### claude
[model=sonnet; version=2.1.332 (Claude Code)]

**Analysis**

`video_editing_nle` and `broadcast_ott_video` should be separate packs. They have different centers of gravity. NLE work is about the **edit decision model**: timelines, tracks, clips, effects graphs, proxies, conform and relink. OTT work is about the **delivery model**: ladders, packaging (HLS/DASH), DRM, QC, CDN and SCTE markers. They only touch at the point where an edit becomes a deliverable. Merging them would bloat prompt sub-slices and break the hard token ceiling we just shipped.

**Composition, not inheritance.** Under the v2.1 schema, each pack should declare an explicit `interfaces` block:

- **NLE exports:** `EditDecisionList`/OTIO timeline, `RenderRequest`, `MediaReference`, and `ConformReport`.
- **OTT imports:** `MasterMezzanine`, which comes from a render or export.
- **OTT exports:** `QCFailure` and `DeliverySpec` (codec, loudness, caption and frame-rate constraints). NLE consumes these as export presets.

The interface should be contract-typed and use OpenTimelineIO plus a MediaReference URI scheme. Neither pack should reference the other's internal nodes. The tri-graph cross-indexing should link only through these interface nodes.

**Runtime axes (bare-metal, cloud, Rust NLE).** Treat these as an orthogonal **deployment-profile overlay**, not as sub-packs. A Rust NLE such as a custom GStreamer/ffmpeg-rs engine, a cloud render farm, and a bare-metal Resolve/Avid workstation differ in where media lives, how they scale, and what toolchain they use. They share the same domain concepts. Overlays add heuristics and constraints, such as GPU/NVENC availability, NAS latency, and cargo/ffmpeg bindings. That avoids a combinatorial explosion of 3×N packs.

**MAM/CMS hybrid.** MAM (asset identity, rights, proxies) and CMS (publish metadata, schedule, entitlements) are integration *adapters*, not domain concepts. Define a thin `asset_registry` interface that both packs consume. NLE pulls and relinks media through it. OTT pushes renditions and manifests back through it. Hybrid setups vary by customer, so keep them out of core pack semantics.

**Risks:**
- Interface drift between packs, which needs a version-pinned compatibility matrix.
- Dual ownership of "codec/format" heuristics, which should live in one shared `media_core` fragment rather than be duplicated.
- Ceiling pressure when both packs load at once. Cross-domain slices should inject only the interface nodes, not whole packs.

**Position:** Build `video_editing_nle` as an independent pack. Connect it to `broadcast_ott_video` only through versioned, typed interface contracts (OTIO timeline/render request in, `DeliverySpec`/`QCFailure` back). Model bare-metal, cloud and Rust NLE as deployment overlays, and model MAM/CMS as adapter interfaces. Extract shared codec and format knowledge into a small `media_core` fragment. Do not merge the packs or multiply them per runtime.

## Synthesis
Keep `video_editing_nle` and `broadcast_ott_video` as independent domain packs with a strict composition boundary.

`video_editing_nle` owns editorial intent and human workflow: projects, timelines/sequences, bins, markers, effects decisions, review/approval state, conform/relink, proxy policy, and project interchange. `broadcast_ott_video` owns media operations and delivery: ingest, transcode, QC, captions, loudness, packaging, DRM-adjacent hooks, playout/export profiles, CDN/distribution telemetry, and delivery validation. Neither pack should expose or depend on the other’s internal graph.

They should interoperate through versioned, typed contracts and a small shared `media_core` fragment for truly common technical knowledge such as codecs, formats, frame rates, color/HDR, and media identifiers. Core interfaces should include OTIO-compatible edit decisions, media references, render requests, conform reports, master/mezzanine assets, delivery specifications, and QC failures. Contracts must preserve immutable asset/version IDs; source timecode; frame rate; color/HDR; captions; rights windows; rendition relationships; provenance; and asynchronous job/event status. Use adapters for EDL, XML, and AAF where OTIO is insufficient.

Treat bare-metal, cloud, and Rust-based NLEs as deployment-profile overlays rather than separate packs. Bare-metal adapters support native project formats, local/NAS media, offline workflows, and workstation GPU constraints. Cloud adapters emphasize signed object access, proxy-to-hi-res relationships, elastic rendering, and asynchronous events. Rust may provide a portable deterministic timeline/media core with safe plugin and WASM boundaries, but Rust adoption must remain optional for hosts.

MAM and CMS should remain integration adapters around a thin `asset_registry` contract. The MAM is authoritative for asset identity, rights, retention, technical metadata, and proxy/rendition records; the CMS owns publishing context, editorial copy, targeting, scheduling, and placement. Neither becomes the timeline authority. Bidirectional reconciliation must be auditable and use explicit human resolution for conflicts rather than last-write-wins. Cross-domain loading should inject interface nodes only, preventing token and dependency bloat, while a version-pinned compatibility matrix protects against contract drift.

Decision: Build `video_editing_nle` as an independent editorial domain pack, composed with `broadcast_ott_video` only through versioned typed interfaces and shared `media_core` primitives; model bare-metal, cloud, and Rust environments as deployment overlays, and MAM/CMS integrations as adapters rather than pack semantics.

## Decision
Decision: Build `video_editing_nle` as an independent editorial domain pack, composed with `broadcast_ott_video` only through versioned typed interfaces and shared `media_core` primitives; model bare-metal, cloud, and Rust environments as deployment overlays, and MAM/CMS integrations as adapters rather than pack semantics.

> Signatures: see 2026-11-30-multi-domain-pack-interoperability-compo.json
