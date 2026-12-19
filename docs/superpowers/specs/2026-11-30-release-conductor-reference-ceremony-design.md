# Inaugural Reference Ceremony: `release-conductor` — Design

**Story:** `story-6ff70a5e` · **Issue:** gh:#3011 · **Goal:** `goal-a222b393` (Agent Charter Framework)
**Date:** 2026-11-30 · **Author role:** pm (headless dispatch, `job-496405d8`)
**Status:** Draft — awaiting Nikhil sign-off per the Brainstorm-First Policy.

## Problem Statement

Issue #2997 (`story-6ab8cb96`, "Workspace Ceremonies Canon & Onboarding Engine
integration") proposes a canon of workspace *ceremonies* — the named, repeatable
multi-step workflows a workspace actually runs — so that Onboarding can teach them
and Agent Studio charters can bind them. That issue describes a container. It does
not describe what a ceremony *is* as a concrete, loadable artifact, and nothing in
the repo yet demonstrates one.

This story (#3011) closes that gap by shipping the **first** ceremony, end to end,
as the authoring exemplar everything else in the canon is copied from. The subject
chosen is `release-conductor`, because the release workflow is the workspace's most
procedurally dense ceremony and the one where synlynk's own instruction files are
most spread out: the Named Release Policy lives in global `CLAUDE.md`, the README
Sync checklist lives in project `CLAUDE.md`, the mechanics live across
`cmd_release()` plus six `synlynk/release_*.py` modules, and the known failure modes
live only in GitHub issues (#5390, #5411, #4651) and an RCA (LIVE-12). A conductor
has to reassemble that from five places every time.

**Two things are therefore being designed here, and they are deliberately coupled:**

1. The authoring contract for a ceremony skill (what "progressive disclosure" means
   concretely, mechanically checked, not aspirationally described).
2. One real ceremony that satisfies it.

## What a "ceremony" is (definition for the canon)

A ceremony is a workspace workflow with all four of:

- **A named trigger** — a recognizable situation, not a command the user typed.
- **A gate** — a decision about whether to run it at all. If there is no decision,
  it is a command, not a ceremony.
- **A canonical sequence** — ordered steps with real commands, in dependency order.
- **A verifiable completion state** — an observable fact, checkable after the fact,
  not a claim.

`release-conductor` has all four: the trigger is "a cluster of merged work looks
releasable"; the gate is "is this a Named Release or just merged PRs?"; the sequence
is cut-decision -> README sync -> cut -> collateral -> closeout; the completion state
is a pushed tag, a published GitHub release, and a closed milestone.

This test is what keeps the canon from silently becoming a list of CLI commands with
ceremony-flavoured names.

## Progressive disclosure — the actual mechanism

Progressive disclosure here is not "the document has sections". It is a hard split
between **always-cheap tier 1** and **loaded-on-demand tier 2**:

- **Tier 1 — `SKILL.md`.** The gate, the phase map, and a routing table saying which
  tier-2 file to load for which phase. Capped at 200 lines. A conductor that reads
  only tier 1 must still be able to (a) decide not to run the ceremony, and
  (b) know what it would have to read if it did. Nothing procedurally load-bearing
  may live only in tier 1.
- **Tier 2 — `references/*.md`.** One file per phase, each self-contained enough to
  be the only thing loaded for that phase. Capped at 400 lines each.

The cap is the mechanism. Without an enforced tier-1 ceiling, every ceremony drifts
back toward today's always-loaded `CLAUDE.md`, which is the exact cost this migration
exists to avoid (see
`docs/superpowers/specs/2026-11-18-synlynk-native-skill-design.md`, "Content scope —
Stage 0", on `using-synlynk` being kept deliberately thin).

### Authoring invariants (mechanically enforced)

Enforced by `tests/test_ceremony_skills.py`, which runs over *every* ceremony in the
tree, not just this one — so the exemplar's contract is inherited by construction
rather than by reviewer diligence:

| # | Invariant | Why |
|---|---|---|
| 1 | `SKILL.md` has YAML frontmatter with `name` + `description`; frontmatter <= 1024 chars | Harness loader contract (superpowers / agentskills.io spec) |
| 2 | `name` is kebab-case and equals the directory name | Flat searchable namespace; `name` is the invocation handle |
| 3 | `description` starts with `Use when` | Descriptions must state *triggering conditions*, never summarize the process — a process summary lets a harness decide it already knows enough and skip loading the skill |
| 4 | `SKILL.md` <= 200 lines | The tier-1 ceiling; the whole point |
| 5 | Each `references/*.md` <= 400 lines | Keeps a tier-2 load bounded |
| 6 | Every `references/` file is linked from `SKILL.md` | No orphans — an unreferenced file is never loaded, so it rots unseen |
| 7 | Every relative link in the tree resolves | No dangling routes; a broken tier-2 route silently degrades the ceremony to tier 1 |
| 8 | Every shell-quoted `synlynk ...` mention is a shipped command | Stops the ceremony from documenting commands that do not exist — reuses the check the README release gate already applies |

Invariant 8 reuses `synlynk.release_readme._extract_command_candidates` /
`_command_is_shipped` rather than reimplementing command extraction, so a ceremony
and the README are held to one definition of "shipped command".

## Placement

```
skills/synlynk/release-conductor/
  SKILL.md
  references/
    cut-decision.md
    readme-sync.md
    cut-and-publish.md
    collateral-and-closeout.md
    failure-modes.md
```

`skills/synlynk/` is the canonical tree already approved in the synlynk-Native Skill
design (2026-11-18), whose Stage 0 has not yet been implemented — the directory does
not exist on `main` today. This story therefore *creates* the tree's first occupant.

Deliberate consequence: until Stage 0 lands, there are no plugin manifests and no
`SessionStart` hook, so this skill is not auto-discovered by any harness. It is
reachable by a human and by synlynk's own tooling, and it exists primarily as the
worked example Stage 0's 17 skills are authored against. That is the intended
sequencing — authoring 17 skills before one of them has been proven end to end is the
build-before-value path.

`release-conductor` is additive to Stage 0's 17-skill list, not a replacement for any
of them. No forked superpowers ceremony covers releases.

## Alternatives considered

- **Spec only, defer the skill.** Rejected: the story's deliverable is a *reference*
  artifact. A spec describing an exemplar that does not exist cannot be copied, and
  the invariants above are only credible once something passes them.
- **Write the ceremony into `CLAUDE.md` instead.** Rejected: that is the duplication
  issue #5367 exists to close, and release content is the worst case for it — long,
  needed on a small minority of sessions, and currently split across the global and
  project instruction files.
- **Encode the ceremony as a new subcommand.** Rejected: the mechanics are *already*
  commands. What is missing is the judgment layer — the gate, the ordering, and the
  failure-mode knowledge. That is skill content, not another command. Zero new
  runtime, consistent with the Stage 0 decision.
- **One flat document, no tier split.** Rejected: ~500 lines of release procedure
  loaded on every session is precisely the always-loaded cost being migrated away
  from.

## Non-goals

- Implementing the Ceremonies Canon registry or Onboarding integration (#2997). This
  spec supplies the artifact that canon will point at; it does not build the canon.
- Implementing synlynk-Native Skill Stage 0 (plugin manifests, `SessionStart` hook,
  the 17 forked/new skills, `CLAUDE.md` collapse). Unblocked by, not blocked on, this.
- Changing any release code path. The ceremony documents today's behaviour, including
  its known tensions (e.g. `cmd_release()` still writes a per-PR blog stub while the
  harness instructions retired the per-PR blog convention — recorded in the skill as
  a live tension, not silently fixed here).
- Harness-adherence verification (#5353).

## Verification

`pytest -q tests/test_ceremony_skills.py` — the invariant suite above, run over the
whole `skills/` tree.

## Follow-ups to file

- Canon registration for `release-conductor` once #2997 lands (the canon should
  discover ceremonies from `skills/synlynk/*/SKILL.md`, not a hand-maintained list).
- Reconcile the per-PR blog stub written by `cmd_release()` against the retired
  per-PR blog convention — one of the two is wrong.
