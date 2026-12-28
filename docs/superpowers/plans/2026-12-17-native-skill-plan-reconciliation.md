---
status: implemented
---

# Synlynk Native Skill Plan Reconciliation Proposal (`goal-483f99a3`, `gh:#5371`)

**Date:** 2026-12-17 | **Status:** Proposal for owner review (existing plan/specs unmodified)
**Authority Chain:** [2026-12-11-native-skill-initiative.md](../../strategy/2026-12-11-native-skill-initiative.md) -> [2026-12-09-synlynk-native-skill-surface-design.md](../specs/2026-12-09-synlynk-native-skill-surface-design.md) -> [2026-11-18-synlynk-native-skill-design.md](../specs/2026-11-18-synlynk-native-skill-design.md), amended by approved decision `dec-d8475e8f` (`project-docs/decisions/2026-12-15-should-goal-483f99a3-gh-5371-native-skil.md`, branch `docs/native-skill-decision-5371`).
**Reconciles:** [2026-11-18-synlynk-native-skill.md](2026-11-18-synlynk-native-skill.md) (baseline `d75ef777`).

**Ledger Snapshot (`state.db`):** `goal-483f99a3` is `active`, `placement_status=post_launch` (`arc-27`), carrying 24 stale Task 1–24 stories (`in_progress`/`ready`) and zero stories for Tasks 25–30. Related goals remain separate: `goal-75aba14e` (`unplaced`, modular-providers addendum — module registry unadopted), `goal-90e73dfd` (`placed`, GOVERNS checkpoint directives — shipped), and `goal-a222b393` (`placed`, Charter v3.0 — separate).

---

> **Evidence status (added after QA review):** (a) Decision `dec-d8475e8f` lives at `project-docs/decisions/2026-12-15-should-goal-483f99a3-gh-5371-native-skil.md` on branch `docs/native-skill-decision-5371` (PR #5956, not yet merged). Every citation of it below is conditional on that PR merging; it is not on `origin/main` yet and is distinct from the earlier decisions listed on gh:#5371. (b) Story counts, statuses and goal placement quoted from the ledger are an **external snapshot** of the workspace `state.db` (read-only `sqlite3` query on 2026-12-17), not reproducible from `origin/main`.

## 1. What `dec-d8475e8f` Changes

1. **Primary Stage 0 Surface:** Resolves the 2026-12-11 architectural hold by designating **Python Runtime (CLI, hooks, gates) + Universal Skill Pack (`skills/synlynk/`)** as the primary Stage 0 user surface.
2. **Net-New UI Freeze:** Freezes net-new feature expansion across Vizor, TUI, VS Code, and Companion/OpenUI until Stage 1 thin MCP is qualified. Existing supported surfaces stay intact (Vizor maintenance goals `goal-bccda8b7`, `goal-658aa384`, `goal-db652d93`, plus Companion's 4-line text-and-deeplink fence voice).
3. **No `operating-node-health` Skill:** Rejects adding a dedicated `operating-node-health` skill. Node-health enforcement (`watch`, `daemon`, `sentinel`, `quota`, breaker, `heal`, `checkpoint`) remains in the Python runtime and generated fence, surfaced via `systematic-debugging` (`heal`/`sentinel`), `setting-up-synlynk` (`doctor`), and `using-synlynk/references/commands.md`. Stage 0 stays locked at 23 skills (13 ceremonies + `using-synlynk` + 9 unique skills) within `SKILL_PACK_DESCRIPTION_BUDGET = 6000`.
4. **Roadmap Placement:** `goal-483f99a3` stays in `post_launch / arc-27` as a parallel, non-gating track alongside the Governed Autonomy Proof (`arc-3`/`arc-18`/`arc-20`), with plan reconciliation and offline host qualification prepared now.

---

## 2. Reconciled Task List (Original Tasks 1–24 + 2026-12-11 Tasks 25–30)

Repository audit on `d75ef777`: `skills/synlynk/` contains 19 files (`README.md` + 18 `SKILL.md` files, 3,112 total `name+description` chars). None of the 18 `SKILL.md` files yet satisfy `dec-31a9458c`: **all 18 lack `Not for` in `description`**, 4 also lack `Use when`, `writing-skills/SKILL.md` is 658 lines (>500 cap), and 7 lack surface-spec subsections. Manifests, hooks, `proposal` CLI, `init` copy-install, sparse-cone `"skills"`, `commands.md`, and shrunk instruction files are absent from `main`.

| Task | Disposition | Repo Evidence / Reconciliation Delta |
|---|---|---|
| **T1** `README.md` | **SHIPPED** | `skills/synlynk/README.md` exists (15 lines). Refresh skill list when T25 lands. |
| **T2, T7, T8, T10, T11, T12, T14** (7 ceremonies) | **CHANGED** | Files exist on `main` (`skills/synlynk/<name>/SKILL.md`, 73–374 lines, all have `Use when`). Add `Not for` to `description` per `dec-31a9458c`. (`T11 requesting-code-review` is pinned by `tests/test_synlynk_requesting_code_review_skill.py` — keep heading/footer intact.) |
| **T3** `systematic-debugging` | **CHANGED** | Exists (`skills/synlynk/systematic-debugging/SKILL.md`, 299 lines). Add `Not for` and Live Issues SOP + `synlynk heal`/`synlynk sentinel` subsection (`dec-d8475e8f` node-health entry point). |
| **T4** `brainstorming` | **CHANGED** | Exists (`skills/synlynk/brainstorming/SKILL.md`, 167 lines). Add `Use when` + `Not for` and `synlynk decide` / `--record` subsection. |
| **T5** `writing-plans` | **CHANGED** | Exists (`skills/synlynk/writing-plans/SKILL.md`, 165 lines, has GOVERNS section). Add `Not for` and `spec lint` subsection. |
| **T6** `writing-skills` | **CHANGED** | Exists (`skills/synlynk/writing-skills/SKILL.md`, **658 lines** — exceeds 500-line cap by 158 lines). Split detail into `references/` and add `Not for`. |
| **T9** `dispatching-parallel-agents` | **CHANGED** | Exists (`skills/synlynk/dispatching-parallel-agents/SKILL.md`, 207 lines). Add `Not for` and point single-job dispatch to `dispatching-work`. |
| **T13** `verification-before-completion` | **CHANGED** | Exists (`skills/synlynk/verification-before-completion/SKILL.md`, 142 lines). Add `Not for` and effect-check subsection (`effect_state=unknown` is not verification). |
| **T15** `using-agent-studio` | **CHANGED** | Exists (`skills/synlynk/using-agent-studio/SKILL.md`, 55 lines). Add `Not for`, add `synlynk agent` / `synlynk fleet list\|apply`, and remove duplicated allocation/GOVERNS enforcement prose owned by T25 skills; keep L1–L3 ladder deferred. |
| **T16** `using-github` | **CHANGED** | Exists (`skills/synlynk/using-github/SKILL.md`, 97 lines). Add `Use when` + `Not for`. Update `tests/test_using_github_skill.py` (`assert ... startswith("description: Use before")`). |
| **T17** `managing-work-items` | **CHANGED** | Exists (`skills/synlynk/managing-work-items/SKILL.md`, 54 lines). Add `Use when` + `Not for`, `synlynk intent capture\|list`, and IB-PMEO activity-type/archetype label subsection. |
| **T18** `using-memory-and-devlogs` | **CHANGED** | Exists (`skills/synlynk/using-memory-and-devlogs/SKILL.md`, 50 lines). Add `Use when` + `Not for`. |
| **T19** `using-synlynk` | **CHANGED** | Exists (`skills/synlynk/using-synlynk/SKILL.md`, 47 lines, old 17-skill map). Rewrite (`<=80` lines) with `Use when`+`Not for`, home vs dispatched, `synlynk edition show`, `synlynk bearings` outcomes, ideate/build/operate/sustain map, 22-skill + Vizor room map, Companion 4-part fence note, and one-line link to `references/commands.md`. |
| **T20** Harness manifests | **CHANGED** | Not on `main`. Create `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `gemini-extension.json` as tree pointers only (not installer; T27 `synlynk init` installs). |
| **T21** SessionStart hook | **STILL VALID** | Not on `main`. Create `hooks/hooks.json` and `hooks/run-hook.sh` injecting thin pointer to `skills/synlynk/using-synlynk/SKILL.md` (not `commands.md`). |
| **T22** Instruction-pointer sync | **CHANGED** | Not on `main`. **Drop** standalone `synlynk/instruction_sync.py` + `<!-- synlynk:instruction-pointer:* -->` markers (collides with `synlynk/instructions.py`/`parity.py`/`probe.py`). Instead update `synlynk/instructions.py` (and `probe.py`/`parity.py` if needed) to replace `SOP_BLOCKS` prose with the `using-synlynk` pointer while preserving `<!-- synlynk:harness -->` and the generated contract card. |
| **T23** Migrate instruction files | **CHANGED** | Not done on `main` (`CLAUDE.md` 370L, `AGENTS.md` 134L, `GEMINI.md` 141L). Regenerate `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `GROK.md`, and `.cursor/rules/synlynk.mdc` via T22; drop `.cursorrules` (unused by `_INSTRUCTION_TARGETS`). |
| **T24** Final verification | **CHANGED** | Superseded by T28 CI compliance gate, T26 refusal tests, and Section 5 offline host qualification. |
| **T25** 5 added skills | **STILL VALID** | Not on `main`. Create `setting-up-synlynk`, `dispatching-work`, `using-proposal-studio`, `using-capability-and-cost`, `using-context` (`<=500` lines each, `Use when`+`Not for`, within 6,000-char budget). No `operating-node-health` or `using-vizor`. |
| **T26** Proposal CLI wrappers | **STILL VALID** | Not on `main`. `synlynk/roadmap_studio.py` already provides `studio_data`, `approve_ticket`, `hold_ticket`, `revise_ticket`, `drop_story`, `reorder_stories`, `pin_story`; `synlynk/cli.py` and `synlynk/taxonomy.py` lack `proposal`. Add `synlynk proposal list\|approve\|hold\|revise\|drop\|reorder\|pin` with role/merge-authority gates and wrong-role + Companion-origin refusal tests. |
| **T27** Copy-install on `init` | **STILL VALID** | Not on `main`. Update `synlynk/__init__.py:init()` to copy skills into `.claude/skills/<skill>/` and `.agents/skills/<skill>/` with `metadata.synlynk-installer: synlynk-init` and `metadata.synlynk-source-digest` sha256; refresh only matching provenance, warn and preserve foreign skills. No `synlynk skills install`, no `.github/skills/`. |
| **T28** Sparse cone & CI gate | **STILL VALID** | Not on `main`. Add `"skills"` to `synlynk/worktree_sparse.py:MANDATORY_SPARSE_CONE_DIRS`; enforce 23-skill presence, frontmatter/`skills-ref` rules, `Use when`+`Not for`, 500/80 caps, `SKILL_PACK_DESCRIPTION_BUDGET = 6000`, `COMMAND_TAXONOMY` reachability, temp `init` provenance, and no-loader fence fallback. |
| **T29** Command index | **STILL VALID** | Not on `main`. Generate `skills/synlynk/using-synlynk/references/commands.md` from `COMMAND_TAXONOMY` (currently 246 entries / 108 top-level names; 109 after T26 adds `proposal`). |
| **T30** Companion fence hint | **CHANGED** | `synlynk/companion.py` already registers `maybe_add_hint` via `register_hint_contributor` (`synlynk/companion.py:149`; the helper is defined in `synlynk/fencing.py:9`) (4-part OSC 8 box, gated on `SYNLYNK_COMPANION=1`), but emits generic `localhost:33333` text. Align hints with the 5 Vizor room deeplinks + single verb/skill nudges, preserving read-only non-execution. No OpenUI, no `using-companion`. |

**Explicitly Dropped / Out of Scope:** `operating-node-health` skill (`dec-d8475e8f`), `using-vizor` and `using-companion` skills, L1–L3 autonomy ladder, OpenUI renderer, `synlynk skills install`, `.github/skills/` install path, `goal-75aba14e` module registry, and net-new Vizor/TUI/VS Code expansion.

---

## 3. File-Footprint Table (Remaining Work & Shared-File Collisions)

| Task(s) | Files Created / Modified | Shared-File Collision Flags |
|---|---|---|
| **T2–T18** | `skills/synlynk/{17 existing}/SKILL.md`, `skills/synlynk/writing-skills/references/*`, `tests/test_using_github_skill.py` | **T16** + **T28** (test alignment); **T11** guarded by `test_synlynk_requesting_code_review_skill.py` |
| **T25** | `skills/synlynk/{setting-up-synlynk,dispatching-work,using-proposal-studio,using-capability-and-cost,using-context}/SKILL.md`, `skills/synlynk/README.md` | **T25** + **T19** (README / skill map list) |
| **T29** | `skills/synlynk/using-synlynk/references/commands.md`, generator helper, `tests/test_skill_command_index.py` | Reads `synlynk/taxonomy.py` (**T26** adds `proposal` first) |
| **T19** | `skills/synlynk/using-synlynk/SKILL.md` | Depends on **T25** names + **T29** `commands.md` path |
| **T20, T21** | `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `gemini-extension.json`, `hooks/hooks.json`, `hooks/run-hook.sh` | Disjoint from all other tasks |
| **T26** | `synlynk/cli.py`, `synlynk/taxonomy.py`, `synlynk/roadmap_studio.py` (if needed), `tests/test_proposal_cli.py` | **T26** touches `synlynk/taxonomy.py` (read by **T28**, **T29**) |
| **T27** | `synlynk/__init__.py` (`init()`), `tests/test_init_skill_install.py` | Check `tests/test_init_clean_coldstart.py` compatibility |
| **T22, T23** | `synlynk/instructions.py`, `synlynk/probe.py`, `synlynk/parity.py`, `tests/test_instruction_sync.py`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `GROK.md` | **T22** + **T30** both touch fence/instruction boundaries; **T23** must run after **T19** + **T22** |
| **T28** | `synlynk/worktree_sparse.py`, `synlynk/skill_pack.py` (validator), `tests/test_skill_pack_compliance.py`, `tests/test_worktree_sparse_ast.py` (if needed) | **T28** asserts on all **T2–T19**, **T25**, **T29** files + `synlynk/taxonomy.py` (**T26**) |
| **T30** | `synlynk/companion.py`, `synlynk/fencing.py`, `tests/test_companion_fencing.py` | **T30** + **T22** near fence rendering |

---

## 4. Three-Lane Parallel Execution Plan

```text
Wave 1 (Parallel)                                  Wave 2 (Serialized Gates)
────────────────────────────────────────────────   ─────────────────────────────────────────────
Lane A (Content: skills/)
  • T2–T18 compliance + subsection patches ──────► (waits for T26 taxonomy + T25) ─► T29 commands.md ─► T19 using-synlynk
  • T25 five added skills + T1 README refresh ───►
  • T20 manifests + T21 hooks ───────────────────►

Lane B (Runtime: synlynk/)
  • T26 proposal CLI + taxonomy ─────────────────► (unblocks T29 & T28)
  • T27 init() copy-install ─────────────────────►
  • T28 sparse cone (worktree_sparse.py) ────────► T22 shrink SOP_BLOCKS ─► T23 regenerate CLAUDE/AGENTS/GEMINI/GROK
  • T30 Companion room-deeplink hints ───────────► (after T22 fence settles if touching fencing.py)

Lane C (Tests & Qualification: tests/)
  • T26 refusal tests + T27 temp-home tests ─────► T28 full pack CI gate (after Lane A Wave 2 + T26/T27)
  • T28 sparse-cone test + T30 hint tests ───────► Section 5 offline host qualification
```

---

## 5. Host-Qualification Checklist & Launch-Blocker Rule

Offline qualification covers all backends in `HARNESS_CAPABILITY_BASELINES` (`synlynk/_constants.py`):

| Host / Harness | Skill Path & Manifest | Offline Verification Check |
|---|---|---|
| **Claude Code (`claude`)** | `.claude/skills/<skill>/`, `.claude-plugin/plugin.json`, `hooks/hooks.json`, `CLAUDE.md` | Temp-repo `synlynk init` copies 23 skills with provenance; foreign same-name skill preserved; `hooks/run-hook.sh session-start` exits 0; `CLAUDE.md` keeps `<!-- synlynk:harness -->` card. |
| **Codex (`codex`)** | `.agents/skills/<skill>/`, `.codex-plugin/plugin.json`, `AGENTS.md` | Temp-repo `init` copy present; pack `name+description <= 6000` (`SKILL_PACK_DESCRIPTION_BUDGET`, below ~8,000 cap); `AGENTS.md` fence card valid. |
| **Agy (`agy`)** | `.agents/skills/<skill>/`, `gemini-extension.json`, `GEMINI.md` | Temp-repo `init` copy present; `gemini-extension.json` valid JSON (`contextFileName: GEMINI.md`); `GEMINI.md` fence card valid. |
| **Cursor (`cursor`)** | `.agents/skills/<skill>/`, `.cursor-plugin/plugin.json`, `.cursor/rules/synlynk.mdc` | Temp-repo `init` copy present; manifest valid JSON; `.cursor/rules/synlynk.mdc` generated cleanly. |
| **Grok (`grok`)** | `.claude/skills/<skill>/` (no own loader), `GROK.md` | `init` populates `.claude/skills/`; sparse-worktree test confirms `skills/synlynk/` materialized; fence card valid. |
| **Muse (`muse`)** | `.claude/skills/` + `.agents/skills/` (trusted workspace), `AGENTS.md` | Confirm `_muse_workspace_flags()` in `synlynk/dispatch.py` passes `--trust-workspace`; `init` copies present. |
| **Local (`local`) / `openrouter`** | No skill dir (`AGENTS.md` fallback) | `init` writes no skill directory for `local`; fence card + `synlynk --help` + CLI gates enforce rules with no skill loader. |

**Launch-Blocker Rule (`dec-d8475e8f`):** `goal-483f99a3` remains in `post_launch / arc-27` and must not block `arc-20` or the Governed Autonomy Proof. Promote only a **minimal verified dependency** into an active pre-launch arc via an **explicit scope amendment** if first-run qualification or the proof exposes a concrete launch blocker.

---

## 6. Open Questions for the Owner

1. **`skills-ref` availability in CI:** `skills-ref` is not installed in the current environment (`which skills-ref` and `importlib.util.find_spec("skills_ref")` return absent). Should CI depend on an external `skills-ref` package or enforce `dec-31a9458c` via a pure-Python validator in `synlynk/`? **Recommended:** Ship a zero-network pure-Python validator in `synlynk/skill_pack.py` enforcing the exact `dec-31a9458c` rules (`name`, `Use when`+`Not for`, 500/80 caps, 6,000 budget) and run `skills-ref validate` opportunistically when present.
2. **Cursor target (`.cursorrules` vs `.cursor/rules/synlynk.mdc`):** Original T23 named `.cursorrules`, whereas `synlynk/__init__.py:_INSTRUCTION_TARGETS` manages `.cursor/rules/synlynk.mdc`. **Recommended:** Target `.cursor/rules/synlynk.mdc` and drop `.cursorrules`.
3. **Stale `state.db` stories on `goal-483f99a3`:** 24 stories retain pre-surface titles while T25–T30 have no stories. **Recommended:** After this proposal is approved and `2026-11-18-synlynk-native-skill.md` is updated in place, archive superseded stories (old T22/T24) and generate GOVERNS stories for reconciled T19–T30 + T2–T18 compliance patches.
4. **Companion default state (`SYNLYNK_COMPANION`) & `using-github` test:** `synlynk/companion.py` is currently off unless `SYNLYNK_COMPANION=1`, and `tests/test_using_github_skill.py` asserts `description: Use before`. **Recommended:** Keep `SYNLYNK_COMPANION` opt-in for now with the 5 room deeplinks wired in T30, and update `tests/test_using_github_skill.py` alongside `T16` (`Use when`+`Not for`).
5. **Generated `.claude/skills/` and `.agents/skills/` in `synlynk` repo:** **Recommended:** Keep `skills/synlynk/` as the sole git-tracked source in this repo and gitignore generated `.claude/skills/` and `.agents/skills/` copies (testing `init` in temp directories during CI).
