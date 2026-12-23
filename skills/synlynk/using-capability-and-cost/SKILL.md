---
name: using-capability-and-cost
description: Reads the measured ledger - `synlynk capability report` and `score list` for routing, `cost log`, `status`, and `quota` for spend - naming a harness only at 5+ samples. Use when choosing a harness or model, logging native work, or checking headroom before a run. Not for running the job (`dispatching-work`), approving a proposal (`using-proposal-studio`), or quoting a customer.
---

# Using Capability and Cost

## Overview

Routing and spend are measured, not remembered. Every claim in this skill comes from
`capability_ratings` or `cost_entries`. Prefer `--json` wherever the command supports it.

## Reading capability

```
synlynk capability report            # task_allocation routing proposal from the ledger
synlynk capability report --json
synlynk score list                   # capability scores
synlynk score list --engg <id>       # one story's scores
```

`capability report` derives a routing proposal from `capability_ratings` and
`cost_entries`. `pr_review_cycles` is a review-round count; `quality_verified` filtering
applies only to quality-score metrics, not to that count. `--apply` writes the proposal
into `.synlynk/policy.json` - `task_allocation` is generated output, not a hand-edited
table.

## The floor of 5

**Name a harness, model, task type, sample count, and quality only when that pair has at
least 5 samples.** Below the floor, say *unmeasured* and stay inside the eligible set the
allocation table already permits. Unmeasured is not the same as poor fit, and a single
bad job is not evidence.

State it like this: `codex x gh-write, n=410, avg quality 9.04` - or, below the floor,
`review harness: unmeasured (n=1)` with no harness named. Never a bare "X is better at Y".

A cost-cap breach on a correct job is efficiency data, not a failure. A failure is a hard
inability to do the work.

## Logging cost

Dispatched work is captured automatically. Native and interactive work is not.

```
synlynk cost log --harness <harness> --tokens-in <n> --tokens-out <n> \
  --pr <N> --role <role> --model <id> --note "<provenance>"
synlynk cost log --harness <harness> --tokens-in <n> --tokens-out <n> \
  --job-id <job-id> --note "backfill, reviewer-logged"
```

`--pr` is the native/interactive provenance path; `--job-id` is the dispatched path.
`--tokens-in` and `--tokens-out` are required: take them from the job's dispatch estimate
or completion summary, not from a guess. When `synlynk pr check` reports no implementing
job provenance, backfill the row and re-run the check before reaching for an override.

Other reads: `synlynk cost session` for a captured session's API-equivalent cost,
`synlynk cost audit reconcile` to reconcile evidence by job decision revision, and
`synlynk cost billing` for subscription amortization.

## Ceilings and headroom

```
synlynk status             # ecosystem status and burn rate
synlynk status --json
synlynk quota              # per-harness subscription headroom
synlynk quota --harness <harness> --json
synlynk quota advisory     # 24H fleet utilization, surge/off-peak advisory
synlynk quota federated    # latest quota percent per harness, 7-day dollar burn
```

`status` is the ceiling. `quota` is headroom. **Stop when the breaker trips** - a tripped
circuit breaker is a decision the runtime already made; do not dispatch around it.
Exhausting a harness's quota excludes it temporarily and it is reinstated automatically.
It does not remove the harness from routing.

Actual versus estimate always comes from `cost_entries`, never from the dispatch estimate
alone - the estimate has been wrong by a large multiple.

## Models and gateways are reads

```
synlynk models list
synlynk models show <id>
synlynk models discover      # probe installed harnesses and local runtimes
synlynk gateway probe        # gateway connectivity
```

These answer "what model exists and can it be reached". They are not a second router.
Routing stays `capability report` plus the allocation table. `synlynk gateway dispatch`
sends a prompt through OpenRouter; it is an execution path, not a capability verdict.

## A quote is not a cost row

`synlynk ibpd quote` evaluates a customer engagement against a delivery tier. It is a
commercial figure. It never enters `cost_entries` and it is never cited as spend. Tier 1
customers drive their own queue; Tier 3 customers only approve - see
`using-proposal-studio`.

## Red Flags

- Naming a best harness for a task type below 5 samples.
- Inventing a dollar figure or a quality score instead of reading `--json` output.
- Quoting the dispatch estimate as actual cost.
- Hand-editing `task_allocation` in `.synlynk/policy.json`.
- Dispatching after the breaker tripped, or treating a quota exhaustion as a permanent
  harness removal.
- Treating an expensive but correct job as a failure.
- Reporting an `ibpd quote` as spend.
