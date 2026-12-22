# External lanes: Native Skill and Domain Pack Creator/Updater as separately shipped, synlynk.com-managed packages

**December 19, 2026 · Proposal only, assigned to nikhilsoman · amends the December 17 contributor-lanes strategy**

## 1. Direction and what it changes

Owner direction, 2026-12-19: start the two lanes that depend least on core, Native Skill (gh:#5371, goal-483f99a3) and Domain Pack Creator/Updater (gh:#5974, goal-19738500). Both are managed from synlynk.com and ship as packages separate from the runtime. Their contributors, `j8fuel` and `cee8org` (the December 17 document wrote "ceeborg"), are the owner's alternate handles on this machine and are trusted. They are treated as real collaborators and team members, so they double as independent nodes for the Team and Enterprise editions. Later hosted services come from these two.

This document does three things: fixes the package and interface model, fixes the node and identity model, and gives each lane an envelope it can start inside.

### Accepted decisions this amends

| Decision | Today | Under this proposal |
|---|---|---|
| `dec-977d461f`, `dec-31a9458c` (Native Skill surface) | `skills/synlynk/` lives in the core repo, is in the sparse cone, and `synlynk init` is the only installer. | The skill pack becomes its own versioned package. `synlynk init` stays the only installer but installs from a pinned pack, and core keeps a bundled snapshot so it works offline. |
| December 17 lanes strategy D1 | Lanes named, not adopted. | Adopted for these two lanes (owner stated it). |
| December 17 lanes strategy D3 | Repo organization proposed. | Narrowed to what these two lanes need (section 3). |
| Hosted-services policy (draft) | Lists skills and the pack assembler/updater as hosted producers. | Unchanged. These lanes are its first two producers, so the policy is a dependency (decision 3). |
| PM Sweep stage two | Contributor hosts start after the single-host pilot passes. | Needs the owner's explicit override (decision 5). |

## 2. Verified starting facts (2026-12-19)

- `j8fuel`, `cee8org` and `kunal-g` already hold push access to this repository. `nikhilsoman` is admin.
- gh:#5883 (`synlynk identity join`, per-member keys on the role GitHub Apps) is open. Until it ships, the contributors have no per-member identity.
- Native Skill: the tree exists at `skills/synlynk/`. Stage 0 task stories are `ready` or marked `in_progress` with nothing running (stale markers). Placement is `post_launch` / `arc-27` per DECIDE runs dec-cb08235f and dec-2f677663. It gates no other roadmap goal.
- Domain Pack: plan #5974 is approved to dispatch after the v4 graph spec (PR #6006) is decided. The v4 pilot pack `mobile_applications` is in coverage-fix work (#6033).
- The hosted-services policy and the release approval gate (gh:#5895, owner approves each release) both exist; the first is draft, the second is enforced.
- Verified 2026-12-19: `packages/` holds six packages and `.github/workflows/` has no per-package publish workflow. The staging pilot does not need one; production publishing does (section 9, condition 3).

## 3. Package and interface model

Three kinds of artifact, each with its own cadence, as the December 17 document and the hosted-services policy already say.

1. **Skill pack package** (`synlynk-skills`). Contents: the skills, a manifest (pack id, semantic version, compatible core range, digest). Built and versioned by the Native Skill lane. Distributed as a signed, pinned artifact on the policy's channel index, mirrored on GitHub Releases.
2. **Domain pack toolchain package** (`synlynk-packs`). Contents: the Creator and Updater, the pack schema, loader and validators that are not needed at runtime, and the build tooling. Packs themselves remain separate versioned data artifacts with their own tags, as the policy requires.
3. **Hosted producers** (`synlynk.com` service monorepo). One producer per lane: skills publisher, pack assembler/publisher/updater. Each follows the policy's admission rule and common contract (discover, normalize, candidate, qualify, approve, publish, observe).

### The core interface (frozen at kickoff)

Core depends on the lanes only through three surfaces, so the lanes can move without core releases:

- **Consume:** `synlynk init` is the only path that installs or changes the active skill version: it resolves a pinned pack id and version, verifies digest and signature, stages, then atomically activates. Sync/import may fetch and stage newer artifacts but never activate them; activation happens only at `synlynk init` or an explicit refresh through it. A rejected artifact (bad digest, bad signature, incompatible range) leaves the active install untouched, and offline use falls back to the bundled snapshot with its age shown. Rollback to the previous or bundled version is offline-capable. These behaviors are acceptance criteria to verify before the interface freeze.
- **Registry:** the policy's versioned service registry lists each producer with owner, access scope, data class, cadence, cost cap.
- **Manifest compatibility:** the manifest declares a core range. Core refuses an incompatible pack with a typed error; it never partially installs.

Anything beyond these surfaces is a core change and takes the normal path (Track B in the December 17 document), not the lane path.

### What stays in core

The harness instruction fence, `instruction_sync`, `fencing`, `worktree_sparse` and `roadmap_studio` stay in core. The skill pack is only the content they install. The December 17 note that Native Skill touches those files is therefore narrowed: the lane may propose changes to them, but they merge as Track B changes.

## 4. Node and identity model

Goal: j8fuel and cee8org behave as independent members of one workspace, which is what the Team and Enterprise editions must support.

- **Identity:** each joins with `synlynk identity join` (blocked on #5883) and uses role tokens. Nobody uses a personal GitHub token. Until #5883 ships they work through PRs from their own logins with role tokens for any gh write.
- **Isolation, honestly stated:** both run on the owner's machine. Separate GitHub logins are not separate nodes. For their runs to count as Team-edition evidence, each needs its own OS account (or container) with its own `HOME`, `~/.synlynk`, `state.db`, Herdr host and tokens. Otherwise results prove the mechanism but not isolation, and the shared database path would hide exactly the bugs a second node should expose (compare gh:#1831).
- **Trust:** the owner has decided these handles are trusted. That decides who may write code. It does not relax any gate: no `--admin`, reviewer differs from implementer in harness and model, only `qa` merges, only `pm` releases, the owner approves every release, every PR links a GOVERNS goal. These are the invariants in the December 17 document, section 5.
- **Evidence quality:** because both are one person, their reviews test the machinery but not human disagreement. Record that limit when these runs are cited for Team or Enterprise readiness.
- **Compute and budget:** each lane has its own harness quota and a per-lane spend ceiling, separate from central work. Central review of their PRs uses the shared queue (owner decision 2026-12-19: both lanes run Agy only, each on its own Google AI Pro quota, so their PRs are always reviewed by a different harness centrally).
- **Pull, not dispatch:** each lane claims stories from its own goal. GitHub issues, milestones and PRs are the shared state, since `state.db` is host-local.

## 5. Lane envelopes

An envelope is what the owner approves once per lane: goal, footprint, frozen interface, spend ceiling, exit criteria. Inside it the lane plans and builds without further approval.

### Native Skill (j8fuel)

- **Goal:** goal-483f99a3, issue #5371.
- **Footprint:** `skills/synlynk/` (moves to its own package directory), the pack builder and manifest, the skills publisher producer. Core files in section 3 are propose-only.
- **Exit criteria:** pack built, versioned and signed; `synlynk init` installs it from a pin and falls back to the bundled snapshot offline; the existing Stage 0 skill coverage and tests pass, with the sparse-cone test repointed at the bundled snapshot as its only change; the pack build gates on the `dec-31a9458c` skill rules (valid frontmatter, `using-synlynk` at most 80 lines, body at most 500 lines, at most 6,000 characters of description budget); the first publish goes through the hosted channel in test mode.
- **First work:** re-baseline the Stage 0 stories (clear the stale `in_progress` markers), then the packaging story, then the install path.

### Domain Pack Creator/Updater (cee8org)

- **Goal:** goal-19738500, issue #5974.
- **Footprint:** `synlynk/packs/`, taxonomy, scan, repo classifier, pack schema and loader, the toolchain package, the pack assembler/publisher producer.
- **Dependency:** the v4 graph spec (PR #6006) must be decided before schema stories T1-T4 start, per the owner's answer on #5974.
- **Exit criteria:** local Creator and Updater work end to end on the v4 pilot pack; the pack publishes as a separate versioned artifact; the hosted assembler runs in test mode with a tampered-artifact rejection test.
- **First work:** whatever is not schema-dependent (toolchain packaging, loader and validator extraction) while #6006 is pending.

## 6. Sequencing

1. **Groundwork (central, now):** owner decisions below; issue #5883 prioritized; per-user OS accounts created (done by the owner; Herdr machines `ceeborg` and `j8fuel`, see the node setup checklist, PR #6057); kickoff tickets and envelopes posted; parent tracking issue linked to both goals.
2. **Kickoff (authorized pull-based start; not yet eligible to cite as Team-edition evidence):** each contributor reads their envelope, claims the first story, opens small PRs behind an `experimental` marker.
3. **Package split:** first packaged artifacts built, installed in a clean node, and pinned.
4. **Hosted test mode:** producers publish to a staging channel; core fetches from staging with connectivity, then the pinned bundle and rollback are tested with networking disabled. Full production gate, all required together: per-package publish workflows, approved hosted-services policy, owner release sign-off, and verified install, rejection of bad artifacts, and offline rollback.
5. **Follow-on hosted services:** Model Catalog and quota reference are the policy's first-wave producers (Skills and pack assembly are second wave for production; both lanes run first as staging pilots). They go to whichever lane has capacity, as a new envelope each.

## 7. Risks

- **Contradicting an accepted decision.** Mitigated by listing the amended decisions in section 1 and asking for them explicitly.
- **Packaging before the hosted channel exists.** The pinned bundled snapshot keeps core working; the hosted channel is test-mode only until the policy is approved.
- **Same-machine collisions** (ports, `~/.synlynk` paths, Herdr). Mitigated by separate OS accounts. Without them, results are not valid isolation evidence.
- **Review bottleneck.** Two extra lanes feed the central queue. Review remains the measured constraint, so the pooled review pilot (D4 in the December 17 document) matters more, but it stays observe-only.
- **Scope creep into core.** The frozen interface and the Track B rule are the guard.
- **Unverified items.** Each lane's actual Agy quota headroom is not read yet; the owner reports independent Google AI Pro plans. Publish workflows for `packages/*` are verified absent (section 2).

## 8. Owner decisions

See the tracking issue for the checkbox form. In brief: (1) package split shape; (2) amend dec-977d461f/dec-31a9458c; (3) hosted-services policy as a dependency; (4) isolation level for the nodes; (5) PM Sweep stage-two override; (6) per-lane spend ceiling.

## 9. DECIDE panel outcome (dec-13cbaff8, 2026-12-19)

Panel: Agy and Codex, 2 to 0, approve with conditions. Grok sat out on a 402 quota exhaustion, treated as a temporary availability event, not a dissent. These conditions are binding on this proposal and refine sections 3 to 6:

1. **Amendments stay narrow.** `synlynk init` remains the sole installer with provenance-aware refresh, and each core release bundles the exact skill artifact it pins. The sparse-cone CI test is repointed at the bundled snapshot and still enforces the `dec-31a9458c` skill rules. Core keeps runtime loading, verification, composition, activation and typed compatibility errors. The proposal must also say whether sync/import may change the installed skill version.
2. **`synlynk-packs` is created when the first pack is publishable** (the December 17 panel's D3 trigger), not at kickoff. Schema extraction and schema-dependent pack work wait for the v4 graph decision, PR #6006.
3. **Publishing is staging-only first.** `.github/workflows/` has no per-package publish workflow for `packages/*` (confirmed), and the hosted-services policy is a draft that lists pack assembly as second wave. Start with local packaging and staging-mode artifacts. Production publishing on synlynk.com waits for verified install, rejection of incompatible or tampered artifacts, and rollback.
4. **Isolated pilots, with limits stated.** Separate OS accounts or containers (`HOME`, `~/.synlynk`, `state.db`, tokens, Herdr host) are required. Each lane's budget and its access to central review must be explicit before kickoff, with real quota data. #5883 (`identity join`) and the PM Sweep override are prerequisites.

The panel's reading of the owner's direction is therefore: start both lanes, local packaging first, hosted publishing later. 
### Owner answers (gh:#6055, all option 1, 2026-12-19)

- Q1: two packages, `synlynk-skills` and `synlynk-packs`, plus one hosted producer each (`synlynk-packs` created at the first publishable pack, per condition 2).
- Q2: amend `dec-977d461f` and `dec-31a9458c`: separate versioned skill package, `synlynk init` sole installer from a pin, bundled offline snapshot in core.
- Q3: approve the hosted-services policy's service registry and common contract only, for staging; pricing and billing deferred. Pack assembly stays second wave for production.
- Q4: separate macOS user accounts, each with its own `HOME`, `~/.synlynk`, `state.db`, Herdr host and tokens.
- Q5: PM Sweep stage-two override: both lanes start now as pull-based builders without sweep hosts.
- Q6: $60 per week per lane, hard stop with owner notice.

Clarifications from QA: preparatory toolchain work does not create `synlynk-packs` before the first publishable pack and does not extract schema-dependent loaders or validators before #6006. Results from these two lanes count as Team-edition evidence only after #5883, real quota data and the isolated accounts are all in place, and single-host results cannot establish cross-machine behavior (network partition, clock skew, host-level resource contention).

Dependencies stay open: #5883 (`synlynk identity join`, not built) and #6006 (v4 graph decision).
