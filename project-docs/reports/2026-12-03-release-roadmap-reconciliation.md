# Release and roadmap reconciliation - 2026-12-03

## Scope and authority

This is a point-in-time reconciliation of local Git tags, `VERSION`, the
canonical workspace database (read-only), and the checked-in roadmap. It does
not certify publication to GitHub or PyPI. The database is live and may change.
Arc status is planning state; it is not proof that its contents shipped in a
particular package. The migration copied prior arc labels into release anchors,
including labels that were tentative or were not package versions.

## Confirmed release facts

- `VERSION` is `0.40.0`; local tag `v0.40.0` names Domain Pack Framework v2.0
  and Tri-Graph Architecture and points to `8f8f9f62`.
- `v0.39.7` points to that same commit. The release-framework design and
  gh:#5647 identify it as a spurious later tag, not evidence that the Review
  findings + CI health arc was released. Preserve the historical tag pending
  any separately approved release decision.
- `website/src/_data/release.json` says `0.40.0`. Its release date differs from
  the local tag date, so neither date alone certifies a publication time.
- The 2026-12-02 framework design records nine historical PyPI gaps and an
  explicit non-goal of retroactive publication. This report did not re-query
  PyPI or reclassify those gaps.

## Canonical arcs versus the checked-in projection

The canonical database reports schema version 43 and `arc-N` identities. The
checked-in `project-docs/roadmap.md` still displays the former version-shaped
labels. It is a stale projection, not the authoritative current arc inventory.
The supported renderer does not currently display release anchors, and the
supported CLI cannot set them (gh:#5691). Do not hand-edit the generated file.

| Canonical arc | Migrated anchor | Current DB status | Theme / reconciliation |
| --- | --- | --- | --- |
| arc-1 | release-framework-spec | in_progress | Markdown sidecar decision; anchor is not a release version. |
| arc-2 | v0.26.8 | shipped | Developer experience and context compaction. |
| arc-3 | v0.26.9 | in_progress | Durable platform health and performance; ongoing work, not an overdue package release. |
| arc-4 | v0.26.10 | planned | Historical issue backfill and GOVERNS reconciliation. |
| arc-5 to arc-9 | v0.36.1 to v0.38.3 | shipped | Roadmap Studio, bookkeeping, and harness routing/parity; migrated labels are not independently verified release contents. |
| arc-10 to arc-16 | v0.39.0 to v0.39.6 | shipped | FTUE, Hetzner orchestration, harness routing, cost capture, packaging, review testbed, maintainer autonomy. |
| arc-17 | v0.39.7 | planned | Review findings and CI health; the duplicate tag does not establish shipment. |
| arc-18 | v0.39.8 | in_progress | Fleet analytics, dispatched review outcomes, dispatch/worktree reliability. |
| arc-19 | v0.39.9 | planned | Strategy and architecture reviews. |
| arc-20 | v0.40.0-legacy | in_progress | Core + Personal GA: VM onboarding, handover ledger, support loop, Personal edition defaults. Not the v0.40.0 tagged release. |
| arc-21 | v0.40.0 | shipped | Domain Pack Framework v2.0 and Tri-Graph Architecture; corresponds to the local tag's named theme. |
| arc-22 | v0.40.1 | planned | Fly Dev Boost and spend controls. |
| arc-23 | v0.40.2 | planned | Local harness and zero-risk distribution. The old generated roadmap calls this in progress, demonstrating projection drift. |
| arc-24 | v0.41.0 | planned | Multi-repo autonomous delivery for rxcc, vdowrx, and hitchcock. |
| arc-25 | v0.41.1 | in_progress | Charter v3 schema unification and decision backfill. |
| arc-26 | v0.41.2 | in_progress | Code graph fidelity and role-identity Git. The old projection calls this planned. |

The old roadmap also presents individual backlog items under these headings;
they should be checked against their current goal/story records before any
closure or release claim. Unplaced/unresolved goals are not represented in the
table. The observed placement counts were 88 placed, 33 unplaced, 37 unresolved,
and one post-launch; they are a snapshot, not a diagnosis of individual goals.

## Existing tracked follow-through

- gh:#5690 records a P0 release commit/tag failure, non-atomic closeout, and a
  mismatch between closeout's arc lookup and the new anchor model. Avoid using
  automated release closeout as evidence of shipment until resolved.
- gh:#5691 records the missing release-anchor CLI writer and roadmap rendering.
  Fixing the projection is necessary before the generated roadmap can clearly
  convey current arc identities and historical anchors.
- gh:#5692 records prerelease parsing and release-list pagination gaps; gh:#5694
  tracks ambiguous guard no-op visibility. These limit release assertions.
- gh:#5647 is the parent release-framework issue. The spec intentionally
  separates roadmap placement from the hard story-to-goal dispatch gate; do not
  use this reconciliation to weaken linkage or guess unplaced goal assignments.

## Safe reconciliation boundary

Retain current arc identities and goal links. Treat anchors as historical
planning labels until verified against release evidence; in particular do not
automatically convert future-looking anchors into promised release versions or
close arc-17 based on the duplicate tag. Resolve the tracked release and
renderer defects, then regenerate the roadmap through the supported workflow
and verify the result against canonical state. Any new release scope, tag
deletion, or goal re-placement requires its own evidence and decision.
