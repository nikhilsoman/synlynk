---
status: implemented
---

# Domain Pack Creator and Updater Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (dispatched via `synlynk dispatch`) or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.
>
> **Status: PROPOSAL.** Assigned to the owner for approval. No stories are dispatched until the owner approves this plan; stories are created GOVERNS-linked once it is committed.

**Goal:** Ship the local Domain Pack Creator and Updater (spec: `docs/superpowers/specs/2026-12-17-domain-pack-creator-updater-design.md`, gh:#5339) so new and updated packs activate only after independent cross-harness review plus workspace-owner approval of the same immutable bytes.

**Architecture:** Additive modules around the shipped v2.0 loader (`synlynk/domain_pack_schema.py`, `synlynk/domain_pack_loader.py`, `synlynk/domaingraph.py`). Drafts live in a workspace staging area outside loader search paths, are immutable and addressed by digest, and become visible only via an atomic single-pointer generation switch under a workspace lock. Everything works offline; no paid spend by default.

**Tech Stack:** Python 3 stdlib only, pytest, existing `synlynk domain` CLI (`synlynk/domain_cli.py`, `synlynk/cli.py`).

## Owner sign-off carried in (2026-12-17)

All five Section 7 recommendations are accepted: reference pack `mobile_applications`; explicit workspace enrollment (local overrides reviewed on import, new managed workspaces default to approved built-ins); independent QA reviewer plus workspace owner, invalidated on candidate/lock/baseline/policy change, architect input for contract or permission-boundary changes; zero default paid spend with an optional per-run ceiling; explicit local drift check first.

## DECIDE-panel preconditions (plan constraints)

1. **Offline cross-harness approval authority.** A TTY and the absence of `SYNLYNK_GH_ROLE` prove neither workspace ownership nor reviewer authority, so they are only a secondary friction check. The trusted offline sources are: (a) **workspace-owner identity** from a local `owners` list in `.synlynk/workspace.json` plus the git identity recorded at enrollment; the approver must match an entry, and enrollment itself is an owner-only action; (b) **reviewer role/harness/model** read from the job record in the workspace `state.db` (`cost_entries` row for the reviewing job id), never from a self-asserted file field. The gate verifies the review record's job id exists, that its harness AND model differ from the drafting job's harness AND model, and that the candidate digest in the record equals the staged bytes. Tests: contributor with a TTY but not in `owners` is refused; missing or forged job id is refused; same harness with a *different model* is refused (harness must differ, per repo policy); same model on a different harness is refused. Cryptographic signing remains out of scope for v0.44.0 (cut list).

   **Job binding.** The reviewing job id alone is insufficient. The gate reads the trusted `state.db` job record and requires: job status completed with a passing review result; reviewer role `qa` (plus `architect` when the candidate changes a contract or permission boundary, per spec §3); and the job's recorded workspace, candidate digest and lock digest equal the staged candidate. Self-supplied digests inside the review record are ignored. Negative tests: unrelated cross-harness job id; ineligible role (`dev`); incomplete or failed job; job-attested candidate digest mismatch; job-attested lock digest mismatch.

   **Owner enrollment and tamper resistance (explicit trust boundary).** v0.44.0 is a local-first workspace, so authority rests on the **owner's OS account**, not on git identity or any repo-resident file. (1) *First initialization:* `synlynk init` run by the OS user creates the workspace state under `~/.synlynk/workspaces/<name>/` (mode 0700, owned by that user) and writes the first owner enrollment record there; the gate refuses to run if that directory or `state.db` is not owned by the invoking OS user or is group/world-writable. (2) *Subsequent approval:* `synlynk domain approve` authenticates the invoking OS user against the recorded owner uid and requires a TTY confirmation; git `user.name`/`user.email` are display metadata only and never authorize. (3) *Integrity:* `owners` in `.synlynk/workspace.json` is advisory and ignored for authorization; the authoritative list and its enrollment records live only in the owner-owned `state.db`, and any mismatch between the repo file and `state.db` is reported but never trusted. (4) *Out of the v0.44.0 threat model:* a contributor who can already act as the owner's OS user or write the owner's `~/.synlynk/` can approve; defending against that requires owner-held signing keys, which stay on the cut list and are raised as an explicit owner sign-off item. Tests against these real boundaries: workspace dir owned by another uid fails closed; group/world-writable state dir fails closed; a repo-file `owners` edit grants nothing; matching an enrolled owner's git identity grants nothing; non-owner OS uid refused; no TTY refused.

2. **Cut list (fixed up front).** Out of scope: hosted adapter (v0.46.0 seam only, contracts exposed but unimplemented), scheduled drift checks, signature/PKI approval, v2.1 multimodal lineage fields beyond taxonomy/compat, any second reference pack, network evidence collection (only supplied snapshots).
3. If time pressure forces a cut, drop in this order: Task 4 rollback UX polish, then composition overlay collision diagnostics. Never cut review gating, digest binding, fail-closed enrolment, or the budget bound.

## File structure

| File | Responsibility |
| --- | --- |
| `synlynk/domain_pack_schema.py` (modify) | Four manifest types (`industry_core`, `domain`, `infra_provider`, `business_tool`) with owner-scoped overlays, SemVer rules, supported schema/interface ranges |
| `synlynk/domain_pack_composition.py` (new) | Deterministic lock + composition of semantic packs (`industry_core`, `domain`) and owner-scoped overlays |
| `synlynk/domaingraph.py`, `synlynk/pack.py` (modify) | Compile a composed artifact; enforce the 1,500-token aggregate slice ceiling |
| `synlynk/domain_pack_creator.py` (new) | Evidence manifest, staged draft, validation record, spend budget |
| `synlynk/domain_pack_activation.py` (new) | Review record, approval, generation pointer, lock, idempotent switch, rollback record |
| `synlynk/domain_pack_updater.py` (new) | Drift check, replacement draft, semver classification, old/new comparison |
| `synlynk/domain_pack_loader.py` (modify) | Managed-workspace fail-closed resolution; legacy resolution for unenrolled workspaces |
| `synlynk/domain_cli.py`, `synlynk/cli.py` (modify) | `domain draft|validate|review|approve|activate|drift|upgrade|rollback|enroll` |
| `synlynk/packs/reviews/mobile_applications.json` (new) | Preserved review record for the bundled reference |

## Task 1: Taxonomy and compatibility (spec S1)

**Files:** Modify `synlynk/domain_pack_schema.py`; Test `tests/test_domain_pack_schema.py`.

- [ ] **Step 1: Failing tests.** Add tests: a manifest declaring `pack_type` in each of the four spec types (`industry_core`, `domain`, `infra_provider`, `business_tool`) validates; unknown type raises `ValidationError`; a deployment overlay is accepted only when scoped to its owning pack ID; capability declarations (`infra_provider`, `business_tool`) are inert: any field that attaches a tool, command or permission is rejected; the shipped `mobile_applications.json` and `software_generic.json` (schema 2.0, no `pack_type`) still validate unchanged (phased compatibility); a pack version must be valid SemVer; supported schema range check rejects 3.x.
- [ ] **Step 2: Run** `python3 -m pytest -q tests/test_domain_pack_schema.py` and confirm the new tests fail.
- [ ] **Step 3: Implement.** Add optional `pack_type` (one of the four spec types; absent means legacy v2.0 domain pack), optional `overlay_of` (owner pack ID), `requires` (list of `{id, range}`), and `interfaces` (versioned, with explicit owner) to `DomainPackV2`; extend `validate_pack_dict` accordingly. Capability metadata is data only: reject any field that names an executable command in a draft context.
- [ ] **Step 4: Run** the schema tests plus `tests/test_domain_pack_loader.py` (regression). Expected: all pass.
- [ ] **Step 5: Commit** `feat: domain pack taxonomy and compatibility ranges (gh:#5339)`.

## Task 2: Locked composition (spec S2), depends on Task 1

**Files:** Create `synlynk/domain_pack_composition.py`, `tests/test_domain_pack_composition.py`, `tests/fixtures/domain_packs/composition/` (fixture-only `industry_core` and overlay); Modify `synlynk/domaingraph.py`, `synlynk/pack.py`.

- [ ] **Step 1: Failing tests** for: lock entries carry namespaced IDs, exact versions and SHA-256 digests of canonicalised bytes (sorted maps, UTF-8, normalised line endings); resolution uses only local artifacts; dependencies apply before consumers with pack ID as the topological tie-breaker (assert exact order on a diamond fixture); identical pinned inputs yield byte-identical composed artifact AND identical compiled graph indexes when map/file enumeration order, roots and mtimes are permuted; duplicate IDs with differing digests are rejected; semantic array order is preserved; cycle, missing pin, incompatible interface, overlay collision each raise a specific error; composed prompt slice never exceeds 1,500 tokens (use `estimate_pack_tokens`).
- [ ] **Step 2: Run** and confirm failures.
- [ ] **Step 3: Implement** `compose(core, reference, overlay, lock) -> ComposedPack` with canonical JSON serialisation (sorted keys, fixed separators) and a lock recording each input's sha256. No timestamps in the artifact. Extend `domaingraph.compile` to accept a `ComposedPack` and keep the single-pack path byte-compatible.
- [ ] **Step 4: Run** composition + existing `tests/test_domaingraph*.py`. Expected: pass.
- [ ] **Step 5: Commit** `feat: deterministic locked domain pack composition (gh:#5339)`.

## Task 3: Local Creator and review gate (spec S3), depends on Tasks 1-2

**Files:** Create `synlynk/domain_pack_creator.py`, `synlynk/domain_pack_activation.py`; Modify `synlynk/domain_pack_loader.py`, `synlynk/domaingraph.py` (sidecar load at line 178-180) , `synlynk/pack.py` (direct sidecar read at line 538), `synlynk/domain_cli.py`, `synlynk/cli.py`; Test `tests/test_domain_pack_activation.py`, `tests/test_cli_domain.py`, `tests/test_pack.py`. Managed consumers (`pack.py`, `domaingraph.py`) resolve only the verified generation pointer and fail closed on a missing or invalid approval; they never fall back to a legacy `.synlynk/domaingraph.json`. Add a stale-legacy-sidecar fixture exercised during activation and rollback: a legacy sidecar left in place must not be read by a managed workspace.

- [ ] **Step 1: Failing tests (lifecycle):** a staged draft is invisible to `load_domain_pack` and dispatch; activation without review fails; review by the same harness+model as the drafter fails; approval for different bytes (tampered candidate, changed lock, changed baseline revision or policy version) fails and requires fresh approval; two concurrent activations leave exactly one complete generation visible; interrupted write leaves the prior generation; retry of a completed switch is a no-op; network-denied run succeeds; exhausted budget aborts before execution, retries charge the same allowance; boundary tests at exactly the limit and one over for spend, tokens, input size and retries; the build request round-trips through JSON with a stable digest; unmanaged workspaces keep legacy resolution; enrolled workspaces fail closed on missing/invalid approval.
- [ ] **Step 2: Run** and confirm failures.
- [ ] **Step 3: Implement.** Staging dir `.synlynk/domain_packs/staging/<sha256>/` (read-only after write). Generation dir plus a single pointer file replaced with `os.replace` under an `fcntl` workspace lock; readers resolve the pointer once per operation. Review record fields: workspace, candidate digest, lock digest, expected prior revision, validation results, policy version, reviewer role and harness, human approver identity, decision. `synlynk domain approve` checks the approver against the owners list and the recorded job records (precondition 1); the TTY/role-token check is an additional guard only. Evidence manifest fields per claim: source ID, publisher, publication date, retrieval date, sha256, license, applicability, claim IDs, stale/unsupported flags. Validation output records command, exit status, artifact digests and fixture-suite results. The versioned **build request** (drafted candidate, pinned evidence, lock, builder version, budget) is a serialisable dataclass implemented here with schema tests, so a future hosted adapter reuses it unchanged. Limits: default 0 paid spend, optional `--max-spend`, plus explicit `--max-tokens`, `--max-input-bytes` and `--max-retries`; reserve estimated cost before execution, charge retries against the same allowance, abort on unmeterable spend.
- [ ] **Step 4: Run** `python3 -m pytest -q tests/test_domain_pack_activation.py tests/test_cli_domain.py tests/test_domain_pack_loader.py tests/test_pack.py`. Expected: pass.
- [ ] **Step 5: Commit** `feat: local domain pack creator and review gate (gh:#5339)`.

## Task 4: Updater and rollback (spec S4), depends on Tasks 2-3

**Files:** Create `synlynk/domain_pack_updater.py`, `tests/test_domain_pack_updater.py`, `tests/fixtures/domain_packs/upgrades/`; Modify `synlynk/domain_pack_activation.py`, `synlynk/domain_cli.py`, `synlynk/cli.py`.

- [ ] **Step 1: Failing tests:** drift check against the active lock changes zero active bytes and reports expired/missing evidence and incompatible dependencies; patch/minor/major classification boundaries; same-version content change rejected; breaking change requires migration guidance plus explicit owner acceptance; import of shipped `mobile_applications` 1.0.0 then an additive minor update keeps task and stack behaviour; failed verification retains current revision; rollback restores the exact former lock and graph bytes and records reason, actor and from/to digests; rollback re-checks digests and current policy eligibility.
- [ ] **Step 2: Run** and confirm failures.
- [ ] **Step 3: Implement** `drift_check(workspace)`, `classify_change(old, new)`, `draft_replacement(...)` (migrations operate on copies), `compare(old, new, frozen_workspace)`, and `rollback(target_generation, reason, actor)` reusing the Task 3 gate.
- [ ] **Step 4: Run** updater + activation tests. Expected: pass.
- [ ] **Step 5: Commit** `feat: domain pack updater and rollback (gh:#5339)`.

## Task 5: Reviewed reference and release evidence (spec S5), depends on Tasks 1-4

**Files:** Modify `synlynk/packs/mobile_applications.json`, `pyproject.toml`; Create `synlynk/packs/reviews/mobile_applications.json`, `tests/test_domain_pack_lifecycle.py`.

- [ ] **Step 1: Failing test:** one end-to-end CLI flow from local snapshots through draft, validate, independent review, owner approval, activation, upgrade and rollback; asserts the bundled review record exists, matches the source revision digest, and is included as package data.
- [ ] **Step 2: Run** and confirm failure.
- [ ] **Step 3: Implement.** Add the review record (independent cross-harness reviewer and owner sign-off on the exact source revision); add `packs/reviews/*.json` to package data. Existing built-ins remain trusted release baselines.
- [ ] **Step 4: Run** the lifecycle test and `python3 -m pytest -q` for the touched modules. Expected: pass.
- [ ] **Step 5: Commit** `feat: reviewed mobile_applications reference and lifecycle evidence (gh:#5339)`.

## Release gate (before v0.44.0)

S1-S5 landed; approved decision linked to the local Creator goal and the taxonomy work; offline rehearsal captured with the reference pack, review record, deterministic fixture results and rollback evidence. Dispatch dry-run instructions must say `pytest -q` (not `-v`) for full-suite verification.

## Self-review

- Spec coverage: taxonomy (T1), composition and 1,500-token ceiling (T2), staging/review/activation/budget/fail-closed (T3), updater/semver/rollback (T4), reference pack and release evidence (T5). Hosted seam is a cut-list item; build-request contract is exposed as data only in T3.
- Dispatch rules: implementers Agy/Grok/Codex; reviewer must differ in harness and model from each task's implementer; Claude reviews and deploys only.
- Cost envelope: five tasks, estimate $3 or less per task under the per-job cap.
