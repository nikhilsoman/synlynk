from pathlib import Path

WORKFLOW = Path(".github/workflows/release-pypi.yml")


def test_release_pypi_workflow_publishes_unconditionally_behind_a_guard_job():
    """gh:#5618, gh:#5647 §4 — CI owns publish; no PYPI_PUBLISH toggle, no silent skip."""
    workflow = WORKFLOW.read_text(encoding="utf-8")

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
    assert "needs: guard" in workflow

    assert "gh:#5618" in workflow
    assert ".github/workflows/release-pypi.yml" in workflow
