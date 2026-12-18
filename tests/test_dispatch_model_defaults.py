"""Tests verifying _DEFAULT_MODELS_BY_TIER in synlynk.dispatch matches the 2026 SOTA catalog."""

import pytest
from synlynk.dispatch import (
    _DEFAULT_MODELS_BY_TIER,
    MODEL_TIER_FAST,
    MODEL_TIER_PRO,
    MODEL_TIER_REASONING,
    resolve_dispatch_model,
)
from synlynk.models import load_model_catalog


def test_no_deprecated_gemini_1_5_models_in_dispatch_defaults():
    """Ensure zero occurrences of deprecated gemini-1.5 models in dispatch defaults."""
    for tier, harness_map in _DEFAULT_MODELS_BY_TIER.items():
        for harness, model_id in harness_map.items():
            assert "gemini-1.5" not in model_id, f"Deprecated model found in {tier}.{harness}: {model_id}"


def test_default_models_by_tier_parity_with_catalog():
    """Verify _DEFAULT_MODELS_BY_TIER matches the 2026 SOTA model catalog in models.json."""
    catalog = load_model_catalog()
    catalog_tiers = catalog.get("tiers", {})

    for tier in (MODEL_TIER_FAST, MODEL_TIER_PRO, MODEL_TIER_REASONING):
        assert tier in _DEFAULT_MODELS_BY_TIER, f"Missing tier {tier} in dispatch defaults"
        assert tier in catalog_tiers, f"Missing tier {tier} in catalog"

        # Check agy tier alignment
        assert _DEFAULT_MODELS_BY_TIER[tier]["agy"] == catalog_tiers[tier]["agy"]

        # Check codex tier alignment
        expected_codex = {
            MODEL_TIER_FAST: "gpt-5.6-luna",
            MODEL_TIER_PRO: "gpt-6.1-terra",
            MODEL_TIER_REASONING: "gpt-6.2-sol",
        }[tier]
        assert _DEFAULT_MODELS_BY_TIER[tier]["codex"] == expected_codex
        assert _DEFAULT_MODELS_BY_TIER[tier]["codex"] == catalog_tiers[tier]["codex"]

        # Check grok tier alignment
        assert _DEFAULT_MODELS_BY_TIER[tier]["grok"] in ("grok-4.6", "grok-4.7")


def test_resolve_dispatch_model_agy_resolves_to_2026_models():
    """Verify resolve_dispatch_model resolves agy tiers to 2026 models."""
    fast_res = resolve_dispatch_model("agy", "simple syntax validation", model_tier="fast")
    assert fast_res["resolved_model"] == "gemini-4-hydrogen-medium"

    pro_res = resolve_dispatch_model("agy", "multi-file refactor", model_tier="pro")
    assert pro_res["resolved_model"] == "gemini-4-hydrogen-high"

    reasoning_res = resolve_dispatch_model("agy", "architecture design", model_tier="reasoning")
    assert reasoning_res["resolved_model"] == "gemini-4-hydrogen-high"


def test_resolve_dispatch_model_reasoning_without_model_flag(tmp_path, monkeypatch):
    """Calling resolve_dispatch_model without --model resolves reasoning tier to P1 models."""
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "empty_codex_home"))

    agy_res = resolve_dispatch_model(
        "agy",
        "write an architecture spec",
        role="architect",
        repo_root=str(tmp_path),
    )
    assert agy_res["model_tier"] == MODEL_TIER_REASONING
    assert agy_res["resolved_model"] == "gemini-4-hydrogen-high"

    codex_res = resolve_dispatch_model(
        "codex",
        "write an architecture spec",
        role="architect",
        repo_root=str(tmp_path),
    )
    assert codex_res["model_tier"] == MODEL_TIER_REASONING
    assert codex_res["resolved_model"] == "gpt-6.2-sol"


def test_resolve_dispatch_model_rejects_denied_harness_model_pair(monkeypatch):
    """Denied (harness, model) pairs raise ValueError both via --model and tier resolution."""
    with pytest.raises(ValueError) as exc_info:
        resolve_dispatch_model(
            "agy",
            "simple syntax validation",
            model="claude-opus-4-6-thinking",
        )
    msg = str(exc_info.value)
    assert "agy" in msg
    assert "claude-opus-4-6-thinking" in msg
    assert "not supported" in msg.lower() or "always fails" in msg.lower()

    monkeypatch.setattr(
        "synlynk.models.resolve_tier_model",
        lambda tier, harness, repo_path=None: "claude-opus-4-6-thinking",
    )
    with pytest.raises(ValueError, match=r"agy.*claude-opus-4-6-thinking"):
        resolve_dispatch_model("agy", "architecture design", model_tier="reasoning")

    allowed = resolve_dispatch_model(
        "agy",
        "architecture design",
        model="gemini-4-hydrogen-high",
        model_tier="reasoning",
    )
    assert allowed["resolved_model"] == "gemini-4-hydrogen-high"
