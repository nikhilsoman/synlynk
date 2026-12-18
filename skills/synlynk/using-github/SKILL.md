---
name: using-github
description: Use before any gh CLI call, before requesting or performing a pull-request review, or before merging a pull request in a synlynk-managed repository.
---

# Using GitHub with synlynk

## Overview

GitHub operations use role-scoped agent identities. Never expose or substitute the
operator's personal credentials. Pull requests may merge only after an independent
review and a successful merge-authority check.

## Authenticate as a role

Prefer the role wrapper for authenticated operations:

```bash
synlynk gh --role <role> -- <gh arguments>
```

When a session needs several raw `gh` calls, initialize its environment explicitly:

```bash
eval "$(python3 bin/synlynk.py gh --role <role> --shim-env)"
export SYNLYNK_GH_ROLE=<role>
```

Raw `gh` is acceptable only when a role token was already injected and
`SYNLYNK_GH_ROLE` identifies that role.

## Personal GitHub Token Is Strictly Off-Limits

Use only agent-identity credentials for dispatched work and GOVERNS-stage writes.
Do not read, copy, print, or inject the operator's personal token.

`SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=1` is a manual, per-invocation operator escape
hatch. A dispatched job must not set it or rely on it. Its use must produce the
repository's audited fallback event.

## Dispatching GitHub writes

Pass `--requires-gh-write` to `synlynk dispatch` whenever the job will mutate GitHub.
This routes to an eligible write-capable harness, implies the `run:shell` grant, and
fails closed when no role can be resolved. Every dispatched job must retain its role
attribution and GOVERNS linkage.

## Pull-request review contract

1. Assign a reviewer who is not the pull-request author.
2. Require **Cross-Harness and Model Review**: the reviewer differs from the
   implementer in both harness and model. A different role on the same harness is
   insufficient.
3. Run `synlynk pr check` from the pull request's checked-out worktree so repository
   and PR context are detected rather than guessed.
4. When the reviewer login differs from the author login, submit a real approval with
   `gh pr review --approve`.
5. Only for a same-login collision, submit a formal comment review containing an
   explicit approval checklist; GitHub rejects self-approval.
6. The reviewer performs the merge from the same dispatched review job after all
   gates pass. The author or interactive home session does not substitute for the
   reviewer.

If the pull request is `BEHIND` or `DIRTY`, permit at most two
`gh pr update-branch` followed by CI-wait cycles. If it remains blocked after the
second cycle, stop and escalate.

## Merge authority

Immediately before merging, the reviewer must run:

```bash
synlynk policy check-merge --role <role>
```

A non-zero result means do not run `gh pr merge`. Report the failed policy gate
instead. Approval, green CI, or urgency does not override merge authority.

## Quick reference

| Operation | Required control |
|---|---|
| Read or write GitHub | Role wrapper or injected role environment |
| Dispatch a GitHub write | `--requires-gh-write` with resolvable role |
| Review | Non-author, different harness and model |
| Validate | `synlynk pr check` in the PR worktree |
| Merge | Passing `synlynk policy check-merge --role <role>` |

## Red flags

- A personal or unidentified host token is in use.
- The reviewer matches the author, harness, or model.
- Review is running outside the pull request's worktree.
- A third update-branch cycle is proposed.
- Merge authority returned non-zero.

Stop at any red flag and correct the identity/context problem or escalate it.
