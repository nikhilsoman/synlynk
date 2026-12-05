import hashlib
import json

import pytest

from synlynk.graph_generation import current_generation, generation_id, publish_generation, writer_lock
from synlynk.scan import _extract_and_publish_locked, ensure_docgraph
from tests.graphify_fixture import FILES, git, make_fixture_repo, requires_real_graphify, stage_generation

pytestmark = [
    requires_real_graphify,
    pytest.mark.usefixtures("no_stub_graphify_extract"),
]


def _generation_dir(repo):
    return repo / ".synlynk" / "graph" / "generations" / current_generation(str(repo))


def _publish(repo):
    with writer_lock(str(repo)):
        assert _extract_and_publish_locked(str(repo), "0.9.67")


def _stage_with_docgraph(root, name):
    staging = stage_generation(root, name)
    docgraph = staging / "docgraph.json"
    docgraph.write_text('{"schema_version": "1.0"}')
    manifest_path = staging / "generation.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["artifacts"]["docgraph.json"] = hashlib.sha256(docgraph.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    return staging


def test_docgraph_is_an_artifact_of_the_same_generation(tmp_path):
    repo = make_fixture_repo(tmp_path)
    (repo / "README.md").write_text("# hi\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "doc")

    _publish(repo)

    gdir = _generation_dir(repo)
    manifest = json.loads((gdir / "generation.json").read_text())
    assert (gdir / "docgraph.json").is_file()
    assert set(manifest["artifacts"]) >= {"graph.json", "docgraph.json"}
    assert generation_id(manifest) == gdir.name


def test_publish_generation_verifies_every_manifest_artifact(tmp_path):
    staging = _stage_with_docgraph(tmp_path, "bad-docgraph")
    docgraph = staging / "docgraph.json"
    docgraph.write_text("{}")

    with writer_lock(str(tmp_path)):
        with pytest.raises(ValueError, match="docgraph.json"):
            publish_generation(str(tmp_path), staging, "bad-docgraph")

    assert current_generation(str(tmp_path)) == ""
    assert not staging.exists()


def test_docgraph_read_follows_pointer_and_fails_closed_on_tamper(tmp_path):
    repo = make_fixture_repo(tmp_path)
    _publish(repo)
    (_generation_dir(repo) / "docgraph.json").write_text("{}")

    assert ensure_docgraph(str(repo)) is False


def test_republishing_same_id_rejects_corrupt_existing_artifact(tmp_path):
    with writer_lock(str(tmp_path)):
        publish_generation(str(tmp_path), _stage_with_docgraph(tmp_path, "g1"), "g1")
    (tmp_path / ".synlynk/graph/generations/g1/docgraph.json").write_text("{}")

    with writer_lock(str(tmp_path)):
        with pytest.raises(ValueError, match="published docgraph.json"):
            publish_generation(str(tmp_path), _stage_with_docgraph(tmp_path, "g1"), "g1")

    assert current_generation(str(tmp_path)) == "g1"


def test_docgraph_read_never_falls_back_to_legacy_sidecar(tmp_path):
    repo = make_fixture_repo(tmp_path)
    legacy = repo / ".synlynk" / "docgraph.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({"built_at_commit": git(repo, "rev-parse", "HEAD")}))

    assert ensure_docgraph(str(repo)) is False


def test_docgraph_read_requires_current_head_and_clean_worktree(tmp_path):
    repo = make_fixture_repo(tmp_path)
    _publish(repo)
    assert ensure_docgraph(str(repo)) is True

    (repo / "pkg" / "m.py").write_text("def changed():\n    return 2\n")
    assert ensure_docgraph(str(repo)) is False


def test_docgraph_read_rejects_dirty_markdown_worktree(tmp_path):
    repo = make_fixture_repo(tmp_path, files={**FILES, "README.md": "# original\n"})
    _publish(repo)

    (repo / "README.md").write_text("# changed\n")
    assert ensure_docgraph(str(repo)) is False


def test_docgraph_read_fails_closed_when_cleanliness_cannot_be_determined(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    _publish(repo)

    def fail_status(*args, **kwargs):
        raise OSError("git status unavailable")

    monkeypatch.setattr("synlynk.scan.subprocess.run", fail_status)
    assert ensure_docgraph(str(repo)) is False


def test_docgraph_head_anchor_is_real(tmp_path):
    repo = make_fixture_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    _publish(repo)

    doc = json.loads((_generation_dir(repo) / "docgraph.json").read_text())
    assert doc["built_at_commit"] == head


def test_docgraph_build_failure_does_not_publish_or_leave_staging(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    _publish(repo)
    prior = current_generation(str(repo))
    (repo / "README.md").write_text("# docs\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "docs")

    def fail_build(*args, **kwargs):
        raise RuntimeError("docgraph build failed")

    monkeypatch.setattr("synlynk.docgraph.build_docgraph", fail_build)
    with writer_lock(str(repo)):
        assert _extract_and_publish_locked(str(repo), "0.9.67") is False

    assert current_generation(str(repo)) == prior
    generations = repo / ".synlynk" / "graph" / "generations"
    assert not list(generations.glob("*.staging"))


@pytest.mark.parametrize("mutation", ["untracked", "tracked"])
def test_docgraph_input_change_during_build_does_not_publish(tmp_path, monkeypatch, mutation):
    repo = make_fixture_repo(tmp_path)
    _publish(repo)
    prior = current_generation(str(repo))
    real_build = __import__("synlynk.docgraph", fromlist=["build_docgraph"]).build_docgraph

    def build_then_mutate(*args, **kwargs):
        result = real_build(*args, **kwargs)
        if mutation == "untracked":
            (repo / "created-during-build.md").write_text("new\n")
        else:
            (repo / "pkg" / "m.py").write_text("def changed():\n    return 2\n")
        return result

    monkeypatch.setattr("synlynk.docgraph.build_docgraph", build_then_mutate)
    with writer_lock(str(repo)):
        assert _extract_and_publish_locked(str(repo), "0.9.67") is False

    assert current_generation(str(repo)) == prior
    generations = repo / ".synlynk" / "graph" / "generations"
    assert not list(generations.glob("*.staging"))


def test_stray_file_at_building_staging_does_not_wedge_build(tmp_path):
    repo = make_fixture_repo(tmp_path)
    staging = repo / ".synlynk" / "graph" / "generations" / ".building.staging"
    staging.parent.mkdir(parents=True)
    staging.write_text("stray\n")

    _publish(repo)

    assert current_generation(str(repo))
    assert not staging.exists()


def test_repository_snapshot_oserror_fails_closed_without_publication(tmp_path, monkeypatch, capsys):
    repo = make_fixture_repo(tmp_path)

    def fail_snapshot(*args, **kwargs):
        raise OSError("file vanished")

    monkeypatch.setattr("synlynk.scan._repository_snapshot", fail_snapshot)
    with writer_lock(str(repo)):
        assert _extract_and_publish_locked(str(repo), "0.9.67") is False

    assert current_generation(str(repo)) == ""
    assert "file vanished" in capsys.readouterr().err


def test_legacy_docgraph_mirror_failure_is_non_fatal(tmp_path, monkeypatch):
    repo = make_fixture_repo(tmp_path)
    real_write = __import__("synlynk.graph_generation", fromlist=["atomic_write_text"]).atomic_write_text

    def fail_legacy_docgraph(path, content):
        if str(path).endswith(".synlynk/docgraph.json"):
            raise OSError("mirror unavailable")
        return real_write(path, content)

    monkeypatch.setattr("synlynk.graph_generation.atomic_write_text", fail_legacy_docgraph)
    _publish(repo)

    assert current_generation(str(repo))
    assert ensure_docgraph(str(repo)) is True
