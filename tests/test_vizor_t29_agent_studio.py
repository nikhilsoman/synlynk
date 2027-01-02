import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

import pytest

from synlynk import agent_store
from synlynk.viz.server import VizorHandler


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent_store, "_workspace_root", lambda _: str(tmp_path))
    monkeypatch.setattr(agent_store, "get_workspace_id", lambda: "sample")
    return object.__new__(VizorHandler)


def test_role_creation_persists_mandate(studio):
    result = studio._handle_role_create({"role": "sample", "mandate": "Sort samples."})
    assert result["ok"]
    assert "Sort samples." in agent_store.read_charter(result["agent_id"])[0]


def test_preview_and_stale_revision(studio):
    agent = studio._handle_role_create({"role": "sample"})["agent_id"]
    before = agent_store.read_charter(agent)
    edit = {"agent_id": agent, "parent_revision": 1, "mandate": "Sort samples."}
    result = studio._handle_charter_update({**edit, "preview": True})
    assert "+Sort samples." in result["diff"]
    assert agent_store.read_charter(agent) == before
    assert studio._handle_charter_update(edit)["revision"] == 2
    assert not studio._handle_charter_update(edit)["ok"]


@pytest.mark.parametrize("field", ["credentials", "merge_authority", "policy", "capability_id"])
def test_protected_fields_rejected(studio, field):
    agent = studio._handle_role_create({"role": "sample"})["agent_id"]
    before = agent_store.read_charter(agent)
    result = studio._handle_charter_update({
        "agent_id": agent, "parent_revision": 1, "mandate": "Sort samples.",
        field: "example",
    })
    assert not result["ok"]
    assert agent_store.read_charter(agent) == before


def test_allowlisted_metadata(studio):
    from synlynk.charter_schema import parse_frontmatter, split_frontmatter

    agent = studio._handle_role_create({"role": "sample"})["agent_id"]
    edit = {
        "agent_id": agent, "parent_revision": 1,
        "display_name": "Sample role", "description": "Sort samples",
        "cycle_sla_hours": {"visualize": 4}, "instructions": "Sort samples.",
    }
    assert studio._handle_charter_update(edit)["ok"]
    charter, _ = agent_store.read_charter(agent)
    fields = parse_frontmatter(split_frontmatter(charter)[0])
    assert fields["display_name"] == "Sample role"
    assert fields["description"] == "Sort samples"
    assert fields["cycle_sla_hours"] == {"visualize": 4}
    assert fields["credentials"] == []


def test_inventory_reconciles_declared_roles_and_charters(studio, tmp_path):
    from synlynk.viz.roles import studio_roles

    studio._handle_role_create({"role": "sample", "durability": "session-only"})
    apps = tmp_path / ".synlynk" / "github_apps"
    apps.mkdir(parents=True)
    (apps / "dev.json").write_text('{"app_id": 3, "installation_id": 4}')
    roles = {row["role"]: row for row in studio_roles()}
    assert roles["qa"]["app_status"] == "Not Configured"
    assert roles["dev"]["app_status"] == "Installed"
    assert roles["sample"]["app_status"] == "Pending App Setup"
    assert roles["sample"]["charter_revision"] == 1
    assert roles["sample"]["durability"] == "session-only"


@contextmanager
def local_server(handler):
    with HTTPServer(("127.0.0.1", 0), handler) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


class _HandoffParser(HTMLParser):
    """Extract Studio hand-off form inputs and action links from rendered HTML."""

    def __init__(self):
        super().__init__()
        self.forms = []
        self.links = {}
        self._current_form = None
        self._current_link = None
        self._link_text = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "form":
            self._current_form = {"attrs": attr_map, "inputs": {}}
            self.forms.append(self._current_form)
        elif tag == "input" and self._current_form is not None and "name" in attr_map:
            self._current_form["inputs"][attr_map["name"]] = attr_map.get("value", "")
        elif tag == "a" and "href" in attr_map:
            self._current_link = attr_map["href"]
            self._link_text = []

    def handle_data(self, data):
        if self._current_link is not None:
            self._link_text.append(data)

    def handle_endtag(self, tag):
        if tag == "form":
            self._current_form = None
        elif tag == "a" and self._current_link is not None:
            label = "".join(self._link_text).strip()
            if label:
                self.links[label] = self._current_link
            self._current_link = None
            self._link_text = []


@contextmanager
def _handoff_servers(studio, tmp_path, monkeypatch):
    """Start loopback Vizor and mock GitHub servers for Agent Studio hand-off."""
    from synlynk import github_app_auth, viz

    monkeypatch.setattr(viz, "VIZ_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(github_app_auth, "_sign_jwt", lambda *_: "synthetic-signature")
    fixture_dir = tmp_path / ".synlynk"
    fixture_dir.mkdir()
    (fixture_dir / "roles.yaml").write_text("roles:\n  - qa\n")
    agent = studio._handle_role_create({"role": "sample", "mandate": "Sort samples."})["agent_id"]
    seen = []
    vizor_url_ref = [""]

    class MockGitHub(BaseHTTPRequestHandler):
        def respond_json(self, payload):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def do_POST(self):
            seen.append(self.path)
            if self.path == "/settings/apps/new":
                form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                manifest = json.loads(form["manifest"][0])
                assert manifest["name"] == "syn-sample-sample"
                assert manifest["default_permissions"]["metadata"] == "read"
                callback = urlsplit(manifest["redirect_url"])
                assert callback.path == "/auth/callback"
                assert manifest["redirect_url"].startswith(vizor_url_ref[0] + "/")
                self.send_response(303)
                self.send_header("Location", manifest["redirect_url"] + "&code=example")
                self.end_headers()
            elif self.path == "/app-manifests/example/conversions":
                self.respond_json({"id": 10, "slug": "syn-sample-sample", "pem": "synthetic-pem"})
            else:
                self.send_error(404)

        def do_GET(self):
            seen.append(self.path)
            if self.path == "/app/installations":
                self.respond_json([{"id": 20}])
            else:
                self.send_response(200)
                self.end_headers()

    with local_server(MockGitHub) as (_, mock_url), local_server(VizorHandler) as (server, vizor_url):
        vizor_url_ref[0] = vizor_url
        server.github_web_base = mock_url
        server.github_api_base = mock_url
        server.studio_slug = "sample"
        yield vizor_url, mock_url, seen, fixture_dir, agent


def _assert_handoff_persisted(seen, fixture_dir, agent):
    """Verify App credentials, file modes, role registration, and charter update."""
    assert seen == ["/settings/apps/new", "/app-manifests/example/conversions",
                    "/apps/syn-sample-sample/installations/new", "/app/installations"]
    app_dir = fixture_dir / "github_apps" / "sample"
    assert (app_dir / "sample.private-key.pem").stat().st_mode & 0o777 == 0o600
    config = app_dir / "sample.app.json"
    assert config.stat().st_mode & 0o777 == 0o600
    assert json.loads(config.read_text())["installation_id"] == 20
    assert "sample:" in (fixture_dir / "roles.yaml").read_text()
    charter, revision = agent_store.read_charter(agent)
    assert revision == 2
    assert "Group samples." in charter


def _require_playwright_browser():
    """Skip cleanly when node, the playwright module, or Chromium is unavailable."""
    if not shutil.which("node"):
        pytest.skip("node executable not available")
    probe_script = (
        "const fs = require('fs');"
        "const { chromium } = require(process.env.SYNLYNK_TEST_PLAYWRIGHT || 'playwright');"
        "const exe = process.env.SYNLYNK_TEST_CHROMIUM || chromium.executablePath();"
        "if (!exe || !fs.existsSync(exe)) { console.error('chromium missing'); process.exit(2); }"
    )
    probe = subprocess.run(
        ["node", "-e", probe_script],
        capture_output=True, text=True, timeout=10, env=os.environ.copy(),
    )
    if probe.returncode == 0:
        return
    if probe.returncode == 2:
        pytest.skip("chromium executable not available for playwright")
    if "MODULE_NOT_FOUND" in probe.stderr or "Cannot find module" in probe.stderr:
        pytest.skip("playwright node module not available")
    pytest.skip(f"playwright browser runtime unavailable: {probe.stderr.strip()}")


def test_offline_http_app_handoff(studio, tmp_path, monkeypatch):
    """Exercise charter edit and GitHub App hand-off end-to-end via stdlib HTTP."""
    with _handoff_servers(studio, tmp_path, monkeypatch) as (vizor_url, mock_url, seen, fixture_dir, agent):
        opener = build_opener(HTTPCookieProcessor(CookieJar()))
        with opener.open(f"{vizor_url}/roles.html?role=sample") as resp:
            assert resp.status == 200
            initial_html = resp.read().decode("utf-8")
        assert "Edit Charter" in initial_html

        parser = _HandoffParser()
        parser.feed(initial_html)
        manifest_form = next(
            form for form in parser.forms
            if form["attrs"].get("target") == "_blank" and "manifest" in form["inputs"]
        )
        assert manifest_form["attrs"].get("action") == f"{mock_url}/settings/apps/new"
        assert manifest_form["attrs"].get("method", "").upper() == "POST"

        studio_headers = {
            "Content-Type": "application/json",
            "Origin": vizor_url,
            "Sec-Fetch-Site": "same-origin",
            "X-Vizor-Studio": "1",
        }
        for preview, expected_key, expected_val in (
            (True, "diff", "+Group samples."),
            (False, "revision", 2),
        ):
            payload = json.dumps({
                "agent_id": agent, "parent_revision": 1,
                "mandate": "Group samples.", "preview": preview,
            }).encode("utf-8")
            req = Request(f"{vizor_url}/roles/charter/update", data=payload,
                          headers=studio_headers, method="POST")
            with opener.open(req) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            assert data["ok"] is True
            assert expected_val in data[expected_key] if preview else data[expected_key] == expected_val

        form_body = urlencode({"manifest": manifest_form["inputs"]["manifest"]}).encode("utf-8")
        manifest_req = Request(
            manifest_form["attrs"]["action"], data=form_body,
            headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST",
        )
        with opener.open(manifest_req) as resp:
            assert resp.status == 200
            pending_html = resp.read().decode("utf-8")
        assert "Pending Installation" in pending_html
        assert "synthetic-pem" not in pending_html

        pending_parser = _HandoffParser()
        pending_parser.feed(pending_html)
        install_href = pending_parser.links["Install on GitHub"]
        sync_href = pending_parser.links["Sync Installation"]
        with opener.open(install_href) as resp:
            assert resp.status == 200

        sync_req = Request(urljoin(vizor_url, sync_href), headers={"Sec-Fetch-Site": "same-origin"})
        with opener.open(sync_req) as resp:
            assert resp.status == 200
            installed_html = resp.read().decode("utf-8")
        assert "Installed" in installed_html

    _assert_handoff_persisted(seen, fixture_dir, agent)


def test_offline_browser_app_handoff(studio, tmp_path, monkeypatch):
    _require_playwright_browser()
    with _handoff_servers(studio, tmp_path, monkeypatch) as (vizor_url, _mock_url, seen, fixture_dir, agent):
        script = """
const { chromium } = require(process.env.SYNLYNK_TEST_PLAYWRIGHT || 'playwright');
(async () => {
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.SYNLYNK_TEST_CHROMIUM
  });
  try {
    const context = await browser.newContext();
    await context.route('**/*', route =>
      new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
    const page = await context.newPage();
    await page.goto(process.argv[1] + '/roles.html?role=sample');
    await page.getByText('Edit Charter', {exact: true}).click();
    await page.getByLabel('Mandate (Instructions section)').fill('Group samples.');
    await page.getByRole('button', {name: 'Preview diff'}).click();
    await page.locator('.charter-diff').getByText('+Group samples.', {exact: false})
      .waitFor({timeout: 4000});
    await page.getByRole('button', {name: 'Confirm and save'}).click();
    await page.getByText('saved (rev 2)', {exact: false}).waitFor({timeout: 4000});
    const popup = context.waitForEvent('page');
    await page.locator('form[target="_blank"]').getByRole('button').click({timeout: 4000});
    const app = await popup;
    await app.getByText('Pending Installation', {exact: true}).waitFor({timeout: 4000});
    if ((await app.content()).includes('synthetic-pem')) throw Error('PEM rendered');
    const install = context.waitForEvent('page');
    await app.getByRole('link', {name: 'Install on GitHub'}).click();
    await (await install).waitForLoadState();
    await app.getByRole('link', {name: 'Sync Installation'}).click();
    await app.getByText('Installed', {exact: true}).waitFor({timeout: 4000});
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", script, vizor_url], capture_output=True,
                                text=True, timeout=25, env=os.environ.copy())
        assert result.returncode == 0, result.stderr

    _assert_handoff_persisted(seen, fixture_dir, agent)
