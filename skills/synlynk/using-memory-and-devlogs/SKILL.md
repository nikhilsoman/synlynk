---
name: using-memory-and-devlogs
description: Use at session start, at ~25K-token checkpoints, when statusline context usage exceeds 75%, or whenever presenting a numbered list of fixes/options/recommendations — covers the anti-amnesia checkpoint protocol and devlog format.
---

# Using Memory and Devlogs

## Overview

`/clear` and `/compact` lose all in-session context if devlog + memory are only written
at session end. Write checkpoints **throughout** every session, not just at the end.

## Checkpoint Cadence

- **Phase 1 (statusline ≤ 75% used):** every ~25,000 tokens of new context — write a
  devlog entry + memory update. Commit: `docs: mid-session checkpoint [N] — <topic>`.
- **Phase 2 (statusline > 75% used):** every ~5,000 tokens — same, plus add a
  `⚠️ Compaction imminent:` rescue bullet listing open threads and "about to do X" states.
- **Any numbered list of fixes/options/recommendations:** write to devlog in the *same
  response* that presents them — never wait. These are the most commonly lost pieces of
  context.

## Session Start

Read the last 3 devlog entries. Surface any `⚠️ Compaction imminent:` notes to the user
before starting new work. Read `project-docs/.synlynk_config.json` for mode
(`single`/`team`); identify the current user via `git config user.name`; in team mode,
surface recent entries from teammates' devlogs.

## Devlog and Memory Conventions

Devlog entries live in `project-docs/devlogs/<username>.md`; attribute memory decisions
with `[@username]`. `project-docs/devlogs/*.md` keeps `merge=union` in `.gitattributes`
for concurrent-append safety — never force-resolve a devlog conflict by dropping one
side.

## Periodic Maintenance

At natural pause points: sync roadmap status, devlog, and memory if anything significant
happened since the last update. Before cutting a named release, confirm all project docs
are current.

## Red Flags

- Reaching a numbered recommendations list and moving on without writing it to devlog
  first.
- Letting statusline cross 75% without switching to the tighter Phase 2 checkpoint
  cadence.
- Resolving a devlog merge conflict by picking one side instead of respecting
  `merge=union`.
