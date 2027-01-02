import json
import os
import subprocess
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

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


def test_offline_browser_app_handoff(studio, tmp_path, monkeypatch):
    from synlynk import viz
    from synlynk import github_app_auth

    monkeypatch.setattr(viz, "VIZ_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(github_app_auth, "_sign_jwt", lambda *_: "synthetic-signature")
    fixture_dir = tmp_path / ".synlynk"
    fixture_dir.mkdir()
    (fixture_dir / "roles.yaml").write_text("roles:\n  - qa\n")
    agent = studio._handle_role_create({"role": "sample", "mandate": "Sort samples."})["agent_id"]
    seen = []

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
                assert manifest["redirect_url"].startswith(vizor_url + "/")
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
        server.github_web_base = mock_url
        server.github_api_base = mock_url
        server.studio_slug = "sample"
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
