from synlynk import doctor


def test_catalog_check_flags_configured_model_missing_from_catalog():
    result = doctor._check_model_catalog_consistency(
        configured={"muse": "muse-spark-9.9"},
        catalog_ids={"muse": {"muse-spark-1.2"}},
        rate_ids={"muse-spark-1.2"},
        discovery_paths={"muse": "provider_catalog"},
    )
    assert result["status"] == "warn"
    assert "muse-spark-9.9" in result["detail"]


def test_catalog_check_reports_harness_without_discovery_path_as_curated_only():
    result = doctor._check_model_catalog_consistency(
        configured={"x": "x-1"}, catalog_ids={"x": {"x-1"}},
        rate_ids={"x-1"}, discovery_paths={"x": None},
    )
    assert "curated only" in result["detail"]


def test_catalog_check_reports_unpriced_models_without_inventing_a_rate():
    result = doctor._check_model_catalog_consistency(
        configured={"muse": "muse-wonder-1.0"},
        catalog_ids={"muse": {"muse-wonder-1.0"}}, rate_ids=set(),
        discovery_paths={"muse": "provider_catalog"},
    )
    assert "unpriced" in result["detail"]
