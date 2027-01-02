# Synlynk in 10 minutes

This is the shortest path from an empty checkout to a verified task result.

## 1. Install (2 minutes)

```bash
pipx install git+https://github.com/nikhilsoman/synlynk
```

From a checkout, use `python3 bin/synlynk.py` in place of `synlynk`.

## 2. Initialize the project (2 minutes)

Run this inside a Git repository (`git init` first if starting in a plain directory):

```bash
synlynk init --non-interactive
synlynk scan
synlynk doctor
synlynk status
```

For an interactive guided setup in a terminal, use `synlynk init --wizard`.
Initialization creates the shared project context used by every execution
backend. An Agent is the accountable role (for example `dev` or `qa`); a
Harness is the tool that executes that role (for example Codex or Claude).
See the [glossary](glossary-agent-vs-harness.md) when choosing either one,
and see [Self-Service Sign-In and Route Recovery](guides/self-service-signin-and-routing.md)
to authenticate harnesses or configure `gateway_profiles`.

## 3. Preview safely before running anything (zero side effects)

GOVERNS linkage is **off by default** during previews. Use `--dry-run` in any
plain shell or non-TTY environment to verify routing and task digests without
creating jobs, worktrees, stories, or cost entries:

```bash
synlynk launch --dry-run
TASK="Add a focused test for the next small behavior change"
synlynk dispatch auto --task "$TASK" --dry-run
```

> **Plain-shell / non-TTY note:** `synlynk launch` requires an interactive
> terminal and exits nonzero without creating jobs if run without a TTY. In
> non-TTY shells, use `synlynk launch --dry-run` or `synlynk dispatch ... --dry-run`.

## 4. Run a governed live task (explicit GOVERNS consent)

Live execution requires explicit governance linkage (`--story` tied to a goal
placed on the roadmap) so every live job is traceable. Create and link the
goal and story before running the live dispatch:

```bash
GOAL_ID=$(synlynk goal create --outcome "$TASK" \
  --criterion "the targeted test passes" | grep -o 'goal-[0-9a-f]*')
synlynk roadmap add --version v0.1.0 --title "Quickstart arc"
synlynk roadmap add --version v0.1.0 \
  --phase-title "Quickstart phase" --goal-id "$GOAL_ID"
STORY_ID=$(synlynk story create --title "$TASK" | grep -o 'story-[0-9a-f]*')
synlynk goal link "$STORY_ID" --goal "$GOAL_ID"

synlynk dispatch auto --task "$TASK" --story "$STORY_ID"
```

Synlynk selects an available, usable harness (or uses an explicit harness
positional like `synlynk dispatch codex --task "$TASK" --story "$STORY_ID"`),
creates an isolated worktree, injects project context, and records the job.

## 5. Verify the outcome and preview redacted help (3 minutes)

```bash
synlynk jobs
synlynk logs --job <job-id>
synlynk status
```

Inspect the job details, test output, and changed files in its worktree before
reviewing or merging the change. If a command fails during setup or dispatch,
generate a redacted diagnostic preview before filing anything:

```bash
synlynk report --last
```

`synlynk report --last` strips secret patterns, normalizes home paths,
withholds repository remotes by default, and previews the full text before
asking whether to file.

For the next task, use the [how-tos](how-to/README.md). For unusable-route
troubleshooting, see [Self-Service Sign-In and Route Recovery](guides/self-service-signin-and-routing.md).
For every available command, use the [generated command reference](reference/commands.md).

## Clean-machine release verification

Run release-candidate verification on a fresh machine or VM using ordinary
workspace paths outside temporary-directory registry guards (`/tmp`,
`/var/folders`), with one pinned candidate per run.

### Separate fresh environments

Run both documented install paths in separate clean `HOME` environments:

1. **README installer (`VERSION` pinned target):**
   ```bash
   curl -fsSL https://raw.githubusercontent.com/nikhilsoman/synlynk/main/install.sh | sh
   ```
2. **Manual tagged install (using `pipx` or a `venv` with `pip`):**
   ```bash
   pipx install "git+https://github.com/nikhilsoman/synlynk.git@v<VERSION>"
   # or inside a fresh virtual environment:
   python3 -m venv .venv
   .venv/bin/pip install "git+https://github.com/nikhilsoman/synlynk.git@v<VERSION>"
   ```

If the tagged release artifact is unavailable, mark that release cell
**blocked**; if you exercise a local build or wheel via `SYNLYNK_INSTALL_SPEC`,
record it explicitly as **offline evidence** rather than a release-tag pass.

### Verification sequence (greenfield and brownfield)

Execute the onboarding sequence in order inside both an empty Git repository
(**greenfield**) and an existing Git repository with committed history
(**brownfield**):

```bash
synlynk --version
synlynk init --non-interactive
synlynk doctor
printf 'n\n' | synlynk start
```

Record the actual installer tier (`uv`, `pipx`, `standalone_venv`, or manual
`pip` in a `venv`), candidate version, and the exit status and sanitized verdict
for `install`, `init`, `doctor`, and `start` in order. Keep raw logs restricted
and omit customer, host, key, user, vendor, and personal details from public
records.

### Gateway verification status

Unless the separate live verification gate supplies authorized evidence, record
live gateway authentication, streaming, and pricing as **unverified**
(`Offline-verified, live-unverified`, launch gate closed). Under a disabled
selected profile, `codex_direct` fallback selects native Codex and `fail`
fallback blocks gateway dispatch.
