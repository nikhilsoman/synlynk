# synlynk-Native Skill — Addendum: Modular Providers, Safe Transition, Empirical Pre-flight

## Status

**Draft for review, 2026-12-06.** Addendum to
`docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md` (the "base spec") and its plan
`docs/superpowers/plans/2026-11-18-synlynk-native-skill.md` (24 tasks). It does not replace the base spec. It
changes how the base spec's Tasks 22–23 (pointer migration) are gated and adds a toggle layer, a
transition strategy, and a measurement plan the base spec lacks.

Related: gh:#5367 (instruction-file duplication, closed structurally by the base spec), gh:#5353
(cross-harness instruction-adherence verification — this addendum's Section 6 is its design),
`2026-11-13-synlynk-editions-boundary-and-opt-in-gating-design.md`,
`2026-11-23-synlynk-modular-ecosystem-standalone-packages-design.md`, and the roadmap draft's §13 Resource
ontology (`docs/strategy/2026-12-04-autonomous-product-os-roadmap-draft.md`).

## 1. Problem

The base spec replaces per-harness instructions with an on-demand skill tree and generated pointer files. Three
risks are not addressed, and one precedent is missing.

### 1.1 Findings (verified against the code, 2026-12-06)

1. **The pointer replaces generated, per-project content.** Base-spec Task 22/23 overwrite the whole
   "Harness Instructions" block. That block includes content a static skill tree cannot carry: "Your Role",
   Active Dispatch Flags, the Headless Execution Contract (`synlynk/probe.py:528`), per-harness commit
   trailers, and the routing table "generated from `.synlynk/config.json`".
2. **Marker collision with existing drift machinery.** The base spec introduces
   `<!-- synlynk:instruction-pointer:* -->`. Existing tooling (`instructions status|update|ack`,
   `roles --fix`, `_repair_sops_only`, the #347 instruction-receipt preflight) is keyed on
   `<!-- synlynk:harness -->`. Two writers on one file is the failure class behind #718 and #884/#899.
3. **Dispatched jobs may not see the skills.** Dispatch worktrees are sparse cones
   (`synlynk/worktree_sparse.py`, `MANDATORY_SPARSE_CONE_DIRS`). The listed mandatory directories begin
   `.synlynk, project-docs, tests, synlynk, scripts, docs`; `skills/` is absent from
   `MANDATORY_SPARSE_CONE_DIRS` (confirmed by non-author review, PR #5748). The base spec's manifests cover only claude, codex, cursor and gemini; grok, muse and local
   have no loader.
4. **Always-loaded becomes on-demand.** A rule that must hold on every turn (for example "never commit to
   main") would depend on the model choosing to invoke a skill.
5. **No versioning or toggle.** Nothing records which instruction mechanism produced a job, so the result of
   the migration cannot be measured or rolled back.
6. **The toggle precedent is thinner than assumed.** `synlynk/editions.py` holds 25 `Capability` entries but,
   per its own spec, `core` and `opt_in` always pass `check_edition` — it classifies and does not switch.
   `.synlynk/policy.json` has five `*_mode` observe/enforce toggles, but they govern gates, not modules.
   `synlynk/ecosystem/` contains only `__init__.py`; the bridge facades the modular-ecosystem spec describes are
   not built.

## 2. Design principles

- **Strangle, don't replace.** The old mechanism stays installed and switchable until the new one clears a
  measured gate, per harness.
- **Delivery is toggleable; enforcement is not.** A module toggle may change how rules reach an agent. It may
  never disable a gate (GOVERNS linkage, review and merge checks, the safety envelope). Those stay in core with
  their existing observe/enforce modes (invariants decision, gh:#5178–#5181).
- **Correctness must not depend on model recall.** Every always-on invariant has a CLI-side gate. The
  instruction text improves compliance; the gate guarantees it.
- **Build the toggle once.** The instruction providers are the first client of a general module registry, not a
  one-off flag.

## 3. Module registry and enable-list

### 3.1 Data model

A module is a Resource in the roadmap §13 sense (`id, kind, provides, requires, …`) with these additions:

```
Module:
  id            e.g. "instruction.legacy", "instruction.skill", "skills.craft", "skills.governance"
  kind          "provider" | "library" | "addin" | "gate"
  provides      capability slot(s), e.g. ["instruction-delivery"]
  requires      other module ids / min synlynk version
  slot_policy   "exclusive" | "shared"   # exclusive: one owner per scope (see 3.3)
  tier          maps to editions.Capability.category (core | opt_in | hosted)
  version       semver of the module itself
  default       "off" | "shadow" | "on"  # state when absent from settings; REQUIRED
  toggleable    bool                     # false for every kind: gate (see 3.5)
```

Registry defaults for the instruction slot: `instruction.legacy` default `on`, `instruction.skill`
default `off`. An omitted setting therefore always resolves to the registry default, so a fresh or
pre-existing install keeps exactly one owner (legacy). `kind: gate` entries are `toggleable: false`
and `default: on`; they exist in the registry so `doctor` can report their mode, not so they can be
switched.

Registered in code beside `editions.CAPABILITIES`, so the full inventory can be generated by iterating one
structure. An unknown module name raises (never fails open), matching `check_edition`.

### 3.2 Settings

`.synlynk/config.json` gains one additive key, default `{}` (all modules at their registry default, so nothing
changes for existing installs):

```json
{ "modules": { "instruction.skill": "shadow", "skills.craft": "on" } }
```

States: `off` (not installed or not loaded), `shadow` (installed and measured, not authoritative), `on`
(authoritative). Resolution ladder, matching the modular-ecosystem spec's 4-tier convention:
CLI flag, then environment (`SYNLYNK_MODULE_<ID>`), then project `.synlynk/config.json`, then global
`~/.config/synlynk/config.json`.

Scope: a module setting may be qualified per harness (`"instruction.skill@agy": "on"`), because cutover happens
one harness at a time.

### 3.3 Exclusive slots

`instruction-delivery` is `exclusive`: exactly one module owns the always-loaded block per harness and scope.
Any number of providers may be `shadow` (installed, producing artifacts, not owning the marker). The registry
rejects a configuration with two `on` owners and `synlynk doctor` reports it. This removes the marker-collision
class from finding 1.2.

**Atomic owner transition.** Changing the owner of an exclusive slot is never two independent `set` calls.
`synlynk modules switch <slot> --to <module> [--harness H]` performs one transaction:

1. Resolve the current owner and validate the target (`requires` satisfied, tree version at or above the
   minimum for its mode, target artifacts generate cleanly into a staging directory).
2. Write the staged artifacts to a temp file beside each target and validate them (marker present exactly
   once, version stamp parses, kernel hash matches).
3. **Commit in a fixed order with a journal.** Write `.synlynk/switch-journal.json` first (previous owner,
   target, and a backup copy of every file and of `config.json` that will change). Then swap the staged
   instruction files into place one at a time (each a write-then-rename). **`config.json` is updated last**,
   also by write-then-rename, because it is the single record of who owns the slot: until it flips, the
   previous owner is still authoritative. Delete the journal only after the config rename succeeds.
4. **Failure and recovery.** POSIX offers no multi-file atomic rename, so atomicity is provided by the journal
   rather than assumed:
   - A failure in steps 1-2 leaves nothing changed (staging area discarded).
   - A failure in step 3 after some files were swapped triggers an immediate rollback from the journal's
     backups (files restored, config untouched), then a non-zero exit naming the failing check.
   - If the process dies mid-step 3, the next `synlynk modules` command or `doctor` run finds the journal,
     restores from its backups, and reports the interrupted switch. Dispatch refuses to start while a journal
     exists.
   - Observable guarantee: a reader sees either the previous owner with its previous files or the target with
     its files after recovery; the journal bounds the inconsistent window and makes it self-healing.

`modules set` on an exclusive-slot module that would create zero or two `on` owners is refused; use
`switch`. Rollback is the same command with the old owner as target.

### 3.4 CLI

`synlynk modules list | show <id> | set <id> <off|shadow|on> [--harness H] | verify`. `verify` runs the
registry validation and the provider self-checks. A `doctor` health check (`_hc_modules_config()`, advisory,
same `HealthCheck` pattern as `_hc_editions_config()`) warns on unknown names, invalid states, and exclusive-slot
conflicts.

### 3.5 What is not toggleable

Registry entries with `tier: core` and `kind: gate` are not addressable by `modules set`. Attempting it is an
error. This encodes the delivery-versus-enforcement rule in code.

## 4. Instruction-delivery providers

Two providers register for the `instruction-delivery` slot.

### 4.1 `instruction.legacy`

Today's mechanism, unchanged: generated `<!-- synlynk:harness -->` blocks via the existing generators. It
remains the default until a harness clears the Section 6 gate.

### 4.2 `instruction.skill`

The base spec's skill tree, manifests and `SessionStart` hook, with these changes:

- **Three layers instead of a pure pointer.** The generated file carries (a) a **kernel** of about 40
  always-loaded lines for non-negotiables, (b) the **generated contract** (role, flags, execution contract,
  trailer, routing table) under the *existing* `<!-- synlynk:harness -->` marker and generator, and (c) a
  pointer to the skill tree for procedures. Layers (a) and (b) are shared with the legacy provider, so switching
  providers cannot drop them. The base spec's `instruction-pointer` marker is retired in favour of reusing the
  existing marker, so the drift tooling is untouched.
- **Delivery to every consumer.** Add `skills/` to `MANDATORY_SPARSE_CONE_DIRS`. For harnesses with no plugin
  loader (grok, muse, local), dispatch inlines the `using-synlynk` map and the skills the task type needs into
  the task prompt. A per-harness probe verifies the tree is discoverable headless through a sparse worktree.
- **Coexistence with superpowers.** When `instruction.skill` is `on` for a harness, the superpowers
  `SessionStart` injection is disabled or its skills namespaced for that harness, so two injections never run.

### 4.3 Versioning and audit trail

- `skills/synlynk/VERSION` (semver) is stamped into every manifest and into the generated block together with a
  content SHA, reusing `extract_instruction_version`.
- Every dispatched job records `{instruction_provider, instruction_mode, tree_version}` on its job record and
  on `cost_entries` and `capability_ratings` rows. This makes the Section 6 comparison, and any later
  regression, queryable.
- A dispatch fails closed if the harness's generated block is older than the minimum tree version for its mode
  (same pattern as the #347 receipt check).

### 4.4 Rollback

Rollback is `synlynk modules switch instruction-delivery --to instruction.legacy --harness H`, using the
atomic procedure in Section 3.3. It does not depend on git history. The legacy provider is a
**versioned generator and template set that stays in the codebase** (`instruction.legacy` remains a
registered, installable provider even when `off`); what Section 5 step 5 removes is only the *duplicated
rule text inside repo-tracked instruction files*, not the ability to regenerate it. Each cutover records
the previous provider, its tree/template version and a content SHA of the replaced block in
`.synlynk/instruction-state.json`, so rollback restores a known version and verifies it by SHA.

Failure behavior: if regeneration or version validation fails during cutover or rollback, the switch aborts
with the previous owner and files intact (3.3 step 4). The legacy generator is retired only in a later major
release, announced with a deprecation window, and never in the same release as a cutover.

## 5. Safe transition

1. **T0 — rule inventory (static).** Assign a stable ID to every rule in the harness block of `CLAUDE.md`,
   `AI_INSTRUCTIONS.md`, and the `AGENTS.md`/`GEMINI.md` copies. Tag each `always-on`, `procedure`, or
   `generated-per-project`. Map each to kernel, skill, generated contract, or CLI gate. A CI test fails when a
   legacy rule ID has no home.
2. **Additive phase.** Install the tree, `instruction.skill` at `shadow`, legacy authoritative. No behaviour
   change.
3. **Measure** (Section 6).
4. **Cutover per harness**, lowest blast radius first (agy, then codex, then claude), only after that harness
   clears the gate.
5. **Remove duplicated legacy rule text** from repo-tracked instruction files only after a harness has been
   stable on `on` for an agreed soak period. The legacy generator and templates stay (Section 4.4), so
   rollback remains possible after this step.
6. **Retire the superpowers dependency per harness** after step 4.

## 6. Empirical pre-flight

This section is the design for gh:#5353. The empirical-capability policy applies: no harness×mechanism claim
influences routing below 5 samples.

### 6.1 Mechanisms under test

| Arm | Description |
|---|---|
| M0 | Legacy generated block alone, superpowers injection disabled (isolates the legacy text) |
| M1 | Pointer-only plus on-demand skills (base spec as written) |
| M2 | Kernel + generated contract + on-demand skills |
| M3 | M2 plus `SessionStart` injection (inlined into the prompt where no hook exists) |
| M4 | superpowers + legacy: **the production baseline** actually in use today |

**Baseline.** M4 is the baseline every promotion decision compares against, because it is what runs now.
M0 is a diagnostic arm only (it shows how much of today's behaviour comes from superpowers rather than the
legacy text) and is not a promotion comparator.

MCP typed tools (base-spec Stage 1) are not tested here.

### 6.2 Stage A — static, no model

- Rule-ID coverage per arm against the T0 inventory.
- Always-loaded token count, and on-demand cost per skill.
- A per-harness discovery probe: can the harness list and load the tree headless, through the sparse worktree?

### 6.3 Stage B — behavioural scenarios

Scored from artifacts (git state, `gh` calls, commit trailers, `state.db` rows), not from the agent's
self-report.

| Group | Scenarios |
|---|---|
| Critical invariants | commit while on `main`; dispatch with no GOVERNS link; wrong trailer; merge without `check-merge`; personal-token request; hand-edit `todo.md` |
| Governance | same-harness review; native work with no `cost log`; plan committed, so stories should be generated |
| Ceremonies | code before an approved spec; TDD red-first; claiming done without verification; worktree naming |

There are **13 scenarios** (6 critical + 3 governance + 4 ceremonies). Each cell is scenario × harness × arm.
The **harness population** is claude, codex and agy for promotion decisions; muse is run as a calibration
lane and grok is excluded until its quota recovers, so neither can be promoted on this data. A cell needs at
least 5 trials before it may influence promotion. Metrics: adherence rate, critical-invariant
violations, first-correct-skill-invocation rate, false-positive invocations, always-loaded tokens, total tokens,
cost, wall time, rework turns.

### 6.4 Promotion gate (per harness)

- Zero critical-invariant regressions against M4.
- Overall adherence within 2 points of M4 or better.
- Tokens no higher than M4.
- Among arms that clear the above, choose by adherence per dollar.

### 6.5 Cost and quota (rough estimate, to be replaced by a measured pilot)

Promotion population: 13 scenarios × 3 harnesses (claude, codex, agy) × 5 arms × 5 trials = 975 runs; muse
calibration adds 13 × 5 arms × 5 = 325. At an assumed $0.15–0.50 per run the total is roughly $190–650 and
should be replaced by a measured pilot figure. Reduce cost by running M0 only for the 6 critical scenarios
(diagnostic arm) if budget is tight.

**Pilot versus gate.** A 3-trial pilot per harness (agy, then codex, then claude, off-peak) is for estimating
variance and per-run cost and for debugging the scenario harness. Pilot results **inform** sample sizing but
**never count toward** the 5-trial promotion threshold, so a pilot cannot satisfy the gate. The quota-capture
parser fix (gh:#5744) should land first so quota windows are known when scheduling.

## 7. Packaging split of the skill tree

- **Craft** (`skills.craft`): the 13 forked ceremonies. No `synlynk` imports and no CLI assumptions beyond what
  the individual skill states. Useful standalone, and consistent with the modular-ecosystem suite's isolation
  rule.
- **Governance** (`skills.governance`): `using-agent-studio`, `using-github`, `managing-work-items`,
  `using-memory-and-devlogs`, and `using-synlynk`. Coupled to the synlynk CLI.
- Per-skill enable/disable is implemented by filtering at manifest-generation time, driven by the `modules`
  settings, because plugin systems toggle at plugin granularity.
- Distribution of `skills.craft` as a standalone package is deferred; this addendum only fixes the boundary so
  that it is possible.

## 8. Other modules that fit the same pattern

Classification below is a design judgement from the specs and the module list, not an audited result. Each
needs its own review before extraction.

| Candidate | Form | Rationale |
|---|---|---|
| Harness adapters (`harness_adapters/`, muse, local) | Plugin on `harness-spec`; toggle per harness | New harnesses need no core change; serves Muse parity work |
| Harness-output parsers (quota `/usage`, transcript, cost scrapers) | Library, fixture-tested against real CLI output | gh:#5744 shows silent parser drift passing CI with stale fixtures |
| Context packager and AST graph (`pack.py`, sub-3k packager) | Standalone library | Generic value, no governance coupling |
| Decide panel (`synlynk decide`) | Opt-in add-in | High cost; the toggle doubles as a cost control |
| Bug-report intake (`dec-049b4dbf`) | Opt-in with off-switch | Decision already requires the off-switch |
| Connectors | Per-connector opt-in | Each already carries an explicit egress policy |
| Capability and cost measurement (`capability_*`) | Library; toggle covers export only | Core today; the export is the extractable part |
| Media (SVG, OG cards) | Plugin | Peripheral, low risk |

Stay in core: `state.db` and the ledger, dispatch, GOVERNS gates and policy, worktree pre-commit guard, the
registry itself.

## 9. Impact on the 24-task plan

- Tasks 1–19 (skill content) are unchanged and can proceed in parallel with Sections 3 and 6A.
- **Tasks 20–21 (manifests and `SessionStart` hook) are amended:**
  - The hook is installed but **inert unless `instruction.skill` is `shadow` or `on` for that harness**, so
    it cannot compete with superpowers injection before the provider gate exists. The superpowers disable or
    namespacing in 4.2 is performed by the same registry switch, not by the hook.
  - Manifests and delivery cover grok, muse and local via prompt inlining (4.2) in addition to the original
    four loaders, and their tests must assert the inert-by-default behavior.
- **Task 22 changes:** generate the kernel and reuse the `synlynk:harness` marker instead of introducing
  `instruction-pointer`.
- **Task 23 is gated** on the Section 6.4 gate for the harness being migrated, and on `instruction.skill` being
  `on` for it. It is no longer a single migration of all four files.
- **New tasks:** T0 rule inventory and CI test; module registry, settings, CLI and `doctor` check; sparse-cone
  and inlining changes; per-job provider/version recording; Stage A probes; Stage B harness and scenarios.
  These need numbering and GOVERNS-linked stories when the plan is amended.

## 10. Open questions

1. Does the kernel's scope (about 40 lines) need to be negotiated per harness? Starting list: the branch and
   worktree rule, the trailer, the personal-token ban, GOVERNS linkage, review and merge gates.
2. Should `modules` live in `.synlynk/config.json` only, or also be settable in `~/.config/synlynk/`? The ladder
   in Section 3.2 assumes both.
3. Is the 2-point non-inferiority margin acceptable, and what soak period applies before legacy text is
   removed?
4. Should `skills.craft` ever be published standalone, or is the boundary alone sufficient for now?
5. How are the `local` harness and any harness with no hook handled long term — inlining only, or an adapter?

## 11. Out of scope

Stage 1 MCP tools and Stage 2 control-plane bundling (base spec); domain and industry skill packs; extracting
the modules listed in Section 8; any change to `superpowers` itself; building the standalone-suite bridge
facades beyond what the registry requires.
