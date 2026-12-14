import json
import subprocess
from pathlib import Path

WORKFLOW = Path(".github/workflows/release-pypi.yml")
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


def test_release_pypi_workflow_publication_hold_blocks_every_event_and_job():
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

    assert set(_needs_list(jobs["pypi-publish"])) >= {"publication-hold", "guard"}


def test_release_pypi_guard_reports_pass_rejection_and_noop_outcomes():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "name: Report guard result (PASS)" in workflow
    assert "PASS: release guard accepted" in workflow
    assert "name: Report guard result (REJECTED)" in workflow
    assert "REJECTED: release guard rejected" in workflow
    assert "name: Report guard result (NO-OP/SKIPPED)" in workflow
    assert "::notice::NO-OP/SKIPPED" in workflow
    assert "NO-OP/SKIPPED: guard only runs for version tags" in workflow
