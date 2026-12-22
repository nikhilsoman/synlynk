# Phase 5 — Failure modes

Read this **before** retrying anything. Several of these failures are caused by the
retry rather than by the original fault.

## Rule zero: diagnose the half-finished state first

A release is a sequence of partial writes. Establish which of them happened before
deciding what to do:

```
cat VERSION
git log --oneline -3
git ls-remote --tags origin
gh release list --limit 5
git status --short
```

Map that against the completion state in the parent skill. Re-running a cut over an
already-bumped `VERSION` produces a *second* bump, not a repair.

## Non-idempotent retrigger: duplicate proposal issues (gh:#5390)

Observed for v0.38.2: the ceremony path created **five byte-identical**
`[Proposal] v0.38.2: ...` issues over a ~20-minute burst, hours after the original.
The constituent PRs were genuinely merged — the content was correct; only issue
creation was non-idempotent. The likely trigger is the long-running daemon re-firing
the creation step with no "does an open proposal for this milestone already exist?"
guard.

**What to do:** before invoking any ceremony path for a version, check for an
existing proposal issue for that version, and after a retrigger, check whether you
just created duplicates:

```
gh issue list --search "[Proposal] v0.41.0 in:title" --state all
```

Close duplicates against the original rather than the newest.

## Stale approval tickets and partial publication (gh:#5411)

Historically, a leftover ticket caused the trigger to regenerate collateral for
an older release. Today `check_and_trigger_post_release()` supersedes a ticket
when its version predates the repository VERSION. The legacy candidate-less
path also checks for an existing release commit and skips the SOP if it finds
one. On current main the publication gate refuses candidate-less runs before
that legacy branch is reached. A committed release is therefore not evidence
that the daemon published it or that retrying will publish it.

If collateral carries the wrong version, leave it uncommitted and compare the
committed VERSION, release SHA, tag target and GitHub Release with the intended
version. Inspect the ticket and SOP results separately. Database closeout can
be attempted after recorded step failures on the legacy path, so verify
publication and collateral before treating a shipped row as completion. Any
authorized retry must use the verified commit and explicit version and satisfy
the publication gate.

## Host-dependent asset compilation (gh:#4651)

Steps 3-5 of the marketing ceremony (PDFs, EPUB, mirroring) need Chrome or pandoc on
the host. Without them the ceremony reports `ok=False` while the release itself
proceeds, because a ceremony failure inside a cut is a notice rather than an abort.

**What to do:** on a host without those binaries, skip asset builds deliberately
with the standalone `synlynk marketing ceremony --skip-build` option. This also
skips static website build verification. Verify the static build separately on
a capable host before recording collateral as verified.

## Blog date drift and stale public surfaces (LIVE-12)

Sev2, 2026-09-12. Three distinct public regressions, all downstream of the same
assumption that publishing is automatic:

- **61 of 220 blog posts had no YAML frontmatter.** Eleventy falls back to file
  `mtime`; on the CI runner every copied file got the same date, so all 61 posts
  rendered as `Sep 11, 2026`, sorted ahead of legitimate posts, with `#00` badges
  because `post:` was undefined.
- **The features matrix sat at v0.13.1** for ~7 releases, because it was only ever
  updated by hand.
- **Downloadable PDFs and the book were stale**, because compilation was a manual
  CLI recipe not wired into the ceremony.

**What to do:** any blog post this ceremony produces must carry complete frontmatter
(`title`, `date`, `post`, `pr`) before it reaches `website/`. A post without `date:`
will silently take the runner's clock. And verify the public surfaces after
publishing rather than assuming the ceremony covered them.

## README gate failures that are not about the README

- `package` finding from the version-authority check: someone pinned a literal
  version into `pyproject.toml`. Restore the `dynamic = ["version"]` +
  `version = { file = ["VERSION"] }` projection; do not maintain two copies.
- `test_count` failing right after an unrelated change: the claim is a *collection*
  count. Re-collect rather than editing the number to whatever the last run printed.
- `commands` failing on a command you know exists: it is checked against the shipped
  command taxonomy, and the generated `<!-- commands:start -->` block must be
  current. Regenerate the block; do not hand-edit inside the markers.

## Tag and release mismatches

- **Tag local but not on `origin`** — the most common half-finished state, and the
  printed checklist does not distinguish it. `git ls-remote --tags origin` is the
  only answer that counts.
- **GitHub Release published under the wrong identity** — publication tries the `qa`
  role identity first and falls back to the host `gh` CLI. If the role path failed,
  fix the role identity; a personal token is off-limits for agent work, so do not let
  the fallback stand as the outcome.
- **Release notes empty** — notes are extracted from the CHANGELOG entry for that
  version. If the CHANGELOG entry was written under a different heading format, the
  extraction falls back to recent commit subjects. Fix the heading rather than
  pasting notes by hand.

## Escalate rather than improvise

Stop and report if: the version has already been tagged and pushed and is wrong; a
proposal/milestone has duplicates you did not create; or collateral on the public
site is on a newer version than the repo. Those are live-issue shaped (see the Live
Issues SOP) and the recovery is a decision, not a retry.
