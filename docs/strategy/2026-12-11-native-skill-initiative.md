# Native skill initiative

**Status:** Initiative authority, 2026-12-11. This file decides what the initiative is, which goal owns it, and which documents are in force. It does not replace the design spec.

**Goal:** `goal-483f99a3` (GitHub issue #5371). This is the only goal for the initiative. Do not open a second one. The ledger row is `active`, `placement_status=post_launch`, arc `arc-27`. Its outcome and criterion still describe the 2026-11-18 inventory (13 ceremonies, 4 unique skills, 24 plan tasks). That text is stale. Rewrite it to the outcome below before any new story is dispatched. `synlynk goal update` cannot edit outcome text, so the rewrite is a ledger edit of its own, not a side effect of this document.

## Outcome

One skill pack replaces the duplicated SOP prose inside the harness instruction files. The generated fence stays. A person using Claude, Codex, Cursor, or Antigravity gets the same procedures, loaded when the task needs them. A host with no skill loader still gets the fence card and the CLI.

Stage 0 is done when all of the following are true:

- The pack matches the inventory in the surface spec: 13 forked ceremonies, `using-synlynk`, and the nine unique skills. `using-vizor` is not one of them.
- Every `SKILL.md` passes the host-compliance contract in that spec (`dec-31a9458c`): `skills-ref validate`, `Use when` / `Not for`, 500-line body cap, 80-line cap on `using-synlynk`, and `SKILL_PACK_DESCRIPTION_BUDGET = 6000`.
- `synlynk init` copies the pack into `.claude/skills/` and `.agents/skills/`, refreshes only a copy it installed, and leaves a foreign same-name skill alone.
- `skills/` is in the sparse cone. Instruction files are the fence card plus a pointer. SessionStart injects the pointer, not the command index.
- The command index is `using-synlynk/references/commands.md`, generated from `COMMAND_TAXONOMY`.
- Proposal verbs exist as gated CLI wrappers. The text-and-deeplink Companion hint ships. OpenUI does not.

A partial tree is already on `main` under `skills/synlynk/`: the 13 ceremonies, `using-synlynk`, and the original four unique skills. It predates the surface inventory and the compliance contract. It is not Stage 0.

## What is in force

Read in this order. Later rows do not overrule earlier rows inside their own job.

| Order | Document | Job |
|---|---|---|
| 1 | This strategy | Scope, the single goal, document precedence, what is not in force |
| 2 | `docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md` | Design: inventory, fence, lifecycle, Companion, catalog, host compliance. Accepted by `dec-977d461f` and `dec-31a9458c`. Not implementation approval |
| 3 | `docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md` | Mechanisms the surface spec does not restate: fork-and-adapt, thin pointers, Stage 0 shell-outs, why coexistence lost. Its inventory is not in force |

`dec-c2381de2` cut `using-vizor` and kept the five added skills. `dec-977d461f` kept the fence, put `skills/` in the sparse cone, required proposal CLI verbs, and cut the autonomy ladder. `dec-31a9458c` fixed the install and frontmatter contract. Those records are the votes. The surface spec is the text that implements them.

## What is evidence, not authority

| Document | What it is |
|---|---|
| `docs/superpowers/specs/2026-12-09-native-skill-surface-audit.md` | The gap table that produced the five added skills |
| `docs/superpowers/specs/2026-12-09-native-skill-cli-coverage.md` | Fence, 108-command check-off, constitution, IBPD, lifecycle, Companion |
| `project-docs/decisions/2026-12-09-validate-the-updated-synlynk-native-skil.md` | `dec-c2381de2` |
| `project-docs/decisions/2026-12-09-assess-the-revised-consolidated-synlynk.md` | `dec-977d461f` |
| `project-docs/decisions/2026-12-11-record-the-compliance-hardening-for-the.md` | `dec-31a9458c`. Claude and Grok sat. Agy and Codex did not |
| `docs/superpowers/specs/2026-12-06-native-skill-modular-providers-addendum-design.md` | Source of the fence finding the surface spec adopted. Its module registry is not adopted |
| `docs/strategy/2026-12-02-positioning-and-ux-shape-brainstorm.md` | The positioning session that led here. It is not the product-face spec |
| `project-docs/decisions/2026-11-18-slot-synlynk-native-skill-goal-483f99a3.md` | `dec-db39a676`. Places this goal on the roadmap. The slot text still says v0.39.0 and the old inventory |
| `docs/superpowers/specs/2026-06-27-bs7-skill-pack-interoperability-design.md` and `docs/brainstorm/bs7-skill-pack-interop/` | Coexistence. Rejected. The initiative absorbs the ceremonies |
| `docs/superpowers/specs/2026-09-01-harden-harness-instructions-todo-state-db-design.md` | How the fence is generated today. The fence stays; the SOP prose moves |
| Agy local note, 2026-12-09, `~/.gemini/antigravity-cli/brain/abce0ebe-6268-44ff-8f41-2d5640858870/synlynk_interfaces_skill_gap_analysis.md` | Interface inventory and the "runtime + skill only" recommendation. Not in git. Disposition is the next section. It is not a second design |

## Agy's runtime-plus-skill note, held

Agy's 2026-12-09 session asked whether Synlynk should ship as the Python runtime plus the skill pack and defer every other interface. The operator on that session held the architectural decision until the shape was ready. This initiative keeps that hold.

Adopted from that note, and already written into the surface spec:

- The five unshipped skills: `setting-up-synlynk`, `dispatching-work`, `using-proposal-studio`, `using-capability-and-cost`, `using-context`. Agy also listed `using-vizor`. That skill stays cut.
- `synlynk proposal` verbs so a harness can act without opening Vizor.
- `skills/` in the sparse cone.
- CLI-first shell-outs with `--json`. Skills do not name Claude-only tools.
- Hard gates, the daemon, and `watch` stay in the Python runtime. A skill cannot enforce them.

Not adopted:

- Freezing Vizor, the TUI, VS Code, or Companion. Companion stays the fence voice and deeplinks into Vizor rooms that already exist.
- A new goal, and parking `goal-bccda8b7`, `goal-658aa384`, or `goal-db652d93`. Those stay Vizor goals.
- `goal-75aba14e` is the reversible instruction-delivery goal from the 2026-12-06 addendum. It is not a second goal for this initiative. The module registry in that addendum stays unadopted.
- A third install path at `.github/skills/`, symlinks, and a separate `synlynk skills install`. `synlynk init` remains the only installer, and it copies into `.claude/skills/` and `.agents/skills/` only. Copilot's `.github/skills/` path is noted and not in the contract.

`skills/synlynk/` on `main` has 18 directories: the 13 ceremonies, `using-synlynk`, and the original four. Agy's chat said 19. The tree does not yet contain the five added skills.

## Portfolio check-off

Every shipped top-level command is reachable. Forty are the body of a skill. Twenty-eight are a subsection. Forty are a `synlynk help <command>` line in `using-synlynk/references/commands.md`. The help line means read the command's help. It does not mean invent a workflow. The counts are in the surface spec's "Catalog reach" section. This table is the user-task view of that rule.

| User task | Skill that owns it | Runtime that enforces it |
|---|---|---|
| First install, init, new, quickstart, onboard, doctor | `setting-up-synlynk` | `init`, `new`, `doctor` |
| Scan, pack, impact, domain status | `using-context` | `scan`, `pack`, `impact` |
| Intent, goals, stories, backlog, generated roadmap | `managing-work-items` | `intent`, `goal`, `story`, `backlog` |
| Decide, and "approved is not permission to build" | subsection of `brainstorming` | `decide` |
| Write the plan, spec lint | `writing-plans` | `spec lint` |
| Proposal approve, hold, revise, drop, reorder, pin | `using-proposal-studio` | `proposal` verbs, Stage 0. Not `synlynk release` |
| Roles, charters, fleet | `using-agent-studio` | `roles`, `charter`, `fleet` |
| Measured harness, cost, quota, ceiling | `using-capability-and-cost` | `capability`, `cost`, `quota`, breaker |
| One job: link, pack, dispatch, logs, effect | `dispatching-work` | `dispatch`, GOVERNS preflight |
| Fan-out | `dispatching-parallel-agents`, points at `dispatching-work` | `dispatch`, `swarm` |
| Worktree | `using-git-worktrees`, `finishing-a-development-branch` | worktree hook |
| Review, policy, GitHub writes | `using-github`, `requesting-code-review`, `receiving-code-review` | `pr check`, `policy check-merge` |
| Effect check before calling work done | subsection of `verification-before-completion` | effect check |
| Live incident | subsection of `systematic-debugging` names `heal` and `sentinel` | `heal`, `sentinel` |
| Memory, devlog, bearings, edition | `using-memory-and-devlogs`; bearings and `edition show` in `using-synlynk` | `bearings`, `edition` |
| Which Vizor room | room map inside `using-synlynk`, not `using-vizor` | `viz` |
| Watch, daemon, release, relay, media, testbed, backup, marketing, ibpd quote | no skill. Help line only | the CLI. `watch` and `daemon` stay deferred as their own skills |

Direct invocation stays only where a skill names the verb. The other commands stay in the index.

## Not in force

- `docs/superpowers/plans/2026-11-18-synlynk-native-skill.md`. It still builds the 13+4 inventory in 24 tasks. Revise it against the surface spec before dispatch. Do not implement from it.
- A second goal, a second skill tree, or a skill per command.
- `using-vizor`, the autonomy ladder, OpenUI, `watch`/`daemon` skills, a commercial IBPD skill, and domain-pack authoring. Stage 1 is typed MCP. Stage 2 is the namespaced plugin and daemon bootstrap.
- Issue #5353 adherence verification. Still deferred. The task-boundary decision (`2026-12-07`) already says `using-synlynk` is advisory and the CLI, hooks, and gates stay correct when the model ignores the skill. That rule stands.
- Treating the partial `skills/synlynk/` tree on `main` as finished Stage 0.

## Adjacent, owned elsewhere

Companion (`docs/superpowers/specs/2026-10-31-companion-v2-design.md`, onboarding Stage 8) is the fence voice: four lines plus a deeplink into an existing Vizor room. It does not dispatch, merge, approve, lease, or delete. No `using-companion` skill.

The constitution and IBPD stay sections inside skills, not skills of their own. Laws 0 and 1 stay on the fence and in CLI gates.

## Before anyone builds

1. Rewrite the `goal-483f99a3` outcome and criterion to the outcome in this file, and point issue #5371 at this strategy and the surface spec.
2. Revise `docs/superpowers/plans/2026-11-18-synlynk-native-skill.md` so every task matches the surface inventory and the host-compliance contract. Generate GOVERNS-linked stories on `goal-483f99a3` from that plan. Do not add a second goal.
3. Dispatch only after that plan is committed. Panel acceptance of the spec is not permission to implement.
