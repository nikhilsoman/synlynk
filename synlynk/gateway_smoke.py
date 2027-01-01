"""Opt-in Codex Responses API smoke test for an OpenAI-compatible gateway."""

from synlynk.providers import resolve_gateway_profile


def check_gateway(config: dict, name: str) -> int:
    provider = resolve_gateway_profile(config, name)
    result = provider.smoke_test()
    if provider.base_url and not provider.probe_models(timeout=5):
        print("WARN: Gateway model discovery is unavailable.")
    print(f"{result.verdict}: {result.diagnostic}")
    return int(result.verdict == "FAIL")
