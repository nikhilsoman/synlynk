---
name: using-context
description: Builds and checks the context a task needs - `synlynk scan` for the code graph and doc sidecar, `synlynk pack` and `context pack` for the pack, `impact` for blast radius, `domain status` for the active pack and slice size. Use when sizing what a task must see, when a pack looks stale, or when asking what a change touches. Not for setup (`setting-up-synlynk`), dispatch (`dispatching-work`), or authoring a domain pack.
---

# Using Context

## Overview

Context is a separate gesture from setup and from dispatch. You reach for it when you
need to know what a task must see, or what a change would touch - typically *before* a
dispatch exists, and often when no job is being dispatched at all.

Setup asks "is this repo wired up". Context asks "what does the graph know, and what
slice of it does this task need".

## Refresh the graph

```
synlynk scan --status      # is the cached skeleton current?
synlynk scan --refresh     # re-run over the existing workspace
synlynk scan --deep        # full source-tree walk: state.db + source-map.md
```

`scan` refreshes the code graph and the doc sidecar. A pack built on a stale scan
describes a repo that no longer exists. Check `--status` before trusting a pack.

## Build the pack

```
synlynk pack "<task description>"
synlynk pack story-1234
synlynk pack --inspect                 # token estimate broken down by section
synlynk pack --budget <n>
synlynk context pack                   # task-boundary pack
```

Ceilings already in force: **about 3,000 tokens for the code pack, 1,500 for a domain
slice.** `--budget` lowers a ceiling; raising it is a decision, not a default. If a pack
will not fit, narrow the task, not the budget.

`synlynk context checkpoint` writes a resumption-ledger checkpoint - a different gesture
from building a pack.

## Blast radius

```
synlynk impact <symbol-or-path>
synlynk impact synlynk/db.py --json
synlynk impact get_user --depth 5
```

`impact` answers what a change reaches. Use it to size a task and to decide whether a
review needs a second pair of eyes - not as a graph browser.

## The active domain

```
synlynk domain status      # the compiled workspace Domain-Graph status
synlynk domain list        # active and available packs
synlynk domain inspect <id>
```

`domain status` names the active pack and the slice size. That is the read. Authoring,
upgrading, reviewing, and activating a domain pack is a separate lifecycle and is not
this skill.

## Show a receipt

Every pack you hand to a dispatch or a reader gets a receipt: which pack, the token
estimate (`--inspect`), the scan freshness, and the ceiling it fit inside. A pack with no
receipt is an assertion. Paste the numbers.

## Red Flags

- Building a pack on a scan you never checked with `--status`.
- Raising `--budget` to make an oversized task fit, instead of narrowing the task.
- Browsing the graph as a product - `impact` and `domain status` answer a question, then
  you stop.
- Authoring or editing a domain pack from this skill.
- Handing a pack to a dispatch with no token estimate or freshness receipt.
- Folding this into setup. Setup runs once; context runs whenever a task is being sized.
