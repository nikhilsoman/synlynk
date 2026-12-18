import json

from synlynk.domain_pack_loader import (
    load_builtin_pack,
    load_domain_pack,
    load_workspace_pack,
)


def test_builtin_mobile_applications_pack_is_valid_and_contains_reference_workflow():
    pack = load_builtin_pack("mobile_applications")

    assert pack is not None
    assert pack.domain == "mobile_applications"
    assert "android_kotlin" in pack.stacks
    assert "compose_state_hoisting" in {
        competency.name for competency in pack.stacks["android_kotlin"].competencies
    }
    workflow = pack.functions["client_engineering"].workflows["feature_screen_delivery"]
    assert workflow.tasks["ui_layout_implementation"].verification_command == "./gradlew test"
    assert workflow.tasks["instrumented_acceptance_test"].verification_command == (
        "./gradlew connectedAndroidTest"
    )


def test_workspace_pack_overrides_builtin_pack(tmp_path):
    pack_path = tmp_path / ".synlynk" / "packs" / "mobile_applications.json"
    pack_path.parent.mkdir(parents=True)
    raw = load_builtin_pack("mobile_applications").to_dict()
    raw["version"] = "9.9.9"
    pack_path.write_text(json.dumps(raw), encoding="utf-8")

    pack = load_domain_pack("mobile_applications", workspace_root=str(tmp_path))

    assert pack.version == "9.9.9"
    assert load_workspace_pack(str(tmp_path), "mobile_applications").version == "9.9.9"


def test_cached_pack_is_used_when_workspace_override_is_absent(tmp_path, monkeypatch):
    cache_path = tmp_path / ".synlynk" / "cache" / "packs" / "mobile_applications.json"
    cache_path.parent.mkdir(parents=True)
    raw = load_builtin_pack("mobile_applications").to_dict()
    raw["version"] = "8.8.8"
    cache_path.write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))

    pack = load_domain_pack("mobile_applications", workspace_root=str(tmp_path / "workspace"))

    assert pack.version == "8.8.8"


def test_invalid_workspace_pack_falls_back_to_builtin(tmp_path):
    pack_path = tmp_path / ".synlynk" / "packs" / "mobile_applications.json"
    pack_path.parent.mkdir(parents=True)
    pack_path.write_text(json.dumps({"schema_version": "1.0"}), encoding="utf-8")

    pack = load_domain_pack("mobile_applications", workspace_root=str(tmp_path))

    assert pack.version == load_builtin_pack("mobile_applications").version


def test_unknown_pack_returns_none(tmp_path):
    assert load_domain_pack("does_not_exist", workspace_root=str(tmp_path)) is None


def test_mobile_applications_has_ios_qa_test_task():
    pack = load_builtin_pack("mobile_applications")
    workflow = pack.functions["client_engineering"].workflows["feature_screen_delivery"]
    ios_qa_tasks = [
        task for task in workflow.tasks.values()
        if task.default_role == "qa" and "ios_swift" in task.required_stacks
    ]
    assert ios_qa_tasks, "Expected at least one QA test task requiring ios_swift"
    assert any("xcodebuild" in task.verification_command for task in ios_qa_tasks)


def test_mobile_applications_main_dispatcher_antipattern_not_in_state_hoisting():
    pack = load_builtin_pack("mobile_applications")
    competencies = {c.name: c for c in pack.stacks["android_kotlin"].competencies}
    hoisting = competencies["compose_state_hoisting"]
    misfiled = "Blocking the main dispatcher with synchronous work."
    assert misfiled not in hoisting.anti_patterns
    other_antipatterns = [
        ap
        for name, comp in competencies.items()
        if name != "compose_state_hoisting"
        for ap in comp.anti_patterns
    ]
    assert misfiled in other_antipatterns


def test_mobile_applications_ios_tasks_do_not_use_gradlew():
    pack = load_builtin_pack("mobile_applications")
    ios_tasks = [
        (fn_name, wf_name, task_name, task)
        for fn_name, fn in pack.functions.items()
        for wf_name, wf in fn.workflows.items()
        for task_name, task in wf.tasks.items()
        if "ios_swift" in task.required_stacks
    ]
    assert ios_tasks, "Expected at least one task requiring ios_swift"
    for fn_name, wf_name, task_name, task in ios_tasks:
        assert "gradlew" not in task.verification_command, (
            f"{fn_name}.{wf_name}.{task_name} requires ios_swift "
            f"but uses gradlew: {task.verification_command!r}"
        )


def test_mobile_applications_has_per_stack_ui_layout_tasks():
    pack = load_builtin_pack("mobile_applications")
    workflow = pack.functions["client_engineering"].workflows["feature_screen_delivery"]

    android_task = workflow.tasks["ui_layout_implementation"]
    assert android_task.required_stacks == ["android_kotlin"]
    assert android_task.verification_command == "./gradlew test"

    ios_task = workflow.tasks["ios_ui_layout_implementation"]
    assert ios_task.default_role == "implement"
    assert ios_task.required_stacks == ["ios_swift"]
    assert ios_task.verification_command == "xcodebuild test"

