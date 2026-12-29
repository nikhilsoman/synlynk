# Headless Review Dispatch Failures & Verification Disagreements (gh:#6135)

**Date:** 2026-12-29  
**Scope:** Read-only local investigation using `synlynk jobs --all`, `synlynk logs --job <id>`, local `state.db` / `jobs.json` / `.synlynk/logs/` records, and dispatch/verification source code.  
**Harnesses covered:** `claude`, `grok`, `agy`.

---

## Executive Summary

Headless review dispatches fail or are mislabelled across all three harnesses due to four distinct boundary bugs spanning the **dispatch contract**, **harness adapters**, **review/receipt prompts**, and the **status/effect verifier**:

| # | Symptom | Primary Root Cause | Fix Owner |
|---|---|---|---|
| 1 | `claude` review jobs ending `FAILED_NOOP_DENIED` with 0 tool calls | Receipt prompt instructs "print `SYNLYNK_TASK_RECEIVED` as your very first output"; under `claude --print --output-format json`, emitting that text-only line completes turn 1 (`stop_reason: end_turn`, `num_turns: 1`, `tool_call_count: 0`, exit `0`), after which `verify_job_effects()` denies the no-op. | **Dispatch contract / Review prompt** (plus **Harness adapter** streaming capture) |
| 2 | `grok` jobs ending `failed` or `"Log file not found"` | (a) Failures: `coordinator_worker.py` lease loss (`Coordination lease lost` -> exit `1` / `SIGTERM` exit `143`), provider `402` balance exhaustion (exit `1`), and `gh-shim` `rc=1` in verification; (b) `"Log file not found"`: `cmd_logs()` only checks `jobs.json` `log_file` (deleted with worktree) and `log_file_durable` (not backfilled by `worktree_hygiene` / `worktree_flow_prune`, or skipped when `jobs.json` status != `completed`), ignoring `<repo>/.synlynk/logs/<job_id>.log` and `daemon_jobs`. | **Dispatch contract** (lease/daemon env & durable log registration) + **Verifier / CLI (`logs.py`)** |
| 3 | `agy` jobs exiting with `0` tokens | (a) `agy --output-format json` buffers all output until process exit, so any killed/failed run (`exit -9`, `exit 1`, `exit 3`) leaves a `0`-byte log; (b) `_extract_agy_structured()` discards `usage` whenever `status != "SUCCESS"`. | **Harness adapter** (`agy` streaming/telemetry) + **Verifier / Cost extractor** (`costs.py`) |
| 4 | 2026-12-29 `grok` reviews (`job-58dad9e9` `FAILED_NOOP_DENIED`, `job-89332dd2` `failed_verification`) despite real PR reviews | Dual-store split-brain + `gh-shim` env leakage into `synlynk daemon`: `verify_effects.py` collapses `gh_write_verified() == None` into `STATUS_FAILED_NOOP_DENIED` in `jobs.json` (`job-58dad9e9`), while a restarted daemon (`_daemonize_via_reexec`) inherited `CLAUDECODE` + `gh-shim` on `PATH`, causing `_reconcile_terminal_jobs_json` to receive `stdout=""` (`rc=1`) from `gh pr view` and mark `job-89332dd2` `failed_verification` (`exit_code=1`). | **Verifier** (`verify_effects.py`, `jobs.py`, `gh_verify.py`) + **Dispatch contract** (`daemon.py` env sanitization) |

---

## 1. Claude Review Jobs Ending `FAILED_NOOP_DENIED` with Zero Tool Calls

### Observed Evidence

In local `jobs.json` (last 200 jobs), 19 `claude` `qa` jobs were recorded as `failed_noop_denied` (and 9 recent `claude` `qa` jobs in `daemon_jobs` as `succeeded_gh_write_failed`). Inspecting the logs and summaries reveals two sub-populations, the primary zero-tool-call failure being:

- **`job-c8e61ef4`** (`qa`, `review` on `pr:6312`, 2026-12-29, `claude-opus-5`, `exit_code: 0`):
  - `.synlynk/logs/job-c8e61ef4.log` (2,023 bytes):
    ```json
    {"stop_reason":"end_turn","usage":{"input_tokens":2,"cache_creation_input_tokens":60624,"cache_read_input_tokens":14125,"output_tokens":59},"permission_denials":[],"terminal_reason":"completed","is_error":false,"num_turns":1,"subtype":"success","result":"SYNLYNK_TASK_RECEIVED: 708fc625f36ee9957866eabf043685a72a55651f901799b19cf97ade9d5847f7"}
    ```
  - `.synlynk/logs/job-c8e61ef4.summary`:
    ```text
    status:   FAILED_NOOP_DENIED
    note:     Expected GitHub effect was not verified directly via gh
    stop_reason: end_turn
    tool_call_count: 0
    permission_denials: []
    ```
- **`job-6eab644c`** (`qa`, `review` on `pr:6246`, 2026-12-27, `claude-opus-5`, `exit_code: 0`):
  - `.synlynk/logs/job-6eab644c.log`: `num_turns: 1`, `stop_reason: "end_turn"`, `output_tokens: 66`, `permission_denials: []`, `result`: `"SYNLYNK_TASK_RECEIVED: 48e18512e66b71ea0d9f9f0a2b99f0b124e5f262584e87373fb55bc43c892d9e"`.
  - `.synlynk/logs/job-6eab644c.summary`: `status: succeeded_gh_write_failed`, `tool_call_count: 0`, `permission_denials: []`.
- Same signature in summaries of **`job-d500880d`** (`FAILED_NOOP_DENIED`, `tool_call_count: 0`, `output_tokens: 68`), **`job-f05b41e1`** (`succeeded_gh_write_failed`, `tool_call_count: 0`, `output_tokens: 61`), and **`job-925793d1`** (`FAILED_NOOP_DENIED`, `tool_call_count: 0`, `output_tokens: 63`).

*(Note: A second group of Dec 27 `claude` `qa` jobs such as `job-5e152bf6`, `job-d94bcdd8`, `job-dcc3ea65`, `job-f4c9ac6f` did run 9–28 turns and posted real reviews (`daemon_jobs.status = 'done'`), yet were mislabelled `failed_noop_denied` in `jobs.json` due to the flat-file vs. daemon split-brain described in Section 4.)*

### Specific Cause in Code

1. **Dispatch command (`synlynk/dispatch.py:6233`, `synlynk/harness_adapters/claude.py:21-27`)**:
   Claude is invoked with:
   `claude --print --model <model> --allowedTools Bash,Glob,Grep,LS,Read --output-format json < <prompt>.md`
   In `claude --print` mode, the CLI terminates the session with exit code `0` on the **first assistant response that has `stop_reason == "end_turn"` and contains no `tool_use` blocks**.
2. **Task Receipt prompt header (`synlynk/dispatch.py:3249-3277`, `_render_task_receipt_instruction`)**:
   Every dispatch prompt begins with:
   > `## Task Receipt (required)`  
   > `Before doing anything else, print this exact line as your very first output:`  
   > `SYNLYNK_TASK_RECEIVED: <sha256>`  
   > `Then proceed with the task below.`
   When the model obeys this literally by emitting `SYNLYNK_TASK_RECEIVED: <sha256>` as plain text without pairing a `tool_use` block in the same message, `claude --print` treats that text as the final answer (`num_turns: 1`, `terminal_reason: "completed"`, `tool_call_count: 0`, `permission_denials: []`). (`_format_job_summary` at `synlynk/dispatch.py:3091-3105` specifically instruments this failure mode via `_claude_receipt_diagnostics`.)
3. **Effect verifier (`synlynk/jobs.py:2682-2756`, `synlynk/verify_effects.py:345-425`)**:
   Because `exit_code == 0`, `permission_denials == []`, and `result` is non-empty (`SYNLYNK_TASK_RECEIVED: ...`), `_should_classify_permission_denied()` (`synlynk/jobs.py:516`) returns `False`. `_enforce_job_effect_verification()` then calls `verify_job_effects()` -> `gh_write_verified()`, finds no PR review on GitHub (`False`), and returns `STATUS_FAILED_NOOP_DENIED` (`synlynk/verify_effects.py:421`) in `jobs.json` / `.summary` (or `succeeded_gh_write_failed` in `daemon_jobs` via `synlynk/jobs.py:5390`).

### Where the Fix Belongs

- **Dispatch contract / Review prompt (`synlynk/dispatch.py:3249-3277`)**: Do not instruct `claude --print` to emit a standalone first-turn text receipt *"before doing anything else"*; for terminal-only `--print` runs, either require the receipt only alongside the first tool call / in the final response, or remove the first-output text requirement for `--print` harnesses (`_FINAL_RESULT_RECEIPT_HARNESSES` already notes Claude capture is terminal-only).
- **Harness adapter (`synlynk/harness_adapters/claude.py`, `synlynk/dispatch.py:6233`)**: Switch Claude headless capture to `--output-format stream-json --verbose` if early-turn telemetry is needed, and classify `num_turns == 1` + `tool_call_count == 0` + `result.startswith("SYNLYNK_TASK_RECEIVED:")` as a dedicated early-receipt abort rather than `FAILED_NOOP_DENIED`.

---

## 2. Grok Jobs Ending `failed` or `"Log file not found"`

### Observed Evidence

1. **`"Log file not found for job <id>"` despite log existing on disk**:
   - Running `synlynk logs --job job-58dad9e9` from the main workspace returns:
     `Log file not found for job job-58dad9e9.`
   - Yet `<repo>/.synlynk/logs/job-58dad9e9.log` exists on disk (5,372 bytes, `exit: 0`, full Grok JSON response approving PR #6326).
   - Running `synlynk logs --job <id>` from inside a worktree returns:
     `No job found with id '<id>'. Run synlynk jobs to list jobs.`
   - For older failed `grok` jobs (`job-6673c4b4`, `job-fae90a64`, `job-4ae28ff0`, `job-809656b3`, `job-e67fa5f7`, `job-c2034289`), both the worktree log and `<repo>/.synlynk/logs/<job_id>.log` are absent (`central_exists: False`), leaving only `.summary`.

2. **Grok jobs ending `failed`**:
   - **Coordination lease loss (`exit 1` / `exit 143` SIGTERM)**:
     - `job-74c56156` (2026-12-29, `qa` review on PR #6306, `exit_code: 1`, `status: failed`): centralized log contains only:
       ```text
       Hooks loaded with 2 errors. See /hooks or grok inspect.
       Coordination lease lost
       ```
     - `job-b450d89c` (2026-12-29, `qa` review on PR #6310, `exit_code: 143`, `status: failed`): centralized log contains only `Hooks loaded with 2 errors...`, even though `daemon_jobs.gh_write_verified` is `'true'` (the PR review posted before `SIGTERM`, producing `job_status_shadow` `reason_code: "false_failure"`, `disagreement: 1`).
   - **Provider quota / balance exhaustion (`exit 1`)**:
     - `job-718d7371` and `job-a807c9a1` (2026-12-22, `exit_code: 1`, `status: failed`): logs contain:
       `{"type":"error","message":"Internal error: {\n  \"message\": \"API error (status 402 Payment Required): Grok Build usage balance exhausted\",\n  \"http_status\": 402...`
   - **Hook errors + `failed_verification`**:
     - `job-89332dd2` (2026-12-29, `qa` review on PR #6328): `status: failed_verification`, `exit_code: 1` (see Section 4).

### Specific Cause in Code

1. **`cmd_logs` and `_load_jobs` (`synlynk/logs.py:87-100`, `synlynk/jobs.py:239-247`)**:
   - `_load_jobs()` (`synlynk/jobs.py:239`) reads `JOBS_FILE` (`.synlynk/jobs.json` relative to `os.getcwd()`), so running `synlynk logs` from a worktree fails to locate any job.
   - `cmd_logs()` (`synlynk/logs.py:92-100`) checks only `job.get("log_file")` (which points inside the disposable worktree `<worktree>/.synlynk/logs/<job_id>.log`, `synlynk/dispatch.py:6314`) and `job.get("log_file_durable")` from `jobs.json`. It **never** falls back to `_daemon_state_path("logs", f"{job_id}.log")` or `daemon_jobs.log_path` in `state.db`.
2. **Incomplete `log_file_durable` registration during worktree cleanup (`synlynk/jobs.py:1210-1299, 1369-1371, 3485`, `synlynk/worktree_hygiene.py:399-407`, `synlynk/worktree_flow_prune.py:114-129`)**:
   - `_finalize_completed_worktree_job()` -> `_cleanup_noop_worktree(job)` (`synlynk/jobs.py:1711`) only runs when `jobs.json` has `status == "completed"` (`synlynk/jobs.py:3485`). When `job-58dad9e9` was marked `failed_noop_denied` in `jobs.json`, `_cleanup_noop_worktree` did not run; later worktree pruning (`worktree_hygiene.py:402-405`) called `_preserve_job_log_before_worktree_removal(entry.path, job_id, repo_root=repo_root)` **without passing `job`**, copying the file to `.synlynk/logs/job-58dad9e9.log` while leaving `jobs.json["log_file_durable"] = None` (and the live `state.db` `daemon_jobs` schema does not yet have a `log_file_durable` column).
   - For older failed jobs (`job-6673c4b4`, `job-fae90a64`, etc.), worktrees were removed before durable preservation existed or without preserving logs on failure.
3. **Lease renewal termination (`synlynk/coordinator_worker.py:39-55`)**:
   - `coordinator_worker.py` polls `coordinator.renew(conn, attempt, token)` every `heartbeat_seconds`; if `renew()` returns `False` or raises `sqlite3.Error` (captured and swallowed at lines 45-47), it immediately prints `"Coordination lease lost"`, calls `_record_exit(1)`, and signals `SIGTERM` to the process group (`os.killpg` -> exit `1` or `143`).
4. **402 error classification (`synlynk/harness_adapters/grok.py:45`, `synlynk/jobs.py:6284`)**:
   - `GrokAdapter._classify()` maps `"402"` / `"balance exhausted"` to `FailureKind.QUOTA_EXHAUSTED`, and `_format_job_summary` checks `_log_is_provider_quota_exhausted()`, but `_gtv_status_for_daemon_exit()` (`synlynk/jobs.py:5219`) only checks exit code + `structured_telemetry` (`available` is False for Grok error logs) and persists `status = "failed"` in `daemon_jobs`.

### Where the Fix Belongs

- **Verifier / CLI (`synlynk/logs.py:87-100`, `synlynk/jobs.py:239`)**: Make `cmd_logs()` fall back to `_daemon_state_path("logs", f"{job_id}.log")` and `daemon_jobs` when `jobs.json` lacks `log_file_durable`, and resolve `JOBS_FILE` via `_repo_common_dir()` rather than `cwd`.
- **Dispatch contract (`synlynk/worktree_hygiene.py:399-407`, `synlynk/jobs.py:1210-1299`, `synlynk/coordinator_worker.py:39-55`)**: Always persist durable log paths into both `daemon_jobs` and `jobs.json` on any worktree cleanup (regardless of job status), and distinguish transient `sqlite3.Error` lock contention from genuine lease revocation in `coordinator_worker.py` (while checking remote GH effects before marking `SIGTERM` jobs `failed`, as in `job-b450d89c`).
- **Harness adapter (`synlynk/harness_adapters/grok.py`)**: Wire `GrokAdapter.classify_failure()` into daemon/reconcile status classification so `402` errors are surfaced as `quota_exhausted` rather than generic `failed`.

---

## 3. Agy Jobs Exiting with 0 Tokens

### Observed Evidence

In `state.db` (`daemon_jobs` joined with `cost_entries`) and `.synlynk/logs/`:

- **Zero-byte logs on non-zero/timeout exits (`0` tokens extracted)**:
  - `job-8f6cf6dc` (2026-12-24, `qa` `review`, `failed`, `exit_code: 1`): `cost_entries` has `input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, total_cost_usd: 0.0`, summary has `cost: $0.00 (0 in / 0 out, structured_output)`.
  - `job-fbf0ba88` (2026-12-29, `timed_out`, `exit_code: -9`) and `job-305e76bc` (2026-12-29, `timed_out`, `exit_code: -9`): both have `0`-byte `.log` files on disk (`cost_entries` fell back to `estimated_tshirt` `5000 / 2000`, while `.summary` recorded `0 in / 0 out`).
  - Older `agy` `qa` `review` jobs exiting `1` or `3` (`job-29e80daa` duration `224.0s` `QUOTA_EXHAUSTED`, `job-21f4cf98`, `job-7f3c11c0`, `job-b775c95a`, `job-d5ab488a`, `job-50134595`, `job-c1d1b4c7`, `job-e4f3b75a`, `job-08bca7c0`, `job-04641e7d`, `job-ab974c6b`, `job-2258ab91`) all recorded `input_tokens: 0, output_tokens: 0, total_cost_usd: 0.0` in `cost_entries` (`cost_source: estimated_token_rate`).
- **Non-`"SUCCESS"` JSON with real `usage` discarded (`0` tokens in summary)**:
  - `job-fea7308b.log` (548 bytes):
    ```text
    error: interrupted
    {"conversation_id":"...","status":"ERROR","response":"...","error":"interrupted","duration_seconds":82.814058,"num_turns":1,"usage":{"input_tokens":77233,"output_tokens":2941,"thinking_tokens":1575,"cache_read_tokens":255980,"total_tokens":80174}}
    ```
    Despite `usage` reporting `77,233` input and `2,941` output (+ `1,575` thinking) tokens, `job-fea7308b.summary` reported `cost: $0.00 (0 in / 0 out, structured_output)`.
- **Successful review with missing `cost_entries` row**:
  - `job-e340af45` (2026-12-24, `qa` `review`, `done`, `exit_code: 0`): `.log` (1,739 bytes) and `.summary` show `46,373 in / 7,283 out`, yet `cost_entries` has no row (`NULL`) and `daemon_jobs.cost_missing_reason` is `None`.

### Specific Cause in Code

1. **Terminal-only JSON buffering (`synlynk/dispatch.py:6235-6240`, `synlynk/costs.py:230-238`)**:
   `agy` is dispatched with `--output-format json --print-timeout <10m0s|30m0s> -p "$synlynk_prompt" > <log> 2>&1`. Unlike `codex --json` or `claude --output-format stream-json`, `agy --output-format json` emits **one JSON object only at normal completion** (verified live: a running `agy` job's log remains `0` bytes until completion). Any process killed by stall/timeout (`-9`, e.g., `job-305e76bc`, `job-fbf0ba88`) or failing mid-flight (`exit 1` / `exit 3`, e.g., `job-29e80daa` after `224.0s`) produces an empty log, so `extract_tokens("", agent="agy")` returns `(0, 0)`.
2. **`status != "SUCCESS"` rejection in `_extract_agy_structured` (`synlynk/costs.py:249-250`)**:
   ```python
   if not isinstance(event, dict) or event.get("status") != "SUCCESS":
       return None
   ```
   When `agy` exits with `"status": "ERROR"` while still reporting a valid `"usage"` object (`job-fea7308b`), `_extract_agy_structured()` explicitly rejects it and returns `None`.
3. **Permission flag pitfall for non-`gh-write` reviews (`synlynk/harness_adapters/agy.py:10-14`, `synlynk/dispatch.py:1649-1658`)**:
   If `agy` is dispatched with `permissions == ["read:*"]` (without `run:shell`), `AgyAdapter.translate_permissions()` emits `["--mode", "plan"]`, which blocks shell execution of `gh`; for `--requires-gh-write` reviews (`run:shell` auto-appended at `synlynk/dispatch.py:5998`), `--sandbox` is emitted instead.

### Where the Fix Belongs

- **Harness adapter (`synlynk/harness_adapters/agy.py`, `synlynk/dispatch.py:6235`)**: Emit streaming JSONL telemetry (or periodic usage checkpoints) from the `agy` CLI in `--output-format` so tokens consumed before a timeout/abort are not lost in a `0`-byte buffer.
- **Verifier / Cost extractor (`synlynk/costs.py:230-263`)**: Remove the `event.get("status") != "SUCCESS"` gate in `_extract_agy_structured()` and parse `"usage"` from any valid JSON line/envelope (including `"status": "ERROR"`), and ensure terminal reconciliation in `jobs.py` calls `_ensure_daemon_job_cost_entry()` reliably (avoiding `NULL` rows like `job-e340af45`).

---

## 4. Two 2026-12-29 Grok Review Jobs (`job-58dad9e9` and `job-89332dd2`) That Posted Real PR Reviews but Were Marked Failed

### Observed Evidence

Both jobs were `grok` `qa` reviews with `requires_gh_write=1`, `gh_write_expect="review_posted"`, and `gh_write_author="synlynk-synlynk-qa[bot]"`:

1. **`job-58dad9e9`** (PR #6326, started `2026-12-29T11:16:23` local / `05:46:23Z`):
   - **Reality (`.synlynk/logs/job-58dad9e9.log`, `.log.exit = 0`, `daemon_jobs.gh_write_evidence`)**:
     Grok posted an `APPROVED` review (`PRR_kwDOSe-6J88AAAABhdoJ1w`) on commit `363a0d71...` at `2026-12-29T05:47:20Z` (`11:17:20` local).
   - **Disagreement in `jobs.json` (`synlynk jobs` legacy projection)**:
     `jobs.json` recorded `"status": "failed_noop_denied"`, `"ended_at": "2026-12-29T11:19:01"`, `"exit_code": 0`, `"log_file_durable": null`.
   - **`state.db` (`daemon_jobs` + `job_terminal_decision`)**:
     Two minutes later, `_reconcile_daemon_jobs` (`event 7301` at `11:21:29`) verified PR #6326 via `gh pr view`, recorded `gh_write_verified = "true"`, `status = "done"`, and `job_terminal_decision = "completed"` (`contract_effect_verified`).

2. **`job-89332dd2`** (PR #6328, started `2026-12-29T11:40:00` local / `06:10:00Z`, ended `11:41:01`):
   - **Reality (`.synlynk/logs/job-89332dd2.log`, `.log.exit = 0`, `launchd.log`)**:
     `Approved PR **#6328** at head 782f70bbd4b72fcbbe1fae6b8f035cee62c99f25. gh pr review --approve exited 0.` `launchd.log` printed `status: OK (exit 0)` and `🧹 removed no-op worktree; kept branch dispatch/grok/job-89332dd2`. `jobs.json` recorded `"status": "completed"`, `"exit_code": 0`, `"log_file_durable": ".../.synlynk/logs/job-89332dd2.log"`.
   - **Disagreement in `state.db` (`synlynk jobs --all`)**:
     `daemon_jobs` shows `status: "failed_verification"`, `exit_code: 1`, `gh_write_verified: "unknown"`, `gh_write_verification_attempts: 3`.
     `job_terminal_decision` shows `status: "failed_verification"`, `decision_reason: "verification_budget_exhausted"`.
     `daemon_jobs.gh_write_evidence` shows all 3 verification attempts had empty stdout:
     ```json
     "attempts": [
       {"raw": "", "reviews": null, "matched": null},
       {"raw": "", "reviews": null, "matched": null},
       {"raw": "", "reviews": null, "matched": null}
     ]
     ```
     And `events` (`id=7303`, `2026-12-29T11:51:04`) confirms this was settled by `_reconcile_terminal_jobs_json` (`"source": "jobs.json"`).

### Specific Causes in Code

#### A. Why `job-58dad9e9` became `FAILED_NOOP_DENIED` in `jobs.json`

1. **`verify_job_effects()` collapses `None` (unknown/CLI failure) into `FAILED_NOOP_DENIED` (`synlynk/verify_effects.py:352-425`)**:
   `_reconcile_jobs_unlocked()` (`synlynk/jobs.py:2834`, triggered by CLI commands per `synlynk/cli.py:3116`) calls `_enforce_job_effect_verification()` (`synlynk/jobs.py:2682`) -> `verify_job_effects()`, which runs `gh_write_verified()` **without** `allow_network` gating or retries. `gh_write_verified()` (`synlynk/gh_verify.py:247`) returns tri-state `Optional[bool]` (`None` when `gh` fails/blocks/is sandboxed), but `verify_effects.py:354, 405` checks `if not gh_ok:` and immediately returns `STATUS_FAILED_NOOP_DENIED` on `None`.
2. **Brittle transcript fallback regex (`synlynk/verify_effects.py:49, 354-367`)**:
   When `gh_ok` is falsy, `extract_transcript_gh_evidence()` only matches `Approved pull request #(\d+)` or `gh pr review (\d+) .*--approve`. `job-58dad9e9.log` wrote `Approved PR #6326` and `gh pr review --approve` (no PR number on that command), so transcript fallback also missed it.
3. **Dual-store divergence (`jobs.json` vs `daemon_jobs`)**:
   Because `jobs.json` already recorded `failed_noop_denied` at `11:19:01`, `_reconcile_daemon_jobs_once` later updated `daemon_jobs` to `done` at `11:21:20` without ever healing `jobs.json` (and `_reconcile_terminal_jobs_json` ignores `failed_noop_denied` in its `terminal_statuses` map at `synlynk/jobs.py:4943`).

#### B. Why `job-89332dd2` became `failed_verification` (`exit_code: 1`) in `daemon_jobs`

1. **Daemon inherited harness env + `gh-shim` on restart (`synlynk/daemon.py:258`, `synlynk/gh_shim.py:27-55, 443-485`)**:
   Process inspection of the active daemon (`started 11:29:46`, between `job-58dad9e9` at `11:21` and `job-89332dd2` at `11:40`) showed `CLAUDECODE` in its environment and `~/.synlynk/gh-shim` prepended to `PATH`. `_daemonize_via_reexec()` (`synlynk/daemon.py:258`) copies `os.environ` verbatim (`env = {**os.environ, "_SYNLYNK_DAEMON_CHILD": "1"}`) without stripping harness markers or `gh-shim`.
2. **`gh_verify.py` calls bare `gh` and hits `gh-shim` refusal (`synlynk/gh_verify.py:301, 323`, `synlynk/gh_shim.py:474-476`)**:
   `gh_write_verified()` runs `subprocess.run(["gh", "pr", "view", number, ...])` without `_role_gh_env_for_job` or bypassing `gh-shim`. Because `CLAUDECODE` was set and neither `GH_TOKEN` nor `SYNLYNK_GH_ROLE` was set in the daemon, `gh-shim` refused every `gh pr view` call with exit code `1`, empty `stdout` (`""`), and `REFUSAL` on `stderr` (reproduced locally: `rc=1, stdout='', stderr='synlynk gh refused: ...'`).
   Consequently, **all 13** `2026-12-29` `completed` jobs in `jobs.json` that passed through `_reconcile_terminal_jobs_json` after `11:29:46` got `raw: ""` x 3 and `gh_write_verified = "unknown"` (overwriting `gh_write_verified` even on already-`done` jobs like `job-454ec528`, `job-562aa153`, `job-e4bd57bd` while logging `[reconcile] no-op ... attempted status=failed_verification` to `daemon.log`).
3. **Transcript fallback missed `log_file_durable` and regex didn't match (`synlynk/jobs.py:5363-5377`, `synlynk/verify_effects.py:49`)**:
   `_apply_gh_write_verification()` queries only `SELECT log_path FROM daemon_jobs` (`synlynk/jobs.py:5366`), which pointed inside the already-removed worktree, ignoring `log_file_durable` / central `.synlynk/logs/job-89332dd2.log`. Even if read, `Approved PR **#6328**` does not match `Approved pull request #(\d+)`.
4. **Forced `failed_verification` and fabricated `exit_code: 1` (`synlynk/jobs.py:5028-5036, 5417-5423`)**:
   After 3 `gh-shim` refusals (`attempts == _GH_WRITE_VERIFICATION_RETRY_CAP == 3`), `_reconcile_terminal_jobs_json()` hit `_terminal_status_after_verification()`, converting `status="done"` / `exit_code=0` into `status="failed_verification"` / `exit_code=1` and settling `job_terminal_decision` with `decision_reason="verification_budget_exhausted"`.
   *(Secondary bug in `synlynk/job_truth.py:165, 490`: `build_github_effect_contract` passes naive local `started_at` `"2026-12-29T11:40:00"` into `_parse_utc()`, which stamps `verification_deadline_at` as `"2026-12-29T11:45:00+00:00"` instead of `06:15:00+00:00`, shifting deadlines forward by the host UTC offset.)*

### Where the Fix Belongs

- **Dispatch contract (`synlynk/daemon.py:258`)**: Sanitize daemon child environments in `_daemonize_via_reexec()` (strip `HARNESS_ENV_KEYS` like `CLAUDECODE` and strip `~/.synlynk/gh-shim` from `PATH`), and retire or unify `jobs.json` so `_reconcile_terminal_jobs_json` never re-verifies already-settled `done` jobs (`synlynk/jobs.py:4963`).
- **Verifier (`synlynk/verify_effects.py`, `synlynk/gh_verify.py`, `synlynk/jobs.py`, `synlynk/job_truth.py`)**:
  1. In `verify_effects.py:354, 405`, do **not** collapse `gh_write_verified() is None` into `STATUS_FAILED_NOOP_DENIED` (only explicit `False` is denial; `None` must remain pending/unknown).
  2. In `gh_verify.py` / `_apply_gh_write_verification()`, invoke real `gh` (bypassing `gh-shim` or passing read-only/role auth) and capture `stderr` in `evidence` when `returncode != 0`.
  3. In `_apply_gh_write_verification()` (`synlynk/jobs.py:5366`), check `_daemon_state_path("logs", f"{job_id}.log")` / `log_file_durable` when `log_path` was removed, and never overwrite a verified `exit_code == 0` with `1` on verification failure.
  4. In `synlynk/job_truth.py:165`, parse naive `started_at` as local wall time (`naive_as="local"`) like `gh_verify.py:121`.
