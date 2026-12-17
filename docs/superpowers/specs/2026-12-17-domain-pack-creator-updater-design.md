# Domain Pack Creator and Updater

Status: Proposed, pending owner review and DECIDE panel

## 1. Problem and intent

Domain packs are hand-authored today. The checked-in JSON supplies the starting
knowledge, and the domain CLI exposes inspection and status queries
(`synlynk/packs/mobile_applications.json`, `synlynk/packs/software_generic.json`,
`synlynk/domain_cli.py`, `synlynk/cli.py`). A role-run Creator should turn
evidence into a reviewable candidate. An Updater should identify drift and
prepare a compatible replacement. Each activation requires recorded review.

Row 9 of
[`docs/strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md`](../../strategy/2026-12-16-proposed-release-sequence-v0.41.1-to-ga.md)
calls for `goal-pack-taxonomy`, one reference pack, and deterministic
composition and upgrade fixtures in proposed v0.44.0. This proposal defines
the local lifecycle for that row. The hosted v0.46.0 row depends on that lifecycle.

## 2. Current state

| Shipped surface | What the files provide |
| --- | --- |
| v2.0 typed model | `synlynk/domain_pack_schema.py` defines `DomainPackV2`, nested functions, workflows and tasks, and stacks with competencies and tools. `validate_pack_dict` accepts schema version 2.0. |
| Local resolution | `synlynk/domain_pack_loader.py` reads JSON and returns the first valid result by workspace, user cache, then built-in precedence. Validation alone makes a candidate eligible at those paths. |
| Query and compile | `synlynk/cli.py` registers `domain list`, `inspect` and `status`, implemented in `synlynk/domain_cli.py`. `synlynk/domaingraph.py` compiles one pack into code/doc cross-indexes and task metadata in `.synlynk/domaingraph.json`, with mtime reuse and a build timestamp. `synlynk/pack.py` requests a bounded domain context slice of up to 1,500 tokens. |
| Built-in v2 JSON | `synlynk/packs/mobile_applications.json` covers Android/Kotlin and iOS/Swift. `synlynk/packs/software_generic.json` supplies portable software lifecycle guidance. Both are pack version 1.0.0 on schema 2.0. |
| Other packaged formats | `synlynk/packs/agency.yaml`, `synlynk/packs/software-product.yaml` and `synlynk/packs/studio.yaml` define product types loaded by `synlynk/types_registry.py`. `synlynk/domain_packs/software.json`, `synlynk/domain_packs/hitchcock.json` and `synlynk/domain_packs/rxcc.json` are v1 vertical lifecycle and advisory tool data read through `synlynk/domain_packs.py`. `pyproject.toml` includes all three file groups as package data. |

The [v2 design](2026-11-28-domain-pack-framework-v2.md) and its
[implementation plan](../plans/2026-11-29-domain-pack-framework-v2.md) establish
the typed hierarchy, local resolution and Tri-Graph direction. The approved
[v2.1 design](2026-11-30-domain-pack-framework-v2-1-multimodal-and-multi-layer.md)
specifies four pack types, typed interfaces and declarative multimodal lineage.
The shipped validator still accepts only 2.0, and the compiler still takes one
`DomainPackV2` (`synlynk/domain_pack_schema.py`, `synlynk/domaingraph.py`).
The CLI and loader lack staging, evidence provenance, composition, a review
record, and upgrade or rollback commands (`synlynk/cli.py`,
`synlynk/domain_cli.py`, `synlynk/domain_pack_loader.py`).

Design constraints come from the recorded
[v2 adoption](../../../project-docs/decisions/2026-11-29-adopt-domain-pack-framework-v2-0-and-tri.md),
[v2.1 provenance](../../../project-docs/decisions/2026-11-29-domain-pack-schema-v2-1-extending-domain.md),
[multimodal lineage](../../../project-docs/decisions/2026-11-29-domain-pack-schema-v2-1-addition-ingesti.md)
and [interoperability](../../../project-docs/decisions/2026-11-30-multi-domain-pack-interoperability-compo.md)
decisions. Preserve phased compatibility, inert capability declarations,
and versioned interfaces with explicit ownership.

## 3. Design

### Taxonomy and composition

| Axis | Pack type | Owns |
| --- | --- | --- |
| Semantic | `industry_core` | Shared vocabulary and standards |
| Semantic | `domain` | Workflows, task guidance and typed imports/exports |
| Capability | `infra_provider` | Declarative descriptions of infrastructure capabilities |
| Capability | `business_tool` | Declarative descriptions of tool capabilities |

Deployment profiles are overlays scoped to their owner pack. Integrations
implement versioned interfaces. v0.44.0 validates all four manifest types and
composes semantic packs. Capability declarations stay inert and confer zero
permissions. Executable bindings, multimodal inference and a remote registry
are outside this release.

Use namespaced IDs and a lock manifest with exact versions and SHA-256 digests
for all inputs. Resolve only local artifacts. Apply dependencies before
consumers, with pack ID as the topological tie-breaker. Compose via typed,
versioned exports and explicitly declared overlay targets. Reject cycles,
missing dependencies, incompatible interfaces, duplicate IDs with differing
digests, and competing writes to an overlay target. Preserve the order of
arrays whose order is semantic. Canonicalize maps, UTF-8 encoding and line
endings before hashing. Compile the resolved graph in stable order. Keep wall
clock, absolute paths and file mtimes outside content used for artifact identity.

### Creator

| Step | Owner | Output or gate |
| --- | --- | --- |
| Gather evidence | `research` | Read approved local snapshots, repository specimens and standards excerpts. Record source ID, publisher, publication/retrieval dates, hash, license, applicability and claim IDs. Flag unsupported or stale claims for review. |
| Draft | `dev` acting as Creator | Emit declarative JSON, evidence manifest and dependency lock into a workspace staging area outside loader search paths. Evidence is data. Tool names and verification commands cannot execute from a draft. |
| Validate | `qa` | Run the DomainPackSchema check through `validate_pack_dict` in `synlynk/domain_pack_schema.py` for the v2.0 payload and the proposed typed validator for v2.1 fields. Check references, semver, provenance, permissions and composition, then run the fixture suite. Record command results and artifact digests. |
| Review | Independent `qa` on a different harness, then workspace owner | QA reviews the evidence, semantic diff and fixture results. Route interface or permission-boundary changes through `architect` as well. The owner explicitly approves or rejects the exact candidate. |
| Activate | Workspace owner via the local CLI | Recheck both review records and all hashes, verify the expected active revision, then switch the workspace to the approved generation. |

Record workspace, candidate and lock digests, expected prior revision,
verification result, policy version, reviewer role and harness, human approver
identity, and decision. A changed digest, baseline or policy requires fresh
approval. Contributor roles cannot issue owner approval. For a built-in
reference pack, require independent cross-harness review and owner sign-off
on the exact source revision before release. Preserve that review with the
bundled artifact. Existing built-ins remain trusted release baselines.

Keep staged objects immutable and addressable by digest. Treat existing
workspace and cache overrides as import candidates requiring approval on
managed workspaces. Existing unmanaged workspaces retain legacy resolution
until they opt in. After enrollment, a missing or invalid approval or pin
fails closed instead of resolving through the legacy search path. List and
inspect can expose candidates without making them eligible for dispatch.

Prepare a generation containing the active lock, review record and compiled
graph in isolation. Publish it by atomic replacement of one workspace pointer
under a workspace lock. Readers resolve the pointer once per operation.
Retrying a completed switch to the identical generation is idempotent.
Partial compilation, stale baseline, or concurrent activation leaves a
complete reviewed generation visible.

### Updater

1. `maintainer` runs an explicit local drift check against the active lock.
   Compare evidence digests and expiry, supplied dependency snapshots, and the
   supported schema/interface ranges. Report missing sources and incompatible
   dependencies. Drift alone changes zero active bytes.
2. `dev` drafts a replacement from the changed evidence and a pinned baseline.
   Pack versions use SemVer independently of schema revisions. Patch covers
   corrections with unchanged consumer behavior. Minor adds backward-compatible
   optional guidance or interfaces. Major covers removals, incompatible
   changes, or changed behavior of existing contracts. Reject same-version
   content changes. Require migration guidance and explicit owner acceptance
   of breaking changes.
3. Independent `qa` compares old and new packs, compiles both against the same
   frozen workspace, and verifies declared changes and unchanged contracts.
   Fixture updates require review with the candidate. Use the Creator's review
   and activation gate for every replacement.
4. On verification or staging failure, retain the current revision. The owner
   can switch back to a previously approved immutable generation after its
   digests and current policy eligibility are checked. Draft-time migrations
   operate on copies. Rollback reuses the reviewed lock and graph, and records
   the reason, actor and from/to digests.

### Local execution and hosted seam

The full local workflow works with supplied snapshots and a local drafting
role. Any optional source collection happens as a separate, explicit,
budgeted step before drafting. Expose the same versioned build request
(candidate, pinned evidence, lock, builder version and budget) and the same
artifact, validation and review contracts to a future hosted adapter. Accept
the drafted payload as a build input so byte identity does not depend on
regenerating an agent response. v0.46.0 may supply account identity, storage
and a runner through that seam. The hosted surface is outside v0.44.0.

## 4. Invariants

- New and updated packs activate only after independent cross-harness
  review and explicit human approval of the same immutable bytes.
- Identical pinned inputs and builder version yield byte-identical composed
  artifacts and stable functional graph indexes.
- Load, compose, activate and rollback work with network denied. Capability
  metadata cannot attach tools, run commands or grant authority.
- Each drafting or evidence run has explicit limits for spend, tokens, input
  size and retries. Reserve estimated cost before execution, charge retries
  against the same allowance, and abort when a bound is reached or spend
  cannot be metered. Keep composed prompt slices within 1,500 tokens.

## 5. Testing and fixtures

Use `mobile_applications` as the one Creator/Updater reference pack. Its
existing Android and iOS stack data and v2.0 version 1.0.0 supply a real
baseline (`synlynk/packs/mobile_applications.json`). A small fixture-only
`industry_core` and overlay exercise composition without a second release
pack. Preserve `synlynk/packs/software_generic.json` as a regression baseline.

- Composition fixtures pin a core, reference pack and overlay. Permute map
  and file enumeration order, vary roots and mtimes, and assert identical
  artifact bytes plus stable indexes. Cover cycles, missing pins, incompatible
  interfaces, overlay collisions, and the aggregate prompt ceiling.
- Upgrade fixtures start with the shipped 1.0.0 baseline, import it without
  losing task or stack behavior, then apply an additive reference update.
  Verify patch/minor/major boundaries, same-version mutation rejection,
  interface breakage, and restoration of the exact former lock and graph.
- Lifecycle fixtures cover draft invisibility, missing or same-harness review,
  unsigned or tampered approval, stale baseline, concurrent activation,
  interrupted writes, idempotent retry, offline execution and exhausted budget.
  Run one CLI flow from local snapshots through review, activation and rollback.

## 6. Stories and release gate

File footprints below are proposals for implementation after owner and DECIDE
approval.

| Story | Proposed file footprint | Depends on |
| --- | --- | --- |
| S1. Taxonomy and compatibility | `synlynk/domain_pack_schema.py`, `tests/test_domain_pack_schema.py` | Approved spec and implementation plan |
| S2. Locked composition | `synlynk/domain_pack_composition.py`, `synlynk/domaingraph.py`, `synlynk/pack.py`, `tests/test_domain_pack_composition.py`, `tests/fixtures/domain_packs/composition/` | S1 |
| S3. Local Creator and review gate | `synlynk/domain_pack_creator.py`, `synlynk/domain_pack_activation.py`, `synlynk/domain_pack_loader.py`, `synlynk/domain_cli.py`, `synlynk/cli.py`, `tests/test_domain_pack_activation.py`, `tests/test_cli_domain.py` | S1, S2 |
| S4. Updater and rollback | `synlynk/domain_pack_updater.py`, `synlynk/domain_pack_activation.py`, `synlynk/domain_cli.py`, `synlynk/cli.py`, `tests/test_domain_pack_updater.py`, `tests/fixtures/domain_packs/upgrades/` | S2, S3 |
| S5. Reviewed reference and release evidence | `synlynk/packs/mobile_applications.json`, `synlynk/packs/reviews/mobile_applications.json`, `pyproject.toml`, `tests/test_domain_pack_lifecycle.py` | S1-S4 |

Before v0.44.0, land S1-S5, link the approved decision to the local Creator
goal and taxonomy work, and capture an offline rehearsal with the reference
pack, review record, deterministic fixture results and rollback evidence.

## 7. Owner questions

| Decision | Recommended answer |
| --- | --- |
| Which pack should ship as the reference? | Use `mobile_applications` so upgrade fixtures start from a shipped pack and exercise two stacks. |
| When should existing workspaces enter the managed lifecycle? | Require explicit enrollment, review local overrides during import, and default new managed workspaces to approved built-ins. |
| Who can approve a pack and when does approval expire? | Require an independent QA reviewer and the workspace owner. Invalidate approval when candidate bytes, lock, expected baseline or governing policy changes. Require architect input for contract or permission-boundary changes. |
| What should the default cost policy be? | Default to zero paid spend. Allow an owner-configured per-run ceiling with cumulative accounting and bounded retries. |
| When should drift checks run? | Start with an explicit local check. Operators can decide on scheduling after observing drift signal quality. |
