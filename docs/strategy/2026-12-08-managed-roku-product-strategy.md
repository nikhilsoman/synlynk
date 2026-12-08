# Managed Roku Product Strategy

**Status:** Discussion strategy; proposed, not an approved implementation spec

**Date:** 2026-12-08

## Intent and opportunity

An early adopter, a global OTT provider with an established Android TV client spread across 78 repositories, wants a Roku connected-TV application. Synlynk should learn the existing product and its integrations, then deliver and maintain the Roku application as a managed product. The customer retains product priorities, production access, release approval and platform relationships; the managed service owns the agreed engineering and operating workflow.

The Android estate is a reference, not a complete specification. Runtime configuration, backend contracts, CDN behavior, experiments and operational knowledge also require investigation. Roku behavior should be deliberately designed and approved rather than assumed to be identical to Android behavior.

## Operating model and workspace

Start with one customer-specific connected-TV workspace, with a clear distinction between source and target:

- Android TV repositories are reference sources, indexed at recorded revisions and read-only to discovery and Roku delivery agents.
- A customer-controlled knowledge area holds reviewed journey dossiers, API and playback contracts, source references, confidence, ownership, open questions and a capability matrix.
- The Roku repository is the delivery target, with separately scoped write access, stories, tests, reviews, releases and runbooks.

Discovery runs against the Android estate in the shared workspace. Roku tasks receive relevant reviewed evidence and acceptance criteria, not an unfiltered dump of all repositories. Source changes trigger an assessment of affected knowledge and Roku behavior.

If customer policy requires separate environments or access boundaries, use distinct discovery and delivery workspaces with a reviewed, access-controlled transfer of versioned knowledge, source references and update notifications. Workspace names alone do not enforce isolation. Agree code access, model providers, data residency, retention, credential handling and release authority before ingestion.

## Delivery approach

1. **Establish the engagement.** Agree launch markets, devices, scope, customer decision-makers, access, security boundaries, test environments and responsibilities for releases and support. Produce an engagement charter.
2. **Inventory all 78 repositories.** Record purpose, owner, language, revision, dependencies and relevance. Use source scanning and graph extraction in batches. Investigate by capability, prioritizing risk and importance rather than giving every repository equal depth.
3. **Trace a pilot journey.** Follow launch, sign-in, browse, title selection and playback across code, running application, backend interfaces and video delivery. Capture screens, business rules, authentication, entitlement, manifests, DRM, CDN selection, errors, analytics and flags. Have customer specialists review a dossier with evidence and unresolved questions.
4. **Test Roku feasibility.** Use a throwaway spike and physical devices to validate identity, actual test streams, DRM and license flows, entitlement, advertising and telemetry as applicable. Identify backend changes, external dependencies, current platform requirements and delivery risks before promising parity.
5. **Expand product knowledge.** Investigate identity, profiles, discovery, search, playback, ads, subscriptions, accessibility, analytics, settings and operations. Distinguish observed facts, inferences and unknowns; retain source links and revisions and obtain domain-owner review.
6. **Agree scope and architecture.** For each capability, decide whether to reproduce behavior, adapt it for Roku, defer it or resolve an unknown. Approve acceptance criteria, target devices and markets, architecture, delivery pipeline and release responsibilities.
7. **Build vertical slices.** Deliver a navigation shell, identity, discovery and playback, then remaining agreed capabilities. Use focused evidence-backed task context, independent review, automated checks and physical-device testing throughout.
8. **Qualify and launch.** Exercise functional behavior, playback quality, accessibility, security, performance, analytics and recovery across the agreed device and market matrix. Complete applicable platform submission, operations preparation and customer release approval.
9. **Maintain the product.** Monitor health and playback, triage incidents, maintain platform compatibility and security, ship improvements, review Android and backend changes for Roku impact, and report roadmap, service levels and costs on an agreed cadence.

The initial commercial commitment should cover discovery and feasibility through the pilot dossier and playback spike. Use its results to scope and price the full build and managed service. Day-one capabilities, service levels and the customer approval process remain open decisions.

## Parallel Roku pack

Develop a customer-independent Roku client pack externally alongside discovery. Its role is reusable platform expertise; it is not a substitute for the customer's private knowledge base. Establish pack ownership, license, reuse rights and customer consent before transferring any lessons from the engagement.

Start with declarative guidance for the pilot: BrightScript and SceneGraph, remote navigation, identity and API integration, playback and DRM investigation, accessibility, performance, telemetry, device testing and release checks. Reference authoritative, current Roku documentation and date/version the guidance. Compose with broader OTT/video knowledge where supported rather than duplicating it.

First run a compatibility spike to determine whether the current Synlynk version can load an independently maintained pack, select relevant task context and evaluate its effect. Compare representative tasks with and without the pack against the same evidence and acceptance criteria, with competent human review. Measure correctness, completeness, rework, time and cost. Add executable verification only when useful, permissioned and audited; pin validated pack versions for customer delivery.

The Roku pack may be open community material or a Synlynk-owned commercial asset; that choice remains open. Customer source, contracts, private rules and architecture must not enter the reusable pack without explicit authorization.

## Platform assumptions and validation gates

Synlynk has repository scanning, Graphify integration, a domain-pack loader and inspection commands. The [multi-layer pack strategy](2026-11-30-multi-layer-pack-and-maps-strategy.md) also describes planned external composition, managed-project governance and a signed registry; those plans are not evidence that the full managed workflow is available today.

Before scaling beyond the pilot, verify:

- Language coverage, cross-repository linking, performance and cost across the customer's estate; inferred graph edges require evidence.
- Customer-specific graph and index storage, access controls, isolation, retention and deletion. The documented Graphify mesh has a machine-global default location.
- Source-level provenance, revision tracking, selective retrieval, change detection and human review of knowledge.
- External pack loading, task selection, version pinning, composition and applicable signing and permission controls.
- Feasibility of identity, playback, DRM, advertising and observability on the customer's intended devices and services.
- Operational ownership, customer approval gates and service levels for a managed release and ongoing support.

Treat gaps as explicit Synlynk or engagement work. Do not assume proposed capabilities, estimates or feature parity have already been validated.
