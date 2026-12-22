<!-- generated - source of truth is state.db -->
---
decision_id: dec-80a25680
topic: "Approve docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md: wire cmd_shadow_review_run so Muse shadow reviews dispatch, tag, record, cap and stay off the binding-review path (gh:#5821)"
date: 2026-12-16
panel: [claude, codex, agy]
status: approved
---

## Topic
Approve docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md: wire cmd_shadow_review_run so Muse shadow reviews dispatch, tag, record, cap and stay off the binding-review path (gh:#5821)

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Position: approve, with conditions.**

The spec fixes the right problem. `cmd_shadow_review_run` currently always returns 1. The design wires it without letting a Muse review leak into binding-review evidence.

**Strengths**
- The default is `mode: off`, and a missing or invalid config also means off. Nothing changes until the owner opts in.
- Isolation is checked in several layers, not just by a flag. The job is pinned to Muse, with `purpose='shadow_review'` set before the worker starts. Binding readers exclude that purpose. The `pr check`, `policy check-merge` and shim paths each get a test. The adversarial fixture (forged review target, QA role, permissive upgrade policy) is the right proof.
- Budget accounting reserves $3 per job in a transaction before spawn. Reservations are released only after verified settlement, and uncertain cost keeps the reservation held. That is the correct response to the calibration finding that estimates ran about 60x low.
- It states plainly that a polling breaker cannot prove a hard dollar maximum. It blocks live enablement until an independent bound is verified.
- The rollout is four small TDD PRs, with a bounded smoke review last.
- Scope is disciplined. Promotion to binding authority, `CAP_REVIEW` and merge verdicts are explicitly out, as are the gh:#5833 and gh:#5822 fixes.

**Risks and conditions**
1. **The read-only boundary is the weakest point.** "Externally enforced read-only environment with no GitHub egress" is asserted, but I don't see how it's built on macOS. PR 1 must prove it from the real worker boundary. If it can't be enforced, live modes must stay blocked, as the spec already says.
2. **Scope is large.** The spec covers a reservation state machine, an outbox for pause tickets, ratings projection and three modes. I'd defer `enforce` mode, because it is identical to `observe` plus a shadow-only verdict. Ship `off`, `dry_run` and `observe` first.
3. **The verified baseline cites `8ca2f13b`, but HEAD is `06ba36a4`.** Re-check the line references before PR 1.
4. **The $6/day and $6/sweep caps allow only two jobs.** That is conservative and fine for onboarding. The five-sample advisory floor would take several days, so say so.
5. **The Muse model and pricing source are unnamed.** This is an open owner question, and it blocks live enablement.

**Open questions**
- Approve the $6 caps.
- Name a QA role to file and clear pauses.
- Defer the `enforce` mode semantics.

I recommend approving the spec. Land the default-off PRs first, and treat the isolation proof and the independent $3 execution bound as hard gates before any live Muse launch. Dispatch to Codex or Grok for implementation, and keep a cross-harness reviewer other than Muse.

### codex
[model=default; version=codex-cli 0.174.0]

The design closes a real gap. `cmd_shadow_review_run` checks an estimate and then refuses to launch, while dispatch lacks a dedicated shadow purpose. An explicit Muse pin with no routing or failover, a `shadow_review` tag persisted before launch, and a private verdict tied to the full PR head SHA give QA an auditable comparison against an independently verified binding review. [Design spec](/Users/nikhilsoman/dev/synlynk/docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md) · [Issue #5821 design update](https://github.com/nikhilsoman/synlynk/issues/5821#issuecomment-7735040463)

Binding isolation is the most important acceptance criterion. Require evidence from the actual worker boundary that Muse cannot reach GitHub credentials, write to trusted state, or gain merge authority. At the policy layer, shadow records must contribute zero binding evidence even when they carry forged QA metadata. A legitimate review should produce identical gate results before and after adding shadow records. Apply the same exclusion to routing sample counts and scores so advisory evidence cannot influence binding reviewer selection.

Atomic $3 reservations make the proposed $6 UTC-day and $6 sweep admission limits reasonable within the existing $25 trailing-week ceiling. Keep reservations charged while worker or settlement state is uncertain. Live execution still needs an independently demonstrated $3 per-job ceiling at the verified rate for the selected model. December 12 calibration reported roughly $41 in API-equivalent usage against a $30 budget, with preflight estimates about 60× below observed cost. A polling breaker can detect an overrun after spend has accrued. [Calibration rollup](https://github.com/nikhilsoman/synlynk/issues/5821#issuecomment-7644184213)

**I recommend approving the design for implementation with the default `off`.** Keep live enablement subject to owner sign-off on the model and pricing source, demonstrated worker isolation and spend bounds, and explicit QA ownership and rules for clearing a pause. The first live acceptance step should be a single owner-approved smoke review that reconciles its cost and demonstrates identical binding gate results.

### agy
[model=default; version=1.5.29]

Row 1: Last completed task: N/A (new decision-panel session).
Row 2: Next task from [todo.md](file:///Users/nikhilsoman/dev/synlynk/project-docs/todo.md#L5): `[gh:#5821] Spec: wire cmd_shadow_review_run`.

### Analysis of [2026-12-15-shadow-review-wiring-design.md](file:///Users/nikhilsoman/dev/synlynk/docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md)

**Strengths**
- **Grounded baseline:** The spec accurately reflects the current codebase: [cmd_shadow_review_run](file:///Users/nikhilsoman/dev/synlynk/synlynk/shadow_review.py#L237-L257) is an unwired stub returning `1`, [cli.py](file:///Users/nikhilsoman/dev/synlynk/synlynk/cli.py#L3454-L3470) exposes `shadow-review run/resolve/report`, and [capability_status](file:///Users/nikhilsoman/dev/synlynk/synlynk/capability_probe.py#L83-L99) already classifies shadow-only harnesses as `"shadow"` for `CAP_REVIEW`.
- **Defense-in-depth binding isolation:** Persisting `task_type='shadow-review'` and immutable `purpose='shadow_review'` pre-spawn, launching Muse in an externally enforced read-only boundary without GitHub credentials, egress, or shell grants, and excluding shadow provenance from binding readers, `pr check`, and `policy check-merge` cleanly separates shadow evidence from merge authority. The planned adversarial fixture tests (forged review target, QA role, permissive upgrade policy, and the `gh:#5833` routing case) directly verify this boundary.
- **Pragmatic cost containment:** Given the documented ~60x underestimate in prior Muse calibration, reserving the full $3 per job atomically before spawn—rather than trusting caller estimates—is the right safeguard. Layering $6 UTC-day and $6 sweep caps inside the $25 weekly ceiling, and blocking live modes until an independent execution bound is verified, prevents runaway spend.
- **Phased delivery:** Four small TDD PRs defaulting to `mode: off`, gated by `dry_run` and execution-bound verification, keep rollout risk low.

**Risks and Open Items**
- Three owner decisions remain open in the spec: approving the $6 daily/sweep caps and pause-clearing role; confirming the Muse model, pricing source, and hard execution boundary; and defining `enforce` mode evidence/resume rules.

**Recommendation**
I **recommend approving** [2026-12-15-shadow-review-wiring-design.md](file:///Users/nikhilsoman/dev/synlynk/docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md) so the four-PR TDD implementation can proceed under `mode: off`, **conditioned on** the owner resolving the three open questions—especially verifying the Muse model, pricing source, and hard $3 execution boundary—before enabling `observe` or `enforce` modes.

## Synthesis
Synthesis of the three panel inputs (Claude, Codex, Agy) on approving the shadow-review wiring spec (gh:#5821). I haven't re-read the spec or the code myself, so the file and line references below come from the panelists.

**Where the panel agrees**
- All three recommend approval. The spec is sound, and the scope is disciplined: promotion to binding authority, `CAP_REVIEW` and merge verdicts are explicitly out.
- Default `mode: off` means nothing changes until the owner opts in.
- Isolation is layered. Muse is pinned, `purpose='shadow_review'` is persisted before spawn, and binding readers, `pr check`, `policy check-merge` and routing counts all exclude shadow records. An adversarial fixture (forged review target, QA role, permissive upgrade policy) tests the boundary.
- Cost control is the right shape. A $3 reservation is taken atomically before spawn and held while settlement is uncertain. The $6 UTC-day and $6 sweep caps sit inside the $25 weekly ceiling. This matters because Muse preflight estimates ran about 60× low in the 12-12 calibration.
- A polling breaker cannot prove a hard dollar maximum, so live modes need an independently verified per-job bound.

**Where they differ or add conditions**
- **Read-only boundary (Claude, Codex):** the "externally enforced read-only, no GitHub egress" worker boundary is asserted but not shown to be buildable on macOS. PR 1 must prove it from the real worker boundary.
- **Scope (Claude):** defer `enforce` mode, since it only adds a shadow-only verdict on top of `observe`. Agy lists its semantics as an open question. I take Claude's view: ship `off`, `dry_run` and `observe`.
- **Baseline drift (Claude):** the spec cites `8ca2f13b`, but HEAD is `06ba36a4`. Re-verify the line references before PR 1.
- **Sample floor (Claude):** with two jobs per day, the five-sample advisory floor takes several days to reach. That is acceptable for onboarding.
- **Open owner items:** the $6 caps, the Muse model and pricing source, and which QA role files and clears pauses. Agy and Claude both flag these as blocking live enablement.

**Acceptance criteria for implementation**
1. Land the four TDD PRs with `off` as the default. Dispatch implementation to Codex or Grok. Review cross-harness, with a reviewer that is not Muse.
2. PR 1 includes proof of the worker isolation boundary and the zero-binding-evidence property: gate results are identical before and after shadow records are added.
3. Live use is blocked until an independent $3 per-job execution bound is verified for the chosen model.
4. The first live run is a single owner-approved smoke review. Its cost is reconciled and it shows identical binding gate results.

Decision: Approve `docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md` for implementation. Ship `off`, `dry_run` and `observe` first, and defer `enforce` mode. The default stays `mode: off`. Re-verify the spec's baseline against HEAD `06ba36a4` before PR 1. Live Muse launches stay blocked until the owner names the model and pricing source, approves the $6 caps, assigns a QA role to own pause clearing, and the worker isolation and independent $3 per-job bound are demonstrated. The first live step is one owner-approved smoke review.

## Decision
Decision: Approve `docs/superpowers/specs/2026-12-15-shadow-review-wiring-design.md` for implementation. Ship `off`, `dry_run` and `observe` first, and defer `enforce` mode. The default stays `mode: off`. Re-verify the spec's baseline against HEAD `06ba36a4` before PR 1. Live Muse launches stay blocked until the owner names the model and pricing source, approves the $6 caps, assigns a QA role to own pause clearing, and the worker isolation and independent $3 per-job bound are demonstrated. The first live step is one owner-approved smoke review.

> Signatures: see 2026-12-16-approve-docs-superpowers-specs-2026-12-1.json
