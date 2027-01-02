# GA T21 Clean-Environment Install Matrix and Gateway Doctor Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Verify the supported first-run install paths in isolation and make gateway readiness and fallback visible in ordinary doctor output.

**Architecture:** Exercise the installed executable from disposable Git workspaces with controlled homes and PATHs. Register a local gateway check in the existing doctor report and reuse T19 route resolution for its verdict. Run the same onboarding sequence on a fresh machine with the documented release source for the T30 handoff.

**Tech Stack:** POSIX shell, Python 3.10+, Git, pytest, GitHub Actions and Synlynk CLI.

**Spec:** [Approved FTUE and discovery scope (#6399)](https://github.com/nikhilsoman/synlynk/issues/6399), [GA autonomy ladder](2026-12-26-ga-autonomy-ladder.md), [merged T19 release gate (#6502)](https://github.com/nikhilsoman/synlynk/pull/6502) and [T19 evidence and rollback handoff](../handoffs/2027-01-01-ga-t19-offline-release-gate-handoff.md).

## Global Constraints

- T21 maps to `story-a121d6d1`. The merged S1-S4 fixes and T19 are prerequisites. T30 owns the non-owner rehearsal.
- Keep the gateway launch gate closed pending authorized live verification. Ordinary doctor reads local configuration and offline evidence without making gateway requests, spawning a harness or changing configuration. Explicit `doctor --gateway-smoke` retains its existing opt-in behavior.
- Use one pinned candidate per run. Keep install and test dependencies offline during CI execution. Use isolated Git configs, homes and tool directories, and remove inherited Synlynk job markers and auth before launching the fixture.
- Public evidence is limited to revision, version, OS/Python, route class, stage, exit status and sanitized verdict. Keep raw logs restricted and omit customer, host, key, user, vendor and personal details from public material.
- Run pytest with `-q`. Record a skipped, blocked or failed cell explicitly, with its stage and reason.

## Review Focus

- A shadowed executable or mismatched version fails the install stage.
- An init or doctor failure stays visible even when a later command could succeed.
- Start receives an explicit answer after init and terminates within a timeout.
- Missing, disabled or stale gateway configuration cannot yield a live-ready verdict.
- Ambiguous or post-byte failure never qualifies for native retry.

### Task 1 — T21 clean-install matrix and gateway doctor (story-a121d6d1)

**Files:** Create `tests/test_clean_install_matrix.py` and `tests/test_doctor_gateway_readiness.py`. Modify `synlynk/doctor.py`, `.github/workflows/test.yml` and `docs/quickstart.md`. Read `install.sh`, `synlynk/providers.py`, `synlynk/coldstart.py` and the T19 dispatch tests. Reuse `tests/test_doctor_fresh_init.py` and `tests/test_readme_quickstart.py` as integration gates.

**Interfaces:** Use the existing `SYNLYNK_INSTALL_SPEC` installer override, the installed `synlynk --version`, `synlynk init --non-interactive`, `synlynk doctor` and `synlynk start` entry points, and `resolve_gateway_profile` in `synlynk/providers.py`. Add a `gateway_readiness` row to the existing doctor health report. Matrix evidence carries the cell, stage, candidate version, exit status and sanitized outcome for each command.

- [ ] Add failing matrix tests parametrized over installer uv, installer pipx, installer stdlib venv, and manual pip in a venv. Run each against an empty Git repo and a repo with committed fixture history. Assert the installed executable resolves inside the cell, its version matches the candidate, init writes the workspace config, baseline doctor exits 0, and start reaches its initialized-workspace prompt and exits 0 on explicit `n`. Assert shadowing, a failed command and a timeout report the failed stage and block dependent stages. Check that declining start leaves the fixture workspace unchanged. Reuse the README walk-through gate for the preview path.
- [ ] Add failing doctor tests for absent profile, disabled profile under each fallback policy, enabled profile with offline evidence, and missing or invalid local inputs. Assert the release state reads **Offline-verified, live-unverified** where the merged T19 evidence applies and keep configuration validity distinct from that release verdict. Block outbound calls in the fixtures and use synthetic sentinels to prove the output omits profile details. Test the fallback descriptions against the verified pre-byte, ambiguous and post-byte cases in T19.
- [ ] Run `pytest -q tests/test_clean_install_matrix.py tests/test_doctor_gateway_readiness.py`. Confirm failures identify the missing matrix runner or readiness contract.
- [ ] Wire the readiness row into ordinary doctor. Report absent configuration as informational and configured invalid inputs through the existing health severity contract. For a disabled selected profile, `codex_direct` selects native Codex and `fail` blocks gateway dispatch. For an enabled route, describe native retry as conditional on verified pre-byte failure with no possible side effects. For ambiguous or post-byte failures, report no native retry. Describe policy and eligibility separately from completed attempts, which require T19 attempt evidence. Keep the existing doctor exit contract and explicit smoke path.
- [ ] Run fresh Linux container cells on Python 3.10 and 3.12. Stage candidate artifacts, build dependencies, wheelhouse and installer tools before disabling external egress. Run the real installer with the local candidate override and local package sources. Control PATH to select each tier deterministically, with bootstrap and interactive package-manager prompts excluded from offline CI. Run manual pip against the same staged artifact. Allow loopback where fixtures need it. Invoke the installed CLI outside the source checkout with per-command timeouts and publish only the sanitized evidence.
- [ ] Document clean-machine execution for the release candidate. Use a fresh machine or VM and ordinary workspace paths outside temporary-directory registry guards. Follow the README installer with its pinned release target and the documented manual tagged install in separate fresh environments. Record the actual installer tier, version and result of install, init, doctor and start in order. Cover greenfield and brownfield. If a release artifact is unavailable, mark that cell blocked and record any local-artifact run as offline evidence. Record live gateway authentication, streaming and pricing as unverified unless the separate live gate supplies evidence.
- [ ] Run `pytest -q tests/test_clean_install_matrix.py tests/test_doctor_gateway_readiness.py tests/test_doctor_fresh_init.py tests/test_readme_quickstart.py tests/test_doctor_release_gate.py tests/test_codex_gateway_dispatch.py tests/test_gateway_resolution.py`. Require passing applicable offline cells and preserve every failed or blocked stage. Commit the T21 implementation and attach the redacted matrix and clean-machine instructions for T30.

## T30 Handoff

Give the existing T30 story the candidate revision, supported install paths, sanitized cell results, open failures and unverified gates. The non-owner starts on a clean machine with the published instructions and records any required assistance or undocumented steps. Recheck registry registration, Domain Pack enrollment and Vizor on a normal workspace path. Continue through first dispatch, Domain Pack install, role onboarding, Vizor and rollback as specified in #6399 and #6396. For gateway rollback capture the observed disabled-profile outcome under the configured policy and retain the T19 live-unverified status until authorized live evidence exists. T30 owns the rehearsal verdict and reports it to the GA gate.
