# Self-Service Sign-In and Unusable-Route Recovery

This guide explains how to authenticate execution harnesses and model gateways yourself, verify task-level route readiness, handle optional GitHub access, and recover when a route reports as unusable.

> **Security & privacy rule:** Never store raw API keys, tokens, or user-specific home paths in `.synlynk/workspace.json`, `.synlynk/config.json`, or committed documentation. Store environment-variable names only.

---

## 1. Self-Service CLI Harness Sign-In

Synlynk dispatches work to whichever supported CLI harness you have installed and authenticated. Use each tool's native sign-in flow or environment-variable configuration:

| Harness | Native Sign-In Flow | Credential / Endpoint Environment Variables | Auth Probe / State Check |
| :--- | :--- | :--- | :--- |
| **Codex (`codex`)** | `codex login` | `OPENAI_API_KEY`, `OPENAI_BASE_URL` | `codex login status` |
| **Claude (`claude`)** | `claude auth login` | `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CONFIG_DIR` | `claude auth status` |
| **Agy (`agy`)** | Interactive Antigravity CLI sign-in | `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GEMINI_BASE_URL` | `agy --version` and `~/.gemini/antigravity-cli/jetski_state.pbtxt` |
| **Grok (`grok`)** | Native Grok CLI sign-in | `XAI_API_KEY` | `grok --version` |
| **Local (`local` / `aider`)** | Local OpenAI-compatible server | `OPENAI_BASE_URL` (or `SYNLYNK_LOCAL_AI_URL` / `VLLM_BASE_URL`), optional `OPENAI_API_KEY` / `SYNLYNK_LOCAL_AI_KEY` | `synlynk models discover` |

Verify installed harnesses and dependencies offline or against your configured runtime:

```bash
synlynk probe --deps
synlynk doctor
synlynk status
```

---

## 2. Self-Service `gateway_profiles` Setup

For custom OpenAI-compatible gateways or local inference servers, configure `gateway_profiles` and select the active profile with `gateway_profile` in `.synlynk/workspace.json`. Profiles store **environment-variable names and model aliases only**:

### Bearer-Authenticated Gateway

```json
{
  "gateway_profile": "primary",
  "gateway_profiles": {
    "primary": {
      "provider_type": "openai_compatible",
      "base_url_env": "GATEWAY_BASE_URL",
      "model": "alias-small",
      "api_key_env": "GATEWAY_API_KEY",
      "harnesses": ["codex"],
      "enabled": true,
      "fallback": "codex_direct"
    }
  }
}
```

### Credential-Free Gateway (Local / Private Endpoint)

Omit `api_key_env` when your local or private OpenAI-compatible gateway does not require a Bearer token. Synlynk passes `OPENAI_BASE_URL`, clears inherited `CODEX_API_KEY` and `OPENAI_API_KEY` in the child environment, and never injects a secret:

```json
{
  "gateway_profile": "local-gateway",
  "gateway_profiles": {
    "local-gateway": {
      "provider_type": "openai_compatible",
      "base_url_env": "GATEWAY_BASE_URL",
      "model": "alias-local",
      "harnesses": ["codex"],
      "enabled": true,
      "fallback": "fail"
    }
  }
}
```

Profile field rules:
- `base_url_env` (required): Name of the environment variable holding the HTTP(S) API root URL (for example `http://127.0.0.1:8080/v1`).
- `model` (required): Default model alias for the profile.
- `api_key_env` (optional): Name of the environment variable holding the Bearer token.
- `harnesses` (optional, default `["codex"]`): Currently only `codex` supports the `openai_compatible` gateway wire path; other harnesses report `unsupported` until their native protocol and auth contract are verified. An explicit `[]` keeps the list empty.
- `fallback` (optional, default `"codex_direct"`):
  - `"codex_direct"`: Selects native Codex pre-launch when the selected profile is disabled (`"enabled": false`), unconfigured, or unsupported. During a launched gateway attempt, it only permits a conditional single native retry for non-coordinated, non-containerized runs when dispatch verifies a classified gateway failure, zero upstream bytes, zero job side effects, and successful cleanup of the first attempt (the current CLI has no transport/side-effect observer, so active attempts fail closed).
  - `"fail"`: Strict mode — blocks gateway dispatch and disables native retry instead of falling back to native Codex.

### Verify Gateway Discovery and Smoke Readiness

Export your configured environment variables in your shell, then inspect models and test the route:

```bash
synlynk models list
synlynk models discover
synlynk gateway probe
synlynk doctor --gateway-smoke primary
```

- `synlynk models list` shows registered models from the catalog.
- `synlynk models discover` probes installed harnesses and enabled `gateway_profiles` endpoints (using the `base_url_env` and optional `api_key_env`).
- `synlynk gateway probe` probes legacy gateway entries in `.synlynk/registry.json` (separate from `gateway_profiles`).
- `synlynk doctor --gateway-smoke <profile>` runs a live Codex Responses API smoke test against the named `gateway_profiles` entry and reports `PASS`, `WARN` (unreachable/timed out/unconfigured), or `FAIL`.

---

## 3. GitHub Access (Optional for Local-Only Work)

**Local-only verification and coding dispatches do not require GitHub or tracker credentials.** You can initialize a repository, scan stacks, run `--dry-run` previews, dispatch local coding tasks, and verify results locally without logging into GitHub.

When you want to open, review, comment on, or merge pull requests on GitHub:

1. Authenticate the GitHub CLI for contributor access:
   ```bash
   gh auth login
   gh auth status
   ```
2. For role-attributed GitHub App automation (`--requires-gh-write`), initialize a local identity or provision a role App:
   ```bash
   synlynk identity init
   synlynk identity init --role dev
   synlynk identity list
   synlynk identity whoami
   ```
3. Inspect the 4-point fleet readiness matrix (role tokens and durable-role App material, sandbox egress, policy authority, and git/gh shim):
   ```bash
   synlynk doctor --readiness
   ```

---

## 4. Route-Readiness States

Synlynk separates **binary presence** from **authenticated, task-capable readiness** so an unauthenticated CLI or unsupported gateway never inflates ready fleet counts:

| State | Meaning | Ready to Dispatch? |
| :--- | :--- | :--- |
| **`unavailable`** | CLI binary is missing from `PATH`, or the selected gateway profile is missing or disabled. | No |
| **`installed`** | CLI binary is present on `PATH` (or gateway endpoint is declared), but required credentials or auth state are missing/expired. | No |
| **`authenticated`** | Credentials or auth state are valid, but the route cannot satisfy the requested task constraints (for example unsupported harness for a gateway profile, missing `gh_write` support, or shadow-only restriction). | No (for that task) |
| **`usable`** | Binary/gateway is present, authenticated, and satisfies all capabilities required by the task. | Yes |

---

## 5. Recovery Actions for Unusable-Route Failures

### 5.1 `PATH` Shadowing

- **Symptom:** `synlynk doctor` reports that a shared/system binary shadows your user-isolated installation, or `synlynk --version` invokes an older install.
- **Recovery:**
  1. Prepend your user-local bin directory (for example `~/.local/bin` or your active virtual environment's `bin/`) ahead of system directories in `PATH`.
  2. Run `synlynk doctor --fix cli` to audit and repair `PATH` precedence, then re-verify with `synlynk doctor`.

### 5.2 Missing CLI Binary (`unavailable`)

- **Symptom:** `synlynk status` or `synlynk doctor` marks a harness as `unavailable` (or reports `aider` missing for `local`).
- **Recovery:**
  1. Install the desired harness CLI (or `aider` for `local`) and ensure its directory is on `PATH`.
  2. Verify the binary is callable and re-probe:
     ```bash
     synlynk probe --harness codex
     synlynk doctor
     ```

### 5.3 Expired or Missing Credentials (`installed`, not `usable`)

- **Symptom:** Preflight or readiness reports the harness as `installed` or unauthenticated (`missing required auth state`, `not authenticated`, or missing `api_key_env` / `base_url_env`).
- **Recovery:**
  1. Run the harness's native login command (`codex login`, `claude auth login`, or sign in via `agy`/`grok`).
  2. For `gateway_profiles` or API-key setups, export the environment variables named by `base_url_env` and `api_key_env` in your current shell.
  3. Confirm readiness with `synlynk probe --deps` and `synlynk doctor`.

### 5.4 Unreachable Gateway

- **Symptom:** `synlynk doctor --gateway-smoke <profile>` prints `WARN: Gateway is unreachable.` or times out, or `synlynk models discover` returns no gateway models.
- **Recovery:**
  1. Confirm the gateway server is running and listening at the URL in `base_url_env`.
  2. Verify host/sandbox network egress permits reaching the endpoint (`synlynk doctor --readiness` checks egress).
  3. Re-run `synlynk models discover` and `synlynk doctor --gateway-smoke <profile>`.
  4. Understand `"codex_direct"` fallback limits before relying on it for an offline gateway:
     - Setting `"fallback": "codex_direct"` on an **enabled, configured** profile does **not** guarantee automatic continuation when the gateway is offline. On a launched gateway attempt, `"codex_direct"` only permits a **conditional** single native retry if **all** of the following hold:
       - the run is **neither coordinated nor containerized** (coordinated and containerized runs are excluded from the retry branch);
       - dispatch records a **classified gateway failure**;
       - attempt evidence proves **zero upstream bytes** and **zero job side effects** (ambiguous or post-byte failures never retry, and the current CLI has no transport/side-effect observer, so launched attempts fail closed); and
       - **cleanup of the first attempt** succeeds (the gateway process domain stops cleanly and exits before native retry starts).
  5. **Explicit native-route recovery:** To continue work on native Codex while the gateway is offline, disable the gateway profile in `.synlynk/workspace.json` with `"fallback": "codex_direct"` configured (or remove `"gateway_profile"` from `.synlynk/workspace.json`):
     ```json
     {
       "gateway_profile": "primary",
       "gateway_profiles": {
         "primary": {
           "provider_type": "openai_compatible",
           "base_url_env": "GATEWAY_BASE_URL",
           "model": "alias-small",
           "api_key_env": "GATEWAY_API_KEY",
           "harnesses": ["codex"],
           "enabled": false,
           "fallback": "codex_direct"
         }
       }
     }
     ```
     Then confirm the active native route with `synlynk doctor` (which reports `config=disabled; codex_direct fallback selects native Codex` under `gateway_readiness`, or `config=absent` if `gateway_profile` was removed). Keep `"fallback": "fail"` if you want strict mode to block dispatch instead of selecting native Codex.

### 5.5 Unsupported Harness for Gateway Profile (`authenticated` / `unsupported`)

- **Symptom:** `gateway_readiness` or gateway resolution reports `unsupported` (`Unsupported gateway harness` or `Unsupported gateway protocol or auth contract`).
- **Recovery:**
  1. Ensure `provider_type` is `"openai_compatible"` and remove any unsupported `auth_header` key.
  2. Target `codex` (or set `"harnesses": ["codex"]` on the profile). Use native CLI sign-in for non-Codex harnesses.

### 5.6 Missing `gh_write` Capability

- **Symptom:** A task with `--requires-gh-write` (or PR review/merge/comment work) is refused because the chosen harness lacks `can_gh_write` (for example `local`), or `synlynk doctor --readiness` fails Point 1 (`Missing GitHub App material` / expired tokens), or `gh` is unauthenticated.
- **Recovery:**
  1. Route the task to a GH-write-capable harness (`codex`, `grok`, `claude`, or `agy`).
  2. Authenticate `gh` (`gh auth login`) and, when role-scoped App attribution is required, run `synlynk identity init --role <role>`.
  3. For local-only coding or test verification that does not touch GitHub, omit `--requires-gh-write`.

### 5.7 Missing GOVERNS `--story` Link

- **Symptom:** Live `synlynk dispatch` exits nonzero with `Dispatch rejected: task is not linked to a GOVERNS story, issue, or PR` (`GOVERNS_LINKAGE_MISSING`).
- **Recovery:**
  1. **Zero-side-effect preview (GOVERNS off):** Preview routing and task digests without creating stories, jobs, or worktrees:
     ```bash
     synlynk launch --dry-run
     synlynk dispatch auto --task "Add a focused health-check test" --dry-run
     ```
     Note that `synlynk launch` requires an interactive terminal; in non-TTY or plain shells, use `synlynk launch --dry-run` or `synlynk dispatch --dry-run`.
  2. **Governed live first job (explicit setup & consent):** Before running a live dispatch, explicitly create and link a goal, roadmap phase, and story, then pass `--story`:
     ```bash
     GOAL_ID=$(synlynk goal create --outcome "Verify first task" --criterion "targeted test passes" | grep -o 'goal-[0-9a-f]*')
     synlynk roadmap add --version v0.1.0 --title "Initial arc"
     synlynk roadmap add --version v0.1.0 --phase-title "Initial phase" --goal-id "$GOAL_ID"
     STORY_ID=$(synlynk story create --title "Verify first task" | grep -o 'story-[0-9a-f]*')
     synlynk goal link "$STORY_ID" --goal "$GOAL_ID"
     synlynk dispatch auto --task "Verify first task" --story "$STORY_ID"
     ```
     Inspect progress and outcome with `synlynk jobs`, `synlynk logs --job <job-id>`, and `synlynk status`.

---

## 6. Redacted Failure Preview (`synlynk report --last`)

If a first-run command or dispatch fails, inspect a redacted diagnostic bundle locally before filing anything:

```bash
synlynk report --last
```

What `synlynk report --last` does:
- Normalizes local home paths (`~`), redacts secret-like patterns, and withholds the repository remote unless you explicitly opt in.
- Prints the full public notice and redacted bundle for your review first.
- In a non-interactive shell, saves the redacted markdown preview to a temporary/local file and exits without opening or filing a GitHub issue.
- Refuses to file if any secret-like pattern remains in the rendered body.

For additional platform checks and error codes, see the [Diagnostics & Troubleshooting Guide](troubleshooting.md) and the [10-minute quickstart](../quickstart.md).
