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
8. **Print the checklist** with publication still pending.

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

## Commit and verify the release candidate

Review and commit the release artifacts on `release/vX.Y.0` before publication.
Include `VERSION`, the CHANGELOG entry, README and other intended collateral
changes, and the completed milestone blog post. Open the release PR for review.
If review or merge changes the intended target SHA, verify and obtain approval
for that new commit before publication.

```
git status --short
git rev-parse HEAD
git show HEAD --stat
git show HEAD:VERSION
git show HEAD:CHANGELOG.md
git fetch --tags origin
git tag --points-at HEAD
```

Use a clean checkout with the reviewed release commit at HEAD. Record its SHA
and confirm that the committed VERSION and CHANGELOG match the intended release.
Stop if a different `v*` tag points at HEAD. The one-version-tag-per-commit
guard (gh:#5618) requires a distinct release commit for each version. If the
intended tag already exists, verify its target and provenance before retrying.
Escalate mismatches without moving or deleting published tags.

## Publish the approved commit

Real `--auto-publish` and `--post-release` both call
`assert_release_publication_enabled()` (gh:#5706). If the publication hold is
active or the exact version and commit lack live approval, stop and report the
refusal. The role authorization to prepare a release is separate.

Once the gate permits the verified commit, run the SOP from that checkout:

```
synlynk release --post-release --version 0.41.0
```

The SOP attempts the marketing ceremony, release notes extraction, tag and
push, GitHub Release publication, and database closeout. Inspect the result
and the state of each step. The legacy candidate-less path can attempt closeout
after recorded errors. The gated candidate path skips publication after an
earlier recorded error and only attempts closeout when GitHub publication is
enabled and the error list is empty. A shipped DB row alone cannot establish
that a release was published.

## Verify the tag and GitHub Release

```
git cat-file -t refs/tags/v0.41.0
git rev-parse 'refs/tags/v0.41.0^{commit}'
git ls-remote --tags origin refs/tags/v0.41.0 'refs/tags/v0.41.0^{}'
gh release view v0.41.0 --json tagName,isDraft,publishedAt
```

Require an annotated tag with the matching `synlynk-release: <commit-sha>`
provenance line. The local peeled SHA and the remote `^{}` SHA must both equal
the recorded release commit. Confirm the GitHub Release is published for that
tag. Use phase 5 to investigate any missing or mismatched evidence.

Next: [collateral-and-closeout.md](collateral-and-closeout.md)
