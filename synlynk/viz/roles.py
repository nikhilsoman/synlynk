"""Workspace role canvas."""
import html
import json
import re

from synlynk.charter_schema import parse_frontmatter, split_frontmatter
from synlynk.viz.chrome import _live_js
from synlynk.viz.onboarding import ROLE_SLUG
from synlynk.viz.write_routes import public_charter_text


def studio_roles(repo_root=".", *, include_editor=False):
    """Reconcile configured Apps and registered charters into public role metadata."""
    from synlynk import agent_store
    from synlynk.identity_roles import load_declared_roles
    from synlynk.product_store import resolve_github_apps_dir

    inventory = {role: {} for role in load_declared_roles(repo_root) if ROLE_SLUG.fullmatch(role)}
    for agent in agent_store.list_agents():
        if agent.get("disabled"):
            continue
        for alias in agent.get("aliases", []):
            role = alias["value"]
            if alias["kind"] == "role_slug" and ROLE_SLUG.fullmatch(role):
                inventory[role] = agent

    apps = resolve_github_apps_dir(repo_root)
    for config in (*apps.glob("*.json"), *apps.glob("*/*.app.json")):
        role = config.name.removesuffix(".app.json").removesuffix(".json")
        if ROLE_SLUG.fullmatch(role):
            inventory.setdefault(role, {})
    result = []
    for role, agent in sorted(inventory.items()):
        agent_id = agent.get("agent_id", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", agent_id):
            agent_id = ""
        charter, revision = agent_store.read_charter(agent_id) if agent_id else ("", 0)
        metadata, body = split_frontmatter(charter)
        fields = parse_frontmatter(metadata or "")
        app = {}
        for path in (apps / f"{role}.json", apps / role / f"{role}.app.json"):
            try:
                candidate = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(candidate, dict) and (candidate.get("app_id") or candidate.get("id")):
                app = candidate
                break
        status = (
            "Installed" if app.get("installation_id")
            else "Pending Installation" if app
            else "Pending App Setup" if agent_id
            else "Not Configured"
        )
        harnesses = fields.get("target_harnesses") or fields.get("harnesses") or []
        if isinstance(harnesses, str):
            harnesses = harnesses.split(",")
        row = {
            "role": role, "agent_id": agent_id, "charter_revision": revision,
            "durability": fields.get("durability") if fields.get("durability") in
            ("durable", "session-only", "dispatch-only") else "dispatch-only",
            "target_harnesses": [h for h in harnesses if h in ("claude", "codex", "agy", "grok", "local")]
            if isinstance(harnesses, list) else [],
            "app_status": status,
            "app_slug": app.get("app_slug") or app.get("slug") or role,
        }
        if include_editor:
            instructions = re.search(r"^## Instructions[ \t]*\r?\n(.*?)(?=^## |\Z)", body, re.M | re.S)
            if instructions and public_charter_text(instructions[1]) == instructions[1]:
                row["charter"] = "## Instructions\n" + instructions[1]
            for field in ("display_name", "description"):
                value = fields.get(field, "")
                if isinstance(value, str) and public_charter_text(value) == value:
                    row[field] = value
            sla = fields.get("cycle_sla_hours", {})
            if isinstance(sla, dict):
                from synlynk.hud import CYCLES
                row["cycle_sla_hours"] = {
                    cycle: hours for cycle, hours in sla.items()
                    if cycle in CYCLES and type(hours) is int and hours > 0
                }
        result.append(row)
    return result


def studio_page(roles, role, handoff, port):
    """Render inventory, charter controls and the interactive App hand-off."""
    rows = "".join(
        f'<tr><td><a href="?role={row["role"]}">{row["role"]}</a></td>'
        f'<td>{row["durability"]}</td><td>{", ".join(row["target_harnesses"]) or "Unassigned"}</td>'
        f'<td>{row["charter_revision"]}</td><td>{row["app_status"]}</td></tr>'
        for row in roles
    )
    selected = next((row for row in roles if row["role"] == role), None)
    panels = (
        '<section class="summary"><div><h2>Role inventory</h2>'
        '<table><thead><tr><th>Role</th><th>Durability</th><th>Target harness</th>'
        f'<th>Revision</th><th>App status</th></tr></thead><tbody>{rows}</tbody></table>'
        f'</div></section><section class="summary"><div><h2>GitHub App Creation Hand-Off</h2>'
        f'{handoff}</div></section>'
    )
    return generate_roles_html({
        "workspace_agents": [selected] if selected and selected["agent_id"] else [],
        "studio_panels": panels,
    }, port)


def generate_roles_html(data: dict, port: int) -> str:
    """Render the offline-first Agent Studio."""
    workspace = data.get("workspace") or {}
    goals = data.get("goals") or []
    agents = [
        agent for agent in (data.get("workspace_agents") if "workspace_agents" in data else data.get("agents")) or []
        if not agent.get("disabled")
        and "synlynk-bot" not in (agent.get("agent_id"), agent.get("role"), agent.get("slug"))
    ]
    cards = []
    for agent in agents:
        role = str(agent.get("role") or agent.get("slug") or "unknown")
        slug = str(agent.get("slug") or agent.get("role") or "unknown")
        durability = str(agent.get("durability") or "dispatch-only")
        badge = "Always on" if durability == "durable" else "On demand"
        harnesses = agent.get("target_harnesses") or ([agent["harness"]] if agent.get("harness") else ["Unassigned"])
        authorities = agent.get("autonomous_authorities") or []
        authority_html = "".join(
            f'<span class="authority {"enforced" if (a.get("enforced") if isinstance(a, dict) else False) else "guidance"}">'
            f'{html.escape(a.get("name", "") if isinstance(a, dict) else str(a))} '
            f'<small>{"Enforced" if (a.get("enforced") if isinstance(a, dict) else False) else "Guidance"}</small></span>'
            for a in authorities
        )
        from synlynk.viz.role_ops_panel import generate_role_ops_panel_html
        ops_data = agent.get("ops_data")
        ops_panel_html = generate_role_ops_panel_html(slug, ops_data) if ops_data else ""
        _, charter_body = split_frontmatter(agent.get("charter") or "")
        instructions = re.search(r"^## Instructions[ \t]*\r?\n(.*?)(?=^## |\Z)", charter_body, re.M | re.S)
        mandate = instructions[1].strip() if instructions else ""
        cards.append(f"""
        <article class="role-card">
          <div class="card-top"><span class="role-tag">@{html.escape(role)}</span>
            <span class="durability">{badge}</span></div>
          <h2>{html.escape(role.replace('-', ' ').title())}</h2>
          <div class="meta"><span>Runs on</span><strong>{html.escape(', '.join(map(str, harnesses)))}</strong></div>
          <p class="excerpt">{html.escape(str(agent.get('charter_excerpt') or 'No charter excerpt available.'))}</p>
          <details class="edit-charter">
            <summary>Edit Charter</summary>
            <form class="charter-edit-form" data-agent-id="{html.escape(str(agent.get('agent_id') or ''))}"
                  data-revision="{int(agent.get('charter_revision') or 0)}"
                  onsubmit="return window.__submitCharterEdit(event)">
              <label>Mandate (Instructions section)
                <textarea name="mandate" rows="4">{html.escape(mandate)}</textarea>
              </label>
              <label>Display name <input name="display_name" value="{html.escape(agent.get('display_name', ''))}"></label>
              <label>Description <input name="description" value="{html.escape(agent.get('description', ''))}"></label>
              <label>GOVERNS cycle SLA hours <input name="cycle_sla_hours"
                value="{html.escape(json.dumps(agent.get('cycle_sla_hours', {})) if agent.get('cycle_sla_hours') else '')}"
                placeholder='{{"visualize": 4}}'></label>
              <p>Policy, credentials and merge authority are read-only.</p>
              <button type="submit" name="preview" value="yes">Preview diff</button>
              <button type="submit" class="primary" name="confirm" disabled>Confirm and save</button>
              <pre class="charter-diff"></pre>
              <span class="save-status" aria-live="polite"></span>
            </form>
          </details>
          {ops_panel_html}
          <div class="authorities">{authority_html}</div>
        </article>""")
    cards_html = "\n".join(cards) or '<div class="empty">No active workspace roles yet. Provision the first one below.</div>'
    goal_summary = " · ".join(
        html.escape(str(goal.get("outcome") or goal.get("criterion") or ""))
        for goal in goals[:3] if isinstance(goal, dict)
    ) or "No active goals recorded"
    workspace_name = html.escape(str(workspace.get("name") or "workspace"))
    studio_panels = data.get("studio_panels", "")
    live = (
        '<script>window.vizorAuthHeaders = headers => ({...headers, "X-Vizor-Studio": "1"});</script>'
        if studio_panels else _live_js(port)
    )
    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>synlynk Vizor — Agent Studio</title>
<style>
:root{{--bg:#f6f8fa;--panel:#fff;--ink:#1f2328;--muted:#667085;--line:#d8dee4;--accent:#0d9e87;--accent-bg:#e6f7f4}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:34px 28px 70px}}.eyebrow{{color:var(--accent);font-weight:700;letter-spacing:.08em;text-transform:uppercase;font-size:11px}}
h1{{font-size:34px;margin:8px 0}}.subtitle{{color:var(--muted);margin:0 0 24px}}.summary{{display:flex;gap:18px;align-items:center;justify-content:space-between;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:20px 22px;margin-bottom:30px}}
.summary strong{{display:block;font-size:16px;margin-bottom:5px}}.summary span{{color:var(--muted)}}.summary .goals{{max-width:56%;text-align:right}}.section-head{{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}}h2{{margin:0 0 12px;font-size:19px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}}
.role-card,.empty{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;box-shadow:0 4px 15px #1f23280d}}.card-top{{display:flex;justify-content:space-between;align-items:center}}.role-tag{{color:var(--accent);font-weight:700}}.durability{{background:var(--accent-bg);border-radius:99px;color:#087462;padding:5px 9px;font-size:11px;font-weight:700}}.role-card h2{{margin-top:17px;text-transform:capitalize}}.meta{{border-top:1px solid var(--line);padding-top:12px;color:var(--muted);font-size:11px}}.meta strong{{display:block;color:var(--ink);font-size:13px;margin-top:4px}}.excerpt{{color:var(--muted);line-height:1.5;min-height:64px}}button{{cursor:pointer;border:0;border-radius:8px;padding:9px 13px;font-weight:700}}.edit,.primary{{background:var(--accent);color:#fff}}.empty{{color:var(--muted);padding:28px;text-align:center}}
.drawer{{margin-top:34px;background:#102a2d;color:#eefcf8;border-radius:16px;padding:24px}}.drawer h2{{color:#fff}}.drawer p{{color:#b7d4ce}}.options{{display:flex;flex-wrap:wrap;gap:9px;margin:18px 0}}.option{{background:#1b4546;color:#d6f5ef;border:1px solid #2b6463}}.option.selected{{background:#3de0c0;color:#082b2a}}form{{display:grid;grid-template-columns:1fr 1fr auto;gap:10px;align-items:end}}label{{display:flex;flex-direction:column;gap:6px;color:#b7d4ce;font-size:11px}}input,select{{border:1px solid #47736f;background:#0c2225;color:#fff;border-radius:7px;padding:10px;font:inherit}}@media(max-width:700px){{.summary,form{{display:block}}.summary .goals{{max-width:none;text-align:left;margin-top:12px}}form>*{{margin-top:10px;width:100%}}}}
.edit-charter{{margin-top:12px}}.edit-charter summary{{cursor:pointer;color:var(--accent);font-weight:700}}
.charter-edit-form{{display:grid;gap:8px;margin-top:10px}}.charter-edit-form textarea{{border:1px solid var(--line);border-radius:7px;padding:8px;font:inherit}}
.save-status{{font-size:11px;color:var(--muted)}}
.authorities{{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}}.authority{{font-size:11px;border-radius:99px;padding:4px 8px;background:var(--accent-bg);color:#087462}}
.authority.guidance{{background:#f1f0ea;color:#8a7a3a}}.authority small{{font-weight:700;margin-left:3px}}
.wizard .steps{{list-style:none;display:flex;gap:10px;padding:0;margin:0 0 16px;font-size:12px;color:#7fa8a3}}
.wizard .steps li.active{{color:#3de0c0;font-weight:700}}
.wizard [data-panel]{{display:grid;gap:10px}}.wizard pre{{background:#0c2225;padding:10px;border-radius:7px;color:#9ef5df}}
.wizard-status{{font-size:11px;color:#b7d4ce}}
.ops-panel-body{{display:grid;gap:10px;margin-top:10px}}
.ops-action-card{{border:1px solid var(--line);border-radius:10px;padding:12px;background:#fafbfc}}
.ops-action-form{{display:grid;grid-template-columns:1fr;gap:8px}}
.ops-action-header{{display:flex;flex-wrap:wrap;gap:8px;align-items:center}}
.ops-action-name{{font-weight:700;color:var(--ink);margin-right:auto}}
.ops-toggle-label{{display:inline-flex;flex-direction:row;align-items:center;gap:4px;color:var(--ink);font-size:12px}}
.ops-action-mode{{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:6px;padding:4px 8px;font-size:12px}}
.ops-action-meta{{display:flex;gap:12px;font-size:11px;color:var(--muted)}}
.ops-action-fields{{display:grid;gap:6px}}
.ops-field{{color:var(--muted);font-size:11px}}
.ops-field input{{border:1px solid var(--line);background:#fff;color:var(--ink);padding:6px 8px}}
.ops-action-footer{{display:flex;align-items:center;gap:8px}}
.ops-save-btn{{padding:6px 12px;font-size:12px}}
.ops-save-status{{font-size:11px;color:var(--muted)}}
.ops-banner-warning{{background:#fff8e6;border:1px solid #f0c36d;color:#7a5600;border-radius:8px;padding:8px 10px;font-size:12px}}
.ops-low-signal{{background:#f1f0ea;color:#8a7a3a;border-radius:99px;padding:2px 8px;font-size:11px}}
.ops-proposal{{font-size:12px;padding-top:6px;border-top:1px dashed var(--line);display:flex;justify-content:space-between;gap:8px}}
.ops-proposal-provenance{{color:var(--muted);font-size:11px}}
</style></head><body><main>
<div class="eyebrow">Vizor / Agent Studio</div><h1>Agent Studio</h1>
<p class="subtitle">Workspace <strong>{workspace_name}</strong> — durable identities with visible ownership.</p>
{studio_panels}
<section class="summary"><div><strong>Workspace Persona &amp; Goals</strong><span>{len(agents)} active role(s) · governed by living charters</span></div><div class="goals"><strong>Active goals</strong><span>{goal_summary}</span></div></section>
<section><div class="section-head"><h2>Roles</h2><span>{len(agents)} active</span></div><div class="grid">{cards_html}</div></section>
<section class="drawer" id="provision"><h2>Add a role</h2>
<div class="wizard" id="ftue-wizard">
  <ol class="steps">
    <li data-step="1" class="active">1. Function family</li>
    <li data-step="2">2. Fields</li>
    <li data-step="3">3. Escalation scope</li>
    <li data-step="4">4. Identity</li>
    <li data-step="5">5. Review</li>
  </ol>
  <form id="ftue-form" onsubmit="return window.__submitFtue(event)">
    <div data-panel="1">
      <label>Function family
        <select name="role">
          <option value="dev">dev — delivery</option>
          <option value="qa">qa — quality/trust</option>
          <option value="secops">secops — quality/trust</option>
          <option value="tpm">tpm — planning/release</option>
          <option value="pm">pm — product/planning</option>
          <option value="architect">architect — architecture</option>
          <option value="maintainer">maintainer — platform</option>
          <option value="infra-devops">infra-devops — platform</option>
          <option value="designer">designer — experience</option>
          <option value="marketing">marketing — experience</option>
        </select>
      </label>
      <button type="button" onclick="window.__ftueNext(1)">Next</button>
    </div>
    <div data-panel="2" hidden>
      <label>Mandate (free text)<textarea name="mandate" rows="3"></textarea></label>
      <label>Durability
        <select name="durability"><option value="durable">durable</option><option value="dispatch-only">dispatch-only</option><option value="session-only">session-only</option></select>
      </label>
      <button type="button" onclick="window.__ftueNext(2)">Next</button>
    </div>
    <div data-panel="3" hidden>
      <p>Escalation triggers and veto scope are refined after activation, in the
         BAU charter editor above — this step confirms you understand the role
         activates with its taxonomy default scope (spec §2).</p>
      <button type="button" onclick="window.__ftueNext(3)">Next</button>
    </div>
    <div data-panel="4" hidden>
      <p>After activation, select the role in Agent Studio to provision its GitHub App.</p>
      <pre id="ftue-identity-cmd">synlynk identity init --role &lt;role&gt;</pre>
      <button type="button" onclick="window.__ftueNext(4)">Next</button>
    </div>
    <div data-panel="5" hidden>
      <p>Review your selections, then activate.</p>
      <button type="submit" class="primary">Activate role</button>
    </div>
  </form>
  <p class="wizard-status" aria-live="polite"></p>
</div>
</section>
</main>
<script>
window.__ftueNext = function(fromStep) {{
  document.querySelector('[data-panel="' + fromStep + '"]').hidden = true;
  document.querySelector('[data-panel="' + (fromStep + 1) + '"]').hidden = false;
  document.querySelectorAll(".steps li").forEach(li => li.classList.remove("active"));
  document.querySelector('[data-step="' + (fromStep + 1) + '"]').classList.add("active");
  if (fromStep + 1 === 4) {{
    const role = document.querySelector('[name="role"]').value;
    document.getElementById("ftue-identity-cmd").textContent = "synlynk identity init --role " + role;
  }}
}};
window.__submitFtue = function(ev) {{
  ev.preventDefault();
  const form = ev.target;
  const status = document.querySelector(".wizard-status");
  const body = {{
    role: form.role.value,
    durability: form.durability.value,
    mandate: form.mandate.value,
  }};
  status.textContent = "activating...";
  const headers = window.vizorAuthHeaders
    ? window.vizorAuthHeaders({{"Content-Type": "application/json"}})
    : {{"Content-Type": "application/json"}};
  fetch("roles/create", {{
    method: "POST",
    headers: headers,
    body: JSON.stringify(body),
  }}).then(r => r.json()).then(result => {{
    status.textContent = result.ok
      ? "activated as " + result.agent_id + " — reload to see it in Roles"
      : "error: " + result.error;
  }}).catch(() => {{ status.textContent = "network error"; }});
  return false;
}};
window.__submitCharterEdit = function(ev) {{
  ev.preventDefault();
  const form = ev.target;
  const status = form.querySelector(".save-status");
  const body = {{
    agent_id: form.dataset.agentId,
    parent_revision: parseInt(form.dataset.revision, 10),
    preview: ev.submitter?.name === "preview",
  }};
  for (const field of ["mandate", "display_name", "description", "cycle_sla_hours"]) {{
    const value = form.elements[field].value.trim();
    if (!value) continue;
    try {{
      body[field] = field === "cycle_sla_hours" ? JSON.parse(value) : value;
    }} catch {{
      status.textContent = "Enter cycle SLA hours as a JSON object";
      return false;
    }}
  }}
  const confirm = form.elements.confirm;
  const diff = form.querySelector(".charter-diff");
  confirm.disabled = true;
  if (!body.preview && form.dataset.preview !== JSON.stringify({{...body, preview: true}})) return false;
  status.textContent = body.preview ? "Preparing preview..." : "Saving...";
  const headers = window.vizorAuthHeaders
    ? window.vizorAuthHeaders({{"Content-Type": "application/json"}})
    : {{"Content-Type": "application/json"}};
  fetch("roles/charter/update", {{
    method: "POST",
    headers: headers,
    body: JSON.stringify(body),
  }}).then(r => r.json()).then(result => {{
    if (result.ok) {{
      if (body.preview) {{
        diff.textContent = result.diff || "No changes";
        form.dataset.preview = JSON.stringify(body);
        confirm.disabled = !result.diff;
        return;
      }}
      status.textContent = "saved (rev " + result.revision + ") — reload to see it live";
      form.dataset.revision = result.revision;
    }} else {{
      status.textContent = "error: " + result.error;
    }}
  }}).catch(() => {{ status.textContent = "network error"; }});
  return false;
}};
document.querySelectorAll(".charter-edit-form").forEach(form => {{
  form.addEventListener("input", () => {{
    form.elements.confirm.disabled = true;
    form.querySelector(".charter-diff").textContent = "";
  }});
}});
window.__submitRoleOpsUpdate = function(ev) {{
  ev.preventDefault();
  const form = ev.target;
  const panel = form.closest(".ops-panel");
  const status = form.querySelector(".ops-save-status");
  const role = panel ? panel.dataset.role : "";
  const action = form.dataset.action || "";
  const updates = {{}};
  form.querySelectorAll("input, select").forEach(el => {{
    if (!el.name) return;
    if (el.type === "checkbox") {{
      updates[el.name] = Boolean(el.checked);
    }} else if (el.placeholder === "comma-separated") {{
      updates[el.name] = el.value.split(",").map(s => s.trim()).filter(Boolean);
    }} else {{
      updates[el.name] = el.value;
    }}
  }});
  status.textContent = "saving...";
  const headers = window.vizorAuthHeaders
    ? window.vizorAuthHeaders({{"Content-Type": "application/json"}})
    : {{"Content-Type": "application/json"}};
  fetch("api/roles/ops/update", {{
    method: "POST",
    headers: headers,
    body: JSON.stringify({{role: role, action: action, updates: updates}}),
  }}).then(r => r.json()).then(result => {{
    status.textContent = result.ok
      ? "saved (" + (result.config && result.config.mode ? result.config.mode : "ok") + ")"
      : "error: " + (result.error || "failed");
  }}).catch(() => {{ status.textContent = "network error"; }});
  return false;
}};
</script>
{live}</body></html>"""

