from synlynk import pricing
import json
import subprocess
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


def test_override_is_loaded_from_current_project_without_git(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    override_path = tmp_path / ".synlynk" / "model_rates.json"
    override_path.parent.mkdir()
    override_path.write_text(
        json.dumps({"unit": "usd_per_mtok", "models": {"project-model": {"input": 1}}})
    )

    assert "project-model" in pricing.load_rate_table()["models"]


def test_override_from_linked_worktree_uses_main_checkout(tmp_path, monkeypatch):
    main = tmp_path / "main"
    main.mkdir()
    subprocess.run(["git", "init", "-q", str(main)], check=True)
    subprocess.run(["git", "-C", str(main), "-c", "user.name=Test", "-c",
                    "user.email=test@example.com", "commit", "--allow-empty", "-qm", "initial"], check=True)
    worktree = tmp_path / "worktree"
    subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", str(worktree)], check=True)
    nested = worktree / "nested"
    nested.mkdir()
    monkeypatch.chdir(nested)

    assert pricing._override_path() == main / ".synlynk" / "model_rates.json"


def test_override_outside_repository_uses_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert pricing._override_path() == tmp_path / ".synlynk" / "model_rates.json"


def test_known_model_prices_all_four_token_kinds(monkeypatch):
    monkeypatch.setattr(pricing, "load_rate_table", lambda: {"models": {"m1": {"input": 3.0, "output": 15.0, "cache_read": 0.3}}})
    usd = pricing.price_usd("m1", input_tokens=1000, output_tokens=1000, cache_read_tokens=1_000_000, cache_creation_tokens=1000)
    # Per-MTok rates: input + output + cache read + inferred cache write.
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


def test_legacy_grok_and_muse_models_remain_priced():
    rates = pricing.load_rate_table()["models"]

    assert rates["grok-build"] == {
        "input": 1.0,
        "output": 2.0,
        "cache_read": 0.2,
        "cache_write": 1.25,
        "source": "https://docs.x.ai/developers/pricing (grok-build-0.1 alias)",
        "effective_date": "2026-12-05",
    }
    assert rates["grok-composer-2.5-fast"] == {
        "input": 2.0,
        "output": 10.0,
        "cache_read": 0.5,
        "cache_write": 2.5,
        "source": "https://cursor.com/docs/models-and-pricing (legacy rates; cache read from Composer 2.5 Fast)",
        "effective_date": "2026-12-05",
    }
    assert rates["muse-spark-1.3"] == {
        "input": 1.25,
        "output": 4.25,
        "cache_read": 0.15,
        "cache_write": 1.5625,
        "source": "legacy hardcoded rate; no published vendor pricing page found",
        "effective_date": "2026-12-05",
    }
