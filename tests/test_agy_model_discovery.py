"""Agy model discovery and tier validation (gh:#2268)."""

import json

from synlynk.models import (
    ModelSpec,
    _parse_agy_models_listing,
    _pick_unclassified_tier_model,
    discover_models,
    probe_cli_harness,
    resolve_tier_model,
)


AGY_MODELS_OUTPUT = """\
Fetching available models...
gemini-3.8-flash-high\tGemini 3.8 Flash (High)
gemini-3.8-flash-medium\tGemini 3.8 Flash (Medium)
gemini-3.8-flash-low\tGemini 3.8 Flash (Low)
claude-sonnet-4-6\tClaude Sonnet 4.6 (Thinking)
claude-opus-4-6-thinking\tClaude Opus 4.6 (Thinking)
gpt-oss-120b-medium\tGPT-OSS 120B (Medium)
"""


def test_agy_models_listing_keeps_ids_and_drops_display_names():
    names = _parse_agy_models_listing(AGY_MODELS_OUTPUT)
    assert names == [
        "gemini-3.8-flash-high",
        "gemini-3.8-flash-medium",
        "gemini-3.8-flash-low",
        "claude-sonnet-4-6",
        "claude-opus-4-6-thinking",
        "gpt-oss-120b-medium",
    ]
    assert "Gemini" not in names


def test_agy_probe_uses_models_subcommand(monkeypatch):
    calls = []

    class Result:
        stdout = AGY_MODELS_OUTPUT
        stderr = ""

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return Result()

    monkeypatch.setattr("synlynk.models.shutil.which", lambda _exe: "/usr/bin/agy")
    monkeypatch.setattr("synlynk.models.subprocess.run", fake_run)

    specs = probe_cli_harness("agy")
    assert calls == [["agy", "models"]]
    assert [spec.model_id for spec in specs] == _parse_agy_models_listing(AGY_MODELS_OUTPUT)
    assert {spec.harness_binding for spec in specs} == {"agy"}


def test_discover_models_keeps_agy_binding_when_ids_overlap(monkeypatch):
    def fake_probe(harness, executable=None, timeout=5.0):
        if harness == "claude":
            return [ModelSpec("claude-sonnet-4-6", "discovered", "claude", discovered=True)]
        if harness == "agy":
            return [ModelSpec("claude-sonnet-4-6", "discovered", "agy", discovered=True),
                    ModelSpec("gemini-3.8-flash-medium", "discovered", "agy", discovered=True)]
        return []

    monkeypatch.setattr("synlynk.models.probe_cli_harness", fake_probe)
    monkeypatch.setattr("synlynk.models.probe_local_runtimes", lambda timeout=1.5: [])

    found = {(spec.harness_binding, spec.model_id) for spec in discover_models()}
    assert ("agy", "gemini-3.8-flash-medium") in found
    assert ("agy", "claude-sonnet-4-6") in found
    assert ("claude", "claude-sonnet-4-6") in found


def test_resolve_tier_model_replaces_stale_agy_catalog_id(tmp_path, monkeypatch):
    catalog = {
        "schema_version": 1,
        "tiers": {
            "fast": {"agy": "gemini-3.7-flash-medium"},
            "pro": {"agy": "gemini-3.1-pro-low"},
            "reasoning": {"agy": "gemini-3.1-pro-high"},
        },
    }
    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps(catalog))

    monkeypatch.setenv("SYNLYNK_FORCE_MODEL_DISCOVERY", "1")
    monkeypatch.setattr(
        "synlynk.models.probe_cli_harness",
        lambda harness, executable=None, timeout=5.0: [
            ModelSpec(model_id, "discovered", "agy", discovered=True)
            for model_id in [*_parse_agy_models_listing(AGY_MODELS_OUTPUT), "gemini-4-hydrogen-xhigh"]
        ] if harness == "agy" else [],
    )
    from synlynk.models import _DISCOVERY_CACHE
    _DISCOVERY_CACHE.clear()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-medium"
    assert resolve_tier_model("pro", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-high"
    assert resolve_tier_model("reasoning", "agy", repo_path=str(tmp_path)) == "gemini-4-hydrogen-xhigh"


def test_resolve_tier_model_keeps_catalog_id_when_probe_is_empty(tmp_path, monkeypatch):
    catalog = {"tiers": {"fast": {"agy": "gemini-3.7-flash-medium"}}}
    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps(catalog))
    monkeypatch.delenv("SYNLYNK_FORCE_MODEL_DISCOVERY", raising=False)

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.7-flash-medium"


def test_resolve_tier_model_keeps_live_catalog_id(tmp_path, monkeypatch):
    catalog = {"tiers": {"fast": {"agy": "gemini-3.8-flash-low"}}}
    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps(catalog))
    monkeypatch.setenv("SYNLYNK_FORCE_MODEL_DISCOVERY", "1")
    monkeypatch.setattr(
        "synlynk.models.probe_cli_harness",
        lambda harness, executable=None, timeout=5.0: [
            ModelSpec("gemini-3.8-flash-low", "discovered", "agy", discovered=True),
            ModelSpec("gemini-3.8-flash-medium", "discovered", "agy", discovered=True),
        ] if harness == "agy" else [],
    )
    from synlynk.models import _DISCOVERY_CACHE
    _DISCOVERY_CACHE.clear()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-low"


def test_resolve_tier_model_replaces_stale_active_agy_row(tmp_path, monkeypatch):
    """Live Agy discovery must validate persisted rows before returning them (gh:#2291)."""
    from synlynk import _get_db
    from synlynk.db import upsert_harness_model

    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps({
        "tiers": {"fast": {"agy": "retired-agy-model"}},
    }))

    monkeypatch.setenv("SYNLYNK_FORCE_MODEL_DISCOVERY", "1")
    monkeypatch.setattr(
        "synlynk.models.probe_cli_harness",
        lambda harness, executable=None, timeout=5.0: [
            ModelSpec("gemini-3.8-flash-low", "discovered", "agy", discovered=True),
        ] if harness == "agy" else [],
    )
    from synlynk.models import _DISCOVERY_CACHE
    _DISCOVERY_CACHE.clear()

    conn = _get_db()
    upsert_harness_model(
        conn, "agy", "retired-agy-model", complexity_tier="fast",
        discovered_at="2026-10-14T00:00:00+00:00",
    )
    conn.commit()
    conn.close()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-low"


def test_resolve_tier_model_applies_requested_tier_to_unclassified_agy_rows(
    tmp_path, monkeypatch,
):
    """Unclassified discovery rows must not collapse every tier to the static default."""
    from synlynk import _get_db
    from synlynk.db import upsert_harness_model

    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps({
        "tiers": {
            "fast": {"agy": "gemini-3.8-flash-medium"},
            "pro": {"agy": "gemini-3.8-flash-medium"},
            "reasoning": {"agy": "gemini-3.8-flash-medium"},
        },
        "models": [
            {"model_id": model_id, "harness": "agy"}
            for model_id in (
                "gemini-3.8-flash-medium",
                "gemini-3.8-flash-high",
                "gemini-4-hydrogen-xhigh",
            )
        ],
    }))
    monkeypatch.setattr("synlynk.models.discovered_model_ids", lambda _harness: [])

    conn = _get_db()
    for model_id in (
        "gemini-3.8-flash-medium",
        "gemini-3.8-flash-high",
        "gemini-4-hydrogen-xhigh",
    ):
        upsert_harness_model(
            conn, "agy", model_id, complexity_tier=None,
            discovered_at="2026-11-30T00:00:00+00:00",
        )
    conn.commit()
    conn.close()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-medium"
    assert resolve_tier_model("pro", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-high"
    assert resolve_tier_model("reasoning", "agy", repo_path=str(tmp_path)) == "gemini-4-hydrogen-xhigh"


def test_resolve_tier_model_uses_effort_tagged_rows_for_unclassified_fallback(
    tmp_path, monkeypatch,
):
    from synlynk import _get_db
    from synlynk.db import upsert_harness_model

    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps({
        "tiers": {
            "fast": {"agy": "fast-static"},
            "pro": {"agy": "pro-static"},
            "reasoning": {"agy": "reasoning-static"},
        },
        "models": [
            {"model_id": model_id, "harness": "agy"}
            for model_id in (
                "gemini-3.8-flash-low",
                "gemini-3.8-flash-high",
                "gemini-4-hydrogen-xhigh",
            )
        ],
    }))
    monkeypatch.setattr("synlynk.models.discovered_model_ids", lambda _harness: [])

    conn = _get_db()
    for model_id, complexity_tier in (
        ("gemini-3.8-flash-low", "low"),
        ("gemini-3.8-flash-high", "high"),
        ("gemini-4-hydrogen-xhigh", None),
    ):
        upsert_harness_model(conn, "agy", model_id, complexity_tier=complexity_tier)
    conn.commit()
    conn.close()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-low"
    assert resolve_tier_model("pro", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-high"
    assert resolve_tier_model("reasoning", "agy", repo_path=str(tmp_path)) == "gemini-4-hydrogen-xhigh"


def test_resolve_tier_model_does_not_collapse_partial_unclassified_rows(
    tmp_path, monkeypatch,
):
    from synlynk import _get_db
    from synlynk.db import upsert_harness_model

    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps({
        "tiers": {
            "fast": {"agy": "fast-static"},
            "pro": {"agy": "pro-static"},
            "reasoning": {"agy": "reasoning-static"},
        },
        "models": [{"model_id": "gemini-3.8-flash-low", "harness": "agy"}],
    }))
    monkeypatch.setattr("synlynk.models.discovered_model_ids", lambda _harness: [])

    conn = _get_db()
    upsert_harness_model(conn, "agy", "gemini-3.8-flash-low", complexity_tier=None)
    conn.commit()
    conn.close()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-low"
    assert resolve_tier_model("pro", "agy", repo_path=str(tmp_path)) == "pro-static"
    assert resolve_tier_model("reasoning", "agy", repo_path=str(tmp_path)) == "reasoning-static"


def test_unclassified_fallback_uses_codex_preferences_and_heuristics():
    assert _pick_unclassified_tier_model(
        "codex", "fast", "fast-static", ["gpt-5.6-luna", "gpt-5.6-terra"]
    ) == "gpt-5.6-luna"
    assert _pick_unclassified_tier_model(
        "codex", "reasoning", "reasoning-static", ["gpt-5.6-sol", "gpt-5.6-terra"]
    ) == "gpt-5.6-sol"


def test_unclassified_fallback_does_not_use_overlapping_single_row():
    assert _pick_unclassified_tier_model(
        "grok", "pro", "pro-static", ["grok-4.6"]
    ) == "pro-static"


def test_unclassified_fallback_keeps_configured_candidate():
    assert _pick_unclassified_tier_model(
        "agy", "fast", "gemini-3.8-flash-low", ["gemini-3.8-flash-low", "gemini-3.8-flash-high"]
    ) == "gemini-3.8-flash-low"


def test_resolve_tier_model_live_roster_rejects_stale_unclassified_rows(
    tmp_path, monkeypatch,
):
    from synlynk import _get_db
    from synlynk.db import upsert_harness_model

    path = tmp_path / ".synlynk"
    path.mkdir()
    (path / "models.json").write_text(json.dumps({
        "tiers": {"fast": {"agy": "gemini-3.8-flash-medium"}},
        "models": [
            {"model_id": model_id, "harness": "agy"}
            for model_id in ("stale-agy-model", "gemini-3.8-flash-low")
        ],
    }))
    monkeypatch.setattr(
        "synlynk.models.discovered_model_ids",
        lambda _harness: ["gemini-3.8-flash-medium"],
    )

    conn = _get_db()
    upsert_harness_model(conn, "agy", "stale-agy-model", complexity_tier=None)
    upsert_harness_model(conn, "agy", "gemini-3.8-flash-low", complexity_tier=None)
    conn.commit()
    conn.close()

    assert resolve_tier_model("fast", "agy", repo_path=str(tmp_path)) == "gemini-3.8-flash-medium"
