from synlynk import pricing
import json
from pathlib import Path


def test_tracked_table_and_token_classes():
    table = json.loads((Path(pricing.__file__).parent / "model_rates.json").read_text())
    assert table["unit"] == "usd_per_mtok"
    rate = table["models"]["claude-haiku-4-5-20251001"]
    for index, key in enumerate(("input", "output", "cache_read", "cache_write")):
        tokens = [0, 0, 0, 0]
        tokens[index] = 1_000_000
        assert pricing.price_usd("claude-haiku-4-5-20251001", *tokens) == rate[key]


def test_override_merges_and_rejects_legacy_unit(tmp_path, monkeypatch, capsys):
    path = tmp_path / "override.json"
    monkeypatch.setattr(pricing, "_override_path", lambda: path)
    path.write_text(json.dumps({"unit": "usd_per_mtok", "models": {"test-model": {"input": 1}}}))
    assert "test-model" in pricing.load_rate_table()["models"]
    assert "claude-haiku-4-5-20251001" in pricing.load_rate_table()["models"]
    path.write_text(json.dumps({"unit": "usd_per_1k_tokens", "models": {"test-model": {"input": 9}}}))
    assert "test-model" not in pricing.load_rate_table()["models"]
    assert "usd_per_mtok" in capsys.readouterr().err


def test_known_model_prices_all_four_token_kinds(monkeypatch):
    monkeypatch.setattr(pricing, "load_rate_table", lambda: {"models": {"m1": {"input": 3.0, "output": 15.0, "cache_read": 0.3}}})
    usd = pricing.price_usd("m1", input_tokens=1000, output_tokens=1000, cache_read_tokens=1_000_000, cache_creation_tokens=1000)
    # 1000*0.003/1000 + 1000*0.015/1000 + 1e6*0.0000003/1000 + 1000*(0.003*1.25)/1000
    assert abs(usd - (0.003 + 0.015 + 0.3 + 0.00375)) < 1e-9


def test_explicit_cache_write_rate_wins(monkeypatch):
    monkeypatch.setattr(pricing, "load_rate_table", lambda: {"models": {"m1": {"input": 3.0, "output": 15.0, "cache_read": 0.0, "cache_write": 10.0}}})
    assert abs(pricing.price_usd("m1", 0, 0, 0, 1000) - 0.01) < 1e-9


def test_unknown_model_is_none_never_a_default_rate(monkeypatch):
    monkeypatch.setattr(pricing, "load_rate_table", lambda: {"models": {}, "default": {"input": 9, "output": 9, "cache_read": 9}})
    assert pricing.price_usd("claude-unknown", 1000, 1000, 0, 0) is None


def test_sourced_models_and_rate_ordering():
    table = json.loads((Path(pricing.__file__).parent / "model_rates.json").read_text())
    for model in ("claude-haiku-4-5-20251001", "claude-sonnet-5", "claude-sonnet-5-5", "claude-opus-5"):
        assert model in table["models"]
    for name, rate in table["models"].items():
        assert 0 < rate["cache_read"] < rate["input"] < rate["output"], name
        assert rate["cache_write"] >= rate["input"], name
        assert rate["source"] and rate["effective_date"], name
