import json
import subprocess
from pathlib import Path


WORKFLOW = Path(".github/workflows/release-vscode.yml")
HOLD_MESSAGE = "Release publication disabled pending gh:#5706"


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


def test_release_vscode_workflow_publication_hold_blocks_every_event_and_job():
    doc, _trigger = _load_workflow()
    jobs = doc["jobs"]

    assert "publication-hold" in jobs
    hold = jobs["publication-hold"]
    assert "if" not in hold
    assert not hold.get("continue-on-error")

    steps = hold.get("steps") or []
    assert steps, "publication-hold must define at least one failing step"
    for step in steps:
        assert "if" not in step
        assert not step.get("continue-on-error")

    hold_scripts = [step["run"] for step in steps if isinstance(step, dict) and "run" in step]
    assert any(HOLD_MESSAGE in script for script in hold_scripts)
    combined_script = "\n".join(hold_scripts)
    proc = subprocess.run(
        ["bash", "-c", combined_script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert HOLD_MESSAGE in (proc.stdout + proc.stderr)

    for job_name, job in jobs.items():
        if job_name == "publication-hold":
            continue
        assert "publication-hold" in _needs_list(job), f"{job_name} must depend on publication-hold"
        assert not job.get("continue-on-error"), f"{job_name} must not set continue-on-error"
        job_if = str(job.get("if") or "")
        for bypass_fn in ("always(", "failure(", "cancelled("):
            assert bypass_fn not in job_if, f"{job_name} must not bypass publication-hold via {bypass_fn}"

    publish_steps = "\n".join(
        str(step.get("run") or step.get("uses") or "")
        for step in jobs["publish"]["steps"]
        if isinstance(step, dict)
    )
    assert "vsce publish" in publish_steps
    assert "ovsx publish" in publish_steps
    assert "actions/upload-artifact@v4" in publish_steps
