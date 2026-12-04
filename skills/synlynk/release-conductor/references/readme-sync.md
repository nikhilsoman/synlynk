# Phase 2 — README sync and version authority

The repo makes public claims about itself: a version badge, a test count, a hero
line, install instructions, links, a command list. Phase 2 proves those claims are
true **before** the cut writes anything. It is fail-closed: unwaived findings abort
the release.

## Run the gate

```
synlynk release --check-docs
```

`--check-docs` validates and returns; it never writes, never cuts, and deliberately
skips the release-authority role check — so any role can run it, any time, on any
branch. Exit status is the whole answer: non-zero means at least one unwaived
finding. Run it early and often; it is cheap.

With no `--version`/`--minor`, `--check-docs` validates against the **current**
`VERSION`, i.e. "is the repo self-consistent right now?". Pass the target version
explicitly to ask the different question "would the repo be consistent *after* this
bump?":

```
synlynk release --check-docs --version 0.41.0
```

## The six checks

| Check | What must be true | Waivable |
|---|---|---|
| `version` | The README version badge equals the version being tagged | **No** |
| `test_count` | A `tests-N collected` / `N tests collected` claim matches `pytest --collect-only` | Yes |
| `hero` | The first `**vX.Y.Z:**` summary matches the version and is non-empty | Yes |
| `install` | README documents a real install path (`pipx install`, `install.sh`, or running `bin/synlynk.py`) | Yes |
| `links` | Relative markdown links resolve under the normalized repo root | Yes |
| `commands` | The generated `<!-- commands:start -->` block is current, and every quoted command mention is a shipped command | Yes |

Details that cause most of the surprises:

- **`test_count` is a collection count, not a pass/fail count.** Wording like
  "N tests passing" is rejected unless a verified passing count from a full-suite
  run is supplied. "N tests collected" is the claim the gate can actually verify, so
  that is the claim the README should make.
- **`links`** permits GitHub UI routes such as `../../discussions` even though they
  do not resolve on disk, and rejects links that escape the repo root.
- **`commands`** only inspects inline code and fenced code — not prose — and skips
  any line marked planned ("coming soon", "planned", "not yet", "unreleased",
  "will ship"). So documenting an unshipped command is fine if the same line says it
  is planned.

## Waivers

```
synlynk release --waive test_count="suite mid-refactor, count verified manually"
```

- Format is `check=reason`, repeatable, and the reason must be non-empty.
- Only `test_count`, `hero`, `install`, `links`, `commands` are waivable.
- **`version` can never be waived.** If the badge disagrees with the tag, fix the
  badge. There is no release in which shipping a wrong version badge is correct.

`--pr-mode` is the narrow exception for collected-test-count drift when `README.md`
is unchanged from the PR base — it exists so an unrelated PR is not blocked by a
test-count the PR did not touch. It is not a release-time flag; do not reach for it
to get a cut through.

## Auto-sync on a real cut

On a real cut (not `--check-docs`), findings do not immediately abort: the ceremony
first attempts `sync_readme_for_release()` to repair the mechanical claims (version
badge, hero version, collected test count, generated command block) and then
re-validates. Only findings that survive the repair abort the cut.

Consequence worth knowing: **a real cut can modify `README.md` as a side effect.**
Check `git status` after a cut and commit the README change with the release, rather
than discovering it later as an unexplained dirty file.

## Version authority (runs with `--check-docs`)

Beyond the README, `--check-docs` also validates that `VERSION` is genuinely the
single source of truth:

- `VERSION` exists and is a valid semantic version.
- `pyproject.toml` declares `dynamic = ["version"]` **and** reads
  `version = { file = ["VERSION"] }` — i.e. package metadata is a projection of
  `VERSION`, not a second hand-maintained copy.
- README badge and hero both match.
- `CHANGELOG.md` has the expected entry.

A `package` finding here means someone pinned a literal version into
`pyproject.toml`. Fix the projection; do not bump two places.

## Done when

`synlynk release --check-docs` exits 0 for the target version, and
`git status --short` is clean (or its remaining changes are the README/CHANGELOG
edits you intend to ship with the release).

Next: [cut-and-publish.md](cut-and-publish.md)
