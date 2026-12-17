import json
import re
import subprocess
from pathlib import Path

WORKFLOW = Path(".github/workflows/release-pypi.yml")


def _load_workflow():
    """Parse the workflow with Ruby YAML (``on`` is a YAML 1.1 boolean)."""
    proc = subprocess.run(
        [
            "ruby",
            "-ryaml",
            "-rjson",
            "-e",
            "puts JSON.generate(YAML.load_file(ARGV[0]))",
            str(WORKFLOW),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    doc = json.loads(proc.stdout)
    trigger = doc.get("on") if "on" in doc else doc.get("true")
    assert isinstance(trigger, dict), "workflow trigger block did not parse"
    return doc, trigger


def _needs_list(job: dict) -> list[str]:
    needs = job.get("needs")
    if needs is None:
        return []
    if isinstance(needs, str):
        return [needs]
    return list(needs)


def test_release_pypi_workflow_publishes_unconditionally_behind_a_guard_job():
    """gh:#5618, gh:#5647 §4 — CI owns publish; no PYPI_PUBLISH toggle, no silent skip."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    doc, _trigger = _load_workflow()

    assert 'tags:\n      - "v*"' in workflow
    assert "types: [published]" in workflow
    assert "id-token: write" in workflow
    assert "python -m build" in workflow
    assert "twine check dist/*" in workflow
    assert "pypa/gh-action-pypi-publish@release/v1" in workflow
    assert "skip-existing: true" in workflow

    # The old gated-publish toggle must be fully gone.
    assert "PYPI_PUBLISH" not in workflow
    assert "vars.PYPI_PUBLISH" not in workflow

    # A guard job runs the standalone verification script and pypi-publish
    # depends on it, so a malformed/duplicate tag never reaches PyPI.
    assert "scripts/release_guard.py" in workflow
    assert "guard:" in workflow
    assert "guard" in _needs_list(doc["jobs"]["pypi-publish"])

    assert "gh:#5618" in workflow
    assert ".github/workflows/release-pypi.yml" in workflow


def test_release_pypi_workflow_covers_all_configured_release_events():
    _doc, trigger = _load_workflow()

    assert set(trigger.keys()) == {"release", "push", "workflow_dispatch"}
    assert trigger["release"]["types"] == ["published"]
    assert "v*" in trigger["push"]["tags"]


def test_release_pypi_workflow_requires_approval_and_marks_completion():
    doc, _trigger = _load_workflow()
    jobs = doc["jobs"]

    assert "publication-hold" not in jobs
    approval = jobs["approval-check"]
    assert "if" not in approval
    assert approval["permissions"] == {"contents": "read", "issues": "read"}

    completion = jobs["mark-complete"]
    assert completion["permissions"] == {"contents": "write"}
    assert set(_needs_list(completion)) >= {"approval-check", "pypi-publish"}

    for job, flag in ((approval, "--require-approval"), (completion, "--mark-complete")):
        steps = job["steps"]
        for step in steps:
            assert "if" not in step
            assert not step.get("continue-on-error")
        command = next(step for step in steps if "run" in step)
        assert command["run"] == f'python3 scripts/release_guard.py {flag} "${{GITHUB_REF_NAME}}"'
        assert command["env"]["GITHUB_TOKEN"] == "${{ github.token }}"

    for job_name, job in jobs.items():
        if job_name != "approval-check":
            assert "approval-check" in _needs_list(job)
        assert not job.get("continue-on-error")
        assert not re.search(r"\b(always|failure|cancelled)\s*\(", str(job.get("if") or ""))

    assert set(_needs_list(jobs["pypi-publish"])) >= {"approval-check", "guard"}


def test_release_pypi_guard_reports_pass_rejection_and_noop_outcomes():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "name: Report guard result (PASS)" in workflow
    assert "PASS: release guard accepted" in workflow
    assert "name: Report guard result (REJECTED)" in workflow
    assert "REJECTED: release guard rejected" in workflow
    assert "name: Report guard result (NO-OP/SKIPPED)" in workflow
    assert "::notice::NO-OP/SKIPPED" in workflow
    assert "NO-OP/SKIPPED: guard only runs for version tags" in workflow
