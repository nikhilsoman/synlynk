# Synlynk in 10 minutes

This is the shortest path from an empty checkout to a verified task result.

## 1. Install (2 minutes)

```bash
pipx install git+https://github.com/nikhilsoman/synlynk
```

From a checkout, use `python3 bin/synlynk.py` in place of `synlynk`.

## 2. Initialize the project (2 minutes)

Run this from the repository you want Synlynk to coordinate:

```bash
synlynk init
```

Initialization creates the shared project context used by every execution
backend. An Agent is the accountable role (for example `dev` or `qa`); a
Harness is the tool that executes that role (for example Codex or Claude).
See the [glossary](glossary-agent-vs-harness.md) when choosing either one.

## 3. Send one task (3 minutes)

```bash
synlynk dispatch --task "Add a focused test for the next small behavior change"
```

Synlynk selects the available role and harness defaults, creates an isolated
worktree, and records the job. Add explicit overrides when you need them:

```bash
synlynk dispatch codex --task "Run the targeted test and fix the failure"
```

## 4. Verify the outcome (3 minutes)

```bash
synlynk jobs
synlynk status
```

Inspect the job details and its worktree before reviewing or merging the
change. For the next task, use the [how-tos](how-to/README.md). For every
available command, use the [generated command reference](reference/commands.md).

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
