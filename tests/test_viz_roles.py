from synlynk.viz import VizorHandler, generate_roles_html


def _roles_data():
    return {
        "workspace": {"name": "demo"},
        "goals": [{"outcome": "Ship a governed workspace"}],
        "workspace_agents": [{
            "agent_id": "pm-primary",
            "role": "pm",
            "durability": "durable",
            "target_harnesses": ["claude"],
            "charter_excerpt": "Owns roadmap decisions and workspace coordination.",
        }],
    }


def test_generate_roles_html_renders_active_agents():
    data = _roles_data()
    data["workspace_agents"].extend([
        {"agent_id": "sample", "role": "sample", "durability": "dispatch-only"},
        {"agent_id": "synlynk-bot", "role": "synlynk-bot"},
    ])
    rendered = generate_roles_html(data, 8721)
    assert "<!DOCTYPE html>" in rendered
    assert "<h1>Agent Studio</h1>" in rendered
    assert "<h2>Roles</h2>" in rendered
    assert "<h2>Add a role</h2>" in rendered
    assert "Always on" in rendered
    assert "On demand" in rendered
    assert "Runs on" in rendered
    assert "2 active" in rendered
    assert "@synlynk-bot" not in rendered
    assert "@pm" in rendered


def test_generate_roles_html_renders_working_charter_editor():
    rendered = generate_roles_html(_roles_data(), 8721)
    assert 'data-agent-id="pm-primary"' in rendered
    assert "roles/charter/update" in rendered
    assert "<textarea" in rendered


def test_handler_handle_role_create(monkeypatch):
    from synlynk import agent_store

    calls = {}
    monkeypatch.setattr(agent_store, "list_agents", lambda: [])
    monkeypatch.setattr(agent_store, "register_agent", lambda agent_id, aliases: calls.update(agent_id=agent_id, aliases=aliases))
    monkeypatch.setattr(agent_store, "propose_charter_revision", lambda *args, **kwargs: calls.update(charter=args[1]))
    result = VizorHandler.__new__(VizorHandler)._handle_role_create({"role": "security-auditor", "durability": "durable"})
    assert result["ok"] is True
    assert "agent_id" in result
    assert calls["aliases"] == [{"kind": "role_slug", "value": "security-auditor"}]


def test_handle_role_create_stamps_human_actor_type(monkeypatch):
    from synlynk import agent_store

    calls = {}
    monkeypatch.setattr(agent_store, "list_agents", lambda: [])
    monkeypatch.setattr(agent_store, "register_agent", lambda agent_id, aliases: None)
    monkeypatch.setattr(
        agent_store, "propose_charter_revision",
        lambda *args, **kwargs: calls.update(kwargs) or 1,
    )
    VizorHandler.__new__(VizorHandler)._handle_role_create({"role": "security-auditor", "durability": "durable"})
    assert calls.get("actor_type") == "human"


def test_handle_charter_update_writes_new_revision(monkeypatch):
    from synlynk import agent_store

    calls = {}
    monkeypatch.setattr(agent_store, "read_charter", lambda agent_id: (
        "---\nschema_version: 1\nrole: secops\ndescription: \"x\"\n"
        "durability: durable\ntools: []\ncredentials: []\n---\n\n"
        "## Instructions\n\nOld mandate.\n\n## Authority & Escalation\n\nOld.\n\n"
        "## Workflow Ownership\n\nOld.\n",
        1,
    ))
    monkeypatch.setattr(
        agent_store, "propose_charter_revision",
        lambda *args, **kwargs: calls.update(kwargs) or 2,
    )
    result = VizorHandler.__new__(VizorHandler)._handle_charter_update({
        "agent_id": "secops", "parent_revision": 1,
        "mandate": "New mandate text.",
    })
    assert result["ok"] is True
    assert result["revision"] == 2
    assert calls.get("actor_type") == "human"


def test_handle_charter_update_conflict_on_stale_revision(monkeypatch):
    from synlynk import agent_store

    monkeypatch.setattr(agent_store, "read_charter", lambda agent_id: ("---\nrole: secops\n---\n\n## Instructions\n\nx\n", 3))

    def _raise(*args, **kwargs):
        raise agent_store.RevisionConflictError("stale")
    monkeypatch.setattr(agent_store, "propose_charter_revision", _raise)

    result = VizorHandler.__new__(VizorHandler)._handle_charter_update({
        "agent_id": "secops", "parent_revision": 1, "mandate": "New mandate.",
    })
    assert result["ok"] is False
    assert "conflict" in result["error"].lower()


def test_generate_roles_html_no_longer_claims_cli_only_provisioning():
    rendered = generate_roles_html(_roles_data(), 8721)
    assert "stays on the CLI" not in rendered


def test_generate_roles_html_tags_enforced_authority():
    data = _roles_data()
    data["workspace_agents"][0]["autonomous_authorities"] = [
        {"name": "worktree_cleanup", "enforced": True},
        {"name": "author_blog", "enforced": False},
    ]
    rendered = generate_roles_html(data, 8721)
    assert "Enforced" in rendered
    assert "Guidance" in rendered


def test_generate_roles_html_renders_ftue_wizard_steps():
    rendered = generate_roles_html(_roles_data(), 8721)
    assert 'data-step="1"' in rendered
    assert 'data-step="4"' in rendered
    assert "synlynk identity init --role" in rendered


def test_generate_roles_html_lists_attachable_capabilities():
    data = _roles_data()
    data["capability_registry"] = [
        {"capability_id": "worktree-cleanup", "name": "worktree_cleanup", "source": "native"},
    ]
    rendered = generate_roles_html(data, 8721)
    assert "worktree-cleanup" in rendered
    assert "Attach" in rendered


def test_maintainer_role_card_includes_operations_panel():
    from synlynk.viz.roles import generate_roles_html

    data = {
        "agents": [
            {"slug": "maintainer", "title": "Platform Maintainer", "harness": "claude",
             "ops_data": {"actions": [{"name": "sentinel_triage", "enabled": True, "mode": "dry_run", "last_run": None, "pending_proposals": [], "filter_schema": [], "config": {}}],
                          "taxonomy_status": {"schema_valid": True, "validation_error": None}}},
        ]
    }
    html = generate_roles_html(data, port=8321)
    assert "ops-panel" in html
    assert "sentinel_triage" in html


def test_roles_page_includes_tpm_pm_architect_and_relative_auth_fetches():
    rendered = generate_roles_html(_roles_data(), 8721)
    assert 'value="tpm"' in rendered
    assert 'value="pm"' in rendered
    assert 'value="architect"' in rendered
    assert 'fetch("/roles/create"' not in rendered
    assert 'fetch("/roles/charter/update"' not in rendered
    assert "vizorAuthHeaders" in rendered
    assert "capability_id" in rendered


def test_tpm_registers_role_ops_actions():
    import synlynk.tpm_sweep  # noqa: F401
    from synlynk.maintainer_registry import registered_actions

    actions = registered_actions(role_slug="tpm")
    assert "tpm:wake_cycle" in actions
    assert "tpm:advisory_proposal" in actions
    assert "tpm:sweep_pass" in actions


def test_handle_charter_update_attaches_capability_id_and_handles_seeded_empty_charter(monkeypatch):
    from synlynk.viz.server import VizorHandler

    saved = {}
    monkeypatch.setattr("synlynk.agent_store.read_charter", lambda aid: ("", 0))
    monkeypatch.setattr(
        "synlynk.agent_store.list_agents",
        lambda: [{"agent_id": "secops-123", "aliases": [{"kind": "role_slug", "value": "secops"}]}],
    )

    def fake_propose(agent_id, content, actor, parent_revision, actor_type="human"):
        saved["agent_id"] = agent_id
        saved["content"] = content
        saved["parent_revision"] = parent_revision
        return 1

    monkeypatch.setattr("synlynk.agent_store.propose_charter_revision", fake_propose)

    handler = VizorHandler.__new__(VizorHandler)
    res = handler._handle_charter_update({
        "agent_id": "secops-123",
        "parent_revision": 0,
        "mandate": "Updated secops mandate",
        "capability_id": "worktree-cleanup",
    })
    assert res == {"ok": True, "revision": 1}
    assert "Updated secops mandate" in saved["content"]
    assert "worktree-cleanup" in saved["content"]








def test_workspace_agent_frontmatter(tmp_path, monkeypatch):
    from synlynk import agent_store
    from synlynk.viz import generate_viz_data

    charter = (
        "---\nrole: sample\ndurability: durable\n"
        "target_harnesses: [sample-runner]\nautonomous_authorities: [sample-action]\n"
        "---\n\n## Instructions\n\nSample mandate.\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent_store, "list_agents", lambda: [
        {"agent_id": "sample", "aliases": [{"kind": "role_slug", "value": "sample"}]}
    ])
    monkeypatch.setattr(agent_store, "read_charter", lambda _: (charter, 1))
    agent, = generate_viz_data()["workspace_agents"]
    assert agent["target_harnesses"] == ["sample-runner"]
    assert agent["durability"] == "durable"
    assert [item["name"] for item in agent["autonomous_authorities"]] == ["sample-action"]
    assert "Sample mandate." in agent["charter_excerpt"]


def test_charter_editor_round_trip_preserves_full_mandate(monkeypatch):
    import html
    import re

    from synlynk import agent_store

    mandate = "Sample instruction with <markup> & punctuation. " * 8 + "Final instruction."
    next_section = "## Authority & Escalation\n\nSample authority.\n"
    charter = f"---\nrole: sample\n---\n\n## Instructions\n\n{mandate}\n\n{next_section}"
    data = _roles_data()
    data["workspace_agents"][0].update(charter=charter, charter_excerpt=mandate[:220])
    rendered = generate_roles_html(data, 8721)
    textarea = re.search(r'<textarea name="mandate" rows="4">(.*?)</textarea>', rendered, re.S)
    saved = []
    monkeypatch.setattr(agent_store, "read_charter", lambda _: (charter, 1))
    monkeypatch.setattr(agent_store, "propose_charter_revision", lambda _, content, **kw: saved.append(content) or 2)
    result = VizorHandler.__new__(VizorHandler)._handle_charter_update({
        "agent_id": "sample", "parent_revision": 1, "mandate": html.unescape(textarea[1]),
    })
    assert result["ok"]
    assert mandate in saved[0]
    assert saved[0].endswith(next_section)


def test_legacy_roles_wizard_redirect_preserves_workspace():
    from unittest.mock import Mock
    from urllib.parse import urljoin

    for suffix in ("", "/"):
        handler = VizorHandler.__new__(VizorHandler)
        handler.path = f"/onboarding/roles{suffix}?success=sample"
        handler.headers = {}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        handler.server = Mock(server_port=8721)
        handler.do_GET()
        handler.send_response.assert_called_once_with(302)
        header, location = handler.send_header.call_args.args
        assert header == "Location"
        assert urljoin("/w/sample" + handler.path, location) == "/w/sample/roles.html?success=sample#provision"
        assert urljoin(handler.path, location) == "/roles.html?success=sample#provision"
        handler.wfile.write.assert_not_called()
