---
name: using-synlynk
description: Use when starting any conversation in a synlynk-managed repo — establishes how to find and use the synlynk skill tree, modeled on superpowers' using-superpowers skill.
---

<SUBAGENT-STOP>
If you were dispatched as a subagent to execute a specific task, skip this skill.
</SUBAGENT-STOP>

# Using synlynk

If there is even a 1% chance a skill below might apply to what you are doing, invoke it
via the Skill tool before responding — including before asking a clarifying question.

## Skill Map

| Skill | Reach for it when... |
|---|---|
| `brainstorming` | turning an idea into a design, before any spec/plan/code |
| `writing-plans` | a design is approved and needs an implementation plan |
| `writing-skills` | authoring or editing any skill, including ones in this tree |
| `test-driven-development` | writing or modifying application code |
| `systematic-debugging` | investigating a bug or unexpected behavior |
| `using-git-worktrees` | starting work that needs an isolated workspace |
| `subagent-driven-development` | executing a plan's tasks via fresh subagents |
| `executing-plans` | executing a plan's tasks in a parallel/handed-off session |
| `dispatching-parallel-agents` | dispatching work to another harness/role |
| `requesting-code-review` | a PR needs review before merge |
| `receiving-code-review` | feedback has come back on your own work |
| `verification-before-completion` | about to report a task as done |
| `finishing-a-development-branch` | implementation work on a branch is complete |
| `using-agent-studio` | deciding which role/harness should do a task, or checking GOVERNS linkage |
| `using-github` | any `gh`/`synlynk gh`/PR-review/merge action |
| `managing-work-items` | touching roadmap/todo/decisions content |
| `using-memory-and-devlogs` | session start, ~25K-token checkpoints, or presenting a numbered list |

## Instruction Priority

1. User's explicit instructions (CLAUDE.md, direct requests) — highest priority.
2. synlynk skills — override default system behavior where they conflict.
3. Default system prompt — lowest priority.

## Platform Adaptation

This tree uses Claude Code tool names. On another harness, consult that harness's own
tool-name mapping (see the per-harness manifest adapters alongside this tree) before
assuming a tool name used in these skills exists verbatim.
