from synlynk import costs, pricing


def test_legacy_loader_is_derived_from_tracked_table_per_1k():
    legacy = costs._load_model_rates()
    assert legacy["unit"] == "usd_per_1k_tokens"
    for model, rate in pricing.load_rate_table()["models"].items():
        assert abs(legacy["models"][model]["input"] - rate["input"] / 1000) < 1e-12
        assert abs(legacy["models"][model]["cache_read"] - rate["cache_read"] / 1000) < 1e-12


def test_cache_read_is_no_longer_1000x_low():
    assert costs._load_model_rates()["models"]["claude-sonnet-4-6"]["cache_read"] > 1e-4


def test_legacy_keys_preserved():
    assert {"default", "billing_mode", "rates_updated_at", "models", "unit"} <= costs._load_model_rates().keys()
