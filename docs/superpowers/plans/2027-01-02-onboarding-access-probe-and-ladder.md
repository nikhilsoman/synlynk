# Onboarding access probe and recommendation ladder

Decision record: [#6530](https://github.com/nikhilsoman/synlynk/issues/6530). The owner approved the panel's recommendation on 2027-01-02. Deliver B with A as its first independently shippable fix. C remains the next milestone. The shared probe addresses first-run contradictions recorded in [#6441](https://github.com/nikhilsoman/synlynk/issues/6441).

## Design

Resolve declared actions once at dispatch admission and carry the effective requirements through routing, preflight and launch. Explicit `--requires-gh-write`, normalized `--requires write:github` and concrete typed mutations such as a submitted review, merge or issue comment imply `write:github`. For existing callers, use the action/target detector to translate affirmative mutation instructions into declarations at admission. Tracking links, quoted examples, negated actions, repository-wide inferred needs and read-only review do not declare a mutation. A declaration expresses intent. Existing role, capability and policy gates still decide whether execution is authorized.

Recheck the effective grant at managed GitHub write boundaries before credential use. Include CLI mutations, API writes (including implicit method changes and GraphQL), role-App commands, provider tools and git push. Deny unclassified potentially mutating operations. Withhold inherited write credentials from no-write jobs. Preserve role, target, receipt and merge-policy checks. OpenRouter can execute tasks with zero GitHub writes, and write-required tasks fail closed on unsupported harnesses.

Use one bounded read-only access snapshot per invocation, keyed by canonical harness ID. Resolve executable identity before reading its version. Keep configured state, task capability, role-App availability and run history separate from model access.

| State | Evidence |
| --- | --- |
| Ready | Usable approved authentication or reachable local runtime, an eligible model and no active quota exclusion |
| Needs sign-in | Vendor CLI is present and its login is missing or expired |
| Needs key | Key-based route lacks a usable approved key |
| Quota-limited | A current quota or balance restriction prevents use |
| Absent | Runtime missing or route unusable, with a reason distinguishing unreachable, ineligible model and unverified access |

Planning choice: use sanitized reason codes to distinguish timeouts, proxy and certificate failures from authentication failures, keeping the five public states. Probe without billable completions or login side effects. Refresh on resume and honor current quota exclusion expiry. Persist only sanitized evidence if onboarding history is needed. Never print secret values, raw provider output, endpoint details or identities.

Surface an existing approved credential or ready local model before asking someone to create an account. When nothing is ready, show eligible paths in this order:

1. Verified free, no-card sign-in on an official CLI.
2. OpenRouter sign-in for a user-controlled key.
3. A viable local model after checking runtime and hardware.
4. The user's own subscription or key, including approved gateway access.
5. Simulation as the last resort when real paths are unavailable.

Skip unreachable options with actionable reasons. Headless runs print guidance without opening a browser or prompting. B provides recommendations and uses existing supported setup paths. New sign-in flows and simulation delivery belong to C.

## Implementation tasks

1. **Ship A independently.** Align `infer_task_required_capabilities` in `synlynk/capability_probe.py`, admission and `_dispatch_capability_preflight` in `synlynk/dispatch.py`, and request handling in `synlynk/dispatch_pipeline.py`. Keep repository scan results as context for this capability. Enforce the job grant in `synlynk/gh_shim.py`, `synlynk/gh_role.py` and the existing push boundary in `synlynk/push_gate.py`. Acceptance: an OpenRouter read/edit task with a tracking reference executes without write credentials. Declared mutations fail before spawn on incapable harnesses. Undeclared writes are refused on a capable harness even through API and push entry points. Authorized writes retain the existing identity and receipt checks.

   `pytest -q tests/test_dispatch_capability_routing.py tests/test_dispatch_preflight_hardening.py tests/test_gh_shim.py tests/test_gh_write_guard.py`

2. **Implement the shared probe.** Add `synlynk/harness_access.py` and `tests/test_harness_access.py`. Reuse dispatch auth evidence from `synlynk/dispatch.py`, fleet detection and quota evidence in `synlynk/quota.py`. Keep `synlynk/discovery.py::scan_workspace_static` focused on offline workspace analysis. `synlynk/onboarding_state.py::record_probe` can store sanitized history while existing session rows remain readable. Acceptance: fixtures cover all five states, mixed OAuth and key access, expired login, valid key without an eligible model, local runtime, quota expiry, proxy/certificate failure and a CLI resolving to Synlynk itself. Snapshots contain no credentials or raw diagnostics.

   `pytest -q tests/test_harness_access.py tests/test_onboarding_state.py tests/test_discovery_static.py tests/test_provider_pool_preflight.py`

3. **Use the probe on all four surfaces.** Delegate access rendering from `synlynk/__init__.py::init` to `synlynk/wizard.py`. Wire `synlynk/status.py::cmd_status`, `synlynk/doctor.py::cmd_doctor` and `synlynk/support_engineer.py::cmd_harness_list` to the same snapshot. Keep last-run history and add access fields compatibly to status JSON. Acceptance: the same evidence yields identical labels across all four surfaces. Optional missing harnesses are informational in doctor, while required checks still fail when appropriate. Test fresh, existing, resumed and noninteractive sessions, including a workspace without a GitHub remote or role Apps. Keep `synlynk/__init__.py` at or below 4,000 lines. Any new CLI command requires an entry in `synlynk/taxonomy.py::COMMAND_TAXONOMY`.

   `pytest -q tests/test_init_noninteractive.py tests/test_init_clean_coldstart.py tests/test_status.py tests/test_cli_status_fresh_repo.py tests/test_doctor_fresh_init.py tests/test_cli_harness_subcommand.py`

4. **Render ladder guidance.** Use shared recommendation selection in `synlynk/harness_access.py`. Acceptance: connected cold start sees the approved order. Existing approved access takes priority over creating a new account. Offline and proxy-blocked cases skip inaccessible options. Mid-session quota exhaustion yields a next viable route. The fully disconnected case lists simulation last and identifies it as simulated. Exercise the #6530 scenario families with fixtures for single and multi-harness, gateway/local access, headless, cross-platform and returning sessions.

   `pytest -q tests/test_harness_access.py tests/test_unified_onboarding_e2e.py tests/test_onboarding_safety.py`

## C acceptance criteria

- A throwaway project completes a real dispatch, returns a usable result, receives independent review and passes the actual merge gate. Evidence covers all four events. A single-harness setup without independent review reports the unmet gate and explains what a second harness adds. Show where roles, cost tracking and gates live after the run.
- Exercise cancelled or wrong-account sign-in, expired credentials, depleted free quota, a valid key without an eligible model, headless callbacks, and corporate proxy or certificate failures. Each produces a safe and actionable outcome.
- Disclose cost or quota use before dispatch. Interruption after a billable dispatch recovers the original result on retry without a second billable dispatch.
- Vendor CLIs own their login. OpenRouter uses the system browser, fixed provider origin, S256 PKCE and a short-lived loopback callback bound to the initiating session. Keys stay in an OS credential store or approved CI secret manager, outside workspace files, command arguments, logs, diagnostics and crash reports.
- Simulation is available only as a last resort, labelled throughout, and cannot satisfy the real round-trip criterion.
