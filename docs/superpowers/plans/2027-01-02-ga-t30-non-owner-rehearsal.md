# GA T30 Non-Owner Rehearsal and Rollback Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to execute this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Prove that a non-owner can follow the public first-run instructions through a completed dispatch and recover from rollback. Deliver the observed verdict to T31.

**Architecture:** Reuse the T21 install matrix for controlled regressions. Run the public walkthrough on clean lane machines with ordinary workspace paths and independently authenticated OS accounts.

**Tech Stack:** Synlynk release artifacts, Git, GitHub CLI, POSIX shell and pytest.

**Spec:** [Approved FTUE and discovery scope (#6399)](https://github.com/nikhilsoman/synlynk/issues/6399), [public surface (#6396)](https://github.com/nikhilsoman/synlynk/issues/6396), [GA autonomy ladder](2026-12-26-ga-autonomy-ladder.md), [T21 plan](2027-01-02-ga-t21-install-matrix.md) and [merged T21 implementation (#6517)](https://github.com/nikhilsoman/synlynk/pull/6517).

## Global Constraints

- Use the three existing stories below. T30 owns qualification and the T31 handoff. S20 owns the temp-only rechecks and S21 owns the walkthrough and rollback. Record defects against the existing issues for maintainer intake.
- A non-owner is an operator using a separate OS account on the lane machines with its own HOME and GitHub CLI login and ordinary documented access to the synthetic rehearsal repository. Verify account isolation and authentication locally. Use fresh tool and Synlynk state with isolated PATH and Git configuration. Owner credentials, state, unpublished instructions and intervention invalidate the affected cell.
- Pin the published candidate revision and version. Cover the README installer and documented manual tagged install in separate clean environments, using greenfield and brownfield fixtures for each. Use only synthetic data in ordinary paths outside the temp registry guard. An offline artifact may diagnose a failure. An unavailable published artifact leaves the release cell blocked.
- Set a timeout for each command before execution. Capture the first failure and mark dependent steps blocked. Diagnostic probes after failure get separate results and cannot promote the cell. Keep the gateway live gate under T19 authority and preserve its offline-verified, live-unverified verdict until authorized live evidence exists.
- Capture a sanitized row per stage with candidate revision/version, anonymous lane and fixture class, OS/Python versions, installer tier, route class, stage, exit status or timeout, verdict and existing issue reference. Record any intervention by category. Publish only reviewed summaries. Keep raw logs and backups restricted. Omit customer, host, key, user, vendor and personal detail, absolute paths, account names, credentials and raw traces. Refer to the environments as lane machines.
- Use `pytest -q` for automated checks. Commands and outcomes below are execution criteria.

## Review Focus

- A successful installer can precede a failing init. Check the installed version and each stage exit status.
- A fresh workspace can lack canonical registration or policy data. Check both fresh doctor and capability report before onboarding workarounds.
- An HTTP 200 can be a directory listing. Assert meaningful Vizor content and working documented endpoints.
- A downgrade can appear successful while state remains unreadable. Compare restored baseline state and exercise the restored installation.

### Task 1 — S20 clean-machine rechecks (story-8f5a10ec)

**Files** — Read `synlynk/state_registry.py`, `synlynk/vizor_daemon.py`, `docs/quickstart.md` and `tests/test_clean_install_matrix.py`. Attach sanitized recheck results to the existing S20 handoff.

**Interfaces** — Consume the pinned candidate and T21 matrix results. Produce one verdict per finding and fixture for registration, `synlynk domain enroll` and `synlynk viz --serve` for S21 and T30.

- [ ] Define the assertions before running. Ordinary-path init creates usable canonical registration. Enrollment records the intended synthetic Domain Pack association without a canonical-store error. Vizor renders the initialized workspace and its synthetic status, jobs and goals through the documented view and endpoints. Check the unregistered case for explicit empty-state guidance and flag a bare directory listing or unexpected 404.
- [ ] Install the candidate and run documented init in fresh ordinary-path greenfield and brownfield fixtures. Check registration before any manual repair, then exercise enrollment and Vizor locally. A scratch-path control may explain differences but cannot satisfy the clean-machine checks.
- [ ] Record each finding as reproduced, cleared, or blocked with the first failing stage. Clear a temp-only finding only after its ordinary-path assertion passes. Report reproduced or blocked findings to maintainer intake with the existing reference and require a clean candidate rerun after a fix.

### Task 2 — S21 scripted walkthrough and rollback (story-2176e4ae)

**Files** — Read `README.md`, `docs/quickstart.md`, `install.sh` and the T21 and T19 handoffs. Attach the sanitized script checklist and evidence to the existing S21 handoff.

**Interfaces** — Consume S20 verdicts and the public instructions at the pinned revision. Produce stage results and rollback evidence for T30.

- [ ] Write the expected results for every stage before running. Require version match, successful init, healthy doctor, usable capability report, guided start, completed first dispatch, accurate status, discoverable Domain Pack and role onboarding, usable Vizor and verified recovery. Mark missing public instructions and required owner help as failures.
- [ ] In each cell, install from the documented candidate source and verify the installed executable and version outside the source checkout. Start greenfield from a new Git repo and brownfield from committed synthetic history. Include a new repo with one empty commit for #6522. Use plain `git commit` for the fixture. Run `synlynk init --non-interactive`, then `synlynk doctor` and `synlynk capability report` before any manual registration or policy edits. Require init exit 0, doctor exit 0 without blocking findings, and a successful capability report with usable output or an explicit empty state. In the #6522 case, run both report commands as diagnostic probes even if init fails. Any registry traceback fails the candidate.
- [ ] Exercise the Round 9 regressions. On a clean lane with only the intended non-default harness present, check that doctor surfaces actionable failures, skips irrelevant checks and has no native-capture, graph dependency or config-schema hard failures after documented prerequisites. Check capability report with fresh policy defaults for missing authority keys or a missing policy file. Capture zero-job status and require an accurate fleet count without spurious stalled or overdue work. In a separate non-Git directory, check init, doctor and status for actionable Git guidance, doctor and capability report for traceback-free handling, and launch for actionable non-interactive feedback. Check that uninitialized Git workspace guidance points to init. Record issues #6456, #6457, #6458, #6463 and #6522 independently, with the candidate evidence for each.
- [ ] Continue successful cells with `synlynk start` using the documented walkthrough and an explicit prompt response. Use the documented first dispatch with any required existing rehearsal story and an authorized native route. Use a bounded synthetic task and wait for its terminal result. Run `synlynk status` and match the job state to the dispatch evidence. A dry run cannot satisfy the dispatch gate. Install a Domain Pack using the public flow, exercise applicable role onboarding and open the minimal Vizor view. Use guided role onboarding if WINGMAN remains deferred and mark optional roles explicitly. Require the rendered workspace and job to agree with CLI status.
- [ ] Before the candidate mutates the rehearsal workspace, record the baseline executable version, Git revision and synthetic state. Stop relevant processes before taking a consistent backup of the rehearsal config, registry and state database; inventory any initially absent state. Keep the backup outside the rollback target. Use the supported downgrade to the pinned prior release for an existing install or uninstall for a fresh install. Stop candidate processes, scope removal and restore to the fixture, restore the saved state (including initially absent items), and verify the active version or executable absence. For downgrade, run doctor and status on the restored baseline. For uninstall, verify clean removal and use a documented reinstall to confirm restored state is usable. Compare Git history, registration and baseline state and record each check. If exercising gateway disablement, record the configured fallback outcome without asserting live gateway readiness.

### Task 3 — T30 qualification and T31 handoff (story-be47291e)

**Files** — Read the GA autonomy ladder, the T21 test files and the S20/S21 sanitized evidence. Attach the verdict to the existing T30 tracking record for T31.

**Interfaces** — Consume the candidate identity, per-stage results, open defects and rollback comparisons. Produce a T30 pass, fail or blocked verdict with first failed stage, issue references and the rerun required for T31.

- [ ] Define the decision checks before reviewing results. Require all mandatory cells for the same candidate, both onboarding fixture types, all S20 checks, successful rollback and complete sanitized evidence. Explicitly record separately authorized gate evidence and any applicable scope decision from the GA plan.
- [ ] Run `pytest -q tests/test_clean_install_matrix.py tests/test_doctor_gateway_readiness.py tests/test_doctor_fresh_init.py tests/test_readme_quickstart.py` on the candidate source. Require passing applicable regression checks alongside the published-artifact lane results.
- [ ] Report **PASS** only when every mandatory stage and rollback check passes unassisted. Report **FAIL** for a reproduced mandatory-path defect, wrong runtime state or failed rollback. Report **BLOCKED** for missing candidate, missing evidence, unavailable lane or authorization, or an unrun required stage. Failed diagnostics retain their issue and exit status even when later probes succeed.
- [ ] Feed T31 the signed-off candidate evidence and verdict. A failed or blocked T30 is a GA no-go. In particular, #6522 stays a blocker until a published candidate passes fresh init, doctor and capability report in the original fixture on clean lane machines. A core Round 9 regression, reproduced ordinary-path S20 defect, incomplete first dispatch or failed state restoration also blocks GA. After fixes, rerun the affected assertions and the complete mandatory rehearsal on the replacement candidate. T31 incorporates this evidence alongside the remaining GA criteria.
