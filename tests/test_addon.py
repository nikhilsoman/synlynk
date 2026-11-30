import pytest
from synlynk.addon import (
    get_addon_manifest,
    is_addon_compatible,
    list_available_addons,
    install_addon_bundle,
)


def test_list_addons_contains_core_bundles():
    addons = list_available_addons()
    assert "bundle:quality" in addons
    assert "bundle:security" in addons
    assert "bundle:observability" in addons


def test_install_unknown_addon_fails():
    with pytest.raises(ValueError, match="Unknown add-on bundle"):
        install_addon_bundle("bundle:nonexistent")


def test_addon_manifest_declares_version_compatibility_and_skills():
    manifest = get_addon_manifest("bundle:observability")

    assert manifest["version"]
    assert manifest["min_core_version"]
    assert "graphify-symbol-navigator" in manifest["skills"]
    assert is_addon_compatible("bundle:observability", "0.40.0") is True
    assert is_addon_compatible("bundle:observability", "0.1.0") is False


def test_addon_manifest_is_a_copy():
    manifest = get_addon_manifest("bundle:quality")
    manifest["skills"].append("test-only")

    assert "test-only" not in get_addon_manifest("bundle:quality")["skills"]
