---
name: managing-work-items
description: Use before editing roadmap/todo/decisions content, before linking a decision or roadmap arc to a goal, or when a PR modifies project-docs/decisions/*.md — covers state.db authority, the Roadmap Drift Gate, and autonomous story generation.
---

# Managing Work Items

## Overview

`project-docs/roadmap.md`, `todo.md`, and `costs.md` are **not git-tracked**. `state.db`
is sole authority; GitHub Milestones/Issues are the shareable projection (synced via
`synlynk gh sync-roadmap`). Render a local copy on demand with `synlynk roadmap` /
`synlynk cost log` — do not hand-edit or commit the output. Decisions and devlogs remain
git-tracked.

## Never Hand-Edit todo.md

Use `synlynk story done <id>` and `synlynk checkpoint` to update task status in
`state.db` — do NOT hand-edit `todo.md`.

## Roadmap Drift Gate

A PR that modifies `project-docs/decisions/*.md` is checked for drift between
`decisions`, `goals`, and `roadmap_arcs` — e.g. a decision linking a goal that was never
placed on the roadmap, or a roadmap arc claiming a goal with no backing approved
decision. `synlynk pr check` runs this automatically and blocks when
`require_linked_goal_mode` is `enforce`. Inspect drift ad hoc with `synlynk roadmap
check`. There is no auto-repair command — a human must determine which goal a decision
or arc *should* reference (place it on the roadmap via `synlynk roadmap add`/`update`,
or correct the arc's `goal_id`).

## Autonomous GOVERNS-Linked Story Generation

Plan committed → generate GOVERNS-linked stories for every task immediately and
autonomously, without separate user approval. The Roadmap Studio milestone/
release-proposal review is the approval gate, acting granularly (approve/hold/revise/
drop/reorder/pin) on stories that must already exist for that review to mean anything.
Approval gates *dispatch* of a story, not its creation.

## Multi-Task & Multi-Goal Series Tracking

Every multi-task series or epic must have a dedicated parent tracking GitHub issue,
leading with **Intent**, **Context**, and **Associated Tickets & PRs**. Post a
conversational status rollup as a comment on the parent issue after every task
completion or PR merge.

## Red Flags

- Hand-editing `todo.md` or `roadmap.md` instead of using `synlynk story done`/
  `synlynk checkpoint`/`synlynk roadmap add`.
- A decision referencing a goal not on the roadmap, or a roadmap arc with no backing
  decision — run `synlynk roadmap check` before committing either.
- Treating "plan committed" as requiring a separate user approval before story
  generation — it does not; approval gates dispatch, not creation.
