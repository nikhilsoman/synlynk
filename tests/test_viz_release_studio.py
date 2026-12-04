import http.server
import json
import subprocess
import threading
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from synlynk.viz.release_studio import generate_release_studio_html
from synlynk.viz.server import VizorHandler


@pytest.fixture
def server(tmp_path, monkeypatch):
    import synlynk.viz as viz

    monkeypatch.setattr(viz, "VIZ_CACHE_DIR", str(tmp_path / "cache"))
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (("init", "-q"), ("config", "user.name", "Test"),
                 ("config", "user.email", "test@example.com")):
        subprocess.run(["git", *args], cwd=repo, check=True)
    (repo / "file.txt").write_text("one\n")
    subprocess.run(["git", "add", "file.txt"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=repo, check=True)

    class Handler(VizorHandler):
        _workspace_repo_path = str(repo)

        def _authorize_write(self):
            return True

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd, repo
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def request(server, path, method="GET"):
    req = Request(f"http://127.0.0.1:{server.server_port}{path}", method=method)
    try:
        with urlopen(req) as response:
            return response.status, json.loads(response.read())
    except HTTPError as exc:
        return exc.code, exc.read().decode()


def test_scoped_candidate_view_is_read_only(server):
    httpd, repo = server
    status, payload = request(httpd, "/api/release_studio?ref=HEAD&version=1.0")
    assert status == 200
    assert payload["candidate"]["working_tree"] == "clean"
    assert payload["candidate"]["publication"] == "not_available"
    (repo / "file.txt").write_text("dirty\n")
    status, dirty = request(httpd, "/api/release_studio?ref=HEAD&version=1.0")
    assert status == 200 and dirty["candidate"]["working_tree"] == "dirty"
    assert dirty["candidate"]["candidate_id"] == payload["candidate"]["candidate_id"]


@pytest.mark.parametrize("query", ["ref=missing&version=1", "ref=HEAD", "ref=HEAD&version=1&repo_root=/tmp", "ref=HEAD&version=1&workspace=other"])
def test_invalid_input_and_workspace_overrides_are_blocked(server, query):
    status, _ = request(server[0], "/api/release_studio?" + query)
    assert status in (400, 422)


def test_unknown_status_and_no_write_endpoint(server, monkeypatch):
    import synlynk.viz.release_studio as studio

    monkeypatch.setattr(studio, "snapshot_candidate", lambda *a: {"working_tree": "unknown"})
    status, payload = request(server[0], "/api/release_studio?ref=HEAD&version=1")
    assert status == 200 and payload["candidate"]["working_tree"] == "unknown"
    status, _ = request(server[0], "/api/release_studio/approve", "POST")
    assert status in (404, 405)


def test_unavailable_workspace_does_not_fall_back(server, monkeypatch):
    monkeypatch.setattr(server[0].RequestHandlerClass, "_workspace_repo_path", None)
    status, body = request(server[0], "/api/release_studio?ref=HEAD&version=1")
    assert status == 422
    assert "Workspace is unavailable" in body


def test_standalone_scoped_url_never_falls_back_to_default_workspace(server, monkeypatch):
    from synlynk import vizor_daemon

    httpd, repo = server
    monkeypatch.setattr(httpd.RequestHandlerClass, "_workspace_repo_path", None)
    httpd.workspace_repo_path = str(repo)
    monkeypatch.setattr(vizor_daemon, "_registered_workspaces", lambda: {"home": {"repo_path": str(repo)}})
    assert request(httpd, "/api/release_studio?ref=HEAD&version=1")[0] == 200
    assert request(httpd, "/w/home/api/release_studio?ref=HEAD&version=1")[0] == 200
    assert request(httpd, "/w/other/api/release_studio?ref=HEAD&version=1")[0] == 404
    assert request(httpd, "/totally/bogus/prefix/api/release_studio?ref=HEAD&version=1")[0] == 404


def test_standalone_server_pins_registered_workspace_not_cwd(tmp_path, monkeypatch):
    import synlynk.viz as viz
    from synlynk import vizor_daemon
    from synlynk.viz.server import _start_server

    repo = tmp_path / "registered"
    repo.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)
    monkeypatch.setattr(viz, "VIZ_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(viz, "VIZ_META_PATH", str(tmp_path / "meta.json"))
    monkeypatch.setattr(viz, "_current_workspace_slug", lambda: "home")
    monkeypatch.setattr(vizor_daemon, "_registered_workspaces", lambda: {"home": {"repo_path": str(repo)}})
    monkeypatch.setattr("synlynk.local_http_auth.ensure_local_token", lambda: "test")
    httpd = _start_server(0)
    try:
        assert httpd.workspace_repo_path == str(repo)
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_standalone_server_missing_registry_never_uses_cwd(tmp_path, monkeypatch):
    import synlynk.viz as viz
    from synlynk import vizor_daemon
    from synlynk.viz.server import _start_server

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(viz, "VIZ_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(viz, "VIZ_META_PATH", str(tmp_path / "meta.json"))
    monkeypatch.setattr(viz, "_current_workspace_slug", lambda: "missing")
    monkeypatch.setattr(vizor_daemon, "_registered_workspaces", lambda: {})
    monkeypatch.setattr("synlynk.local_http_auth.ensure_local_token", lambda: "test")
    httpd = _start_server(0)
    try:
        assert httpd.workspace_repo_path is None
        assert request(httpd, "/api/release_studio?ref=HEAD&version=1")[0] == 422
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_unborn_repository_is_blocked(server):
    httpd, repo = server
    empty = repo.parent / "empty"
    empty.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=empty, check=True)
    httpd.RequestHandlerClass._workspace_repo_path = str(empty)
    status, body = request(httpd, "/api/release_studio?ref=HEAD&version=1")
    assert status == 422 and "Candidate unavailable" in body


def test_daemon_workspace_route_keeps_repositories_isolated(server, tmp_path, monkeypatch):
    from synlynk import vizor_daemon

    repo_a = server[1]
    repo_b = tmp_path / "repo_b"
    repo_b.mkdir()
    for args in (("init", "-q"), ("config", "user.name", "Test"),
                 ("config", "user.email", "test@example.com")):
        subprocess.run(["git", *args], cwd=repo_b, check=True)
    (repo_b / "different.txt").write_text("two\n")
    subprocess.run(["git", "add", "different.txt"], cwd=repo_b, check=True)
    subprocess.run(["git", "commit", "-qm", "other"], cwd=repo_b, check=True)
    repos = {"one": repo_a, "two": repo_b}
    monkeypatch.setattr(vizor_daemon, "_registered_workspaces", lambda: {k: {"repo_path": str(v)} for k, v in repos.items()})
    monkeypatch.setattr(vizor_daemon, "resolve_workspace_context", lambda slug: SimpleNamespace(repo_path=str(repos[slug])) if slug in repos else None)
    daemon = http.server.HTTPServer(("127.0.0.1", 0), vizor_daemon.build_workspace_routing_handler())
    worker = threading.Thread(target=daemon.serve_forever, daemon=True)
    worker.start()
    try:
        status_a, a = request(daemon, "/w/one/api/release_studio?ref=HEAD&version=1")
        status_b, b = request(daemon, "/w/two/api/release_studio?ref=HEAD&version=1")
        assert status_a == status_b == 200
        assert a["candidate"]["commit"] != b["candidate"]["commit"]
        assert request(daemon, "/w/missing/api/release_studio?ref=HEAD&version=1")[0] == 404
    finally:
        daemon.shutdown()
        daemon.server_close()
        worker.join()


def test_html_uses_text_nodes_and_has_no_approval_action():
    html = generate_release_studio_html(12345)
    assert "textContent" in html
    assert "innerHTML" not in html
    assert "approval" in html.lower() and "not" in html.lower()
    assert "api/release_studio/approve" not in html


def test_release_studio_is_in_workspace_navigation():
    from synlynk.viz.home import generate_index_html

    html = generate_index_html({"workspace": {"repos": []}}, 12345)
    assert 'href="release_studio.html"' in html
