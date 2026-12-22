# Archive lookup: recover pruned worktree work by story, goal and path

2026-12-16 · Amended after DECIDE panel (claude, codex, muse); owner approved 2026-12-16 · gh:#5922 · Related: PR #5915, gh:#5886 · parent gh:#5925 · goal-4347534d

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
| `status` | `available`, `superseded` (set by an operator only, after confirming a merged PR absorbed the work), or `recovered`. |

Each archive set lives in its own directory (`docs/archive/<set>/manifest.json`);
lookup reads every set. A prune never adds entries to, or removes them from, an
earlier set.

**Mutable fields.** Entries are immutable except for the fields below, which
only `backfill` and `recover` may write, each via a normal PR:

| Field | Written by |
| --- | --- |
| `story_id`, `goal_id`, `link_source`, `spent_cost_usd`, `tokens_in`, `tokens_out`, `files` | `backfill` (fills nulls only; never overwrites a non-null value) |
| `status` | `recover` (`available` to `recovered`) or an operator (`superseded`) |

**Authority for `status`.** The manifest on `origin/main` is the single source
of truth. `recover` therefore marks an entry `recovered` in the same branch it
creates, so the status lands on main only when the recovery PR merges. Until
then a second worktree may still see the entry as `available`; the preflight
hint and `lookup` also report an unmerged `recover/*` branch when one exists
for that archive id.

**Failure handling.** `recover` applies the patch and writes the status in one
step. If `git apply --3way` conflicts, it aborts, deletes the branch it
created, and leaves the manifest untouched. If the patch applies but the
status write fails, it keeps the branch, prints the exact fix-up command, and
exits non-zero; re-running on the same branch is idempotent.

### 2. Backfill

`synlynk archive backfill <set>` upgrades a v1 manifest in place (only the
mutable fields above) and reports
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
  `conflicts` or `stale`. It never modifies the working tree. Without
  `--check`, no applicability result is shown, only metadata.
- `--json` is the stable contract for dispatch and Vizor.
- Exit 0 whether or not anything matches; no match is not an error.

A companion `synlynk archive recover <archive_id> --branch NAME` creates a
branch from `origin/main`, applies the patch with `--3way`, and marks the entry
`recovered` in a follow-up commit. Recovery is explicit and human or agent
initiated; dispatch only suggests it.

### 4. Dispatch preflight hint

`_preflight_dispatch` calls the lookup library function (not the CLI) with the
story's id, goal id, and extracted file paths. Matching is metadata-only; it
runs the applicability check only for the top 3 matches and only while the 2
second budget lasts. When entries match with `status: available`, the job
header prints at most three lines. The applicability column shows `clean` or
`conflicts` only when the check actually ran, otherwise `unchecked`:

```
archive: 2 prior attempts overlap this story (spent $4.10)
  worktree-triage-2026-12/job-1a2b3c4d  codex  3 files overlap  unchecked
  recover: synlynk archive recover worktree-triage-2026-12/job-1a2b3c4d --branch <name>
```

**Path extraction.** Paths come from (a) files named in the story's plan task
(`Files:` blocks), then (b) repo-relative paths matched by regex in the task
text that exist in `origin/main`. Paths on a denylist never count toward the
overlap threshold: `README.md`, `CHANGELOG.md`, lockfiles, `synlynk/taxonomy.py`,
`docs/commands.md`, and generated files. A path-only match (no story or goal
equality) prints a weaker line, "possible overlap (path only)".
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
before removal. The removal rule from the 2026-12-16 README is kept unchanged:
a worktree may be removed only after the archive PR is merged AND its story is
confirmed done or superseded by a merged PR, and the removal list needs owner
approval before pruning begins. `docs/archive/README.md` states this rule. A
zero landed-on-main signal does not prove the work is unwanted.

### 6. Archive triage owned by the sweeps

An archive that is only ever added to defeats its purpose, so clearing it is a
standing sweep responsibility, not a one-off. This extends the task-type
ownership registry (PR #5912) and its sweep responsibilities; it does not
change who may merge, publish or dispatch.

**Lifecycle.** Every entry ends in a terminal state: `recovered`, `superseded`
or `expired`. `expired` is new: the work was reviewed and is deliberately
dropped. The patch file stays in git history; only the manifest `status` and a
`disposition_note` change. Mutable-field rules from section 1 apply, and
`expired` is operator-set only, like `superseded`.

**TTL.** An entry still `available` 60 days after `created` is *overdue*.
`synlynk doctor` reports the overdue count, and `archive lookup --overdue`
lists them.

**Registered task type.** One new key in the registry, default `off`:

| Task type | Owner role | Mode | Cap slice |
| --- | --- | --- | --- |
| `archive-triage` | `maintainer` | `off` | `maintainer` |

**MAINTAINER (hygiene).** On each sweep it reads overdue and newly archived
entries and groups them by story or goal, then by normalized module path. For
each group it files one combined dev ticket with a *recommended* disposition:
`recover` (the story is open and `--check` is `clean`), `supersede` candidate
(a merged PR touches the same files), or `expire` candidate (story dropped, or
`conflicts` with no open story). It files tickets only. It never recovers,
supersedes, expires, or dispatches, which keeps it inside the registry's
MAINTAINER contract. A durable group key prevents duplicate tickets.

**PM (decision).** PM already scans open goals and stories. For each
archive-triage ticket it confirms the recommended disposition against the
roadmap. `recover` becomes a normal story under the owning goal, dispatched
through the usual gates, with the recovered patch named in the brief.
`supersede` and `expire` are recorded by PM through a manifest PR, and
`expire` needs owner approval because it discards spent work.

**TPM.** No change: TPM slots recovery stories like any other approved story.

**Drain target.** The sweep goal is that overdue entries reach zero. If the
overdue count rises for two consecutive sweeps, the sweep reports it in its
status rollup and stops filing new groups until PM has cleared a batch, so the
backlog cannot grow silently.

**Registry follow-up.** Adding `archive-triage` needs a small amendment to the
registry spec and the MAINTAINER charter task list, delivered as its own PR
after both specs are approved. No sweep activates before the registry's
existing pre-activation steps (including removing `release_cut`).

## Non-goals

- Auto-applying patches, auto-resuming a story, or letting MAINTAINER act on an
  archive entry (it files tickets only).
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
- `recover` failure paths: a conflicting patch deletes its branch and leaves the
  manifest untouched; a failed status write keeps the branch and a retry is
  idempotent; a pending `recover/*` branch is reported by lookup and preflight.
- Preflight prints `unchecked` unless the applicability check ran, runs it for
  at most 3 matches, and drops denylisted paths from the overlap count.
- Triage: overdue detection at the 60-day boundary; MAINTAINER groups produce
  one ticket per durable key and never mutate the manifest; a rising overdue
  count for two sweeps stops new groups; `expired` requires owner approval.
- `COMMAND_TAXONOMY` and README commands block updated; `release --check-docs`
  passes.

## Rollout

1. Schema v2 plus `backfill` and the lookup library, with tests.
2. `synlynk archive lookup` and `recover` commands, taxonomy and README.
3. Preflight hint behind `archive.hint` in workspace settings, default `off`,
   then `observe` (hint printed and logged) once step 2 is verified.
4. Run backfill on the 2026-12-16 set and report link coverage. Gate: at least
   50% of entries must resolve to a story or goal, or a manual spot-check of 20
   path-only matches must show at least 70% relevant. If neither passes, the
   hint stays `off` and the spec is revisited. Only after the gate passes does
   `archive.hint` move from `off` to `observe`.
5. `expired` status, `--overdue`, the doctor check, and the `archive-triage`
   registry entry plus MAINTAINER/PM charter amendments (own PR, after the
   registry spec's activation prerequisites). Sweeps stay `off` until the owner
   enables them in `observe`.

Each step is its own small PR; none touches dispatch behaviour until step 3.

## Decisions and open items

Resolved by the DECIDE panel (2026-12-16): 2-file overlap threshold with a
denylist and a weaker path-only line; `superseded` is operator-set only; spend
is sunk cost. Remaining:

- Scale: lookup reads every manifest linearly. Fine at ~140 entries; add an
  index cache or pagination when the archive passes about 2,000 entries.
- Spend recorded in the archive is sunk cost: recovered patches do not count
  against any budget. Work done to adapt or finish a recovered patch is charged
  to the current job as usual.
