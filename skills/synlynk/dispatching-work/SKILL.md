---
name: dispatching-work
description: Runs one unit of work end to end - linked goal or story, context pack, harness and model, `synlynk dispatch` as the accountable role, then `jobs` and `logs` until the effect is verified. Use when dispatching a single job, when a job is stalled, or when a run needs capacity off this machine. Not for fan-out (`dispatching-parallel-agents`), harness choice (`using-capability-and-cost`), or creating the story (`managing-work-items`).
---

# Dispatching Work

## Overview

One job, in order. Each step below is a precondition for the next. A dispatch that skips
a step is not faster - it is unverifiable.

## 1. A linked goal or story

Every dispatched job must be linked to a GOVERNS goal or story. The dispatch preflight
and `synlynk pr check` enforce this.

```
synlynk story list
synlynk goal list
synlynk governs audit          # explicit goal / roadmap-phase coverage
```

`require_linked_goal_mode` in `.synlynk/policy.json` controls the gate. In `enforce` it
fails closed: there is no dispatch without a link. In `observe` it records the verdict
and lets the job through - treat that as a transitional state, not permission. If there
is no story yet, create and link one first (`managing-work-items`). Do not dispatch and
backfill the link afterwards.

## 2. A context pack

Build the pack before the dispatch, not inside it. See `using-context` for `synlynk pack`,
`synlynk context pack`, `synlynk impact`, and the ceilings. Pass the dispatch the smallest
context mode that still makes the task self-contained:

```
--context-mode none|task|full
```

Match the mode to how self-contained the task text is, not to whatever the previous
dispatch used.

## 3. A harness and a model

`using-capability-and-cost` decides this. Read the ratings there; do not re-derive a
ranking here. Below 5 samples for a harness x task-type pair, the pair is unmeasured -
stay inside the eligible set and let routing pick.

```
synlynk dispatch auto --as-agent <role> --task "..."      # let routing choose
synlynk dispatch <harness> --force-harness --as-agent <role> --task "..."
```

`--model-tier fast|pro|reasoning` and `--model <id>` are the cost levers.
`--force-harness` bypasses capability routing - use it only when you can say why.

## 4. Dispatch as the accountable role

```
synlynk dispatch <harness|auto> \
  --as-agent <role> \
  --story <story-id> \
  --task "<self-contained task text>" \
  --task-type <type> \
  --context-mode task
```

Notes that bite:

- `--as-agent` names the accountable role. Attribution is not optional.
- `--requires-gh-write` for a job that must comment, review, or merge. It requires a role
  GitHub App token (`synlynk identity init --role <role>`) and fails closed without one.
  A personal token is off limits to every harness.
- `--dry-run` prints the plan, the estimate, and the preflight verdict without running.
- `--base <branch>` stacks onto an existing branch.
- Task text in a worktree session is filtered: split chained shell commands and avoid
  git jargon the verifier rejects.
- Ask for `pytest -q`, never `-v`. A verbose suite transcript is resent and multiplies
  cost.

## 5. Watch it, then verify it

```
synlynk jobs                    # running jobs
synlynk jobs --all              # include completed and failed
synlynk jobs --json             # canonical job-truth projection and evidence
synlynk jobs --summary <job-id>
synlynk logs --job <job-id> --tail 100
```

**None of these are success:** exit 0, an empty diff, `effect_state=unknown`, a green
status row, or a claimed GitHub write nobody looked at. Check the effect directly -
`git diff origin/main`, `gh pr view --json reviews`, the file that was supposed to change.
`verification-before-completion` is the gate.

```
synlynk jobs reconcile <job-id>     # append evidence, reconcile through the oracle
```

## Stalls

```
synlynk jobs --stalled
synlynk jobs handoff <job-id> --to-harness <harness>
```

`jobs handoff` is the stall path: move the job to another harness rather than re-dispatching
a duplicate. `synlynk jobs reap` clears dead-PID rows stuck in `status=running` (dry-run by
default). A job that stalls twice on the same harness is a routing signal for
`using-capability-and-cost`, not a retry loop.

## Capacity

The current machine is the default. Everything above runs here unless there is a reason
it should not.

Lease a dedicated host only when the run should not stay on the laptop - a long epic
drain, a run that must survive the lid closing, or a batch that would starve local
capacity:

```
synlynk swarm lease --epic <goal-or-epic-id> --driver <hetzner|fly|local> --size auto
synlynk swarm lease list
synlynk swarm lease destroy <runner_id>
synlynk swarm status
```

Leases carry the existing idle timeout, dead-agent watchdog, and max duration - they are
not indefinite. `--drain-on-empty` self-destructs the node when the queue empties.
`--nodes N` stripes a queue drain. Describe only what `synlynk swarm status` actually
shows; do not narrate a machine that is not in that output.

## Red Flags

- Dispatching with no linked goal or story because the gate is in `observe`.
- Reporting success from an exit code, a status row, or the job's own summary.
- `effect_state=unknown` treated as done.
- Re-dispatching a stalled job instead of `jobs handoff`.
- Leasing a swarm host for work that fits on this machine.
- `--force-harness` with no stated reason, or a harness choice argued from memory of a
  past incident rather than from the ratings.
- `pytest -v` or a chained shell command in the task text.
