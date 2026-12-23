# Archived staged changes from worktree chore/muse-gate-decision-record

Archived 2026-12-23 before removing the stale worktree (owner approved option A on gh:#6113).

- Branch HEAD 736e1840 content is on main as 93b91436 (PR #5840).
- `staged-cost-archive.patch` holds the two staged, uncommitted changes the worktree carried: `project-docs/archive/.costs-archive.cursor` (1 line) and `project-docs/archive/costs-2026-H12.md` (+175 lines). They are generated cost-log output; apply with `git apply` only if the rows are missing from main.
