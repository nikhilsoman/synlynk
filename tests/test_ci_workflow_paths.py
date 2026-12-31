"""CI workflow path scoping and PR matrix contract for gh:#2529.

The classifier is the production rule in ``synlynk.ci_paths``. The workflow
YAML is parsed (Ruby YAML, which GitHub-hosted runners provide) so the
matrix and required jobs cannot drift away from that rule.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from synlynk.ci_paths import is_bookkeeping_only

WORKFLOW = Path(".github/workflows/test.yml")


def test_bookkeeping_classification():
    assert is_bookkeeping_only(["project-docs/devlogs/agy.md", "docs/blog/01.md"])
    assert is_bookkeeping_only(
        [
            "docs/brainstorm/session/notes.html",
            "CHANGELOG.md",
            ".gitattributes",
            ".gitignore",
            "roadmap.md",
            "todo.md",
            ".synlynk/config.json",
        ]
    )
    assert not is_bookkeeping_only(["docs/superpowers/specs/new-spec.md"])
    assert not is_bookkeeping_only(["docs/superpowers/plans/new-plan.md"])
    assert not is_bookkeeping_only(["synlynk/cli.py", "project-docs/todo.md"])
    assert not is_bookkeeping_only(["README.md"])
    assert not is_bookkeeping_only(["tests/README.md"])
    assert not is_bookkeeping_only([".github/workflows/test.yml"])
    assert not is_bookkeeping_only([])


def test_spec_plan_selection(tmp_path):
    from synlynk.ci_paths import select_test_paths

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_spec.py").write_text('Path("docs/superpowers/specs/example.md")')
    (tests / "test_plan.py").write_text('root / "docs" / "superpowers" / "plans"')
    (tests / "test_other.py").write_text('Path("docs/other.md")')
    spec = "docs/superpowers/specs/example.md"
    plan = "docs/superpowers/plans/example.md"
    assert select_test_paths([spec, plan], tmp_path) == [
        "tests/test_plan.py", "tests/test_spec.py",
    ]
    for changed in ([], [spec, "README.md"], [plan, "synlynk/cli.py"],
                    ["docs/superpowers/README.md"]):
        assert select_test_paths(changed, tmp_path) == ["tests/"]
    assert select_test_paths([spec], tmp_path / "missing") == ["tests/"]


def test_spec_plan_selection_covers_repository_consumers():
    from synlynk.ci_paths import select_test_paths

    paths = select_test_paths(["docs/superpowers/specs/example.md"])
    assert {
        "tests/test_docgraph.py",
        "tests/test_roadmap_studio.py",
        "tests/test_governs_fsm.py",
        "tests/test_v0_20_0_milestone_spec.py",
    } <= set(paths)
    assert "tests/test_ci_workflow_paths.py" in paths
    assert "tests/test_cli_cold_start.py" not in paths


def _load_workflow():
    """Parse the workflow with a real YAML loader. ``on`` is a YAML 1.1 bool."""
    proc = subprocess.run(
        [
            "ruby",
            "-ryaml",
            "-rjson",
            "-e",
            "puts JSON.generate(YAML.safe_load(File.read(ARGV[0]), aliases: true))",
            str(WORKFLOW),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    doc = json.loads(proc.stdout)
    trigger = doc.get("on") or doc.get("true")
    assert isinstance(trigger, dict), "workflow trigger block did not parse"
    return doc, trigger


def test_workflow_yaml_parses_and_scopes_the_pr_matrix(monkeypatch):
    text = WORKFLOW.read_text(encoding="utf-8")
    doc, trigger = _load_workflow()

    assert trigger["push"]["branches"] == ["main", "unstable"]
    assert "v*" in trigger["push"]["tags"]
    assert trigger["pull_request"]["branches"] == ["main", "unstable", "epic/**"]
    assert "workflow_dispatch" in trigger
    # A trigger-level paths-ignore skips qa-gate and leaves required checks
    # stuck on Expected (gh:#2505). Exemption is in-job instead.
    assert "paths-ignore" not in trigger.get("pull_request", {})
    assert "paths" not in trigger.get("pull_request", {})

    jobs = doc["jobs"]
    assert "qa-gate" in jobs
    assert "release-docs" in jobs
    assert "pull_request" in jobs["qa-gate"]["if"]
    assert "workflow_dispatch" in jobs["qa-gate"]["if"]
    assert "pull_request" in jobs["release-docs"]["if"]
    assert "workflow_dispatch" in jobs["release-docs"]["if"]
    assert "refs/tags/v" in jobs["release-docs"]["if"]

    # Job-level if runs before matrix expansion. matrix.* there is an
    # unrecognized named-value and GitHub refuses to parse the workflow.
    for job_name, job in jobs.items():
        assert "matrix." not in str(job.get("if") or ""), job_name

    # Only pull_request narrows the matrix. Push (main, unstable, version
    # tags) and workflow_dispatch keep every leg. The choice is made in
    # matrix-plan, before the test job exists, so the job if never reads matrix.
    plan = jobs["matrix-plan"]
    script = "\n".join(
        step.get("run", "") for step in plan["steps"] if isinstance(step, dict)
    )
    compact = "".join(script.split())
    assert "pull_request" in script
    # Branch protection requires both Linux checks: test (3.10) and test (3.12).
    # macOS legs are not required and stay off pull_request events.
    assert '{"os":["ubuntu-latest"],"python-version":["3.10","3.12"]}' in compact
    assert '{"os":["ubuntu-latest"],"python-version":["3.12"]}' not in compact
    assert (
        '{"os":["ubuntu-latest","macos-latest"],"python-version":["3.10","3.12"],'
        '"exclude":[{"os":"macos-latest","python-version":"3.10"}]}'
        in compact
    )
    assert '"exclude":[{"os":"macos-latest","python-version":"3.10"}]' in compact

    test_job = jobs["test"]
    needs = test_job["needs"]
    assert needs == "matrix-plan" or needs == ["matrix-plan"]
    assert test_job["strategy"]["matrix"] == "${{ fromJson(needs.matrix-plan.outputs.matrix) }}"
    assert "format('test ({0})', matrix.python-version)" in text
    assert "is_bookkeeping_only" in text
    assert "bookkeeping_only" in text
    steps = test_job["steps"]
    assert "select_test_paths(changed)" in next(s["run"] for s in steps if s.get("id") == "diff")
    run_tests = next(s for s in steps if s.get("name") == "Run tests")
    assert run_tests["env"]["TEST_PATHS"] == "${{ steps.diff.outputs.test_paths }}"
    calls = []
    monkeypatch.setenv("TEST_PATHS", '["tests/test_ci_workflow_paths.py", "tests/test_viz_roles.py"]')
    monkeypatch.delenv("CI_TEST_SUITE", raising=False)
    monkeypatch.setattr(subprocess, "run", lambda args, *, check: calls.append(args))
    script = run_tests["run"].splitlines()
    exec("\n".join(script[1:-1]), {})
    assert [
        (args[1:5], args[args.index("--dist") + 1])
        for args in calls
    ] == [
        (["-m", "pytest", "-q", "tests/test_ci_workflow_paths.py"], "load"),
        (["-m", "pytest", "-q", "tests/test_viz_roles.py"], "loadfile"),
    ]
    assert "grep -qvE '^(docs/|project-docs/|.*\\.md$)'" not in text


def test_slow_suite_runs_in_parallel_and_blocks_qa_on_failure():
    doc, _ = _load_workflow()
    jobs = doc["jobs"]
    slow = jobs["test-slow"]
    assert slow["needs"] == jobs["test"]["needs"]
    assert slow["strategy"] == jobs["test"]["strategy"]
    assert slow["env"]["CI_TEST_SUITE"] == "slow"
    assert slow["steps"][-1] == next(
        step for step in jobs["test"]["steps"] if step.get("name") == "Run tests"
    )
    assert "test-slow" in jobs["qa-gate"]["needs"]
    assert "always()" in jobs["qa-gate"]["if"]
    assert "needs.test-slow.result" in jobs["qa-gate"]["steps"][0]["env"]["SLOW_RESULT"]
