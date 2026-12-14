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

**Amendment 1, 2026-12-06.** Records the resolution of the five open questions in Section 10 and the
decisions made while resolving them: a tiered, coverage-based cutover gate replaces the calendar and job-count
soak (6.4); harness discovery (Stage A0, 6.0) precedes all measurement and replaces assumptions about how
muse, grok and the local stack receive instructions; the task classes that drive the gate are an extensible
registry, not a fixed list (6.6). Related: gh:#5751 (task type and `pr_review_cycles` are not recorded),
gh:#5752 (instruction-surface discovery epic), gh:#5753 (local, gateway and model-server discovery epic).

**Amendment 2, 2026-12-13.** Resolves open item 3 (the shared-`AGENTS.md` collision) for Muse and records the
Muse capability card from canary tests on Muse Code (see 6.0.1). Decisions: Muse takes the per-harness section
scheme in the generated `AGENTS.md` and no separate `MUSE.md`; Muse receives skills through the same
`.claude/skills` and `.agents/skills` copies as the other harnesses; dispatch must pass `--trust-workspace`,
because an untrusted Muse run ignores project rules and skills.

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

**Project-only keys.** `instruction.*` keys are read from the project `.synlynk/config.json` only. The global
file and the environment cannot change how a repository's agents receive their rules, because that decision
must be reproducible by every teammate and every dispatched job. The only writers are `synlynk modules switch`
and `modules set` (3.3), both refusing any change that breaks the exclusive-slot rule. A global setting or `SYNLYNK_MODULE_INSTRUCTION_*` variable for such a key is ignored and reported by
`doctor`. Personal preferences for optional modules (for example whether the decide panel runs) may live in the
global file and keep the full four-tier ladder.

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

`synlynk modules list | show <id> | set <id> <off|shadow|on> [--harness H] | switch <slot> <owner> [--harness H] | verify`. `verify` runs the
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
- **Kernel rules.** One shared kernel for every harness, capped at 40 lines by a CI line-count check; harness
  differences live in the generated contract (b), never in the kernel. A line earns kernel space only if a CLI
  gate backs it up and it maps to a Stage B critical-invariant or governance scenario. Starting set: no commits
  to `main` and use a worktree; the correct commit trailer; no personal GitHub token; dispatch requires a
  GOVERNS link; non-author cross-harness review and `check-merge` before merge; state changes go through the
  CLI, not hand edits of `todo.md`, `roadmap.md` or `costs.md`; and a single bootstrap pointer to the skill tree, which is exempt from the gate-backed test because it carries no rule (it is the loader, not a rule). Every other rule must have a gate. The no-hand-edit rule is admitted only once a pre-commit or CLI guard enforces it; until then it lives in a skill. A rule with no gate or
  no scenario belongs in a skill. Because every kernel rule is gate-backed, a delivery failure degrades to a
  rejected action, not an integrity breach (this is what makes the 6.4 gate safe to keep light).
- **Delivery to every consumer.** Add `skills/` to `MANDATORY_SPARSE_CONE_DIRS`. The delivery target for each
  harness is **discovered, not assumed**: Stage A0 (6.0) records which instruction files, skill directories
  and hooks the harness actually loads, and the registry selects the delivery target from that capability
  card. Prompt inlining of the `using-synlynk` map and the skills the task type needs is the fallback of last
  resort, used only where discovery shows no loadable surface, and an adapter is built for a harness only if
  Stage B shows its inlined arm clearly underperforms its loadable arm. No harness is presumed to be a
  fallback case in advance. A per-harness probe verifies the tree is discoverable headless through a sparse
  worktree.
- **Coexistence with superpowers.** When `instruction.skill` is `on` for a harness, the superpowers
  `SessionStart` injection is disabled or its skills namespaced for that harness, so two injections never run.

### 4.3 Versioning and audit trail

- `skills/synlynk/VERSION` (semver) is stamped into every manifest and into the generated block together with a
  content SHA, reusing `extract_instruction_version`.
- Every dispatched job records `{instruction_provider, instruction_mode, tree_version, type_id}` on its job
  record, and the first three also on `cost_entries` and `capability_ratings` rows. The PR's
  `pr_review_cycles` is written when it reaches a terminal state. `type_id` and `pr_review_cycles` depend on
  gh:#5751 and are prerequisites for the Tier 2 trial, the Tier 3 rework watch and class discovery (6.4, 6.6).
  This makes the Section 6 comparison, and any later regression, queryable.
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
   cleared the 6.4 gate and its Tier 3 watch has observed at least 10 dispatched jobs on that harness with no
   attributable critical-invariant violation (a count, not a calendar minimum; provisional until the pilot).
   The legacy generator and templates stay (Section 4.4), so rollback remains possible after this step.
6. **Retire the superpowers dependency per harness** after step 4.

## 6. Empirical pre-flight

This section is the design for gh:#5353. The empirical-capability policy applies: no harness×mechanism claim
influences routing below 5 samples.

### 6.0 Stage A0 — harness discovery (prerequisite)

Stage A0 is a **hard prerequisite**, per harness, for that harness's delivery manifests and templates (Tasks 20 to 22), its Stage A probes and its Stage B pilot (gh:#5752). Cards for claude, codex and agy come first; muse, grok and the local stacks follow, and nothing for a harness is finalized before its card exists. For every harness, by direct probing
rather than documentation or assumption, record a machine-readable capability card: which instruction files
are loaded and in what precedence; nesting, trust and import rules; reload after compaction; skills, hooks
and plugin support; headless flags and permission model; sandbox and `state.db` access; auth and billing
surface; model roster. The method is a canary test: uniquely-tokened files under every candidate filename and
location, a headless run, and a record of which tokens the model can quote together with what the harness
prints about skipped or ignored files. It extends `capability_probe.py`.

First result (Muse Code 1.4.25, 2026-12-06): Muse loads `AGENTS.md`, falls back to `CLAUDE.md` when no
`AGENTS.md` exists at that level, ignores `CLAUDE.md` when both exist, discovers `.agents/AGENTS.md` and
`.claude/CLAUDE.md`, skips all project rules in an untrusted workspace until `--trust-workspace`, and does
**not** load `MUSE.md` or `GEMINI.md`. That run reported nested files as stacking, but that was not proven:
a 2026-12-13 canary was inconclusive on whether `.agents/AGENTS.md` stacks with the root file, so only
discovery of the nested file is established (see 6.0.1, which supersedes this paragraph on the Muse
findings). The risk that Muse receives the Codex block from the root `AGENTS.md` applies to trusted runs
using the old root layout; an untrusted dispatched run ignores the root file entirely. The Muse parity
spec's `MUSE.md` target and the delivery assumptions elsewhere in this addendum are superseded by the
capability cards once they exist. The local, gateway and model-server stacks are studied in
gh:#5753 and are keyed on (agent loop, gateway, model), not on a model name alone.

### 6.0.1 Muse capability card (2026-12-13)

Canary tests on Muse Code (scratch git repo, `muse skills list` and `muse exec` with a harmless project rule):

| Surface | Result |
|---|---|
| Project instructions | `AGENTS.md` loads; `CLAUDE.md` only when no `AGENTS.md` at that level; `MUSE.md`, `GEMINI.md` never |
| Project skills | `.agents/skills`, `.claude/skills`, `.codex/skills` are scanned; `.muse/skills` is not |
| User skills | `~/.codex/skills`, `~/.claude/skills`, `~/.agents/skills` (all installed superpowers skills already show `on`) |
| Trust | Project rules and skills load only in a trusted workspace. Same repo, same prompt: untrusted answered "unknown", `--trust-workspace` answered the rule's value |
| Harness name | Dispatch sets `SYNLYNK_HARNESS_NAME=<agent>` for every job, so the generated `AGENTS.md` harness table can select Muse's row |

Resolution of the collision: `AGENTS.md` stays one file with a "Harness resolution" table, and Muse is one row
(it already is, in `_SHARED_AGENTS_IDENTITY_ROWS`). The line "Muse: also load MUSE.md" is removed, `MUSE.md` is
retired, and any Muse-specific text becomes a labeled section of `AGENTS.md`. A Muse-only `.agents/AGENTS.md`
is not adopted: whether it stacks with the root file is unconfirmed (a first canary was inconclusive because
the token format was redacted), and it would add a second writer.

Finding: dispatch passes `--workspace <worktree>` for Muse but not `--trust-workspace`, and `valid_flags` in
`HARNESS_CAPABILITY_BASELINES["muse"]` omits it. Dispatched Muse jobs therefore ignore the project's `AGENTS.md`
and skills. The fix is to add `--trust-workspace` to the valid flags and to the dispatch command for Muse, with
a regression test. It is safe because the workspace is synlynk's own job worktree.

### 6.1 Mechanisms under test

| Arm | Description |
|---|---|
| M0 | Legacy generated block alone, superpowers injection disabled (isolates the legacy text) |
| M1 | Pointer-only plus on-demand skills (base spec as written) |
| M2 | Kernel + generated contract + on-demand skills |
| M3 | M2 plus `SessionStart` injection (inlined into the prompt where no hook exists) |
| M4 | superpowers + legacy: **the production baseline** actually in use today |

**Baseline.** The single comparator for every cutover decision (6.3, 6.4) is each harness's own as-is arm, as established by Stage A0. For a harness that today receives the superpowers plus legacy instructions, that arm is M4, which is what runs now. For a harness that receives another harness's file or none (muse), the as-is arm is whatever Stage A0 records, and M0 where it receives nothing.
M0 is a diagnostic arm only (it shows how much of today's behaviour comes from superpowers rather than the
legacy text) and is not a comparator, except for a harness whose as-is arm is M0 (it currently receives no instructions).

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
The **harness population** is every harness that has a Stage A0 capability card. Claude, codex and agy
run first. Muse and grok are first-class members and enter as soon as their cards exist and quota or balance
allows; grok's current absence is operational (balance exhausted), not a design exclusion. The baseline arm for
a harness is whatever it actually receives today as established by Stage A0, which is not necessarily M4 (for
a harness that currently receives another harness's file, or none, the as-is arm is the comparator). A cell
needs at least 5 trials before it may influence a cutover decision. Metrics: adherence rate, critical-invariant
violations, first-correct-skill-invocation rate, false-positive invocations, always-loaded tokens, total tokens,
cost, wall time, rework turns.

### 6.4 Cutover gate (per harness)

Cutover decides **how a harness receives its rules**. It is not routing qualification: whether a harness is
eligible for a task type stays under the empirical-capability policy and its own sample floor. Passing this
gate never promotes a harness in `auto` routing.

Three tiers, replacing the earlier 14-day and 25-job soak, which no harness with low volume or an exhausted
balance could clear:

1. **Stage B.** Zero critical-invariant violations on that harness's scenarios, and adherence not worse than
   its own baseline arm by more than the margin. The margin is **provisional at 2 points**. After the pilot,
   it is replaced by a one-sided non-inferiority margin derived from the observed variance, with the lower
   confidence bound of adherence required to clear baseline minus the margin. Tokens no higher than baseline;
   among arms that clear this, choose by adherence per dollar.
2. **Full-spectrum trial.** One verified job for **each active task class** (6.6), run with
   `instruction.skill` at `on` for that harness through a **trial override**: a per-dispatch setting
   (`synlynk dispatch --module instruction.skill=on`, recorded on the job) that applies to that job's worktree
   only and is never written to `.synlynk/config.json`, so a trial can neither commit a premature cutover to
   `main` nor leave a dirty worktree. Only `modules switch` after the whole gate clears writes the config. A job
   counts only if it completes through the normal gates and shows no critical-invariant violation. A
   *non-invariant* failure (timeout, quota, infrastructure) may be retried once. A *critical-invariant*
   violation traced to the mechanism is never a bare retry: the mechanism is fixed and the harness re-clears
   Tier 1 before Tier 2 resumes.
3. **Watch, not soak.** After cutover, any critical-invariant violation traced to the mechanism
   auto-reverts that harness through the journaled switch (3.3). A regression in rework rate against the
   harness's own prior jobs raises a flag and does not block.

Risk assessment. One job per class cannot measure a rate. It does detect a systemic defect: with eight active
classes and a per-job failure rate of 30%, 20% or 10%, the chance that at least one trial fails is about 94%,
83% and 57%. Smaller defects pass the trial and are caught by Tier 3 and by the downstream gates, which the
kernel rule in 4.2 guarantees back every non-negotiable. The cost of being wrong is rework or a rejected
action, and the switch is one reversible command. The 25-job volume survives only as a *measurement window*
for reporting, not as a gate. The tiers must run in order, and Tier 2 is not skipped for harnesses that look
fine anecdotally.

### 6.5 Cost and quota (rough estimate, to be replaced by a measured pilot)

Population: 13 scenarios × 5 arms × 5 trials = 325 runs per harness. Claude, codex and agy (the initial wave) cost 975 runs; muse and grok are first-class population members and add 325 each, scheduled when their Stage A0 cards exist and quota or balance allows (6.3), so the full five-harness population is 1,625 runs. At an assumed $0.15–0.50 per run the initial wave is roughly $146–488, the full population roughly $244–813 (muse and grok about $49–163 each), and these figures should be replaced by a measured pilot figure. Reduce cost by running M0 only for the 6 critical scenarios
(diagnostic arm) if budget is tight.

**Pilot versus gate.** A 3-trial pilot per harness (agy, then codex, then claude, off-peak) is for estimating
variance and per-run cost and for debugging the scenario harness. Pilot results **inform** sample sizing but
**never count toward** the 5-trial threshold, so a pilot cannot satisfy the gate. The quota-capture
parser fix (gh:#5744) should land first so quota windows are known when scheduling.

### 6.6 Task classes (extensible)

The full-spectrum trial runs over the **active task-class set**. Classes are data, not code: a registry whose
built-in default is the set derived from this project's own job history (gh:#5751), overridable per project and
workspace, because other projects use synlynk for different work.

Default set (derived from about 4,450 story-linked jobs in the synlynk workspace, 2026-12-06): `implement`
(feature, backend, CLI plumbing, refactor), `test`, `bugfix`, `review` (review, approve, merge), `docs` (docs,
spec, blog, content), `frontend`, `infra` (devops, release, deploy as a dry run), `design` (architecture, pm,
brainstorm, planning). `security` and `ml-data` are optional classes that do not gate by default.

Extension rules:
- A project adds, retires or reweights classes in `.synlynk/config.json` under `task_classes`; a class has an
  id, a description, a gating flag, a weight, a representative trial recipe and an optional per-harness
  `out_of_scope` list (for a harness the capability policy excludes from that class, such as `review` for a
  harness without gh-write). Workspace-level overrides precedence: project config overrides workspace config,
  which overrides the built-in default set.
- The gate is always computed over the *active* set. A newly added gating class shows as uncovered for every
  harness until that harness passes one trial for it, or is explicitly marked out of scope for the class.
- Discovery of new classes is data-driven: when more than a set fraction of recent jobs (provisional 10%) fall
  outside every class or carry no `type_id`, counted only over jobs created after gh:#5751 lands so historical NULL rows cannot trigger false proposals, `synlynk` proposes a new class from the clustered job titles for
  human approval. It never adds one silently.
- Adding a gating class after a harness has already cut over flags that harness as uncovered in `doctor` and
  `status` pending a catch-up trial. It does not auto-revert or change routing.
- Class definitions are versioned; a gate result records the class-set version it was earned under.

## 7. Packaging split of the skill tree

- **Craft** (`skills.craft`): the 13 forked ceremonies. No `synlynk` imports and no CLI assumptions beyond what
  the individual skill states. Useful standalone, and consistent with the modular-ecosystem suite's isolation
  rule.
- **Governance** (`skills.governance`): `using-agent-studio`, `using-github`, `managing-work-items`,
  `using-memory-and-devlogs`, and `using-synlynk`. Coupled to the synlynk CLI.
- Per-skill enable/disable is implemented by filtering at manifest-generation time, driven by the `modules`
  settings, because plugin systems toggle at plugin granularity.
- Distribution of `skills.craft` as a standalone package is deferred until the first harness cutover is stable
  and a regular release cadence exists. This addendum only fixes the boundary so that it is possible, and a CI
  check enforces it: craft skills must contain no `synlynk` imports and no synlynk CLI assumptions.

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

- Tasks 1–19 (skill content) are unchanged and can proceed in parallel with Sections 3 and 6.0 to 6.2.
- **Tasks 20–21 (manifests and `SessionStart` hook) are amended:**
  - The hook is installed but **inert unless `instruction.skill` is `shadow` or `on` for that harness**, so
    it cannot compete with superpowers injection before the provider gate exists. The superpowers disable or
    namespacing in 4.2 is performed by the same registry switch, not by the hook.
  - Manifests and delivery cover grok, muse and local through the delivery target recorded in their Stage A0
    capability cards (4.2), in addition to the original four loaders, and their tests must assert the
    inert-by-default behavior. Prompt inlining is used only where a card shows no loadable surface.
- **Task 22 changes:** generate the kernel and reuse the `synlynk:harness` marker instead of introducing
  `instruction-pointer`.
- **Task 23 is gated** on the Section 6.4 gate for the harness being migrated, and on `instruction.skill` being
  `on` for it. It is no longer a single migration of all four files.
- **New tasks:** T0 rule inventory and CI test; module registry, settings, CLI and `doctor` check; sparse-cone
  and inlining changes; per-job provider/version recording; Stage A0 discovery probes and capability cards
  (gh:#5752); task-class registry and `type_id` / `pr_review_cycles` recording (gh:#5751); kernel 40-line CI
  cap and craft-boundary CI check; Stage A probes; Stage B harness and scenarios.
  These need numbering and GOVERNS-linked stories when the plan is amended.

## 10. Decisions and remaining open questions

Resolved 2026-12-06 (Amendment 1):

1. **Kernel scope.** One shared kernel for all harnesses, at most 40 lines, CI-enforced; each line gate-backed
   and mapped to a Stage B scenario (4.2).
2. **Settings location.** The project file wins over the global file. `instruction.*` keys are project-only;
   personal defaults for optional modules may be global (3.2).
3. **Margin and soak.** Zero tolerance for critical invariants stays. The 2-point margin is provisional until
   the pilot. The 14-day and 25-job soak is replaced by the three-tier coverage gate (6.4), with the task
   classes held in an extensible registry (6.6).
4. **Standalone `skills.craft`.** Not now. Boundary fixed and CI-enforced; publication deferred (7).
5. **Loader-less and non-core harnesses.** Neither inlining nor any adapter is assumed. Delivery targets come
   from Stage A0 capability cards; the local, gateway and model-server stacks have their own discovery epic
   (6.0, gh:#5752, gh:#5753).

Still open:

1. The final kernel line list, once Stage B scenarios exist to map each line to.
2. The pilot-derived non-inferiority margin and the Tier 3 rework-regression threshold.
3. ~~How Stage A0 resolves the shared-`AGENTS.md` collision~~ Resolved by Amendment 2 (2026-12-13): per-harness
   section scheme (6.0.1).
4. The class-discovery threshold in 6.6 (provisional 10%).

## 11. Out of scope

Stage 1 MCP tools and Stage 2 control-plane bundling (base spec); domain and industry skill packs; extracting
the modules listed in Section 8; any change to `superpowers` itself; building the standalone-suite bridge
facades beyond what the registry requires.
