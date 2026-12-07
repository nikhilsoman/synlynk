# Muse Harness Parity & Instruction Drift — Design Spec

**Date:** 2026-12-01
**Status:** Draft — pending Decide panel review
**Issue:** #5621
**Author:** Muse (Meta) — parity investigation 2026-12-01
**Audience:** Internal — synlynk harness policy + instruction generation
**Related:** #5618 (v0.39.7/latest hijack), #5619/PR #5620 (maintainer _qa role), `docs/superpowers/specs/2026-11-13-synlynk-constitution-charter-governance-design.md` (law 0–3 + citation gate)

---

## 1. Problem Statement

`PR #5620` (`fix/maintainer: qa token flat-file gh:#5619`) exposed that **Muse** cannot perform the repo's canonical headless flow (`synlynk pr check` + `policy check-merge --role qa` + `gh pr review --approve` inside its own dispatch) without falling back to manual `synlynk gh --role qa` on the host.

`synlynk dispatch --requires-gh-write --task "Review PR #5620" --issue 5619 --task-type review` as Muse failed at preflight in 6 retries:
- `Error: Dispatch blocked — preflight failed: no linked GOVERNS goal` (governs_authority `enforce`)
- `Permission denied: .../workspaces/synlynk/state.db` → required `SYNLYNK_ALLOW_STATE_DB_FALLBACK=1` → `Operation not permitted: .registry.json.lock (com.apple.provenance)`
- Routed `codex (local oMLX unreachable) → qa/codex, worktree sparse` — Muse never routed

Manual fallback via host `qa` (`synlynk-synlynk-qa[bot]` APPROVED, 7/7 checks pass, `cleared to merge`) succeeded and the PR later merged at `2026-12-01T11:12:22Z`. The dispatch path, not the code fix, was broken.

Root cause is structural, not one-off permission: **Muse has no `MUSE.md` / `.agents/muse.json`** to receive the `<!-- synlynk:harness ... -->` managed block that injects `PR Review Discipline`, `Headless Execution Contract`, `Active Dispatch Flags`, etc. It is `not_yet_calibrated` (`muse n=1` excluded from 2026-10-14 `AVG(quality)` ranking), `can_gh_write:false`, and only a fallback for `implement` (`gh:#2554`).

Every law referenced by the Constitution (`synlynk/constitution` — Laws 0–3 + Intent-Based Engineering invariant) hence has a blind spot: Muse's instructions cite nothing, and the drift gate (`constitution_authority.require_citation` `observe` mode) cannot flag it.

---

## 2. Current State (verified 2026-12-01)

- **Instruction files:** `AGENTS.md` `tool=codex` + harness `v0.167.0`, `CLAUDE.md` `tool=claude` + harness `v2.1.322` (`Your Role: pm,review,deploy`), `GEMINI.md` `tool=agy` + harness `v2.0.0` — all carry the shared `AI_INSTRUCTIONS.md` plus per-harness block. **No `MUSE.md`**; generic `AI_INSTRUCTIONS.md` (`tool=universal`) is the only file Muse reads.
- **Agent configs:** `.agents/codex.json` (`o4-mini`, `exec - -s workspace-write`), `.agents/claude.json` (`claude-sonnet-4-6`, `--print --dangerously-skip-permissions`), `.agents/agy.json` (`unknown`), `.agents/grok.json` (`grok-3`, `--yes --model grok-3`). **No `.agents/muse.json`.**
- **Policy:** `.synlynk/policy.json` `task_allocation` lists `muse` only as fallback for `implement` (note `gh:#2554` pending calibration); `gh_write` `harness: codex` fallback `grok,muse,claude,agy`; `capability_policy: {not_yet_calibrated:[grok,muse], can_gh_write:{muse:false}, generator_status: manual}`; `merge_authority: can_merge:[qa]`, `cross_harness_review_required_mode: observe`; `governs_authority: require_linked_goal:true mode:enforce` (gh:#1990/#5119); `permission_profiles: dev,qa,pm,architect,tpm,maintainer,designer,marketing` — **no `muse` profile**.
- **Capability:** 2026-10-14 `capability_ratings` 14-day `AVG(quality) n>=5`: `codex 9.04 n=410, grok 8.55 n=176, claude 8.19 n=170, agy 7.58 n=89; local n=2 muse n=1 excluded`.
- **Dispatch contracts:** `HARNESS_CAPABILITY_BASELINES` in `synlynk/_constants.py` is deterministic headless per harness; the reviewer's own dispatch must merge (RCA #2149, `CLAUDE.md:236`). Muse has no entry, so no `approval:never` / `--dangerously-skip-permissions` equivalent.
- **GOVERNS:** `spec 2026-11-18` mandates `Plan committed → generate GOVERNS-linked stories immediately`; Claude Home Conductor does; Muse's review dispatch had `--issue 5619` but no `--story` link, so `enforce` blocked before harness flags.
- **State/registry:** `synlynk doctor` / `dispatch` Canonical `state.db` permission + `.registry.json.lock com.apple.provenance` on Muse host — Claude documents `GH_TOKEN` shim (`CLAUDE.md:9-10`) and `SYNLYNK_ALLOW_STATE_DB_FALLBACK`; Muse has no harness note.

---

## 3. Goals

1. Muse achieves parity for `review` + `gh_write` dispatched jobs: `synlynk pr check` + `policy check-merge --role qa` + `gh pr review --approve` + `gh pr merge` inside its own dispatch, without host-auth fallback, matching Agy/Codex/Grok/Claude.
2. The Constitution drift gate can see Muse: every harness clause cites a law (`<!-- constitution: law-N -->`), so orphaned laws/clauses are detectable for Muse as for others (starts `observe`, later `enforce`).
3. `auto` routing can pick Muse for `review`/`gh_write` once it clears `n≥5` calibrated jobs, without a silent re-ranking.

## 4. Non-Goals

- Changing the `governs_authority` enforcement level for all harnesses (stays `enforce`).
- Building `gh:#1992` host-auth audit log or `gh:#1993` capability report aggregation — extension points only.
- Re-measuring 2026-10-14 scores or promoting Muse to primary for any task type without `n≥5` samples.

---

## 5. Design

### 5.1 `MUSE.md` (new, `tool=muse`, synlynk-managed)

Template from `GEMINI.md` / `CLAUDE.md` Harness block, versioned `v1.x`:

```
<!-- synlynk:start version="0.23.0-dev" tool="muse" -->
# synlynk Muse Instructions
## Identity & Attribution <!-- constitution: law-1 -->
- Engine: muse-spark
- Commit trailer: Co-Authored-By: Muse Spark <noreply@meta.com>
- Branch prefix: feat/muse/ or fix/muse/
## Domain Ownership | CLI Plumbing | Refactoring | Testing | Home Conductor fallback |
## Shared synlynk Protocol — Load AI_INSTRUCTIONS.md (GOVERNS, worktree, live-issues, cost, Herdr)
<!-- synlynk:end -->
<!-- synlynk:harness v1.x verified:YYYY-MM-DD -->
# Harness Instructions (synlynk-managed — do not edit)
## Headless Execution Contract <!-- law-3 --> pipe / --version / native flush
## Active Dispatch Flags <!-- law-3 --> Valid: --model --effort ; Invalid: --dangerously-bypass...
## Network Dependencies <!-- law-0 --> None required
## PR Review Discipline <!-- law-2 --> (1-8 steps verbatim from CLAUDE.md: law-2) — non-authoring qa/architect, synlynk pr check in worktree, reviewer merges, ≤2 update-branch, cross-harness+model, 100% GOVERNS, host-auth off-limits
## Capability-Based Task Allocation <!-- law-3 + intent-invariant --> (same table, Muse now listed as fallback for impl/test + 5th gh_write priority after agy, note gh:#2554)
## Herdr Workspace Protocol, Cost Visibility, Repo Hygiene (verbatim)
## GOVERNS story-link checklist <!-- intent-invariant --> Plan committed → synlynk story create --goal <goal> --title "gh:#N" before dispatch; review dispatch requires --story <id> or --as-agent qa with story link
```

Each section carries `<!-- constitution: law-N -->` citations so `constitution_authority.require_citation` sees Muse.

### 5.2 `.agents/muse.json` (new)

```json
{"agent":"muse","harness":"muse","model":"muse-spark","dispatch_flags":["exec","--model","muse-spark"],"network_deps":{"required_endpoints":[]}}
```

`synlynk harness list` then shows Muse with flags; `dispatch --as-agent muse --force-harness muse` becomes addressable.

### 5.3 Policy deltas (`.synlynk/policy.json`)

- `capability_policy.eligibility.muse.can_gh_write: true` once Muse has `n≥5` review/gh_write samples, or immediately as 5th priority in `GH_WRITE_HARNESS_PRIORITY` (`codex,grok,claude,agy,muse`) with note `muse pending calibration, fallback only`. No silent re-ranking — `policy.json` + `docs/harness-capability-baseline.md` + `README.md:15` updated together.
- Add `permission_profiles.muse` mirroring `dev` (read_file, write_file, replace_file_content, run_command:pytest/python/git status/diff, run_command:synlynk pr check, gh pr view/review, synlynk policy check-merge) with `prohibited: [network, modify_git_config, host_files]` — same as Agy/Claude codex read-only review profiles.
- `conductor_authority` — optionally add `muse` for Home Conductor rotation (or keep `claude,agy,codex,grok` primary; Muse as fallback like `implement` table).
- Keep `governs_authority.require_linked_goal_mode: enforce` and `merge_authority.cross_harness_review_required_mode: observe` — no change, just Muse now meets them.

### 5.4 Verification (parity proof)

- `SYNLYNK_ALLOW_STATE_DB_FALLBACK=1 synlynk dispatch --task "Review PR #<N>" --story <story-id-linked-to-goal> --requires-gh-write --task-type review --as-agent qa auto` — expected `Routing to: muse` once Muse clears `n≥5` review samples; before that, `fallback: muse` appears in routing trace.
- `synlynk pr check` in Muse worktree → `qa gate green` (no `PR CHECK DEGRADED` due to state DB — `muse` harness add fixes `resolve_github_apps_dir` + `synlynk doctor` repair).
- `synlynk gh --role qa -- pr review --approve` + `policy check-merge --role qa` + `gh pr merge` succeed inside Muse dispatch without `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH`.

---

## 6. Risks & Mitigations

- **Noisy 11-issue burst** if Muse immediately flips to `promote` — mitigation: keep Maintainer `dry_run` defaults (Issue #5621 decision), Muse parity does not change them; Muse simply *can* promote when workspace sets `maintainer_autonomy` to `promote`.
- **Provenance `n=1` noise** — mitigation: Muse stays `not_yet_calibrated` until 5 merged review PRs, with `observe` mode for cross-harness check.
- **com.apple.provenance lock** — mitigation: `synlynk harness add --harness muse` reprovisions, or document `FALLBACK` wrapper as Claude does.

## 7. Out of Scope / Deferred

- `gh:#1992` host-auth audit, `gh:#1993` capability report generator, fetched `n≥5` recalibration — extension points only.
- Changing `governs_authority` to `observe` for Muse alone — violates law-invariant uniformity.
