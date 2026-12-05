from synlynk import costs, pricing


def test_unsourced_muse_rate_is_not_in_tracked_table():
    assert "muse-spark-1.3" not in pricing.load_rate_table()["models"]
    assert pricing.price_usd("muse-spark-1.3", 1000, 0, 0, 0) is None


def test_legacy_fallback_remains_available():
    assert costs._HARDCODED_FALLBACK_RATES["models"] == {}
    assert costs._model_rate_for_version("muse-spark-1.3", agent="muse") == costs._DEFAULT_MODEL_RATE
