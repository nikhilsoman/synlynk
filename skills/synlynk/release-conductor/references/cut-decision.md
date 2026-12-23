# Phase 1 — Cut decision

Answer four questions, in this order. Stop at the first "no".

## 1. Does the gate open?

Cut a Named Release when **any** holds:

- 3+ thematically related PRs have merged since the last tag, or
- one PR hit a user-facing milestone (new command, new agent, breaking change), or
- an explicit milestone is due (developer preview, beta, GA).

Evidence for "3+ related PRs", not recollection:

```
git describe --tags --abbrev=0
git log $(git describe --tags --abbrev=0)..HEAD --oneline
gh pr list --state merged --limit 30 --json number,title,mergedAt
```

Read the commit prefixes. A window that is entirely `chore:`/`docs:`/`test:` is a
no — those merge silently into the next Named Release. A window with `feat:` commits
that do not share a theme is also a no; it is two future releases, not one now.

## 2. Can you write the pitch?

One sentence, user-facing, no internal jargon: *what can someone do after this
release that they could not do before?*

If the sentence needs an "and also" to cover the scope, the scope is not coherent.
Either narrow the release to the coherent part and leave the rest for the next one,
or wait. This is the cheapest place in the whole ceremony to stop.

The pitch is not optional collateral — it becomes the CHANGELOG hero line, the
README hero line (`**vX.Y.Z:** ...`), and the GitHub Release summary. Writing it
first means those three agree by construction instead of by later reconciliation.

## 3. Which number?

| Shape | Number | Trigger |
|---|---|---|
| Named Release | `vX.Y.0` | New feature cluster or milestone |
| Hotfix / patch | `vX.Y.Z` | Bug fix only, no new surface area |
| Major | `vX.0.0` | Explicit decision, never inferred |

Rules that are easy to get wrong:

- **Never bump on an ordinary PR.** Only this ceremony bumps `VERSION`.
- **Never retrofit a reserved-but-unshipped version.** If `v0.8.1`–`v0.8.4` were
  planned and the work moved, mark those slots historical in the roadmap and
  renumber the deferred work into the milestone where it now belongs. Public version
  history is what users see; internal planning slots are not.
- `VERSION` is the single canonical source. Everything else (README badge, install
  script, package metadata) is derived and must be made to agree in phase 2 — which
  is why the authority validator in phase 2 cross-checks them rather than trusting
  `VERSION` alone.

Default derivation if you pass nothing: patch bump from current `VERSION`. Pass
`--minor` for a Named Release, or `--version X.Y.Z` to be explicit. **Be explicit.**
A Named Release that silently patch-bumps because `--minor` was forgotten is a
version-number lie that is awkward to undo once tagged.

## 4. Does the scope need splitting?

Review the candidate stories and dependency groups against the workspace's
configured story-count and token limits before cutting. For a computed plan,
inspect the goal's release proposal and its packaging outcome. The proposal
builder calls `plan_goal_release()` with the configured limits, dependencies,
existing split approvals and the saved independent-phases policy. Review its
parts or escalation before choosing a release scope.

`synlynk goal packaging --goal <goal-id>` is a configuration write. Omitting the
flag disables independent phases and produces no plan. Use it only for an
intentional policy change. If a split requires authorization, record it with:

```
synlynk release-split approve --goal <goal-id> --phase <phase> --role pm
```

Stories that are `in_progress`, umbrella stories, and stories with an open PR are
treated as *context*, not as packageable content — they do not block the release and
they do not get claimed by it. If something you expected in the release is missing
from the plan, that is usually why: it still has an open PR.

## Branch

Release prep is always its own branch:

```
git switch -c release/v<X.Y.0>
```

Never `main`. Never bundled with feature work or doc-only changes. The versioned
`githooks/pre-commit` guard blocks commits from the shared main checkout and from
detached HEAD, so work from a linked worktree.

## Output of this phase

Before moving to phase 2, you should be able to state: the version string, the
one-sentence pitch, the PR window it covers, the goal/milestone it closes, and
whether a split was approved. If any of those is still vague, phase 2 will pass and
phase 4 will be the thing that fails — much later and much more expensively.

Next: [readme-sync.md](readme-sync.md)
