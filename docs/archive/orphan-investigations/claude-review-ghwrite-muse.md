# Claude review gh-write failures (job-6a592d8b, job-8963aca8) — investigation

Investigator: Muse (muse-spark), job-626d9276, 2026-12-16. READ-ONLY: no product code changed.

## TL;DR

Not a Claude-specific posting failure. Both jobs did the review work, then posted
nothing to GitHub because CI was red/pending and the task says "never approve on
red" — while the effect contract unconditionally demands `review_posted`. The
agents chose the compliant-looking option (withhold everything, report in text)
over the compliant-and-verifiable option (post a COMMENT review noting the
blocker). No Claude-only block exists in the token, shim, or permission path,
Claude review+gh-write jobs verify routinely, and the sibling Codex job on the
same PR in the same window also posted nothing.

## What was observed (verified)

- `daemon_jobs` (canonical state.db, read-only sqlite):
  - `job-6a592d8b` | claude/qa | `unpushed_branch`, exit 1 | requires_gh_write=1,
    target `pr:5915`, gh_write_verified=false.
  - `job-8963aca8` | claude/qa | `succeeded_gh_write_failed`, exit 0 | requires_gh_write=1,
    target `pr:5912`, gh_write_verified=false.
  - `job_effect_contract`: both `kind=github_review`, `expect=effect_verified`,
    `expected_actor=synlynk-synlynk-qa[bot]`.
  - `job_evidence` (`remote_effect=false`, daemon_reconciliation): GitHub was polled
    3x read-after-write; `reviews[]` empty every time → `not_verified`.
    (8963aca8 evidence payload shows all three attempts `{reviews: [], matched: false}`.)
- Surviving agent transcript (`job-6a592d8b` worktree log, single result JSON):
  agent completed the full check (139/139 manifest/README agreement, 2 patch
  spot-checks, secret scan clean) but found `test (3.10): FAILURE`, so per
  "never approve on red or pending" it withheld approval and returned the report
  as text. Its `permission_denials: []` is empty — Claude's tool permissions did
  NOT block it. It simply never invoked `gh pr review`, not even `--comment`.
- Live GitHub state today (`gh pr view`, read-only): both PRs now carry an
  `APPROVED` review by `synlynk-synlynk-qa` (submitted 2026-12-16T04:13:35Z /
  :37Z) and are MERGED after green CI. No dispatched job in `daemon_jobs` ran
  between the failures (09:16 local) and those reviews (09:43 local), so recovery
  was manual/home-session, not a harness retry.
- Counter-evidence against "Claude can't post": recent claude/qa review+gh-write
  jobs with `gh_write_verified=true`: #5909 (job-290beb7d), #5867 (job-43790477,
  job-bd36ea4a), #5864 (job-f960241f, job-5b70168d), #5861, #5860, #5770 (x3).
  Codex/Grok successes on other PRs (#5843, #5772) are the same general pattern.
- Same-window Codex control: `job-486263e5` (codex/qa, same PR 5912 task, started
  09:14:23) ended `killed_zombie`, `gh_write_verified=false` — Codex posted no
  review on 5912 either.

## Root cause

A task/contract mismatch, not a harness defect. These two tasks (unlike the
historically successful "Do NOT merge" reviews) gate approval on green CI
("Wait for CI on the latest head, never approve on red or pending") while the
`github_review` effect contract requires `review_posted` unconditionally. At
verification time CI was red (5915: `test (3.10)` FAILURE, proven by the agent's
own output; 5912: inferred red/pending — agent log pruned with its worktree,
sibling Codex job zombied in the same window). The agent resolved the conflict
by posting nothing, which fails verification by construction. Proximate miss:
nothing told the agent that a COMMENT review documenting the blocker satisfies
both "never approve on red" and the write contract.

## Is it Claude-specific?

No (high confidence for 5912 given the Codex same-window failure; medium-high
overall). Eliminated Claude-only mechanisms with file:line evidence:

- Token injection is harness-neutral: `synlynk/dispatch.py:1881-1897`
  (`_build_subprocess_env`) injects the role App `GH_TOKEN` identically for all
  harnesses; fail-closed `RuntimeError` when absent (neither job hit it — both
  dispatched).
- `gh` shim refusals don't single out Claude: shadow-harness refusal covers
  `muse` only (`.synlynk/policy.json:41-43` `shadow_only_harnesses: ["muse"]`;
  `synlynk/gh_shim.py:184,244-262`); instruction-receipt refusal gates only
  approve/merge, never COMMENT (`synlynk/gh_shim.py:168-182,335-362`).
- Claude permission path for review+gh-write resolves to full shell:
  `dispatch.py:5826-5840` forces `role_list=["review"]`, appends `run:shell` for
  gh-write, `read_only=True` strips only `write:*`; `_ROLE_PERMISSION_DEFAULTS`
  (`synlynk/_constants.py:37-50`, review=`[read:*]`) →
  `_permissions_to_flags` Claude branch (`dispatch.py:1604-1611`) yields
  `--allowedTools Bash,Glob,Grep,LS,Read`. Codex additionally gets `run:install`
  network + `-s workspace-write` (5832-5833, 1612-1629) — irrelevant to `gh`.
- Capability baselines mark `can_gh_write: True` for claude
  (`synlynk/_constants.py:71-75`); routing priority lists claude third
  (`_constants.py:66`), eligible, not demoted.

## Minimal fix proposal

In `synlynk/dispatch.py`, extend the `requires_gh_write` instruction block for
PR review tasks (`_PR_REVIEW_RETRY_GUARD`, `dispatch.py:3127-3132`, appended at
3491-3492) with one rule: "If CI is red/pending, you must still post a COMMENT
review (`gh pr review --comment`) documenting the blocker — never approve, never
end the job with zero reviews posted; `review_posted` is verified, so a text-only
report fails the job." Optionally, make `job_truth` downgrade (not fail) a
withheld binding review when CI is provably red — heavier, needs CI state in the
verifier; the prompt fix alone closes the observed gap since the verifier
already counts any entry in `reviews[]`.

## Workaround usable today

Redispatch the review after CI is green (proven: both PRs merged once CI went
green and a qa-identity APPROVED review landed), or post the blocker as a
COMMENT review manually: `synlynk gh --role qa -- pr review <N> --comment`
(any `--comment`/`--approve` choice as appropriate) — COMMENT satisfies the
contract without violating "never approve on red".

## Confidence

- Contract-vs-task mismatch as root cause: high (agent output + 3x empty
  `reviews[]` + red CI on 5915 all directly observed).
- Not Claude-specific: high for 5912 (Codex same-window failure), medium-high
  overall (routine Claude successes + no Claude-only block in code).
- 5912 CI-red-at-the-time: inferred, not directly observed (log pruned); the
  only gap in the chain.
- gh:#5876 correlation: not verifiable from this checkout (no network to
  GitHub issues beyond `gh pr view`); the mechanism above fully explains both
  jobs without it.
