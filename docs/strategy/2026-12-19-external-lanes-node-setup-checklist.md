# External lanes: node setup checklist (j8fuel, cee8org)

**Date:** 2026-12-19
**Status:** Owner-actionable checklist. Follows the owner's ticks on gh:#6055 (all option 1) and DECIDE dec-13cbaff8.
**Related:** `docs/strategy/2026-12-19-external-lanes-separate-packages-strategy.md` (PR #6056)

## Why this exists

Both lanes run on the owner's machine, so a separate GitHub login is not a separate node. The panel's condition 4 requires separate macOS user accounts. Each account gets its own `HOME`, `~/.synlynk`, `state.db`, Herdr host and tokens. That is what exposes shared-path bugs (for example the CWD-relative pidfile in gh:#1228).

## Owner steps (I cannot do these: they need your admin password and interactive logins)

For each of `j8fuel` and `cee8org`:

- [ ] Create a standard (non-admin) macOS user account, for example `j8fuel` and `cee8org`.
- [ ] Log in once to that account. Install the harness CLIs it will use (at minimum Codex; add Claude or Agy only if that handle has its own subscription and quota).
- [ ] In that account, clone the repo into `~/dev/synlynk` and run `synlynk init` (do not copy your `~/.synlynk`).
- [ ] Authenticate `gh` as that handle (`gh auth login`). This token stays in that account only.
- [ ] Confirm the handle is a repo collaborator (both already are: `j8fuel`, `cee8org`).
- [ ] Tell me when each account is ready. I then run the first dispatch from your account, never from theirs.

## Lane envelopes (from the strategy doc, Q6 tick)

| Lane | Handle | Goal | Issue | Weekly spend ceiling | Own quota |
| --- | --- | --- | --- | --- | --- |
| Native Skill | j8fuel | goal-483f99a3 | gh:#5371 | $60, hard stop with owner notice | that account's harness subscriptions |
| Domain Pack Creator/Updater | cee8org | goal-19738500 | gh:#5974 | $60, hard stop with owner notice | that account's harness subscriptions |

The ceiling is measured from `cost_entries` per account's own `state.db`. Cost rows written in a separate account are not visible to the central workspace unless the account syncs them; until #5883 (`synlynk identity join`) lands, the lane reports its weekly total in its tracking issue and I check it each tick.

## Rules that do not relax

- Cross-harness review before merge, and the reviewer is never the author's harness+model.
- Central review: PRs from these lanes are reviewed by the central workspace's `qa` role, not by the lane itself.
- Role tokens only; no host credentials; no `--admin`.
- A lane reaching its ceiling stops and notifies the owner; it does not continue on credit.

## Staging first

Per panel condition 3, both lanes begin with local packaging and staging-mode artifacts. Production publishing on synlynk.com waits for verified install, rejection of tampered or incompatible artifacts, and rollback.

## Prerequisites still open

- gh:#5883 `synlynk identity join` (not built).
- PM Sweep stage-two override: owner ticked it (Q5), so these lanes start now as pull-based builders without sweep hosts.
- gh:#6006 v4 graph decision gates schema-dependent pack work (cee8org lane).
