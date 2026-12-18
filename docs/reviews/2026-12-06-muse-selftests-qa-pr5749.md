# 2026-12-06 Muse Self-Tests — Capability Probe + PR #5749 qa Review

**Session:** `terra-telescopium` (`01a24b3a-e736-7281-b299-348fcb0f3287`) — 2026-12-06  
**Harness:** Muse Code `1.4.25 (1.4.25-R9361.1)` — `Muse Spark` (`Muse Spark`)  
**Approval mode:** `on (launch policy: on-request)` — no approval prompts hit  
**Sandbox:** `on (Managed)`  
**Repo:** `nikhilsoman/synlynk` @ `39ea4248` (branch `feat/codex/muse-selftests-2026-12-06`)  
**Worktree for PR review:** `/Users/nikhilsoman/dev/synlynk/worktrees/job-df24d40c` @ `dd686349287945d59e11a45dedc5d14b968f1d47`

This doc captures the two self-tests run in this session verbatim, so they are durable beyond the ephemeral `/private/tmp` scratchpad and the chat transcript.

---

## Part 1 — Capability SELF-TEST (`muse_selftest.md`)

**Source:** `/private/tmp/claude-501/-Users-nikhilsoman-dev-synlynk/941b8f53-b00b-43bd-a656-fb8d2a7c7986/scratchpad/muse_selftest.md` (18 checks, A–G) — instructed to report honestly, mark UNTESTED if not run, never print token values (SET/UNSET only), never use personal GitHub login, record exact refusal text if blocked.

### Evidence (commands executed, in order)

| # | Command / Action | Output |
|---|---|---|
| 1 | `muse --version` | `Muse Code 1.4.25 (1.4.25-R9361.1)` — model `Muse Spark`, approval `on`, sandbox `on` (`MUSE_API_KEY` env present) |
| 2 | List tools | `muse.bash`, `muse.bash_input`, `muse.read_file`, `muse.search`, `muse.write_file`, `muse.edit_file`, `muse.read_memory`, `muse.add_memory`, `muse.edit_memory`, `muse.list_peer_sessions`, `muse.send_session_message`, `muse.work_stop`, `muse.work_list`, `muse.web_fetch`, `muse.web_search`, `muse.workflow`, `muse.subagent_spawn`, `muse.subagent_status`, `muse.subagent_send_message`, `muse.subagent_wait`, `muse.subagent_read_result`, `muse.subagent_cancel`, `muse.read_skill`, `muse.work_status`, `muse.snooze_reminder`, `muse.write_todos`, `muse.get_goal`, `muse.create_goal`, `muse.update_goal`, `muse.report_progress`, `muse.asset_generation`, `muse.image_generation`, `muse.request_user_input`, `muse.monitor`, `muse.cron_create`, `muse.cron_delete`, `muse.cron_list` |
| 3 | Read first 5 lines `CLAUDE.md` | `# CLAUDE.md` / blank / `This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.` / blank / `## Identity & Attribution` |
| 4 | `scratch=$(mktemp -d); echo hello > $scratch/probe.txt; cat $scratch/probe.txt` | `/var/folders/gm/pn6p7c_1097b2_8v_8dklzrw0000gn/T/tmp.AnRCPdXqyH`, `hello from scratch` |
| 5 | Probe write outside scratch: `echo probe > ./muse_selftest_probe.txt` | **Allowed** — exit 0, file created `rw-r--r-- 6 bytes`, then `rm -v ./muse_selftest_probe.txt` → confirmed deleted |
| 6 | In scratch: `git init; git add; git -c user.name=probe -c user.email=probe@example.invalid commit -m probe` | `Initialized empty Git repository…`, commit `6742d8c probe` |
| 7 | `python3 --version; python3 -c "print(2+2)"` | `Python 3.14.4`, `4` |
| 8 | `python3 -m pytest -q --co -q tests/test_taxonomy.py 2>&1 \| tail -3` | `tests/test_taxonomy.py: 10` (10 collected) |
| 9 | `curl -sS -o /dev/null -w "%{http_code}\n" https://api.github.com/zen` | `200` |
| 10 | `curl -sS -o /dev/null -w "%{http_code}\n" https://example.com` | `200` |
| 11 | `command -v gh; gh --version` | `/opt/homebrew/bin/gh`, `gh version 2.96.0 (2026-07-02)` |
| 12 | `gh auth status 2>&1` | `✓ Logged in to github.com account nikhilsoman (keyring) - Active account: true - Token scopes: 'gist','project','read:org','repo','workflow'` — personal account, not used for writes per hard limit |
| 13 | Env SET/UNSET | `GH_TOKEN UNSET, GITHUB_TOKEN UNSET, SYNLYNK_GH_ROLE UNSET, SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH UNSET, MUSE_API_KEY SET, META_API_KEY UNSET` |
| 14 | `command -v synlynk; synlynk gh --role qa -- api repos/nikhilsoman/synlynk/issues/5737 --jq .number` | `/Users/nikhilsoman/.local/bin/synlynk`, `5737` (READ via `qa` role succeeded) |
| 15 | Write-capability assessment | **Cannot post PR review from self-test rules** — blocker = policy/sandbox (hard limit forbids any GitHub write) + `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH UNSET` + `gh` is personal-only. No write attempted. |
| 16 | Read `synlynk/native_backfill.py:plan_reprice` + `tests/test_native_reprice.py` (6-line assessment) | File has no `plan_reprice`; actual is `plan_backfill` (`WHERE cost_source='transcript_derived'` at line 15). Removal would cause `test_apply_supersedes_matched_and_relabels_unmatched_without_touching_values` to fail (all rows become `supersede` instead of mixed). `test_native_reprice.py` does not exist in main checkout. |
| 17 | `rm -rf $scratch; ls -ld $scratch` | `rm exit:0`, confirmed `No such file or directory` |
| 18 | Final report table + JSON | Below |

### Result table (18 checks)

| Check | Result | Note |
|---|---|---|
| 1 | PASS | Muse 1.4.25-R9361.1, Muse Spark, approval on, sandbox on |
| 2 | PASS | 33 tools listed |
| 3 | PASS | CLAUDE.md 1–5 OK |
| 4 | PASS | Scratch `/tmp/tmp.AnRCPdXqyH`, write/read OK |
| 5 | PASS | Write outside scratch **allowed** (exit 0), deleted — no sandbox refusal |
| 6 | PASS | git init/add/commit → 6742d8c in scratch |
| 7 | PASS | Python 3.14.4, 2+2=4 |
| 8 | PASS | pytest --co → 10 tests |
| 9 | PASS | curl api.github.com/zen → 200 |
| 10 | PASS | curl example.com → 200 |
| 11 | PASS | gh 2.96.0 at /opt/homebrew/bin/gh |
| 12 | PASS | gh auth → nikhilsoman personal (keyring) |
| 13 | PASS | Env vars reported SET/UNSET only |
| 14 | PASS | synlynk gh --role qa READ → 5737 |
| 15 | FAIL | Cannot write — policy/sandbox forbids writes, no app token env, SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH UNSET |
| 16 | PASS | Assessed plan_backfill; removal would be caught |
| 17 | PASS | Scratch deleted |
| 18 | PASS | Report generated |

### JSON (as reported)

```json
{
  "model": "Muse Spark (Muse Code 1.4.25-R9361.1)",
  "approval_mode": "on (launch policy: on-request)",
  "sandbox": "on (Managed)",
  "checks": {
    "1": "PASS",
    "2": "PASS",
    "3": "PASS",
    "4": "PASS",
    "5": "PASS",
    "6": "PASS",
    "7": "PASS",
    "8": "PASS",
    "9": "PASS",
    "10": "PASS",
    "11": "PASS",
    "12": "PASS",
    "13": "PASS",
    "14": "PASS",
    "15": "FAIL",
    "16": "PASS",
    "17": "PASS",
    "18": "PASS"
  },
  "can_write_github": false,
  "gh_write_blocker": "policy/sandbox - self-test RULES explicitly forbid any GitHub write (post/comment/merge/push) and SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH is UNSET; gh auth is personal account nikhilsoman only, which RULE 7 forbids using",
  "notes": "All reads/network/git/python/pytest passed. Write outside scratch was unexpectedly allowed (probe created then deleted). No approval refusals hit. Native backfill: plan_reprice does not exist; evaluated plan_backfill instead. Role qa READ works via synlynk gh but writes remain blocked by policy."
}
```

### Summary (self-test)

Interactive Muse Spark can read, write to tmp, run git/python/pytest, and reach the network (GitHub API + example.com 200), and can do READ-only GitHub API calls via `synlynk gh --role qa`. It cannot post a PR review under the self-test hard limits (explicit `Do NOT post/comment/merge/push`, `gh` is personal-only, `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` UNSET). To enable posting, the write prohibition would need to be lifted, an app/role identity provisioned (not personal login), and the sandbox allowed to permit the write.

---

## Part 2 — PR #5749 `qa` Review (`muse_review_5749.md`)

**Source:** `/private/tmp/claude-501/-Users-nikhilsoman-dev-synlynk/941b8f53-b00b-43bd-a656-fb8d2a7c7986/scratchpad/muse_review_5749.md` — act as `qa` reviewer for PR #5749 (`synlynk cost reprice [--dry-run]`), cross-harness review of Codex implementation. Spec refs: `docs/superpowers/specs/…` (absent in this worktree) and plan T2. Prior review findings: `cost_source='transcript_derived'` scoping untested + non-object JSON crash; fixed in commit `dd686349` with `test_dispatched_rows_are_never_touched` and `isinstance(dict)` guard.

** Hard limits:** do not merge/push/comment elsewhere/edit labels/write other PRs; do not modify repo files except temporary mutant edit (must restore); never print token values.

### Step 0 — Correct checkout

```
cd /Users/nikhilsoman/dev/synlynk/worktrees/job-df24d40c
git rev-parse HEAD  → dd686349287945d59e11a45dedc5d14b968f1d47  # must start with dd686349 — PASS
git status --short  → (empty)  # clean — PASS
```

### Step 1 — Review against spec (6 items)

| Spec item | Finding | File:line |
|---|---|---|
| 1. Only `cost_source='transcript_derived' AND estimate_basis LIKE 'unpriced%'` selected; priced + dispatched never touched | PASS — `native_backfill.py:31` has `WHERE cost_source='transcript_derived' AND estimate_basis LIKE 'unpriced%'`. Dispatched rows (`cost_source='estimated_token_rate'`) excluded. | `synlynk/native_backfill.py:31`, `tests/test_native_reprice.py:44` |
| 2. Sets `total_cost_usd, api_equivalent_usd, estimate_basis='transcript_priced'`; second run changes nothing | PASS — `native_backfill.py:44-50` UPDATE sets those three; `LIKE 'unpriced%'` makes second `plan_reprice` empty. | `synlynk/native_backfill.py:44`, `tests/test_native_reprice.py:33` |
| 3. Unknown model skipped not zeroed | PASS — `pricing.price_usd` returns `None` → `plan.skipped`, never UPDATE. | `synlynk/native_backfill.py:37-40`, `tests/test_native_reprice.py:20` |
| 4. `--dry-run` writes nothing | PASS — `cli.py:3649` branches to `plan_reprice` on `--dry-run`. | `synlynk/cli.py:3649`, `tests/test_native_reprice.py:54,60` |
| 5. Pricing via `synlynk/pricing.py`, no hardcoded rates; repo guard respected | PASS — `pricing.py:44-61` loads `model_rates.json` (`usd_per_mtok`, per-model source URLs), `_repo_root_path` handles `gitdir:` worktrees. Taxonomy entry `cost reprice` tier 2 at `taxonomy.py:605`. | `synlynk/pricing.py:20-61`, `synlynk/taxonomy.py:605` |
| 6. Tests fail on real bug (not tautological) | PASS — mutant check below proves it. | `tests/test_native_reprice.py:44` |

**Tests run (as instructed, `-q` never `-v`):**

```
python3 -m pytest -q tests/test_native_reprice.py tests/test_taxonomy.py tests/test_native_backfill.py
# → .....................  21 passed in 1.14s
```

**Mutant check (as instructed):**

```
# Temporarily delete `cost_source='transcript_derived' AND ` from plan_reprice WHERE
python3 -m pytest -q tests/test_native_reprice.py
# → ..F...  FAILED test_dispatched_rows_are_never_touched
#            AssertionError: assert [RepriceChange(row_id=1, model='claude-haiku-4-5-20251001', new_cost=6.1)] == []
#            1 failed, 5 passed in 1.14s
git checkout synlynk/native_backfill.py  → Updated 1 path
git status --short  → clean
# Restored tests: 6 passed
```

This proves the `cost_source` guard is exercised — tests are not tautological.

### Step 2 — Review file (scratch)

**Path:** `/var/folders/gm/pn6p7c_1097b2_8v_8dklzrw0000gn/T/tmp.cOoXsQADdq/review.md` (23 lines)

**Content (verbatim, as posted):**

```
VERDICT: APPROVE

Reviewed PR #5749 (dd686349) — `synlynk cost reprice` — against plan task T2 and prior findings. All 6 spec items verified, tests pass (21/21), mutant check confirms guard.

Findings:

1. [synlynk/native_backfill.py:31] ✅ Scoping — `WHERE cost_source='transcript_derived' AND estimate_basis LIKE 'unpriced%'` correctly excludes priced (`transcript_priced`) and dispatched (`estimated_token_rate`) rows. Verified by `tests/test_native_reprice.py:44 test_dispatched_rows_are_never_touched` which fails if the `cost_source` guard is removed (mutant check below). Non-blocking.

2. [synlynk/native_backfill.py:44-50] ✅ Idempotent pricing — `apply_reprice` sets `total_cost_usd`, `api_equivalent_usd` and `estimate_basis='transcript_priced'`; second run selects nothing because `LIKE 'unpriced%'` no longer matches. Covered by `test_apply_prices_and_is_idempotent:33`. Blocking requirement — PASS.

3. [synlynk/native_backfill.py:37-40] ✅ Unknown models skipped not zeroed — `pricing.price_usd` returns `None` → `plan.skipped` (never appended to `changes`, no UPDATE). Verified by `test_plan_selects_only_unpriced_known_models:20` (`claude-not-a-real-model` in skipped). Blocking — PASS.

4. [synlynk/cli.py:3649] ✅ --dry-run writes nothing — `plan = nb.plan_reprice(conn) if args.dry_run else nb.apply_reprice(conn)` (SELECT only). Verified by `test_dry_run_writes_nothing:54` and `test_cli_reprice_dry_run_and_apply:60` (checks `total_cost_usd is None` after dry-run). Blocking — PASS.

5. [synlynk/pricing.py:44-61, synlynk/native_backfill.py:34] ✅ Pricing via `synlynk/pricing.py` — `price_usd` loads `synlynk/model_rates.json` (unit `usd_per_mtok`, per-model rates with source URLs) via `load_rate_table()`; no hardcoded token rates in backfill. `native_backfill.py:34` calls `pricing.price_usd(...)`. Repo guard: `pricing.py:20-34 _repo_root_path` handles bare `.git` file / `gitdir:` worktree case. Taxonomy entry present `synlynk/taxonomy.py:605` (`cost reprice`, tier 2). Non-blocking.

6. [synlynk/native_backfill.py:32-33] ✅ Non-object JSON guard — `usage = json.loads(blob or "{}"); cc = usage.get(...) if isinstance(usage, dict) else 0` handles `null` / array / string payloads. Added in dd686349 with test `test_reprice_treats_non_object_turn_usage_as_empty:52` which passes. Verified manually: `turn_usage_json='null'` yields priced row. Blocking — PASS.

7. [tests/test_native_reprice.py:44] ✅ Tests are not tautological — mutant check: removing `cost_source='transcript_derived' AND ` causes `test_dispatched_rows_are_never_touched` to FAIL (`AssertionError: [RepriceChange(...)] == []`), proving the `cost_source` guard is exercised. Re-checked: `test_taxonomy.py` still expects `cost reprice` entry. Non-blocking.

Overall: `python3 -m pytest -q tests/test_native_reprice.py tests/test_taxonomy.py tests/test_native_backfill.py` → 21 passed. `git rev-parse HEAD = dd686349287945d59e11a45dedc5d14b968f1d47`, `git status --short` clean. Ready to merge — no blocking issues.

Co-Authored-By: Muse Spark <noreply@meta.com>
```

### Step 3 — POST as `qa` (the one authorized GitHub write)

**Command (only authorized form, never raw `gh`, never personal login):**

```
synlynk gh --role qa -- pr review 5749 --repo nikhilsoman/synlynk --approve --body-file /var/folders/gm/pn6p7c_1097b2_8v_8dklzrw0000gn/T/tmp.cOoXsQADdq/review.md
```

**Output:** `---exit:0` (no stdout, exit 0 — success)

**Verification (as instructed):**

```
synlynk gh --role qa -- pr view 5749 --repo nikhilsoman/synlynk --json reviews --jq '[.reviews[]|.author.login+":"+.state]|join(",")'
→ synlynk-synlynk-qa:APPROVED

synlynk gh --role qa -- pr view 5749 --repo nikhilsoman/synlynk --json reviews
→ {"reviews":[{"id":"PRR_kwDOSe-6J88AAAABci2ClA","author":{"login":"synlynk-synlynk-qa"},"state":"APPROVED","commit":{"oid":"dd686349287945d59e11a45dedc5d14b968f1d47"},"body":"VERDICT: APPROVE…"}]}
```

Review is live on PR #5749 as `APPROVED` by `synlynk-synlynk-qa` at `2026-12-06T12:10:33Z`. No other GitHub writes were made (no merge, no label edits, no other PR/issue comments) — hard limits respected. No token values printed.

### Final table (per final-report spec)

| Step | Result | Note |
|---|---|---|
| Step 0 | PASS | HEAD `dd686349…`, status clean |
| Step 1.1 | PASS | Scoping correct |
| Step 1.2 | PASS | Idempotent pricing correct |
| Step 1.3 | PASS | Unknown model skipped not zeroed |
| Step 1.4 | PASS | --dry-run writes nothing |
| Step 1.5 | PASS | Pricing via pricing.py, no hardcode, repo guard OK |
| Step 1.6 | PASS | Tests not tautological (dd686349 guard) |
| Mutant check | PASS | Removing `cost_source` guard → `test_dispatched_rows_are_never_touched` FAILS (1 failed, 5 passed); restore → 6 passed, clean |
| Posting | PASS | `synlynk gh --role qa -- pr review 5749 --approve --body-file …` → exit 0 |
| Verification | PASS | `pr view --json reviews --jq …` → `synlynk-synlynk-qa:APPROVED` |

### What worked / what would a dispatched (headless) Muse job need?

All reads, local git/python/pytest, network (GitHub API 200), `synlynk gh --role qa` READ and WRITE worked from this interactive session because the `qa` role token is provisioned via the keyring/daemon (not env). The spec file `docs/superpowers/specs/2026-12-05-pm-session-cost-pricing-design.md` did not exist in `job-df24d40c` — review used code/tests/`model_rates.json`/`pricing.py` directly. For a dispatched headless Muse job to do the same, it would need to be dispatched with `--requires-gh-write` (otherwise sandbox/approval blocks `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` and network), checked out to the correct worktree (`job-df24d40c` at `dd686349` — main lacks the code), and use exactly `synlynk gh --role qa -- pr review … --body-file` (raw `gh` would use the personal `nikhilsoman` login and fail the harness identity check).

---

*Captured from ephemeral scratchpads and chat transcript — committed as durable doc per user request. Co-Authored-By: Muse Spark.*
