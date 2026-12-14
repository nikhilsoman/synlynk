import json
import pathlib

import pytest

from synlynk import models


CACHE = {
    "schema_version": 3,
    "provider_id": "meta",
    "profile_id": "tbh",
    "source": "provider_catalog",
    "rows": [
        {
            "model_id": "muse-wonder-1.0",
            "display_label": "muse-wonder-1.0",
            "provider_id": "meta",
            "profile_id": "tbh",
            "visibility": "visible",
            "release_date": "2026-10-12",
            "display_order": None,
            "is_current": False,
            "is_default": True,
            "roles": [],
            "context_limit": 1_007_997,
            "output_limit": 128_000,
        },
        {
            "model_id": "muse-spark-1.2",
            "display_label": "muse-spark-1.2",
            "provider_id": "meta",
            "profile_id": "tbh",
            "visibility": "visible",
            "release_date": "2026-08-05",
            "display_order": None,
            "is_current": True,
            "is_default": False,
            "roles": [],
            "context_limit": 1_007_997,
            "output_limit": 128_000,
        },
        {
            "model_id": "muse-spark-1.2-contributor",
            "display_label": "x",
            "provider_id": "meta",
            "profile_id": "tbh",
            "visibility": "hidden",
            "release_date": "2026-08-05",
            "display_order": None,
            "is_current": False,
            "is_default": False,
            "roles": [],
            "context_limit": 1_007_997,
            "output_limit": 128_000,
        },
        {
            "model_id": "assetgen-nano-1.0",
            "display_label": "AssetGen Nano",
            "provider_id": "meta",
            "profile_id": "tbh",
            "visibility": "hidden",
            "release_date": "2026-11-03",
            "display_order": None,
            "is_current": False,
            "is_default": False,
            "roles": [],
            "context_limit": None,
            "output_limit": None,
        },
    ],
}


@pytest.fixture
def muse_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    directory = tmp_path / ".local" / "share" / "muse" / "model-catalog"
    directory.mkdir(parents=True)
    (directory / "6d657461__p746268.json").write_text(json.dumps(CACHE))
    return tmp_path


def test_probe_muse_catalog_registers_visible_models_only(muse_home):
    ids = {model.model_id for model in models.probe_muse_catalog()}

    assert ids == {"muse-wonder-1.0", "muse-spark-1.2"}


def test_probe_muse_catalog_carries_limits_and_source(muse_home):
    by_id = {model.model_id: model for model in models.probe_muse_catalog()}
    wonder = by_id["muse-wonder-1.0"]

    assert wonder.discovery_source == "provider_catalog"
    assert wonder.discovered is True
    assert wonder.probe_rates["context_window_tokens"] == 1_007_997
    assert wonder.probe_rates["max_output_tokens"] == 128_000


def test_unknown_schema_version_falls_back_to_curated(muse_home):
    path = next((muse_home / ".local/share/muse/model-catalog").glob("*.json"))
    path.write_text(json.dumps({**CACHE, "schema_version": 99}))

    assert models.probe_muse_catalog() == []
    ids = {row["model_id"] for row in models._discover_native_harness("muse")}
    assert {"muse-spark-1.2", "muse-spark-1.3"} <= ids


def test_missing_cache_falls_back_to_curated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)

    ids = {row["model_id"] for row in models._discover_native_harness("muse")}

    assert ids == {"muse-spark-1.2", "muse-spark-1.3"}


def test_builtin_catalog_has_both_spark_models():
    ids = {
        model.model_id
        for model in models.BUILTIN_MODEL_CATALOG
        if model.harness_binding == "muse"
    }

    assert {"muse-spark-1.2", "muse-spark-1.3"} <= ids


def test_muse_rates_match_published_vendor_prices():
    rates = json.loads(
        (pathlib.Path(models.__file__).parent / "model_rates.json").read_text()
    )["models"]

    expected = {
        "muse-spark-1.3": (1.25, 4.25, 0.15, 1.5625),
        "muse-spark-1.2": (1.25, 4.25, 0.15, 1.25),
        "muse-wonder-1.0": (4.0, 20.0, 0.20, 4.0),
        "muse-ember-1.1": (0.07, 0.35, 0.002, 0.07),
        "muse-ember-1.0": (0.10, 0.50, 0.004, 0.10),
    }
    for model, values in expected.items():
        rate = rates[model]
        assert tuple(rate[key] for key in ("input", "output", "cache_read", "cache_write")) == values
        assert rate["source"] == "https://dev.meta.ai/docs/pricing-rate-limits"
        assert rate["effective_date"] == "2026-12-12"


def test_muse_settings_reader_returns_configured_model(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    config = tmp_path / ".config" / "muse"
    config.mkdir(parents=True)
    (config / "settings.json").write_text(json.dumps({"model": "muse-spark-1.2"}))

    assert models._CONFIG_MODEL_READERS["muse"]() == "muse-spark-1.2"


def test_discovered_uncurated_models_have_no_invented_tier_or_rates(muse_home):
    rows = {
        row["model_id"]: row for row in models._discover_native_harness("muse")
    }
    wonder = rows["muse-wonder-1.0"]

    assert wonder["complexity_tier"] is None
    assert wonder["rate_input_per_mtok"] is None
    assert wonder["rate_output_per_mtok"] is None


def test_probe_muse_catalog_survives_malformed_cache_files(muse_home):
    directory = muse_home / ".local/share/muse/model-catalog"
    (directory / "a_list.json").write_text(json.dumps([1, 2, 3]))
    (directory / "b_rows_not_list.json").write_text(
        json.dumps({"schema_version": 3, "rows": {"model_id": "x"}})
    )
    (directory / "c_bad_rows.json").write_text(
        json.dumps(
            {
                "schema_version": 3,
                "rows": [
                    "not-a-dict",
                    None,
                    {"model_id": 42, "visibility": "visible"},
                    {"model_id": {"nested": 1}, "visibility": "visible"},
                    {"model_id": "muse-ok-1.0", "visibility": "visible"},
                ],
            }
        )
    )

    ids = {model.model_id for model in models.probe_muse_catalog()}

    assert ids == {"muse-wonder-1.0", "muse-spark-1.2", "muse-ok-1.0"}


def test_muse_settings_reader_honors_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    xdg = tmp_path / "xdg"
    (xdg / "muse").mkdir(parents=True)
    (xdg / "muse" / "settings.json").write_text(
        json.dumps({"model": "muse-spark-1.2"})
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))

    assert models._CONFIG_MODEL_READERS["muse"]() == "muse-spark-1.2"


def test_muse_settings_reader_defaults_when_xdg_config_home_unset(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    config = tmp_path / ".config" / "muse"
    config.mkdir(parents=True)
    (config / "settings.json").write_text(json.dumps({"model": "muse-spark-1.3"}))

    assert models._CONFIG_MODEL_READERS["muse"]() == "muse-spark-1.3"
