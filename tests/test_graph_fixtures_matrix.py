import json
import multiprocessing
from unittest.mock import patch

import pytest

from synlynk.graph_generation import current_generation
from synlynk.graph_status import GraphStatus, evaluate_graph
from tests.graphify_fixture import (
    FILES,
    git,
    make_fixture_repo,
    requires_real_graphify,
    run_real_extract,
)

pytestmark = [
    requires_real_graphify,
    pytest.mark.usefixtures("no_stub_graphify_extract"),
]


def _run_real_extract_safe(repo):
    from synlynk.scan import _run_graphify_extract

    try:
        return _run_graphify_extract(str(repo))
    except Exception:
        return False


def _run_extract_with_entry_probe(repo, entered, release, result):
    from synlynk import scan

    real_extract = scan._extract_and_publish_locked

    def probed_extract(repo_root, version):
        entered.send("entered")
        if not release.wait(10):
            raise TimeoutError("test did not release extraction")
        return real_extract(repo_root, version)

    with patch.object(scan, "_extract_and_publish_locked", probed_extract):
        result.send(_run_real_extract_safe(repo))


def test_add_edit_delete_rename_keep_status_current(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    (repo / "pkg" / "new.py").write_text("def z():\n    return 0\n")
    (repo / "pkg" / "m.py").write_text("def b():\n    return 9\n")
    (repo / "pkg" / "n.py").rename(repo / "pkg" / "renamed.py")
    (repo / "tests" / "test_m.py").unlink()
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "churn")
    run_real_extract(repo)
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.CURRENT


def test_gitignored_and_excluded_paths_are_reported_not_scanned(tmp_path):
    files = dict(FILES, **{"website/x.js": "function x(){}\n"})
    repo = make_fixture_repo(tmp_path, files)
    run_real_extract(repo)
    gen = current_generation(str(repo))
    manifest_path = repo / ".synlynk" / "graph" / "generations" / gen / "generation.json"
    manifest = json.loads(manifest_path.read_text())
    assert "website/x.js" not in manifest["files"]
    assert manifest["exclude_rules"]["path_prefixes"]


def test_failed_extraction_leaves_prior_generation_published(tmp_path):
    repo = make_fixture_repo(tmp_path)
    run_real_extract(repo)
    before = current_generation(str(repo))
    (repo / "pkg" / "m.py").write_text("def b():\n    return 3\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "edit")
    from synlynk.scan import _run_graphify_extract

    with patch("synlynk.scan._extract_and_publish_locked", side_effect=RuntimeError("boom")):
        assert _run_graphify_extract(str(repo)) is False
    assert current_generation(str(repo)) == before
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.STALE


def test_concurrent_refresh_leaves_one_valid_generation(tmp_path):
    repo = make_fixture_repo(tmp_path)
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(2) as pool:
        results = pool.map(_run_real_extract_safe, [repo, repo])
    assert any(results)
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.CURRENT


def test_whole_build_is_serialized_between_processes(tmp_path):
    """A second process cannot enter extraction while the first holds the build lock."""
    repo = make_fixture_repo(tmp_path)
    ctx = multiprocessing.get_context("fork")
    release_first = ctx.Event()
    release_second = ctx.Event()
    first_entered_parent, first_entered_child = ctx.Pipe(duplex=False)
    second_entered_parent, second_entered_child = ctx.Pipe(duplex=False)
    first_result_parent, first_result_child = ctx.Pipe(duplex=False)
    second_result_parent, second_result_child = ctx.Pipe(duplex=False)
    first = ctx.Process(
        target=_run_extract_with_entry_probe,
        args=(repo, first_entered_child, release_first, first_result_child),
    )
    second = ctx.Process(
        target=_run_extract_with_entry_probe,
        args=(repo, second_entered_child, release_second, second_result_child),
    )
    first.start()
    try:
        assert first_entered_parent.poll(10)
        assert first_entered_parent.recv() == "entered"
        second.start()
        assert not second_entered_parent.poll(0.5)
        release_first.set()
        assert first_result_parent.poll(30)
        assert first_result_parent.recv() is True
        assert second_entered_parent.poll(10)
        assert second_entered_parent.recv() == "entered"
        release_second.set()
        assert second_result_parent.poll(30)
        assert second_result_parent.recv() is True
    finally:
        release_first.set()
        release_second.set()
        first.join(10)
        if second.pid is not None:
            second.join(10)
        if first.is_alive():
            first.terminate()
        if second.pid is not None and second.is_alive():
            second.terminate()

    assert first.exitcode == 0
    assert second.exitcode == 0
    assert evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD")).status is GraphStatus.CURRENT


def test_dirty_in_scope_worktree_is_never_current(tmp_path):
    repo = make_fixture_repo(tmp_path)
    (repo / "pkg" / "m.py").write_text("def b():\n    return 42\n")
    run_real_extract(repo)
    result = evaluate_graph(str(repo), git(repo, "rev-parse", "HEAD"))
    assert result.status is GraphStatus.STALE
    assert any("dirty" in reason for reason in result.reasons)
