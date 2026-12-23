---
name: setting-up-synlynk
description: Brings a repo under Synlynk management and proves the install - `synlynk new` or `init`, then `scan`, `doctor`, `onboard repair`, `quickstart`. Use when a repo has no Synlynk state, when `doctor` reports broken artifacts, or when a checkout needs one verified dispatch. Not for context packs (`using-context`), dispatching work (`dispatching-work`), or spend and routing (`using-capability-and-cost`).
---

# Setting Up Synlynk

## Overview

Setup ends the moment the install is proven. This skill covers bootstrap, scan, health,
repair, and the one verified dispatch that closes onboarding. It hands off from there:
packs go to `using-context`, real jobs go to `dispatching-work`, spend and routing go to
`using-capability-and-cost`.

## Greenfield: a project that does not exist yet

```
synlynk new "<intent>" --name <dir>          # genesis scaffold from an intent
synlynk new "<intent>" --fast-forward --yes  # straight to a working scaffold
```

`new` creates the project. Do not run `init` afterwards on the same directory - `new`
already writes Synlynk state.

## Brownfield: an existing repo

Run `synlynk init` **only when the repo has no Synlynk state**. If `.synlynk/` and
`project-docs/` already exist, `init` is the wrong command; go to `scan` and `doctor`.

```
synlynk init      # bootstrap project-docs/, .synlynk/config.json, harness files
synlynk scan      # index the workspace; --deep for a full source-tree walk
synlynk doctor    # health check
```

`init` refuses to run inside the Synlynk tool checkout itself. Run it from the repository
you want Synlynk to manage.

`init` is also the only installer for the skill pack. It copies each
`skills/synlynk/<skill>/` directory into `.claude/skills/` and `.agents/skills/` as
generated copies. Never hand-edit an installed copy - edit the source tree and re-run
`init`.

## Scan

```
synlynk scan --status            # is the source skeleton cached and current?
synlynk scan --deep              # full walk: populates state.db + source-map.md
synlynk scan --refresh           # re-run over an existing workspace
synlynk scan --add <path>        # add a repo to this workspace
synlynk scan --no-tui            # text summary instead of the interactive TUI
```

Scan is also the first context command. When the question is "what does the graph know"
rather than "is this repo set up", that is `using-context`.

## Health and repair

```
synlynk doctor                        # baseline health
synlynk doctor --readiness            # consolidated fleet readiness matrix
synlynk doctor --provision            # install missing recommended tools
synlynk doctor --fix <target> --yes   # targeted remediation (agy, roadmap, cli)
synlynk onboard repair                # repair onboarding artifacts (dry-run default)
synlynk probe --deps                  # harness auth and required dependencies
synlynk probe                         # re-probe harnesses, rewrite the contract card
```

`onboard repair` is for broken onboarding artifacts specifically. Reach for it when
`doctor` names them, not as a first move.

`probe` is not a second doctor. It writes the generated harness contract card inside the
`<!-- synlynk:harness -->` fence: headless execution mode, valid and invalid dispatch
flags, the role line, the capability table, and the scan card. Run it after a harness
version change or when the fence contract looks stale. Do not hand-edit the fence.

## Proving it: quickstart

```
synlynk quickstart
```

`quickstart` is the path that ends in one verified dispatch. Setup is not finished when
`init` exits 0 - it is finished when a dispatch has run and its effect has been checked.
An exit code is not the proof; see `verification-before-completion`.

## Session entry

```
synlynk start          # session open
synlynk status         # ecosystem status, burn rate, ceilings
synlynk edition show   # which capabilities this edition has on
```

Read `edition show` before offering a GOVERNS gesture or a studio - a capability that is
off in this edition is not a workflow you can promise.

## Handoff

| Next question | Skill |
|---|---|
| What context does this task need? | `using-context` |
| Run one unit of work | `dispatching-work` |
| Which harness, and what will it cost? | `using-capability-and-cost` |
| Who is accountable for the work? | `using-agent-studio` |

## Red Flags

- Running `synlynk init` on a repo that already has Synlynk state - it is not a repair
  command. Use `doctor`, `doctor --fix`, or `onboard repair`.
- Running `init` inside the Synlynk tool checkout. It refuses, and it is the wrong repo.
- Calling setup done on a clean `init` with no dispatch ever run. `quickstart` is the
  proof.
- Hand-editing an installed `.claude/skills/` or `.agents/skills/` copy, or the
  `<!-- synlynk:harness -->` fence body. Both are generated.
- Treating `probe` as a health check, or `doctor` as the fence writer. They are different
  jobs.
