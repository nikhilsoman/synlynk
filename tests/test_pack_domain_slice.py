from synlynk.pack import extract_domain_context_slice
from synlynk.pack import synthesize_sub3k_context_pack


def test_extract_domain_context_slice_includes_task_guidance_and_bounds_tokens():
    graph = {
        "task_index": {
            "implement": {
                "name": "Implement",
                "description": "Deliver a scoped software change with verification.",
                "verification_command": "pytest -q",
                "tools": ["python-runtime", "pytest-runner"],
                "required_stacks": ["python_runtime"],
                "competencies": [
                    {
                        "name": "maintainable_python",
                        "description": "Keep changes small, typed, and covered by focused tests.",
                        "rules": ["Prefer existing repository patterns."],
                        "anti_patterns": ["Do not add an unnecessary dependency."],
                    }
                ],
            }
        }
    }

    result = extract_domain_context_slice(graph, "implement", "Implement pack support")

    assert "Implement pack support" in result
    assert "Deliver a scoped software change" in result
    assert "python-runtime" in result
    assert "maintainable_python" in result
    assert "Do not add an unnecessary dependency." in result
    assert len(result) // 4 <= 1500


def test_extract_domain_context_slice_fails_safe_for_missing_task():
    assert extract_domain_context_slice({}, "missing", "Anything") == ""


def test_extract_domain_context_slice_honors_hard_custom_ceiling():
    graph = {
        "task_index": {
            "implement": {
                "description": "guidance " * 1000,
                "tools": ["tool"],
            }
        }
    }

    result = extract_domain_context_slice(graph, "implement", "Task", max_tokens=40)

    assert len(result) // 4 <= 40


def test_sub3k_pack_injects_validated_domain_sidecar_slice(tmp_path):
    graph_dir = tmp_path / ".synlynk" / "graphify-out"
    graph_dir.mkdir(parents=True)
    (graph_dir / "graph.json").write_text(
        '{"nodes": [{"id": "engine.py::process_task", "label": "process_task", "file": "engine.py"}], "edges": []}',
        encoding="utf-8",
    )
    sidecar = tmp_path / ".synlynk" / "domaingraph.json"
    sidecar.write_text(
        '{"pack": {"domain": "software_generic"}, "task_index": {}}',
        encoding="utf-8",
    )

    result = synthesize_sub3k_context_pack(
        str(tmp_path), task_text="Implement process_task", max_tokens=1500
    )

    assert "### Domain Task Slice" in result
    assert "Deliver a scoped software change" in result
    assert len(result) // 4 <= 1500
