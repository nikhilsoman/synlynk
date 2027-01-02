# GA T19 Codex gateway dispatch release handoff

**Offline-verified, live-unverified.** Gateway launch remains disabled
pending live verification.

## Offline verification

The macOS sandbox blocks outbound connections except on loopback, which the
manifest callback fixture uses. The policy applies to pytest and its children.
Run from the checkout with the project test environment's Python.

```sh
env -u SYNLYNK_JOB_ID -u SYNLYNK_GH_ROLE -u SYNLYNK_HARNESS -u SYNLYNK_HARNESS_NAME \
  sandbox-exec -p '(version 1)(allow default)(deny network-outbound)(allow network-outbound (remote ip "localhost:*"))' \
  python -m pytest -q tests/test_codex_gateway_dispatch.py tests/test_codex_adapter.py \
    tests/test_dispatch.py tests/test_dispatch_claim_gate.py tests/test_agent_cli.py \
    tests/test_gateway_provider.py tests/test_gateway_resolution.py tests/test_gateway.py \
    tests/test_model_catalog_discovery.py
```

Result: **exit 0, 545 passed, 1 skipped.** The skip is the opt-in live
GitHub-write integration test. The offline attempt attribution, diagnostic
suppression, and both disabled-profile rollback cases ran and passed.

The prior run inherited a worker role that changed the GitHub shim's refusal
message, and a job marker that disabled generated TODO writes. Its network
policy also denied the callback fixture's loopback bind. All three cases passed
when rerun with the command's environment and network policy.

The attempt events carry distinct route keys and share a job ID. The route
that owns the completion log supplies the cost and capability dimensions.
Quota refresh uses observed usage from the effective cost row. The host
gateway log retains only numeric Codex turn counters. A verified pre-byte
failure has no observed usage to charge before the native retry.

## Rollback and live verification

Disable the selected workspace gateway profile. With `codex_direct`, the
disabled profile selects native Codex. With `fail`, dispatch returns a
sanitized error until the operator explicitly selects native dispatch or
changes the fallback policy.

Claude Code via gateway is outside GA scope. Deployment-specific Responses
streaming, authentication, and pricing remain live-unverified and are tracked
in #6273 and #6276.
