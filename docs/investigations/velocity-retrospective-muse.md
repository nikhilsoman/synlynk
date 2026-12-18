# Velocity retrospective — last ~3 weeks (2026-11-25 → 2026-12-16)

Harness: muse. Read-only; no product code changed. All GitHub reads via `gh`
(bot token already in env). `synlynk gh --role dev` was unusable in this
sandbox (`PermissionError` on `~/.synlynk/gh-config/dispatch`), so live dispatch
telemetry below comes from issues, code, and merge timestamps, not the jobs DB.

## 1. Throughput: merges per week + open-to-merge latency

Measured from `gh pr list --state merged` (400-sample, covers 2026-11-09 →
2026-12-16). Week = Monday start, latency = mergedAt − createdAt.

| Week starting | Merged | Median open-to-merge | Mean |
|---|---:|---:|---:|
| 2026-11-09 | 67 | 0.23 h | 0.68 h |
| 2026-11-16 | 54 | 0.26 h | 4.11 h |
| 2026-11-23 | 87 | 0.32 h | 15.07 h |
| 2026-11-30 | 74 | 4.60 h | 40.45 h |
| 2026-12-07 | 94 | 9.01 h | 79.95 h |
| 2026-12-14 (partial, to 12-16) | 24 | 4.69 h | 57.67 h |

Commit volume did **not** collapse: daily commits stay high through December
(e.g. 28 on 12-07, 20 on 12-08, 12–16/day on 12-11 → 12-16). What changed is
**latency and shape**: median open time rose ~40× (0.23 h → 9 h) and the mean
exploded as a long tail of PRs sat open for days. Open backlog on 12-16 is 19
PRs, including stale early-December items (#5671, #5672, #5677, #5682, #5750)
and the release-gate follow-up #5906. So "very slow" reads as *slow to land
and wasteful to land*, not *few commits*.

## 2. Blocked / wasted dispatches by gate class (shares are directional)

No dispatch-funnel telemetry was reachable (canonical state.db is
write-gated; the `/private/tmp` copy holds 1 `daemon_jobs` row; `synlynk gh`
role wrapper is broken in this sandbox). The ordering below is a directional
hypothesis from issue-evidence proxies, not measured funnel percentages (distinct
from Codex's measured `daemon_jobs` proxy). The issue examples establish
specific delays and failure modes; they suggest prominence in issue reports
rather than establishing true funnel shares.

- **Review-dispatch failures (directional issue-evidence rank; largest share not established):**
  #5876 reports a local sample of Claude review dispatches ending
  `FAILED_NOOP_DENIED` ~50% of attempts with no review posted; #5917
  (job-6a592d8b, job-8963aca8) shows the same zero-post exit-0 path with empty
  `permission_denials` — i.e. the model ended its turn, nothing denied it.
  Flow-control PRs fell back to in-session PM review. This evidence is
  consistent with recurring review waste, but does not establish that review
  failures were the largest waste overall.
- **Silent Agy exits:** #5918 — Agy jobs exit in seconds, $0 cost, zero files,
  status `PENDING_VERIFICATION`. Same shape as earlier Agy review timeouts.
- **Mislabeled outcomes:** #5919 — `FAILED_NOOP_DENIED` /
  `succeeded_gh_write_failed` are emitted by the effect verifier, not observed
  denials, so triage chases the wrong cause.
- **Worktree circuit breaker:** #5914 (3× `PREFLIGHT_BLOCKED` on 12-15,
  "150 active (>= 150 limit)"); #5799 earlier `DISPATCH_WORKTREE_CIRCUIT_BREAKER`.
  Cap is `max_worktrees=150` in `synlynk/dispatch_circuit_breaker.py:95`;
  in observe mode `effective_max` stays at the 150 default and ignores
  `flow_control.worktrees.max` (`:114-124`) — only `enforce` mode reads the
  setting. Preflight also tries prune-on-preflight but observe mode only records
  `would_prune`.
- **Stuck BEHIND:** #5624 still OPEN — ~10 PRs persistently BEHIND after 2
  update-branch cycles despite green CI.
- **Roadmap-drift / linkage gates:** #5856 (drift gate blocks on unrelated
  workspace-wide drift with no dec-id); historical Dec-1 triage counts show the
  scale of linkage noise (#5631 `GOVERNS_PHASE_MISSING` 30650 occurrences,
  #5632 preflight 3842, #5634 capacity 484). Recent code hardens linkage to
  fail-closed (`synlynk/dispatch.py:4815-4849`).
- **Harness authEnvironment:** #5847 (Codex sandbox cannot use
  `synlynk gh --role`; reproduced in this session), #5846/#5615 (role-app
  token 401s on push), #5833 (review task silently reroutes harness to
  shadow-only Muse), #5859 (auto-mode classifier blocks pushes).

## 3. The four 2026-12-14 issues (#5887–#5890)

Separating existence, triage state, and submission provenance: (a) all four
issues (#5887–#5890) exist on GitHub (filed 2026-12-14) and have four
`tpm_drafted` rows with no linked stories in canonical `state.db`; (b) they had
zero labels when filed, and received the `triaged` label (plus type and
priority labels) on 2026-12-16; (c) their `synlynk report` submission provenance
is unverified — their titles lack the `[report]` prefix emitted by
`synlynk/report_cmd.py:173` (and they lack `early-adopter`), so issue existence
does not resolve the Codex report's provenance caveat. GitHub labels both #5887
and #5890 `priority:p1` (P1); #5887 is the reports' recommended first priority,
not the only P1. Recommended one-line triage each:

- **#5890 — scan infers parent dir as workspace for nested repos.** Triage:
  `bug`, route to CLI plumbing; fix is a `--root`/opt-in discovery flag.
- **#5889 — scan nests Graphify output (`graphify-out/graphify-out/`).**
  Triage: `bug`, small fix in the Graphify invocation + one integration test
  asserting `.synlynk/graphify-out/graph.json` exists.
- **#5888 — doctor follow-up (config_schema nulls, missing hooks, harness
  health).** Triage: `tech-debt`/UX; split required-vs-optional checks so
  unconfigured harnesses read as unconfigured, not unhealthy.
- **#5887 — schema version 42 masks incomplete migrations (status/doctor
  crash).** Triage: `bug`, recommended first priority of the four (both #5887 and
  #5890 are labeled `priority:p1` on GitHub) — startup-crash path; validate
  schema objects, not just `user_version`, on boot.

## 4. Why TPM and MAINTAINER sweeps are not running

- **Immediate blocker (both): worktree ceiling.** Preflight fails closed at
  150 active worktrees (#5914 evidence string). Until count < limit, dispatches
  — including sweep dispatches — are refused. #5915 archived 139 unmerged
  worktrees (merged 12-16) but the 150-cap trip on 12-15 shows pruning lags
  creation; observe-mode prune only logs `would_prune`.
- **TPM specifically:** authority/admission fencing plus new failure recording
  (#5910, #5911 merged 12-16) suggest the sweep was failing stories faster than
  it advanced them; #5886 pilot series is still open. Unblock: (a) get worktree
  count durably under cap with enforce-mode prune or manual cleanup, (b) rerun
  the #5886 pilot scope only, (c) read `failure_reasons` added by #5910 before
  widening scope.
- **MAINTAINER specifically:** triage issues (#5914, #5799, #5657, #5631…)
  show it is *observing* (filing sentinel findings) but the findings that would
  let it act (push rights #5615/#5846, review identity #5584) are unresolved.
  Unblock: (a) same worktree relief, (b) decide the role-App push/review
  identity path (#5584/#5615) so maintainer fixes are mergeable, otherwise its
  output stays advisory.

"merged-but-unreleased PRs" as a sweep blocker: the concrete case is the
release path — v0.41.0 collateral merged (#5894) with no tag while the
publication gate series (#5896–#5904, #5906 open) changed the rules underneath.
Sweeps that key off `VERSION`/tags see a phantom "released" 0.41.0. Tagging or
explicitly marking 0.41.0 unreleased-in-DB removes the ambiguity.

## 5. Roadmap Studio: what is actually broken

- Code: `synlynk/roadmap_studio.py` (304 lines; `studio_data`,
  approve/hold/revise/drop/reorder/pin), served by `synlynk/viz/server.py`
  `/api/roadmap_studio*`, spec at
  `docs/superpowers/specs/2026-11-15-roadmap-studio-visual-proposal-ui-design.md`.
- **Core logic works:** `tests/test_roadmap_studio.py` 20/20 pass in this
  session.
- **Serving path unverifiable here:** viz route tests
  (`test_viz_roadmap_studio_routes.py`: 14 failed / 7 passed) fail with sandbox
  `PermissionError` on socket bind — environmental, not a product verdict.
  Direct `studio_data('.')` in this sandbox also hits the product-DB
  write-capability gate, so the read path's behavior for a hosted/serve-mode
  caller was not exercised.
- Net: "practically non-functional" is **not confirmed** at the logic layer;
  what is confirmed is (a) no evidence of real pilot usage in issues/docs,
  (b) drag/reorder/pin have no GitHub-comment equivalent (per the module
  docstring, net-new surface), so the Studio is the *only* path for those
  operations and it has no exercised serving evidence in this environment.
  Verdict: functional core, unproven delivery path.

## 6. Verdicts

| Hypothesis | Verdict | Basis |
|---|---|---|
| (1) Hardened GOVERNS adherence slowed execution | **Partly confirmed (directional)** | Issue examples (fail-closed linkage `dispatch.py:4848`, drift gate #5856, BEHIND-retry cap #5624, review gate fallback #5876) establish specific delays and are consistent with the median open-to-merge rise (0.23 h → 9 h), which suggests governance friction contributed, but do not establish that GOVERNS drove the aggregate latency increase (distinct from Codex's measured gate-event proxy) |
| (2) First public release stalled at approval gate | **Confirmed** | #5894 merged 12-15, `VERSION` 0.41.0, latest tag v0.40.0, 196 commits since v0.40.0, zero 0.41.0 tag/release; gate series #5895–#5904 closed design, #5906 still open |
| (3) Four 2026-12-14 issues (#5887–#5890) lacked labels and story promotion | **Partly confirmed (as of 12-14 filing)** | #5887–#5890 exist on GitHub (and have four `tpm_drafted` rows with no linked stories in `state.db`) and had no labels when filed 12-14; the `triaged` label (plus type and priority, with both #5887 and #5890 labeled `priority:p1`) was applied 2026-12-16. Their `synlynk report` submission provenance remains unverified (titles lack the `[report]` prefix emitted by `synlynk/report_cmd.py:173`), so existence does not resolve the Codex report's provenance caveat; #5887 is the recommended first priority, not the only P1. |
| (4) TPM/MAINTAINER stalled by worktree bloat + merged-unreleased | **Partly confirmed** | Worktree cap trip is evidenced (#5914, cap code); merged-unreleased ambiguity is real for 0.41.0 but the sweep blocker is the cap + auth/identity limits, not the tag per se |
| (5) Roadmap Studio practically non-functional | **Refuted as stated** | Core `studio_data` + 20 unit tests pass; serving path untested here (sandbox), not proven broken; usage evidence absent, which is different from broken |

## 7. Ranked fixes (at most 7; invariants preserved, not relaxed)

1. **Relieve the worktree ceiling durably** — enforce-mode prune or scheduled
   prune + lower `worktrees.max` review. Effort S. Risk M (deletion). Preserves
   the cap invariant; only changes enforcement from observe to effective.
2. **Make review publication explicit in the review prompt** (#5917's own ask;
   fixes #5876 class). Effort S. Risk L. Preserves cross-harness review.
3. **Fix status-label fidelity** (#5919: label "model ended turn" distinctly
   from "denied"). Effort S. Risk L. Preserves gates; stops mistriage.
4. **Bound Agy silent exits** (#5918: minimum-evidence contract — non-empty
   turn or explicit failure). Effort M. Risk L. Preserves routing neutrality.
5. **Promote the four drafted backlog entries for #5887–#5890 into linked
   stories** (§3; #5887 first). All four already carry `triaged`; the
   outstanding work is story promotion. Effort S. Risk L. No invariant touched.
6. **Fix the #5856 drift-gate scope** (already scoped per `git log`
   `9d104718`; verify it covers the cited case, don't bypass the gate).
   Effort S. Risk M. Preserves the drift invariant.
7. **Close the 0.41.0 ambiguity**: tag/release through the new approval gate
   (#5906) or record "unreleased" explicitly. Effort M. Risk M. Preserves the
   approval gate; no shortcut publication.

Deliberately not recommended: raising the 150 cap, skipping review/approval
gates, or widening `require_linked_goal` to warn-only for convenience.
