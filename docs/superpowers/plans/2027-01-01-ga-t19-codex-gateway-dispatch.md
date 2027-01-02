# GA T19 Codex Gateway Dispatch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Codex dispatch consume an explicitly enabled workspace gateway profile with a policy-controlled native fallback.

**Architecture:** Approach A keeps `LiveQueryRouter` as the harness picker. Dispatch resolves the T18 provider before model selection, prepares a child-local environment, and associates each launch with its own route and attempt evidence.

**Tech Stack:** Python, Codex CLI, pytest, SQLite telemetry.

**Spec:** [Approved Approach A and owner/panel comments in #6477](https://github.com/nikhilsoman/synlynk/issues/6477), story-6b9cb254. Read the [T18 handoff](../handoffs/2027-01-01-ga-t18-offline-release-gate-handoff.md) and the [decision record](../../../project-docs/decisions/2027-01-01-review-ga-t19-design-issue-6477-codex-ga.md).

## Global Constraints

- Dispatch in order and start each task from the preceding reviewed commit. Keep gateway launches disabled until the full gate passes.
- Run every red and green test command with outbound networking disabled at the runner boundary. Use synthetic profiles, fake subprocesses, temporary state and mocked transport events. A test fixture that mocks HTTP alone does not satisfy the gate.
- Preserve the native launch path and existing job admission, coordination, cancellation and terminal-state contracts. Claude Code via gateway is outside GA support.
- Use sanitized reason codes and synthetic test data. Exclude credentials, endpoint details and raw child diagnostics from persisted telemetry and user-visible errors.

## Review Focus

- A model ID shared between native and gateway catalogs resolves against the selected profile in Task 1.
- A stale credential in the inherited environment cannot authenticate an intentionally unauthenticated gateway child in Task 2.
- Empty child output with unknown byte visibility never permits a retry in Task 3.
- A confirmed pre-byte failure with unknown side effects never permits a retry in Task 3.
- A failed gateway attempt followed by native success retains separate accounting in Task 4.

### Task 1 — Resolve the profile and model at dispatch

**Files:** Modify `synlynk/dispatch.py` and `synlynk/models.py` for scoped catalog lookup. Create `tests/test_codex_gateway_dispatch.py`.

**Interfaces:** Consume `resolve_gateway_profile(config, profile_name, environ=...) -> OpenAICompatibleGatewayProvider` and `resolve_harness_env(harness) -> HarnessEnvResolution`. Carry that typed resolution and the effective model ID into the existing Codex request preparation.

- [ ] Write `test_gateway_model_is_scoped_to_selected_profile` with the same model ID in native and two profiles, asserting the selected provider row. Write `test_gateway_explicit_model_precedes_profile_default` with explicit and omitted model cases.
- [ ] Write `test_unusable_gateway_obeys_policy` for invalid configuration, missing credential references, and unsupported Claude. Assert native Codex selection under `codex_direct` and zero launches plus a sanitized error under `fail`. Write `test_disabled_profile_rolls_back` for both policies and `test_dispatch_without_profile_keeps_native_route`.
- [ ] Run `pytest -q tests/test_codex_gateway_dispatch.py` offline. Expect route/model assertions to fail before integration.
- [ ] Resolve the selected workspace profile after harness selection and before model finalization. Use the explicit model within that route or the configured profile default. Scope metadata by harness, provider and model ID. For a native selection, rerun native model selection and use the native catalog.
- [ ] Run `pytest -q tests/test_codex_gateway_dispatch.py tests/test_gateway_provider.py tests/test_gateway_resolution.py tests/test_model_catalog_discovery.py` offline. Accept when every policy and scoped lookup assertion passes.
- [ ] Commit the dispatch resolution and catalog tests as one change.

### Task 2 — Build isolated child environments

**Files:** Modify `synlynk/harness_adapters/codex.py` and the `Popen` preparation in `synlynk/dispatch.py`. Extend `tests/test_codex_adapter.py` and `tests/test_codex_gateway_dispatch.py`.

**Interfaces:** Add `prepare_codex_env(baseline: Mapping[str, str], resolution: HarnessEnvResolution | None) -> dict[str, str]` in the Codex adapter module. A native attempt passes `None` and uses a fresh native baseline with gateway-specific contributions excluded.

- [ ] Write `test_codex_env_clears_before_overrides` with a key in both collections; assert the override wins and both parent and baseline remain intact. Write `test_unauthenticated_gateway_clears_inherited_auth`; assert endpoint presence and absent inherited credentials.
- [ ] Write `test_native_child_excludes_all_gateway_keys` with production provider keys and a synthetic extra override. Assert no gateway-origin key/value reaches native `Popen`, and unrelated settings and independent native credentials survive.
- [ ] Run `pytest -q tests/test_codex_adapter.py tests/test_codex_gateway_dispatch.py` offline. Expect new environment assertions to fail.
- [ ] At launch, copy the fully assembled baseline, remove every `clear_env` entry, then apply `env_overrides`. Retain a clean native baseline and rebuild from it for every native attempt. Remove any gateway-only inputs inherited through profile setup by provenance, without removing independently configured native credentials.
- [ ] Rerun both files offline. Accept when fake children receive the expected environment for both usable statuses and native dispatch.
- [ ] Commit child environment construction and tests.

### Task 3 — Allow one evidence-gated native retry

**Files:** Modify `synlynk/dispatch.py` at launch and the child completion path. Extend `tests/test_codex_gateway_dispatch.py` and exercise `tests/test_dispatch_claim_gate.py`.

**Interfaces:** Introduce a dispatch-local `GatewayAttemptEvidence` with `classified_gateway_failure: bool`, `upstream_bytes_seen: bool | None`, and `job_side_effects_seen: bool | None`. `None` denotes unknown. Use the Task 2 environment builder and Task 1 native model selection.

- [ ] Write `test_pre_byte_gateway_failure_reaps_before_single_native_retry`. Fake a classified failure with both observations false, assert cancel/reap completes before native launch, and make native fail to prove the total launch count stays at two. At the native spawn, repeat the full gateway environment exclusion assertion.
- [ ] Write `test_unknown_byte_failure_never_retries` with empty stdout and plausible stderr, and `test_unsafe_gateway_failure_never_retries` for post-byte, observed or unknown side effects, unclassified failure, `fail` policy and failed reap. Assert no second launch and a sanitized failure.
- [ ] Run `pytest -q tests/test_codex_gateway_dispatch.py tests/test_dispatch_claim_gate.py` offline. Expect the positive retry case to fail before implementation.
- [ ] Evaluate the predicate where child completion is observed. Treat missing trustworthy transport evidence as unknown; never infer the boundary from CLI text, silence, exit status or HTTP status alone. Retry only under `codex_direct` with a classified gateway failure, both observations explicitly false, and successful reap. Keep the same logical job and rebuild the native command and environment. Respect cancellation and finalize the job once.
- [ ] Rerun both files offline. Accept when the launch-order assertions, zero-retry cases and claim gate all pass. If the production CLI exposes no trustworthy evidence, leave the runtime retry unavailable for those outcomes.
- [ ] Commit the completion gate and retry tests.

### Task 4 — Attribute attempts and verify release rollback

**Files:** Modify `synlynk/dispatch.py` at launch and accounting handoffs. Extend `tests/test_codex_gateway_dispatch.py`. Update the T19 release handoff in `docs/superpowers/handoffs/2027-01-01-ga-t19-offline-release-gate-handoff.md` (create).

**Interfaces:** Use `target_key(harness, profile_name, model) -> tuple[str, str, str]` from `synlynk/gateway.py`. Carry the resolved key, job correlation, attempt identity and sanitized fallback reason through cost, capability and quota accounting.

- [ ] Write `test_gateway_and_native_attempts_have_distinct_telemetry` using the same model ID for both attempts. Assert separate target keys in cost, capability and quota, `gateway=<profile_name>` provenance only for gateway, one shared job correlation, and a sanitized fallback reason. Write `test_gateway_diagnostics_redact_profile_material` with synthetic credential and endpoint sentinels in child diagnostics and assert neither appears in output, logs or telemetry.
- [ ] Run `pytest -q tests/test_codex_gateway_dispatch.py` offline. Expect missing attempt attribution or redaction to fail.
- [ ] Bind accounting to the immutable route of each attempt. Use native identity for native fallback even after a gateway failure. Preserve the shared job lifecycle and record only usage attributable to each attempt. Use existing gateway telemetry dimensions.
- [ ] Run the release gate below offline and record the command, network isolation, exit code and rollback results. Accept only on exit 0 with all named cases exercised.

  ```sh
  pytest -q tests/test_codex_gateway_dispatch.py tests/test_codex_adapter.py \
    tests/test_dispatch.py tests/test_dispatch_claim_gate.py tests/test_agent_cli.py \
    tests/test_gateway_provider.py tests/test_gateway_resolution.py tests/test_gateway.py \
    tests/test_model_catalog_discovery.py
  ```

- [ ] Record **offline-verified, live-unverified** after the gate passes. Document disabling the workspace profile as the rollback. A disabled profile uses native Codex under `codex_direct` and surfaces an error under `fail` until native dispatch is explicitly selected or policy changes. Note that Claude Code via gateway is outside GA scope and that deployment-specific Responses streaming, auth and pricing remain tracked in #6273 and #6276.
- [ ] Commit the attempt telemetry, regression tests and verified release handoff.
