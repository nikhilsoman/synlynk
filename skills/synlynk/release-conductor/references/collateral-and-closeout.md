# Phase 4 — Collateral and closeout

After verifying publication, phase 4 makes the rest of the world agree, and closes the work
items so the next release's gate (phase 1) reads a true backlog.

## The marketing release ceremony

Runs automatically inside a real cut, and again as step 1 of `--post-release`. It can
also be run on its own:

```
synlynk marketing ceremony
```

Seven steps, each independently fallible, all collected into one error list:

1. **README sync** — version badge, hero, collected test count, generated command
   block.
2. **Docs bundles** — the canonical HTML bundles (Quick Start, Official Reference,
   Command Reference).
3. **PDF compilation** — requires a Chrome or pandoc binary on the host.
4. **EPUB compilation** (the book).
5. **Mirror PDF/EPUB assets to the website.**
6. **Website metadata update** for the new version.
7. **Website static build verification.**

**Steps 3-5 are host-dependent.** On a machine without Chrome or pandoc they fail,
the ceremony reports `ok=False`, and — because a ceremony failure inside a cut is a
*notice*, not an abort — the release still proceeds. Read the notice line. "Release
succeeded" and "collateral synchronized" are two different claims.

Standalone `synlynk marketing ceremony --skip-build` skips steps 3-5 and 7.
Record the asset and website checks as pending until they run successfully.

## Website

The Named Release Policy requires the project website to carry the release's
changelog entry and the matching blog post. Two constraints that are easy to
violate while doing it:

- **Retain the site's existing information architecture, page structure and layout
  conventions exactly.** This is a content update, not a redesign.
- Route the content authoring through the project's implementation-agent split
  (dispatch to the implementation harnesses) rather than hand-writing it.

## Blog

The **per-PR** blog convention is retired — there is no obligation to generate a
stub-per-PR. Blogs are reserved for milestone, epic, or feature-arc synthesis: full
intent, technical pathway, learnings, verified outcomes.

Live tension to be aware of: a real cut still writes a `docs/blog/NN-prTBD-vX.Y.Z.md`
stub automatically. Treat that file as a prompt to write the *milestone
retrospective*, not as a per-PR post to fill in mechanically — and do not leave an
empty templated stub in the tree.

## Work-item closeout

`--post-release`'s final step marks the release shipped in `state.db`:
`approval_tickets` rows whose `story_id` matches the version (with or without the
leading `v`) move from `open`/`approved`/`resolved` to `shipped`, and matching
`roadmap_phases` rows move to `shipped`.

Closeout can be attempted after recorded failures on the legacy candidate-less
SOP path. Confirm the remote tag target, GitHub Release and collateral checks
independently before completing the remaining work items.

Closeout matches **on the version string**. So a leftover approval ticket for an older
version is not touched, and — the inverse failure — a leftover ticket for *this*
version from an abandoned earlier attempt is picked up. See
[failure-modes.md](failure-modes.md) on stale approval tickets before re-running.

Finish the rest by hand, because the SOP does not do it:

```
synlynk story done <story-id>
synlynk roadmap check
```

- Mark the release's stories done rather than hand-editing any rendered doc.
  `roadmap.md`, `todo.md` and `costs.md` are generated projections of `state.db`;
  `state.db` is the sole authority.
- `synlynk roadmap check` surfaces drift between decisions, goals and roadmap arcs —
  worth running after closeout, since a release is exactly when an arc is most likely
  to be left claiming a goal that is now shipped.
- Close the GitHub milestone and confirm the roadmap row reads shipped.

## Cost

Release sessions are native/interactive work. **There is no automatic cost capture
for native CLI invocations of release tooling.** Either log it:

```
synlynk cost log --pr <n> --harness claude --tokens-in <in> --tokens-out <out>
```

or state explicitly in the release PR that zero cost was incurred outside dispatched
work. Skipping the check silently is the one option that is not allowed.

## Named Release checklist

All seven, from the Named Release Policy:

1. CHANGELOG entry (`[vX.Y.0] - YYYY-MM-DD`, with Added / Fixed / Changed).
2. `VERSION` bumped in every version-bearing file — in practice: bump `VERSION`, and
   verify everything else is a projection of it rather than a second copy.
3. GitHub Release created with notes.
4. Roadmap row updated to shipped.
5. Milestone retrospective blog post committed.
6. The one-sentence release pitch (written back in phase 1).
7. Project website updated — changelog entry plus the blog post, existing IA retained.

Next, if anything above misbehaved: [failure-modes.md](failure-modes.md)
