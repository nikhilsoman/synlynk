<!-- generated - source of truth is state.db -->
---
decision_id: dec-31a9458c
topic: "Record the compliance hardening for the accepted native-skill spec. Seated today: claude and grok only.

Not seated, and do not invent a vote for them:
- Agy: RESOURCE_EXHAUSTED, HTTP 429, not retryable, probed 2026-12-10 and still exhausted.
- Codex: usage limit hit on 2026-12-11. The CLI said try again at 2026-12-13 22:52. Codex did sit on 2026-12-10 and its printed synthesis agreed with the six points below. That is prior evidence, not a vote in this sitting.

This round decides whether to amend docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md with the following, or to cut items.

Adopt as written:
1. Canonical tree stays skills/synlynk/<skill>/SKILL.md. synlynk init is the only installer. It copies each skill directory into .claude/skills/ and .agents/skills/. Copies, not symlinks. Installed copies are generated and never hand-edited.
2. Every SKILL.md must pass skills-ref validate: name 1-64, lowercase letters digits hyphens, no leading trailing or double hyphen, name equals directory, description 1-1024 characters and says what the skill does, when to use it, and when not to (Use when / Not for).
3. CI fails if any inventory skill is missing, if skills/ is absent from the sparse cone, if a temp install does not match source, if any synlynk command named in a skill is missing from COMMAND_TAXONOMY, if pack-wide name+description text exceeds 6000 characters, if any SKILL.md exceeds 500 lines, or if using-synlynk exceeds about 80 lines. Fence card and CLI gates are tested with no loader.
4. The 108-command index lives in using-synlynk/references/commands.md, generated from COMMAND_TAXONOMY. SKILL.md links it in one line. SessionStart injects only a short pointer, not the index. synlynk --help remains the index for a host with no loader.
5. init detects a same-name skill already installed, warns, and does not overwrite it.
6. A namespaced synlynk plugin (/synlynk:skill) stays Stage 2. It does not block Stage 0. Grok, Muse, and local stay on the fence card plus the CLI.

Question: adopt this amendment, adopt with named cuts, or reject it. State the decision in the last paragraph."
date: 2026-12-11
panel: [claude, grok]
status: approved
---

## Topic
Record the compliance hardening for the accepted native-skill spec. Seated today: claude and grok only.

Not seated, and do not invent a vote for them:
- Agy: RESOURCE_EXHAUSTED, HTTP 429, not retryable, probed 2026-12-10 and still exhausted.
- Codex: usage limit hit on 2026-12-11. The CLI said try again at 2026-12-13 22:52. Codex did sit on 2026-12-10 and its printed synthesis agreed with the six points below. That is prior evidence, not a vote in this sitting.

This round decides whether to amend docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md with the following, or to cut items.

Adopt as written:
1. Canonical tree stays skills/synlynk/<skill>/SKILL.md. synlynk init is the only installer. It copies each skill directory into .claude/skills/ and .agents/skills/. Copies, not symlinks. Installed copies are generated and never hand-edited.
2. Every SKILL.md must pass skills-ref validate: name 1-64, lowercase letters digits hyphens, no leading trailing or double hyphen, name equals directory, description 1-1024 characters and says what the skill does, when to use it, and when not to (Use when / Not for).
3. CI fails if any inventory skill is missing, if skills/ is absent from the sparse cone, if a temp install does not match source, if any synlynk command named in a skill is missing from COMMAND_TAXONOMY, if pack-wide name+description text exceeds 6000 characters, if any SKILL.md exceeds 500 lines, or if using-synlynk exceeds about 80 lines. Fence card and CLI gates are tested with no loader.
4. The 108-command index lives in using-synlynk/references/commands.md, generated from COMMAND_TAXONOMY. SKILL.md links it in one line. SessionStart injects only a short pointer, not the index. synlynk --help remains the index for a host with no loader.
5. init detects a same-name skill already installed, warns, and does not overwrite it.
6. A namespaced synlynk plugin (/synlynk:skill) stays Stage 2. It does not block Stage 0. Grok, Muse, and local stay on the fence card plus the CLI.

Question: adopt this amendment, adopt with named cuts, or reject it. State the decision in the last paragraph.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Analysis**

The six points are mostly mechanical consequences of constraints the spec already accepts, so I'd keep most of them. I haven't opened the spec file, so this rests on the topic text alone. Two items carry real risk.

**Keep as written (1, 2, 4, 5):**
- **Point 1.** Copies rather than symlinks is the right call. Symlinks break on Windows and on sparse worktrees. A single installer, `synlynk init`, stops the installed copies drifting. The "generated, never hand-edited" rule is only enforceable because point 3 includes the temp-install-matches-source check.
- **Point 2.** The `skills-ref validate` constraints are the loader's own contract. Skipping them risks skills that silently fail to load. The "Use when / Not for" requirement is cheap and improves routing.
- **Point 4.** Generating the 108-command index from `COMMAND_TAXONOMY` removes a hand-maintained list, which would drift. Injecting only a pointer at SessionStart keeps the context budget intact. The CLI stays the fallback for hosts with no loader.
- **Point 5.** Warn and don't overwrite is the minimum safe behavior for a tool writing into user directories.

**Cut or soften (3, partly):**
- "using-synlynk exceeds about 80 lines" is too soft to be a CI gate. A fuzzy "about" produces flaky or arbitrary failures. Either set a hard number, such as 80, or drop it and rely on the 500-line gate plus review.
- The 6000-character pack-wide name+description cap is useful as a budget. It should be one named constant, with a note that it is a synlynk budget and not a loader limit. That way nobody mistakes it for a spec requirement.
- "If skills/ is absent from the sparse cone" is a good gate. It reflects the dispatch-worktree sparse-checkout failures already in memory.

**Point 6:** Keep it. Deferring the namespaced plugin to Stage 2 stops a blocker from creeping into Stage 0. Grok, Muse, and local staying on the fence card plus the CLI is consistent with the harness-parity goal.

**Process notes**
- Only claude and grok are seated. Codex's 2026-12-10 agreement is prior evidence and shouldn't count as a vote. Agy has no vote. The record should say so plainly.
- Nothing here is irreversible. A docs amendment can be revised once Codex returns on 2026-12-13.

**Decision:** Adopt with named cuts. Adopt points 1, 2, 4, 5, and 6 as written. Adopt point 3 with one change: replace "about 80 lines" with a hard limit, or drop that single gate. Record the 6000-character cap as a synlynk budget constant. Record the seating as claude and grok only, with Agy and Codex unseated and no votes attributed to them.

### grok
[model=default; version=grok 1.0.92 (b06756fd6256) [stable]]

I'll read the native-skill spec and the compliance constraints those six points touch, then give a seated recommendation.

The accepted surface spec already fixes the canonical tree, the sparse-cone test, a thin `using-synlynk`, `synlynk init` as the installer, Stage 2 plugin install as deferred, and the no-loader path as the fence card plus the CLI. These six points turn that into checks CI can fail. I adopt them, with one change to item 5.

The tree stays `skills/synlynk/<skill>/SKILL.md`. Init is the only installer and writes real copies into `.claude/skills/` and `.agents/skills/`. Copies survive a sparse worktree and a host whose skill path is not the repo. Marking those copies generated matches the rule that instruction files are generated pointers. `skills-ref validate` is the right frontmatter contract: name shape, name equals directory, and a description that states the task, when to load the skill, and when not to. The pack-wide 6000-character name-plus-description budget and the 500-line body cap make that contract enforceable. Record the `using-synlynk` cap as 80 lines so the gate is an integer.

Item 4 closes a contradiction already in the accepted text. Catalog reach puts all 108 commands on an index, and the same spec says `using-synlynk` stays thin and is what SessionStart injects. A generated `using-synlynk/references/commands.md`, fed from `COMMAND_TAXONOMY` and linked in one line, keeps the index reachable on demand. SessionStart carries the pointer. A host with no loader — the Grok, Muse, and local path this spec already chose — uses `synlynk --help` as that index. CI fails when a skill names a command absent from the taxonomy, when `skills/` is missing from the sparse cone, when a temp install differs from source, or when the fence card and CLI gates are not tested with no loader. Those are the 2026-12-09 conditions, stated as failures.

Item 6 holds the original Stage 2 boundary. A namespaced `/synlynk:skill` plugin does not ship in Stage 0 and does not block it. The fork still does not modify the installed Superpowers plugin.

Item 5, as written, blocks the only installer from updating its own output. A same-name directory is the common case: a previous `synlynk init`, or another skill that shares a ceremony name. A blanket warn-and-skip leaves a stale generated copy in place while CI treats the source as installed.

**Decision.** Adopt the amendment with one named cut to item 5. Init refreshes a destination only when provenance shows that copy came from `synlynk init` and the source digest differs. A same-name skill without that provenance is warned and left untouched. Items 1, 2, 3, 4, and 6 are adopted as written, with the `using-synlynk` cap recorded as 80 lines. This sitting is Grok. Agy is absent, exhausted since the 2026-12-10 probe. Codex is absent until 2026-12-13 22:52. Codex's 2026-12-10 agreement is prior evidence, not a vote here.

## Synthesis
Decision: Adopt with named cuts.

**Seating.** Only claude and grok sat. Agy is unseated (RESOURCE_EXHAUSTED, HTTP 429, last probed 2026-12-10). Codex is unseated (usage limit, retry after 2026-12-13 22:52). Codex's 2026-12-10 synthesis agreeing with the six points is prior evidence only. It is not a vote, and the record should not count it as one.

**Where the two seated votes agree.** Both adopt points 1, 2, 4 and 6 as written.
- **Point 1:** Skills are copied, not symlinked, and `synlynk init` is the only installer.
- **Point 2:** Every `SKILL.md` must pass `skills-ref validate`, and the description must carry Use when / Not for.
- **Point 4:** The 108-command index is generated from `COMMAND_TAXONOMY` into `using-synlynk/references/commands.md`. `SKILL.md` links it in one line, and SessionStart injects only a pointer. `synlynk --help` stays the index for a host with no loader.
- **Point 6:** The namespaced plugin stays Stage 2 and does not block Stage 0.

Both also want point 3's "about 80 lines" turned into a hard integer.

**Named cuts and changes.**
1. **Point 3, using-synlynk size gate.** Replace "about 80 lines" with a hard cap of 80 lines. Claude offered dropping the gate as an alternative, but Grok's fixed cap is the simpler choice and the two votes agree on 80.
2. **Point 3, 6000-character budget.** Define it as a single named constant. Document it as a synlynk budget, not a loader limit (from Claude).
3. **Point 5, init and same-name skills.** Claude kept point 5 as written. Grok objected that a blanket warn-and-skip would block `synlynk init` from refreshing its own earlier output. The amended rule is:
   - If the existing copy carries provenance showing `synlynk init` wrote it, and its source digest differs from the current source, init refreshes it.
   - If the existing copy has no such provenance, init warns and leaves it untouched. This keeps the original no-overwrite safety for foreign skills.
   - This is a change beyond what Claude's vote asked for. Claude's vote explicitly kept point 5 unchanged, so this cut rests on Grok's vote and Claude's only counterweight is that point 5 is "minimum safe behavior". Claude did not argue the refresh case, and the amended rule keeps the safety property, so I'm adopting it.

**Caveat.** Neither seated member opened the spec. Claude said so explicitly, and Grok's summary is of the spec's accepted text. The amendment text should be checked against the spec when it is applied. Codex can re-review once it is back after 2026-12-13 22:52.

Decision: Adopt the amendment with named cuts. Points 1, 2, 4 and 6 are adopted as written. Point 3 is adopted with the `using-synlynk` cap fixed at exactly 80 lines and the 6000-character pack budget recorded as a named synlynk constant, not a loader limit. Point 5 is adopted with a provenance exception. `synlynk init` refreshes a same-name skill only when provenance shows `synlynk init` installed it and the source digest differs. Otherwise it warns and does not overwrite. The record states that only claude and grok voted, and that Agy and Codex are unseated with no votes attributed to them.

## Decision
Decision: Adopt with named cuts.

> Signatures: see 2026-12-11-record-the-compliance-hardening-for-the.json
