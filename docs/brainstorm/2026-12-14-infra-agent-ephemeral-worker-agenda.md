# Agenda: Launch ephemeral worker nodes via the Infra Agent

- **Date:** 2026-12-14
- **Status:** Discussion agenda
- **Owner:** `infra-devops` workspace role

## Intent

Make hosted worker launch a one-step operation and let Synlynk add capacity
when approved work is ready, including when the operator's laptop is offline.
Give Infra one provisioning skill with named profiles for workers and relay
bootstrap, each with its own lifecycle.

## Goal links

| Relationship | Existing Synlynk goal | Tracking |
| --- | --- | --- |
| Primary | `arc-goal-01C3FA0F` — Theme 6: Hetzner Cloud Swarm Runner Driver and Vertical Milestone Host Orchestration | [#5360](https://github.com/nikhilsoman/synlynk/issues/5360), [runner design](../superpowers/specs/2026-11-18-swarm-execution-infrastructure-and-hetzner-runner-design.md) |
| Related | `goal-f4ce526a` — Personal hosted relay | [#2201](https://github.com/nikhilsoman/synlynk/issues/2201), [#2918 hardening](https://github.com/nikhilsoman/synlynk/issues/2918), [relay guide](../personal-hosted-relay.md) |

## Discussion

- **One launch path.** Extend the existing [Hetzner workflow](../../.github/workflows/swarm-lease.yml)
  on GitHub-hosted Actions. An operator uses **Run workflow** or Infra calls
  the [workflow dispatch API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)
  with its GitHub App identity. Accept a workspace or epic ID and a named
  profile from trusted configuration. Start with Hetzner workers and evaluate
  a Fly.io profile against the same lease contract.
- **Infra charter.** Infra owns provisioning, health, and teardown within
  workspace policy. Agree on allowed profiles, regions, concurrency, spend,
  and lease duration. Keep provider credentials in the provisioning workflow
  and scope them to a dedicated Hetzner project or Fly app. Use a separate
  relay profile to ensure hub health and reachability. Launch and cleanup
  must work while the hub is unavailable.
- **GitHub triggers.** Add scheduled reconciliation in dry-run mode first,
  using the same workflow for actual launches. An authorized issue label can
  give operators an issue-level launch shortcut, following the
  [EC2 precedent](../../.github/workflows/remote-node.yml). If polling latency
  matters, evaluate a GitHub App webhook or Synlynk queue event that re-reads
  demand and calls the same entry point. Confirm board ownership before using
  GitHub's [organization Projects v2 item webhook](https://docs.github.com/en/webhooks/webhook-events-and-payloads#projects_v2_item).
- **Queue authority and trial policy.** Decide whether the Synlynk ready queue
  is reachable offline or whether the first version must derive eligible work
  from GitHub. Count approved, dependency-ready, profile-compatible jobs after
  accounting for running and starting capacity. For dry runs, try three waiting
  jobs or an oldest wait of 15 minutes, with at most one active lease per
  workspace. Record decisions and review the thresholds before enabling spend.
- **Lifecycle.** Record leases durably by workspace and request so retries and
  duplicate events cannot create extra instances. Track readiness, job claim,
  result, and deletion. Reconcile expired resources from an independent
  cleanup job, including after cancellation or controller failure.

## First acceptance test

From a manual GitHub dispatch, a Hetzner worker claims one approved job,
returns its result, and the provider confirms instance deletion. Repeat with
a cancelled workflow to verify independent cleanup. Then exercise scheduled
queue decisions in dry-run mode before authorizing automatic provisioning.

The [lease handler](../../synlynk/swarm.py) currently returns after
provisioning even when the workflow passes `--watch`. The
[Hetzner driver](../../synlynk/runners/hetzner.py) builds its own bootstrap
command. Verify the worker entry point and relay dispatch as part of the
manual test. Live provisioning has yet to be verified for this agenda.
