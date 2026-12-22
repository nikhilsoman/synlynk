# Muse rules-file override probe (P0)

Goal `goal-d407aadc`, story `story-52e7dd07`, parent issue gh:#5821. Plan task P0.1 of
`docs/superpowers/plans/2026-12-10-muse-activation-and-interactive-isolation.md`.
Run 2026-12-10 against Muse Code 1.4.28 (1.4.28-R10562.1), in a scratch git repo outside this repo.
Real-model probes used: 4 (the plan's cap), all `muse-spark-1.3`, no tools.

## Question

Can Muse be pointed at a rules file other than `AGENTS.md` (approach C), or given a launch-time
identity overlay (approach B)? If not, P2 falls back to approach A (shared `AGENTS.md`).

## Findings

| # | Finding | Evidence |
|---|---|---|
| 1 | **No `-c` key selects a rules file (approach C is not available).** `-c` refuses unknown keys, so key existence can be tested with `--provider echo` at no model cost. `rules_file`, `project_rules`, `instructions_file`, `rules.file`, `rules.files`, `rules`, `rules.path`, `agents_md`, `instructions`, `context.rules_files`, `project_rules_files` were all refused with `unknown key: no such setting`. Only `model` was accepted. `~/.config/muse/settings.json` holds only `model`, `provider`, `reasoning_effort`, `tui`-type keys. | `muse exec --provider echo -c <key>=...` |
| 2 | **Muse loads `AGENTS.md` natively as project rules.** `muse init` scaffolds an `AGENTS.md` and its text says "Muse Code reads this file as project rules". In a trusted workspace containing `AGENTS.md`, `MUSE.md` and `.muse/rules.md`, Muse reported loading only `AGENTS.md`. `MUSE.md` and `.muse/rules.md` are ignored. | probe 1 |
| 3 | **Muse also loads foreign personal context, including `~/.claude/CLAUDE.md`.** Probe 1 reported it read `~/.claude/CLAUDE.md` as well. `--no-foreign-personal-context` stops this: probe 3 loaded only `AGENTS.md`. | probes 1 and 3 |
| 4 | **The `--agents <JSON>` overlay does not act as an identity or system-prompt override.** The CLI accepts an object without validation, but a prompt that required the marker `MUSE-OVERLAY` did not produce it. The schema is undocumented in `--help`. Treat as unavailable until the vendor documents it. | probe 2 |
| 5 | **Identity and instructions are separate for Muse.** With `AGENTS.md` saying "You are Codex", Muse still describes itself as "Muse Code powered by Meta Muse Spark" (probes 2 and 3), but it follows the file's operational directives: told to sign commits as `Codex`, it answered `Codex` (probe 4). The live failure is therefore the *directives* (commit trailer, branch prefix), not the self-description. | probes 3 and 4 |

## Conclusion

- Approach C (config override) does not exist. Approach B (overlay) is not usable today.
- Approach A applies, with a correction to the plan's framing: because Muse follows `AGENTS.md`
  directives, the shared file must not carry per-harness identity directives (commit trailer,
  branch prefix, "Your Role" for one harness). Those must be harness-neutral or enforced
  outside the prompt.

## Recommendation for P2

1. **Enforce outside the prompt (P2.2/P2.3 are the primary fix):** the `commit-msg` hook that
   rejects a trailer not matching `SYNLYNK_HARNESS_NAME`, and the branch-prefix check. Prompt text
   cannot be relied on, since Muse obeys whichever harness's directives `AGENTS.md` contains.
2. **Make `AGENTS.md` harness-neutral (P2.4, approach A):** generate the shared file without a
   single harness's trailer/prefix, and point each harness to its own named file
   (`CLAUDE.md`, `GEMINI.md`) for harness-specific rules. Muse then gets the neutral rules only.
3. **Launch Muse with `--no-foreign-personal-context`** in `synlynk exec muse` and in dispatch, so
   it does not ingest the operator's `~/.claude/CLAUDE.md` (a private, Claude-specific file).
   This is a small additional task for P2/P3 not in the current plan.
4. Re-run this probe when Muse's version changes (`muse --version`); revisit `--agents` if the
   vendor documents its schema.

## Cost

4 real-model probes on the Muse subscription (small), plus free echo-provider key tests.
Native PM work, to be logged with `synlynk cost log --pr <n> --harness claude` when this PR opens.
