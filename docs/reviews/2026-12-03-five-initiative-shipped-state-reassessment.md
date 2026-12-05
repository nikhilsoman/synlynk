# Reassessment: Five Strategic Initiatives Against Shipped Workspace Identity, Graphify, and State DB Hardening

**Document ID:** `rev-2026-12-03-five-initiative-shipped-state`
**Date:** 2026-12-03
**Status:** Reassessment reference
**Scope:** Align the five strategic initiatives with the shipped W0-W9 workspace-identity program, Graphify v0.22.0, and Sev1 state-database hardening.

## Executive conclusion

The five initiatives remain strategically coherent, but their boundary has changed. W0-W9 is now the identity and authority spine; Graphify v0.22.0 is the derived code-context substrate; and state-db hardening is a release invariant rather than a supporting reliability task. Future work should compose on those three foundations and must not create a second workspace identity, a second graph of record, or a second state store.

The reassessment yields five decisions:

1. **Workspace identity and multi-repo truth — retain as the foundation.** W0-W9 resolves the product/workspace/type/worker vocabulary, product-scoped identity, member grants, policy boundaries, runtime surfaces, packs, and hosted Vizor contract. `identity_slug` is the product routing key; UUID `workspace_id` remains an agent-artifact key. Hosted Vizor is a projection and relay, not a replacement `state.db`.
2. **Graphify and bounded context — narrow the claim.** Graphify v0.22.0 supplies AST symbols, callers/callees, communities, and impact slices. It is an optional, refreshable derived index with graceful static fallback, not an authority for product state, identity, or permissions. The sub-3k context pack remains the consumer contract.
3. **Governed multi-agent delivery — keep, with identity-bound authority.** Charters, GitHub App identities, member grants, connector injection, non-author review, and merge authority must resolve through the W0-W9 product contract. A worker may borrow a type; it cannot mint a new durable identity or widen merge authority.
4. **State-db integrity and Sev1 prevention — promote to a hard gate.** Canonical-path registration, atomic registry writes, explicit database modes, copied/relocated identity rejection, and single-writer WAL discipline are part of correctness. Any future sync, hosted cache, or migration must fail closed on ambiguity and may not auto-merge divergent databases.
5. **Hosted/commercial expansion — preserve as a later projection.** Teams, hosted Vizor, MAPs, provider packs, and remote execution can reuse the local contracts, but remain deployment profiles and adapters. They must not fork the local identity, policy, graph, or ledger semantics.

## Evidence alignment

| Initiative | Shipped evidence | Correct current boundary | Status |
| --- | --- | --- | --- |
| Workspace identity | W0-W9 specs and implementation slices; product store, typed agents, policy, members, runtime, packs, hosted Vizor | One product identity and one product graph; UUID agent storage is not the product key | Foundation shipped; remaining hosted/member rollout is explicitly gated |
| Code intelligence | Graphify v0.22.0 consumer contract, `synlynk/graph_schema.py`, discovery fallback, impact and pack consumers | Derived graph only; refresh on commit drift; no identity or authorization decisions from graph data | Shipped substrate |
| Governed delivery | Charters, GOVERNS, App identity, receipts, non-author review and merge policy | Authority follows product/type/member policy; ephemeral workers cannot become principals | Shipped core; continue measured adoption |
| State truth | Canonical registry/path binding, typed `open_state_db`, atomic writes, identity mismatch checks, Sev1 hardening | One canonical writer and fail-closed recovery; no database copy federation or silent reconciliation | Release-blocking invariant |
| Hosted/commercial scale | W9 hosted Vizor design and MAP/pack strategy | Relay/cache/projection over the authoritative product state; adapters are replaceable | Strategic future, not a second core |

## What changes in the roadmap

The roadmap should describe Graphify as an accelerator of the identity-and-delivery spine, not as a parallel strategic pillar. Likewise, state-db hardening should appear beside effect verification, review authority, and capability probing in every release gate. A release that has a rich graph but ambiguous canonical state is not healthy; a hosted surface that cannot name its authoritative product store is not shipped.

The following are explicitly out of scope for this reassessment: merging divergent `state.db` files, moving agent artifacts into the product store without a migration contract, making Graphify mandatory for basic discovery, introducing hosted-only identity semantics, and adding new commercial adapters without a local contract test.

## Verification basis

The implementation evidence for this review is covered by the existing focused suites:

- `tests/test_state_registry.py`
- `tests/test_agent_store.py`
- `tests/test_discovery_graphify.py`
- Graphify consumer contract tests under `tests/`

Those tests should remain the minimum regression set for changes affecting identity, canonical state, or Graphify discovery. Full-suite verification remains required before a release claim.
