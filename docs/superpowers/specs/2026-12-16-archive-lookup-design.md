# Archive lookup: recover pruned worktree work by story, goal and path

2026-12-16 · Proposed for owner approval · gh:#5922 · Related: PR #5915, gh:#5886

## Intent

Tokens spent on jobs that were later deprioritised or abandoned should be
reusable. On 2026-12-16, 138 worktrees were pruned after their unique work was
saved as patches under `docs/archive/worktree-triage-2026-12/` (about 100 hold
commits that exist nowhere else). Today the only way back is a human reading the
manifest. Nothing links an archived entry to a goal or story, and dispatch never
mentions it, so a future story on the same files starts from zero.

This spec makes the archive queryable and surfaces relevant entries at dispatch
time. It is advisory: it never blocks a dispatch and never applies a patch.

## Verified baseline

| Surface | Current state |
| --- | --- |
| Archive | `docs/archive/worktree-triage-2026-12/manifest.json` (139 entries) and `patches/<worktree>.patch`. Entry fields: `worktree, branch, job, harness, created, class, prs, commits_ahead, commit_subjects, dirty_files, dirty_count, patch, patch_bytes, truncated, landed_on_main`. No story, goal, cost or complete file list. |
| Patch format | `git diff --binary origin/main...branch`, plus `git diff --binary HEAD`, plus untracked files under 200 KB. Recoverable with `git apply --3way`. |
| Job to story | `cost_entries` carries `job_id` and `story_id` (`synlynk/db.py` cost_entries table and the `cost_entries_effective` view). Stories link to goals in `state.db`. Coverage is partial: shard databases mean not every job has a row. |
| Dispatch | `_preflight_dispatch` in `synlynk/dispatch.py` already takes `story_id`, `issue`, `pr` and `task_type` and prints a job header. `_worktree_files_touched` derives touched files from a worktree. |
| Taxonomy | New top-level commands must be added to `COMMAND_TAXONOMY` and the README commands block regenerated (release README sync check). |

## Design

### 1. Archive schema v2

A new `schema_version: 2` manifest keeps v1 fields and adds, per entry:

| Field | Meaning |
| --- | --- |
| `story_id`, `goal_id` | Resolved links, or `null`. |
| `link_source` | `cost_entries`, `branch_name`, `pr`, `manual`, or `unlinked`. |
| `spent_cost_usd`, `tokens_in`, `tokens_out` | From `cost_entries` for the job, else `null`. |
| `files` | Complete sorted list of repo paths the patch touches, parsed from the patch headers. This replaces the 12-entry `dirty_files` cap for matching. |
| `archive_id` | Stable key `<archive-set>/<worktree>`, for example `worktree-triage-2026-12/job-043f72ab`. |
| `status` | `available`, `superseded` (a later merged PR touched the same files with the same story), or `recovered`. |

Manifests are append-only. Each archive set lives in its own directory
(`docs/archive/<set>/manifest.json`); lookup reads every set. A prune never
rewrites an earlier set.

### 2. Backfill

`synlynk archive backfill <set>` upgrades a v1 manifest in place and reports
counts per `link_source`, including how many entries stayed `unlinked`.
Resolution order: `cost_entries` by `job` id; then story id embedded in the
branch name; then the PR's linked story. A missing link is recorded as
`unlinked` rather than guessed. Backfill is idempotent and read-only against
`state.db`. It does not need network access.

### 3. `synlynk archive lookup`

```
synlynk archive lookup [--story ID] [--goal ID] [--path GLOB ...] [--job ID]
                       [--check] [--json]
```

- Filters combine with AND. `--path` matches any entry whose `files` intersect
  the glob.
- Default output: one line per entry (archive id, harness, created, story, cost,
  commits ahead, overlap count), sorted by overlap then recency.
- `--check` runs `git apply --3way --check` for each result against current
  `origin/main` in a throwaway detached worktree and reports `clean`,
  `conflicts` or `stale`. It never modifies the working tree.
- `--json` is the stable contract for dispatch and Vizor.
- Exit 0 whether or not anything matches; no match is not an error.

A companion `synlynk archive recover <archive_id> --branch NAME` creates a
branch from `origin/main`, applies the patch with `--3way`, and marks the entry
`recovered` in a follow-up commit. Recovery is explicit and human or agent
initiated; dispatch only suggests it.

### 4. Dispatch preflight hint

`_preflight_dispatch` calls the lookup library function (not the CLI) with the
story's id, goal id, and the file paths named by the story's plan or task text.
When entries match with `status: available`, the job header prints at most
three lines:

```
archive: 2 prior attempts overlap this story (spent $4.10)
  worktree-triage-2026-12/job-1a2b3c4d  codex  3 files overlap  clean
  recover: synlynk archive recover worktree-triage-2026-12/job-1a2b3c4d --branch <name>
```

Rules:

- Advisory only. No dispatch is delayed, refused or altered.
- Silent when nothing matches, when the archive directory is absent, or when
  the lookup exceeds 2 seconds; a timeout logs one line and moves on.
- The match requires story or goal equality, or at least two overlapping files,
  to avoid noise from common files such as `README.md`.
- The hint is logged in the job record so a reviewer can see whether the agent
  was shown prior work and whether it recovered it.

### 5. Prune convention

Every future prune writes its archive set with schema v2 and runs backfill
before removal. `docs/archive/README.md` states this and the removal rule from
the 2026-12-16 README: remove only after the archive PR merges and the entry's
patch is verified present on `origin/main`.

## Non-goals

- Auto-applying patches or auto-resuming a story.
- Changing the worktree cap or prune behaviour (separate follow-up: observe mode
  should honour `flow_control.worktrees.max`).
- Guaranteeing a link for every historical job; unlinked entries stay findable
  by path and job id.

## Tests and acceptance

- Fixture manifest with linked, unlinked, superseded and recovered entries:
  lookup by story, goal, path glob and job each return exactly the expected set;
  filters AND together; no match exits 0.
- Backfill: v1 fixture upgrades to v2, report counts match, second run changes
  nothing, unknown jobs become `unlinked`.
- `files` parsing from a real patch with renames, binary files and untracked
  files.
- `--check` against a fixture repo: `clean`, `conflicts` and `stale` cases;
  the main working tree is untouched.
- Preflight: hint appears for a story whose files overlap an available entry,
  is absent for no overlap, for one common-file overlap, for `recovered` or
  `superseded` entries, and when the archive directory is missing; a slow
  lookup times out without delaying dispatch.
- `recover` creates the branch, applies the patch, refuses a dirty tree, and
  refuses an entry already `recovered`.
- `COMMAND_TAXONOMY` and README commands block updated; `release --check-docs`
  passes.

## Rollout

1. Schema v2 plus `backfill` and the lookup library, with tests.
2. `synlynk archive lookup` and `recover` commands, taxonomy and README.
3. Preflight hint behind `archive.hint` in workspace settings, default `off`,
   then `observe` (hint printed and logged) once step 2 is verified.
4. Run backfill on the 2026-12-16 set and report link coverage before enabling
   the hint.

Each step is its own small PR; none touches dispatch behaviour until step 3.

## Open owner questions

- Is a 2-file overlap the right threshold for a hint, or should path-only
  matching require a story or goal link?
- Should `superseded` be set automatically (same story, later merged PR) or
  only by an operator?
- Should recovered patches count against any budget, or stay free as reuse of
  sunk cost?
