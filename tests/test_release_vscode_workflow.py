import json
import re
import subprocess
from pathlib import Path


WORKFLOW = Path(".github/workflows/release-vscode.yml")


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


def test_vscode_publish_installs_without_a_lockfile_and_reads_the_local_manifest():
    """gh:#2648 — npm ci has no lockfile, and the dependency check must use the step directory."""
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert 'tags:\n      - "v*"' in workflow
    assert "types: [published]" in workflow
    assert "run: npm ci" not in workflow
    assert "npm ci ||" not in workflow
    assert "run: npm install" in workflow
    assert "working-directory: clients/vscode" in workflow
    assert "require('./package.json')" in workflow
    assert "require('./clients/vscode/package.json')" not in workflow
    assert "gh:#2648" in workflow
    assert "Object.keys(pkg.dependencies || {}).length" in workflow


def test_release_vscode_workflow_covers_all_configured_release_events():
    _doc, trigger = _load_workflow()

    assert set(trigger.keys()) == {"release", "push", "workflow_dispatch"}
    assert trigger["release"]["types"] == ["published"]
    assert "v*" in trigger["push"]["tags"]


def test_release_vscode_workflow_requires_approval_and_marks_completion():
    doc, _trigger = _load_workflow()
    jobs = doc["jobs"]

    assert "publication-hold" not in jobs
    approval = jobs["approval-check"]
    assert "if" not in approval
    assert approval["permissions"] == {"contents": "read", "issues": "read"}

    completion = jobs["mark-complete"]
    assert completion["permissions"] == {"contents": "write"}
    assert set(_needs_list(completion)) >= {"approval-check", "publish"}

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

    publish_steps = "\n".join(
        str(step.get("run") or step.get("uses") or "")
        for step in jobs["publish"]["steps"]
        if isinstance(step, dict)
    )
    assert "vsce publish" in publish_steps
    assert "ovsx publish" in publish_steps
    assert "actions/upload-artifact@v4" in publish_steps
