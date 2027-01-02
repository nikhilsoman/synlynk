# GA T19 Codex gateway dispatch release handoff

The release gate failed. Gateway launch remains disabled.

## Offline verification

The runner denies outbound networking through the macOS sandbox and applies
the policy to pytest and its children.

```sh
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  pytest -q tests/test_codex_gateway_dispatch.py tests/test_codex_adapter.py \
    tests/test_dispatch.py tests/test_dispatch_claim_gate.py tests/test_agent_cli.py \
    tests/test_gateway_provider.py tests/test_gateway_resolution.py tests/test_gateway.py \
    tests/test_model_catalog_discovery.py
```

The focused gateway dispatch suite exited 0 with 24 passing tests, including
the same-model retry, diagnostic suppression, and both disabled-profile
policies. The attempt events carry distinct route keys and share a job ID.
Cost, capability, and quota consumers still need to use this attribution.

The full command exited 1 with 539 passing tests, three failures and one skip.
The failures were in the GitHub shim's refusal message, checkpoint TODO
regeneration, and the manifest callback server's loopback bind. The sandbox
denied the bind. Offline release verification remains incomplete.

## Rollback and live verification

Disable the selected workspace gateway profile. With `codex_direct`, the
disabled profile selects native Codex. With `fail`, dispatch returns a
sanitized error until the operator explicitly selects native dispatch or
changes the fallback policy.

Claude Code via gateway is outside GA scope. Deployment-specific Responses
streaming, authentication, and pricing remain live-unverified and are tracked
in #6273 and #6276.
