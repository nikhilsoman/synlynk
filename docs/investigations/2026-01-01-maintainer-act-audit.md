# MAINTAINER act audit

GA T12, first step. Snapshot taken 2026-12-31 18:51 UTC. Main was `bf8d1eedd94232457a4c4d6cadc1de61ce3d917c`, verified via `git ls-remote --heads origin`. This report records candidates for owner review. Remote branch deletion and worktree removal require separate owner approval.

## 1. Merged branches

Compared 1144 local branches and 298 live remote branches against 2711 PR records from `gh pr list --state all`. PRs were correlated by same-repository branch name or exact head commit. A branch qualifies as safe when a merged PR is associated and its current tip is an ancestor of live main (from `git rev-list`) or exactly matches a PR head merged into main, including squash merges. Open PRs, checked-out local branches, integration branches and release or archive refs are held. A branch name match alone does not establish that its current tip landed.

Local remote-tracking refs are a cache. 91 cached origin refs have no counterpart in the live branch inventory and are excluded from remote deletion candidates.

### Safe to prune (154)

| Scope | Branch | Tip | Evidence |
| --- | --- | --- | --- |
| Local | `chore/add-bs5-bs6-brainstorms` | 168b4a905d48 | #66 MERGED (exact head); exact PR head merged into main |
| Local | `chore/agent-github-identity-design` | 220ddf03d750 | #517 MERGED (exact head); exact PR head merged into main |
| Local | `chore/agy-gemini-md-handoff` | 1fb3a047ab84 | #61 MERGED (exact head); exact PR head merged into main |
| Local | `chore/archive-abandoned-sops-prs` | c19be59a1aff | #732 MERGED (exact head); exact PR head merged into main |
| Local | `chore/archive-stale-branch-docs` | 04eab52d284f | #444 MERGED (exact head); exact PR head merged into main |
| Local | `chore/backfill-state-db-tracking` | f3f3f31b5b46 | #175 MERGED (exact head); exact PR head merged into main |
| Local | `chore/blog-pr328-live-command-selftest` | ce10bfa554b3 | #335 MERGED (exact head); exact PR head merged into main |
| Local | `chore/brainstorm-imperatives-design` | ea80fa5ac1ed | #35 MERGED (exact head); exact PR head merged into main |
| Local | `chore/devlog-2026-08-09-journey-map-verification` | fa3478717ce3 | #837 MERGED (exact head); exact PR head merged into main |
| Local | `chore/devlog-848-853-closeout` | aaff0568f4f0 | #856 MERGED (exact head); exact PR head merged into main |
| Local | `chore/devlog-blog-846-847-closeout` | 45f4fb83bb0f | #852 MERGED (exact head); exact PR head merged into main |
| Local | `chore/devlog-costs-issue202-2026-07-25` | e93f93824cc1 | #523 CLOSED (exact head), #522 CLOSED (exact head), #520 MERGED (exact head); exact PR head merged into main |
| Local | `chore/fix-524-token-redaction` | 11476a4eb066 | #535 MERGED (exact head); exact PR head merged into main |
| Local | `chore/governs-event-contract-extension-design` | 28f8124a6ba4 | #922 MERGED (exact head); exact PR head merged into main |
| Local | `chore/identity-slug-override` | dfd273fda1af | #909 CLOSED (exact head), #908 MERGED (exact head); exact PR head merged into main |
| Local | `chore/init-remodularization-design` | 7be107ee8ddb | #179 MERGED (exact head); exact PR head merged into main |
| Local | `chore/init-remodularization-pass2` | 0f21b9bdf995 | #180 MERGED (exact head); exact PR head merged into main |
| Local | `chore/live-command-selftest-design` | 5e94632026a4 | #328 MERGED (exact head); exact PR head merged into main |
| Local | `chore/quickstart-guides` | 5627fdd2d2c3 | #40 MERGED (exact head); exact PR head merged into main |
| Local | `chore/quota-aware-dispatch-reservation-design` | c35298366eba | #823 CLOSED (exact head), #821 CLOSED (exact head), #816 MERGED (exact head); exact PR head merged into main |
| Local | `chore/recover-uncommitted-root-docs` | f2ec6ad3a2e9 | #447 MERGED (exact head); exact PR head merged into main |
| Local | `chore/regenerate-sop-capability-allocation` | 6322cb0545af | #593 CLOSED (exact head), #592 MERGED (exact head); exact PR head merged into main |
| Local | `chore/release-announcement-agenda` | 914fe91ffd8b | #172 MERGED (exact head); exact PR head merged into main |
| Local | `chore/roadmap-accuracy-fixes` | d67e54d495d6 | #178 MERGED (exact head); exact PR head merged into main |
| Local | `chore/roadmap-job-lifecycle-part2` | 435f714ff1af | #203 MERGED (exact head); exact PR head merged into main |
| Local | `chore/roadmap-v0.12.0-shipped` | ebb8520b567d | #267 MERGED (exact head); exact PR head merged into main |
| Local | `chore/session-devlog-2026-07-11-12` | 94d81d03afb6 | #166 MERGED (exact head); exact PR head merged into main |
| Local | `chore/v0.12.0-docs-onboarding-refresh` | ac5b3ee6ff0a | #274 MERGED (exact head); exact PR head merged into main |
| Local | `chore/v0.2.2-version-bump` | 5a2ff81bd57f | #24 MERGED (exact head); exact PR head merged into main |
| Local | `chore/v0.9.7-release` | bc8b264aaee5 | #65 MERGED (exact head); exact PR head merged into main |
| Local | `chore/v010-readme` | 4d07076c17eb | #92 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-107d5c96` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-30a7a06c` | 86899966562c | #5136 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-3556725c` | fb0d50b03c41 | #5140 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-3f348b12` | 2243381f97f2 | #5957 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-5cc75c16` | 544e00944e0c | #5132 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-60e2dd7f` | 718823d123a3 | #2628 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-61c25ef3` | 16a9d8053d47 | #5765 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-6c3f4585` | 9213d7403a13 | #5134 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-a922265c` | 8e8782e5130a | #5135 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-b86752b3` | 0ff76d3c5d22 | #5133 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-c58825ce` | 8a7e1373b3df | #5784 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-c8df0392` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-cce18267` | bceed3a6849d | #5663 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-d6139689` | dc1358ae8b25 | #5254 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-e118f0c5` | 8375a219e440 | #5137 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-f0e30bdd` | 544e00944e0c | #5132 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-f4031a67` | 22591fb69df7 | #5138 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-fe01c314` | 544e00944e0c | #5132 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-fedf1c9e` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/agy/job-ff0c45ca` | a3490a457bc0 | #5139 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-12e3c4b7` | 60b0866bda50 | #5721 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-1d38ebd7` | d3ee7bf67f28 | #5718 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-2b27ed8c` | 462f159f6ca5 | #5331 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-413fadd6` | bb30090eb432 | #5478 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-418f1365` | d3ee7bf67f28 | #5718 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-4c1c37a3` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-caf7ed23` | d3ee7bf67f28 | #5718 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/claude/job-dd1ba0bd` | 053615bebd28 | #5717 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-0360446b` | 0dfb2413ade6 | #2548 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-1688d5d5` | 0dfb2413ade6 | #2548 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-1850c19e` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-1fbd88d3` | bceed3a6849d | #5663 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-20241664` | 119e0b781a56 | #2544 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-25a4dd6c` | 9411e9475aff | #5878 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-26eed785` | 1953c72756bc | #6125 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-28c5adda` | f3af26cb34f0 | #6128 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-2a99e157` | 4be1684c6ed7 | #6126 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-313a5d82` | 119e0b781a56 | #2544 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-342b8960` | 5e68e55cae90 | #2538 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-375515cf` | 1953c72756bc | #6125 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-4be312b9` | 0fbe1f5ff68f | #5124 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-6316bd18` | 5e68e55cae90 | #2538 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-740a6b15` | bb30090eb432 | #5478 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-7c8c76ef` | 544e00944e0c | #5132 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-7ecd0395` | 97273ce76f89 | #5190 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-884ae9fe` | 544e00944e0c | #5132 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-91f25246` | f5e054a0ff8f | #2546 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-a5924932` | 119e0b781a56 | #2544 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-b3ef93c5` | 0dfb2413ade6 | #2548 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-c1be1c5e` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-c4f2c2fa` | 462f159f6ca5 | #5331 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-d1796211` | 5e68e55cae90 | #2538 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/codex/job-e83f4c5c` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/grok/job-102a0593` | 0eae369017f5 | #6018 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/grok/job-3f8f543c` | 53c46e1b985a | #6288 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/grok/job-b2fa5060` | e03762dedb28 | #2642 MERGED (exact head); exact PR head merged into main |
| Local | `dispatch/grok/job-ea53f9c0` | ef00e7ba35da | #6007 CLOSED (exact head), #6005 MERGED (exact head); exact PR head merged into main |
| Local | `docs/blog-posts-pr584-588-589-591-592` | 163452852779 | #595 CLOSED (exact head), #594 MERGED (exact head); exact PR head merged into main |
| Local | `docs/link-governs-lifecycle-goal` | 09449478f122 | #499 CLOSED (exact head), #494 MERGED (exact head); exact PR head merged into main |
| Local | `docs/session-cost-log` | 0f1a54df0678 | #315 MERGED (exact head); exact PR head merged into main |
| Local | `docs/task3-cost-log` | fcad17615739 | #318 CLOSED (exact head), #317 MERGED (exact head); exact PR head merged into main |
| Local | `docs/ux-1.0-field-trial-blog-post` | 38673bb2d660 | #831 MERGED (exact head); exact PR head merged into main |
| Local | `docs/v010-blog-post` | c35b12a0a1ac | #103 MERGED (exact head); exact PR head merged into main |
| Local | `feat/bs12a-roles` | 60bbb44606d0 | #95 MERGED (exact head); exact PR head merged into main |
| Local | `feat/bs18-migrate` | d5a8cfdfed95 | #90 MERGED (exact head); exact PR head merged into main |
| Local | `feat/bs20-deep-scan` | 537c69f67e0d | #96 MERGED (exact head); exact PR head merged into main |
| Local | `feat/bs5-website-redesign` | 434016213bef | #78 MERGED (exact head); exact PR head merged into main |
| Local | `feat/codex/label-eval-verifier` | 9c4726e52420 | #6185 MERGED; ancestor of live main |
| Local | `feat/extract-cli-db` | 305b9d8cdfbb | #100 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v0.2.0-redesign` | e65111afe29a | #1 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v0.7.0-static-scan-quality` | 79e48e461251 | #49 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v0.8.0-support-engineer-agent` | 4c4e98d48d51 | #52 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v0.9.7-grok-agent-support` | 163b58cb7309 | #64 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v010-jobsummary` | dbf64ffa1a10 | #97 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v010-packaging` | 8e757d44e953 | #91 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v010-release` | 03917106a161 | #98 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v010-status` | 239d9a1a655f | #99 MERGED (exact head); exact PR head merged into main |
| Local | `feat/v050-capability-engine` | c8193e2be39f | #41 MERGED (exact head); exact PR head merged into main |
| Local | `feat/vizor-goals-panel` | 9773d3848b26 | #153 MERGED (exact head); exact PR head merged into main |
| Local | `fix/910-identity-init-resume-confirm` | a5bd8a94d2fb | #913 CLOSED (exact head), #912 MERGED (exact head); exact PR head merged into main |
| Local | `fix/codex/6211-release-publish-worktree` | b7a2004150e3 | #6212 MERGED; ancestor of live main |
| Local | `fix/codex/pr-2518-readme` | 17dadb8844bb | #2518 MERGED (exact head); exact PR head merged into main |
| Local | `fix/codex/pr2514-readme-count` | 4f2e4258ed9a | #2516 CLOSED (exact head), #2514 MERGED (exact head); exact PR head merged into main |
| Local | `fix/doctor-tc4-flag-only-verbs` | a93257d419ca | #123 MERGED (exact head); exact PR head merged into main |
| Local | `fix/gitignore-worktrees-530` | 74f455adebc2 | #533 MERGED (exact head); exact PR head merged into main |
| Local | `fix/hud-body-fstring-backslash` | 5b2314030961 | #124 MERGED (exact head); exact PR head merged into main |
| Local | `fix/issue-21-22-username-upgrade` | bdb9cfa44f30 | #23 MERGED (exact head); exact PR head merged into main |
| Local | `fix/quality-auto-normalization` | 9b66e5339bb2 | #44 MERGED (exact head); exact PR head merged into main |
| Local | `fix/story-5b86c353-dispatch-context-isolation` | 0395a254afdd | #67 MERGED (exact head); exact PR head merged into main |
| Local | `fix/viz-serve-421` | f26159709fe2 | #440 MERGED (exact head); exact PR head merged into main |
| Local | `pr-2274-review` | 912fdd5fbf65 | #2274 MERGED (exact head); exact PR head merged into main |
| Local | `pr-2518` | 17dadb8844bb | #2518 MERGED (exact head); exact PR head merged into main |
| Local | `pr-387-review` | 22fa0a7cee32 | #387 MERGED (exact head); exact PR head merged into main |
| Local | `pr-388-review` | a55809c115a0 | #388 MERGED (exact head); exact PR head merged into main |
| Local | `pr-399-review` | 3fcb8832924d | #399 MERGED (exact head); exact PR head merged into main |
| Local | `pr-5712` | c2f3e985414a | #5712 MERGED (exact head); exact PR head merged into main |
| Local | `pr-6349` | a5bf553e7957 | #6349 MERGED (exact head); exact PR head merged into main |
| Local | `pr-783-review` | 61cafe4e0ca9 | #785 CLOSED (exact head), #784 CLOSED (exact head), #783 MERGED (exact head); exact PR head merged into main |
| Local | `pr6407` | 3d20512bfc79 | #6407 MERGED (exact head); exact PR head merged into main |
| Local | `review-pr-6349` | a5bf553e7957 | #6349 MERGED (exact head); exact PR head merged into main |
| Local | `review/codex/job-eaf34d9b-pr-1899` | db73a44f8aa6 | #1899 MERGED (exact head); exact PR head merged into main |
| Local | `review/codex/pr-2459` | 21b4bf482061 | #2459 MERGED (exact head); exact PR head merged into main |
| Local | `review/codex/pr-2627` | e4a158b5ee74 | #2627 MERGED (exact head); exact PR head merged into main |
| Local | `review/pr-2326` | 0589971b4991 | #2326 MERGED (exact head); exact PR head merged into main |
| Local | `review/pr-5351` | db7be9d5dee9 | #5351 MERGED (exact head); exact PR head merged into main |
| Local | `work/job-9eaac851-fix2` | 261ba60eb204 | #6413 MERGED (exact head); exact PR head merged into main |
| Local | `work/quota-p0-r11` | 090c87e9af71 | #6404 MERGED (exact head); exact PR head merged into main |
| Local | `worktree-chore+synlynk-ux-1.0-spec` | e847af9b8a78 | #731 MERGED (exact head); exact PR head merged into main |
| Local | `worktree-feat+v0.3.0-multi-agent-foundation` | e1b6630928ce | #26 MERGED (exact head); exact PR head merged into main |
| Remote | `chore/backfill-api-equivalent-usd-382` | a55809c115a0 | #388 MERGED (exact head); exact PR head merged into main |
| Remote | `chore/gitattributes-project-docs-union` | ebb090df4b00 | #384 MERGED (exact head), #383 CLOSED (exact head); exact PR head merged into main |
| Remote | `dispatch/agy/job-bc155bc6` | 2d60ee9dc2ca | #5949 MERGED (exact head); exact PR head merged into main |
| Remote | `dispatch/codex/job-078869c5` | ef00e7ba35da | #6007 CLOSED (exact head), #6005 MERGED (exact head); exact PR head merged into main |
| Remote | `dispatch/codex/job-29c4ef51` | bb363bcf5b5a | #5755 MERGED (exact head); exact PR head merged into main |
| Remote | `dispatch/codex/job-6e476149` | 06bf68840a30 | #6099 CLOSED (exact head), #6098 MERGED (exact head); exact PR head merged into main |
| Remote | `dispatch/codex/job-c1be1c5e` | bbf37ccd45b9 | #2542 CLOSED (exact head), #2539 MERGED (exact head); exact PR head merged into main |
| Remote | `dispatch/codex/job-f3d404f2` | 67f548afbff1 | #2609 CLOSED (exact head), #2608 MERGED (exact head); exact PR head merged into main |
| Remote | `fix/codex/pr2514-readme-count` | 4f2e4258ed9a | #2516 CLOSED (exact head), #2514 MERGED (exact head); exact PR head merged into main |
| Remote | `fix/codex/release-gate-test-identity` | 700a23e4a1a6 | #5908 CLOSED (exact head), #5904 MERGED (exact head); exact PR head merged into main |
| Remote | `pr885-local` | 8b6132ecb665 | #886 CLOSED (exact head), #885 MERGED (exact head); exact PR head merged into main |
| Remote | `review-pr-1524` | 886ace8efdff | #1524 MERGED (exact head); exact PR head merged into main |
| Remote | `review/codex/pr-2627` | e4a158b5ee74 | #2627 MERGED (exact head); exact PR head merged into main |
| Remote | `tmp/pr-2513-resolve` | a55d570f7d96 | #2521 CLOSED (exact head), #2513 MERGED (exact head); exact PR head merged into main |
### Needs review (815)

| Scope | Branch | Tip | Evidence | Reason |
| --- | --- | --- | --- | --- |
| Local | `addirtest` | c1211bace917 | No matching PR in snapshot | Integration into main unverified |
| Local | `archive/stale-governs-worktree-local-history` | ddcf3772f4e8 | #963 CLOSED (exact head) | Integration into main unverified |
| Local | `chore/agy/v0.25.5-task1-checkpoint-and-docs` | 7b1288ced02f | #2607 MERGED | Integration into main unverified |
| Local | `chore/architecture-review-20261016` | 673dabc2f7cb | #2341 MERGED | Integration into main unverified |
| Local | `chore/blog-pr731-ux-1.0` | e83164bb587a | #746 MERGED | Integration into main unverified |
| Local | `chore/claude/cost-ledger-sync-20261029` | 999537a018d9 | #2657 CLOSED (exact head) | Integration into main unverified |
| Local | `chore/claude/harness-parity-phase3-mechanics-design` | bd020098c536 | #5340 CLOSED | Integration into main unverified |
| Local | `chore/claude/stable-roadmap-arc-phase-identity-spec` | 404265337027 | #5459 MERGED | Integration into main unverified |
| Local | `chore/claude/stable-roadmap-devlog-housekeeping` | 2bbae4259051 | #5460 MERGED | Integration into main unverified |
| Local | `chore/codex-worktree-git-refs-design` | d82be2eb7b1c | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/codex/local-pilot-prompt-contract` | e7933a4909f8 | #2408 CLOSED (exact head) | Integration into main unverified |
| Local | `chore/costs-archive-h12-preserve` | 12323a7c5103 | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/dispatch-help-agent-list-design` | 55bc466ad3de | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/harness-timeout-detection-design` | 568a2ee443e7 | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/identity-dev-role-validation` | 7c98b3a2698f | #512 CLOSED (exact head) | Integration into main unverified |
| Local | `chore/identity-dev-role-validation-2` | 59660252d5b3 | #513 CLOSED (exact head) | Integration into main unverified |
| Local | `chore/identity-dev-role-validation-3` | 32c000079d32 | #514 CLOSED (exact head) | Integration into main unverified |
| Local | `chore/issue-tracking-config-roadmap-story` | fa8c45eb6401 | #176 MERGED | Integration into main unverified |
| Local | `chore/modularise-init` | 41277a67f785 | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/phantom-pr-guard-1058` | 150b8bda10b7 | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/quota-awareness-p0-plan` | c47bf787f09b | #6404 MERGED | Integration into main unverified |
| Local | `chore/quota-awareness-p0-plan-c2d664e5` | ea1dcb8f598e | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/reconcile-local-working-tree` | a66269ec53b7 | No matching PR in snapshot | Integration into main unverified |
| Local | `chore/release-framework-spec` | d0cd037d7bd3 | #5661 CLOSED, #5650 MERGED | Integration into main unverified |
| Local | `chore/remove-legacy-website-archive` | 8104918f9863 | #177 MERGED | Integration into main unverified |
| Local | `chore/session-devlog-costs-2026-07-26` | 93fc66be1c1e | #538 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-01834092` | 5e92907c8b28 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-028962e6` | 711b9c69794c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-04759e00` | fecb180a4f01 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-06554589` | 2e77d34da9b1 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-07c550a3` | 6aba2acc54c0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-08445292` | 07d118b02c51 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-0e7562cc` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-0e80dedc` | 7c6ae125fac0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-1006493b` | 6e26d31e0be1 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-168d009c` | ca008208dc44 | #5664 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-1692cbed` | 6200760c2b69 | #2489 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-1bc16492` | 871f259936e9 | #5781 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-1fa967ee` | 7fc2b47b4b76 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-219b50e5` | e0e753e183be | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-23a178dc` | ad7a354131ac | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-254e0903` | a895d40ff35b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-2667e96f` | 3a4e2b161893 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-26d3dc1a` | 914386082958 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-30337d46` | 6afa44d86cee | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-30a85b16` | 39172e411eee | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-32db309a` | 22d333c8a401 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3663d73b` | 2d3e2531a67f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-36695c3b` | aa89f873abf3 | #2444 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-37b8de38` | 20e847f50d70 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3ad2f6c0` | fad061b22c89 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3bb7b592` | 92bff2f360b6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3d1c38f0` | 7c71abb9f4f7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3da0e9ff` | cac8aa3ba11e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3e38ba21` | cb16dffcb249 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-3ee659a3` | 02c8cf70c163 | #5336 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-3f4f0495` | 36199ef0c66e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-42fe12aa` | 07a6fc5c57bb | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-4352520d` | d7174d373080 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-437fd5a9` | 807a7361e5a2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-52fed65c` | 6f3ebee4ff6c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-58552fcc` | 6a8867c34d32 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-5adb071a` | d0de9fa98e98 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-5c6bde4e` | 12c4c3d57e5a | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-5da7fb92` | ed5caeab962f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-681b9803` | cb8c31460195 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-6d04299c` | 1df6c6386ff7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-6d11704d` | 5e4ceca7605a | #5812 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-6eecf6c5` | e5beaea5a7c6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-718ae6c7` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-75c32e92` | 45ba6b25aac9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-82539b5b` | 3802883d33f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-85262ce9` | 6256c82523df | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-87a9f508` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-8840a326` | fd4825a4352b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-8a2ab025` | c3151f913199 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-8dfa14b3` | 3edde42bd4ab | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-9047496c` | 738efb200214 | #5770 MERGED | Integration into main unverified |
| Local | `dispatch/agy/job-9067740c` | 71a7c172b7f8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-942aa7a9` | 0561cae4eaef | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-98b28c95` | 3340ad58ad27 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-9b3da0b4` | 613aa8b79a60 | #5780 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-9df19548` | 404265337027 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-9ee8952e` | 14dd3ddca9f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-a30f443d` | 41c71b6ac14e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-a88ad867` | 2f8fc792f544 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-a900e731` | ccb3773821ad | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-aa1da4bd` | 5cb4122b5a95 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-ab1c83cd` | 0ec64cf49436 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-ab45298f` | fe981dec3b3c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-b6a3ba1a` | 7fae03665c25 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-b6a6e150` | 36199ef0c66e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-b90b1cd6` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-b967a287` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-ba170a04` | 8022f3791f6c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-bda054d4` | c5b812ad2fa8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-be7b1d65` | 4df02aaa4d8d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-c2335277` | f7d44c26f2d7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-c3a60bca` | cffafa458a52 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-c9ebb888` | ed5caeab962f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-ce56ed7f` | 60b535d01201 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-d105ed76` | 5cb4122b5a95 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-d1e2a2db` | 3b27298618d7 | #5968 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/agy/job-d72edecd` | a18aab730d7d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-d78b7ed9` | 6d31412544b8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-db388b13` | 5a23ce1114f3 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-db3b7b28` | 68bd2ccb2728 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-db3df138` | f0caea0e7d47 | #2517 MERGED | Integration into main unverified |
| Local | `dispatch/agy/job-ddf0906d` | 58aaba2a681d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-de712146` | ab745190e0ab | #5769 MERGED | Integration into main unverified |
| Local | `dispatch/agy/job-deb1ffaa` | 012f5472c166 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e1115e94` | 404265337027 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e1750481` | fc37efb28dba | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e1dae5e7` | fa059597df5d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e1e273fc` | 40207068e933 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e4672387` | e69a142299b0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e5300789` | 35864f4f716c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e73cfa2d` | b83376095544 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-e94d68e3` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-ee53d860` | 8a97f3172cd0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-eefbee0c` | 466ac50f2189 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f0cc186b` | dad9de45f51c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f1644e2e` | d68998e1b013 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f1787e97` | 44e566132039 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f2eca65d` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f4ab2d70` | dd41d6c5ec4b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f6132fdb` | 61d16d15a6ae | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f61b80f4` | 0561cae4eaef | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-f63146ad` | 7a79f8e09bf1 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-fcfe96a2` | 0553b2e44213 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/job-fd44068f` | f7436279dcad | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/agy/test-dummy-123` | 44e566132039 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-0052dd56` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-03d20d1a` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-03f8bcc5` | 61da5d67f6e2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-05c2771c` | 0912eb4249e8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-0654c92d` | 2eef64f313d0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-088ea0e3` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-0f038919` | 26ad3c7de7c6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-0fd79fde` | efc26933303d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-1236bf22` | 0912eb4249e8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-12cf7cec` | c98859c93f08 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-15d38db8` | bf384c87ffc8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-1c5e360f` | c5d5bc806b61 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-1cf0b5d6` | 3d76edace882 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-1dc588d7` | eaec199a6699 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-20659931` | 7c1edd3327f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-2088990a` | 2b0ceac65d4d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-248af03b` | 0fb2d0f4fe7c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-25275d63` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-267c7aeb` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-2ebeb6bb` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-2eee9597` | 27ad017468da | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-3379cb57` | efc26933303d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-347acb17` | f006550c6be4 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-37653c23` | f47db61da712 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-37e36249` | a0091e85eb82 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-387bcd2c` | a5f457ab6aa7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-39c15263` | 332522d23f4c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-3a5b20e8` | d6d922c399d9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-3bb351b0` | f006550c6be4 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-3dba7b80` | c7aea30da36c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-3e5a9356` | 51dc27244c40 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-3e9aba40` | 6c34d6ace3f0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-406b8db2` | f8a8ccc78e2c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-447ce753` | fc6a30beef49 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-451731ab` | 7c1edd3327f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-47262e0a` | efc26933303d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-482bbbaa` | 7b049dbfde3b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-509dbee6` | c0d31684ff16 | #6022 MERGED | Integration into main unverified |
| Local | `dispatch/claude/job-51c53798` | fad061b22c89 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-565cfe42` | 51dc27244c40 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-56b0fef8` | 6466c9f7b837 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-5dcc13a2` | fd1968665cdd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-5df22dc0` | 8d71aa97d8c7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-5e921f37` | 1b934c289c57 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-5f1c1294` | c5ae67d10f47 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-63684354` | 4cc3ddc99c01 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-6a74b3dc` | 6c34d6ace3f0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-6b37e3ba` | fd1968665cdd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-6b6385f5` | 41b96a5589c5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-6bc666c5` | e31037333aff | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-6ef62591` | b1e8c04add54 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-72b9524c` | 10216f88b6a0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-7bcb059b` | a7ffe3e42cf9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-824ed653` | 39c0b260f117 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-8536f1cd` | 36dc58c89dc6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-8b6dd28b` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-8fd683b7` | 6e26d31e0be1 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-9072f59f` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-95a05b03` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-975b4eff` | 56d6d3373a08 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-97d499f2` | 76ac0ebd69a7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-9cee9428` | cfb2c95619d6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-9d9540a7` | 8489d6554992 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-9f3bada1` | a9996cde98a1 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-a2963dea` | 7c1edd3327f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-a56c86d2` | d57cfb9ab0ac | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-b0708794` | eaec199a6699 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-b241817c` | 7a9100e06263 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-b6e84afa` | ed5caeab962f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-b7536d67` | 8bac86cd73a9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-baee82a6` | a979922d1405 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-bb6d735f` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-bc81ff9e` | 08b74d93bd79 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c0ba84b5` | 7c1edd3327f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c1ac9f0f` | 9a36afcfd8fe | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c2d6d349` | c144962139d8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c3a3d928` | 10216f88b6a0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c5d685d2` | fa897ca00db9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c7fa3eb9` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-c879f6c3` | 85c0b14e1a77 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-ce6e043c` | b97f9c650cae | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-cecf570b` | a5f457ab6aa7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-dd077675` | fd1968665cdd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-dfbf741d` | 50a3d99759d5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-e0008fea` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-e1abdf9c` | 8489d6554992 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-e47f2489` | 09e8883cfc98 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-e6ab3ad4` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-e7d98485` | c5ae67d10f47 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-e8d5c810` | c5d5bc806b61 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-ec336e3a` | 36199ef0c66e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-ecfed7be` | 339b86aafd81 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-efa4cf8f` | 306c986bc899 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f36262e5` | f47db61da712 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f574f416` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f63380c4` | c5b812ad2fa8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f7a04266` | 9ca9af35f3bd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f7c91fae` | c5d5bc806b61 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f7f603af` | 9043d37b5adb | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f809c4f3` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-f8af1b72` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-fabd9b8a` | 5bb07b0fc8e2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-fc38d6de` | c98859c93f08 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-fc46e232` | 4cc3ddc99c01 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-fda83bab` | 9d1e2bc93cc3 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/claude/job-fedd1890` | ed5caeab962f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/djob-41165038` | fbcf0cf4fd84 | #2367 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/djob-b585693d` | 2d3e2531a67f | #2369 MERGED | Integration into main unverified |
| Local | `dispatch/codex/djob-d4921162` | c02abe39734a | #2357 MERGED | Integration into main unverified |
| Local | `dispatch/codex/djob-db5c705c` | fa897ca00db9 | #2368 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-02a4ca5d` | aed5d08c4143 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-04d8e2b4` | 356d3c71afc3 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-05064334` | 33dec333810e | #5686 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-07c8bf76` | 6f3879859ee0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-0a47fe62` | 970feeee69d3 | #5671 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-0a865302` | 91a6ab7dc824 | #5407 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-0aa04286` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-0cb859ab` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-0e17f62c` | fad061b22c89 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-0e742728` | 4506ed80af03 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-0f138e47` | 8a599a5063e6 | #2338 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-0fa40cbb` | 2cc1781d040b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-116135ad` | 332522d23f4c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-1362779e` | ccb3773821ad | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-13ec6df0` | d58adbccf79f | #5497 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-140de95d` | 573032e96049 | #6187 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-149b026e` | 3802883d33f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-156b53d8` | f0caea0e7d47 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-166057ef` | 6466c9f7b837 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-168982d1` | 149b362ef7d1 | #6047 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-183f9c1f` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-19299866` | d7174d373080 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-1b349942` | babf102f86ad | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-1b4d049c` | 1e6e0ef579b0 | #6003 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-1b841563` | 871f259936e9 | #5781 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-1e3faee1` | 889fa9abac48 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-1e695bf2` | e8b31ad7b86f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-1ec76bf1` | f4607eee4478 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-1f5823b5` | ae3b2bbf1dfc | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-201fe202` | a10ee070be31 | #5399 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-22503059` | 35864f4f716c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-257809a3` | 4afcaa9d45ff | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-25cd75cb` | ba663b8af4dd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-26762d74` | 71a7c172b7f8 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-26aca353` | 3b36082b772b | #5688 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-28e45b55` | db99dd8d36fe | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-2b26f974` | da89ab16ee0e | #5672 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-2e2bae79` | 955b4d02382f | #5396 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-34996b02` | c6cf48fe1d17 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-35a8f40c` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-35b85959` | a18aab730d7d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-3bf46478` | fd4825a4352b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-3c99824a` | dad9de45f51c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-3d4a0034` | 80574c802a93 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-3f038a69` | 0561cae4eaef | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-3f2d5b12` | ab073ff8a7b0 | #5682 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-3ff22e4b` | 13aba21f6d4e | #5397 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-40c83a28` | cc564955f406 | #5402 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-428439f0` | 440efbdd746d | #6067 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-430565dd` | 60512e07603e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-444cb7e3` | ba1cd9a2e6e2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-4549f7ee` | 404265337027 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-46c53e52` | c6cf48fe1d17 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-4997a278` | c02e43eb4e84 | #5673 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-49cf97f2` | 664c218cce3f | #5403 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-4d5e57fd` | 987e22ce7462 | #5677 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-4df8e186` | 7c6ae125fac0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-509ec41e` | ad7a354131ac | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-5278101f` | 11fe3638027b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-56de6f73` | b3d214fc24bb | #5779 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-5898aa4b` | 6f3879859ee0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-5a66ccd0` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-5b71e0f2` | f6ab7277cfb7 | #5429 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-5d5e962a` | 64c13e626928 | #5398 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-6017794a` | 9537f270757e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6255be53` | 6f3ebee4ff6c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-62871091` | 22594951f5ec | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6407013a` | a9996cde98a1 | #5670 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-6674031f` | 613aa8b79a60 | #5780 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-66860338` | aa38426f7289 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-674886f5` | 6200760c2b69 | #2489 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-6867a847` | 41b96a5589c5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6890f25b` | 8ebe543aebb2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-69752c2f` | e3f9fcaf8dbd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-69c59d19` | 91f8f1d4a474 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6ba423c0` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6cf25305` | 8e6ce04041f9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6d20697f` | 9765bd4c3809 | #5664 CLOSED | Integration into main unverified |
| Local | `dispatch/codex/job-6e960215` | 9a4e1f6794d9 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-6ebf21be` | 6df3315f03fd | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-70792f71` | c5d5bc806b61 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-70cf9653` | 56bad4042e98 | #5400 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-75e9ea59` | fa14193b907d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-78a3eada` | 61da5d67f6e2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-7a8aeddf` | d20fc1c77da7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-7bc45bb4` | fc765c0b7724 | #5773 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-7dd5ed78` | a946e0a5b358 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-7eee4dcc` | 39172e411eee | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-85ba3531` | de7c40c1b2f7 | #2523 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-87e3d0db` | d7ea4269726f | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-8a961276` | 82876ca9b84a | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-8d8bb2b3` | def4c457728d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-8e12e86f` | 380565f8c3e3 | #5771 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-8ff899af` | e50e99931cee | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-8ffb3ae6` | 16757923a80c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-9261fc25` | edba75ffd7bf | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-96cb77c4` | e5beaea5a7c6 | #5689 CLOSED | Integration into main unverified |
| Local | `dispatch/codex/job-97fbeb51` | 9de924775e12 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-9b9daabe` | dd80a0f15616 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-9d284d69` | 6ce83ab0e14e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-9fe46efd` | 2a3439229e75 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a0233097` | 285ba3756926 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a12726fe` | 1e3e0e8bc509 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a17ab40a` | 4e850894d16d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a35c6024` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a67edc6a` | d04ef4ceb96b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a69f66ec` | 2b23b59bc514 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a7bf4b10` | dd41d6c5ec4b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-a902d2b5` | fae131b1045f | #5669 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-ab971ccc` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-acd3544f` | 45ba6b25aac9 | #5685 CLOSED | Integration into main unverified |
| Local | `dispatch/codex/job-afdc3a4c` | 3513d7bec96e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-b09fb4d4` | f7d44c26f2d7 | #5687 CLOSED | Integration into main unverified |
| Local | `dispatch/codex/job-b17e2a70` | 3edde42bd4ab | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-b3e12bd3` | 2e77d34da9b1 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-b8abb0ac` | 932cca82dfd6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-b8d83cca` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-bcb4bd73` | 3340ad58ad27 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-be599231` | 12c4c3d57e5a | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-bf67ac69` | 13d489d0d18e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c09ad576` | c95658c0fc5e | #5435 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-c17abc1e` | ab3930702a48 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c1c357f9` | cfb2c95619d6 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c4da0b33` | 34284ee0a783 | #5772 MERGED | Integration into main unverified |
| Local | `dispatch/codex/job-c51b68d5` | 474a279f875b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c52996ac` | 9bdc76d225a5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c54883de` | 43f01b9231db | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c5667d92` | fc172583cd36 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-c6e00b46` | c7aea30da36c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-cacaf349` | 07a6fc5c57bb | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-cb58d12f` | 75063ed57762 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-cd3d94eb` | 68bd2ccb2728 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-cd7d1db6` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-ce6b54c7` | db3c9aea8f75 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-cea0ef3d` | 74788b487be7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-ceaf0634` | ccfc13780ac5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-cfa5adb5` | e4db0cd78187 | #5405 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-cfcac64e` | 1b35b5a12e9b | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d21c6cd1` | a7cbdcbb8366 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d2487877` | 8d71aa97d8c7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d2b08989` | 6789d2b9d2fc | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d2c2ff52` | 5e4ceca7605a | #5812 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-d3f732c5` | ce056f6c86a5 | #5404 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-d3fda80c` | 3a4e2b161893 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d461ea3d` | c5d5bc806b61 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d70b81b6` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-d9a18139` | 012f5472c166 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-dca2ad62` | 5e1ab1136982 | #6379 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-de07e5c0` | 6a230b74ca97 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-deac3d8b` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-df708010` | 63f050f1a804 | #5679 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-df9361dd` | e572a70a833d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-e2e76b3d` | a5f457ab6aa7 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-e5557aab` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-ea744251` | ca008208dc44 | #5664 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-eb16108c` | 0613b5761985 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-f1a140f5` | 1996ac011cf6 | #6073 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/codex/job-f1c311cc` | e69a142299b0 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-f1d0d87c` | d68998e1b013 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-f2520f44` | 5cb4122b5a95 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-f255e4f9` | 41e60f181f14 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-f659c969` | 807a7361e5a2 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-f8f25243` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/codex/job-ffac7e52` | 914386082958 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-024fcc53` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-0bbfcbf3` | a912cca40768 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-0d190b81` | 1a5b913333e6 | #2519 CLOSED (exact head) | Integration into main unverified |
| Local | `dispatch/grok/job-179d60be` | 02e5e6d11d8d | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-437a0c85` | a912cca40768 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-5308d3dd` | a912cca40768 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-59504f6d` | 4c4002bf3f3c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-718d7371` | 22d333c8a401 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-7ddd3b18` | 82cd4e48e0b5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-885e2619` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-8e24ea85` | 404265337027 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-968fee43` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-a807c9a1` | bc644b4e34d5 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-ac1b10d8` | 3cbd246265a6 | #6023 MERGED | Integration into main unverified |
| Local | `dispatch/grok/job-ae3ddc9c` | a7cbdcbb8366 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-b69c975d` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-b7df03e4` | 285ba3756926 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-bba15d82` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-be23bcc5` | 4c4002bf3f3c | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-d429785f` | 3513d7bec96e | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-dde18a01` | 94bc72901052 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-e56f946f` | 81f1bf67e6c4 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/grok/job-eb3f71e0` | 4cc3ddc99c01 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/local/job-3e8e426d` | 15bfb6957c32 | No matching PR in snapshot | Integration into main unverified |
| Local | `dispatch/muse/job-d36f65ae` | f35128eef459 | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/book-pdf-puppeteer-pipeline` | ae6018bd26e2 | #1411 CLOSED (exact head) | Integration into main unverified |
| Local | `docs/claude/codex-home-conductor-gh-egress-spec` | cbdcbf02146a | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/claude/flip-v0.25.3-shipped` | fbac5d137fc9 | #2578 MERGED | Integration into main unverified |
| Local | `docs/claude/fold-2547-into-v0254` | 8a3a9100275e | #2580 MERGED | Integration into main unverified |
| Local | `docs/claude/tpm-daemon-autonomy-fix-design` | c2504083b4c2 | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/comms-fence-roadmap-devlog` | c8fb073557c5 | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/lifecycle-review-20260908` | 5f4c4c4c6567 | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/maintainer-hygiene-spec` | 24ae2303e59c | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/muse-activation-plan` | 8be078abb2ce | #5824 CLOSED (exact head) | Integration into main unverified |
| Local | `docs/muse-activation-spec` | 7c0bd68e8db4 | #5823 CLOSED (exact head) | Integration into main unverified |
| Local | `docs/muse-harness-parity-spec` | d95c6815764c | #5623 MERGED | Integration into main unverified |
| Local | `docs/r12-init-decomposition-spec` | a3db310a35a9 | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/retro-gil-priorities` | a5403e77e2cc | #6097 CLOSED | Integration into main unverified |
| Local | `docs/session-checkpoint-2026-12-18` | b506817bb976 | No matching PR in snapshot | Integration into main unverified |
| Local | `docs/smoke-validation-20260908` | 4e866449f83b | No matching PR in snapshot | Integration into main unverified |
| Local | `epic/muse-calibration` | fa69259bc6d0 | #6257 MERGED | Integration into main unverified |
| Local | `epic_v0415_local` | b4e1467c4490 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/agy/bs12-sop-prose` | 87a86804123a | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/agy/bs22-vizor-efficiency` | 0c60b21da974 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/agy/dev-preview-approved-roadmap` | 222cb2d48ada | #2400 MERGED | Integration into main unverified |
| Local | `feat/agy/vizor-nav-ia-restructure` | e395be22f90a | #1765 MERGED | Integration into main unverified |
| Local | `feat/agy/vizor-role-ops-panel-5630` | a010333040e2 | #5641 MERGED | Integration into main unverified |
| Local | `feat/bearings-card` | a912cca40768 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/bs17-wizard-b4-b5` | 52bc49bd5bea | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/bs19-t2-scan-fields` | a7f1eef94bf2 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/codex/c7-unattended-rebase` | 21a734e3e133 | #1628 MERGED | Integration into main unverified |
| Local | `feat/codex/c8-check-merge-path` | 87bcf4304ada | #1643 CLOSED (exact head), #1613 MERGED | Integration into main unverified |
| Local | `feat/codex/muse-selftests-2026-12-06` | 3279f162a73c | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/codex/pr-gate-broker` | 188aa741da18 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/codex/scope-guard-1963-local` | 43eca176e726 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/codex/sentinel-lifecycle-plan` | 76c839022a38 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/codex/t3-fail-loud` | ca738907b0fd | #1626 MERGED | Integration into main unverified |
| Local | `feat/codex/t6-scope` | a2698f2c3272 | #1614 MERGED | Integration into main unverified |
| Local | `feat/grok/autonomy-pass-stack` | cea193325a69 | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/report-vizor-triage` | df4b7315d59e | No matching PR in snapshot | Integration into main unverified |
| Local | `feat/v0.4.1-instruction-reach` | 3e9992808c62 | #45 MERGED | Integration into main unverified |
| Local | `feat/v0.9.7-grok-agy` | a9b37eef7aa4 | #62 MERGED (exact head) | Integration into main unverified |
| Local | `feat/v0.9.7-grok-codex` | 67950e924207 | #63 MERGED (exact head) | Integration into main unverified |
| Local | `fix/906-manifest-callback-concurrency` | 0fad793adaf8 | #1332 MERGED | Integration into main unverified |
| Local | `fix/agy/maintainer-triage-issue-body` | 3c8824b52831 | #5643 MERGED | Integration into main unverified |
| Local | `fix/agy/rca-proposal-approve-batch-dispatch-5342` | 6692402178be | #5343 MERGED | Integration into main unverified |
| Local | `fix/claude/already-done-status-6168` | 4fbda9d084a7 | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/claude/live-30-vizor-daemon-recurrence-rca` | ef6da7975e33 | #5143 MERGED | Integration into main unverified |
| Local | `fix/claude/pr-6159-git-ref-lock-env-isolation` | dba9b78f1c5c | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/claude/shadow-review-fixcycle2` | 75939f2e6628 | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/codex/5599-dispatch-capacity` | 821793a12ed3 | #5600 MERGED | Integration into main unverified |
| Local | `fix/codex/dispatch-reroute-model-job-8a332952` | fd504cb1e66c | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/codex/isolated-generated-todo-tests` | b78ca581e8fb | #2265 MERGED | Integration into main unverified |
| Local | `fix/codex/pr-6401-review` | d50d67b32676 | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/codex/pr-6405-ci` | 4f0f9a9ca314 | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/codex/pr1936-linux-cold-start` | 1cc1797b2782 | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/codex/pr2518-readme-count` | 5b81bfdff4af | #2520 CLOSED (exact head) | Integration into main unverified |
| Local | `fix/codex/pr2533-omlx-test` | d31f46718f56 | #2533 CLOSED (exact head) | Integration into main unverified |
| Local | `fix/codex/r14-daemon-columns-h1` | dc429f14b133 | No matching PR in snapshot | Integration into main unverified |
| Local | `fix/codex/v02610-capability-quota-preflight` | 51dc27244c40 | #5021 CLOSED | Integration into main unverified |
| Local | `fix/codex/vllm-endpoint-6357` | c2f2cee9bfaf | #6364 CLOSED (exact head) | Integration into main unverified |
| Local | `fix/gh-shim-sandbox-role-env` | 7fae03665c25 | #5244 MERGED | Integration into main unverified |
| Local | `fix/grok/dispatch-token-bloat` | c1370404af64 | #2177 MERGED | Integration into main unverified |
| Local | `fix/grok/instruction-receipt-merge-gate` | 06199c650704 | #5243 MERGED | Integration into main unverified |
| Local | `fix/pr305-taxonomy-rebase` | 56c09d0000fa | No matching PR in snapshot | Integration into main unverified |
| Local | `fix5607` | c24ee1dc9b9c | No matching PR in snapshot | Integration into main unverified |
| Local | `job-0b0c6ed3-p0plan` | 93d2e2015617 | No matching PR in snapshot | Integration into main unverified |
| Local | `job-37654fc7-quota-p0-plan` | 15feaa7ba0de | No matching PR in snapshot | Integration into main unverified |
| Local | `job-bcf73846/quota-p0-plan` | 5abb693fa312 | No matching PR in snapshot | Integration into main unverified |
| Local | `local/quota-p0-r11` | d14a264c0034 | No matching PR in snapshot | Integration into main unverified |
| Local | `main-tracking` | e34de085148b | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-1204` | dcdd6ba50194 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-1419` | e39d33e67157 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-1932-review` | ba038b778345 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-432-review` | 90a63e9d7afd | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5293-review` | a1a7827cc42c | #5293 MERGED (exact head) | Integration into main unverified |
| Local | `pr-5296` | 7be3a2ac1408 | #5296 MERGED (exact head) | Integration into main unverified |
| Local | `pr-5306-branch` | b77ba3a2d1ca | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5548` | a18dfe6dc75d | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5607-head` | 3f9d3d5c9f3b | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5652-qa-review-23f8b05a` | d5fe0e60e49b | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5652-review` | 09fe58ee3424 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5711` | ed555417e94b | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5711-review` | 58aaba2a681d | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5711-review-latest` | 07d118b02c51 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5722-review` | 38ec7af51fe1 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5743-review` | 4ede3477df3e | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5903` | 9daaa2ef3e97 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-5909-local` | 91b741f68440 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr-6242` | dc8fa8e74098 | #6242 MERGED (exact head) | Integration into main unverified |
| Local | `pr-6346` | 4b06d0dbec03 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5543` | cfcdd83e4657 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5550` | c5b812ad2fa8 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5773` | fc765c0b7724 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5860` | bfda33cf0e0e | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5861` | 443339c185c2 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5867` | 0ef91196136a | No matching PR in snapshot | Integration into main unverified |
| Local | `pr5991` | 51e668a5b601 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr6357` | 6dcdb951fad1 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr6358-head` | dbd3fea6c034 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr6374` | a14a940aa7d9 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr6378` | 6a2a5ea8e818 | No matching PR in snapshot | Integration into main unverified |
| Local | `pr6403-ro` | f9d68301d5f5 | No matching PR in snapshot | Integration into main unverified |
| Local | `review-5519` | 8d270ab6a7a4 | No matching PR in snapshot | Integration into main unverified |
| Local | `review-5660` | ddef99eef57d | No matching PR in snapshot | Integration into main unverified |
| Local | `review-5660-r2` | 73172ccd0a33 | No matching PR in snapshot | Integration into main unverified |
| Local | `review-6026` | c2c8084a2715 | No matching PR in snapshot | Integration into main unverified |
| Local | `review-pr-1822` | 006ee1eb2143 | No matching PR in snapshot | Integration into main unverified |
| Local | `review-pr6101` | f86bedd717f4 | No matching PR in snapshot | Integration into main unverified |
| Local | `review/codex/pr-1899` | ba3439a64be5 | No matching PR in snapshot | Integration into main unverified |
| Local | `review/codex/pr-2132` | 10341e02e541 | No matching PR in snapshot | Integration into main unverified |
| Local | `review/codex/pr-2538` | 91a4485867d9 | #2543 CLOSED (exact head) | Integration into main unverified |
| Local | `review/pr-1371` | b9db1cf0e6c7 | #1371 CLOSED (exact head) | Integration into main unverified |
| Local | `review/pr-1835` | 9cd03f95daa8 | No matching PR in snapshot | Integration into main unverified |
| Local | `review/pr-2610` | 9bd1cd5b21a1 | No matching PR in snapshot | Integration into main unverified |
| Local | `review/pr-956-devlog-identity-checkpoint-canon` | 812f66d25b9c | #957 CLOSED (exact head) | Integration into main unverified |
| Local | `review/pr5294` | bf226a4b3130 | #5294 MERGED (exact head) | Integration into main unverified |
| Local | `review/pr6101` | 65fe13db1b6c | No matching PR in snapshot | Integration into main unverified |
| Local | `sim-merge` | c105a6dfceb6 | No matching PR in snapshot | Integration into main unverified |
| Local | `test-ci-paths-review` | fa64174e8cc8 | #6241 MERGED (exact head) | Integration into main unverified |
| Local | `unstable` | 6a247270a3c2 | No matching PR in snapshot | Integration into main unverified |
| Local | `work-f0b2cd0b` | 63aab0c4cc90 | No matching PR in snapshot | Integration into main unverified |
| Local | `work/job-1a438ae5-qa-fixes` | 436f612cdf01 | No matching PR in snapshot | Integration into main unverified |
| Local | `work/job-927cf833-quota-plan` | f3d94dc65bf6 | No matching PR in snapshot | Integration into main unverified |
| Local | `work/quota-p0-plan-922816be` | 4607aadf7615 | No matching PR in snapshot | Integration into main unverified |
| Local | `worktree-agent-ae0a4e14531298464` | fc09049a4750 | No matching PR in snapshot | Integration into main unverified |
| Local | `worktree-docs-github-org-decision` | ab4c0fe440bb | #5053 CLOSED (exact head) | Integration into main unverified |
| Local | `worktree-live24-job-status-reconciliation-investigation` | a90722bdde43 | No matching PR in snapshot | Integration into main unverified |
| Remote | `archive/stale-governs-worktree-local-history` | ddcf3772f4e8 | #963 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/claude/cost-ledger-sync-20261029` | 999537a018d9 | #2657 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/claude/harness-parity-phase3-mechanics-design` | 3975dee237d9 | #5340 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/claude/restore-costs-regen-drop-2` | 33f30209df5b | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/codex/local-pilot-prompt-contract` | e7933a4909f8 | #2408 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/continuous-eval-qa-job-bf67ac69` | 182d415ecd25 | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/grok/decide-dev-preview-health` | 119192bcac8c | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/harness-timeout-detection-design` | 568a2ee443e7 | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/identity-dev-role-validation` | 7c98b3a2698f | #512 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/identity-dev-role-validation-2` | 59660252d5b3 | #513 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/identity-dev-role-validation-3` | 32c000079d32 | #514 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/infra-ephemeral-worker-agenda` | 3b2d374c4e71 | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/local-unattended-lifecycle` | d31f46718f56 | #2533 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/modularise-init` | 41277a67f785 | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/quota-awareness-p0-plan-c2d664e5` | ea1dcb8f598e | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/review-6080` | 7ad8b3cb5f0f | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/roku-managed-product-strategy` | 85f0ca47097b | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/session-devlog-costs-2026-07-26` | 93fc66be1c1e | #538 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/story-id-auto-provisioning-design` | eaf74ace0f16 | #410 CLOSED (exact head) | Integration into main unverified |
| Remote | `chore/team-edition-agenda` | 8d5e739be01a | No matching PR in snapshot | Integration into main unverified |
| Remote | `chore/update-site-deploy-workflow` | bf2ac4195d6b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dependabot/npm_and_yarn/website/js-yaml-4.3.3` | b748ef1dd895 | #6408 OPEN (exact head) | Open PR |
| Remote | `dispatch/agy/djob-2082573a` | 988bcea9c4e4 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/agy/djob-c719cb85` | af3e5a8c654b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/agy/djob-d72f5d96` | 3a279d87dfd0 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/agy/djob-fede35fd` | 95450a832b0e | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/agy/job-1692cbed` | 6200760c2b69 | #2489 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/agy/job-219b50e5` | e0e753e183be | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/agy/job-3ee659a3` | 02c8cf70c163 | #5336 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/agy/job-96ce224c` | 6eee3ce2f007 | #5335 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/agy/job-d1e2a2db` | 3b27298618d7 | #5968 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/claude/djob-0d6c555a` | dd6ba1fe2be8 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/claude/djob-6da66141` | fded005dd058 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/claude/djob-7560e91a` | 47635c59c4e7 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/claude/job-23c155ae` | ddcd91295207 | #2220 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/claude/job-26dd8c51` | 5b8141c5b51f | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/claude/job-2eee9597` | 27ad017468da | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/claude/job-aba4bb61` | 367a59ba0359 | #6350 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/claude/job-f0d734c5` | 64c0db774d78 | #6361 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/djob-0bbbc1a6` | e49c7ac27937 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-0c9e9993` | 51a336c9ac14 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-0f416a5d` | ad9bc57d023f | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-114ee5c5` | ac4494a1c7dc | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-14620af1` | b4a9f4722993 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-1665c291` | 109089f0f715 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-1689024e` | a59607e1af74 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-27056e03` | 121dcc7d483c | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-2771bf45` | 8e487c0829d7 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-2a01f5b5` | 808fcc0efb39 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-2b159d76` | e5c345d9df2b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-2c6c92a1` | 00b44bc2ff53 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-2d37bb3e` | 39ba891b34ff | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-31944e50` | 9d9111996dbf | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-320607d2` | 9c7da2d388a5 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-3373edca` | 95806ee1abdb | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-364d472e` | e8e882bacde1 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-36ce7ddb` | bbe1794d286f | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-3766e5b5` | f04a8d93d765 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-3bf4c8f0` | 609602684e0b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-3e1f2ae4` | d0b4f9eaa7ea | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-4025fe89` | 667581344ca5 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-41165038` | fbcf0cf4fd84 | #2367 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/djob-44440372` | 4806ca4accbd | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-5003e68e` | 373654223db0 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-506adb6a` | 0e35bea6f6d8 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-573da68a` | af3a111c12de | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-58ead747` | da607023855b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-5d1c2c63` | 8bad29cebfde | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-5d54305a` | 5ac1f97f37c3 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-5e8c80ed` | 0d8458f6b772 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-5f93f219` | 41e48577b2a0 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-600131b4` | 85caced0d8de | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-60800205` | fe947c834fa6 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-61d53a63` | 908bd99fa414 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-65e5d0b3` | 0158dea0ca0b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-68534e11` | 1f68e4b2840b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-6c15d682` | 307907a76eff | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-7159a9d9` | c43e9ddcaf1f | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-71f42df1` | f17922b88a0d | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-726f74d4` | 8d0224198d58 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-75cc0230` | e2638f91f2ea | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-78d3139b` | 6dfee9d6b9ca | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-7a311268` | 5809ecb6538b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-7c5e460c` | 93c3828abc69 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-7d6af316` | 12cdcd4c8ca1 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-7f84e3f3` | 3b6051fb2ab7 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-8008bc77` | d599e435541b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-80a8903d` | 87ce64766563 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-8200bb28` | d1fa4ad2c540 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-898f7ed4` | 9f82a92f2e47 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-8afd1511` | 19ad1a772712 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-922a26e2` | f0f94a565939 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-9452659a` | d66c3b59b4bd | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-97ce2907` | 4792f3c63f28 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-9d4b6509` | 6934da8f576d | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-9dbd9867` | 5f3642a66f97 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-9df9af68` | 446f9f290d9e | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-a2f44683` | 133aec8268ee | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-a32eccf8` | 389cc684ffd3 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-aa5dd9f5` | 719f4722db16 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-abae60a0` | d8713044f0cf | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-acc6dd0d` | e45d9f1a9de6 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-ad5cca17` | a205a96e55b9 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-b08b563e` | 9a115821d963 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-b31fd296` | df0f6ea9f97e | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-b48b3108` | 9f46d50afbf0 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-b80ba3fa` | 9dfe3d0bce73 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-bb0b9645` | 794d10a9a1a3 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-bc0f7c0e` | 70aa4951a91a | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-bd4a6ef4` | 5b19f1160fdc | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-c14b97fa` | 65d9a88ecb58 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-c30b2533` | f9f98a2cb769 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-c3938e6a` | cc87af5cc57d | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-c4b066a4` | 2c78434fc1e4 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-c61ad387` | b7a2b5a438f1 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-c9678210` | b20a1a42ba42 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-cc1bc465` | 432433fe6ec9 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-d55303de` | c40f600c00ed | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-d68ea4c8` | 6025d812f390 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-d879316b` | ab8e6e37a0ac | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-db192bd9` | 8f2915f0615c | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-ddd7bf90` | 9eb677c30db9 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-de7a08f6` | 3416c8d8a014 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-e152a84e` | 87de23441ad8 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-e7573bf1` | 3fcb53621797 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-e97a6679` | 38d77d4bde0c | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-eae61461` | 25d4ce0e9f0b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-f0d1e4e1` | 45b924621827 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-f8167973` | 0f8d53920c24 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-faaf0c0d` | 9e919b3e14ab | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/djob-fb02adb5` | 18bca7c4e432 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-05c2eea3` | ecdedb3bba49 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-07a77e74` | e8dd37c0e2c7 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-0a865302` | 91a6ab7dc824 | #5407 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-0e3403c5` | 6c0100920cdd | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-0f138e47` | 8a599a5063e6 | #2338 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-11bbfb2e` | ff63bc4d330d | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-13556ff7` | 876f0a31e443 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-140de95d` | 573032e96049 | #6187 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-14b7274e` | 0f8f14ffbdb4 | #5913 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-171445c4` | c4f28c3114b9 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-183fcf9e` | 2e6aeb63a4e6 | #6381 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-1b4d049c` | 1e6e0ef579b0 | #6003 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-1b841563` | 871f259936e9 | #5781 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-201fe202` | a10ee070be31 | #5399 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-244ed9b4` | 00032d45f062 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-25801179` | d5e860fca410 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-26aca353` | 3b36082b772b | #5688 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-28379b8c` | c1fff968cf95 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-2b19e1bb` | a96c161a7b97 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-2e2bae79` | 955b4d02382f | #5396 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-32b53d1c` | 3aa09e98b5a7 | #5685 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-35b85959` | a18aab730d7d | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-3e6438aa` | 18553c0b1e3a | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-3ff22e4b` | 13aba21f6d4e | #5397 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-40c83a28` | cc564955f406 | #5402 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-4495039b` | ac5ffae6c6f8 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-486673b6` | 32a652059c79 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-4997a278` | c02e43eb4e84 | #5673 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-49cf97f2` | 664c218cce3f | #5403 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-4acaf61d` | 418bc298c53f | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-4d4f4bc5` | e4f67b9c95c9 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-521a98e9` | cf9932a8df73 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-531e3a80` | 2460e026010a | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-56404b01` | 14e4f444b521 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-56de6f73` | b3d214fc24bb | #5779 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-5b71e0f2` | f6ab7277cfb7 | #5429 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-5d5e962a` | 64c13e626928 | #5398 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-5d88902f` | d148c0530121 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-6017794a` | 9537f270757e | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-6674031f` | 613aa8b79a60 | #5780 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-690082f9` | 0ae6f08d39be | #5966 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-69dc952b` | e7c302dc9870 | #5477 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-6d20697f` | ca008208dc44 | #5664 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-70cf9653` | 56bad4042e98 | #5400 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-7d832626` | 45d2d5f18991 | #6213 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-7eb9ad59` | 231ea270dafd | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-80f63f50` | f7bb614bbd26 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-93e16040` | cbd2c8c1cc06 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-96cb77c4` | cfb104f9f6ad | #5689 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-a7bf4b10` | dd41d6c5ec4b | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-a7d41619` | 6e7a5b1eaf8a | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-ab0261f5` | 78a75f45e6ee | #5921 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-acd3544f` | 3aa09e98b5a7 | #5685 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-b09fb4d4` | 8771da328965 | #5687 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-b1f2c263` | dd4d8796f988 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-b4049d81` | 7f225d687989 | #6375 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-c09ad576` | c95658c0fc5e | #5435 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-cd6c5de9` | f525048242fe | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-ceaf0634` | ccfc13780ac5 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-cfa5adb5` | e4db0cd78187 | #5405 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-d1baf6c5` | a87f655b0eb5 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-d2c2ff52` | 5e4ceca7605a | #5812 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-d3f732c5` | ce056f6c86a5 | #5404 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-d70b81b6` | 86f9fbf43402 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-dca2ad62` | 5e1ab1136982 | #6379 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-df708010` | 63f050f1a804 | #5679 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-e07bd90c` | ed6b847eac8d | #5406 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-e150b84e` | 2f03d0c4cb64 | #5401 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-e85c5736` | 78af839884e8 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-e94661d1` | 4848b0e478f0 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-ef4eb79c` | 3975dee237d9 | #5340 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-f1a140f5` | 1996ac011cf6 | #6073 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/codex/job-f1d0d87c` | d68998e1b013 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-f255e4f9` | 41e60f181f14 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-f659c969` | 807a7361e5a2 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-f863868d` | 10084d77e2ed | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/codex/job-ff91712d` | bbfbed3f488c | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/djob-4fefbee8` | 052efd5df33c | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/djob-c95f2580` | 756a390d93ba | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-0d190b81` | 1a5b913333e6 | #2519 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/grok/job-15fa12f2` | d2823ded0710 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-2ef58797` | e9034519dbea | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-3ee50a4f` | 320881338a1c | #2581 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/grok/job-7ddd3b18` | 82cd4e48e0b5 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-8ec4bd0c` | d20f0f7b0b28 | #2584 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/grok/job-a4f2096a` | 456520b70cd8 | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-c0ad1f62` | 36b9e2147d7c | #2582 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/grok/job-c4687c07` | 884e1f3053fe | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-cd06f7a0` | f10ffcec4608 | #2585 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/grok/job-deaeaf63` | 81aa0a3d772f | No matching PR in snapshot | Integration into main unverified |
| Remote | `dispatch/grok/job-ffc6fd04` | b212b173b1d1 | #2583 CLOSED (exact head) | Integration into main unverified |
| Remote | `dispatch/local/job-3639a746` | 3b198dd7126f | No matching PR in snapshot | Integration into main unverified |
| Remote | `docs/book-pdf-puppeteer-pipeline` | ae6018bd26e2 | #1411 CLOSED (exact head) | Integration into main unverified |
| Remote | `docs/claude/tpm-daemon-autonomy-fix-design` | c2504083b4c2 | No matching PR in snapshot | Integration into main unverified |
| Remote | `docs/codex/v02610-capability-quota` | 6543512b32ce | No matching PR in snapshot | Integration into main unverified |
| Remote | `docs/comms-fence-roadmap-devlog` | c8fb073557c5 | No matching PR in snapshot | Integration into main unverified |
| Remote | `docs/fleet-operability-design` | 37b621df0811 | #655 CLOSED (exact head) | Integration into main unverified |
| Remote | `docs/muse-activation-plan` | 8be078abb2ce | #5824 CLOSED (exact head) | Integration into main unverified |
| Remote | `docs/muse-activation-spec` | 7c0bd68e8db4 | #5823 CLOSED (exact head) | Integration into main unverified |
| Remote | `docs/r12-init-decomposition-spec` | a3db310a35a9 | No matching PR in snapshot | Integration into main unverified |
| Remote | `docs/retro-gil-priorities` | 289e33921b71 | #6097 CLOSED (exact head) | Integration into main unverified |
| Remote | `feat/1268-codex-direct-gh-write` | f8e41e35fa0a | No matching PR in snapshot | Integration into main unverified |
| Remote | `feat/1274-codex-full-harness-parity` | 449097c02544 | No matching PR in snapshot | Integration into main unverified |
| Remote | `feat/agy/v1.0.0-decide-panel-synthesis-and-r1-goal` | 0b77a11d669e | #1802 CLOSED (exact head) | Integration into main unverified |
| Remote | `feat/codex/muse-selftests-2026-12-06` | 3279f162a73c | No matching PR in snapshot | Integration into main unverified |
| Remote | `feat/codex/roadmap-state-migration` | b0eab4ab2dbd | #2479 CLOSED (exact head) | Integration into main unverified |
| Remote | `feat/vision-doc-consolidation` | 775a982efee1 | #25 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/571-repair-sops-role-defaults` | f358cd755349 | #572 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/583-repair-sops-stale-detection` | 789343fb2df5 | #585 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/claude/job-93940bcd-shadow-review` | b70127ab1bcb | #6398 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/claude/job-f0b2cd0b-r3` | 9a9a71e198cf | #6417 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/claude/pr-6159-git-ref-lock-env-isolation` | dba9b78f1c5c | No matching PR in snapshot | Integration into main unverified |
| Remote | `fix/claude/shadow-review-fixcycle2` | 75939f2e6628 | No matching PR in snapshot | Integration into main unverified |
| Remote | `fix/codex/backlog-priority-no-table` | e5e174df7607 | #5916 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/pr-6405-ci` | 4f0f9a9ca314 | No matching PR in snapshot | Integration into main unverified |
| Remote | `fix/codex/pr2518-readme-count` | 5b81bfdff4af | #2520 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/release-docs-pr-count-drift` | de7c40c1b2f7 | #2523 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/row-dict-positional-sqlite` | d4c7277df4d7 | #2393 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/s2-fresh-init-round-four` | fb7929318a94 | #6421 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/v02610-capability-quota-preflight` | f80ab736c8a6 | #5021 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/vllm-endpoint-6357` | c2f2cee9bfaf | #6364 CLOSED (exact head) | Integration into main unverified |
| Remote | `fix/codex/widen-dispatch-sparse-checkout` | 2fb7f1f721d8 | #2395 CLOSED (exact head) | Integration into main unverified |
| Remote | `gh-pages` | 92bf7c775bf7 | No matching PR in snapshot | Integration into main unverified |
| Remote | `review/codex/pr-2538` | 91a4485867d9 | #2543 CLOSED (exact head) | Integration into main unverified |
| Remote | `review/pr-328-selftest` | 8698bc7b4740 | #333 CLOSED (exact head) | Integration into main unverified |
| Remote | `review/pr-956-devlog-identity-checkpoint-canon` | 812f66d25b9c | #957 CLOSED (exact head) | Integration into main unverified |
| Remote | `staging` | 19fcd5ba0599 | No matching PR in snapshot | Integration into main unverified |
| Remote | `unstable` | c42552f71a84 | No matching PR in snapshot | Integration into main unverified |
| Remote | `worktree-docs-github-org-decision` | ab4c0fe440bb | #5053 CLOSED (exact head) | Integration into main unverified |
| Remote | `worktree-feat+v0.4.0-autonomy-driver` | 1e5a10b4f02d | #27 CLOSED (exact head) | Integration into main unverified |
### Retained or merged into main by ancestry without a confirmed merged PR (473)

| Scope | Branch | Tip | Evidence | Reason |
| --- | --- | --- | --- | --- |
| Local | `dispatch/agy/job-00ba2145` | 5ba0443d09c6 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-061d1abe` | 3b1d5e4ef9ed | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-087d4549` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-0b22a2f0` | 98b6d6a47089 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-103ba90d` | d249e6dc21da | ancestor of live main | Checked out |
| Local | `dispatch/agy/job-1755e963` | 6f4645b48c8d | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-1f98e62a` | f58b0fb3090c | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-23de18f9` | c895f6dc5e8f | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-2569e703` | 036295e98a4a | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-2a714602` | 84a02f62aa7b | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-2d2e3678` | 9f6296e0b311 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-2e5f8b43` | eb6b9d404f6b | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-32348f89` | 64d81b13bc3f | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-41ed855d` | ea59a70c21c0 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-47f5825f` | c895f6dc5e8f | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-48438a17` | 84a02f62aa7b | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-48781c5f` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-5434578b` | 86a377f3d3e7 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-551d77a7` | 58a599d866ce | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-576c930d` | 71f33e4308f9 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-59955d8b` | 9c4726e52420 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-5f3737ca` | 121c62ba54e7 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-60c38fe5` | 9068e85458c9 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-67d0574b` | 893adef297ba | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-6bceed42` | 843397faa7ee | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-738542bd` | 664cf06f6750 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-78419c3d` | bf8d1eedd942 | ancestor of live main | Checked out |
| Local | `dispatch/agy/job-7b1a12da` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-7bc7b9c1` | 69bb7f92b372 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-7f055ed5` | 1a58d78eefcf | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-88036bb4` | 3f2fee587373 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-8eafc780` | 09d49bdc2d7f | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-8f3b5fca` | 5ba0443d09c6 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-973fc881` | 540a6682be7b | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-98721cc9` | 69bb7f92b372 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-9aeb4b00` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-a6aab4d0` | 343dbc5c7b39 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-a9b83305` | 8cd98701f3a9 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-aaed5bf6` | bc9d8b58f398 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-afcd907c` | 8cd98701f3a9 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-b2755791` | c6a7eea707f2 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-b91bfc8b` | f5dc3d96eb0f | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-c4e8e376` | b0a46b168311 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-cc6a3222` | c14eb05f50f6 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-cd2bb938` | ed7d884b1097 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-d157e979` | bc9d8b58f398 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-e340af45` | c14eb05f50f6 | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-e530c278` | 262144c78fbd | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-f0984397` | c895f6dc5e8f | ancestor of live main | No merged PR match |
| Local | `dispatch/agy/job-fe3cfb87` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-00fbc3ea` | c6694987439d | ancestor of live main | Checked out |
| Local | `dispatch/claude/job-016b2389` | 46d3c5fa83a0 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-028074ca` | b55bedd912c4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-037a2481` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-037a25c4` | 06ba36a492d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-07b39e9e` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-09268c25` | 2d48cf6be64b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-114da1a2` | 781f016d83a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-11e44421` | 2e2fb7aa5c4f | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-1260101e` | 638a0c5a59d0 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-1a2ceb0b` | e4f76a77f18d | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-1e12233d` | 42b862290207 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-23f8b05a` | 7f24e4faede4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-24934597` | 7f24e4faede4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-2832b175` | 1e3301fbad83 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-292f8fa6` | f50413509b05 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-2b59a4e6` | bd4140f6f9cd | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-2b6446b3` | 4eb8486b3b96 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-33feb582` | d4347533af53 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-36a7cee6` | bedaaecb93d5 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-37654fc7` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-39a5983f` | 4eb8486b3b96 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-3a8dabf3` | a61818b10ba2 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-3affe13d` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-47faf4ef` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-52d0c58d` | 5babffb4a1c3 | ancestor of live main | Checked out |
| Local | `dispatch/claude/job-52df9de4` | 1d08944c150e | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-52eaed10` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-54c957d5` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-562aa153` | aa69e27f4f36 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-5ebfe5b3` | 34e363374ffa | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-600dd97e` | 4eb8486b3b96 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-6562782d` | 42b862290207 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-6a592d8b` | 6c7f25cb77b5 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-6c78d7b2` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-6cb69b37` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-6f722dc8` | 253571dde13f | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-75df756e` | c6694987439d | ancestor of live main | Checked out |
| Local | `dispatch/claude/job-7806bf26` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-79e63c96` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-7abe4edb` | f50413509b05 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-7bafaa77` | 6d5f5ff180bb | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-7c68cc6b` | b3915ce880ed | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-7ec695a3` | ea59a70c21c0 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-7ee99296` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-7ef5f335` | d9187483cfb7 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-81121f9e` | b3915ce880ed | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-84cbfeb0` | 750d1d2e68c4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-84dc7878` | 02b548df4fc1 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-84f0ae43` | 2de5a48d2151 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-85e000d7` | 7efb96c869e8 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-85ecfd40` | 8b430e84d8cf | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-8f01dbb0` | 46d3c5fa83a0 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-927cf833` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-965af1c3` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-97173625` | c0a4b36f64c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-98b73a5b` | e9e7392e3266 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-99e983c6` | 91b800159fd4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-9a8b5792` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-9aff3a02` | 70a0210c79be | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-9e7e2014` | d4347533af53 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a0ff8f6d` | d91fbbf2cf87 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a2c6bb98` | 781f016d83a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a3fe2361` | 15970d0c871d | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a49d51a4` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a4d271d2` | 3e0f9c72d931 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a4ff204b` | 638a0c5a59d0 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a7311964` | 42b862290207 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-a945ecb0` | 1b9bc7173e03 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-abb9383c` | 5babffb4a1c3 | ancestor of live main | Checked out |
| Local | `dispatch/claude/job-b184ad44` | 12b570784264 | ancestor of live main | Checked out |
| Local | `dispatch/claude/job-b23f926e` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-b520c765` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-b6724849` | 4b2c2da7d541 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-ba12aaa3` | 9480550ec157 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-bcf73846` | 70a0210c79be | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-bd742d5a` | f640d4e30eb9 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-be7d7637` | f640d4e30eb9 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-c234794e` | 719cd5883776 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-c2d664e5` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-c37ea23a` | 740f896d39de | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-c69ab3ec` | 4b2c2da7d541 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-c776f2fa` | 5f7adb4034dc | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-c916374e` | c6a7eea707f2 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-ca2af5f3` | c0a4b36f64c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-caa67073` | b9ddc6cf20ab | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-cc7df10f` | b3915ce880ed | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-cde6a5ce` | 5f7adb4034dc | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-d24f4942` | 46d3c5fa83a0 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-d3ba2469` | e9e7392e3266 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-d500880d` | f62d6274ae70 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-d549a325` | 640ae7b7bfef | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-dad00ec3` | 7f24e4faede4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-e0f07208` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-e4b98219` | 69bb7f92b372 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-e4bd57bd` | 0640bf629ccb | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-e4cfbab6` | 9d431e57781a | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-e5520312` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-e55ee15b` | b55bedd912c4 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-ecd7e70f` | 5babffb4a1c3 | ancestor of live main | Checked out |
| Local | `dispatch/claude/job-eff1ce30` | 253571dde13f | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-f898567a` | c0a4b36f64c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/claude/job-fb5f73f0` | cb07b806ff5a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-0183dc0e` | c0a4b36f64c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-03e1becd` | cc6743aec7a8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-045a9da7` | 130e39b20af6 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-0484824d` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-04e6af09` | e923aca0368f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-070252ac` | d79aff2b4264 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-07502e9e` | 7efb96c869e8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-078869c5` | ef00e7ba35da | #6007 CLOSED (exact head), #6005 MERGED (exact head); exact PR head merged into main | Checked out |
| Local | `dispatch/codex/job-08b4859b` | 9068e85458c9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-08c498d6` | aa61f0b356f7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-08d14287` | 132496c7b71f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-0c82c590` | 308317bdf1e4 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-0d08ccdd` | 4a1ced635ddf | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-0d58e27b` | 434755c361d7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-10440202` | 6fa11f52dd7b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-105d6b74` | eb6b9d404f6b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-1097fdf3` | d79aff2b4264 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-13400560` | 80bb7174c886 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-13a0549c` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-14862778` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-16885698` | e4f76a77f18d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-18cb149b` | 135d4f5e8db8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-1d41206d` | d79aff2b4264 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-1f7a76e2` | 893adef297ba | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-1fd6a58c` | 1b6ccf641470 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-20434aba` | 0240bf5168c8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-20887955` | e87d85312baf | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-24804325` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-24d9f672` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-25a8bad8` | 2106b64c981b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-25cebd3a` | 135d4f5e8db8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-2737bba4` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-2a5c883b` | 135d4f5e8db8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-2b1b5e9a` | c736dc1dd387 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-2bb58ce9` | 3e1a5d04f776 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-306f0b53` | 3bda8e8b9b12 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3092f9a8` | cc6743aec7a8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-330dec2c` | f0c95cde27ca | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-34e58de3` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3698818e` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3843c274` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-38e5de61` | 02a7761d249d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3a3b99ed` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3c13d26c` | 135d4f5e8db8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3d8cdcda` | ff792eaeb604 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3e0b4131` | b240879c632e | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-3eed9896` | 6d5f5ff180bb | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4054ff5f` | e923aca0368f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4116cd61` | 3b1d5e4ef9ed | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-41518ec0` | ca744bf391a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4158df91` | 130e39b20af6 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-41e9c5c4` | e4f76a77f18d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-427a1556` | 9f6296e0b311 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-449ea663` | 70a0210c79be | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-46c1007a` | 132496c7b71f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-486263e5` | 6c7f25cb77b5 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-48cb6078` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-49639f56` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4a12b405` | 4e3acbbfa49f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4d4bee3d` | 262144c78fbd | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4e46403b` | 4b2c2da7d541 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4e90cfce` | 80bb7174c886 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-4f317d8f` | a1a293f4cb99 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-509430d5` | c6a7eea707f2 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-52b89e65` | f50413509b05 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-52e8d965` | ed40fbc3721d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-59b1b06c` | cb07b806ff5a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-5a0b3892` | d3031c262493 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-5a7c389c` | 1e3301fbad83 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-5bdd0c1e` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-5e1c17a7` | 72187221100c | #5750 MERGED (exact head); exact PR head merged into main | Checked out |
| Local | `dispatch/codex/job-5eb16bd2` | 620de32951c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-5fe86697` | c501aaaac4c1 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6289c2ca` | 16a3c4529693 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-648c2236` | 33564b72e8ec | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6523716e` | af1ceae20038 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6772c933` | 01a8236c2a55 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-681fdbc5` | a1e7d3af6e34 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-698b1a45` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6a2afda5` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6b108cd3` | ea59a70c21c0 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6bdd2ccd` | bf8d1eedd942 | ancestor of live main | Checked out |
| Local | `dispatch/codex/job-6c73c74d` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6d9bff8b` | 9480550ec157 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6e1c3c25` | 0240bf5168c8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6f79c391` | ca744bf391a6 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-6fd6609e` | 7395db377176 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-70773f64` | c736dc1dd387 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-769646de` | 664cf06f6750 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-7832ed7f` | 6d5f5ff180bb | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-784c98c7` | 3b1d5e4ef9ed | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-7885c75e` | e2c0dc3af701 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-79e3c30f` | 6f4645b48c8d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-7cc8d940` | 1c5420d07327 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-7d4c7417` | 5e5031af68a7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-7eef73c9` | 1b6ccf641470 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8093c78b` | 434755c361d7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-809ef28c` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-824f643f` | cc6743aec7a8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-83123d77` | 4b2c2da7d541 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-84e9f1ea` | f0c95cde27ca | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-851174e4` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-85609365` | d75ef777597d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8585bfa3` | 7415089f0880 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-872a2a7c` | 3e1a5d04f776 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-88a7bd41` | f099b893a0d3 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-891ca3c9` | 98b6d6a47089 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-892ccfbe` | 33564b72e8ec | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8a22e0c1` | ff792eaeb604 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8ce493f8` | 75f885fa9671 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8db0a585` | 434755c361d7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8dee3800` | ea59a70c21c0 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8e4345fb` | dd828bc75ba1 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-8ffa5cb6` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-90f953c5` | 130e39b20af6 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9116d226` | d6d84c41b49a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-91297271` | f85d8de0c1d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-91c39a6e` | 80bb7174c886 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-91faecb5` | 2d0fe3311eb5 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-92b3c700` | 69bb7f92b372 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-92c48447` | 4a1ced635ddf | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-952b343e` | 2893db83aea2 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-96e1220b` | 2893db83aea2 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-98c3be58` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-98e16dde` | 0240bf5168c8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-98fb6cc6` | 1b6ccf641470 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9a5a7c40` | 6d5f5ff180bb | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9bfc0c98` | 1bb53f994775 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9cb9206d` | 5e5031af68a7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9e7502a4` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9e7c3ba4` | f50413509b05 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9e914570` | e88710428a62 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9ec1848f` | 7415089f0880 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9f7c9a44` | 06ba36a492d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-9fca69ab` | e1975a334019 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-a0280d44` | 9582a9d55719 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-a1c822e3` | 1bb53f994775 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-a5e455ad` | fcf8f640a57b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-a741f417` | 3e0f9c72d931 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-a8888163` | 37919a42edac | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-a93b5fc4` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-abd9119a` | 33564b72e8ec | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-aca8df1a` | f0c95cde27ca | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-aebf3c85` | 9d431e57781a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-af144a28` | 70a0210c79be | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-afaa73d0` | 02a7761d249d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b2558e70` | dde637653979 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b2bf8311` | 16a3c4529693 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b37ccf93` | c01dca601e4d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b60efaac` | 9d431e57781a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b81c4307` | 8003b2bb9e86 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b8922726` | 4f32e919b74b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b8be4f98` | d75ef777597d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-b8f7a3be` | 9f9de28e1230 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-bbbb7f7e` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-bbcd66b5` | bb9d3650855f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-bc74e609` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-bce618b1` | e4f76a77f18d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-be240e40` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-be919e90` | a6ff23264700 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-bf50f71b` | 434755c361d7 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c10f6ba1` | 6de6395f1104 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c272db43` | 132496c7b71f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c33c4240` | 6e915ae960a9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c366651e` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c4ca0e4c` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c6a10ac6` | 6c5ba93178e8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-c86fa632` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-cadc002b` | 4f32e919b74b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-cbf0d60a` | 4b2c2da7d541 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-cea7325d` | 40ed2ab75e23 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d05c2599` | e4f76a77f18d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d0e47591` | 2106b64c981b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d2003979` | c0a4b36f64c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d3945dbc` | 357806875347 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d47f172b` | c856fe547a90 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d55632d6` | d740ec0bcd59 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d5bb6b9e` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d5bc40f1` | e923aca0368f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-d6b3552b` | cbf4cef2f029 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-dbed31e3` | 6c5ba93178e8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-dfbd0f8f` | 9068e85458c9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e019288c` | 4f32e919b74b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e1a23f6c` | eb6b9d404f6b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e1fe668c` | 4f32e919b74b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e25b1120` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e7aae53f` | dd828bc75ba1 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e81bfcee` | 343dbc5c7b39 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e8b2e62c` | 37919a42edac | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-e92b0fb1` | 6c7f25cb77b5 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f0a589f4` | 06ba36a492d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f0dcfa88` | 540a6682be7b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f0f71ee7` | 4e3acbbfa49f | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f1c85510` | 469692be8d55 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f3147e9d` | 02a7761d249d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f4d859fe` | 4b2c2da7d541 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f5dcb811` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f6acfba8` | 6fa11f52dd7b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f6bafc2f` | dd828bc75ba1 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f6c92277` | 6d5f5ff180bb | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f7b42a61` | eb6b9d404f6b | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-f96525c4` | e4f76a77f18d | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-fbad23a4` | cc6743aec7a8 | ancestor of live main | No merged PR match |
| Local | `dispatch/codex/job-ffc1627b` | 0737740c3298 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-00f24e8f` | f87009341cd1 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-025ece39` | b4b9ab117737 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-06cf59be` | 6a9ec52d1fed | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-162368f6` | 856019c91e34 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-16ff8f48` | f54c511532de | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-17c351de` | b7a2004150e3 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-1d32270e` | b1133f21de13 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-1e8a073e` | 2503fcdfd177 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-1f2f4212` | a1a293f4cb99 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-215d6e9b` | e00c60872d67 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-21997f21` | d249e6dc21da | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-252044b6` | b0a46b168311 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-28c6b67d` | 9068e85458c9 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-2a85399d` | 34e5daf628c0 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-2f7bebde` | 096664e8074e | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-351d6aed` | aa69e27f4f36 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-3b5924e6` | d249e6dc21da | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-3d32be3d` | 08c4907326ab | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-3e334f0c` | 70dd64ce1224 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-3fff5ff5` | de989005b772 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-454ec528` | 4235f0f33faa | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-46139846` | e9958756e1e5 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-493cb130` | f845306e5963 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-4ae28ff0` | d8a6f4f3122e | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-4c413648` | bd370992b244 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-531bd8ed` | f032df6aa8bd | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-61cccfc5` | 8c8004f06725 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-626c146b` | a6ff23264700 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-642a5993` | 6e915ae960a9 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-65313d17` | 6e915ae960a9 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-67ead96f` | 12ef02d448b1 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-6d6198fc` | 12ef02d448b1 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-6f0097a3` | 096664e8074e | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-720be8c2` | 423d5a132f17 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-799ab80c` | cfed10a8fd9c | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-7ab8a684` | eaaac460521e | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-7dc96722` | 16e3739ca09e | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-80b13189` | 33412a909e95 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-825fef2e` | ed7d884b1097 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-87ad6f84` | e00c60872d67 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-87ff83eb` | 5b304cc54716 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-89332dd2` | 4779d4ac532a | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-8c6c380b` | f87009341cd1 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-8cdb9896` | 70dd64ce1224 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-8ebd0108` | 8a9331584028 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-95602773` | 6de6395f1104 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-96a92d6a` | d249e6dc21da | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-96d22b04` | 6f80cdfafeb7 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-9a3461d5` | b13a508802ae | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-9b209780` | 9fac0bf6bc95 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-9b58ffc6` | c0abd78665c1 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-9f7deec9` | af1482e5a639 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-a0fab0ab` | 5babffb4a1c3 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-aae24a9f` | 9068e85458c9 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-ae48b6b0` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-b12a1b23` | 5622345ef15e | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-b439ffca` | 856019c91e34 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-b572f134` | 13a4fead32c5 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-c30356d0` | 0e10361cdbbd | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-c63f8269` | c0abd78665c1 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-c904f156` | f54c511532de | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-cdbba893` | 23835906727a | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-cdd75c8a` | bee565610dec | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-ce0d91a1` | 6d5f5ff180bb | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-cfec41c1` | 70dd64ce1224 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-d442c314` | 19e051e73dee | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-d5991da9` | 6227e2a832c5 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-d6df6e10` | 3f2fee587373 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-dcb76df5` | f9b2ed6ec683 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-e006756c` | 31bc5cbb89ea | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-e680760c` | ae4eb8445212 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-e9ff6b79` | 9fac0bf6bc95 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-eac7be4b` | bf8d1eedd942 | ancestor of live main | Checked out |
| Local | `dispatch/grok/job-eedaf8a8` | e00c60872d67 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-f04196cd` | bee565610dec | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-f237cb69` | 7d133af9fe64 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-f2f179f5` | e59d22c53d2f | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-f63bee3b` | f54c511532de | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-f861877c` | 70dd64ce1224 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-fbb91534` | 8a9331584028 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-fc6443be` | 34e5daf628c0 | ancestor of live main | No merged PR match |
| Local | `dispatch/grok/job-ff430c7b` | 4235f0f33faa | ancestor of live main | No merged PR match |
| Local | `dispatch/muse/job-30535c54` | 60f3ad4a068f | ancestor of live main | Checked out |
| Local | `dispatch/muse/job-d6b5a0c0` | e7dbbdfd43eb | ancestor of live main | Checked out |
| Local | `fix/agy/tpm-sweep-ready-stories-role-dispatch` | 20d596c70409 | ancestor of live main | No merged PR match |
| Local | `fix/codex/decide-budget-review` | 47bc54a17c6e | #6068 MERGED (exact head); exact PR head merged into main | Checked out |
| Local | `fix/codex/efficiency-null-budgets` | 664cf06f6750 | ancestor of live main | No merged PR match |
| Local | `fix/story-create-todo-projection-hang` | 13623cf8d94a | ancestor of live main | No merged PR match |
| Local | `local-fix-work` | fcaaef0cb7d5 | #6110 MERGED (exact head); exact PR head merged into main | Checked out |
| Local | `main` | bf8d1eedd942 | ancestor of live main | Checked out |
| Local | `pr-6100-review` | 5d924b032184 | #6100 MERGED (exact head); exact PR head merged into main | Checked out |
| Local | `release/v0.10.0` | d056d5e1ad81 | #102 MERGED (exact head), #93 MERGED; exact PR head merged into main | Retained branch |
| Local | `verify-main` | b55bedd912c4 | ancestor of live main | No merged PR match |
| Remote | `dispatch/agy/job-9aeb4b00` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Remote | `dispatch/agy/job-c8e7b452` | 9480550ec157 | ancestor of live main | No merged PR match |
| Remote | `dispatch/agy/job-fe3cfb87` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-29b1aa0b` | 638a0c5a59d0 | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-7e0caf83` | 6ea004316d92 | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-85ecfd40` | 8b430e84d8cf | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-965af1c3` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-9aff3a02` | 70a0210c79be | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-a7cf1e0d` | 67cce8cc921f | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-b23f926e` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-d2064276` | 87df46afdd82 | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-e0f07208` | 05a56268d3a6 | ancestor of live main | No merged PR match |
| Remote | `dispatch/claude/job-fb5f73f0` | cb07b806ff5a | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-070252ac` | d79aff2b4264 | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-1d41206d` | d79aff2b4264 | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-46d8b533` | 883e8ac9681b | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-892ccfbe` | 33564b72e8ec | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-90f953c5` | 130e39b20af6 | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-9bfc0c98` | 1bb53f994775 | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-abd9119a` | 33564b72e8ec | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-aca8df1a` | f0c95cde27ca | ancestor of live main | No merged PR match |
| Remote | `dispatch/codex/job-e25b1120` | 7a5b3c8be4d9 | ancestor of live main | No merged PR match |
| Remote | `main` | bf8d1eedd942 | ancestor of live main | Retained branch |

## 2. Worktree audit

Worktree IDs follow the captured order of `git worktree list --porcelain`. Branch and tip identify each checkout without publishing local paths. Status includes untracked files and uses `git --no-optional-locks status`. Dirty, open-PR, locked and active checkouts are unsafe. Clean checkouts with verified merged content are safe when no hold applies. Missing status, stale registrations and unverified content require review.

| Worktree | Branch | Tip | Status | Disposition | Evidence |
| --- | --- | --- | --- | --- | --- |
| WT-01 | `main` | bf8d1eedd942 | Dirty | Unsafe | ancestor of live main; Primary, active audit, or integration checkout |
| WT-02 | `docs/muse-activation-plan` | 8be078abb2ce | Dirty | Unsafe | #5824 CLOSED (exact head) |
| WT-03 | `docs/retro-gil-priorities` | a5403e77e2cc | Clean | Needs review | #6097 CLOSED |
| WT-04 | `docs/session-checkpoint-2026-12-18` | b506817bb976 | Clean | Needs review | No matching PR in snapshot |
| WT-05 | `feat/codex/muse-selftests-2026-12-06` | 3279f162a73c | Clean | Needs review | No matching PR in snapshot |
| WT-06 | `dispatch/claude/job-00fbc3ea` | c6694987439d | Dirty | Unsafe | ancestor of live main |
| WT-07 | `dispatch/agy/job-028962e6` | 711b9c69794c | Clean | Needs review | No matching PR in snapshot |
| WT-08 | `pr6357` | 6dcdb951fad1 | Clean | Needs review | No matching PR in snapshot |
| WT-09 | `dispatch/claude/job-0654c92d` | 2eef64f313d0 | Clean | Needs review | No matching PR in snapshot |
| WT-10 | `dispatch/codex/job-078869c5` | ef00e7ba35da | Clean | Safe | #6007 CLOSED (exact head), #6005 MERGED (exact head); exact PR head merged into main |
| WT-11 | `dispatch/agy/job-103ba90d` | d249e6dc21da | Dirty | Unsafe | ancestor of live main |
| WT-12 | (detached) | c47bf787f09b | Dirty | Unsafe | No matching PR in snapshot |
| WT-13 | `dispatch/codex/job-1ec76bf1` | f4607eee4478 | Clean | Needs review | No matching PR in snapshot |
| WT-14 | `dispatch/claude/job-2088990a` | 2b0ceac65d4d | Clean | Needs review | No matching PR in snapshot |
| WT-15 | `dispatch/agy/job-254e0903` | a895d40ff35b | Clean | Needs review | No matching PR in snapshot |
| WT-16 | (detached) | d118ab0ede70 | Clean | Needs review | No matching PR in snapshot |
| WT-17 | `dispatch/claude/job-2eee9597` | 27ad017468da | Clean | Needs review | No matching PR in snapshot |
| WT-18 | `dispatch/muse/job-30535c54` | 60f3ad4a068f | Dirty | Unsafe | ancestor of live main |
| WT-19 | `fix/codex/decide-budget-review` | 47bc54a17c6e | Clean | Safe | #6068 MERGED (exact head); exact PR head merged into main |
| WT-20 | `dispatch/agy/job-32db309a` | 22d333c8a401 | Clean | Needs review | No matching PR in snapshot |
| WT-21 | `job-37654fc7-quota-p0-plan` | 15feaa7ba0de | Clean | Needs review | No matching PR in snapshot |
| WT-22 | `dispatch/claude/job-37e36249` | a0091e85eb82 | Clean | Needs review | No matching PR in snapshot |
| WT-23 | `dispatch/claude/job-3a5b20e8` | d6d922c399d9 | Clean | Needs review | No matching PR in snapshot |
| WT-24 | `dispatch/agy/job-3d1c38f0` | 7c71abb9f4f7 | Clean | Needs review | No matching PR in snapshot |
| WT-25 | `dispatch/claude/job-406b8db2` | f8a8ccc78e2c | Clean | Needs review | No matching PR in snapshot |
| WT-26 | `dispatch/codex/job-428439f0` | 440efbdd746d | Clean | Needs review | #6067 CLOSED (exact head) |
| WT-27 | `dispatch/claude/job-447ce753` | fc6a30beef49 | Clean | Needs review | No matching PR in snapshot |
| WT-28 | (detached) | 5ecb85e2bdb3 | Clean | Needs review | No matching PR in snapshot |
| WT-29 | `dispatch/claude/job-482bbbaa` | 7b049dbfde3b | Clean | Needs review | No matching PR in snapshot |
| WT-30 | `fix/codex/vllm-endpoint-6357` | c2f2cee9bfaf | Dirty | Unsafe | #6364 CLOSED (exact head) |
| WT-31 | `dispatch/claude/job-52d0c58d` | 5babffb4a1c3 | Dirty | Unsafe | ancestor of live main |
| WT-32 | (detached) | 123cad68f410 | Clean | Needs review | No matching PR in snapshot |
| WT-33 | `dispatch/agy/job-58552fcc` | 6a8867c34d32 | Clean | Needs review | No matching PR in snapshot |
| WT-34 | `dispatch/agy/job-5adb071a` | d0de9fa98e98 | Clean | Needs review | No matching PR in snapshot |
| WT-35 | `dispatch/codex/job-5e1c17a7` | 72187221100c | Clean | Safe | #5750 MERGED (exact head); exact PR head merged into main |
| WT-36 | `dispatch/claude/job-5e921f37` | 1b934c289c57 | Clean | Needs review | No matching PR in snapshot |
| WT-37 | `dispatch/codex/job-66860338` | aa38426f7289 | Clean | Needs review | No matching PR in snapshot |
| WT-38 | `dispatch/codex/job-6bdd2ccd` | bf8d1eedd942 | Clean | Unsafe | ancestor of live main; Primary, active audit, or integration checkout |
| WT-39 | (detached) | b79254ee575f | Clean | Needs review | No matching PR in snapshot |
| WT-40 | `dispatch/grok/job-718d7371` | 22d333c8a401 | Clean | Needs review | No matching PR in snapshot |
| WT-41 | `dispatch/claude/job-75df756e` | c6694987439d | Dirty | Unsafe | ancestor of live main |
| WT-42 | `dispatch/agy/job-78419c3d` | bf8d1eedd942 | Clean | Needs review | ancestor of live main |
| WT-43 | `dispatch/codex/job-7a8aeddf` | d20fc1c77da7 | Clean | Needs review | No matching PR in snapshot |
| WT-44 | `pr-5607-head` | 3f9d3d5c9f3b | Clean | Needs review | No matching PR in snapshot |
| WT-45 | `dispatch/claude/job-8536f1cd` | 36dc58c89dc6 | Clean | Needs review | No matching PR in snapshot |
| WT-46 | (detached) | 4880d9095550 | Clean | Needs review | No matching PR in snapshot |
| WT-47 | `dispatch/agy/job-8a2ab025` | c3151f913199 | Clean | Needs review | No matching PR in snapshot |
| WT-48 | `work/job-927cf833-quota-plan` | f3d94dc65bf6 | Clean | Needs review | No matching PR in snapshot |
| WT-49 | (detached) | 3dc64e0bab84 | Clean | Needs review | No matching PR in snapshot |
| WT-50 | `dispatch/claude/job-97d499f2` | 76ac0ebd69a7 | Clean | Needs review | No matching PR in snapshot |
| WT-51 | `pr-6100-review` | 5d924b032184 | Clean | Safe | #6100 MERGED (exact head); exact PR head merged into main |
| WT-52 | `fix/claude/shadow-review-fixcycle2` | 75939f2e6628 | Dirty | Unsafe | No matching PR in snapshot |
| WT-53 | (detached) | 1a2bda66f7b5 | Clean | Needs review | No matching PR in snapshot |
| WT-54 | (detached) | af26fbed75cf | Clean | Needs review | No matching PR in snapshot |
| WT-55 | (detached) | 9de807b14312 | Clean | Needs review | No matching PR in snapshot |
| WT-56 | `chore/quota-awareness-p0-plan` | c47bf787f09b | Clean | Needs review | #6404 MERGED |
| WT-57 | `dispatch/claude/job-a56c86d2` | d57cfb9ab0ac | Clean | Needs review | No matching PR in snapshot |
| WT-58 | `dispatch/grok/job-a807c9a1` | bc644b4e34d5 | Clean | Needs review | No matching PR in snapshot |
| WT-59 | `dispatch/agy/job-a88ad867` | 2f8fc792f544 | Clean | Needs review | No matching PR in snapshot |
| WT-60 | `dispatch/claude/job-abb9383c` | 5babffb4a1c3 | Dirty | Unsafe | ancestor of live main |
| WT-61 | (detached) | 0ca4e698acac | Clean | Needs review | No matching PR in snapshot |
| WT-62 | `dispatch/claude/job-b184ad44` | 12b570784264 | Dirty | Unsafe | ancestor of live main |
| WT-63 | (detached) | 9e5dd05be865 | Clean | Needs review | No matching PR in snapshot |
| WT-64 | `pr6358-head` | dbd3fea6c034 | Clean | Needs review | No matching PR in snapshot |
| WT-65 | `job-bcf73846/quota-p0-plan` | 5abb693fa312 | Clean | Needs review | No matching PR in snapshot |
| WT-66 | `chore/quota-awareness-p0-plan-c2d664e5` | ea1dcb8f598e | Clean | Needs review | No matching PR in snapshot |
| WT-67 | `dispatch/codex/job-c51b68d5` | 474a279f875b | Clean | Needs review | No matching PR in snapshot |
| WT-68 | `dispatch/codex/job-c5667d92` | fc172583cd36 | Clean | Needs review | No matching PR in snapshot |
| WT-69 | `local-fix-work` | fcaaef0cb7d5 | Clean | Safe | #6110 MERGED (exact head); exact PR head merged into main |
| WT-70 | `pr6374` | a14a940aa7d9 | Clean | Needs review | No matching PR in snapshot |
| WT-71 | `pr6378` | 6a2a5ea8e818 | Clean | Needs review | No matching PR in snapshot |
| WT-72 | `dispatch/agy/job-ce56ed7f` | 60b535d01201 | Clean | Needs review | No matching PR in snapshot |
| WT-73 | `dispatch/codex/job-ce6b54c7` | db3c9aea8f75 | Clean | Needs review | No matching PR in snapshot |
| WT-74 | `dispatch/codex/job-d2b08989` | 6789d2b9d2fc | Clean | Needs review | No matching PR in snapshot |
| WT-75 | `dispatch/muse/job-d36f65ae` | f35128eef459 | Clean | Needs review | No matching PR in snapshot |
| WT-76 | `dispatch/muse/job-d6b5a0c0` | e7dbbdfd43eb | Dirty | Unsafe | ancestor of live main |
| WT-77 | `dispatch/codex/job-dca2ad62` | 5e1ab1136982 | Clean | Needs review | #6379 CLOSED (exact head) |
| WT-78 | (detached) | 59b60454a4ac | Clean | Needs review | No matching PR in snapshot |
| WT-79 | `dispatch/agy/job-e1750481` | fc37efb28dba | Clean | Needs review | No matching PR in snapshot |
| WT-80 | (detached) | 6507e7a56394 | Clean | Needs review | No matching PR in snapshot |
| WT-81 | `dispatch/claude/job-e47f2489` | 09e8883cfc98 | Clean | Needs review | No matching PR in snapshot |
| WT-82 | (detached) | 60b535d01201 | Clean | Needs review | No matching PR in snapshot |
| WT-83 | `dispatch/agy/job-e73cfa2d` | b83376095544 | Dirty | Unsafe | No matching PR in snapshot |
| WT-84 | `dispatch/grok/job-eac7be4b` | bf8d1eedd942 | Dirty | Unsafe | ancestor of live main |
| WT-85 | `dispatch/claude/job-ecd7e70f` | 5babffb4a1c3 | Dirty | Unsafe | ancestor of live main |
| WT-86 | `dispatch/agy/job-ee53d860` | 8a97f3172cd0 | Clean | Needs review | No matching PR in snapshot |
| WT-87 | `dispatch/agy/job-eefbee0c` | 466ac50f2189 | Clean | Needs review | No matching PR in snapshot |
| WT-88 | `dispatch/claude/job-efa4cf8f` | 306c986bc899 | Clean | Needs review | No matching PR in snapshot |
| WT-89 | `dispatch/codex/job-f1a140f5` | 1996ac011cf6 | Clean | Needs review | #6073 CLOSED (exact head) |
| WT-90 | (detached) | 9406c6e378f4 | Clean | Needs review | No matching PR in snapshot |
| WT-91 | (detached) | 286bc2ef5830 | Clean | Needs review | No matching PR in snapshot |
| WT-92 | (detached) | 9fac0bf6bc95 | Clean | Needs review | ancestor of live main |
| WT-93 | `dispatch/grok/job-59504f6d` | 4c4002bf3f3c | Clean | Needs review | No matching PR in snapshot |
| WT-94 | (detached) | 6009811b89c2 | Clean | Needs review | No matching PR in snapshot |

## 3. Install currency

`synlynk --version` reported `synlynk 0.41.7`. Repository `VERSION` is `0.41.7`. The version strings match.
