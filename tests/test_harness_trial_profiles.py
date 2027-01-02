"""Tests for versioned headless harness capability trial profiles (gh:#6499 Task 1)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from synlynk.harness_trial_profiles import (
    HARNESS_NAMES,
    InstalledHarness,
    ProfileValidationError,
    ProfileVerification,
    TrialProfile,
    UnverifiedCombinationError,
    UnverifiedProfileError,
    load_profile,
    public_summary,
    resolve_execution_argv,
    verify_profile,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PROFILES_DIR = REPO_ROOT / ".synlynk" / "harness-capabilities"
EXPECTED_HARNESSES = ("claude", "codex", "agy", "grok", "muse")


def _installed_for(profile: TrialProfile, *, version: str = "1.0.0") -> InstalledHarness:
    """Build a matching offline InstalledHarness fixture from a TrialProfile."""
    refs: dict[str, str] = {}

    def _collect(obj: object) -> None:
        if isinstance(obj, str) and obj.startswith("ref:"):
            if obj == profile.harness_version.get("version_ref"):
                refs[obj] = version
            else:
                refs[obj] = f"resolved::{obj}"
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if not str(k).startswith("optional_"):
                    _collect(v)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _collect(item)

    _collect(profile.raw_data)

    flags: set[str] = set()
    for token in profile.argv_template:
        if token.startswith("-") and token != "-" and not token.startswith("{"):
            flags.add(token.split("=", 1)[0])
    for key in ("read_only_flags", "workspace_write_flags", "gh_write_flags"):
        for token in profile.sandbox_approval.get(key, ()):
            if str(token).startswith("-") and token != "-":
                flags.add(str(token).split("=", 1)[0])
    for combo in profile.combinations:
        if combo.verified:
            for token in combo.flags:
                if token.startswith("-") and token != "-":
                    flags.add(token.split("=", 1)[0])

    routes = set(profile.instruction_loading.get("supported_routes", ["instruction_file"]))

    return InstalledHarness(
        harness=profile.harness,
        installed_version=version,
        available_flags=frozenset(flags),
        resolved_references=refs,
        supported_loading_routes=frozenset(routes),
    )


def test_five_profiles_load_with_distinct_ids_and_stable_digests():
    assert HARNESS_NAMES == EXPECTED_HARNESSES
    profiles: list[TrialProfile] = []
    for name in EXPECTED_HARNESSES:
        path = PROFILES_DIR / f"{name}.json"
        assert path.is_file(), f"missing profile {path}"
        profile = load_profile(path)
        reloaded = load_profile(path)
        assert profile.harness == name
        assert profile.revision_digest == reloaded.revision_digest
        assert re.fullmatch(r"[0-9a-f]{64}", profile.revision_digest)
        assert isinstance(profile.argv_template, tuple) and len(profile.argv_template) >= 2
        assert len(profile.known_failure_modes) >= 1
        assert any(not combo.verified for combo in profile.combinations)
        profiles.append(profile)

    ids = {p.profile_id for p in profiles}
    digests = {p.revision_digest for p in profiles}
    assert len(ids) == 5
    assert len(digests) == 5


def test_committed_profiles_omit_machine_local_values_models_and_credentials():
    forbidden_patterns = (
        re.compile(r"/Users/"),
        re.compile(r"/opt/homebrew/"),
        re.compile(r"claude-(?:sonnet|opus|haiku|fable)-"),
        re.compile(r"gpt-\d"),
        re.compile(r"gemini-\d"),
        re.compile(r"grok-4\.\d"),
        re.compile(r"muse-spark"),
        re.compile(r"\bsk-[A-Za-z0-9]{16,}"),
    )
    for name in EXPECTED_HARNESSES:
        raw_text = (PROFILES_DIR / f"{name}.json").read_text(encoding="utf-8")
        for pat in forbidden_patterns:
            assert not pat.search(raw_text), f"forbidden literal {pat.pattern} in {name}.json"
        profile = load_profile(PROFILES_DIR / f"{name}.json")
        assert str(profile.harness_version["version_ref"]).startswith("ref:")
        assert str(profile.model_version["model_ref"]).startswith("ref:")
        assert str(profile.argv_template[0]).startswith("ref:")


@pytest.mark.parametrize(
    "missing_field",
    [
        "profile_id",
        "harness",
        "harness_version",
        "model_version",
        "argv_template",
        "instruction_loading",
        "skill_loading",
        "sandbox_approval",
        "mcp_api_setup",
        "role_repo_requirements",
        "known_failure_modes",
    ],
)
def test_load_profile_rejects_missing_required_fields(tmp_path: Path, missing_field: str):
    base = json.loads((PROFILES_DIR / "claude.json").read_text(encoding="utf-8"))
    del base[missing_field]
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(base), encoding="utf-8")

    with pytest.raises(ProfileValidationError) as exc_info:
        load_profile(broken)
    assert missing_field in str(exc_info.value)


def test_verify_profile_fails_on_unresolved_references():
    profile = load_profile(PROFILES_DIR / "codex.json")
    installed = _installed_for(profile)
    incomplete_refs = dict(installed.resolved_references)
    model_ref = str(profile.model_version["model_ref"])
    del incomplete_refs[model_ref]

    installed_missing = InstalledHarness(
        harness=installed.harness,
        installed_version=installed.installed_version,
        available_flags=installed.available_flags,
        resolved_references=incomplete_refs,
        supported_loading_routes=installed.supported_loading_routes,
    )
    verification = verify_profile(profile, installed_missing)
    assert verification.valid is False
    assert model_ref in verification.unresolved_references


def test_verify_profile_detects_installed_version_drift():
    profile = load_profile(PROFILES_DIR / "agy.json")
    installed = _installed_for(profile, version="2.0.0")
    drifted = InstalledHarness(
        harness=installed.harness,
        installed_version="2.1.0",
        available_flags=installed.available_flags,
        resolved_references=installed.resolved_references,
        supported_loading_routes=installed.supported_loading_routes,
    )

    verification = verify_profile(profile, drifted)
    assert verification.valid is False
    assert verification.drift_detected is True
    assert any("drift" in reason.lower() for reason in verification.reasons)


def test_public_summary_redacts_drift_diagnostics_and_keeps_restricted_evidence():
    profile = load_profile(PROFILES_DIR / "agy.json")
    expected_marker = "SYNTHETIC_EXPECTED_VERSION_MARKER_9911"
    probe_marker = "SYNTHETIC_PROBE_OUTPUT_MARKER_8822 /Users/secret/bin"

    installed = _installed_for(profile, version=expected_marker)
    drifted = InstalledHarness(
        harness=installed.harness,
        installed_version=probe_marker,
        available_flags=installed.available_flags,
        resolved_references=installed.resolved_references,
        supported_loading_routes=installed.supported_loading_routes,
    )

    verification = verify_profile(profile, drifted)
    assert verification.valid is False
    assert verification.drift_detected is True
    assert verification.reasons == ("installed_version_drift",)

    assert verification.restricted_evidence is not None
    evidence_json = json.dumps(verification.restricted_evidence)
    assert expected_marker in evidence_json
    assert probe_marker in evidence_json

    summary = public_summary(profile, verification)
    summary_json = json.dumps(summary)
    assert summary["reasons"] == ["installed_version_drift"]
    assert expected_marker not in summary_json
    assert probe_marker not in summary_json

    # Defense-in-depth: public_summary must not copy arbitrary raw reasons verbatim.
    raw_verification = ProfileVerification(
        valid=False,
        profile_id=profile.profile_id,
        revision_digest=profile.revision_digest,
        harness=profile.harness,
        drift_detected=True,
        reasons=(f"installed version drift: expected '{expected_marker}', got '{probe_marker}'",),
    )
    sanitized_summary = public_summary(profile, raw_verification)
    sanitized_json = json.dumps(sanitized_summary)
    assert sanitized_summary["reasons"] == ["installed_version_drift"]
    assert expected_marker not in sanitized_json
    assert probe_marker not in sanitized_json


def test_verify_profile_rejects_unverified_and_invalid_flags():
    profile = load_profile(PROFILES_DIR / "grok.json")
    installed = _installed_for(profile)

    missing_flag = InstalledHarness(
        harness=installed.harness,
        installed_version=installed.installed_version,
        available_flags=frozenset(f for f in installed.available_flags if f != "--sandbox"),
        resolved_references=installed.resolved_references,
        supported_loading_routes=installed.supported_loading_routes,
    )
    v_missing = verify_profile(profile, missing_flag)
    assert v_missing.valid is False
    assert "--sandbox" in v_missing.unverified_flags

    unsupported_flag = InstalledHarness(
        harness=installed.harness,
        installed_version=installed.installed_version,
        available_flags=installed.available_flags,
        resolved_references=installed.resolved_references,
        unsupported_flags=frozenset({"--always-approve"}),
        supported_loading_routes=installed.supported_loading_routes,
    )
    v_unsupported = verify_profile(profile, unsupported_flag)
    assert v_unsupported.valid is False
    assert "--always-approve" in v_unsupported.invalid_flags_used


def test_all_five_profiles_verify_and_block_unverified_combinations():
    for name in EXPECTED_HARNESSES:
        profile = load_profile(PROFILES_DIR / f"{name}.json")
        installed = _installed_for(profile, version="1.2.3")
        verification = verify_profile(profile, installed)

        assert isinstance(verification, ProfileVerification)
        assert verification.valid is True, f"{name} failed verification: {verification.reasons}"
        assert verification.drift_detected is False
        assert len(verification.executable_combinations) >= 1
        assert len(verification.blocked_combinations) >= 1

        blocked_id = verification.blocked_combinations[0]
        with pytest.raises(UnverifiedCombinationError):
            resolve_execution_argv(profile, verification, blocked_id, installed)

        exec_id = verification.executable_combinations[0]
        argv = resolve_execution_argv(
            profile,
            verification,
            exec_id,
            installed,
            extra_vars={"prompt": "run fixture"},
        )
        assert isinstance(argv, tuple) and len(argv) >= 2
        assert not any(tok.startswith("ref:") for tok in argv)

        assert verification.restricted_evidence is not None
        assert verification.restricted_evidence["resolved_harness_version"] == "1.2.3"
        assert verification.restricted_evidence["resolved_model_id"] == installed.resolved_references[
            profile.model_version["model_ref"]
        ]

        summary = public_summary(profile, verification)
        assert "restricted_evidence" not in summary
        assert summary["profile_id"] == profile.profile_id
        assert summary["revision_digest"] == profile.revision_digest
        assert "1.2.3" not in json.dumps(summary)
        assert "resolved::" not in json.dumps(summary)


def test_resolve_execution_argv_blocks_failed_profile_verification():
    profile = load_profile(PROFILES_DIR / "muse.json")
    installed = _installed_for(profile, version="1.0.0")
    drifted = InstalledHarness(
        harness="muse",
        installed_version="9.9.9",
        available_flags=installed.available_flags,
        resolved_references=installed.resolved_references,
        supported_loading_routes=installed.supported_loading_routes,
    )
    verification = verify_profile(profile, drifted)
    assert verification.valid is False

    exec_id = next(c.combination_id for c in profile.combinations if c.verified)
    with pytest.raises(UnverifiedProfileError):
        resolve_execution_argv(profile, verification, exec_id, drifted)


def test_resolve_execution_argv_rejects_snapshot_drift_after_verification():
    profile = load_profile(PROFILES_DIR / "codex.json")
    installed_v1 = _installed_for(profile, version="1.0.0")
    verification = verify_profile(profile, installed_v1)
    assert verification.valid is True

    exec_id = verification.executable_combinations[0]
    argv = resolve_execution_argv(
        profile, verification, exec_id, installed_v1, extra_vars={"prompt": "ok"}
    )
    assert isinstance(argv, tuple) and len(argv) >= 2

    # Different installed_version with cached verification must be rejected.
    drifted_v2 = InstalledHarness(
        harness=installed_v1.harness,
        installed_version="2.0.0",
        available_flags=installed_v1.available_flags,
        resolved_references=installed_v1.resolved_references,
        supported_loading_routes=installed_v1.supported_loading_routes,
    )
    with pytest.raises(UnverifiedProfileError):
        resolve_execution_argv(profile, verification, exec_id, drifted_v2)

    # Even if version_ref matches the new version, cached verification is bound to v1 snapshot.
    retargeted_v2 = _installed_for(profile, version="2.0.0")
    with pytest.raises(UnverifiedProfileError):
        resolve_execution_argv(profile, verification, exec_id, retargeted_v2)

    # Dropping binary availability or flags after verification must also fail closed.
    unavailable_v1 = InstalledHarness(
        harness=installed_v1.harness,
        installed_version=installed_v1.installed_version,
        available_flags=installed_v1.available_flags,
        resolved_references=installed_v1.resolved_references,
        binary_available=False,
        supported_loading_routes=installed_v1.supported_loading_routes,
    )
    with pytest.raises(UnverifiedProfileError):
        resolve_execution_argv(profile, verification, exec_id, unavailable_v1)


def test_load_profile_requires_references_and_updates_digest_on_change(tmp_path: Path):
    base = json.loads((PROFILES_DIR / "claude.json").read_text(encoding="utf-8"))
    original_path = tmp_path / "orig.json"
    original_path.write_text(json.dumps(base), encoding="utf-8")
    orig_profile = load_profile(original_path)

    mutated = dict(base)
    mutated["known_failure_modes"] = list(base["known_failure_modes"]) + ["custom_failure"]
    mutated_path = tmp_path / "mutated.json"
    mutated_path.write_text(json.dumps(mutated), encoding="utf-8")
    mutated_profile = load_profile(mutated_path)
    assert orig_profile.revision_digest != mutated_profile.revision_digest

    literal_model = dict(base)
    literal_model["model_version"] = dict(base["model_version"], model_ref="literal-model-id")
    literal_path = tmp_path / "literal.json"
    literal_path.write_text(json.dumps(literal_model), encoding="utf-8")
    with pytest.raises(ProfileValidationError):
        load_profile(literal_path)


def test_verify_profile_blocks_unsupported_loading_route(tmp_path: Path):
    profile = load_profile(PROFILES_DIR / "claude.json")
    base = json.loads((PROFILES_DIR / "claude.json").read_text(encoding="utf-8"))
    base["combinations"].append(
        {
            "combination_id": "claude-native-skill-headless",
            "task_type": "implement",
            "loading_route": "native_skill",
            "session_mode": "headless",
            "verified": True,
            "flags": ["--allowedTools", "Edit,Read"],
        }
    )
    installed = _installed_for(profile)
    # Only instruction_file is supported by this InstalledHarness snapshot
    restricted = InstalledHarness(
        harness=installed.harness,
        installed_version=installed.installed_version,
        available_flags=installed.available_flags,
        resolved_references=installed.resolved_references,
        supported_loading_routes=frozenset({"instruction_file"}),
    )
    temp_path = tmp_path / "extended.json"
    temp_path.write_text(json.dumps(base), encoding="utf-8")
    extended = load_profile(temp_path)
    verification = verify_profile(extended, restricted)
    assert "claude-native-skill-headless" in verification.blocked_combinations
    with pytest.raises(UnverifiedCombinationError):
        resolve_execution_argv(
            extended, verification, "claude-native-skill-headless", restricted
        )
