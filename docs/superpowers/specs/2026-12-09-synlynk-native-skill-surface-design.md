# synlynk-Native Skill — Surface Update

## Status

Initiative authority is `docs/strategy/2026-12-11-native-skill-initiative.md`. This file is the design. The goal is `goal-483f99a3`. Do not open another goal for this work.

Accepted with cuts, 2026-12-09, by decide panel `dec-977d461f` (claude, codex, grok). Agy was probed with `agy -p` immediately before the sitting and returned `RESOURCE_EXHAUSTED` (HTTP 429). No Agy vote is counted. The record is `project-docs/decisions/2026-12-09-assess-the-revised-consolidated-synlynk.md`. This accepts the revision of the inventory in `dec-c2381de2`. It is not implementation approval.

The panel's conditions, now part of this spec: `skills/` in the sparse cone has a test that asserts it; the fence card names which skill to load for ideate, build, operate, and sustain; proposal verbs are thin wrappers that use the same role and merge-authority gates as the studio, with refusal tests for a wrong role and for a Companion-originated call. The autonomy ladder stays out of Stage 0. Claude asked for that cut. Codex and grok did not argue it. The recorded decision still lists it as a cut, and this spec follows that record.

Operator follow-up after `dec-977d461f`: OpenUI stays a deferred opt-in. Stage 0 still ships a text-and-deeplink Companion so a richer Vizor view can open inside the interaction when the moment needs it. The skill catalog must reach every shipped command, including commands that are not their own skill.

The absorb-and-fork decision in the original spec stands.

Compliance hardening, 2026-12-11, decide panel `dec-31a9458c` (claude, grok). Adopted with named cuts. Agy was not seated (`RESOURCE_EXHAUSTED`, HTTP 429). Codex was not seated (usage limit, retry after 2026-12-13 22:52). Codex's 2026-12-10 agreement is prior evidence and is not a vote on this record. The record is `project-docs/decisions/2026-12-11-record-the-compliance-hardening-for-the.md`. It is not implementation approval.

## References

- **Original design, approved 2026-11-18:** [`docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md`](2026-11-18-synlynk-native-skill-design.md). Problem statement, why a fork beats coexistence or thin wrappers, the five mechanisms that make one tree consistent across harnesses, Stage 0 shell-outs, and the deferred MCP and packaging stages all live there. This update does not restate them.
- **Surface audit, 2026-12-09:** [`docs/superpowers/specs/2026-12-09-native-skill-surface-audit.md`](2026-12-09-native-skill-surface-audit.md). The gap table. The inventory below is the response to that table.
- **CLI, constitution, lifecycle, and Companion analysis:** [`docs/superpowers/specs/2026-12-09-native-skill-cli-coverage.md`](2026-12-09-native-skill-cli-coverage.md). The obligations in this spec are the decisions taken from that analysis.
- **Agy interfaces gap analysis, 2026-12-09:** local note `synlynk_interfaces_skill_gap_analysis.md`. It confirms the five added skills and adds the proposal-CLI parity gap, sparse-worktree visibility, and `--json` receipts.
- **Instruction delivery risks:** `docs/superpowers/specs/2026-12-06-native-skill-modular-providers-addendum-design.md`. The fence section below adopts its finding that a static skill cannot carry generated per-repo content. It does not adopt that addendum's module registry.
- **Companion:** `docs/superpowers/specs/2026-10-31-companion-v2-design.md` and Stage 8 of `docs/superpowers/specs/2026-11-07-unified-onboarding-and-fenced-companion-design.md`.
- **Host compliance record, 2026-12-11:** `project-docs/decisions/2026-12-11-record-the-compliance-hardening-for-the.md` (`dec-31a9458c`). The contract in "Host compliance" below.
- **Stale plan:** `docs/superpowers/plans/2026-11-18-synlynk-native-skill.md` still describes the original 13+4 inventory. Revise that plan only after this revision is accepted. Do not implement from it as it stands. The plan must also carry the host-compliance contract before any skill file is written.

## What stays as decided in the original

- One canonical tree at `skills/synlynk/`, forked and adapted from Superpowers, MIT-credited.
- Root instruction files become thin generated pointers. That remains the fix for issue #5367.
- `using-synlynk` is the SessionStart map. It stays thin.
- Stage 0 calls the installed `synlynk` CLI. No new runtime and no new packaging.
- Dynamic domain-pack authoring and distribution stay deferred. Reading the active pack does not.
- The studios the audit found are in the tree as procedures. The panel cut a separate Vizor skill. `using-synlynk` carries the room map, and `synlynk viz` opens the rooms.

## Updated inventory

```
skills/synlynk/
  using-synlynk/SKILL.md
  brainstorming/SKILL.md
  writing-plans/SKILL.md
  writing-skills/SKILL.md
  test-driven-development/SKILL.md
  systematic-debugging/SKILL.md
  using-git-worktrees/SKILL.md
  subagent-driven-development/SKILL.md
  dispatching-parallel-agents/SKILL.md
  finishing-a-development-branch/SKILL.md
  requesting-code-review/SKILL.md
  receiving-code-review/SKILL.md
  verification-before-completion/SKILL.md
  executing-plans/SKILL.md
  setting-up-synlynk/SKILL.md
  dispatching-work/SKILL.md
  using-proposal-studio/SKILL.md
  using-capability-and-cost/SKILL.md
  using-context/SKILL.md
  using-agent-studio/SKILL.md
  using-github/SKILL.md
  managing-work-items/SKILL.md
  using-memory-and-devlogs/SKILL.md
```

Per-harness manifests and `hooks/hooks.json` are unchanged from the original architecture.

### Skills added because the audit named a missing task

- **setting-up-synlynk.** Brownfield starts with `synlynk init` only when the repo has no Synlynk state, then `scan`, `doctor`, and `onboard` when artifacts are broken. Greenfield starts with `synlynk new`. `quickstart` is the path that ends in one verified dispatch. The skill stops at the handoff to dispatch, context, and cost.
- **dispatching-work.** One unit of work, in order: a linked goal or story (fail closed when GOVERNS is in enforce mode), a context pack, a harness and model from the capability skill, `synlynk dispatch` as the accountable role, then `jobs` and `logs`. Exit 0, an empty diff, `unknown`, and an unverified GitHub write are not success. `jobs handoff` is the stall path. Capacity is the last section: the current machine by default; `synlynk swarm lease` only when the run should not stay on the laptop, with the existing idle timeout, dead-agent watchdog, and max duration. The skill must not describe a machine `swarm status` does not show.
- **using-proposal-studio.** The human gate. Gestures: approve, hold, revise, drop, reorder, pin. Those gestures exist on Vizor Proposal Studio and do not exist as `synlynk proposal` verbs. Stage 0 adds those verbs as wrappers around `synlynk/roadmap_studio.py` before the skill tells a harness to open Vizor. Approve is the release gesture for a proposal. `synlynk release` is a different command and is not this skill. `pm wake` and `maintainer wake` produce the queue. The skill reads and acts. It does not reimplement the sweep. A short IBPD note says who is driving: Tier 1 the customer, Tier 3 the customer only approves. It does not implement quotes.
- **using-capability-and-cost.** Read the ledger with `--json` when the command supports it. `synlynk capability report`, or `synlynk score list` for one story. Name a harness, model, task type, sample count, and quality only when that pair has at least 5 samples. Below that, say unmeasured and stay inside the eligible set. `synlynk cost log` for work this session did outside a dispatched job. `synlynk status` for the ceiling. Stop when the breaker trips. Actual versus estimate comes from `cost_entries`. `synlynk quota` is headroom. A customer quote from `synlynk ibpd quote` is not a cost row. Do not invent a dollar figure or a quality score. Model discovery and gateway dispatch are named as reads (`synlynk models`, `synlynk gateway`) and are not a second router.
- **using-context.** `synlynk scan` refreshes the code graph and the doc sidecar. `synlynk pack` and `synlynk context pack` build the pack. `synlynk impact` is blast radius. `synlynk domain status` names the active pack and the slice size. Ceilings already in force: about 3,000 tokens for the code pack, 1,500 for a domain slice. Show a receipt. Do not browse the graph as a product, and do not author a pack. The panel kept this separate from `setting-up-synlynk`. Claude would have merged them. Codex and grok did not. Context is used when no job is being dispatched, and the entry conditions differ.

### Original four, with boundaries the audit required

- **using-agent-studio.** Roles, charters, `synlynk agent`, `synlynk fleet list|apply`, and who is actually staffed. The allocation table and the floor of 5 are enforced in `using-capability-and-cost`. The GOVERNS preflight is enforced in `dispatching-work`. This skill names the accountable role and does not restate those procedures. The L1–L3 autonomy ladder is deferred. `dec-977d461f` cut it from Stage 0.
- **using-github.** Unchanged from the original: role shim, non-author review, cross-harness and cross-model review, `synlynk policy check-merge`, `--requires-gh-write`, personal token off limits.
- **managing-work-items.** Intent through stories. `synlynk intent capture` and `intent list`, then goals, stories, and backlog. `roadmap.md` and `todo.md` stay rendered views. The drift gate and the "plan committed, then generate linked stories" rule stay here. Accepting or rejecting a packaged proposal is `using-proposal-studio`. IB-PMEO activity types and archetype assignment are a section of this skill only as a label on the story. They are not a new command and not a new skill.
- **using-memory-and-devlogs.** Unchanged from the original.

### Subsections inside ceremonies, not new skills

- **brainstorming** records a dilemma with `synlynk decide`. Ledger status `approved` means the panel spoke. It is not permission to implement. `--record` only when the operator asked to record. **writing-plans** runs spec lint where the constitution requires frontmatter. A lint failure stops the plan.
- **systematic-debugging** carries the Live Issues SOP from `AI_INSTRUCTIONS.md`: declare severity, no fix before the cause is confirmed, Sev1 gets an RCA document. `synlynk heal` and `synlynk sentinel` are the commands that act on an incident. The skill names them and does not invent a repair.
- **verification-before-completion** requires the effect check. `effect_state=unknown` is not verification.
- **dispatching-parallel-agents** stays the fan-out skill and points at `dispatching-work` for a single job.
- **using-synlynk** states home versus dispatched, reads `synlynk edition show` before it offers GOVERNS or a studio, and injects `synlynk bearings` as outcomes rather than law numbers. It maps the skills above and ends with the command index in "Catalog reach" below. It holds the room map the panel refused to make a skill: Proposal Studio points at `using-proposal-studio`, Agent Roles at `using-agent-studio`, Architect Map at `using-context`, Effort and Cost at `using-capability-and-cost`, Infra at the capacity section of `dispatching-work`. The fence hint is Companion output, defined below. The map does not copy the other skills' procedures.

These names are not separate skills: `using-GOVERNS`, `using-goals`, `using-intent`, a second dispatch skill, a cost skill beside the capability skill, `using-agents`, `using-swarm`, `using-domain`.

## Still not a skill of their own

Marketing ceremony, testbed, relay and mesh operations, media generation, credit grants, backup and state quarantine, spike eval, `exec`, the daemon, named `synlynk release`, and ledger recovery (`state`, `rollback`, `migrate`) do not get skills. `edition show` is a read inside `using-synlynk`. `ibpd quote` is named as not-a-cost-row. None of these are absent from the catalog. "Catalog reach" below puts each one on a `synlynk help <command>` line inside `using-synlynk`. The coverage note remains the check-off: 108 top-level names, 40 in a skill body, 28 in a subsection, 40 reached only through that index.

## The fence stays

Skills replace `SOP_BLOCKS`. They do not replace `<!-- synlynk:harness -->`.

The fence, written by `synlynk/parity.py` and `synlynk/probe.py`, carries generated facts a skill file cannot: the headless contract and the valid and invalid flags for this harness, the role table from `.synlynk/config.json`, the repo branch convention, the role line, and the scan card. `instructions status`, `roles --fix`, and the instruction-receipt merge check key off that marker. A second pointer marker collides with it.

Stage 0 shrinks each instruction file to that contract card plus one pointer at `using-synlynk`. The card names the skill for each lifecycle phase: ideate, build, operate, sustain. Always-on rules stay CLI gates. "Do not commit to main" may be restated on the card. It is enforced by the hook.

`skills/` is added to `MANDATORY_SPARSE_CONE_DIRS`, with a test that a sparse worktree contains `skills/synlynk/`. A dispatched worktree that cannot see the pack does not have this design. `synlynk init` is the only installer. It copies each skill directory into `.claude/skills/` and `.agents/skills/`. Copies, not symlinks. The installed copies are generated and are never hand-edited. Shell-outs prefer `synlynk … --json` where the command supports it. Muse scans `.claude/skills` and `.agents/skills` in a trusted workspace (verified 2026-12-13, addendum 6.0.1), so the same copies reach it, and dispatch must pass `--trust-workspace`. Grok scans `.claude/skills`. Neither has a Synlynk loader of its own. Local has no skill loader, so its path is the CLI plus the fence card, and it gets no skill directory.

## Lifecycle split

| Phase | Lives in skills | Stays in the fence | Stays in the runtime |
|---|---|---|---|
| Ideate | Setup, domain and scan, decide, intent, goals, stories | Role line and scan card | `new`, `init`, `scan`, `domain`, `intent`, `decide`, `goal` |
| Build | Plans, pack, dispatch, tests, review, effect check | Dispatch flags and headless contract | `dispatch`, `jobs`, effect check, GOVERNS preflight |
| Operate | Cost ceiling and breaker, jobs and logs | Nothing live | `watch`, `daemon`, `sentinel`, `quota`, the breaker |
| Sustain | Live Issues, heal and sentinel names, worktree cleanup, devlog | Do not commit to main, branch name, trailer | `heal`, `release`, `checkpoint`, recovery commands |

Ideate and build are the skill pack. Operate is the runtime, with one cost skill beside it. Sustain's always-on rule stays on the fence. Moving the breaker or the main-branch rule into a skill means they fire only when the model remembers.

## Constitution and IBPD, as sections rather than skills

Law 0 (secrets) and Law 1 (attribution, trailer, `whoami`) stay on the fence and in CLI gates. They do not become skills. Law 2 is the effect check. Law 3 is the cost skill. The intent invariant is the dispatch preflight. Spec lint is the writing-plans subsection above.

IBPD tiers are a paragraph in `using-proposal-studio` and `using-capability-and-cost`, not `using-ibpd`. Tier 2 decide sessions stay the brainstorming ceremony. A quote is not a cost row. No new commercial skill until those commands are on the daily path.

## Companion, text and deeplink

Companion (`docs/superpowers/specs/2026-10-31-companion-v2-design.md`) is the voice at the fence, not a skill and not a second runtime. Stage 0 ships the text message plus a deeplink. That is how a richer Vizor view appears inside the interaction without a new UI toolkit.

Every fence hint has the four parts already specified: signal, context, nudge, link. The nudge names one command or one skill. When the moment needs more than those four lines, the link opens the existing Vizor room for that moment:

| Moment | Text says | Deeplink opens |
|---|---|---|
| A proposal is waiting | The verb, or `using-proposal-studio` | Proposal Studio |
| Spend or a rating is the point | The figure, or `using-capability-and-cost` | Effort and Cost |
| The pack or the graph is the point | The receipt, or `using-context` | Architect Map |
| A job is stalled | `jobs` or `logs`, or `dispatching-work` | The job row in Vizor |
| The fleet is the point | The staffed role, or `using-agent-studio` | Agent Roles |

The home-harness path is that text in the CLI fence, the same text on `companion://current`, and an OSC 8 or markdown link the host can open. IDE and desktop hosts that cannot draw Vizor still show the text and the URL. They do not need a private renderer. Discord, Slack, and mobile stay other renderers of the same message.

Constraints:

1. The nudge names one command or one skill. It does not restate the procedure.
2. Companion does not dispatch, merge, approve, lease, or delete. Stage 8 of the onboarding spec already says observe and assist. The v2.1 example that tells a user to re-dispatch with sandbox bypass is rejected.
3. A nudge may name a command a skill owns, or any command in the catalog index below. The deeplink never replaces the verb.
4. The Vizor URL is the rich view. The command is the action.

No `using-companion` skill. Companion's relationship ladder does not override skill triggers or FTUE.

## OpenUI stays opt-in

OpenUI (thesysdev/openui, OpenUI Lang, documented at openui.com as of 2026-12-08) turns model output into UI by streaming a compact language that a renderer maps onto a component library you define. First-party renderers exist for React, Vue, Svelte, Angular, SwiftUI, Jetpack Compose, and chat channels. The reviewed docs do not show a terminal renderer or a Claude Code, Codex, or Cursor embed. It also brings a Node toolchain.

That makes OpenUI a later, optional renderer for the same Companion message, not the way Stage 0 shows Vizor. Stage 0 uses the text and the deeplink onto Vizor pages that already exist. If OpenUI is enabled later, it may lay out proof, cost, proposal, and job cards. Buttons on those cards may call only CLI verbs the runtime already gates. Generative layout is allowed. Generative actions are not. Turning OpenUI on does not remove the text-and-deeplink path. Hosts that cannot render OpenUI Lang keep the text and the link.

## Catalog reach

A final pass over the 108 top-level commands (the allowlist of 100 plus `bearings`, `edition`, `gc`, `hook`, `ibpd`, `maintainer`, `new`, and `registry`) asked a weaker question than "does this command have its own skill": can a harness reach it from the catalog at all.

Forty commands are the body of a skill. Twenty-eight are a named subsection of the nearest skill (`heal` and `sentinel` in debugging, `edition show` in `using-synlynk`, proposal verbs in `using-proposal-studio`, and the other partials in the coverage note). Fourteen were excluded from the daily pack, and twenty-six had no owner. Those forty are still product functionality. They become reachable by one index, not by forty new skills.

The index is `using-synlynk/references/commands.md`, generated from `COMMAND_TAXONOMY`. `using-synlynk/SKILL.md` links it in one line and does not paste it. SessionStart injects that short pointer, not the index. `synlynk --help` stays the index a host with no loader can read. Each line is either `owned by <skill>` or `synlynk help <command>`. The help line is the procedure: read the command's help, do not invent a sibling workflow. The index covers at least:

- Daily but not given a skill of their own: `exec`, `run`, `launch`, `open`, `daemon`, `watch`, `config`, `configure`, `sync`, `schedule`, `release`, `workspace`, `identity`, `whoami`, `type`, `harness`, `gateway`, `models`, `local`, `ops`, `selftest`, `report`, `audit-docs`, `spec`, `hook`, `registry`, `state`, `rollback`, `migrate`, `gc`, `instructions`.
- Left out of the daily pack, still listed so they are not invisible: `testbed`, `media`, `spike`, `marketing`, `relay`, `team`, `mesh`, `connector`, `concierge`, `addon`, `notify`, `tui`, `backup`, `credit`, `ibpd`.

`ibpd` stays on the help line. The tier paragraph in the proposal and cost skills is the only IBPD prose in the pack. After this index, nothing shipped at the top level is absent from the catalog. Direct invocation remains only where a skill already names the verb.

## Host compliance

`dec-31a9458c` adds the authoring and install contract. The canonical tree stays `skills/synlynk/<skill>/SKILL.md`. A host does not scan that tree. `synlynk init` copies each skill into the directories the hosts do scan.

| Destination | Who reads it |
|---|---|
| `.claude/skills/<skill>/` | Claude Code. Grok also scans this tree, and Muse does in a trusted workspace only; neither has a Synlynk loader of its own. |
| `.agents/skills/<skill>/` | Codex, Cursor, Antigravity, and Muse (trusted workspace only). |

Install rules:

- Copies, not symlinks. The copy is generated.
- Each installed `SKILL.md` carries installer provenance in the Agent Skills `metadata` map: `synlynk-installer: synlynk-init` and `synlynk-source-digest` set to the sha256 of the source `SKILL.md`. Both values are strings.
- If a same-name skill is already installed and that provenance is present, and the digest differs from the current source, `init` refreshes the copy.
- If a same-name skill is already installed and that provenance is absent, `init` warns and leaves the file untouched. A foreign skill, including an installed Superpowers ceremony of the same name, is not overwritten.
- Grok and Muse need no adapter of their own: Muse scans both trees (verified 2026-12-13, addendum 6.0.1) but only in a trusted workspace, so dispatch must pass `--trust-workspace`; Grok scans `.claude/skills`. Neither has a Synlynk loader. Local receives no installed skill directory. The fence card plus the CLI is the fallback path.

Every `SKILL.md` must pass `skills-ref validate` before it is installed:

- `name` is 1–64 characters, lowercase letters, digits, and hyphens, with no leading, trailing, or doubled hyphen, and it equals the directory name.
- `description` is 1–1024 characters. It says what the skill does, then `Use when`, then `Not for`.
- The body stays at or under 500 lines. `using-synlynk/SKILL.md` stays at or under 80 lines. Detail moves to `references/`.

The pack-wide budget is the named constant `SKILL_PACK_DESCRIPTION_BUDGET = 6000`. It counts the characters in every skill's `name` plus `description`. It is a Synlynk budget so the startup list stays under Codex's roughly 8,000-character cap. It is not a limit any loader enforces.

CI fails the pack when any of these is true:

1. An inventory skill is missing. An empty validation loop does not pass.
2. `skills-ref validate` fails, or a description has no `Use when` and no `Not for`.
3. `SKILL_PACK_DESCRIPTION_BUDGET` is exceeded, any `SKILL.md` exceeds 500 lines, or `using-synlynk/SKILL.md` exceeds 80 lines.
4. `skills/` is absent from the sparse cone, or a temp install into `.claude/skills/` and `.agents/skills/` does not match the source plus the provenance fields.
5. A skill names a `synlynk <cmd>` that is not in `COMMAND_TAXONOMY`.
6. The fence card or a CLI gate fails when no skill loader is present.

The namespaced plugin (`/synlynk:<skill>`) stays Stage 2. It does not block this contract. Namespacing fixes a Claude invocation collision. It does not replace the install-time refusal to overwrite a foreign skill.

## Stage 0 deliverable

- Fork and adapt the 13 ceremony skills, including the subsections above. Each file meets the host-compliance contract.
- Author `using-synlynk` and the nine unique skills. Five exist because of the audit. `using-vizor` stays cut. `using-synlynk/SKILL.md` is at most 80 lines and links `references/commands.md`.
- Shrink harness instruction files to the contract card plus a pointer. Do not delete the fence. SessionStart injects the pointer, not the command index.
- Add `skills/` to the sparse cone. `synlynk init` copies the pack into `.claude/skills/` and `.agents/skills/` under the provenance rules above.
- Add `synlynk proposal list|approve|hold|revise|drop|reorder|pin` as thin wrappers around `synlynk/roadmap_studio.py`. Mutating verbs use the studio's role and merge-authority gates. Tests refuse a wrong role and refuse a call whose origin is Companion. Approve is a separately reviewable story.
- Shell out to the installed CLI, preferring `--json`. No new daemon and no Companion skill.
- Ship the text-and-deeplink Companion hint: four lines, and a Vizor URL when the moment needs the room. OpenUI is not part of this deliverable.

## Deferred

Unchanged from the original spec: Stage 1 typed MCP tools once that server exists, Stage 2 plugin install that also bootstraps the daemon, domain-pack authoring, and issue #5353 adherence verification. Reading `synlynk domain status` is in Stage 0, inside `using-context`. The Stage 2 plugin is also the namespaced `synlynk` plugin. Shipping it is not required for the copy-install in Stage 0.

Added by this revision, still deferred: OpenUI as an opt-in Companion renderer, operate-phase skills for `watch` and `daemon`, and a commercial IBPD skill. The text-and-deeplink Vizor path is not deferred. It is Stage 0.
