# Muse Story Fit: GA Roadmap Calibration Candidates

**Date:** 2026-12-27 · **Goal:** GA v1.0.0 by 2027-01-03 (gh:#6197) · **Source:** `project-docs/grooming_readiness.md` (H1–H6) + `tests/test_muse_harness.py` baseline

## Why this shortlist

Muse's pinned baseline is narrow: roles `builder` + `verifier` only, headless `exec --json --approval-mode`, GH-write enabled, no invented flags. Calibration should therefore use small-to-medium **implement / test / refactor / CLI-plumbing** stories with committed tests, and avoid architect specs, interactive UX, and infra provisioning.

## Options (pending GA roadmap stories)

| Story | Type / Size | Fit |
|---|---|---|
| `story-126d706f`: auto-generate command reference from taxonomy (H5) | docs / small | Strong — deterministic output, verifier-checkable |
| `story-intent-cap`: `synlynk intent capture` primitive (H3) | dev CLI plumbing / small | Strong — scoped builder task with tests |
| `story-43346243`: COMMAND_TAXONOMY module + 58-command classification (H3) | dev / medium | Good — bounded module, test-heavy |
| `story-rd-check`: `synlynk roadmap check` drift gate (H3) | qa / small-medium | Good — verifier-role native |
| `story-e00c8d29`: Core vs Packs CLI-surface split (H5) | dev refactor / medium | Good — second-rung sizing probe |
| `story-a0c6843b`: dispatch resolves live model catalog (H6) | dev / medium | Fair — touches routing; needs preflight care |
| `story-6f97c5a0`: Companion v2.1 interactive REPL (H5) | frontend interactive / large | Poor — streaming REPL UX, not builder-shaped |
| `story-e1eb9005`: GOVERNS taxonomy consolidation (H5) | architect / medium | Poor — architect role, outside Muse roles |
| H2/H2.1 cloud runners, H4 local-harness ops, H1 drag/drop | infra/frontend / large | Poor — provisioning, hardware, interactive UI |

## Recommendation

1. **First:** `story-126d706f` — smallest blast radius, proves executor→verifier pinning end to end.
2. **Second:** `story-intent-cap` + `story-rd-check` — paired builder/verifier calibration on one theme (H3).
3. **Then:** `story-43346243`, then `story-e00c8d29` — step size up to medium refactor only after rungs 1–2 are clean.

## Risks

- **Role overflow:** assigning architect/pm/infra stories to Muse exceeds its `builder/verifier` baseline; keep routing pinned and fail closed.
- **Size creep:** medium+ stories without a committed plan reintroduce redesign risk; require plan-on-file per brainstorm-first policy.
- **Interactive/infra traps:** REPL streaming, cloud provisioning, and GPU-local tasks are unrepresentative calibration signals — exclude them.
- **Thin oracles:** docs-generation tasks pass vacuously without golden files; each calibration story needs an independent committed test, not a self-authored probe.
