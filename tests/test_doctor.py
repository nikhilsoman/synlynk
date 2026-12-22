def test_hc_version_current_uses_max_semver_resolver(monkeypatch):
    import importlib

    import synlynk.doctor as doctor_mod

    # `import synlynk.upgrade` binds the package's upgrade() function, not the
    # module. The health check imports the resolver from the real module.
    upgrade_mod = importlib.import_module("synlynk.upgrade")

    monkeypatch.setattr(upgrade_mod, "resolve_max_semver_release_tag", lambda timeout=5: "0.40.0")
    check = doctor_mod._hc_version_current()
    assert check.status in ("ok", "warn")
    assert "0.40.0" in check.message
