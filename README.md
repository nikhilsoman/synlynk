<p align="center">
  <img src="docs/img/logo/lockup.svg" alt="synlynk — neutral control plane for coding tasks" height="80">
</p>

<p align="center"><strong>Route coding tasks across AI vendors and local models, then prove the result.</strong></p>

<p align="center">
  <a href="https://github.com/nikhilsoman/synlynk/actions/workflows/test.yml"><img src="https://github.com/nikhilsoman/synlynk/actions/workflows/test.yml/badge.svg" alt="Tests passing"></a>
  <a href="https://github.com/nikhilsoman/synlynk/releases"><img src="https://img.shields.io/badge/version-0.41.7-blue" alt="Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-green" alt="License"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%2B-blue" alt="Python 3.10+"></a>
</p>

Synlynk is a neutral control plane for multi-agent development. It keeps project context, dispatches scoped work to Claude, Codex, Agy, Grok, or local models, tracks cost and lifecycle state, and verifies what actually changed.

**v0.41.7:** Shadow review, quota-aware scheduling groundwork, and release checks: `synlynk` wires pinned shadow review in observe/dry-run mode only, with live launches gated by owner approval. This release adds fleet quota coverage and label evaluation reports, improves job finalization and recovery, and checks for incomplete goals before release.

<!-- test-count:start -->
9100 tests collected.
<!-- test-count:end -->

## Install

Install the release named in the repository's `VERSION` file. You'll need Python 3.10+, Git, and curl.

```bash
curl -fsSL https://raw.githubusercontent.com/nikhilsoman/synlynk/main/install.sh | sh
```

The installer uses uv or pipx when available and can fall back to a standalone virtual environment. Run `synlynk --version` to verify the installed version.

For a manual install, pass the tagged Git URL (`git+https://github.com/nikhilsoman/synlynk.git@v<VERSION>`) to `pipx install` or to `python -m pip install` inside a virtual environment. For development, run a downloaded copy of `install.sh` with `SYNLYNK_INSTALL_SPEC` set to a checkout path or a Git URL with the desired ref. PyPI provides previously published versions.

## 60-second quickstart

From the repository you want to coordinate:

```bash
# 1. Initialize the project and discover available harnesses
synlynk init --wizard

# 2. Build or refresh the repository source map
synlynk scan

# 3. Preview a dispatch (safe: no job or worktree is created)
TASK="Add a health-check command and tests"
synlynk dispatch auto --task "$TASK" --dry-run

# 4. Put the task under governance: an executing dispatch must be linked to a
#    story whose goal is placed on the roadmap
GOAL_ID=$(synlynk goal create --outcome "$TASK" \
  --criterion "the health-check command runs" | grep -o 'goal-[0-9a-f]*')
synlynk roadmap add --version v0.1.0 --title "Quickstart arc"
synlynk roadmap add --version v0.1.0 \
  --phase-title "Quickstart phase" --goal-id "$GOAL_ID"
STORY_ID=$(synlynk story create --title "$TASK" | grep -o 'story-[0-9a-f]*')
synlynk goal link "$STORY_ID" --goal "$GOAL_ID"

# 5. Run it, then inspect the result
synlynk dispatch auto --task "$TASK" --story "$STORY_ID"
synlynk jobs
synlynk status
```

The dispatch creates an isolated worktree, injects the relevant project context, records cost and lifecycle events, and leaves the final verification trail in the job log. Run `synlynk logs --job <job-id>` to follow a job in detail.

Synlynk infers a role for each task, so no agent has to be named. Workspace agents — persistent role identities with their own charter — are opt-in rather than created for you, and dispatching under one is a later step; see the [agent and harness glossary](docs/glossary-agent-vs-harness.md).

Step 4 exists because step 5 executes rather than previews, and an executing dispatch is governed: without a `--story` whose goal sits on the roadmap it is refused with "not linked to a GOVERNS story". The `--dry-run` preview in step 3 needs none of that setup.

<!-- capabilities:start -->
## Capabilities

What each capability is, when to use it, and the first command:

- Workspace setup: Initialize shared context and discover harnesses; use when setting up a repo — first: `synlynk init --wizard`
- Repo scan: Map stack, files, and dependencies; use after init or major repo edits — first: `synlynk scan`
- Task dispatch: Route tasks to harnesses in isolated worktrees; use when previewing or running coding work — first: `synlynk dispatch auto --task "..." --dry-run`
- GOVERNS tracking: Link stories to roadmap goals; use before running a live dispatch — first: `synlynk goal create --outcome "..." --criterion "..."`
- Jobs & status: Inspect job logs, fleet state, and burn rate; use after dispatching work — first: `synlynk jobs`
- Diagnostics: Verify harnesses, config, and environment health; use after setup or on a blocked dispatch — first: `synlynk doctor`
- Domain packs: Apply domain rules and role guidance; use when tailoring a repo to its domain — first: `synlynk domain list`
- Cost & quota: Track token spend and harness headroom; use when checking budget or rate limits — first: `synlynk quota`
- Roles & PR gates: Separate dev, qa, and pm identities and check PR readiness; use when collaborating or reviewing PRs — first: `synlynk roles`
- Vizor dashboard: View status, jobs, and workspace graphs in a browser; use when inspecting workspaces visually — first: `synlynk viz`
<!-- capabilities:end -->

## Command reference

These are the commands most users need day to day. The complete generated catalog is in the [command reference](docs/reference/commands.md).

| Command | What it does |
|:---|:---|
| `synlynk init --wizard` | Initialize a project and configure the local workspace |
| `synlynk quickstart` | Open the guided first-run workflow |
| `synlynk scan` | Build or refresh the repository source map |
| `synlynk dispatch` | Send a scoped task to an AI or local harness |
| `synlynk jobs` | List, inspect, or stream dispatched jobs |
| `synlynk status` | Show workspace health, goals, and burn rate |
| `synlynk doctor` | Diagnose configuration and environment issues |
| `synlynk story` | Create and track implementation work (planned) |
| `synlynk goal` | Manage project goals and roadmap alignment (planned) |
| `synlynk pr check` | Verify a pull request against project gates |
| `synlynk upgrade` | Upgrade the installed Synlynk version |

For command-specific flags, run `synlynk <command> --help`.

<!-- commands:start -->

**Start here:**

- `synlynk home`
- `synlynk init`
- `synlynk start`
- `synlynk new`
- `synlynk quickstart`
- `synlynk brainstorm`
- `synlynk brief`
- `synlynk scan`
- `synlynk join`
- `synlynk governs`
- `synlynk report`
- `synlynk preflight`
- `synlynk status`
- `synlynk watch`
- `synlynk viz`

Full command reference: [docs/reference/commands.md](docs/reference/commands.md)

<!-- commands:end -->

## Dispatch tasks

Use `--as-agent` to attribute the work to a project role. Start with `--dry-run` when you are composing task text or checking routing.

```bash
# Let capability routing choose the best available harness
synlynk dispatch auto --as-agent dev \
  --task "Review the cache invalidation path and add regression tests"

# Target a specific harness
synlynk dispatch codex --as-agent dev \
  --task "Refactor synlynk/dispatch.py without changing its public CLI"

# Run a documentation-only task with a narrow scope
synlynk dispatch agy --as-agent dev \
  --task "Refresh the onboarding guide for the current CLI" \
  --scope-paths "docs/**" --scope-paths "README.md"
```

Dispatch task text must be non-empty. Every job is associated with an isolated worktree and emits a receipt marker so delivery can be audited. See the [safe caller construction guide](docs/reference/safe-caller-construction.md) before building task text programmatically.

## Gateway profiles

The GA path for harness routing is `gateway_profiles` in the workspace config. A profile stores portable references only: environment-variable names and a model alias.

```json
{
  "gateway_profiles": {
    "primary": {
      "base_url_env": "GATEWAY_BASE_URL",
      "model": "alias-small",
      "api_key_env": "GATEWAY_API_KEY"
    }
  }
}
```

Omitted fields fall back to `provider_type: openai_compatible`, `harnesses: ["codex"]`, `enabled: true`, and `fallback: codex_direct` (`fail` is the strict alternative). An explicit empty `harnesses` list stays empty.

With `api_key_env` set and resolved, the Codex route sends Bearer auth via `OPENAI_BASE_URL` plus `OPENAI_API_KEY`. With `api_key_env` omitted, the route is credential-free: it supplies the endpoint, clears inherited auth, and never injects a key. Other harnesses stay unsupported until their native protocol and auth are verified.

The `/models` catalog check is advisory with its own short deadline and never decides the smoke verdict. Discovery keeps unpriced gateway models with missing rates and excludes them from pricing-dependent routing. The legacy OpenRouter entry in `.synlynk/registry.json` is a separate registry path and is not part of `gateway_profiles`.

## Documentation

- [Documentation hub](docs/README.md)
- [10-minute quickstart](docs/quickstart.md)
- [Task-oriented how-tos](docs/how-to/README.md)
- [Full command reference](docs/reference/commands.md)
- [Agent vs. harness glossary](docs/glossary-agent-vs-harness.md)

## Development

Use Python 3.10 or newer. Replace `python3.10` with your supported interpreter if needed.

```bash
git clone https://github.com/nikhilsoman/synlynk.git
cd synlynk
python3.10 -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
python bin/check-dev.py
python bin/synlynk.py --help
pytest -q
```

Synlynk is licensed under the [Apache License 2.0](LICENSE).
