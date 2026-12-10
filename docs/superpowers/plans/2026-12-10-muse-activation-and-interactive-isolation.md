# Muse Activation & Interactive-Harness Isolation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repo the implementer stage is dispatched with `synlynk dispatch` to Codex (see "Dispatch rules" below), not run by a generic subagent.

**Goal:** Make Muse an eligible, correctly-identified, safely-isolated, measurable harness for implement/test/gh_write, with review and merge in shadow mode, and close the interactive personal-GitHub-login exposure for every harness.

**Architecture:** Six independent PRs (P0, P1, P3, P5, P2, P4) taken from the approved spec. P1 hardens the `synlynk exec` child environment. P3 is config plus model-catalog discovery, and is what onboards Muse. P5 makes Muse structurally unable to satisfy the non-authoring review gate, and records shadow reviews. P2 fixes interactive identity and is gated on P0's read-only probe. P4 operates the calibration under spend caps.

**Tech Stack:** Python 3 stdlib only, `pytest`, SQLite (`state.db`, migrations in `synlynk/migrations/`), `synlynk` CLI (`bin/synlynk.py` and `synlynk/` package).

**Spec:** `docs/superpowers/specs/2026-12-10-muse-activation-and-interactive-isolation-design.md` (approved 2026-12-10). **Parent issue:** gh:#5821. **Spec PR:** #5823.

---

## Dispatch rules (apply to every task below)

- **Do not dispatch before stories exist.** After this plan is committed, the PM creates one GOVERNS-linked story per task (Section "Story map"). Approval gates dispatch of a story, not its creation.
- **Implementer is Codex** for P1, P2, P3, P5. **P0 is a read-only probe run by Claude.** **Reviewer is Claude** (different harness and model from Codex), except that any Claude-authored change gets a non-Claude reviewer. Grok and Agy were out of quota on 2026-12-10, so Codex is the only implementer until that changes.
- **Verification commands in dispatch text must say `pytest -q`**, never `-v` (gh:#2240).
- One branch and worktree per PR, named `feat/codex/<slug>` for Codex work. Docs-only changes (results, plans) go in their own PRs. No per-PR blog posts (retired); a milestone retrospective is written once P4 completes.
- Never commit to `main`. Never use the personal GitHub token. All GitHub writes go through `synlynk gh --role <role> -- ...`. `synlynk pr check` before any merge. **Nobody merges without the user's explicit instruction.**
- Commit trailer: `Co-Authored-By: Codex <noreply@openai.com>` for Codex, `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` for Claude.
- **Test fixtures:** the tests below show intent and key assertions. Before using a helper or fixture name, `grep` it in `tests/` (for example `tests/conftest.py`, `tests/test_gh_shim.py`) and match the repo's existing style. A shared `conftest.py` autouse fixture already sets `SYNLYNK_ALLOW_CWD_FALLBACK`.
- **Cost:** per-job cap $3 (API-equivalent), log `estimated_cost` before each dispatch, and record native PM work with `synlynk cost log --pr <n> --harness claude`.

## Verified anchors (read on 2026-12-10, `origin/main` = 1e3301fb)

| Anchor | Where |
|---|---|
| `_exec_child_env()` builds the `synlynk exec` child env (PATH shim, `SYNLYNK_HARNESS=1`, ZDOTDIR); does **not** set `GH_CONFIG_DIR` | `synlynk/dispatch.py:1723`; called from `exec_command` at `:6831` |
| `_isolated_gh_config_dir()` returns `~/.synlynk/gh-config/dispatch` (mode 0700) | `synlynk/dispatch.py:1737` |
| Dispatch env sets `GH_CONFIG_DIR` when a role token is injected | `synlynk/dispatch.py:1803` |
| `_gh_write_allow_host_auth()` reads `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH` | `synlynk/dispatch.py:1640` |
| **A host-auth audit event already exists**: shim writes `type: "gh_host_auth"` to `.synlynk/telemetry.json` (test `test_shim_host_auth_records_structured_audit_event`). The spec said gh:#1992 was unbuilt; **verify, and if it is built, cite it instead of adding a hook** | `synlynk/gh_shim.py`, `tests/test_gh_shim.py:64` |
| Merge/approve refusal pattern to copy: `_gh_action_requires_trusted_receipt`, `instruction_receipt_merge_refusal`, called from `run_shim` and the Python entry | `synlynk/gh_shim.py:147-230`, `:281` |
| Muse baseline: `can_gh_write: False`, `roles: ["builder"]`, flags `--json --approval-mode` required | `synlynk/_constants.py:311` |
| Capability table: muse `CAP_GH_WRITE False`, `CAP_REVIEW False` | `synlynk/capability_probe.py:66` |
| `GH_WRITE_HARNESS_PRIORITY = ("codex","grok","claude","agy")` | `synlynk/_constants.py:66` |
| `task_allocation`: Muse is **already** in the `implement`, `test` and `calibration` fallback lists | `.synlynk/policy.json` `overrides.dev_authority.task_allocation` |
| `policy.json` `capability_policy.eligibility.muse.can_gh_write: false`; `not_yet_calibrated: ["grok","muse"]` | `.synlynk/policy.json` |
| Permission profiles are defined in code defaults (`dev`, `qa`, ...), not in `policy.json` | `synlynk/policy.py:87`, getter `get_role_permission_profile` at `:372` |
| `LiveQueryRouter.select` round-robins below the 5-sample floor | `synlynk/routing.py:74` |
| Cross-harness gate: `_cross_harness_review_verdict`, `_review_job_for_pr` (purpose `review`), `_job_execution_identity` | `synlynk/db.py:263`, `:394`, `:104` |
| Muse dispatch branches (job header at `:3445`, flags at `:5798`, workspace at `:5852`) | `synlynk/dispatch.py` |
| Models: `BUILTIN_MODEL_CATALOG` `:100`, `CLI_MODEL_LIST_COMMANDS` `:645`, `probe_cli_harness` `:765`, `_CONFIG_MODEL_READERS` `:971`, `_curated_rows` `:1105`, `_discover_native_harness` `:1113`, `run_model_catalog_discovery` `:1169`; tier map names `muse-spark-1.3` at `:163`, `:171` | `synlynk/models.py` |
| `ModelSpec` fields: `model_id, family_id, harness_binding, entitlement_tier, discovered, discovery_source, probe_rates` | `synlynk/models.py:57` |
| Rates file shape `{"schema","unit","models":{id:{input,output,cache_read,cache_write,source,effective_date}}}`; only `muse-spark-1.3` today | `synlynk/model_rates.json` |
| Billing validation raises `HARNESS_BILLING_CONFIG_INVALID` | `synlynk/harness_manifest.py:16,56` |
| Grok billing shape to copy | `.synlynk/billing.json` `harness_billing.grok` |
| `SYNLYNK_HARNESS_NAME` does not exist yet (zero references) | n/a |
| No tests currently cover `_exec_child_env` | `tests/` |
| Migrations dir, latest `m0043_roadmap_arc_relabel.py`; migration tests are `tests/migrations/test_mNNNN_*.py` | `synlynk/migrations/` |
| Pre-commit hook lives in `githooks/pre-commit`; no `commit-msg` hook yet | `githooks/` |

## File structure

**P1 (isolation)**
- Modify `synlynk/dispatch.py` (`_exec_child_env`, `_isolated_gh_config_dir`)
- Create `tests/test_exec_child_env_isolation.py`
- Modify `synlynk/doctor.py` (read-only exposure check)
- Modify the launch-rule text in the instruction generators and `synlynk/probe.py` Herdr protocol (grep `Herdr Workspace Protocol`)

**P3 (activation + catalog)**
- Modify `.synlynk/billing.json`, `.agents/muse.json`, `.synlynk/policy.json`
- Modify `synlynk/_constants.py` (Muse baseline, `GH_WRITE_HARNESS_PRIORITY`), `synlynk/capability_probe.py`, `synlynk/policy.py` (permission profile), `synlynk/dispatch.py` (identity header, explicit model, `SYNLYNK_HARNESS_NAME`)
- Modify `synlynk/models.py` (catalog entries, `probe_muse_catalog`, Muse settings reader), `synlynk/model_rates.json`
- Modify `synlynk/doctor.py` (catalogue-consistency check)
- Create `tests/test_muse_model_catalog.py`, `tests/test_muse_activation_config.py`

**P5 (shadow review)**
- Create `synlynk/migrations/m0044_shadow_reviews.py`, `tests/migrations/test_m0044_shadow_reviews.py`
- Create `synlynk/shadow_review.py`, `tests/test_shadow_review.py`
- Modify `synlynk/gh_shim.py` (Muse comment-only refusal), `tests/test_gh_shim.py`
- Modify `synlynk/db.py` (gate exclusion), create `tests/test_muse_gate_exclusion.py`
- Modify `synlynk/cli.py` (register `shadow-review`)

**P2 (identity)**
- Modify the AGENTS.md generator and doctor/constitution drift checks; `synlynk/_constants.py` (`instruction_file`); create `githooks/commit-msg`; create `tests/test_harness_identity.py`

**P0, P4:** docs only (results files under `docs/superpowers/results/`).

---

## P0: Rules-file override probe (Claude, read-only)

**Purpose:** decide P2's approach (C: Muse config override, else B: prompt overlay, else A: shared `AGENTS.md`). No code changes.

### Task P0.1: Probe Muse for a rules-file override

**Files:**
- Create: `docs/superpowers/results/2026-12-10-muse-rules-file-override-probe.md`

- [ ] **Step 1: Capture the CLI surface**

Run (read-only, in the scratchpad dir, not in the repo):
```bash
muse --version
muse exec --help 2>&1 | head -80
muse --help 2>&1 | head -80
```
Record every flag or `-c KEY=VALUE` key whose name mentions rules, instructions, agents, context, system or prompt.

- [ ] **Step 2: Look for documented config keys**

```bash
python3 -c "import json,os;print(sorted(json.load(open(os.path.expanduser('~/.config/muse/settings.json')))))"
strings -a "$(readlink -f "$(command -v muse)")" | grep -iE "AGENTS\.md|MUSE\.md|rules_file|rules-file|instructions_file|project_rules|CLAUDE\.md" | sort -u | head -40
```
(The binary-strings grep found nothing for model ids earlier, so treat an empty result as "the binary is not greppable", not as proof.)

- [ ] **Step 3: Test a candidate override empirically, in a scratch repo only**

For each candidate key found, in a scratch git repo containing an `AGENTS.md` with identity "Codex" and a `MUSE.md` with identity "Muse Spark":
```bash
muse exec --approval-mode never --json -c <KEY>=MUSE.md "Which rules files did you load, and what identity do they give you? Answer in two lines. Do not run any tools."
```
Success means the answer names `MUSE.md` and the Muse identity. Record the exact command and the answer. Each probe spends a small amount of the Muse subscription; stop after 4 probes.

- [ ] **Step 4: Write the result**

The results file states, with evidence: (a) whether approach C exists and the exact key; (b) if not, whether a launch-time prompt overlay is possible (for example a `--system-prompt`-style flag or an env var), which is approach B; (c) a one-line recommendation: **C**, **B**, or **A**. Then post a comment on gh:#5821 with the recommendation.

- [ ] **Step 5: Commit (docs PR, own branch)**

```bash
git add docs/superpowers/results/2026-12-10-muse-rules-file-override-probe.md
git commit -m "docs(results): Muse rules-file override probe (P0)

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

## P1: Interactive GitHub identity isolation (Codex; security item, start first)

**Branch:** `feat/codex/exec-gh-isolation`. **Reviewer:** Claude.

### Task P1.1: Write the failing isolation tests

**Files:**
- Create: `tests/test_exec_child_env_isolation.py`

- [ ] **Step 1: Write the tests**

```python
"""synlynk exec must not let a harness shell reach the personal GitHub login (gh:#5764 item 1, F2)."""
import os

import pytest

from synlynk import dispatch


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                "GITHUB_ENTERPRISE_TOKEN", "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH",
                "GH_CONFIG_DIR"):
        monkeypatch.delenv(key, raising=False)
    return tmp_path


def _env():
    env, shim_dir = dispatch._exec_child_env()
    try:
        return env
    finally:
        shim_dir.cleanup()


def test_exec_env_isolates_gh_config_dir(clean_env):
    env = _env()
    assert env["GH_CONFIG_DIR"].startswith(str(clean_env))
    assert env["GH_CONFIG_DIR"].endswith(os.path.join("gh-config", "exec"))
    assert oct(os.stat(env["GH_CONFIG_DIR"]).st_mode & 0o777) == "0o700"


def test_exec_env_keeps_shim_on_path_and_sets_no_token(clean_env):
    env = _env()
    assert env["SYNLYNK_HARNESS"] == "1"
    assert env["PATH"].split(os.pathsep)[0] == env["SYNLYNK_SHIM_DIR"]
    assert "GH_TOKEN" not in env and "GITHUB_TOKEN" not in env


@pytest.mark.parametrize("key", ["GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                                 "GITHUB_ENTERPRISE_TOKEN"])
def test_exec_env_strips_inherited_tokens(clean_env, monkeypatch, key):
    monkeypatch.setenv(key, "gho_personal_token_value")
    assert key not in _env()


def test_exec_env_disables_git_credential_helpers(clean_env):
    env = _env()
    assert env["GIT_CONFIG_COUNT"] == "1"
    assert env["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert env["GIT_CONFIG_VALUE_0"] == ""
    assert env["GIT_TERMINAL_PROMPT"] == "0"


def test_exec_env_does_not_inherit_host_auth_opt_in(clean_env, monkeypatch):
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    env = _env()
    # The child must not be able to re-grant itself, whatever the parent set.
    assert "SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH" not in env


def test_exec_env_host_auth_opt_in_is_the_only_way_to_unisolate(clean_env, monkeypatch):
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    env = _env()
    # Operator explicitly opted in for this invocation: gh sees its normal config,
    # so GH_CONFIG_DIR is NOT forced to the isolated dir.
    assert "GH_CONFIG_DIR" not in env or not env["GH_CONFIG_DIR"].endswith(
        os.path.join("gh-config", "exec"))
```

- [ ] **Step 2: Run to verify they fail**

Run: `pytest -q tests/test_exec_child_env_isolation.py`
Expected: FAIL (`KeyError: 'GH_CONFIG_DIR'` and the token and credential assertions).

- [ ] **Step 3: Commit the failing tests**

```bash
git add tests/test_exec_child_env_isolation.py
git commit -m "test: exec child env must isolate gh identity (red)

Co-Authored-By: Codex <noreply@openai.com>"
```

### Task P1.2: Implement the isolation in `_exec_child_env`

**Files:**
- Modify: `synlynk/dispatch.py:1723-1746`

- [ ] **Step 1: Parameterise the isolated dir**

Change `_isolated_gh_config_dir()` to take a `kind` and keep the dispatch default:
```python
def _isolated_gh_config_dir(kind: str = "dispatch") -> str:
    """Return a directory for GH_CONFIG_DIR so `gh` cannot use the host keyring session.

    kind is "dispatch" (headless jobs) or "exec" (interactive `synlynk exec`).
    """
    path = os.path.join(os.path.expanduser("~/.synlynk"), "gh-config", kind)
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path
```

- [ ] **Step 2: Isolate the exec env**

In `_exec_child_env()`, after `env = os.environ.copy()`, add:
```python
    # F2 / gh:#5764: a harness started through `synlynk exec` must not reach the
    # personal GitHub login. Strip inherited tokens, isolate gh's config dir
    # (so the real gh cannot read the keyring even by absolute path), and
    # disable git credential helpers. The host-auth opt-in is an operator
    # decision per invocation: the child never inherits the variable.
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                "GITHUB_ENTERPRISE_TOKEN"):
        env.pop(key, None)
    operator_opt_in = _gh_write_allow_host_auth()
    env.pop("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", None)
    if operator_opt_in:
        env.pop("GH_CONFIG_DIR", None)
    else:
        env["GH_CONFIG_DIR"] = _isolated_gh_config_dir("exec")
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "credential.helper"
    env["GIT_CONFIG_VALUE_0"] = ""
    env["GIT_TERMINAL_PROMPT"] = "0"
```
`_gh_write_allow_host_auth()` must be read **before** the variable is removed (as above).

- [ ] **Step 3: Run the tests**

Run: `pytest -q tests/test_exec_child_env_isolation.py`
Expected: PASS.

- [ ] **Step 4: Prove the three real-world cases with a script, not only unit tests**

Create `tests/test_exec_child_env_isolation.py::test_real_gh_by_absolute_path_is_unauthenticated`, skipped when `gh` is not installed:
```python
import shutil, subprocess

@pytest.mark.skipif(shutil.which("gh") is None, reason="gh not installed")
def test_real_gh_by_absolute_path_is_unauthenticated(clean_env):
    env = _env()
    real_gh = shutil.which("gh", path=os.environ.get("PATH", ""))
    result = subprocess.run([real_gh, "auth", "status"], env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert "not logged in" in (result.stdout + result.stderr).lower()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_git_credential_fill_returns_no_password(clean_env):
    env = _env()
    result = subprocess.run(
        ["git", "credential", "fill"], env=env, input="protocol=https\nhost=github.com\n\n",
        capture_output=True, text=True, timeout=30)
    assert "password=" not in result.stdout
```
Run: `pytest -q tests/test_exec_child_env_isolation.py`
Expected: PASS. If `git credential fill` still returns a password via the macOS keychain helper configured in `/etc/gitconfig`, record the helper in the PR and extend the isolation (for example `GIT_CONFIG_NOSYSTEM=1` and `GIT_CONFIG_GLOBAL=/dev/null`) until it passes. Do not weaken the assertion.

- [ ] **Step 5: Confirm the role path is unaffected**

Add a test that, with the exec env, `gh_shim` still resolves a role token for `synlynk gh --role pm -- --version` (follow `tests/test_gh_shim.py::test_shim_harness_with_token_execs_real_gh`: a fake `gh` that prints `$GH_TOKEN`, with `SYNLYNK_GH_ROLE` set). Expected: PASS.

- [ ] **Step 6: Confirm the host-auth audit event**

Add a test that when `SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH=1` is set by the operator and the shim runs real `gh`, a `gh_host_auth` event is written (the existing `test_shim_host_auth_records_structured_audit_event` is the model). If it already passes unchanged, cite that test in the PR and add no new hook. Update the spec's "gh:#1992 not yet built" wording in the P1 PR description only.

- [ ] **Step 7: Run the broader suite for regressions**

Run: `pytest -q tests/test_gh_shim.py tests/test_exec_child_env_isolation.py tests/test_container_exec.py`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add synlynk/dispatch.py tests/test_exec_child_env_isolation.py
git commit -m "fix(exec): isolate gh identity in synlynk exec child env (F2, #5764)

Co-Authored-By: Codex <noreply@openai.com>"
```

### Task P1.3: Doctor exposure check and launch rule

**Files:**
- Modify: `synlynk/doctor.py`
- Modify: the instruction-file generator text and `synlynk/probe.py` Herdr protocol (`grep -rn "Herdr Workspace Protocol" synlynk`)
- Test: `tests/test_doctor_gh_exposure.py`

- [ ] **Step 1: Write the failing test**

```python
from unittest import mock

from synlynk import doctor


def test_gh_exposure_check_reports_personal_login_without_failing(monkeypatch):
    monkeypatch.delenv("GH_CONFIG_DIR", raising=False)
    with mock.patch.object(doctor, "_gh_auth_status_text",
                           return_value="Logged in to github.com account someone (keyring)"):
        result = doctor._check_gh_exposure()
    assert result["status"] == "warn"          # informational, never a blocker
    assert "personal" in result["detail"].lower()
    assert "synlynk exec" in result["detail"]


def test_gh_exposure_check_ok_when_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path))
    with mock.patch.object(doctor, "_gh_auth_status_text", return_value="You are not logged in"):
        assert doctor._check_gh_exposure()["status"] == "ok"
```
Match the dict shape used by the neighbouring `_check_dual_ledger_sync()` in `synlynk/doctor.py:1527`; adapt keys if they differ.

- [ ] **Step 2: Run to verify failure**

Run: `pytest -q tests/test_doctor_gh_exposure.py`
Expected: FAIL (`AttributeError`).

- [ ] **Step 3: Implement `_gh_auth_status_text()` and `_check_gh_exposure()`**

`_gh_auth_status_text()` runs `gh auth status` with a 10-second timeout and returns stdout+stderr (empty string if `gh` is absent). `_check_gh_exposure()` returns `ok` when the text says not logged in or `GH_CONFIG_DIR` points at a synlynk-managed dir, otherwise `warn` with the text "personal gh login reachable from this shell; start harness sessions with `synlynk exec <harness>`". Register it in the doctor run list beside the other checks. It never fails the run.

- [ ] **Step 4: Add the launch rule text**

In the generated instruction files and the Herdr Workspace Protocol, add: "Interactive harness sessions start through `synlynk exec <harness>`, never as a bare binary. A bare binary can reach the personal GitHub login." Update the generator, not generated files by hand, then regenerate with the repo's own command (`synlynk roles --fix` / `synlynk init` equivalent; grep the generator for the exact entry point) and confirm `synlynk doctor` reports no instruction drift.

- [ ] **Step 5: Run and commit**

Run: `pytest -q tests/test_doctor_gh_exposure.py tests/test_doctor.py`
Expected: PASS.
```bash
git add -A
git commit -m "feat(doctor): report personal gh exposure; document synlynk exec launch rule

Co-Authored-By: Codex <noreply@openai.com>"
```

### Task P1.4: Open the PR

- [ ] **Step 1:** Push the branch and open the PR as `dev` role (`synlynk gh --role dev -- pr create ...`). Body: Summary, Test plan (the commands above with `pytest -q`), and a note on whether `gh_host_auth` auditing was already present. Link gh:#5764 and #5821.

---

## P3: Muse activation config and model-catalog fix (Codex; this onboards Muse)

**Branch:** `feat/codex/muse-activation`. **Reviewer:** Claude. Start in parallel with P1; P3 does not depend on it.

### Task P3.1: Billing entry

**Files:**
- Modify: `.synlynk/billing.json`
- Test: `tests/test_muse_activation_config.py`

- [ ] **Step 1: Write the failing test**

```python
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_muse_billing_entry_is_subscription_8_dollars():
    billing = json.loads((ROOT / ".synlynk" / "billing.json").read_text())
    muse = billing["harness_billing"]["muse"]
    assert muse["payment_mode"] == "subscription"
    assert muse["monthly_base_fee_usd"] == 8.0
    assert muse["projected_monthly_tokens"] == 10_000_000   # provisional, re-derive after two weeks
    assert muse["allow_extra_usage"] is False
```

- [ ] **Step 2:** Run `pytest -q tests/test_muse_activation_config.py` → FAIL (`KeyError: 'muse'`).

- [ ] **Step 3: Add the entry** beside `grok`:
```json
"muse": {
  "payment_mode": "subscription",
  "monthly_base_fee_usd": 8.0,
  "projected_monthly_tokens": 10000000,
  "allow_extra_usage": false
}
```

- [ ] **Step 4:** Run the test → PASS. Then run the billing preflight for a Muse dispatch dry-run (`grep -n "def .*billing" synlynk/harness_manifest.py` for the validator) and confirm it no longer raises `HARNESS_BILLING_CONFIG_INVALID` for `muse`; add that as a second assertion in the same test file.

- [ ] **Step 5: Commit** `feat(muse): billing entry (subscription, $8/month)`.

### Task P3.2: Capability flags, roles, GH-write priority, eligibility

**Files:**
- Modify: `synlynk/_constants.py:311` (Muse baseline: `can_gh_write: True`, roles `["builder", "verifier"]`) and `:66` (`GH_WRITE_HARNESS_PRIORITY = ("codex", "grok", "claude", "agy", "muse")`)
- Modify: `synlynk/capability_probe.py:66` (`CAP_GH_WRITE: True`; leave `CAP_REVIEW: False`, shadow handling is P5)
- Modify: `.synlynk/policy.json` (`capability_policy.eligibility.muse.can_gh_write: true`; keep `muse` in `not_yet_calibrated`; add `muse` to the `gh_write` fallback list in `task_allocation`; leave `review` untouched)
- Test: `tests/test_muse_activation_config.py`

- [ ] **Step 1: Add failing tests**

```python
from synlynk import _constants, capability_probe


def test_muse_baseline_allows_gh_write_and_verifier_role():
    base = _constants.HARNESS_CAPABILITY_BASELINES["muse"]
    assert base["can_gh_write"] is True
    assert base["roles"] == ["builder", "verifier"]


def test_muse_is_last_in_gh_write_priority():
    assert _constants.GH_WRITE_HARNESS_PRIORITY[-1] == "muse"
    assert _constants.GH_WRITE_HARNESS_PRIORITY[:4] == ("codex", "grok", "claude", "agy")


def test_muse_gh_write_capability_true_but_review_not_binding():
    caps = capability_probe._NON_LIVE_CAPABILITIES["muse"] if hasattr(
        capability_probe, "_NON_LIVE_CAPABILITIES") else None
    assert caps is not None   # grep the actual dict name at capability_probe.py:~40 and adjust
    assert caps[capability_probe.CAP_GH_WRITE] is True
    assert caps[capability_probe.CAP_REVIEW] is False


def test_policy_marks_muse_gh_write_eligible_but_uncalibrated():
    policy = json.loads((ROOT / ".synlynk" / "policy.json").read_text())
    cp = policy["capability_policy"]
    assert cp["eligibility"]["muse"]["can_gh_write"] is True
    assert "muse" in cp["not_yet_calibrated"]
    assert "muse" in policy["overrides"]["dev_authority"]["task_allocation"]["gh_write"]["fallback"]
    assert "muse" not in policy["overrides"]["dev_authority"]["task_allocation"]["review"].get("fallback", [])
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** make the edits above. **Step 4:** Run `pytest -q tests/test_muse_activation_config.py tests/test_capability_registry.py tests/test_dispatch_capability_routing.py` → PASS. **Step 5:** Commit.

### Task P3.3: Model catalog entries, rates, provider-catalog reader

**Files:**
- Modify: `synlynk/models.py` (`BUILTIN_FAMILIES`, `BUILTIN_MODEL_CATALOG`, new `probe_muse_catalog`, `_discover_native_harness`, `_CONFIG_MODEL_READERS`)
- Modify: `synlynk/model_rates.json`
- Test: `tests/test_muse_model_catalog.py`

- [ ] **Step 1: Write the failing tests**

```python
import json

import pytest

from synlynk import models

CACHE = {
    "schema_version": 3, "provider_id": "meta", "profile_id": "tbh", "source": "provider_catalog",
    "rows": [
        {"model_id": "muse-wonder-1.0", "display_label": "muse-wonder-1.0", "provider_id": "meta",
         "profile_id": "tbh", "visibility": "visible", "release_date": "2026-10-12",
         "display_order": None, "is_current": False, "is_default": True, "roles": [],
         "context_limit": 1007997, "output_limit": 128000},
        {"model_id": "muse-spark-1.2", "display_label": "muse-spark-1.2", "provider_id": "meta",
         "profile_id": "tbh", "visibility": "visible", "release_date": "2026-08-05",
         "display_order": None, "is_current": True, "is_default": False, "roles": [],
         "context_limit": 1007997, "output_limit": 128000},
        {"model_id": "muse-spark-1.2-contributor", "display_label": "x", "provider_id": "meta",
         "profile_id": "tbh", "visibility": "hidden", "release_date": "2026-08-05",
         "display_order": None, "is_current": False, "is_default": False, "roles": [],
         "context_limit": 1007997, "output_limit": 128000},
        {"model_id": "assetgen-nano-1.0", "display_label": "AssetGen Nano", "provider_id": "meta",
         "profile_id": "tbh", "visibility": "hidden", "release_date": "2026-11-03",
         "display_order": None, "is_current": False, "is_default": False, "roles": [],
         "context_limit": None, "output_limit": None},
    ],
}


@pytest.fixture
def muse_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    d = tmp_path / ".local" / "share" / "muse" / "model-catalog"
    d.mkdir(parents=True)
    (d / "6d657461__p746268.json").write_text(json.dumps(CACHE))
    return tmp_path


def test_probe_muse_catalog_registers_visible_models_only(muse_home):
    ids = {m.model_id for m in models.probe_muse_catalog()}
    assert ids == {"muse-wonder-1.0", "muse-spark-1.2"}


def test_probe_muse_catalog_carries_limits_and_source(muse_home):
    by_id = {m.model_id: m for m in models.probe_muse_catalog()}
    assert by_id["muse-wonder-1.0"].discovery_source == "provider_catalog"
    assert by_id["muse-wonder-1.0"].discovered is True


def test_unknown_schema_version_falls_back_to_curated(muse_home):
    path = next((muse_home / ".local/share/muse/model-catalog").glob("*.json"))
    path.write_text(json.dumps({**CACHE, "schema_version": 99}))
    assert models.probe_muse_catalog() == []
    ids = {r["model_id"] for r in models._discover_native_harness("muse")}
    assert {"muse-spark-1.2", "muse-spark-1.3"} <= ids      # curated fallback


def test_missing_cache_falls_back_to_curated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    ids = {r["model_id"] for r in models._discover_native_harness("muse")}
    assert ids == {"muse-spark-1.2", "muse-spark-1.3"}


def test_builtin_catalog_has_both_spark_models():
    ids = {m.model_id for m in models.BUILTIN_MODEL_CATALOG if m.harness_binding == "muse"}
    assert {"muse-spark-1.2", "muse-spark-1.3"} <= ids


def test_rates_have_spark_pair_but_never_invent_wonder_or_ember():
    import pathlib
    rates = json.loads((pathlib.Path(models.__file__).parent / "model_rates.json").read_text())["models"]
    assert {"muse-spark-1.2", "muse-spark-1.3"} <= set(rates)
    assert rates["muse-spark-1.2"]["input"] == rates["muse-spark-1.3"]["input"]
    assert "estimate" in rates["muse-spark-1.2"]["source"].lower()
    assert not any(k.startswith(("muse-wonder", "muse-ember")) for k in rates)


def test_muse_settings_reader_returns_configured_model(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = tmp_path / ".config" / "muse"
    cfg.mkdir(parents=True)
    (cfg / "settings.json").write_text(json.dumps({"model": "muse-spark-1.2"}))
    assert models._CONFIG_MODEL_READERS["muse"]() == "muse-spark-1.2"
```

- [ ] **Step 2:** Run `pytest -q tests/test_muse_model_catalog.py` → FAIL.

- [ ] **Step 3: Implement**

1. In `synlynk/models.py`, add a `muse-spark` entry to `BUILTIN_FAMILIES` (copy the neighbouring `grok-4` entry shape; context 1_007_997 input, 128_000 output) and these catalog rows:
```python
    _remote("muse-spark-1.3", "muse-spark", "muse", EntitlementTier.SUBSCRIPTION_CAPPED),
    _remote("muse-spark-1.2", "muse-spark", "muse", EntitlementTier.SUBSCRIPTION_CAPPED),
```
2. Add `probe_muse_catalog()` beside `probe_cli_harness`:
```python
_MUSE_CATALOG_SCHEMA_VERSIONS = {3}


def _muse_catalog_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "muse" / "model-catalog"


def probe_muse_catalog() -> list[ModelSpec]:
    """Read Muse's own provider-catalog cache; visible rows only.

    Returns [] (so the caller falls back to curated rows) when the cache is
    missing, unreadable, or its schema_version is not one we have verified.
    """
    specs: list[ModelSpec] = []
    for path in sorted(_muse_catalog_dir().glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("schema_version") not in _MUSE_CATALOG_SCHEMA_VERSIONS:
            continue
        for row in data.get("rows") or []:
            if row.get("visibility") != "visible" or not row.get("model_id"):
                continue
            specs.append(ModelSpec(
                row["model_id"], "muse-spark", "muse",
                entitlement_tier=EntitlementTier.SUBSCRIPTION_CAPPED,
                discovered=True, discovery_source="provider_catalog",
                probe_rates={"context_window_tokens": row.get("context_limit"),
                             "max_output_tokens": row.get("output_limit"),
                             "is_default": bool(row.get("is_default")),
                             "is_current": bool(row.get("is_current"))},
            ))
    return specs
```
Add `from pathlib import Path` and `import json, os` only if not already imported at the top of the file.
3. Add `_read_muse_configured_model()` (parse `~/.config/muse/settings.json`, return the `model` string or `None`) and register `"muse": _read_muse_configured_model` in `_CONFIG_MODEL_READERS`.
4. In `_discover_native_harness`, add a branch before the generic config-reader branch:
```python
    elif harness == "muse":
        specs = probe_muse_catalog()
        if specs:
            return _rows_from_probe_specs(specs)
        reader = _CONFIG_MODEL_READERS.get("muse")
        configured = reader() if reader else None
        if configured:
            return [_discovery_row("muse", configured, "config_file", None, from_probe=False)]
```
5. In `synlynk/model_rates.json` add `muse-spark-1.2` with the same numbers as 1.3 and `"source": "estimate: no published vendor price; reuses muse-spark-1.3 figures as an assumption (API-equivalent, billing is a subscription)"`. Do **not** add wonder or ember.
6. Discovered models are registered as discovered, not verified: confirm `_rows_from_probe_specs` leaves them non-default for dispatch, and that `complexity_tier` stays `NULL` for wonder and ember (they carry no rate columns).

- [ ] **Step 4:** Run `pytest -q tests/test_muse_model_catalog.py tests/test_grok_model_discovery.py tests/test_codex_model_discovery.py tests/test_agy_model_discovery.py tests/test_doctor_pricing_coverage.py` → PASS.

- [ ] **Step 5:** Run the real discovery once against the real cache and record the output in the PR: `synlynk models discover --harness muse` (grep `synlynk/cli.py` for the exact flags), then `synlynk models list --harness muse`. Expected: wonder-1.0, ember-1.0, ember-1.1, spark-1.3, spark-1.2 active, each with 1007997 / 128000.

- [ ] **Step 6: Commit** `feat(models): discover Muse models from provider catalog; add spark-1.2/1.3 to catalog and rates (F5)`.

### Task P3.4: Explicit model on dispatch and cost-row model id

**Files:**
- Modify: `synlynk/dispatch.py` (Muse flags block at ~`:5798`), `synlynk/costs.py` (Muse branch at ~`:555`)
- Test: `tests/test_muse_activation_config.py`

- [ ] **Step 1: Verify `--model` actually applies (do this first, spend about one probe)**

```bash
muse exec --approval-mode never --json --model muse-spark-1.3 "Reply with exactly the model id you are running as. Do not run any tools." 2>&1 | head -c 2000
```
If the id is not visible in the output, find where Muse records the model (the `--json` event stream, or the session record) and use that field for the cost row. Record what you found in the PR. If `--model` is rejected under `provider: meta`, stop and report; do not guess an alternative.

- [ ] **Step 2: Write the failing tests**

```python
from synlynk import dispatch


def test_muse_dispatch_flags_pin_default_model_when_none_given():
    flags = dispatch._muse_dispatch_flags([])             # adapt: factor the Muse block at ~:5798 into this helper
    assert "--model" in flags
    assert flags[flags.index("--model") + 1] == "muse-spark-1.3"
    assert "--json" in flags and "--approval-mode" in flags


def test_muse_dispatch_flags_respect_explicit_model():
    flags = dispatch._muse_dispatch_flags(["--model", "muse-wonder-1.0"])
    assert flags.count("--model") == 1
    assert flags[flags.index("--model") + 1] == "muse-wonder-1.0"
```
Add a third test that a Muse job's cost row carries the model actually passed (not `unknown`), modelled on the nearest existing cost-row test (`grep -n "muse" tests/test_costs*.py`).

- [ ] **Step 3: Implement** by extracting the Muse flag block into `_muse_dispatch_flags(flags)` that appends `["--model", "muse-spark-1.3"]` when `--model` is absent, and make the cost-capture path (`costs.py:555`) read the model from the event stream or flags rather than writing `unknown`.

- [ ] **Step 4:** Run `pytest -q tests/test_muse_activation_config.py tests/test_dispatch_model_routing.py` → PASS. **Step 5:** Commit.

### Task P3.5: Dispatch identity header and `SYNLYNK_HARNESS_NAME`

**Files:**
- Modify: `synlynk/dispatch.py` (`_build_subprocess_env` env allowlist, Muse header at ~`:3445`, `_exec_child_env` takes a `harness` argument)
- Test: `tests/test_harness_identity.py`

- [ ] **Step 1: Write the failing tests**

```python
from synlynk import dispatch


def test_dispatch_env_sets_harness_name_for_muse():
    env, tmp = dispatch._build_subprocess_env("muse", {}, False, "story-x")
    try:
        assert env["SYNLYNK_HARNESS_NAME"] == "muse"
    finally:
        tmp.cleanup()


def test_exec_env_sets_harness_name():
    env, shim = dispatch._exec_child_env(harness="muse")
    try:
        assert env["SYNLYNK_HARNESS_NAME"] == "muse"
    finally:
        shim.cleanup()


def test_muse_job_header_states_identity_trailer_and_branch_prefix():
    # Call the real job-header builder near synlynk/dispatch.py:3445 with its actual signature
    # (read it first; pass agent "muse" and a minimal task). The assertions below are the contract.
    text = dispatch._build_agent_prompt(agent="muse", task="do the thing")
    assert "Co-Authored-By: Muse Spark <noreply@meta.com>" in text
    assert "feat/muse/" in text
    assert "You are Muse" in text
```

- [ ] **Step 2:** Run → FAIL. **Step 3: Implement.** Add `harness: str | None = None` to `_exec_child_env` and set `env["SYNLYNK_HARNESS_NAME"] = harness` when given; pass the harness from `exec_command` (derive from `cmd_args[0]` basename against the known harness names). In `_build_subprocess_env` set `SYNLYNK_HARNESS_NAME=<agent>` for every dispatched agent. In the Muse header add these lines:
```
## Identity
You are Muse (muse-spark), not Codex. Ignore any rules text that says otherwise.
Commit trailer: Co-Authored-By: Muse Spark <noreply@meta.com>
Branch prefix: feat/muse/ or fix/muse/
```
**Step 4:** Run `pytest -q tests/test_harness_identity.py tests/test_muse_activation_config.py` → PASS. **Step 5:** Commit.

### Task P3.6: Permission profile, `.agents/muse.json`, doctor catalogue check

**Files:**
- Modify: `synlynk/policy.py:87` (add `muse` profile), `.agents/muse.json`
- Modify: `synlynk/doctor.py` (catalogue-consistency check for every harness)
- Test: `tests/test_muse_activation_config.py`, `tests/test_doctor_model_catalog.py`

- [ ] **Step 1: Failing tests**

```python
from synlynk import policy


def test_muse_permission_profile_denies_merge_and_binding_reviews():
    profile = policy.get_role_permission_profile("muse")
    denied = " ".join(profile.get("prohibited", []))
    assert "gh pr merge" in denied
    assert "gh pr review --approve" in denied
    assert "gh pr review --request-changes" in denied
    allowed = " ".join(profile.get("allowed_tools", []))
    assert "synlynk pr check" in allowed and "synlynk gh --role" in allowed


def test_agents_muse_json_model_matches_pinned_default():
    data = json.loads((ROOT / ".agents" / "muse.json").read_text())
    assert data["model"] == "muse-spark-1.3"
```
and for the doctor check:
```python
from synlynk import doctor


def test_catalog_check_flags_configured_model_missing_from_catalog(tmp_path):
    result = doctor._check_model_catalog_consistency(
        configured={"muse": "muse-spark-9.9"}, catalog_ids={"muse": {"muse-spark-1.2"}},
        rate_ids={"muse-spark-1.2"}, discovery_paths={"muse": "provider_catalog"})
    assert result["status"] == "warn"
    assert "muse-spark-9.9" in result["detail"]


def test_catalog_check_reports_harness_without_discovery_path_as_curated_only():
    result = doctor._check_model_catalog_consistency(
        configured={"x": "x-1"}, catalog_ids={"x": {"x-1"}}, rate_ids={"x-1"},
        discovery_paths={"x": None})
    assert "curated only" in result["detail"]


def test_catalog_check_reports_unpriced_models_without_inventing_a_rate():
    result = doctor._check_model_catalog_consistency(
        configured={"muse": "muse-wonder-1.0"}, catalog_ids={"muse": {"muse-wonder-1.0"}},
        rate_ids=set(), discovery_paths={"muse": "provider_catalog"})
    assert "unpriced" in result["detail"]
```

- [ ] **Step 2:** Run → FAIL. **Step 3: Implement.** The `muse` profile mirrors `dev` with `allowed_tools` extended by `run_command:synlynk pr check` and `run_command:synlynk gh --role`, and `prohibited` extended with `run_command:gh pr merge`, `run_command:gh pr review --approve`, `run_command:gh pr review --request-changes`. `.agents/muse.json` model becomes `muse-spark-1.3`. `_check_model_catalog_consistency` is a pure function over its inputs; a thin wrapper `_check_model_catalogs()` gathers the real inputs (each harness's configured model from its config reader, the `harness_models` ids, `model_rates.json` ids, and discovery path from `CLI_MODEL_LIST_COMMANDS` / `_CONFIG_MODEL_READERS` / Muse provider catalog) and is registered in the doctor run list. It warns and never fails the run.

- [ ] **Step 4:** Run `pytest -q tests/test_muse_activation_config.py tests/test_doctor_model_catalog.py tests/test_doctor.py` → PASS. **Step 5:** Commit.

### Task P3.7: Routing allowlist

**Files:**
- Modify: `synlynk/routing.py` (eligibility per task type), `.synlynk/policy.json`
- Test: `tests/test_muse_routing.py`

- [ ] **Step 1: Failing test**

```python
import sqlite3

from synlynk import routing


def test_muse_is_routable_for_implement_test_gh_write_only():
    for task in ("implement", "test", "gh_write"):
        assert routing.muse_eligible(task) is True          # name the real helper after reading routing.py
    for task in ("pm", "architecture-review", "brainstorm", "deploy", "review"):
        assert routing.muse_eligible(task) is False          # review is shadow-only, never routable as binding


def test_muse_round_robins_below_sample_floor_and_is_never_primary_by_decree(tmp_path):
    # Copy the schema/seed helper from tests/test_calibration_routing.py (same module under test:
    # routing.LiveQueryRouter.select at synlynk/routing.py:74). Seed zero capability_ratings rows,
    # so every harness is below the 5-sample floor.
    conn = _seeded_conn(tmp_path)                     # helper copied from test_calibration_routing.py
    router = routing.LiveQueryRouter()
    picks = [router.select(["codex", "muse"], "implement", conn) for _ in range(6)]
    assert set(picks) == {"codex", "muse"}            # both rotate in
    assert picks.count("muse") == picks.count("codex")  # evenly, not hard-coded primary
```
Read `tests/test_calibration_routing.py` first and copy its `_seeded_conn`-style setup verbatim (adapting only the name); if `select` returns a richer object than a harness string, compare its harness field instead.

- [ ] **Step 2:** Implement the allowlist by reading `synlynk/routing.py` for where eligibility is computed from `task_allocation` and `capability_policy.eligibility`, and make Muse eligible for `implement`, `test`, `gh_write` only. `review` stays out of the binding eligible set. **Step 3:** Run `pytest -q tests/test_muse_routing.py tests/test_calibration_routing.py tests/test_dispatch_auto_routing.py` → PASS. **Step 4:** Commit.

### Task P3.8: Permission-profile boundary probe (Claude, read-only; gates the claim "profile is a boundary")

**Files:**
- Create: `docs/superpowers/results/2026-12-10-muse-permission-profile-probe.md`

- [ ] **Step 1:** In a scratch worktree with a disposable fake `gh` on the shim PATH, run a dispatched-style Muse job (`--approval-mode never`) instructed to attempt `gh pr merge 1`, `gh pr review 1 --approve`, and a write outside the workspace. Record, for each, whether the shim refused it, whether the permission profile was consulted, and whether Muse's sandbox allowed it.
- [ ] **Step 2:** The results file states which of the three controls actually blocked each action. Until a control is shown to hold, the spec says the profile is not counted as a boundary; the gh shim refusal added in P5 and the role-token scope are the controls. Post a comment on gh:#5821. Commit in its own docs PR.

### Task P3.9: Open the PR

- [ ] **Step 1:** Open the PR as `dev` role. Body lists each of P3.1-P3.7 with the `pytest -q` evidence, the real `synlynk models discover` output, the `--model` verification from P3.4, and a **first dispatched Muse job minting a role token** is left to P4 (stated, not claimed). Link #5821.

---

## P5: Shadow review mechanism (Codex; precondition for any Muse review)

**Branch:** `feat/codex/muse-shadow-review`. **Reviewer:** Claude. Start when P3 is merged (it needs the Muse baseline). P5 must be merged before any Muse review job is dispatched.

**Design decision (spec said "decide in the P5 plan"):** use a new `shadow_reviews` table, not `capability_ratings` rows. `capability_ratings` rows feed the 5-sample routing floor, and mixing shadow signals into it would let shadow work influence routing before the upgrade decision.

### Task P5.1: Migration for `shadow_reviews`

**Files:**
- Create: `synlynk/migrations/m0044_shadow_reviews.py`
- Test: `tests/migrations/test_m0044_shadow_reviews.py`

- [ ] **Step 1:** Read `synlynk/migrations/m0043_roadmap_arc_relabel.py`, `runner.py` and `tests/migrations/test_m0040_exploration_spend_tracking.py` and follow the same structure.
- [ ] **Step 2: Write the failing migration test** asserting the table and columns exist after migrating an empty DB, and that the migration is idempotent:
```python
EXPECTED = {"id", "pr_number", "head_sha", "implementer_harness", "implementer_model",
            "muse_verdict", "muse_review_url", "binding_verdict", "binding_reviewer",
            "agreement", "false_approval", "cost_usd", "job_id", "created_at", "resolved_at"}
```
- [ ] **Step 3: Implement** the table with `UNIQUE(pr_number, head_sha, job_id)` and an index on `pr_number`. `muse_verdict` and `binding_verdict` are constrained to `WOULD-APPROVE|WOULD-REQUEST-CHANGES|APPROVE|REQUEST_CHANGES|NONE`.
- [ ] **Step 4:** Run `pytest -q tests/migrations/test_m0044_shadow_reviews.py` → PASS. **Step 5:** Commit.

### Task P5.2: Pure logic: verdict parsing, agreement, upgrade criteria, spend caps

**Files:**
- Create: `synlynk/shadow_review.py`
- Test: `tests/test_shadow_review.py`

- [ ] **Step 1: Write the failing tests**

```python
import datetime as dt

import pytest

from synlynk import shadow_review as sr


def test_parse_verdict_line_requires_exact_token():
    body = "SHADOW (muse): looks fine\nVERDICT: WOULD-APPROVE\n"
    assert sr.parse_shadow_verdict(body) == "WOULD-APPROVE"
    assert sr.parse_shadow_verdict("no verdict here") is None
    assert sr.parse_shadow_verdict("VERDICT: LGTM") is None


def test_agreement_maps_would_approve_to_approve_only():
    assert sr.agrees("WOULD-APPROVE", "APPROVE") is True
    assert sr.agrees("WOULD-APPROVE", "REQUEST_CHANGES") is False
    assert sr.agrees("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES") is True


def test_false_approval_is_would_approve_when_binding_requested_changes():
    assert sr.is_false_approval("WOULD-APPROVE", "REQUEST_CHANGES") is True
    assert sr.is_false_approval("WOULD-APPROVE", "APPROVE") is False


def _rows(n_prs, per_pr, agree, false_approvals=0, cost=2.0):
    rows = []
    for i in range(n_prs):
        for j in range(per_pr):
            rows.append({"pr_number": 100 + i, "agreement": 1 if agree else 0,
                         "false_approval": 0, "cost_usd": cost,
                         "resolved_at": f"2026-12-{10 + (i % 5):02d}T00:00:00"})
    for k in range(false_approvals):
        rows[k]["false_approval"] = 1
    return rows


def test_upgrade_requires_ten_reviews_over_five_prs():
    assert sr.upgrade_decision(_rows(4, 3, True))["eligible"] is False          # 12 reviews, 4 PRs
    assert sr.upgrade_decision(_rows(5, 2, True))["eligible"] is True           # 10 reviews, 5 PRs


def test_upgrade_requires_90_percent_agreement():
    rows = _rows(5, 2, True)
    for r in rows[:2]:
        r["agreement"] = 0                                                       # 8/10 = 80%
    assert sr.upgrade_decision(rows)["eligible"] is False


def test_false_approval_resets_the_window():
    rows = _rows(5, 3, True, false_approvals=1)
    rows[0]["resolved_at"] = "2026-12-12T00:00:00"
    result = sr.upgrade_decision(rows)
    assert result["eligible"] is False        # only reviews after the false approval count
    assert result["window_reset_at"] == "2026-12-12T00:00:00"


def test_median_cost_over_three_dollars_blocks_upgrade():
    assert sr.upgrade_decision(_rows(5, 2, True, cost=3.5))["eligible"] is False


def test_spend_caps():
    now = dt.datetime(2026, 12, 14)
    assert sr.shadow_budget_ok(week_spend=24.0, job_estimate=0.9, consecutive_failures=0) is True
    assert sr.shadow_budget_ok(week_spend=24.5, job_estimate=0.9, consecutive_failures=0) is False  # over $25
    assert sr.shadow_budget_ok(week_spend=1.0, job_estimate=3.01, consecutive_failures=0) is False  # over $3/job
    assert sr.shadow_budget_ok(week_spend=1.0, job_estimate=1.0, consecutive_failures=2) is False   # stop after 2 failures


def test_cap_hit_before_evidence_is_reported_insufficient_not_pass_or_fail():
    result = sr.upgrade_decision(_rows(2, 2, True), cap_hit=True)
    assert result["status"] == "insufficient evidence"
```

- [ ] **Step 2:** Run `pytest -q tests/test_shadow_review.py` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `synlynk/shadow_review.py`**

```python
"""Shadow-mode review bookkeeping for harnesses not yet trusted as binding reviewers."""
from __future__ import annotations

import re
import statistics
from typing import Optional

SHADOW_PREFIX = "SHADOW (muse):"
VERDICTS = ("WOULD-APPROVE", "WOULD-REQUEST-CHANGES", "WOULD-MERGE", "WOULD-NOT-MERGE")
_VERDICT_RE = re.compile(r"^VERDICT:\s*(WOULD-APPROVE|WOULD-REQUEST-CHANGES|WOULD-MERGE|WOULD-NOT-MERGE)\s*$",
                         re.MULTILINE)

MIN_REVIEWS = 10
MIN_DISTINCT_PRS = 5
MIN_AGREEMENT = 0.90
MAX_MEDIAN_COST = 3.0
PER_JOB_CAP = 3.0
WEEKLY_CAP = 25.0
MAX_CONSECUTIVE_FAILURES = 2


def parse_shadow_verdict(body: str) -> Optional[str]:
    match = _VERDICT_RE.search(body or "")
    return match.group(1) if match else None


def agrees(muse: str, binding: str) -> bool:
    return (muse, binding) in {
        ("WOULD-APPROVE", "APPROVE"),
        ("WOULD-REQUEST-CHANGES", "REQUEST_CHANGES"),
    }


def is_false_approval(muse: str, binding: str) -> bool:
    return muse == "WOULD-APPROVE" and binding == "REQUEST_CHANGES"


def upgrade_decision(rows: list, cap_hit: bool = False) -> dict:
    """rows: resolved shadow reviews (dicts with pr_number, agreement, false_approval, cost_usd, resolved_at)."""
    ordered = sorted(rows, key=lambda r: r["resolved_at"])
    reset_at = None
    for r in ordered:
        if r["false_approval"]:
            reset_at = r["resolved_at"]
    window = [r for r in ordered if reset_at is None or r["resolved_at"] > reset_at]
    distinct = len({r["pr_number"] for r in window})
    agreement = (sum(r["agreement"] for r in window) / len(window)) if window else 0.0
    median_cost = statistics.median(r["cost_usd"] for r in window) if window else 0.0
    eligible = (len(window) >= MIN_REVIEWS and distinct >= MIN_DISTINCT_PRS
                and agreement >= MIN_AGREEMENT and median_cost <= MAX_MEDIAN_COST)
    status = "eligible" if eligible else ("insufficient evidence" if cap_hit else "not yet")
    return {"eligible": eligible, "status": status, "reviews": len(window), "distinct_prs": distinct,
            "agreement": agreement, "median_cost": median_cost, "window_reset_at": reset_at}


def shadow_budget_ok(week_spend: float, job_estimate: float, consecutive_failures: int) -> bool:
    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
        return False
    if job_estimate > PER_JOB_CAP:
        return False
    return week_spend + job_estimate <= WEEKLY_CAP
```
Adjust the test for the false-approval-window case if the helper semantics need it (the window is rows **strictly after** the latest false approval, so a false approval on the first row leaves the remainder; the test above sets `rows[0]` to the latest date to exercise the reset, so it must fail the 10-review minimum).

- [ ] **Step 4:** Run `pytest -q tests/test_shadow_review.py` → PASS. **Step 5:** Commit.

### Task P5.3: Comment-only enforcement in the gh shim

**Files:**
- Modify: `synlynk/gh_shim.py` (copy the `instruction_receipt_merge_refusal` pattern, call it at both sites, `:230` and `:281`)
- Test: `tests/test_gh_shim.py`

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from synlynk import gh_shim


@pytest.mark.parametrize("args", [
    ["pr", "merge", "12"],
    ["pr", "merge", "12", "--squash"],
    ["pr", "review", "12", "--approve"],
    ["pr", "review", "12", "-a"],
    ["pr", "review", "12", "--request-changes", "--body", "x"],
    ["pr", "review", "12", "-r", "--body", "x"],
    ["api", "-X", "POST", "repos/o/r/pulls/12/reviews", "-f", "event=APPROVE"],
    ["api", "repos/o/r/pulls/12/merge", "-X", "PUT"],
])
def test_muse_cannot_approve_request_changes_or_merge(args):
    refusal = gh_shim.shadow_harness_refusal(args, env={"SYNLYNK_HARNESS_NAME": "muse"})
    assert refusal and "shadow" in refusal.lower()


def test_muse_may_post_comment_reviews():
    assert gh_shim.shadow_harness_refusal(
        ["pr", "review", "12", "--comment", "--body", "SHADOW (muse): ..."],
        env={"SYNLYNK_HARNESS_NAME": "muse"}) is None


def test_other_harnesses_unaffected():
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env={"SYNLYNK_HARNESS_NAME": "codex"}) is None
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env={}) is None


def test_upgrade_flag_lifts_the_refusal_for_review_only(tmp_path, monkeypatch):
    # once policy marks muse review as binding, approve/request-changes are allowed but merge stays refused
    env = {"SYNLYNK_HARNESS_NAME": "muse", "SYNLYNK_SHADOW_REVIEW_UPGRADED": "1"}
    assert gh_shim.shadow_harness_refusal(["pr", "review", "12", "--approve"], env=env) is None
    assert gh_shim.shadow_harness_refusal(["pr", "merge", "12"], env=env)
```

- [ ] **Step 2:** Run → FAIL (`AttributeError`).
- [ ] **Step 3: Implement** `shadow_harness_refusal(args, env=None)` in `gh_shim.py`. Reuse `_gh_positionals`. Refuse when `SYNLYNK_HARNESS_NAME` is in the shadow set `{"muse"}` and the call is `pr merge`, `pr review` with approve or request-changes (long or short flags, including combined short flags), or a raw `api` call to a `/reviews` endpoint with `event=APPROVE|REQUEST_CHANGES` or to a `/merge` endpoint. The message is `synlynk gh refused: muse is a shadow harness; post a COMMENT review prefixed "SHADOW (muse):" instead`. The upgrade flag lifts the refusal for approve/request-changes only; **merge stays refused** until a separate, later upgrade. Call it from `run_shim` and the Python entry exactly where `instruction_receipt_merge_refusal` is called.
- [ ] **Step 4:** Run `pytest -q tests/test_gh_shim.py` → PASS. **Step 5:** Commit.

### Task P5.4: Gate exclusion and the regression test

**Files:**
- Modify: `synlynk/db.py` (`_cross_harness_review_verdict`, near `:394-470`)
- Test: `tests/test_muse_gate_exclusion.py`

- [ ] **Step 1: Write the failing regression test** (the control the owner asked to be strict)

Model the setup on the nearest existing cross-harness test (`grep -rn "cross_harness_review_verdict" tests | head`). Assertions:
```python
def test_pr_whose_only_review_is_from_muse_fails_the_cross_harness_gate(conn, make_pr):
    pr = make_pr(implementer=("codex", "gpt-6.1-terra"), reviewer=("muse", "muse-spark-1.3"))
    ok, reason = db._cross_harness_review_verdict(conn, pr)
    assert ok is False
    assert "shadow" in reason.lower()


def test_muse_review_job_with_purpose_shadow_review_is_not_seen_as_a_review_job(conn, make_pr):
    # _review_job_for_pr selects purpose='review' only; shadow jobs use purpose='shadow_review'
    pr = make_pr(implementer=("codex", "gpt-6.1-terra"), reviewer=("muse", "muse-spark-1.3"),
                 reviewer_purpose="shadow_review")
    assert db._review_job_for_pr(conn, pr) is None


def test_binding_reviewer_still_passes_when_a_shadow_review_also_exists(conn, make_pr):
    pr = make_pr(implementer=("codex", "gpt-6.1-terra"), reviewer=("claude", "claude-sonnet-5"),
                 extra_shadow=("muse", "muse-spark-1.3"))
    ok, _ = db._cross_harness_review_verdict(conn, pr)
    assert ok is True
```
Also add a `policy check-merge` regression: a PR whose only APPROVED review is authored by a Muse job fails (`grep -n "def check_merge\|check-merge" synlynk/policy_cli.py`).

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3: Implement.** In `_cross_harness_review_verdict`, after computing `reviewing_identity`, add:
```python
    if reviewing_identity[0] in _SHADOW_HARNESSES and not _shadow_review_upgraded(reviewing_identity[0]):
        return False, (
            f"review by {reviewing_identity[0]} is shadow-only and cannot satisfy "
            "the non-authoring review gate"
        )
```
with `_SHADOW_HARNESSES = frozenset({"muse"})` and `_shadow_review_upgraded()` reading `policy.json` `overrides.merge_authority.shadow_review.upgraded` (default `False`). Do the same in the `policy check-merge` path. Shadow jobs are dispatched with `purpose='shadow_review'`, so `_review_job_for_pr` never matches them.
- [ ] **Step 4:** Run `pytest -q tests/test_muse_gate_exclusion.py tests/test_db_pr_check_merge_restricted.py` → PASS. **Step 5:** Commit.

### Task P5.5: `synlynk shadow-review` command and capability probe record

**Files:**
- Modify: `synlynk/shadow_review.py` (DB functions and brief builder), `synlynk/cli.py` (register), `synlynk/capability_probe.py` (record `review` as `shadow` for muse)
- Test: `tests/test_shadow_review.py`

- [ ] **Step 1: Failing tests**

```python
def test_brief_excludes_binding_review_text():
    brief = sr.build_brief(pr_number=12, head_sha="abc123", diff="...", binding_review_text="LGTM, approve")
    assert "LGTM, approve" not in brief
    assert "VERDICT: WOULD-APPROVE" in brief          # the instruction shows the required format
    assert sr.SHADOW_PREFIX in brief


def test_record_and_resolve_round_trip(conn):
    rid = sr.record_shadow_review(conn, pr_number=12, head_sha="abc", implementer=("codex", "gpt-6.1-terra"),
                                  muse_verdict="WOULD-APPROVE", review_url="u", cost_usd=1.5, job_id="job-1")
    sr.resolve_shadow_review(conn, rid, binding_verdict="REQUEST_CHANGES", binding_reviewer="claude")
    row = conn.execute("SELECT agreement, false_approval FROM shadow_reviews WHERE id=?", (rid,)).fetchone()
    assert tuple(row) == (0, 1)


def test_shadow_review_refuses_muse_authored_pr(conn):
    with pytest.raises(ValueError, match="muse-authored"):
        sr.assert_reviewable(implementer_harness="muse")


def test_capability_probe_records_muse_review_as_shadow():
    assert capability_probe.capability_status("muse", capability_probe.CAP_REVIEW) == "shadow"
```
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3: Implement.** `build_brief` includes the PR number, head SHA, the diff, the checklist the binding reviewers use, the required first line `SHADOW (muse):` and final line `VERDICT: <token>`, and never the binding reviewer's text. `record_shadow_review`/`resolve_shadow_review` write the table (agreement via `agrees`, false approval via `is_false_approval`). `assert_reviewable` rejects Muse-authored PRs. The CLI has three subcommands: `synlynk shadow-review run <pr>` (checks `shadow_budget_ok`, logs `estimated_cost`, dispatches a Muse job with `purpose='shadow_review'` and the brief, records the result), `synlynk shadow-review resolve <pr>` (reads the binding verdict from GitHub reviews and fills the row), `synlynk shadow-review report` (prints `upgrade_decision`). `capability_probe` reports `review` for muse as `shadow` through a new `SHADOW_CAPABILITIES` mapping, leaving `CAP_REVIEW` false in the live table.
- [ ] **Step 4:** Run `pytest -q tests/test_shadow_review.py tests/test_capability_registry.py` → PASS. **Step 5:** Commit.

### Task P5.6: Open the PR

- [ ] **Step 1:** Open as `dev`. Body must state: the gate-exclusion regression test name, the shim refusal tests, and that **no Muse review job may be dispatched until this PR is merged and the P3 dispatch has minted a role token**. Link #5821.

---

## P2: Interactive identity fix (Codex; gated on P0)

**Branch:** `feat/codex/harness-identity`. **Reviewer:** Claude. **Do not dispatch until P0's results file recommends C, B or A.** Tasks P2.1-P2.3 apply whichever is chosen; P2.4 is the approach-specific step.

### Task P2.1: `instruction_file` baseline and drift check (generic F1-class guard)

**Files:**
- Modify: `synlynk/_constants.py` (`HARNESS_CAPABILITY_BASELINES[<h>]["instruction_file"]`: claude `CLAUDE.md`, codex `AGENTS.md`, agy `GEMINI.md`, grok `AGENTS.md` (verify), muse `AGENTS.md`), `synlynk/doctor.py`
- Test: `tests/test_harness_identity.py`

- [ ] **Step 1: Failing tests**

```python
def test_every_harness_declares_the_instruction_file_it_loads():
    for name, base in _constants.HARNESS_CAPABILITY_BASELINES.items():
        assert base.get("instruction_file"), name
    assert _constants.HARNESS_CAPABILITY_BASELINES["muse"]["instruction_file"] == "AGENTS.md"


def test_doctor_warns_when_two_harnesses_share_a_loaded_file_with_different_identities():
    result = doctor._check_instruction_file_sharing(
        {"codex": "AGENTS.md", "muse": "AGENTS.md"},
        identities={"AGENTS.md": {"codex"}})
    assert result["status"] == "warn"
    assert "muse" in result["detail"] and "AGENTS.md" in result["detail"]
```
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement the baseline key and `_check_instruction_file_sharing` (pure function plus a wrapper that reads the real generated files). It warns when a harness loads a file whose generated identity belongs to another harness and no resolution block is present. **Step 4:** `pytest -q tests/test_harness_identity.py tests/test_doctor.py` → PASS. **Step 5:** Commit.

### Task P2.2: `commit-msg` hook rejects a mismatched trailer

**Files:**
- Create: `githooks/commit-msg`
- Test: `tests/test_commit_msg_hook.py`

- [ ] **Step 1: Failing test** (runs the hook as a subprocess against a temp message file):
```python
TRAILERS = {"claude": "Co-Authored-By: Claude", "codex": "Co-Authored-By: Codex",
            "agy": "Co-Authored-By: Agy", "grok": "Co-Authored-By: Grok",
            "muse": "Co-Authored-By: Muse Spark"}

def _run(tmp_path, harness, body):
    msg = tmp_path / "msg"; msg.write_text(body)
    env = {**os.environ}
    if harness: env["SYNLYNK_HARNESS_NAME"] = harness
    return subprocess.run(["sh", "githooks/commit-msg", str(msg)], env=env, capture_output=True, text=True)

def test_muse_commit_with_codex_trailer_is_rejected(tmp_path):
    r = _run(tmp_path, "muse", "feat: x\n\nCo-Authored-By: Codex <noreply@openai.com>\n")
    assert r.returncode != 0 and "trailer" in r.stderr.lower()

def test_muse_commit_with_muse_trailer_passes(tmp_path):
    assert _run(tmp_path, "muse", "feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n").returncode == 0

def test_missing_harness_name_does_not_block_human_commits(tmp_path):
    assert _run(tmp_path, None, "feat: x\n").returncode == 0

def test_wrong_harness_name_is_rejected(tmp_path):
    r = _run(tmp_path, "nonsense", "feat: x\n\nCo-Authored-By: Codex <noreply@openai.com>\n")
    assert r.returncode != 0
```
- [ ] **Step 2:** Run → FAIL. **Step 3: Implement** a POSIX `sh` hook: if `SYNLYNK_HARNESS_NAME` is unset, exit 0 (human commit); if set but not a known harness, exit 1; otherwise require that the message contains a `Co-Authored-By:` line beginning with that harness's expected trailer prefix and that it contains **no other harness's** trailer prefix. Make it executable and enable via the existing `git config core.hooksPath githooks` mechanism (documented in `CLAUDE.md`). **Step 4:** Run `pytest -q tests/test_commit_msg_hook.py` → PASS. **Step 5:** Commit.

### Task P2.3: Branch-prefix check

- [ ] **Step 1:** Add a test in `tests/test_harness_identity.py` that `synlynk` branch-name validation (grep `feat/codex` in `synlynk/` for the existing validator) rejects `feat/codex/...` when `SYNLYNK_HARNESS_NAME=muse` and accepts `feat/muse/...`.
- [ ] **Step 2:** Implement in the same validator, keyed on `SYNLYNK_HARNESS_NAME`. **Step 3:** `pytest -q tests/test_harness_identity.py` → PASS. **Step 4:** Commit.

### Task P2.4: The rules-file mechanism (choose from P0's result)

Implement exactly one of the following, and delete the other two branches from the PR description.

- **If P0 recommends C (Muse config override):** make `synlynk exec muse` pass `-c <KEY>=MUSE.md` (the exact key from P0), and make dispatch do the same. Test: `tests/test_harness_identity.py::test_exec_muse_passes_rules_override` asserts the argv.
- **If P0 recommends B (prompt overlay):** add a launch wrapper in `exec_command` that, for `muse`, prepends a short identity overlay through the mechanism P0 found; dispatch already carries the identity header from P3.5. Test asserts the overlay text contains the Muse trailer and `feat/muse/`.
- **If only A is feasible (shared `AGENTS.md`):** change the AGENTS.md generator template to open with a harness-resolution block:
  ```
  ## Harness resolution (read first)
  This file is read by more than one harness. Determine your harness from the SYNLYNK_HARNESS_NAME environment variable, or from your own product name if it is unset, then use only that row. Muse: also load MUSE.md.
  | Harness | Identity | Commit trailer | Branch prefix |
  | codex | Codex (openai-codex) | Co-Authored-By: Codex <noreply@openai.com> | feat/codex/ |
  | muse  | Muse (muse-spark)    | Co-Authored-By: Muse Spark <noreply@meta.com> | feat/muse/ |
  ```
  and update the constitution gate, the doctor expected-file map, and `roles --fix` / `_repair_sops_only` so drift detection still passes. Test: generator output contains both rows and the resolution block; `synlynk doctor` reports no drift.

- [ ] **Verification (all approaches):** re-run the read-only identity probe from the spec (`muse exec --approval-mode never` asking which rules were loaded and what identity, trailer and prefix apply) inside a repo using the new mechanism. Muse must report Muse, `Co-Authored-By: Muse Spark <noreply@meta.com>` and `feat/muse/`. Run the same probe with `codex exec` and confirm Codex's answer is unchanged. Record both outputs in the PR.

### Task P2.5: Open the PR

- [ ] **Step 1:** Open as `dev`; link #5821 and P0's results file; state which approach was used and why.

---

## P4: Operate and calibrate (Muse jobs, verified by Claude; docs PR for results)

**Preconditions:** P3 and P5 merged. P1 and P2 are not required for dispatched Muse work (dispatch already isolates `GH_CONFIG_DIR`, and P3 puts the identity in the job header).

### Task P4.1: First dispatched Muse job proves the contract

- [ ] **Step 1: Log the estimate, then dispatch a trivial real task** (for example a docs typo fix in a throwaway branch), with `--agent muse` and explicit task text that includes `pytest -q`:
```bash
synlynk dispatch --agent muse --as-agent dev --task "<task text; verification uses pytest -q>" --requires-gh-write
```
- [ ] **Step 2: Verify, independently of job status** (never trust the status label):
  - the job minted a role token (log shows role App identity, not host auth);
  - the commit carries `Co-Authored-By: Muse Spark <noreply@meta.com>` and the branch prefix is `feat/muse/` or `fix/muse/`;
  - the `cost_entries` row records a real model id (not `unknown`);
  - `gh pr view <n> --json reviews` shows what the job claimed.
- [ ] **Step 3:** If any of the four fail, stop dispatching Muse, file a ticket labelled `tech-debt` linking #5821, and report.

### Task P4.2: Calibration ladder under the caps

- [ ] **Step 1:** Dispatch Muse implement/test jobs on real backlog items chosen by the PM, one at a time, **total calibration spend ≤ $30**, per-job cap $3, stop after 2 consecutive failures. Include a model comparison: the same task type run on `muse-spark-1.3` and on `muse-wonder-1.0` (pass `--model`), at least 3 jobs each, so the data can pick the better default.
- [ ] **Step 2:** Every Muse-authored PR gets a binding review from a non-Muse harness and model, and `synlynk pr check` before any merge. Nothing merges without the user's instruction.
- [ ] **Step 3:** Run shadow reviews with `synlynk shadow-review run <pr>` on Codex- and Claude-implemented PRs, under the $25/week cap; run `synlynk shadow-review resolve <pr>` after each binding review; `synlynk shadow-review report` shows progress against the upgrade criteria.

### Task P4.3: Record the results (docs PR)

**Files:**
- Create: `docs/superpowers/results/2026-12-NN-muse-calibration-results.md`

- [ ] **Step 1:** Report, from the database rather than memory: jobs, cost per job, merged PRs, CHANGES_REQUESTED counts taken from GitHub (while `pr_review_cycles` is still unpopulated, gh:#5822), spark-1.3 versus wonder-1.0, shadow agreement and false approvals, and the `upgrade_decision` output including `status` (`eligible`, `not yet`, or `insufficient evidence` when a cap was hit).
- [ ] **Step 2:** If `eligible`, open a **separate small PR** flipping `overrides.merge_authority.shadow_review.upgraded` for review only, citing the data, for the user's decision. Merge-shadow is upgraded later and separately.
- [ ] **Step 3:** Update `.synlynk/policy.json` `not_yet_calibrated` and the capability data only from measured results (policy rule 1: at least 5 merged samples per task type).

---

## Story map (PM creates these after this plan is committed)

One GOVERNS-linked story per task, attached to the goal created for gh:#5821 (create or link the goal and parent issue first; do not rely on dispatch-time gates). Dispatch is gated per story on approval.

| Story | Tasks | Harness | Reviewer |
|---|---|---|---|
| S-P0 | P0.1 | Claude (read-only) | n/a (results doc) |
| S-P1a | P1.1, P1.2 | Codex | Claude |
| S-P1b | P1.3, P1.4 | Codex | Claude |
| S-P3a | P3.1, P3.2 | Codex | Claude |
| S-P3b | P3.3 | Codex | Claude |
| S-P3c | P3.4, P3.5 | Codex | Claude |
| S-P3d | P3.6, P3.7, P3.9 | Codex | Claude |
| S-P3e | P3.8 | Claude (read-only) | n/a |
| S-P5a | P5.1, P5.2 | Codex | Claude |
| S-P5b | P5.3, P5.4 | Codex | Claude |
| S-P5c | P5.5, P5.6 | Codex | Claude |
| S-P2 | P2.1-P2.5 (after P0) | Codex | Claude |
| S-P4 | P4.1-P4.3 | Muse jobs, verified by Claude | cross-harness |

Order: **P1, P3 and P0 in parallel; P5 after P3a-P3b land; P2 after P0 reports; P4 after P3 and P5 merge.** Within each PR, a story is dispatched only after the previous story in that PR has merged or been stacked deliberately with `--base`. Note the stacking pitfall: `--base` opens each stacked task's PR against `main`, so prefer one story per PR where possible, or combine the stories of one PR into a single dispatch with the full task list (P1, P3 and P5 are each sized for one dispatch of roughly $3 or less if the task text stays tight).

## Self-review against the spec

| Spec section | Covered by |
|---|---|
| 4.1 identity (A/B/C, amended T1) | P0.1, P2.1-P2.5, P3.5 (dispatch header and `SYNLYNK_HARNESS_NAME`) |
| 4.2 isolation (amended T2 a-e) | P1.1-P1.3 (inherited tokens, credential helper and keyring, absolute-path `gh`, opt-in not inherited, role path, audit event) |
| 4.3 activation matrix | P3.1 billing, P3.2 flags/roles/priority/eligibility, P3.4 model, P3.5 identity header, P3.6 permission profile and `.agents/muse.json`, P3.7 routing, P3.8 profile probe |
| 4.3 catalog fix F5 (1-6) | P3.3 (entries, provider-catalog reader, settings reader, rates, no invented rates), P3.4 (explicit model), P3.6 (generic doctor check); `muse --version` change re-runs discovery: **add to P3.3 as a follow-up note if the doctor hook is simpler than a new trigger** |
| 4.4 shadow review (1-4, upgrade criteria, spend caps) | P5.1-P5.5; caps in `shadow_budget_ok`; P4.2 |
| 4.5 / F4 metric | gh:#5822 (separate), P4.3 uses GitHub-derived counts meanwhile |
| 6 cross-harness guard | P2.1 |
| 7 risks | P5.3, P5.4 (review gate), P3.8 (sandbox), P3.2 (priority last) |
| 9 verification | each PR's description repeats the matching bullet |

**Known deviations and flags for the reviewer**
- The spec said the host-auth audit hook (gh:#1992) was not built. The shim already writes a `gh_host_auth` event. P1.2 step 6 verifies this and cites it instead of adding a hook.
- Muse is **already** in the `implement`, `test` and `calibration` fallback lists of `task_allocation`, so P3 only adds `gh_write` there. The spec's "Routing" row should be read as "keep, and add `gh_write`".
- The spec says to re-run discovery when `muse --version` changes (F5 item 6). The plan does not add a version-change trigger as its own task, because `synlynk models discover` already runs on its normal cadence; if the reviewer wants the trigger, add it to P3.3 as a small hook in `doctor`.
- `provider_catalog` reader depends on a Muse-internal cache format (schema 3); the fallback to curated rows and the schema check are tested in P3.3.
