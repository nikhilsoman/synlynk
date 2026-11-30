# Phase 3 — Cut, tag, publish

Phase 2 proved the repo's claims. Phase 3 writes.

## Always dry-run first

```
synlynk release --dry-run --minor
```

Dry-run prints the proposed version, the README report, the proposed CHANGELOG
entry, and the proposed blog-post stub path, and **writes nothing**. Read the
CHANGELOG entry it proposes. It is generated from commit subjects, which means it is
only as good as the commit history — see "What the CHANGELOG entry actually is"
below.

## The cut

```
synlynk release --minor --role pm
```

or with the version stated outright (preferred for a Named Release):

```
synlynk release --version 0.41.0 --role pm
```

What this does, in order:

1. **Authority check** — `release_cut` authority for the role, from
   `.synlynk/policy.json`. A role without it gets a hard refusal and nothing is
   written. (Skipped only under `--check-docs`.)
2. **Resolve the root** — a `VERSION` file in the current directory wins; otherwise
   the project root is discovered. Run from the repo root to avoid ambiguity.
3. **README sync + validate** — repair the mechanical claims, re-validate, abort on
   anything that survives.
4. **Marketing release ceremony** — README, docs bundles, website (see phase 4).
   A ceremony failure here is reported as a notice and does **not** abort the cut,
   so a release can succeed with unsynchronized collateral. Read the output.
5. **Write `VERSION`** — the new version, single canonical source.
6. **Prepend the CHANGELOG entry.**
7. **Write a blog-post stub** under `docs/blog/`.
8. **Print the checklist** — including the tag/release lines, which are only marked
   done if `--auto-publish` was passed.

## What the CHANGELOG entry actually is

Commits since the last tag (`git describe --tags --abbrev=0`..HEAD), bucketed by
conventional-commit prefix:

- `feat:` -> **Added**
- `fix:` -> **Fixed**
- everything else -> **Changed**

That is a scaffold, not release notes. Two consequences:

- Commits without a conventional prefix all land in **Changed**, which is where a
  genuinely user-facing change goes to hide. Edit the entry before committing.
- The entry leads with the generated sections, not your pitch. Add the hero line
  from phase 1 so the CHANGELOG, README hero and GitHub Release notes all say the
  same thing.

If there is no previous tag at all, the window falls back to the last 20 commits —
which is almost never the right window. Check.

## Tag and publish

Either let the cut do it:

```
synlynk release --version 0.41.0 --role pm --auto-publish
```

or run the full post-release SOP afterwards:

```
synlynk release --post-release
```

`--auto-publish` creates an annotated tag `v<version>` and pushes it to `origin`,
then creates the GitHub Release with the CHANGELOG entry as notes.

The GitHub Release is published **under the `qa` role identity** via the role gh
shim, falling back to the host `gh` CLI only if the role path fails. That fallback is
the one to watch: if it silently takes over, the release is attributed to whoever's
host credentials are present. Personal tokens are off-limits for agent work — if the
role path failed, fix the role identity rather than letting the fallback stand.

## `--post-release`: the five steps

The autonomous post-release SOP runs: marketing ceremony -> release-notes extraction
-> git tag + push -> GitHub Release -> database closeout (mark the milestone
shipped). Each step records its own ok/skipped status and the run only reports
success when the error list is empty.

Two properties matter when a run goes wrong:

- **Tag creation is idempotent, push is not conditional.** An existing local tag is
  reused rather than recreated, then pushed. So re-running after a partial failure is
  safe for the tag, but it will attempt the push again.
- **Database closeout only runs outside dry-run**, and runs last. A failure in steps
  1-4 still leaves the milestone open — which is the correct state, but means a
  half-finished release looks "not closed out" rather than "failed".

## Verify, do not infer

The printed checklist reflects what was *attempted*. Confirm the facts:

```
git ls-remote --tags origin v0.41.0
gh release view v0.41.0 --json tagName,isDraft,publishedAt
git show HEAD --stat
```

A tag that exists locally but not on `origin` is the most common half-finished
state, and the printed `[x]` does not distinguish the two.

Then commit the release artifacts on the `release/vX.Y.0` branch — `VERSION`,
`CHANGELOG.md`, the README changes the sync produced, and the blog stub — and open
the PR.

Next: [collateral-and-closeout.md](collateral-and-closeout.md)
