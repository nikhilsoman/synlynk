# Synlynk Platform Diagnostics & Troubleshooting Guide

> **Scope:** Onboarding failure diagnosis, prerequisite auditing, route-readiness recovery, and redacted diagnostic reporting for Synlynk. For harness login, `gateway_profiles`, and unusable-route recovery, see [Self-Service Sign-In and Unusable-Route Recovery](self-service-signin-and-routing.md).

---

## 1. System Prerequisite Matrix

Before initializing or running Synlynk, ensure your host environment satisfies the baseline requirements:

| Component | Minimum Version | Recommended | Notes |
| :--- | :--- | :--- | :--- |
| **Python** | 3.10+ | 3.12 / 3.14 | Zero external runtime dependencies; stdlib only (`sqlite3`, `json`, `subprocess`). |
| **Git** | 2.38+ | 2.45+ | Required for worktree management (`git worktree add/remove`). |
| **GitHub CLI (`gh`)** | 2.40+ | Latest | Optional for local-only verification; run `gh auth login` for remote PR and issue tracking. |
| **Node.js** *(Optional)* | 18+ | 20+ / 24+ | Only needed if building/packaging the VS Code extension (`clients/vscode`). |

### Core Agent Harnesses
Synlynk orchestrates across supported CLI and local harnesses:
* **Claude Code (`claude`):** Recommended for PM, architecture review, and non-author QA verification.
* **OpenAI Codex (`codex`):** Recommended for backend logic, CLI plumbing, gateway routing, and TDD implementations.
* **AntiGravity (`agy`):** Recommended for frontend layouts, CSS architecture, and documentation.
* **xAI Grok (`grok`):** Recommended for high-volume canvas, scripts, and infrastructure.
* **Meta Muse (`muse`):** Specialist harness for calibrated implementation/test and shadow-review tasks.
* **Local (`local` / `aider`):** Local OpenAI-compatible runtime when offline or privacy-constrained.

---

## 2. Automated Self-Healing & Route Diagnostics

Synlynk includes automated health checks, route-readiness checks, and targeted remediations:

```bash
# Run full diagnostic suite
synlynk doctor

# Inspect the 4-point fleet readiness matrix
synlynk doctor --readiness

# Test a configured gateway_profiles entry
synlynk doctor --gateway-smoke <profile>

# Automatically remediate supported issues
synlynk doctor --fix cli
```

### Key Automated Remediation Targets:
1. **CLI PATH Precedence:**
   - *Fault:* `_hc_cli_entrypoint_health` fails due to another binary or broken alias shadowing `synlynk`.
   - *Fix:* `synlynk doctor --fix cli` audits `PATH` precedence and helps prioritize the user-local binary.
2. **Missing Workspace Ledger:**
   - *Fault:* Project metadata (`.synlynk/workspace.json` or `state.db`) is missing inside a Git repository.
   - *Fix:* Run `synlynk init --non-interactive` (or `git init` first if outside a Git repository).
3. **Stale Task Leases:**
   - *Fault:* `_hc_task_leases_integrity` detects orphaned lease records from interrupted sessions.
   - *Fix:* `synlynk doctor --fix leases` releases stale locks and reclaims undispatched stories.
4. **Role Identities & App Material:**
   - *Fault:* `synlynk doctor --readiness` reports missing role tokens or GitHub App material for `--requires-gh-write` work.
   - *Fix:* Run `synlynk identity init --role <role>` (for local-only work, omit `--requires-gh-write`).

For route-readiness state definitions (`unavailable`, `installed`, `authenticated`, `usable`), `gateway_profiles` configuration, and step-by-step unusable-route recovery, see [Self-Service Sign-In and Unusable-Route Recovery](self-service-signin-and-routing.md).

---

## 3. Common Error Codes & Recovery Workflows

### 3.1 `StateRegistryError: canonical path mismatch`
- **Symptom:** `StateRegistryError: canonical path mismatch for '<slug>'`.
- **Cause:** A transient or isolated test database was initialized in a subdirectory, diverging from the canonical SQLite database at `~/.synlynk/workspaces/<slug>/state.db`.
- **Remediation:**
  ```bash
  # Recover and re-register canonical ledger
  SYNLYNK_ALLOW_REGISTRY_RECOVERY=1 synlynk state register --slug <slug> --path ~/.synlynk/workspaces/<slug>/state.db
  ```

### 3.2 `Operation not permitted: index.lock`
- **Symptom:** `fatal: Unable to create '.git/.../index.lock': Operation not permitted`.
- **Cause:** Sandboxed process attempting to modify Git repository metadata or concurrent operations holding a dead lock file.
- **Remediation:**
  ```bash
  # Remove dead index lock files if no active git processes exist
  find .git -name "*.lock" -delete
  ```

### 3.3 `qa merge gate is red: CI status undeterminable`
- **Symptom:** `[PR CHECK BLOCKED] qa gate is red: CI status undeterminable`.
- **Cause:** Pull request checks have not completed yet on GitHub Actions or PR branch is behind `main`.
- **Remediation:**
  ```bash
  # Update branch from origin/main
  gh pr update-branch <pr-number>

  # Wait for CI matrix to turn green, then re-run check
  synlynk pr check
  ```

### 3.4 Worktree Leases & Safe Cleanup
- **Symptom:** Multiple feature worktrees left behind after merged PRs.
- **Remediation:**
  ```bash
  # Safely audit and prune merged worktrees without touching active work
  synlynk worktree clean --apply
  ```

### 3.5 Redacted First-Run Failure Preview (`synlynk report --last`)
- **Symptom:** Any command or dispatch fails unexpectedly during setup or execution.
- **Remediation:**
  ```bash
  # Preview a redacted diagnostic bundle before filing anything
  synlynk report --last
  ```
  `synlynk report --last` normalizes home paths, strips secret-like strings, and withholds repository remotes unless you explicitly opt in. In non-interactive shells, it writes the preview to a local/temporary file without filing to GitHub.
