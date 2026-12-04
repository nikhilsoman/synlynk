# Release tracks and independent candidate selection

**Date:** 2026-12-04

**Status:** Proposed amendment for Nikhil's review; not approved for implementation.

**Scope:** Synlynk's own package first, with a product-neutral release model. This proposal takes precedence over conflicting parts of the draft `2026-12-04-release-cut-authorization-and-recovery-design.md`, including default-tip equality, candidate creation, single-active-run scope and pre-tag artifact assumptions. Approval-channel, protected-environment and registry mechanisms are proposed controls whose final design remains unresolved; do not silently inherit contradictory details from that draft. Neither draft authorizes a release.

## Intent and user outcome

Let product work proceed continuously while users choose a predictable level of change. A release is a selected, immutable candidate promoted through evidence-based tracks; planning, dispatch, review, and merging do not depend on assigning work to a release. Stable users receive a deliberately promoted, verified package; preview users explicitly opt into a faster track.

The earlier layered protocol (`2026-09-10-layered-release-autonomous-operations-design.md`) proposed feature worktrees -> `unstable` -> `staging` with a 48-hour soak -> `main` as GA. Epic #1543 and PR #1547 record branch creation and routing work. Current evidence is narrower: `origin/unstable` and `origin/staging` stopped advancing in September; the live worktree resolver prefers `origin/main`; CI retains main/unstable triggers; the testbed can resolve staging/unstable refs; upgrade selects non-prerelease GitHub releases; and the PyPI workflow publishes v-tags. None of those facts proves an enforced 48-hour candidate soak or a user-selectable stable/preview channel. The earlier design remains marked Draft; no explicit retirement decision was found in the inspected record.

### Evidence checked on 2026-12-04

- `.github/workflows/release-pypi.yml` runs on tag push and published release events and has a tag provenance/version guard before PyPI upload. The guard does not check release-cut human authorization or independent QA evidence. Two trigger paths may create competing workflow runs; behavior under an actual concurrent publish has not been verified. `skip-existing: true` must not be treated as proof that the expected artifact was published.
- `.github/workflows/release-vscode.yml` has its own tag/release triggers, does not call that guard, and uses conditional and `continue-on-error` publisher steps. The workflow text alone does not establish active token configuration, rulesets or whether users are actually affected. GitHub branch/tag protection and environment settings require a read-only live audit.
- `synlynk/policy.py` checks the allowed role for `release_cut` and can return `requires_approval` for a named-release rule; the separate `release_authority.requires_human_approval` field is not read by that action's role check. Existing `cmd_release` and the post-release entry point require a complete independent audit before asserting universal enforcement.
- The upgrade code resolves a non-draft, non-prerelease GitHub release, but execution differs: package-manager upgrades for pip, pipx and uv do not uniformly pin the resolved version; a standalone venv may install a Git tag. Preview channel selection, cross-source consistency and actual installer behavior are not yet verified.
- `.synlynk/policy.json` makes `qa` the merge authority and puts cross-harness review provenance in observe mode. A reviewer role name does not itself prove an independently controlled principal or release-verification credential. Existing role-scoped GitHub apps are a starting point, not proof that all release paths enforce principal separation.

The panel's "tag bypass" finding is therefore a missing **human/QA authorization binding**, not an absence of all tag checks. Fixes must cover every configured publisher, not just the Python package.

## Decisions under consideration

| Model | Benefits | Costs / limitation |
| --- | --- | --- |
| Restore long-lived `unstable` -> `staging` -> `main` | Preserves the earlier topology; obvious branch boundaries. | Three moving histories, repeated promotion and backport conflicts; branch names alone do not prove artifact or soak identity. |
| Continuous integration plus immutable candidates and stable/preview channels | Development continues; each candidate has explicit contents, evidence, and promotion state; channels express the user-facing promise. | Requires candidate/channel metadata and explicit distribution, upgrade, and rollback behavior. |
| Candidate-only releases without distinct user channels | Least implementation work initially. | Does not give users an ongoing stable versus preview preference. |

**Recommendation, not a settled user decision:** use continuous integration plus immutable candidates, with snapshot composition as the default and curated release branches for selected fixes/backports. Treat track identity as a product-level policy, not a hard-coded branch name. Maintain stable and opt-in preview channels; choose an integration branch per workspace. This preserves the original safety outcome without presuming the old branches should be revived. A decision on actual adoption, channel cadence, soak threshold, and branch names remains open.

## Proposed workspace-agent operating contract

The human sets product direction and approves a concrete stable release; ongoing planning and execution proceed independently. The release operator owns coordination, not verification of its own work or the authority to grant human approval. Workspace agent identity, executing harness, and model are distinct; policy chooses eligible execution and preserves non-author independence.

| Workspace role | Accountability | Hard boundary |
| --- | --- | --- |
| Maintainer | Accountable release operator: inspect repository health; propose and assemble a candidate; collect readiness evidence; request independent verification; execute only an authorized release; reconcile and escalate uncertain effects. | Cannot self-verify, grant human release authorization, force an immutable artifact, or treat merged work as automatic publication permission. |
| QA | Independent verifier: verify candidate contents, provenance, tests and soak before release; verify actual target artifacts and channel state after publication. Return ready, blocked, or human decision required with evidence. | Must not be the candidate author or release operator; cannot substitute QA approval for required human release approval. |
| TPM | Maintain goals, stories, dependencies, PR state and execution tracking; supply work-state evidence and continue dispatching unrelated work. | No release publication trigger merely because stories or PRs finish; cannot authorize or attest its own release. |
| PM | Assess user impact, timing, known issues and release narrative; present a concise evidence-backed recommendation to Nikhil. | Cannot claim human approval or certify missing evidence. |
| Nikhil / configured human authority | Approve or hold the exact proposed stable release after seeing candidate, version, manifest, verification, risk and targets. | No approval of one candidate implicitly authorizes a changed candidate. |

The release coordinator is an enforcement service invoked by the Maintainer, not a free-form agent instruction. It must validate principal, role, policy, candidate identity, independent QA evidence, and every policy-required authorization at every publication entry point, including CLI, TPM automation, CI and direct helpers. Human approval is mandatory for stable; whether preview may publish automatically after its gates is an explicit policy decision in the review bundle. Verification and provenance are mandatory for both. Verifier evidence is immutable and bound to candidate version, commit/tree, build recipe, artifact digest, policy version, required targets and verification results. QA independence means an independently authenticated principal distinct from candidate author and release operator, not merely a different role label under the same actor. Code review and release verification are separate attestations. An LLM report or exit status alone does not satisfy the verifier contract. After publication, QA verifies actual remote tag, artifact digest, target state and channel state; only confirmed required effects permit release completion. Missing, stale, conflicting, or inaccessible evidence blocks that release and yields an actionable status while unrelated work continues.

Existing charter conflicts must be explicitly migrated: TPM's current `release_trigger` and post-merge instruction must become a candidate-readiness notification, not a tag/release instruction; Maintainer's `release_cut` must mean execute an already-authorized action, never authorize it. The policy and credential checks must enforce these constraints rather than relying on charter wording. A dedicated Release agent is an extraction option if multi-product volume, concurrent trains, distinct credentials, or operational workload justify it; no new role is required for the initial design.

For Nikhil, PM presents one reviewable decision: version and channel, candidate identity and actual constituent changes, QA verdict, meaningful user-facing risks, required targets, and exact action requested. Nikhil may approve or hold; the system must preserve evidence of the actual authenticated approval. Work-start proposal approval is a separate decision and cannot stand in for release-cut authorization.

## Independence and source selection

Goals, roadmap arcs, stories, reviews, and merged changes have their own lifecycle. Release membership is optional and many-to-many. No story is blocked from planning, execution, review, or merge merely because it lacks a release assignment; ordinary governance and safety gates still apply.

Each release candidate records a repository identity, baseline commit, composition mode, source PRs and commits, resulting candidate commit/tree, source-to-cherry-pick mappings, dependency evidence, exclusions, build recipe and target set. For a snapshot, the actual contents are the tree at the selected commit; a release narrative list is never treated as the artifact contents. For a curated candidate, start from a named baseline, apply selected reviewed changes to an isolated release branch, identify dependency and conflict issues, and validate the resulting tree. A cherry-pick creates a new commit identity; preserve both source and resulting SHAs and review evidence. Never silently omit a dependency or claim exclusion solely from a curated list.

The candidate is frozen at a concrete commit/tree and manifest digest. New commits on the integration branch do not invalidate it. Changing candidate content or its build recipe produces a new revision with fresh tests, soak evidence, and any approval required by that track; a release operator can select an older valid candidate even after unrelated work advances. A curated candidate need not equal or be an ancestor of the current integration tip, but every selected source change, baseline, and exception must be traceable and authorized under the workspace policy.

## Tracks, distribution, and user experience

Track states are separate from Git branches and package versions: `integration` (internal work), `candidate` (frozen release under test/soak), `preview` (opt-in distribution), and `stable` (deliberate production promotion). A branch may help assemble a candidate but is not itself proof of promotion. Each transition records the candidate family and exact immutable revision, required target artifacts, verification evidence, policy version and actor. A failure or candidate change resets only the affected candidate's evidence, never freezes unrelated execution.

For Synlynk's Python distribution, stable installs and upgrades must resolve only stable, verified releases by default. Preview is an explicit opt-in with visible installed channel, exact version, and an easy switch back. Use package-index-compatible pre-release versions for preview and test the actual pip/pipx/uv resolution behavior; a PyPI pre-release and a GitHub prerelease are separate states that must agree. Do not relabel a published prerelease as a final version: a final version is a distinct immutable package. If binaries differ because final version metadata changes, build and verify the final artifact separately; record its relationship to the source candidate and do not assert byte-identical promotion without hash evidence. Users pinned to a version or constraint must not be silently upgraded across channels.

Preview and stable artifacts with different version metadata are separate immutable candidate revisions in a linked candidate family, each with its own tree/commit, version, artifact hashes, target verification, and human release authorization when policy requires it. Re-run candidate tests for the stable revision. Soak evidence may carry forward only under an approved rule that identifies unchanged inputs and the limits of that evidence; otherwise the stable revision needs a fresh soak. The exact carry-forward rule is a decision, not an existing guarantee.

The proposed initial artifact handoff is build once before publication in trusted isolated CI, retain the content-addressed artifacts and test/QA evidence, obtain any required human authorization bound to those hashes, then promote those same files without rebuilding. CI publication must verify the authorization and hashes before upload. If the chosen publisher cannot promote prebuilt artifacts or verify approval without creating a public tag first, implementation must stop and return a revised design; do not claim that a prepublication approval covered hashes that did not exist yet.

A trusted, authenticated channel record must map each track to exact version, candidate, required targets, artifact hashes, promotion evidence, policy version, and withdrawal/yank status. Upgrade must verify this record and reconcile it with the package index; a highest-version query alone cannot establish stable verification. If the record or required corroboration is unavailable, preserve the installed version and report the inability to determine a safe upgrade; never silently fall back to an unverified newer version. Phase 1 may use an operator-maintained, signed manifest as the record, but user-facing verified upgrades must not be enabled until its distribution, bootstrapping and trust verification are implemented and tested; an internal manifest alone is not sufficient. A hosted or general-purpose registry is not a phase-1 requirement. Exact storage, trust roots, offline behavior and key rotation require concrete design and tests before enabling user-facing verification.

Define support window, security patch/backport policy, compatibility, migration reversibility, withdrawal/yanking, and rollback guidance per channel. Never overwrite a published artifact or delete/replace a tag to simulate rollback. Record publisher, artifact hashes and target verification; allow users to pin or downgrade only where dependency and state-schema compatibility permit. Emergency patches branch from an affected supported stable baseline and are also applied to the integration line as appropriate.

## Gates and cadence

Each candidate needs scoped tests against its exact tree and artifacts, independent review, provenance, and policy checks. Stable promotion additionally requires human authorization of the exact candidate, configured required targets, and successful candidate-specific soak evidence. The earlier 48-hour target and zero Sev1/Sev2 rules are the historical proposal, not demonstrated current enforcement or an automatically approved new SLA. Define duration, health signals, waivers, and how a candidate-specific failure resets the soak in the implementation plan after human decision. Preview may use a different explicitly configured gate, but never bypasses identity, artifact integrity, or its own documented safeguards.

Cadence is a user-facing contract and can differ per product and track. Proposed default: preview advances when its gates pass; stable advances on an explicitly chosen cadence or authorized emergency patch, with no automatic promotion merely because a timer elapsed. No dates or frequency are committed by this draft.

## Authorization and recovery amendment

Keep the prior draft's separation between work-start authorization and human release-cut authorization, its probe-before-retry principle, and its durable run/evidence ledger. Bind publication authorization to `(repository, track, version, candidate commit/tree, artifact manifest digest, required targets, policy version)`. A new integration-branch tip alone never invalidates an approved candidate. A changed candidate, target set, recipe, expiry or revocation does. Claims, retries, and evidence must prevent duplicate or divergent irreversible effects.

Use one release coordinator for CLI, automation, TPM and CI entry points. Probe the exact branch, tag, GitHub release, package artifacts and workflow runs before retrying an uncertain effect; stop on conflicting identity. Record DB and external closeout separately. A required target's pending, failed, or unknown outcome cannot count as verified. The GitHub/PyPI tag trigger must not publish a stable artifact ahead of the stable gate. Publication, promotion and channel activation are separate effects: define the actual GitHub/PyPI mechanism and required permissions in the approved implementation plan, with server-side protections, no raw host-auth fallback, and no implied ability to republish an existing version.

The original draft's single-active-run-per-repository constraint must be reconsidered for independent tracks and maintained release lines. The proposed invariant is one active publisher per immutable version/target and atomic channel-pointer transitions with compare-and-swap; separate candidates and backport lines may prepare concurrently. Cross-channel promotion must refer to explicit candidate revisions and must not overwrite another run's evidence. Exact lock scope, crash recovery, version ordering, and operator arbitration need a validated implementation design. CI must independently validate the signed authorization/actor, policy version, exact tree and resolved build inputs, required targets and resulting artifact hashes; a yanked or missing artifact blocks verified promotion and triggers reconciliation.

Do not equate `goal complete`, `candidate includes change`, `package published`, and `feature enabled`. Goal-to-candidate links may span multiple candidates and products. Close only the specific verified release/target records; update goal state only under its own completion criteria. Channel promotion must not automatically mark every goal in a roadmap arc complete.

## Phased rollout and safety

The recommendation is intentionally staged. Phase 0 must not stop normal planning, execution or PR merges. It can block real releases and hotfix publication until a safe authorized path exists; report this operational consequence explicitly. No actual release is authorized by this document. Costs below are planning categories, not estimates or approved budgets.

### Phase 0: contain publication bypass and inventory

- Identify all paths able to create a tag, GitHub release, PyPI distribution or VS Code distribution, including direct CI triggers, TPM and `--post-release`. Implement a common fail-closed publication boundary and server-side enforcement before enabling autonomous publication; do not assume a local CLI check can guard direct tag pushes.
- Record a read-only inventory of branch/tag protections, roles and independently controlled credentials, published artifacts and current installation sources. Preserve old branches and releases. A release may be blocked by missing authorization/evidence; work execution is unaffected.
- Cost dimensions: identity/ruleset configuration, engineering and test time, and CI checks. Establish a baseline and operator-approved budget in the plan.

### Phase 1: one independently verified stable snapshot

- Use one immutable snapshot candidate, an operator-maintained authenticated manifest, a trusted prepublication build-once artifact handoff, independent QA verification, exact human stable approval, and probe-first recovery. Rehearse with local bare Git remotes and fake package/GitHub services. Keep candidate selection, verification, approval, publication and actual target verification separate.
- A verifier identity must be independently authenticated and controlled from the release operator. Where that cannot be established, report the gap and block the real release; app role names or a second model alone are insufficient. Define evidence signing, revocation and trust roots in a committed implementation design before claiming this gate works.
- Cost dimensions: build/test minutes, temporary artifact storage/retention, verifier execution, human review and any soak infrastructure. Measure one rehearsal before committing to a cadence or per-release budget.

### Phase 2: optional preview track

- Add opt-in preview only after testing version resolution and source selection for pip, pipx, uv, standalone and editable installs. Define how signed channel records are distributed, bootstrapped, rotated and verified offline. Ensure a preview package and final package are separate immutable versions with separately verified hashes; carry soak evidence forward only under an approved, testable rule.
- Cost dimensions: a second release track, channel metadata, additional test and storage runs, plus support and upgrade complexity. Stable behavior remains the default.

### Phase 3: justified expansion

- Add curated candidate assembly/backports, independent product trains, automated promotion or cross-repo/domain extensions when usage and evidence justify their complexity. Keep the ability to make a deliberate exceptional hotfix available only through an explicitly reviewed and tested path; do not imply automatic arbitrary commit selection in phase 1.
- Cost dimensions: dependency analysis and conflict resolution, maintained support branches, per-product verification and monitoring. Require a measured need and budget before expanding.

### Migration safeguards

1. Inventory current branch protection, package versions, actual PyPI/GitHub artifacts, upgrade behavior, and supported users before changing any track. Preserve the old branch tips and tags; do not reset, delete, force-push, or backfill old artifacts as part of adoption.
2. Build a read-only candidate/track inventory and explicit baseline from verified artifact evidence. Identify unknown or divergent historical releases instead of inferring them from roadmap anchors.
3. Implement snapshot candidate composition and evidence in an isolated workspace behind an explicit opt-in. Exercise snapshot identity and continued parallel integration. Curated selection and dependency conflicts are design-only until their later approved phase.
4. Add track-specific publication, install/upgrade and rollout gates only after each has a tested artifact-to-user contract. Run an isolated end-to-end release rehearsal with fake GitHub/package endpoints before any real publication.
5. Decide whether to preserve, retire, or reuse `unstable` and `staging` via a separate reviewed migration. Do not fast-forward the old branches as an assumed repair.

## Verification contract

- Parallel work lands after candidate freeze without invalidating the candidate or its authorization; modifying candidate contents does invalidate them.
- Snapshot inclusion matches the candidate tree; curated omission and transitive dependencies are explicit, with conflicts failing closed. The assembled tree gets full candidate CI even when source PRs passed.
- Stable install and upgrade never choose preview versions by default; opt-in and switching/pinning work across supported installers and cannot silently perform an incompatible state downgrade.
- Candidate-specific soak, severity, target and approval gates are checked independently for each track, including failed, expired and waived evidence.
- Crash and timeout at every external stage reconciles by probing; divergent tags/artifacts halt; no duplicate immutable publish; concurrent attempts cannot claim the same release.
- A work-start approval cannot authorize a release cut; a version/commit/track/manifest mismatch cannot publish. Unauthorized entry points and CI triggers fail closed, with human authorization enforced whenever the track policy requires it and always for stable.
- Release inclusion and verified artifact publication do not falsely close unrelated or incomplete goals. User-visible rollback and hotfix/backport paths are tested with representative schema migrations.
- Maintainer cannot self-verify or self-authorize; QA must be an independently attributable non-author and cannot publish as a substitute for required human approval. TPM cannot trigger a release cut by completing stories. Missing, mismatched, replayed or expired QA evidence or track-required human evidence fails closed at every release-capable entry point and server-side publication boundary.
- Operator handoff, crash recovery, stale verifier receipts, verifier unavailability, bypass attempts and post-publication artifact mismatch each produce a visible hold or escalation without halting unrelated work. Confirm that both the GitHub and PyPI paths enforce the same artifact and authority contract, and that a sandbox rehearsal performs no live publication.

## Single review bundle for Nikhil

**Direction expressed in this session:** continuous planning and execution independent of release membership; Maintainer is the accountable release operator; QA independently verifies; TPM owns work-graph and state accuracy; the human retains stable-release authority. A dedicated Release role is deferred until workload or isolation justifies it.

**Recommended defaults needing confirmation:** snapshot candidates normally; curated selection for hotfixes/backports and other justified exceptions; stable by default with an opt-in preview channel; preview publication may be automated after its own independent verification and policy gates; stable publication requires explicit human approval and is never automatic; retain the historical 48-hour soak as a starting proposal, subject to measured signals and a defined waiver authority; preserve existing `unstable` and `staging` branch tips pending a separate migration decision. No fixed release calendar or downgrade guarantee is implied.

**Technical choices to resolve in the plan, within this contract:** exact trusted channel registry and bootstrap, authentication and authorization evidence format, independent verifier identity and credential separation, CI provenance, Python installer compatibility, safe rollback given state migrations, and evidence rules when preview and stable artifacts differ. These remain design dependencies requiring explicit documented decisions; they are not already implemented.

**Decisions requested together:** (1) accept the staged scope and defer automated preview/curated selection until the relevant phase, (2) confirm the trusted prepublication build-once handoff as the design target or request the source-plus-recipe alternative, (3) set the human stable approver identity and provisional approval expiry, (4) choose the provisional stable soak and who may waive it, and (5) decide whether preview may advance automatically after independent verification. An explicit human decision on exact release scope and phase budgets can follow evidence from the rehearsal; no current draft approves spend or publication.

This is a design proposal only. Commit plus Nikhil's signoff is required before a plan or implementation under repository policy.
