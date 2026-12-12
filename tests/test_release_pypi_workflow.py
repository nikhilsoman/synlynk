import json
import subprocess
from pathlib import Path

WORKFLOW = Path(".github/workflows/release-pypi.yml")
HOLD_MESSAGE = "Release publication disabled pending gh:#5706"


def _load_workflow():
    proc = subprocess.run(["ruby", "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.load_file(ARGV[0]))", str(WORKFLOW)], check=True, capture_output=True, text=True)
    doc = json.loads(proc.stdout)
    trigger = doc.get("on") if "on" in doc else doc.get("true")
    assert isinstance(trigger, dict)
    return doc, trigger


def _needs_list(job: dict) -> list[str]:
    needs = job.get("needs")
    return [] if needs is None else [needs] if isinstance(needs, str) else list(needs)


def test_release_pypi_workflow_publishes_unconditionally_behind_a_guard_job():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    doc, _trigger = _load_workflow()
    assert 'tags:\n      - "v*"' in workflow
    assert "types: [published]" in workflow
    assert "id-token: write" in workflow
    assert "python -m build" in workflow
    assert "twine check dist/*" in workflow
    assert "pypa/gh-action-pypi-publish@release/v1" in workflow
    assert "skip-existing: true" in workflow
    assert "PYPI_PUBLISH" not in workflow
    assert "vars.PYPI_PUBLISH" not in workflow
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
    hold = jobs["publication-hold"]
    assert "if" not in hold and not hold.get("continue-on-error")
    steps = hold.get("steps") or []
    assert steps
    for step in steps:
        assert "if" not in step and not step.get("continue-on-error")
    hold_scripts = [step["run"] for step in steps if isinstance(step, dict) and "run" in step]
    assert any(HOLD_MESSAGE in script for script in hold_scripts)
    proc = subprocess.run(["bash", "-c", "\n".join(hold_scripts)], capture_output=True, text=True, check=False)
    assert proc.returncode != 0
    assert HOLD_MESSAGE in (proc.stdout + proc.stderr)
    for job_name, job in jobs.items():
        if job_name == "publication-hold":
            continue
        assert "publication-hold" in _needs_list(job)
        assert not job.get("continue-on-error")
        job_if = str(job.get("if") or "")
        for bypass_fn in ("always(", "failure(", "cancelled("):
            assert bypass_fn not in job_if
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
