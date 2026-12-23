---
name: using-proposal-studio
description: The human approval gate - read the queue produced by `synlynk pm wake` and `maintainer wake`, then approve, hold, revise, drop, reorder, or pin in Vizor Proposal Studio. Use when a milestone or release proposal awaits a decision, or before dispatching packaged stories. Not for cutting a named release (`synlynk release`), creating stories (`managing-work-items`), or running the sweep itself.
---

# Using Proposal Studio

## Overview

Proposal Studio is where a human says yes. The sweeps package work into proposals; this
skill reads that queue and acts on it. Approval gates **dispatch** of a story, not its
creation - stories already exist by the time the queue is drawn, and the review acts on
them granularly.

This skill does not reimplement the sweep. It reads what the sweep produced and records
a decision.

## Where the queue comes from

```
synlynk tpm wake          # raw GitHub-issue intake, triage, ambiguity routing
synlynk pm wake           # approve/reprioritize TPM's drafted intake queue
synlynk maintainer wake   # sentinel triage, backlog burndown, mesh sweep
```

Each wake cycle is durable and produces the queue the studio shows. Run the wake cycle,
then read the queue - do not hand-assemble a proposal list.

Related reads: `synlynk board show <id>` for a board proposal's state, and
`synlynk status` for the ceiling the queue is spending against.

## The six gestures

| Gesture | Means |
|---|---|
| approve | This proposal may be dispatched, as packaged |
| hold | Not now; keep it in the queue, unchanged |
| revise | The package is wrong; send it back with the change named |
| drop | This is not work we are doing |
| reorder | The sequence is wrong |
| pin | This one stays at the top across sweeps |

These gestures live on **Vizor Proposal Studio**. There is no CLI verb for them: no
`proposal` command is shipped today. Open the room:

```
synlynk viz --ensure      # install or restart Vizor when it is down or stale
synlynk viz --serve       # run the server in the foreground
```

Until CLI wrappers ship, a gesture is recorded in the studio, not by hand-editing state.
Do not invent a `proposal` invocation.

## Approve is not `synlynk release`

Approve is the release gesture **for a proposal**: it releases the packaged stories for
dispatch. `synlynk release` is a different command that cuts a named version, and it is
not this skill. A mid-phase split of a release has its own gate:

```
synlynk release-split approve     # pm role only
```

## Who is driving (IBPD)

A short note on the tier, because it changes who holds the gesture:

- **Tier 1** - the customer drives. The studio shows their queue; the harness advises.
- **Tier 3** - the customer only approves. Packaging and sequencing are ours; the
  customer's gesture is approve or hold.

```
synlynk ibpd tiers      # the self-serve delivery tiers
synlynk ibpd status     # this workspace's ladder and governance status
```

A quote (`synlynk ibpd quote`) is a commercial figure, not a cost row. Cost rows live in
`using-capability-and-cost`. This skill does not implement quotes.

## Red Flags

- Reaching for a `proposal` CLI verb. None is shipped; the gestures are in Vizor.
- Treating approve as `synlynk release`, or cutting a version because a proposal was
  approved.
- Dispatching a story whose proposal is on hold, or that was never in the queue.
- Re-running a sweep because the queue looked wrong, instead of using revise.
- Reading a quote as spend.
