<!-- generated - source of truth is state.db -->
---
decision_id: dec-74b3fb31
topic: "Should the Domain Pack Creator and Updater design (docs/superpowers/specs/2026-12-17-domain-pack-creator-updater-design.md, goal-4459c851, gh:#5339) proceed to an implementation plan as written?"
date: 2026-12-17
panel: [claude, agy, codex]
status: approved
---

## Topic
Should the Domain Pack Creator and Updater design (docs/superpowers/specs/2026-12-17-domain-pack-creator-updater-design.md, goal-4459c851, gh:#5339) proceed to an implementation plan as written?

## Panel Inputs

### claude
[model=sonnet; version=2.1.351 (Claude Code)]

**Position: proceed to an implementation plan, with five amendments folded into the plan. The spec doesn't need a rewrite.**

**Strengths**
- The spec is grounded in shipped code. It names the real files, cites the prior v2 and v2.1 decisions, and its gaps match what the loader and CLI lack (staging, provenance, review record, rollback).
- The core safety design is sound:
  - Staged candidates sit outside the loader search paths.
  - Approval binds to immutable digests.
  - Activation is one atomic pointer swap.
  - The spec requires cross-harness review plus human approval.
  - Capability packs are inert.
  - The cost bounds are explicit.
- Scope is disciplined. It ships one reference pack (`mobile_applications`), keeps the hosted surface at v0.46.0 behind a clean seam, and leaves executable bindings out.
- The S1–S5 dependency chain is linear and testable. The fixture plan covers determinism, tamper, concurrency and offline cases.

**Risks to address in the plan**
1. **Scope vs. v0.44.0.** The spec bundles four pack types, lock manifests with SHA-256 digests, composition, a Creator, an Updater, rollback and a managed-workspace enrollment model. S3 and S4 are heavy, and S3 touches the loader and CLI, which are shared hot paths. The plan should size S3 and S4 and name what gets cut if the release slips. My candidate cuts are composition-overlay edge cases and the Updater's major-version migration flow.
2. **Schema gap.** The validator accepts only 2.0, while the spec depends on v2.1 fields. S1 must say whether it ships a 2.1 validator or a narrower additive 2.0 extension. The spec says "the proposed typed validator," which is vague.
3. **Fail-closed enrollment.** Moving a workspace from legacy resolution to managed resolution is the highest-regression step. Add a test that unmanaged workspaces resolve exactly as before.
4. **Self-referential review.** S5 requires a cross-harness review of the bundled reference pack. The plan should state which harness and model reviews it and who implements it. This is the #5355 solo-harness gap again.
5. **Governance.** Per CLAUDE.md, link the stories to goal-4459c851 and the parent issue #5339 when the plan is saved. The release gate also wants the decision linked, and `decide --record` has the goal_id NULL bug (#5792), so check that link by hand.

**Verdict:** The design is coherent and conservatively scoped, and its invariants are testable. Proceed to a plan, with the five items above recorded as explicit plan constraints and the cut list defined up front.

### agy
[model=default; version=1.5.29]

The [Domain Pack Creator and Updater design](file:///Users/nikhilsoman/dev/synlynk/docs/superpowers/specs/2026-12-17-domain-pack-creator-updater-design.md) is well-grounded in the current codebase and ready to advance, subject to locking its open owner questions. Checking [domain_pack_schema.py](file:///Users/nikhilsoman/dev/synlynk/synlynk/domain_pack_schema.py) and [domain_pack_loader.py](file:///Users/nikhilsoman/dev/synlynk/synlynk/domain_pack_loader.py) confirms the spec's baseline assessment: `validate_pack_dict` strictly enforces `"2.0"`, and `load_domain_pack` activates any valid JSON found in workspace, cache, or built-in paths without staging, provenance, or review gates.

The architecture makes strong, pragmatic choices for v0.44.0:
- **Safety and determinism:** Staging outside loader search paths, atomic workspace pointer swaps under lock, fail-closed enrollment, inert capability declarations, and canonicalized SHA-256 lock manifests directly address silent override and non-determinism risks.
- **Tight scope:** Deferring executable bindings, multimodal inference, and hosted runners while defining a clean build-request seam for v0.46.0 keeps S1–S5 tractable. Using `mobile_applications` as the single reference pack and `software_generic` as the regression baseline avoids premature multi-pack churn.
- **Clear verification:** Section 5 defines concrete determinism, SemVer boundary, and lifecycle failure fixtures.

Two points should be tightened before or at plan kickoff:
1. **Owner sign-off on Section 7:** The five owner questions list recommended answers rather than committed decisions. Locking them—especially explicit workspace enrollment, zero default paid spend, and manual drift checks—prevents rework during S3/S4 planning.
2. **Offline vs. cross-harness review:** Section 4 mandates independent cross-harness review for all new and updated packs, while Section 3 emphasizes full offline/local execution. The implementation plan should clarify how cross-harness review is satisfied or bounded when operating in a single-harness offline environment.

**Recommendation:** **Proceed to an implementation plan with minor preconditions**—specifically, record owner sign-off on the Section 7 recommendations and clarify the offline cross-harness review edge case at the start of planning. The core architecture, invariants, and S1–S5 story breakdown are sound as written.

### codex
[model=default; version=codex-cli 0.174.0]

The Domain Pack Creator and Updater has a sound scope for v0.44.0. Local drafting and explicit drift checks keep the first release usable offline. Pinned inputs, inert capability declarations, and atomic activation give the lifecycle clear boundaries. Using the shipped `mobile_applications` pack as the reference exercises a real v2.0 upgrade across Android and iOS. The issue records 27 passing regression tests for the existing domain-pack behavior. [Design spec](/Users/nikhilsoman/dev/synlynk/docs/superpowers/specs/2026-12-17-domain-pack-creator-updater-design.md) · [Issue #5339 update](https://github.com/nikhilsoman/synlynk/issues/5339#issuecomment-7803881847)

Two contracts need to be settled before planning. First, the spec binds approval to immutable bytes and requires rejection of unsigned or tampered records, but leaves the offline trust model undefined. Specify how enrollment establishes owner and reviewer authority, how activation authenticates each approval and verifies reviewer independence, and how policy changes affect rollback eligibility. Hashes establish artifact identity. The approval mechanism must establish who authorized it.

Second, the managed generation needs to govern dispatch end to end. `pack.py` currently reads `.synlynk/domaingraph.json` directly. Routing pack loads through the new pointer would still leave that reader able to consume a legacy sidecar. Require every managed runtime consumer to resolve the same generation once per operation and fail closed when it cannot verify that generation. Add a dispatch-level fixture with a stale legacy sidecar present during activation and rollback. [Current dispatch context reader](/Users/nikhilsoman/dev/synlynk/synlynk/pack.py:536)

**My vote is to revise the design before proceeding to an implementation plan.** Keep the proposed release scope and reference pack. Resolve offline approval authority and managed dispatch resolution in the spec, then obtain owner sign-off and proceed to planning.

## Synthesis
**Where the panel agrees:** All three call the architecture sound. That covers staging outside the loader paths, digest-bound approval, atomic pointer activation, inert capability packs, and the `mobile_applications` reference pack. All three also keep the v0.44.0 scope and the S1–S5 chain. The only split is procedural. Claude and Agy would plan now with conditions. Codex would revise the spec first.

**Why I sided with a narrow revision:** Codex's two points are contract gaps, not planning details. If the plan is written first, S3 and S4 would be sized against an undefined trust model and an incomplete resolution path.
- **Offline approval authority:** Digests prove which artifact was approved. They don't prove who approved it. The spec needs to say how enrollment establishes owner and reviewer authority and how activation checks reviewer independence. Agy's offline vs. cross-harness-review question and Claude's solo-harness concern (#5355) are the same gap. The same section should say how rollback eligibility changes when policy changes.
- **Managed dispatch resolution:** `synlynk/pack.py:536` reads `.synlynk/domaingraph.json` directly. Routing only the loader through the new pointer would leave a stale legacy sidecar as a bypass. The fix is to resolve the managed generation once per operation in every consumer and fail closed. This pairs with Claude's unmanaged-workspace regression test.

**Carried into the plan, with no spec change needed:**
- S1 states whether it ships a 2.1 validator or an additive 2.0 extension.
- S3 and S4 are sized, with a cut list defined up front. The candidates are composition-overlay edge cases and the Updater's major-version migration.
- The plan names who implements the S5 reference pack and which harness and model reviews it.
- A dispatch-level fixture covers a stale legacy sidecar during activation and rollback.
- The stories link to goal-4459c851 and #5339. The `decide --record` goal_id NULL bug (#5792) means the decision link must be checked by hand.

**Owner sign-off:** Nikhil still needs to sign off on the Section 7 recommendations. These are explicit workspace enrollment, zero default paid spend, and manual drift checks. They stay recommendations until then.

Decision: Do not proceed to an implementation plan as written. Make a narrow addendum to the spec, not a rewrite, that (1) defines the offline approval-authority model, including reviewer independence and rollback eligibility, and (2) requires every managed runtime consumer, including `pack.py`, to resolve one verified generation and fail closed. Then get owner sign-off on Section 7 and write the plan with the amendments above, keeping the v0.44.0 scope and reference pack unchanged.

## Decision
Decision: Do not proceed to an implementation plan as written. Make a narrow addendum to the spec, not a rewrite, that (1) defines the offline approval-authority model, including reviewer independence and rollback eligibility, and (2) requires every managed runtime consumer, including `pack.py`, to resolve one verified generation and fail closed. Then get owner sign-off on Section 7 and write the plan with the amendments above, keeping the v0.44.0 scope and reference pack unchanged.

> Signatures: see 2026-12-17-should-the-domain-pack-creator-and-updat.json

## Owner sign-off (2026-12-17)

The owner accepted all five Section 7 recommended answers as written: reference pack `mobile_applications`; explicit workspace enrollment with local-override review; independent QA reviewer plus workspace owner approval, invalidated on byte/lock/baseline/policy change; zero default paid spend with optional per-run ceiling; explicit local drift check first. Panel preconditions (clarify offline cross-harness review authority, record the cut list) become plan constraints.
