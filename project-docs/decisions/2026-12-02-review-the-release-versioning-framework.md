<!-- generated - source of truth is state.db -->
---
decision_id: dec-0fbbe204
topic: "Review the release & versioning framework redesign spec at docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md (branch chore/release-framework-spec, gh:#5647). Assess: (1) does the release-pipeline/CI-guard design (Section 4) durably fix the gh:#5618 mistagging/latest-resolution bug and the PyPI silent-skip gap; (2) is the roadmap arc_version decoupling (Section 5) safe and sufficiently decoupled from GOVERNS mechanics; (3) is the dispatch-preflight GOVERNS-linkage-vs-roadmap-placement gate split (Section 6) correct and does it protect autonomous dispatch velocity without weakening GOVERNS enforcement; (4) is the dual-lifecycle provenance-contract/publish-target generalization (Section 7) appropriately scoped, not over-engineered; (5) is the poly-repo release_requirements shape (Section 8) additive/safe as a data-model-only change; (6) is the rollout order (Section 10) sound. Flag any contradictions, scope risks, or missing edge cases. Verdict: approve / approve-with-changes / reject, with reasoning."
date: 2026-12-02
panel: [agy]
status: approved
---

## Topic
Review the release & versioning framework redesign spec at docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md (branch chore/release-framework-spec, gh:#5647). Assess: (1) does the release-pipeline/CI-guard design (Section 4) durably fix the gh:#5618 mistagging/latest-resolution bug and the PyPI silent-skip gap; (2) is the roadmap arc_version decoupling (Section 5) safe and sufficiently decoupled from GOVERNS mechanics; (3) is the dispatch-preflight GOVERNS-linkage-vs-roadmap-placement gate split (Section 6) correct and does it protect autonomous dispatch velocity without weakening GOVERNS enforcement; (4) is the dual-lifecycle provenance-contract/publish-target generalization (Section 7) appropriately scoped, not over-engineered; (5) is the poly-repo release_requirements shape (Section 8) additive/safe as a data-model-only change; (6) is the rollout order (Section 10) sound. Flag any contradictions, scope risks, or missing edge cases. Verdict: approve / approve-with-changes / reject, with reasoning.

## Panel Inputs

### agy
[model=default; version=1.5.21]

### Decision Panel Assessment

1. **Release Pipeline & CI Guards (§4):** Computing max-semver across non-draft, non-prerelease releases in `fetch_latest_remote_version` durably fixes gh:#5618 (though once all releases are fetched, short-circuiting to `/latest` is redundant). The provenance marker and three tag guards (monotonicity, duplicate-commit, `VERSION`-match) cleanly prevent mistagging. **Gap:** §1 diagnoses the `vars.PYPI_PUBLISH != 'true'` silent no-op in [release-pypi.yml](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/.github/workflows/release-pypi.yml#L46-L58) as the PyPI gap root cause, yet §4 never explicitly states removing that toggle or failing closed when disabled. Additionally, §4's atomic local sequence includes publishing to targets while CI also triggers on `push: tags: v*`—clarify that CI owns the PyPI OIDC upload rather than running it twice.

2. **Roadmap `arc_version` Decoupling (§5):** GOVERNS linkage is unaffected, **but `arc_version` is not purely cosmetic everywhere**: [tpm_sweep.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/tpm_sweep.py#L1059) queries `roadmap_arcs WHERE version=?` against `rel_ver`, and [gh_sync.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/gh_sync.py#L137) reads `roadmap_arcs.version` for milestone sync. Relabeling to `arc-1` requires updating or auditing those callers alongside the migration.

3. **Dispatch-Preflight Gate Split (§6):** Correct and high-leverage. Keeping GOVERNS story→goal linkage as a hard block while moving roadmap placement to asynchronous `governs reconcile-unplaced` / `sweep` curation unblocks autonomous dispatch without weakening GOVERNS enforcement or role-charter scoping.

4. **Dual-Lifecycle Generalization (§7):** Appropriately scoped. Separating the reusable tag/guard provenance contract from pluggable publish targets is clean, and deferring implementation to follow-on issues avoids over-engineering the immediate fix.

5. **Poly-Repo `release_requirements` (§8):** Safe and additive as a data-model-only change (`{repo_id: min_version_or_tag}`), leaving single-repo goals unchanged.

6. **Rollout Order (§10):** Minor ordering contradiction—item 1 (`story-dcb4fc91`) is explicitly blocked on item 2 (preflight gate split). Swap items 1 and 2 in the rollout list.

**Verdict: `approve-with-changes`.** The architecture is sound and directly addresses the velocity and release-integrity failures. Before or during execution, update [the spec](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md) to: (a) explicitly fail closed on `vars.PYPI_PUBLISH` and clarify CI vs. CLI publish ownership, (b) include `tpm_sweep.py`/`gh_sync.py` in the §5 relabeling migration scope, and (c) swap §10 items 1 and 2.

## Synthesis
### Synthesized Decision Panel Assessment

Reviewing [the release & versioning framework redesign spec](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md) (`gh:#5647`):

1. **Release Pipeline & CI Guards (§4):** Computing max-semver across non-draft, non-prerelease releases in `fetch_latest_remote_version` durably fixes `gh:#5618` (though short-circuiting to `/latest` after already fetching all releases is redundant). The tag provenance marker and three CI guards (monotonicity, duplicate-commit, `VERSION`-match) cleanly prevent mistagging. **Gaps to address:**
   - §1 diagnoses the `vars.PYPI_PUBLISH != 'true'` silent no-op in [release-pypi.yml](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/.github/workflows/release-pypi.yml#L46-L58) as the PyPI gap root cause, yet §4 never explicitly specifies removing that toggle or failing closed when disabled.
   - §4's atomic local sequence includes publishing to configured targets while CI also triggers on `push: tags: v*`; clarify that CI owns the PyPI OIDC upload rather than running it twice.

2. **Roadmap `arc_version` Decoupling (§5):** GOVERNS linkage and Proposal Studio are unaffected because they key on `goal_id`/`story_id`. However, `arc_version` is not purely cosmetic everywhere: [tpm_sweep.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/tpm_sweep.py#L1059) queries `roadmap_arcs` (`version=?` against `rel_ver`, and `goals.arc_version` at [line 1070](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/tpm_sweep.py#L1070)), and [gh_sync.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/gh_sync.py#L137) reads `roadmap_arcs.version` for milestone sync. Auditing and updating these callers must be part of the §5 migration scope.

3. **Dispatch-Preflight Gate Split (§6):** Correct and high-leverage. Keeping GOVERNS story→goal linkage as a hard block while moving roadmap placement to asynchronous `governs reconcile-unplaced` / `governs sweep` curation protects autonomous dispatch velocity without weakening GOVERNS enforcement or role-charter scoping.

4. **Dual-Lifecycle Generalization (§7):** Appropriately scoped. Separating the workspace-agnostic provenance contract from pluggable publish targets is clean, and deferring implementation to follow-on issues avoids over-engineering.

5. **Poly-Repo `release_requirements` (§8):** Safe and additive as a data-model-only change (`{repo_id: min_version_or_tag}`), leaving single-repo goals unchanged.

6. **Rollout Order (§10):** Contradictory as written—item 1 (`story-dcb4fc91`) is explicitly blocked on item 2 (the preflight gate split). Swap items 1 and 2.

Decision: Approve with changes — update [2026-12-02-release-versioning-framework-design.md](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md) to (a) fail closed on or remove `vars.PYPI_PUBLISH` and clarify CI vs. CLI PyPI publish ownership in §4, (b) include [tpm_sweep.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/tpm_sweep.py#L1059) and [gh_sync.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/gh_sync.py#L137) in the §5 relabeling migration scope, and (c) swap §10 rollout items 1 and 2 so the preflight gate split lands first.

## Decision
Decision: Approve with changes — update [2026-12-02-release-versioning-framework-design.md](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md) to (a) fail closed on or remove `vars.PYPI_PUBLISH` and clarify CI vs. CLI PyPI publish ownership in §4, (b) include [tpm_sweep.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/tpm_sweep.py#L1059) and [gh_sync.py](file:///Users/nikhilsoman/dev/synlynk/.claude/worktrees/chore-release-framework-spec/synlynk/gh_sync.py#L137) in the §5 relabeling migration scope, and (c) swap §10 rollout items 1 and 2 so the preflight gate split lands first.

> Signatures: see 2026-12-02-review-the-release-versioning-framework.json
