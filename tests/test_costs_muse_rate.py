from synlynk import costs, pricing


def test_muse_rate_is_in_tracked_table_with_vendor_source():
    rate = pricing.load_rate_table()["models"]["muse-spark-1.3"]
    assert rate["source"] == "https://dev.meta.ai/docs/pricing-rate-limits"
    assert pricing.price_usd("muse-spark-1.3", 1_000_000, 0, 0, 0) == rate["input"]


def test_legacy_view_prices_muse_from_tracked_table():
    assert costs._HARDCODED_FALLBACK_RATES["models"] == {}
    rate = costs._model_rate_for_version("muse-spark-1.3", agent="muse")
    assert rate["input"] == 1.25 / 1000
