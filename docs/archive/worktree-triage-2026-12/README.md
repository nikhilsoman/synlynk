# Worktree triage archive, 2026-12-16

Preserves unmerged work from local worktrees before they are pruned, so the dispatch worktree cap (150) can be cleared without losing anything. Part of the pipeline flow-control follow-up; no code changes.

## Contents
- `manifest.json`: machine-readable record per worktree.
- `patches/<worktree>.patch`: everything unique to that worktree: commits ahead of `origin/main` (`git diff origin/main...branch`), uncommitted tracked edits (`git diff HEAD`), and untracked files under 200 KB. Apply with `git apply --3way <patch>` on a fresh branch.

## Summary
- Worktrees archived: **139** (patch total ~2.9 MB, none truncated)
- Excluded: worktrees with an open PR (5), merged PR (3), and 1 whose dirty files are identical to main.
- Landed-on-main check (`git log origin/main --grep '(job-<id>)'`, validated against a known merged job): **0 of 139** archived jobs landed under their own job ID.

| Class | Count |
|---|---|
| C_no_unique_commits_dirty | 31 |
| D_closed_pr_unmerged | 2 |
| E_no_pr_has_commits | 106 |

| Harness | Count |
|---|---|
| codex | 59 |
| claude | 25 |
| other | 16 |
| agy | 15 |
| grok | 13 |
| muse | 11 |

| Created | Count |
|---|---|
| 2026-12 | 139 |

## Removal rule (next step, needs owner approval of the list)
A worktree may be removed only after this PR is merged AND its story is confirmed done or superseded by a merged PR. A zero landed-on-main signal means the job's own commits never merged; it does not prove the work is unwanted, since the same story may have been redone by a later job. Review the 31 entries with uncommitted source changes (class `C_no_unique_commits_dirty`) first, then `E_no_pr_has_commits` entries with `commits_ahead` > 0.

## Index

| Worktree | Harness | Created | Class | Ahead | Dirty | Patch KB | First commit subject / dirty files |
|---|---|---|---|---|---|---|---|
| job-043f72ab | codex | 2026-12-07 | C | 0 | 1 | 1 | tests/test_wave2_state_policy.py |
| job-05619118 | codex | 2026-12-07 | C | 0 | 6 | 8 | synlynk/viz/__init__.py, synlynk/viz/cache.py |
| job-07421e63 | codex | 2026-12-07 | C | 0 | 2 | 1 | synlynk/capability_window.py, tests/test_capability_window.py |
| job-0b7f83bc | codex | 2026-12-07 | C | 0 | 3 | 4 | synlynk/cli.py, synlynk/companion.py |
| job-27976157 | codex | 2026-12-07 | C | 0 | 2 | 1 | synlynk/autonomy.py, tests/test_daemon_autonomous_schedule.py |
| job-2dec4948 | codex | 2026-12-07 | C | 0 | 3 | 3 | synlynk/cli.py, synlynk/companion.py |
| job-352eaa0d | codex | 2026-12-07 | C | 0 | 2 | 4 | synlynk/db.py, tests/test_canonical_command_db.py |
| job-35d60091 | codex | 2026-12-07 | C | 0 | 2 | 8 | synlynk/merge_oracle.py, tests/test_merge_oracle.py |
| job-3fdee86d | codex | 2026-12-07 | C | 0 | 2 | 2 | .github/workflows/remote-node.yml, tests/test_remote_node_workflow.py |
| job-4e2c3eff | codex | 2026-12-07 | C | 0 | 2 | 3 | synlynk/state_registry.py, tests/test_state_registry.py |
| job-51fd7feb | codex | 2026-12-07 | C | 0 | 1 | 0 | README.md |
| job-52f2b488 | codex | 2026-12-07 | C | 0 | 2 | 1 | synlynk/taxonomy.py, tests/test_taxonomy.py |
| job-5eaf871f | codex | 2026-12-07 | C | 0 | 2 | 1 | synlynk/platform_status.py, tests/test_status.py |
| job-643165d5 | codex | 2026-12-07 | C | 0 | 2 | 2 | synlynk/tpm_sweep.py, tests/test_release_sop.py |
| job-763714c2 | codex | 2026-12-07 | C | 0 | 3 | 1 | .github/pull_request_template.md, CONTRIBUTING.md |
| job-88953537 | codex | 2026-12-07 | C | 0 | 1 | 2 | tests/test_capability_regen.py |
| job-9864bc4d | codex | 2026-12-07 | C | 0 | 3 | 8 | synlynk/dispatch.py, tests/test_governs_linkage_warning.py |
| job-af870bff | codex | 2026-12-07 | C | 0 | 12 | 18 | synlynk/graph_schema.py, synlynk/heal_cycles.py |
| job-bad7a0c2 | codex | 2026-12-07 | C | 0 | 2 | 2 | synlynk/_constants.py, tests/test_synlynk.py |
| job-e1b11eaf | codex | 2026-12-07 | C | 0 | 2 | 2 | synlynk/multirepo_graph.py, tests/test_multirepo_graph.py |
| job-e87edd1e | codex | 2026-12-07 | C | 0 | 2 | 1 | synlynk/jobs.py, tests/test_jobs.py |
| job-f2dcb86f | codex | 2026-12-07 | C | 0 | 3 | 6 | synlynk/testbed/cli.py, synlynk/testbed/scenarios.py |
| job-f443dce6 | codex | 2026-12-07 | C | 0 | 3 | 1 | GEMINI.md, synlynk/_constants.py |
| chore+muse-par-validation | - | 2026-12-12 | C | 0 | 3 | 42 | project-docs/archive/.costs-archive.cursor, project-docs/archive/costs-2026-H12.md |
| job-101a7dcf | muse | 2026-12-12 | C | 0 | 3 | 9 | synlynk/charter_core/__init__.py, synlynk/charter_core/schema.py |
| job-597043d1 | muse | 2026-12-12 | C | 0 | 1 | 1 | tests/test_remote_node_workflow.py |
| job-61f97e8d | muse | 2026-12-12 | C | 0 | 4 | 11 | synlynk/cli.py, synlynk/events.py |
| job-9fb9e694 | muse | 2026-12-12 | C | 0 | 5 | 14 | synlynk/cli.py, synlynk/runners/hetzner.py |
| job-a2a7eb8b | muse | 2026-12-12 | C | 0 | 2 | 6 | synlynk/dispatch.py, tests/test_dispatch_capability_routing.py |
| job-a2c9c70b | muse | 2026-12-12 | C | 0 | 2 | 4 | synlynk/pr_check.py, tests/test_pr_check_roadmap_gate.py |
| job-c31a7ab1 | muse | 2026-12-12 | C | 0 | 3 | 13 | synlynk/spike.py, tests/test_spike.py |
| job-14b7274e | codex | 2026-12-16 | D | 1 | 0 | 19 | 0f8f14ff fix: INVESTIGATE FIRST, then fix: state.db backlog_items (job |
| job-f0a589f4 | - | 2026-12-16 | D | 3 | 0 | 35 | 700a23e4 Merge origin/main into release gate branch |
| job-7cc8d940 | - | 2026-12-06 | E | 0 | 0 | 0 |  |
| job-8fd683b7 | - | 2026-12-06 | E | 0 | 0 | 0 |  |
| job-080a0fe4 | claude | 2026-12-07 | E | 1 | 1 | 3 | 30b1dbb3 feat: Add minimal TDD example with palindrome checker |
| job-bf5af7e4 | claude | 2026-12-08 | E | 13 | 3 | 137 | 1be55d94 test: add regression tests for container depth and marker com |
| job-f0755e59 | claude | 2026-12-08 | E | 14 | 1 | 138 | fffaa1fa fix: preserve container paths to prevent mismatched fence clo |
| roku-managed-product-strategy | - | 2026-12-08 | E | 1 | 0 | 7 | 85f0ca47 docs: outline managed Roku product strategy |
| job-0e742728 | - | 2026-12-09 | E | 0 | 0 | 0 |  |
| job-10fc9229 | agy | 2026-12-09 | E | 2 | 0 | 3 | 791507cc fix: address capability watch QA findings |
| job-1236b618 | grok | 2026-12-09 | E | 3 | 0 | 0 | acf46a9c fix: QA review of PR #2491 at its current head. Do NOT me (jo |
| job-161a0421 | agy | 2026-12-09 | E | 2 | 0 | 2 | cfb104f9 fix: preserve maintainer promotion completion state |
| job-21f4cf98 | agy | 2026-12-09 | E | 2 | 0 | 2 | cfb104f9 fix: preserve maintainer promotion completion state |
| job-2408b8dd | codex | 2026-12-09 | E | 3 | 0 | 7 | 0035a8df fix: address qa review findings for home isolation |
| job-29e80daa | agy | 2026-12-09 | E | 3 | 0 | 7 | 0035a8df fix: address qa review findings for home isolation |
| job-2e3c4eeb | codex | 2026-12-09 | E | 3 | 0 | 2 | b9f197d9 docs: repair merged devlog section boundaries |
| job-30efba88 | agy | 2026-12-09 | E | 2 | 0 | 5 | b933aa17 fix(tests): isolate home-dependent review paths |
| job-32b53d1c | codex | 2026-12-09 | E | 3 | 0 | 7 | 3aa09e98 fix: address all QA findings for PR 5685 |
| job-52813979 | claude | 2026-12-09 | E | 2 | 0 | 2 | cfb104f9 fix: preserve maintainer promotion completion state |
| job-6172000d | codex | 2026-12-09 | E | 2 | 0 | 6 | 4506ed80 docs: correct PR auto-detection references |
| job-7347b6b7 | codex | 2026-12-09 | E | 2 | 0 | 3 | 791507cc fix: address capability watch QA findings |
| job-7788ea92 | agy | 2026-12-09 | E | 1 | 0 | 3 | c02abe39 fix(sentinel): honor dedup window |
| job-7f3c11c0 | agy | 2026-12-09 | E | 2 | 0 | 0 | 95b6deef chore: remove superseded vscode retrospective duplicate |
| job-a0ba4875 | claude | 2026-12-09 | E | 3 | 0 | 7 | 0035a8df fix: address qa review findings for home isolation |
| job-a7db0cd0 | codex | 2026-12-09 | E | 2 | 0 | 5 | b933aa17 fix(tests): isolate home-dependent review paths |
| job-a9bf0b1a | codex | 2026-12-09 | E | 2 | 0 | 0 | 95b6deef chore: remove superseded vscode retrospective duplicate |
| job-b570d052 | codex | 2026-12-09 | E | 2 | 0 | 1 | 8771da32 fix: restore maintainer triage title format |
| job-b75bfbfe | agy | 2026-12-09 | E | 2 | 0 | 0 | 95b6deef chore: remove superseded vscode retrospective duplicate |
| job-c07d7bd1 | codex | 2026-12-09 | E | 3 | 0 | 0 | aa89f873 fix: supersede obsolete launcher workaround |
| job-c492c8d3 | claude | 2026-12-09 | E | 3 | 0 | 7 | 3aa09e98 fix: address all QA findings for PR 5685 |
| job-c5c8db11 | codex | 2026-12-09 | E | 2 | 0 | 2 | cfb104f9 fix: preserve maintainer promotion completion state |
| job-d06de33f | agy | 2026-12-09 | E | 3 | 0 | 7 | 3aa09e98 fix: address all QA findings for PR 5685 |
| job-e27203ca | codex | 2026-12-09 | E | 13 | 0 | 128 | bc644b4e fix: preserve container paths for receipt fences |
| job-e6f1340f | agy | 2026-12-09 | E | 2 | 0 | 1 | 8771da32 fix: restore maintainer triage title format |
| job-ebbec231 | grok | 2026-12-09 | E | 13 | 0 | 128 | bc644b4e fix: preserve container paths for receipt fences |
| job-ef4eb79c | codex | 2026-12-09 | E | 4 | 0 | 109 | 3975dee2 fix(docs): address QA findings in Phase 3 parity plan |
| job-f226c42e | agy | 2026-12-09 | E | 1 | 0 | 3 | e5beaea5 fix: # [Maintainer Triage] STALL_GH_WRITE_UNVERIFIED: rec (jo |
| job-f557d1e4 | agy | 2026-12-09 | E | 3 | 0 | 2 | b9f197d9 docs: repair merged devlog section boundaries |
| job-f810b166 | codex | 2026-12-09 | E | 1 | 0 | 2 | 792e3cb6 docs: devlog for 2026-12-09 PR sweep (31 merged, 24 closed) |
| job-feec7415 | grok | 2026-12-09 | E | 5 | 0 | 110 | b1e1d9cb fix: QA review of PR #5340 at its current head. Do NOT me (jo |
| job-2832b175 | - | 2026-12-10 | E | 0 | 0 | 0 |  |
| job-6b8ea366 | claude | 2026-12-10 | E | 1 | 0 | 5 | 63f050f1 fix: Reassessment: Aligning the 5 Strategic Initiatives w (jo |
| job-8fdb0829 | claude | 2026-12-10 | E | 1 | 0 | 3 | 987e22ce fix: Roadmap v0.25.2: Model catalog recovery (job-4d5e57fd) |
| job-94989bbd | grok | 2026-12-10 | E | 2 | 0 | 3 | 8674f5bb docs: audited cohort and reconciled totals for 2026-12-09 swe |
| job-9f8ec939 | grok | 2026-12-10 | E | 1 | 0 | 3 | 987e22ce fix: Roadmap v0.25.2: Model catalog recovery (job-4d5e57fd) |
| job-a822cbd0 | codex | 2026-12-10 | E | 4 | 0 | 12 | 71accd50 test(exec): inherited GH tokens are stripped from interactive |
| job-f0658bbb | grok | 2026-12-10 | E | 1 | 0 | 5 | 63f050f1 fix: Reassessment: Aligning the 5 Strategic Initiatives w (jo |
| job-085b543f | claude | 2026-12-11 | E | 3 | 0 | 19 | 0e7a8086 fix: close persistent instruction drift review gaps |
| job-1a4d16d6 | codex | 2026-12-11 | E | 17 | 0 | 51 | 6b359402 fix(muse): anchor commit-msg trailer match, fix suite-branch  |
| job-255f1cd0 | codex | 2026-12-11 | E | 1 | 0 | 11 | 738efb20 fix: Trigger registry: pre-commit hook for instructions a (jo |
| job-2c5f9a71 | claude | 2026-12-11 | E | 1 | 0 | 7 | 34284ee0 perf(status): defer worktree inspection to audit |
| job-39edef9e | codex | 2026-12-11 | E | 3 | 0 | 8 | 76a2de20 test: remove stale worktree status probe coverage |
| job-403aefb0 | codex | 2026-12-11 | E | 2 | 0 | 14 | aaaed006 fix: persist instruction drift gate in pre-commit hook |
| job-4a444478 | codex | 2026-12-11 | E | 11 | 0 | 62 | af24e313 fix(muse): shadow-review must not shell out to gh or dispatch |
| job-8b39770c | codex | 2026-12-11 | E | 4 | 0 | 19 | 1b63a0b8 fix: migrate generated legacy pre-commit hook |
| job-93e032b5 | codex | 2026-12-11 | E | 3 | 0 | 8 | 4c0d5b7b test: remove stale worktree status probe coverage |
| job-9e0c5711 | codex | 2026-12-11 | E | 18 | 0 | 53 | 85b3fee3 fix(muse): commit-msg hook only honours the final trailer par |
| job-c157ebf2 | codex | 2026-12-11 | E | 3 | 0 | 19 | 0e7a8086 fix: close persistent instruction drift review gaps |
| job-ce5d7272 | grok | 2026-12-11 | E | 3 | 0 | 8 | 4c0d5b7b test: remove stale worktree status probe coverage |
| job-d4e26ec0 | codex | 2026-12-11 | E | 17 | 0 | 53 | 67e1e737 fix(muse): harden shadow-review verdict parsing, false-approv |
| job-e6ee5abb | claude | 2026-12-11 | E | 4 | 0 | 19 | 1b63a0b8 fix: migrate generated legacy pre-commit hook |
| job-ec97df23 | claude | 2026-12-11 | E | 2 | 0 | 14 | aaaed006 fix: persist instruction drift gate in pre-commit hook |
| job-fd6a4a3d | codex | 2026-12-11 | E | 11 | 0 | 62 | af24e313 fix(muse): shadow-review must not shell out to gh or dispatch |
| job-ff8f76e8 | codex | 2026-12-11 | E | 18 | 0 | 52 | 35150cd2 fix(muse): shadow-only review block is independent of cross-h |
| docs+muse-shadow-review-run-spec | - | 2026-12-12 | E | 4 | 0 | 105 | 9a790005 docs(spec,plan): park shadow-review run; add onboarding gener |
| job-050f07d2 | grok | 2026-12-12 | E | 1 | 0 | 11 | 443339c1 fix: validate release tags and paginate releases |
| job-1a868d20 | muse | 2026-12-12 | E | 1 | 0 | 8 | 9d5d1915 fix(cost): backfill cost-audit tables via m0045 migration (gh |
| job-252bca77 | claude | 2026-12-12 | E | 2 | 0 | 17 | e0dfd417 fix: harden paginated release reconciliation |
| job-279b58de | - | 2026-12-12 | E | 1 | 0 | 9 | 84b5b1b0 fix(db): create cost-audit tables on pre-existing DBs (m0045, |
| job-3ceb1707 | claude | 2026-12-12 | E | 1 | 0 | 11 | 443339c1 fix: validate release tags and paginate releases |
| job-4a5b31b6 | muse | 2026-12-12 | E | 1 | 0 | 8 | 8d345b1e fix(muse): backfill cost-audit tables via m0045 migration (gh |
| job-4b5526f3 | grok | 2026-12-12 | E | 5 | 0 | 20 | 3977d369 Merge origin/main into PR branch |
| job-5b70168d | claude | 2026-12-12 | E | 1 | 0 | 11 | 9819bb3f fix(release): commit metadata before publishing tag |
| job-6462846b | codex | 2026-12-12 | E | 5 | 0 | 20 | 3977d369 Merge origin/main into PR branch |
| job-68d47a05 | codex | 2026-12-12 | E | 2 | 0 | 13 | 83437d95 fix(release): gate publication on release commit |
| job-6ffe99cf | muse | 2026-12-12 | E | 1 | 0 | 11 | 5aa4fbe1 fix(db): create cost-audit tables on pre-existing DBs (m0045, |
| job-728911e8 | codex | 2026-12-12 | E | 7 | 0 | 44 | 3c1485f0 docs(spec): round-3 qa fixes (decision addendum, protected-wo |
| job-7bf45ec6 | codex | 2026-12-12 | E | 3 | 0 | 40 | 5f054d5e docs(spec): record approval and tunability requirement |
| job-85e000d7 | - | 2026-12-12 | E | 5 | 0 | 29 | 166141c4 docs: add TPM release execution schedule |
| job-87ffdb7b | grok | 2026-12-12 | E | 9 | 0 | 46 | ce590365 Merge origin/main |
| job-887991ff | grok | 2026-12-12 | E | 11 | 0 | 47 | 9fe2a1cf docs(spec): round-6 qa fixes (preserve job diagnostics before |
| job-a1dcf20e | muse | 2026-12-12 | E | 1 | 0 | 4 | 3dedb5f5 test: add unit tests for synlynk/git_ref_lock |
| job-a58df00d | codex | 2026-12-12 | E | 10 | 0 | 46 | b870af0c docs(spec): fix reversed ancestry check in 3.1 merged-PR remo |
| job-a802f0ce | grok | 2026-12-12 | E | 5 | 0 | 42 | 7fecd8d3 Merge origin/main |
| job-dd41beb3 | codex | 2026-12-12 | E | 2 | 0 | 17 | e0dfd417 fix: harden paginated release reconciliation |
| job-e08d2451 | claude | 2026-12-12 | E | 1 | 0 | 1 | e56643aa fix(ftue): capture user goal in roadmap.md during new project |
| job-f3c005b5 | grok | 2026-12-12 | E | 6 | 0 | 42 | 797f5bd3 docs(spec): resolve round-2 qa review (removal rule, branch p |
| job-43790477 | claude | 2026-12-13 | E | 2 | 0 | 2 | 51464ad1 test: restore release workflow test diagnostics |
| job-bd36ea4a | claude | 2026-12-13 | E | 1 | 0 | 6 | 0ef91196 fix: Fix gh:#5694 (read the issue body first: synlynk gh (job |
| job-f960241f | claude | 2026-12-13 | E | 2 | 0 | 13 | 83437d95 fix(release): gate publication on release commit |
| job-ffed161a | codex | 2026-12-13 | E | 2 | 0 | 2 | 51464ad1 test: restore release workflow test diagnostics |
| synlynk-team-edition-agenda | - | 2026-12-13 | E | 1 | 0 | 6 | 8d5e739b docs: capture Team Edition pre-brainstorm agenda |
| job-1a59cea8 | claude | 2026-12-14 | E | 1 | 0 | 49 | 736e1840 docs(decisions): record Muse shadow-guard decide panel and PR |
| job-2369bc45 | claude | 2026-12-14 | E | 1 | 0 | 49 | 736e1840 docs(decisions): record Muse shadow-guard decide panel and PR |
| job-702fc022 | claude | 2026-12-14 | E | 5 | 0 | 72 | 7c0bd68e docs(muse): revise activation spec per qa review |
| job-8a7011b2 | claude | 2026-12-14 | E | 5 | 0 | 72 | 7c0bd68e docs(muse): revise activation spec per qa review |
| synlynk-infra-ephemeral-worker-agenda | - | 2026-12-14 | E | 1 | 0 | 4 | 3b2d374c docs: capture Infra Agent ephemeral worker agenda |
| checkout | - | 2026-12-15 | E | 3 | 0 | 6 | 8a2983d7 Merge branch 'main' into dispatch/agy/job-fd34072a |
| job-27b0c3fc | agy | 2026-12-15 | E | 2 | 0 | 17 | d0a661f1 docs(blog): add v0.41.0 milestone retrospective and index ent |
| job-39775463 | codex | 2026-12-15 | E | 4 | 0 | 72 | 6f12fc26 refactor: extract release publication machinery |
| job-7461c953 | agy | 2026-12-15 | E | 1 | 0 | 2 | 172ad87f chore(release): renumber v0.40.1 collateral to v0.41.0 |
| job-7621aef8 | claude | 2026-12-15 | E | 5 | 0 | 72 | 7c0bd68e docs(muse): revise activation spec per qa review |
| job-a09e2d46 | agy | 2026-12-15 | E | 4 | 0 | 18 | bb04ebbd docs(release): clarify v0.41.0 release-pipeline status in CHA |
| job-b3ca5afc | claude | 2026-12-15 | E | 2 | 0 | 51 | acf60f61 docs(muse): correct shadow-guard decision record per qa revie |
| job-d05bc259 | codex | 2026-12-15 | E | 3 | 0 | 50 | 8bcfa96b fix(release): address publication hardening review |
| job-037a25c4 | - | 2026-12-16 | E | 0 | 0 | 0 |  |
| job-04e73107 | - | 2026-12-16 | E | 0 | 0 | 0 |  |
| synlynk-pr5905.7kMpHa | - | 2026-12-16 | E | 0 | 0 | 0 |  |
