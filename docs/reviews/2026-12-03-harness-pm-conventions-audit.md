# Harness and PM Convention Audit

**Story:** `story-issue-931`  
**Date:** 2026-12-03  
**Scope:** `synlynk`, `rxcc`, and `cc-videoreframing`

## Outcome

The three repositories do not currently implement one shared harness/PM
convention. `synlynk` is the current reference, but its conventions have not
been propagated consistently to the two product repositories. The main drift
is version skew, duplicated generated instruction blocks, and an RxCC-specific
Codex workflow that narrows Codex to testing without clearly declaring that it
overrides the shared PM/dispatch protocol.

## Evidence matrix

| Convention | synlynk | rxcc | cc-videoreframing |
|---|---|---|---|
| Universal instruction version | `0.23.0-dev` | `0.20.0` generated block; no universal file in the inspected root | `0.12.0` |
| Codex instruction version | `0.23.0-dev` / harness `0.167.0` | `0.20.0` generated block plus product-specific testing rules | `0.20.0` / harness `0.20.0` |
| Home vs. Away model | Present and current | Present in generated block | Present in generated block |
| PM/TPM/Architect ownership | Explicit in shared protocol | Product file says Codex owns testing; generated block still grants Home-Conductor PM duties | Explicit in generated block; Claude file separately grants PM duties |
| Branch convention | `feat/codex/*`, `fix/codex/*` | Product rule says `test/codex/*`; generated block says `feat/codex/*` / `fix/codex/*` | `feat/codex/*`, `fix/codex/*` |
| Document convention | Repo-wide `docs/` plus shared project-doc discipline | Flat `/docs/` assessment/spec/plan naming | Shared project-doc discipline; no equivalent flat-doc rule |
| GitHub write routing | Codex first, then Grok, Claude, Agy | Not declared in the inspected Codex product section | Stale fallback text says Codex, Claude/Agy; Grok is explicitly excluded |
| Generated-block duplication | One current top-level block | Shared block appears after product-specific rules | Shared block is duplicated in `AGENTS.md`, `CLAUDE.md`, and `GEMINI.md` |

## Findings

### P0: no single source of truth for generated instruction versions

The repositories advertise three different universal versions (`0.23.0-dev`,
`0.20.0`, and `0.12.0`) and at least two harness versions. A dispatched worker
can therefore receive materially different lifecycle, routing, and cost
instructions solely because it was launched from a different repository.

### P1: RxCC has a real ownership contradiction

RxCC's product-specific section says Codex owns testing and must not pick up
backend, infrastructure, frontend, data, mobile, or design work. Its later
generated block still describes the session as a Home Conductor that assumes
PM, TPM, and Lead Architect duties and drives the full implementation-to-merge
lifecycle. The file needs an explicit mode boundary: product ownership rules
apply to work in RxCC; shared PM duties apply only to an interactive conductor
session, not to an away worker.

### P1: branch naming is contradictory in RxCC

The product workflow requires `test/codex/<name>`, while the generated block
requires `feat/codex/<description>` or `fix/codex/<description>`. This is
operationally unsafe because branch naming is part of automated routing and PR
triage. One repository-level rule must win.

### P1: stale GitHub routing guidance remains in product repos

`cc-videoreframing` still contains the historical “Claude/Agy fallback” and
“Grok dispatch sandbox denies shell” guidance. The current synlynk policy routes
GitHub writes Codex first, then Grok, Claude, and Agy. Product instruction files
should reference the shared policy rather than copy a dated capability finding.

### P2: duplicated generated blocks increase drift risk

`cc-videoreframing` repeats the harness block in several role files, and RxCC
embeds generated instructions after product-specific instructions. Updates to
session lifecycle, cost logging, or GitHub identity can therefore land in one
copy and not another.

## Standardization contract (1.0)

The following should be treated as the cross-repository baseline:

1. `AI_INSTRUCTIONS.md` is the universal protocol source; role files contain
   only role ownership, product constraints, and a pointer to that protocol.
2. Every repository must publish the same `synlynk:start` version and harness
   block version. The version is bumped centrally and propagated together.
3. Home Conductor (interactive) and Away Worker (dispatched) duties are
   explicit and mutually exclusive. Product ownership constraints apply to
   Away Workers and cannot silently grant PM authority.
4. Each repository declares exactly one branch-prefix rule. Product-specific
   prefixes are allowed only when they are recorded as the repository override
   in the role file.
5. GitHub-write routing and capability findings are referenced from the
   shared policy; dated historical exceptions are not copied into product role
   files.
6. Generated instruction blocks occur once per file. A CI/preflight check must
   fail when a role file contains multiple `synlynk:start` or `synlynk:harness`
   blocks.
7. Any convention change must include a small parity test or preflight check
   in the owning repository and a verification note in its audit report.

## Recommended follow-up

This audit is documentation-only. The next implementation story should
regenerate the three repositories from the standardization contract, resolve
RxCC's branch-prefix choice with its PM, and add a cross-repository instruction
parity check. No source or test files were changed in this audit.
