---
name: using-agent-studio
description: Use when dispatching work to a harness, deciding which role/harness should do a task, or checking whether a task is linked to a GOVERNS goal/story before dispatch.
---

# Using Agent Studio

## Overview

Agent Studio is synlynk's role/charter system: a Role (or Agent) is a persistent persona
identity with a charter (pm, architect, tpm, dev, designer, qa, marketing, support) that
defines *who* is accountable for work. A Harness is the swappable execution backend
(Claude, Agy, Grok, Codex, local) that runs a dispatched task -- *how* work gets executed.
See `docs/glossary-agent-vs-harness.md` for full definitions.

## When to Use

Before any `synlynk dispatch`, before accepting a task outside your own role column, and
before merging any PR -- to confirm GOVERNS linkage.

## Capability-Based Task Allocation

The current interim default routing table (see `dispatching-parallel-agents` for the
full table and GitHub-write routing order). This table is generated from
`.synlynk/config.json` and is under empirical reassessment -- a harness/task-type
comparison needs >=5 completed+merged jobs (median `pr_review_cycles` + `total_cost_usd`
from `capability_ratings`/`cost_entries`) before it's allowed to override the interim
default. Do not retire or hand-edit the table based on a single job's outcome.

## 100% GOVERNS Adherence (dispatch-preflight gate)

No dispatched job may proceed without a linked GOVERNS goal/story. `synlynk pr check` and
dispatch preflight enforce this gate; `require_linked_goal_mode` in `.synlynk/policy.json`
may run this gate in `observe` mode while a clean-pass streak is established, but treat
`enforce` as the target state, not `observe`, for any new dispatch you initiate. If a task
has no GOVERNS goal/story yet, create and link one before dispatching -- do not dispatch
first and backfill the link later.

## Design -> Plan -> Build Sequence

1. Design: `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`
2. Plan: `docs/superpowers/plans/YYYY-MM-DD-<topic>.md`
3. Build: code implementation

Spec not committed = do not write plan. Plan not committed = do not dispatch tasks. Plan
committed -> generate GOVERNS-linked stories for every task immediately and autonomously;
this does not require separate user approval. The milestone/release-proposal review
(Roadmap Studio) is the approval gate on *dispatch* of a story, not its creation.

## Red Flags

- Dispatching a task with no GOVERNS goal/story linked -- stop, create/link one first.
- Starting a task outside your role column without explicit approval.
- Treating the Capability-Based Task Allocation table as a fixed grant rather than an
  interim default open to empirical override once >=5 samples exist.
