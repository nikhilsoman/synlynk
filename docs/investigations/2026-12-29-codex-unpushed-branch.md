# Investigation: Codex `implement` Dispatch Jobs Ending as `unpushed_branch` (gh:#6020)

**Date:** 2026-12-29
**Scope:** Read-only local evidence investigation (`synlynk jobs --all`, local `state.db` / `jobs.json`, job logs/summaries, and `synlynk/` source).

## Executive Summary

Codex `implement` dispatch jobs commit valid work in their isolated worktrees and exit `0`, yet routinely settle as `unpushed_branch` (`exit_code = 1`, no remote branch, no PR) because **both** post-exit reconciliation paths fail to execute host-side push and PR creation before checking remote branch reachability:

1. **Flat-file reconciliation (`_reconcile_jobs_unlocked`) runs effect verification *before* finalization**: `_enforce_job_effect_verification()` (`synlynk/jobs.py:3182, 3456`) delegates to `verify_job_effects()` (`synlynk/verify_effects.py:434-442`), sees unpushed local commits, and overwrites `job["status"] = "unpushed_branch"` and `job["exit_code"] = 1`. Because the subsequent `_finalize_completed_worktree_job()` call is gated on `if job.get("status") == "completed":` (`synlynk/jobs.py:3204, 3478`), **both `_push_worktree_branch_if_needed()` and `_maybe_open_worktree_pr()` are skipped**.
2. **Daemon SQLite reconciliation (`_reconcile_daemon_jobs_once`) never calls finalization at all**: `_reconcile_daemon_jobs_once()` (`synlynk/jobs.py:5889-6525`) transitions an exit-`0` / `turn.completed` Codex job to `"done"` (`synlynk/jobs.py:6289-6297`) and immediately calls `_guard_unpushed_branch()` (`synlynk/jobs.py:6300`), which marks it `unpushed_branch` (`exit_code = 1`, `gh_write_verified = 'false'`). Neither `_finalize_completed_worktree_job()` nor `_push_worktree_branch_if_needed()` nor `_maybe_open_worktree_pr()` is ever invoked from daemon reconciliation.

Meanwhile, host-side credentials (`dev` role GitHub App token) and `merge_authority.push_gate` (`"merge"`, allowing `dispatch/*`, `chore/*`, `fix/*`, `feat/*`) are present and permit pushing.

---

## Local Evidence Observed

### 1. Recent Job Statuses (`synlynk jobs --all` / `state.db` `daemon_jobs` / `.synlynk/jobs.json`)

In the recent 100-job window per harness in `daemon_jobs`:
- **Codex:** `done`: 58, `unpushed_branch`: 18, `circuit_breaker_tripped`: 13, `completed_without_changes`: 5, `failed`: 2, `failed_verification`: 2, `timed_out`: 2.
- **Agy:** `done`: 43, `unpushed_branch`: 25, `failed`: 12, `succeeded_gh_write_failed`: 9, `timed_out`: 8, `circuit_breaker_tripped`: 1, `SCOPE_REVIEW_REQUIRED`: 1, `running`: 1.

Sample Codex and Agy `unpushed_branch` records inspected locally:

| Job ID | Agent | Task Type | `requires_gh_write` | `.exit` / Log Outcome | `daemon_jobs.status` (`exit_code`) | `jobs.json` status |
| :--- | :--- | :--- | :---: | :--- | :--- | :--- |
| `job-ce6b54c7` | `codex` | `""` (`implement` brief) | `0` | `.exit = 0`, `turn.completed`, 3 commits on `dispatch/codex/job-ce6b54c7`, clean working tree | `unpushed_branch` (`1`) | `unpushed_branch` (`1`) |
| `job-84459288` | `codex` | `""` (`Fix` brief) | `0` | Summary: `status: FAILED (exit 1)`, `note: structured harness completion event`, 119 files touched | `unpushed_branch` (`1`) | `unpushed_branch` (`1`) |
| `job-8242d92c` | `codex` | `implement` | `0` | Summary: `status: FAILED (exit 1)`, `note: structured harness completion event`, 2 files touched | `unpushed_branch` (`1`) | not present |
| `job-f64f398b` | `codex` | `test` | `0` | Summary: `status: FAILED (exit 1)`, `note: structured harness completion event`, 1 file touched | `unpushed_branch` (`1`) | not present |
| `job-0c3d77d1` | `codex` | `implement` | `1` | Summary: `status: OK (exit 0)`, 4 files touched | `unpushed_branch` (`1`) | `completed` (`0`) |
| `job-430565dd` | `codex` | `implement` | `1` | `.exit = 0`, `turn.completed`, agent pushed `feat/codex/label-eval-verifier` and opened PR #6185, while `daemon_jobs.worktree_branch` remained `dispatch/codex/job-430565dd` | `unpushed_branch` (`1`) | not present |
| `job-86d066bd` | `agy` | `implement` | `0` | Summary: `status: FAILED (exit 1)`, 2 files touched | `unpushed_branch` (`1`) | `unpushed_branch` (`1`) |
| `job-ee53d860` | `agy` | `pm` | `0` | Log tail: `"status":"SUCCESS"`, 1 local commit ahead of `origin/main`, not pushed; summary: `status: UNPUSHED_BRANCH`, `note: local commits are not reachable on origin/dispatch/agy/job-ee53d860` | `unpushed_branch` (`1`) | `unpushed_branch` (`1`) |

### 2. Log Excerpts Confirming Clean In-Worktree Completion

- **`job-ce6b54c7` (`codex`, `unpushed_branch`, `.exit` = `0`):**
  The job committed locally and terminated cleanly via `turn.completed`, never attempting `git push` or `gh pr create`:
  ```json
  {"type":"item.completed","item":{"id":"item_55","type":"command_execution","command":"/bin/zsh -lc 'git commit -m \"feat(planning): add role directives and plan publishing\" ...'"}}
  {"type":"item.completed","item":{"id":"item_58","type":"agent_message","text":"Implemented Tasks 5, 6, 7, 7b, and 8:..."}}
  {"type":"turn.completed","usage":{"input_tokens":1919508,...,"output_tokens":8636}}
  ```
  Worktree check on `dispatch/codex/job-ce6b54c7` confirmed clean working tree, 3 commits ahead, and empty `git ls-remote --heads origin dispatch/codex/job-ce6b54c7`.

- **`job-ee53d860` (`agy`, `unpushed_branch`, task explicitly forbade pushing):**
  ```json
  {"status":"SUCCESS","response":"SYNLYNK_TASK_RECEIVED: ...\nSYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev\n..."}
  ```
  Its generated `.summary` carries the verbatim `verify_job_effects()` failure reason:
  ```text
  status:   UNPUSHED_BRANCH
  note:     local commits are not reachable on origin/dispatch/agy/job-ee53d860
  ```

- **`job-84459288` (`codex`, `unpushed_branch`):**
  Its `.summary` carries the verbatim `_gtv_status_for_daemon_exit()` note alongside `exit_code = 1`:
  ```text
  status:   FAILED (exit 1)
  note:     structured harness completion event
  ```
  Confirming `_reconcile_daemon_jobs_once()` parsed `turn.completed` as `("done", 0, None, "structured harness completion event")` (`synlynk/jobs.py:5204`), and `_guard_unpushed_branch()` (`synlynk/jobs.py:6300`) flipped `status` to `unpushed_branch` and `exit_code` to `1` (`synlynk/jobs.py:6314`).

*(Note on `synlynk logs --job`: `synlynk/logs.py:87-91` loads only flat-file `.synlynk/jobs.json` from the current working directory; jobs absent from a worktree's local `jobs.json` report `No job found with id` there and must be inspected via the primary workspace's `jobs.json` / `state.db` `log_path` / central `.synlynk/logs/<job_id>.summary`.)*

---

## Answers to Investigation Questions

### (1) Which step is skipped or fails, with file and line or log excerpt

1. **In flat-file reconciliation (`_reconcile_jobs_unlocked`, `synlynk/jobs.py:2834-3518`):**
   - Both the `waitpid` branch (`synlynk/jobs.py:3179-3208`) and the `ProcessLookupError` branch (`synlynk/jobs.py:3453-3482`) execute in the wrong order:
     1. `_enforce_job_effect_verification(job, git_state, sentinel_path)` runs at **`synlynk/jobs.py:3182`** (and **`3456`**).
     2. Inside it, `verify_job_effects()` (`synlynk/verify_effects.py:434-442`) checks `local_commits_pushed(worktree_path, worktree_branch, base_sha)` and `github_branch_effect_verified(worktree_branch, since=started_at)`. When local commits exist (`commits_ahead > 0`) and have not been pushed yet, it returns `EffectVerificationResult(verified=False, status="unpushed_branch", reason=f"local commits are not reachable on origin/{worktree_branch}")`.
     3. `_enforce_job_effect_verification()` (`synlynk/jobs.py:2746-2758`) overwrites `job["status"] = "unpushed_branch"` and `job["exit_code"] = 1`.
     4. Lines **`3190` / `3201` / `3204`** (and **`3464` / `3475` / `3478`**) gate `_apply_dispatch_gate(job)` and `_finalize_completed_worktree_job(job, git_state)` on `if job.get("status") == "completed":`.
     5. Because `status` is already `"unpushed_branch"`, **`_finalize_completed_worktree_job()` (`synlynk/jobs.py:1693-1831`) is skipped completely**, so neither `_push_worktree_branch_if_needed()` (`synlynk/jobs.py:1806`) nor `_maybe_open_worktree_pr()` (`synlynk/jobs.py:1819`) runs.

2. **In daemon SQLite reconciliation (`_reconcile_daemon_jobs_once`, `synlynk/jobs.py:5889-6525`):**
   - Called by `synlynk daemon` (`synlynk/daemon.py:1559, 1915`) and `synlynk jobs` (`synlynk/jobs.py:6814`).
   - `_finalize_completed_worktree_job()` is **not called anywhere in `_reconcile_daemon_jobs_once()`** (its only two call sites in the entire codebase are `synlynk/jobs.py:3205` and `synlynk/jobs.py:3479`).
   - Instead, right after `_gtv_status_for_daemon_exit()` (`synlynk/jobs.py:6289-6297`) resolves `status = "done", exit_code = 0`, line **`6300`** (as well as lines `6084` and `6207` on the other sub-paths) immediately runs `_guard_unpushed_branch()` (`synlynk/jobs.py:5749-5790`), which sets `gh_write_verified = 'false'` (`synlynk/jobs.py:5785`), returns `STATUS_UNPUSHED_BRANCH` (`"unpushed_branch"`), and line **`6314`** sets `exit_code = 1`.

3. **Secondary credential-helper gap in `_push_worktree_branch_if_needed()` (`synlynk/jobs.py:1003-1072`):**
   - Even when reached, `_push_worktree_branch_if_needed()` runs `git -C <worktree> push origin <branch>` (`synlynk/jobs.py:1037`) with `env=_role_gh_env_for_job(job)` (`GH_TOKEN`, `GITHUB_TOKEN`, and `GH_CONFIG_DIR=_isolated_gh_config_dir()`), **without** `-c credential.helper= -c credential.helper=!gh auth git-credential` (unlike `push_with_role_token()` in `synlynk/push_gate.py:508-511`). Because `remote.origin.url` uses `https`, plain `git push` ignores `GH_TOKEN` unless the host credential helper already invokes `gh`.

---

### (2) Root cause classification: sandbox network vs. missing host credentials vs. skipped PR/push finalization

- **In-job sandbox network (by-design precondition, NOT the host-side failure):**
  - Codex `implement` / `test` dispatches without `--requires-gh-write` run with `non_interactive_flags = ["exec", "-", "-s", "workspace-write"]` (`synlynk/_constants.py:139-143`) and `_ROLE_PERMISSION_DEFAULTS["implement"] = ["read:*", "write:src/", "run:tests"]` (`synlynk/_constants.py:42`).
  - Codex network egress (`-c sandbox_workspace_write.network_access=true` via `_codex_network_flags()`, `synlynk/dispatch.py:964-969`) is only enabled when `_CODEX_NETWORK_PERMISSION` (`"run:install"`, `synlynk/_constants.py:62`) is granted—which `dispatch_agent()` only auto-adds when `requires_gh_write` is True (`synlynk/dispatch.py:5993-5994`, `_permissions_to_flags` at `1668-1684`, `6243-6246`). Similarly, `_build_subprocess_env()` (`synlynk/dispatch.py:1900-1960`) withholds `GH_TOKEN` / `GITHUB_TOKEN` unless `requires_gh_write` is True.
  - Thus Codex cannot push from inside an `implement` job. That isolation is intentional so unprivileged implementers do not hold GitHub tokens; the host-side finalizer is responsible for pushing and opening the PR.
  - *(Note: Even on `requires_gh_write=True` jobs like `job-430565dd`, if the agent checks out a human branch such as `feat/codex/label-eval-verifier`, `_reconcile_daemon_jobs_once()` checks `persisted_worktree_branch` `dispatch/codex/job-430565dd` rather than calling `_resolve_finalize_worktree_branch()` at `synlynk/jobs.py:1648`, still yielding `unpushed_branch`.)*

- **Missing credentials for host-side push (disproved):**
  - Checked locally without printing secret material: `_resolve_dispatch_gh_token("dev")` returns a valid token (`True`), and `evaluate_role_push("dispatch/codex/job-test")` returns `PushGateDecision(allowed=True, push_gate='merge', ...)` against `.synlynk/policy.json` (`merge_authority.push_gate = "merge"`).
  - `_role_gh_env_for_job(job)` (`synlynk/jobs.py:1397-1435`) has everything needed to push `dispatch/*` branches host-side using the `dev` GitHub App token.

- **Host-side push / PR-opening finalization skipped (PRIMARY CAUSE):**
  - `_finalize_completed_worktree_job()` (which calls both `_push_worktree_branch_if_needed()` and `_maybe_open_worktree_pr()`) is **skipped** by `_enforce_job_effect_verification()` ordering in `_reconcile_jobs_unlocked()`, and **missing entirely** from `_reconcile_daemon_jobs_once()`.
  - `_maybe_open_worktree_pr()`'s own internal skip conditions (`is_review_task`, `is_merge_task`, `is_empty_gh_write_worktree`, `has_skip_phrase`, missing role token at `synlynk/jobs.py:1484-1546`) are not what caused `implement` jobs to skip PR creation—`_maybe_open_worktree_pr()` was never invoked.

---

### (3) Why Agy occasionally shows the same status

Local `daemon_jobs` data confirms Agy also hits `unpushed_branch` (`25/100` in the recent snapshot) for the same host-side reason, with an important difference in when it triggers:

1. **Same reconciliation failure whenever Agy commits without pushing:**
   - Agy dispatches without `--requires-gh-write` receive no `GH_TOKEN` / `GITHUB_TOKEN` in `_build_subprocess_env()` (`synlynk/dispatch.py:1900-1960`), run under `--sandbox` (`synlynk/dispatch.py:1658`) with `## Permissions` prepended to the prompt (`synlynk/dispatch.py:6006-6008`).
   - When an Agy job commits locally (`commits_ahead > 0`) without pushing—either because it has no GitHub token/push grant or because the task explicitly forbids pushing (observed in `job-00d1fa20` and `job-ee53d860`)—it exits `0` (`"status":"SUCCESS"`), hits `_enforce_job_effect_verification()` / `_guard_unpushed_branch()`, skips/lacks `_finalize_completed_worktree_job()`, and settles as `unpushed_branch` (`exit_code = 1`).
2. **Why it is *occasional* for Agy compared to Codex:**
   - Unlike Codex (`-s workspace-write` blocks all network unless `run:install` is set), Agy runs with outbound network access (`synlynk/_constants.py:182`) and without Codex's Seatbelt network block, so `requires_gh_write` or host-authenticated pushes succeed more often when permitted.
   - When Agy leaves dirty uncommitted changes with `commits_ahead == 0` (observed on jobs that did not commit locally), `_guard_unpushed_branch()` (`synlynk/jobs.py:5756`: `if not git_state or not git_state.get("commits_ahead"): return status`) returns `"done"` without flagging `unpushed_branch`.
   - Additionally, a `jobs.json` ↔ `daemon_jobs` split-brain affects Agy jobs (`job-29c698fd`, `job-ab45298f`, `job-ebad9f44`, `job-061b7f59`): `.synlynk/jobs.json` records `status = "unpushed_branch"`, while `daemon_jobs` records `status = "done"` because `_reconcile_terminal_jobs_json()` (`synlynk/jobs.py:4938-4948`) omits `"unpushed_branch"` from its `terminal_statuses` mapping.

---

### (4) Smallest fix that pushes the branch host-side without giving the job a personal token

Use the existing parent-process role-token App infrastructure (`_role_gh_env_for_job` + `push_with_role_token` in `synlynk/push_gate.py:478-544`)—keeping jobs completely free of personal tokens and keeping Codex `implement` sandboxes network-disabled:

1. **Run finalization before unpushed-branch effect verification in `_reconcile_jobs_unlocked()` (`synlynk/jobs.py:3179-3208` and `3453-3482`):**
   - For `job["status"] == "completed"`, run `_apply_dispatch_gate(job)` and `_finalize_completed_worktree_job(job, git_state)` **before** `_enforce_job_effect_verification(job, git_state, sentinel_path)` (and move `_try_write_capability_rating()` after finalization/effect verification so `capability_ratings` records the post-finalization outcome and `pr_number`).
   - If the host-side push or PR creation fails, `_enforce_job_effect_verification()` still catches `unpushed_branch` afterward.
2. **Invoke `_finalize_completed_worktree_job()` in `_reconcile_daemon_jobs_once()` (`synlynk/jobs.py:6289-6305`):**
   - When `allow_network=True`, `status == "done"`, and `_job_has_real_work_landed(git_state)` is True, construct the job dict (reading `role`, `base_branch`, `base_sha`, `task_type`, `scope_paths`, `coordination_attempt_id`, `worktree_path`, `worktree_branch`, `requires_gh_write`, `story_id`, `task` from `daemon_jobs`) and call `_finalize_completed_worktree_job(daemon_job_dict, git_state)` **before** `_guard_unpushed_branch()`.
   - Persist any updated `worktree_branch` returned by `_resolve_finalize_worktree_branch()` back to `daemon_jobs` so `_guard_unpushed_branch()` checks the branch actually pushed (fixing cases like `job-430565dd`).
3. **Authenticate host-side HTTPS pushes explicitly via `gh auth git-credential` in `_push_worktree_branch_if_needed()` (`synlynk/jobs.py:1003-1072`):**
   - Delegate to `synlynk.push_gate.push_with_role_token(...)` (or pass `-c credential.helper= -c credential.helper=!gh auth git-credential` and `GIT_TERMINAL_PROMPT=0` whenever `role_token` is present, matching `synlynk/push_gate.py:508-521`). This guarantees `git push` uses the role-scoped GitHub App `GH_TOKEN` in `_isolated_gh_config_dir()` instead of falling back to any host personal credential store.

---

### (5) Where `unpushed_branch` is counted in `capability_ratings` failure counts

1. **Write path (`_write_capability_rating`, `synlynk/jobs.py:2256-2416`):**
   - `_try_write_capability_rating()` is called in `_reconcile_jobs_unlocked()` at **`synlynk/jobs.py:3115`** and **`3366`**—**before** `_enforce_job_effect_verification()` (`3182` / `3456`) sets `exit_code = 1` and `status = "unpushed_branch"`.
   - Because `job["exit_code"]` is still `0` at that point, `_extract_auto_signals()` (`synlynk/sentinel.py:854-905`) sets `build_success = (exit_code == 0) = True`, and `synlynk/jobs.py:2380` sets `correct = 1 if signals.get("build_success") is not False else 0` (`correct = 1`, `quality_auto` ≈ `9.4–10.0`).
   - Only when `_write_capability_rating()` runs *after* `exit_code` is already non-zero (for example via `cmd_backfill_capability_ratings()` in `synlynk/story_provisioning.py:186-233` on a job already saved as `unpushed_branch` with `exit_code = 1`, or a job whose process exited non-zero) does `build_success` become `False` (`0`), writing **`correct = 0`** into `capability_ratings`.
   - Verified in local `state.db` (joining `daemon_jobs` where `agent='codex'` and `status='unpushed_branch'` to `capability_ratings` on `(story_id, agent)`):
     - `(correct=1, build_success=1)`: `5,277` rows (e.g., `job-0c3d77d1` `quality=10.0`, `job-84459288` `quality=10.0`, `job-8242d92c` `quality=9.73`, `job-f64f398b` `quality=9.88`; all with `pr_number = NULL`).
     - `(correct=1, build_success=NULL)`: `111` rows.
     - `(correct=0, build_success=0)`: `70` rows.

2. **Read / failure-count path (`LiveQueryRouter._score_components`, `synlynk/routing.py:175-282`):**
   - `capability_ratings` (`synlynk/db_schema.py:184-213`) has **no `status` / `job_status` column**.
   - `LiveQueryRouter._score_components()` queries `SELECT ..., correct FROM capability_ratings WHERE agent=? AND discipline=?` (`synlynk/routing.py:186-193`) and computes the per-harness success ratio (`synlynk/routing.py:246-256`):
     ```python
     verdicts = [row[4] for row in rows if row[4] is not None]
     if len(verdicts) >= MIN_VERDICTS_FOR_SUCCESS_RATIO:
         qualified_ratios[h] = sum(v == 1 for v in verdicts) / len(verdicts)
     ```
     and failure/deficit term (`synlynk/routing.py:268`) `success_deficit = 1.0 - success[h]` (weighted at `SCORE_WEIGHTS["success_deficit"] = 2.0`, `synlynk/routing.py:51`).
   - Consequently:
     - Any `unpushed_branch` row that gets `correct = 0` (the 70 rows above) is counted directly in `LiveQueryRouter`'s `success_deficit` failure count because `capability_ratings` has no status column to exclude `unpushed_branch`.
     - Conversely, the majority of `unpushed_branch` jobs (`5,277` joined rows) are rated *before* `_enforce_job_effect_verification()` flips `exit_code` to `1`, so they get `correct = 1` (`quality ≈ 10.0`) with `pr_number = NULL`, masking the failed delivery in `capability_ratings` while `daemon_jobs` records `unpushed_branch`. (This gap is also noted in `project-docs/decisions/2026-12-19-should-synlynk-adopt-the-dispatch-routin.md`.)
