"""Local Vizor HTTP server, request handler, and ``synlynk viz`` command."""
import html
import json
import os
import re
import sqlite3
import sys
import threading
import time
import uuid
import http.server
from pathlib import Path
from synlynk.viz.constants import DEFAULT_PORT
from synlynk.viz.onboarding import generate_onboarding_html, handle_github_app_conversion
from synlynk.viz.source import _get_source_slice
def _pkg():
    """Package namespace tests and the Vizor daemon rebind."""
    import synlynk.viz as viz
    return viz


def save_viz_note(notes_path, payload: dict) -> dict:
    """Write one note into VIZ_NOTES_PATH (existing sidecar, not a second store)."""
    notes_path = Path(notes_path)
    notes = {}
    if notes_path.exists():
        try:
            notes = json.loads(notes_path.read_text())
        except json.JSONDecodeError:
            notes = {}
    element_id = (payload or {}).get("id", "")
    if not element_id:
        raise ValueError("Missing id")
    notes[element_id] = {
        "text": payload.get("text", ""),
        "tags": payload.get("tags", []),
        "state": payload.get("state", "info"),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    notes_path.write_text(json.dumps(notes, indent=2))
    return {"ok": True}


def capture_vizor_intent(payload: dict, conn=None) -> dict:
    from synlynk.intent import capture_intent
    return capture_intent(
        (payload or {}).get("text"), source="vizor",
        context=(payload or {}).get("context"), conn=conn,
    )

def _pilot_page(view, query, workspace):
    from html import escape
    from urllib.parse import urlencode

    from synlynk.hud import CYCLES
    from synlynk.viz import data

    def cell(value):
        return "&mdash;" if value is None else escape(str(value))

    def link(field, value):
        if value is None:
            return cell(value)
        return f'<a href="jobs.html?{urlencode({field: value})}">{cell(value)}</a>'

    def table(title, headers, rows, empty):
        if not rows:
            return f"<section><h2>{title}</h2><p>{empty}</p></section>"
        headings = "".join(f"<th scope='col'>{cell(label)}</th>" for label in headers)
        body = "".join("<tr>" + "".join(f"<td>{item}</td>" for item in row) + "</tr>" for row in rows)
        return f"<section><h2>{title}</h2><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></section>"

    if view == "status":
        title = "Fleet Status &amp; Resident Lanes"
        fleet = data.status_view(workspace=workspace)
        attached, total, mode, sentinels, local, stale = fleet.summary
        metrics = (("Attached", f"{cell(attached)} / {cell(total)}"), ("Dispatch mode", cell(mode)),
                   ("Active sentinels", cell(sentinels)), ("Local worktrees", cell(local)),
                   ("Potentially stale", cell(stale)))
        content = '<dl class="summary">' + "".join(
            f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in metrics
        ) + "</dl>"
        content += table(
            "Resident Lane Sessions",
            ("Lane", "Session", "State", "Access Route", "Harness", "Role", "Heartbeat", "Weekly Spend / Cap"),
            [(link("lane", lane), *map(cell, (session, state, route, harness, role)),
              f"{age}s ago" if age is not None else cell(None), f"{cell(spend)} / {cell(cap)}")
             for lane, session, state, route, harness, role, age, spend, cap in fleet.sessions],
            "No resident sessions from lane_registry and sessions. Start a resident session with "
            "<code>synlynk lane run</code> when lane support is available.",
        )
        content += table(
            "Harnesses &amp; GOVERNS Cycle Capability",
            ("Harness", "Availability", "Tier", "Version", "Attach 24h", "Complete 24h", "Adherence",
             *(cycle.title() for cycle in CYCLES)),
            [(link("harness", row[0]), *map(cell, row[1:])) for row in fleet.harnesses],
            "No harness data from <code>synlynk status --json</code>. "
            "Run <code>synlynk status --json</code> to check fleet status.",
        )
    else:
        title = "Jobs &amp; Lane Execution"
        fields = ("lane", "harness", "agent", "status")
        filters = {name: query.get(name, [""])[0] for name in fields}
        jobs = data.jobs_view(**filters, workspace=workspace)
        content = '<form method="get">' + "".join(
            f'<label>{name.title()} <input name="{name}" value="{cell(data._pilot_label(value) or "")}"></label>'
            for name, value in filters.items()
        ) + '<button>Filter</button> <a href="jobs.html">Clear</a></form>'
        content += table(
            "Recent Dispatch &amp; Lane Jobs",
            ("Job ID", "Status", "Lane / Session", "Harness / Role", "Agent", "Type / Purpose",
             "Story", "Enqueued → Completed", "Exit", "Handoffs"),
            [(cell(job), link("status", status), f'{link("lane", lane)}<br>{cell(session)}',
              f'{link("harness", harness)} / {cell(role)}', link("agent", agent),
              f"{cell(kind)} / {cell(purpose)}", cell(story),
              f"{cell(enqueued)} → {cell(completed)}", cell(exit_code), cell(handoffs))
             for job, status, lane, session, harness, role, agent, kind, purpose, story,
             enqueued, completed, exit_code, handoffs in jobs.rows],
            "No jobs match these filters." if jobs.has_jobs else
            "No jobs in daemon_jobs. Queue a job with <code>synlynk dispatch</code>.",
        )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Vizor</title>
<style>
body {{ margin:0;background:#f6f8fa;color:#1f2328;font:14px/1.5 system-ui,sans-serif }}
nav,section,form,dl div {{ background:white;border:1px solid #d8dee4;padding:1rem }}
nav {{ display:flex;gap:1.5rem }}
main {{ max-width:1440px;margin:auto;padding:1.5rem }}
a {{ color:#087462 }} section,dl div,form {{ border-radius:8px }}
section {{ margin:1rem 0;overflow:auto }} h2 {{ margin-top:0;font-size:1rem }}
.summary,form {{ display:flex;gap:1rem;flex-wrap:wrap }} dd {{ margin:0;font-size:1.35rem }}
table {{ width:100%;border-collapse:collapse;text-align:left }}
th,td {{ padding:.6rem;border-bottom:1px solid #eaeef2;white-space:nowrap }}
th {{ background:#f1f5f9 }}
</style>
<nav aria-label="Vizor"><strong>synlynk Vizor</strong>
<a href="status.html">Status</a><a href="jobs.html">Jobs</a></nav>
<main><h1>{title}</h1>{content}</main></html>"""


class VizorHandler(http.server.SimpleHTTPRequestHandler):
    """Serves viz-cache/ and handles Vizor POST routes."""

    def __init__(self, *args, **kwargs):
        os.makedirs(_pkg().VIZ_CACHE_DIR, exist_ok=True)
        super().__init__(*args, directory=os.path.abspath(_pkg().VIZ_CACHE_DIR), **kwargs)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        return json.loads(body)

    def _drain_body(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except (TypeError, ValueError):
            length = 0
        if length > 0:
            self.rfile.read(length)

    def _authorize_write(self) -> bool:
        from synlynk.local_http_auth import authorize_local_request

        if self._studio_browser_write():
            return True
        ok, code, message = authorize_local_request(self.headers)
        if ok:
            return True
        self._drain_body()
        self.send_error(code, message)
        return False

    def _studio_origin(self) -> str:
        port = self.server.server_port
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return ""
        return f"http://{host}"

    def _studio_browser_write(self) -> bool:
        path = self.path.split("?", 1)[0]
        if not re.fullmatch(r"/(?:w/[a-zA-Z0-9_-]+/)?roles/(?:create|charter/update)", path):
            return False
        origin = self._studio_origin()
        return bool(
            origin and self.headers.get("Origin") == origin
            and self.headers.get("Sec-Fetch-Site") == "same-origin"
            and self.headers.get("X-Vizor-Studio") == "1"
        )

    def _send_json_ok(self, payload: dict):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def _resolve_workspace_repo_path(self, path: str) -> str:
        """Resolve a scoped API path to its registered workspace repository."""
        scoped_repo_path = getattr(self, "_workspace_repo_path", None)
        if scoped_repo_path:
            return scoped_repo_path
        slug = None
        if path.startswith("/w/"):
            slug = path.split("/", 3)[2]
        elif path.endswith("/api/board") or path.endswith("/api/roadmap_studio"):
            # The daemon's static workspace router rewrites /w/<slug>/... to
            # /<slug>/... before delegating to this handler.
            prefix = path.rsplit("/api/", 1)[0].strip("/")
            if prefix and "/" not in prefix:
                slug = prefix
        if slug:
            try:
                from synlynk.vizor_daemon import _registered_workspaces

                entry = _registered_workspaces().get(slug) or {}
                if entry.get("repo_path"):
                    return entry["repo_path"]
            except Exception:
                pass
        try:
            from synlynk.vizor_daemon import _registered_workspaces

            workspaces = _registered_workspaces()
            if "synlynk" in workspaces and workspaces["synlynk"].get("repo_path"):
                return workspaces["synlynk"]["repo_path"]
        except Exception:
            pass
        return "."

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        from synlynk.local_http_auth import local_browser_origin_ok

        headers = getattr(self, "headers", None)
        if not local_browser_origin_ok(headers):
            self.send_error(403, "forbidden origin")
            return

        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/roles.html", "/roles/status"):
            from secrets import token_urlsafe
            from synlynk.product_store import identity_slug_from_config
            from synlynk.viz.onboarding import GITHUB_WEB_BASE, ROLE_SLUG, studio_app_handoff
            from synlynk.viz.roles import studio_page, studio_roles

            roles = studio_roles(getattr(self, "_workspace_repo_path", "."), include_editor=path == "/roles.html")
            if path == "/roles/status":
                self._send_json_ok({"roles": [
                    {key: value for key, value in row.items() if key != "app_slug"}
                    for row in roles
                ]})
                return
            requested = parse_qs(parsed.query).get("role", [""])[0]
            selected = next((row for row in roles if row["role"] == requested), roles[0] if roles else None)
            state = token_urlsafe(24)
            repo = getattr(self, "_workspace_repo_path", ".")
            scope = getattr(self, "_studio_scope", "")
            workspace = getattr(self.server, "studio_slug", None) or identity_slug_from_config(repo)
            workspace = workspace if ROLE_SLUG.fullmatch(workspace or "") else "workspace"
            port = self.server.server_port
            handoff = (
                studio_app_handoff(
                    selected["role"], selected["app_status"], selected["app_slug"],
                    workspace, self._studio_origin() or f"http://127.0.0.1:{port}", state,
                    getattr(self.server, "github_web_base", GITHUB_WEB_BASE), scope,
                )
                if selected else "<p>No roles configured. Run <code>synlynk agent init</code>.</p>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            if selected:
                self.send_header("Set-Cookie", f"vizor_manifest={scope}.{selected['role']}.{state}; "
                                 "Path=/auth/callback; Max-Age=900; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(studio_page(roles, selected["role"] if selected else "", handoff, port).encode())
            return

        pilot = re.fullmatch(r"/(?:(?:w/)?([a-zA-Z0-9_-]+)/)?(status|jobs)\.html", path)
        if pilot:
            slug, view = pilot.groups()
            workspace = None
            if slug:
                from synlynk.vizor_daemon import resolve_workspace_context

                workspace = resolve_workspace_context(slug)
                if workspace is None:
                    self.send_error(404, "Workspace unavailable")
                    return
            html = _pilot_page(view, parse_qs(parsed.query), workspace)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
            return

        release_scope = re.fullmatch(r"/(?:w/)?([^/]+)/api/release_studio", path)
        if path == "/api/release_studio" or release_scope:
            from synlynk.release_candidate import CandidateError
            from synlynk.viz.release_studio import snapshot_candidate

            params = parse_qs(parsed.query, keep_blank_values=True)
            if release_scope:
                # A scoped URL always resolves its own registered workspace;
                # never fall back to a server-wide or different workspace.
                try:
                    from synlynk.vizor_daemon import _registered_workspaces

                    root = (_registered_workspaces().get(release_scope.group(1)) or {}).get("repo_path")
                except Exception:
                    root = None
            else:
                root = getattr(self, "_workspace_repo_path", None) or getattr(self.server, "workspace_repo_path", None)
            if set(params) != {"ref", "version"} or any(len(v) != 1 for v in params.values()):
                status, payload = 400, {"error": "ref and version are required; workspace overrides are not accepted"}
            elif not root:
                status, payload = (404 if release_scope else 422), {"error": "Workspace is unavailable"}
            else:
                try:
                    payload = {"candidate": snapshot_candidate(str(root), params["ref"][0], params["version"][0])}
                    status = 200
                except (ValueError, CandidateError):
                    status, payload = 422, {"error": "Candidate unavailable; check the repository, ref and version"}
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        if path == "/api/daemon/stream":
            serve_daemon_stream(self, repo_path=None)
            return

        if path in ("/api/source", "/api/v1/source") or path.endswith("/api/source"):
            params = parse_qs(parsed.query)
            file_param = params.get("file", [""])[0]
            start_p = params.get("start", [None])[0]
            end_p = params.get("end", [None])[0]
            slug_p = params.get("slug", [None])[0]

            s_line = int(start_p) if start_p and start_p.isdigit() else None
            e_line = int(end_p) if end_p and end_p.isdigit() else None

            repo_root = "."
            if slug_p:
                try:
                    from synlynk.state_registry import get_registered_product
                    entry = get_registered_product(slug_p)
                    if entry and entry.get("repo_path"):
                        repo_root = entry["repo_path"]
                except Exception:
                    pass

            res = _get_source_slice(repo_root, file_param, s_line, e_line)
            status_code = 200 if res["status"] == "ok" else res.get("code", 400)
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return

        if path in ("/graphify", "/graph"):
            self.send_response(302)
            self.send_header("Location", "/graphify.html")
            self.end_headers()
            return

        if path in ("/onboarding", "/onboarding/") or (path.startswith("/w/") and path.endswith("/onboarding")):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            port = getattr(self.server, "server_port", 27472)
            html = generate_onboarding_html(port=port)
            self.wfile.write(html.encode("utf-8"))
            return

        if path.startswith("/w/") and path.endswith("/api/onboarding/state"):
            slug = path.split("/")[2]
            try:
                from synlynk import open_state_db
                from synlynk.onboarding_state import get_or_create_session
                conn, _ = open_state_db()
                sess = get_or_create_session(conn, slug)
                self._send_json_ok(sess)
            except Exception as e:
                self.send_error(500, str(e))
            return

        if path in ("/onboarding/roles", "/onboarding/roles/"):
            # Resolve against the browser URL, including any workspace prefix
            # removed by the daemon before dispatching the request here.
            parent = "../../" if path.endswith("/") else "../"
            query = f"?{parsed.query}" if parsed.query else ""
            self.send_response(302)
            self.send_header("Location", f"{parent}roles.html{query}#provision")
            self.end_headers()
            return

        if path == "/auth/callback":
            from http.cookies import SimpleCookie
            from secrets import compare_digest
            from synlynk.viz.onboarding import GITHUB_API_BASE, ROLE_SLUG

            params = parse_qs(parsed.query)
            code = params.get("code", [""])[0]
            role = params.get("role", [""])[0]
            state = params.get("state", [""])[0]
            scope = getattr(self, "_studio_scope", "")
            role_page = f"/w/{scope}/roles.html" if scope else "/roles.html"
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            proof = cookie.get("vizor_manifest")
            if not ROLE_SLUG.fullmatch(role) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", state) or (
                proof is None or not compare_digest(proof.value.encode(), f"{scope}.{role}.{state}".encode())
            ):
                self.send_error(400, "Invalid manifest state")
                return
            if code:
                try:
                    handle_github_app_conversion(
                        code=code, role=role,
                        repo_root=getattr(self, "_workspace_repo_path", "."),
                        api_base=getattr(self.server, "github_api_base", GITHUB_API_BASE),
                    )
                    self.send_response(302)
                    self.send_header("Location", f"{role_page}?role={role}")
                    self.send_header("Set-Cookie", "vizor_manifest=; Path=/auth/callback; Max-Age=0")
                    self.end_headers()
                    return
                except Exception:
                    self.send_error(502, "GitHub App conversion failed")
                    return
            self.send_error(400, "Missing code query param")
            return

        if path == "/auth/sync":
            from synlynk.viz.onboarding import GITHUB_API_BASE, ROLE_SLUG

            params = parse_qs(parsed.query)
            role = params.get("role", [""])[0]
            if not ROLE_SLUG.fullmatch(role) or self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.send_error(400, "Invalid role")
                return
            if role:
                try:
                    from pathlib import Path
                    from synlynk.github_app_auth import _sign_jwt
                    from synlynk.graph_generation import atomic_write_text
                    from synlynk.product_store import resolve_github_apps_dir
                    from urllib.request import Request, urlopen
                    root = Path(getattr(self, "_workspace_repo_path", ".")).resolve()
                    apps_dir = resolve_github_apps_dir(str(root))
                    json_path = apps_dir / f"{role}.json"
                    app_json_path = apps_dir / role / f"{role}.app.json"
                    target_path = json_path if json_path.exists() else app_json_path
                    if target_path.exists():
                        conf = json.loads(target_path.read_text(encoding="utf-8"))
                        app_id = conf.get("app_id") or conf.get("id")
                        pem_path = conf.get("private_key_path")
                        if not pem_path or not os.path.exists(pem_path):
                            cand_pem = apps_dir / f"{role}.pem"
                            cand_pem2 = apps_dir / role / f"{role}.private-key.pem"
                            pem_path = str(cand_pem if cand_pem.exists() else cand_pem2)
                        if app_id and pem_path and os.path.exists(pem_path):
                            jwt = _sign_jwt(app_id, pem_path)
                            req = Request(
                                f"{getattr(self.server, 'github_api_base', GITHUB_API_BASE)}/app/installations",
                                headers={
                                    "Accept": "application/vnd.github+json",
                                    "Authorization": f"Bearer {jwt}",
                                    "X-GitHub-Api-Version": "2022-11-28",
                                    "User-Agent": "synlynk-viz",
                                }
                            )
                            with urlopen(req) as resp:
                                inst_payload = json.loads(resp.read().decode("utf-8"))
                            inst_list = inst_payload if isinstance(inst_payload, list) else inst_payload.get("installations", [])
                            if len(inst_list) == 1 and isinstance(inst_list[0], dict) and type(inst_list[0].get("id")) is int:
                                inst_id = inst_list[0]["id"]
                                from synlynk.identity_roles import record_role_installation
                                record_role_installation(role, inst_id, root)
                                conf["installation_id"] = inst_id
                                if json_path.exists() and target_path != json_path:
                                    jconf = json.loads(json_path.read_text(encoding="utf-8"))
                                    jconf["installation_id"] = inst_id
                                    json_path.write_text(json.dumps(jconf, indent=2) + "\n", encoding="utf-8")
                                if app_json_path.exists() and target_path != app_json_path:
                                    aconf = json.loads(app_json_path.read_text(encoding="utf-8"))
                                    aconf["installation_id"] = inst_id
                                    atomic_write_text(app_json_path, json.dumps(aconf, indent=2) + "\n")
                                atomic_write_text(target_path, json.dumps(conf, indent=2) + "\n")
                except Exception:
                    pass
            self.send_response(302)
            scope = getattr(self, "_studio_scope", "")
            role_page = f"/w/{scope}/roles.html" if scope else "/roles.html"
            self.send_header("Location", f"{role_page}?role={role}")
            self.end_headers()
            return

        if path == "/api/readiness/live":
            from synlynk.readiness import evaluate_readiness_matrix
            matrix = evaluate_readiness_matrix()
            self._send_json_ok(matrix)
            return

        if path == "/api/board" or path.endswith("/api/board"):
            from synlynk.board import board_data
            filters = parse_qs(parsed.query)
            try:
                payload = board_data(
                    repo_path=self._resolve_workspace_repo_path(path),
                    repo_id=(filters.get("repo_id") or [None])[0],
                    type_id=(filters.get("type_id") or [None])[0],
                    goal_id=(filters.get("goal_id") or [None])[0],
                )
            except (FileNotFoundError, sqlite3.OperationalError):
                payload = {"identity_slug": "", "cards": [], "filters": {"repos": [], "types": [], "goals": []}}
            self._send_json_ok(payload)
            return

        if path == "/api/board/proposals" or path.endswith("/api/board/proposals"):
            from synlynk.maintainer import load_maintainer_proposals
            repo_root = self._resolve_workspace_repo_path(path)
            raw = load_maintainer_proposals(repo_root=repo_root)
            proposals = [
                {
                    "title": p.get("title") or p.get("proposal_id") or "Proposal",
                    "gate": p.get("source") or "maintainer",
                    "status": p.get("action") or "staged",
                    "description": f"severity: {p.get('severity', 'normal')}",
                }
                for p in raw
            ]
            self._send_json_ok({"proposals": proposals})
            return

        if path == "/api/roadmap_studio" or path.endswith("/api/roadmap_studio"):
            from synlynk.roadmap_studio import studio_data
            try:
                payload = studio_data(repo_path=self._resolve_workspace_repo_path(path))
            except (FileNotFoundError, sqlite3.OperationalError):
                payload = {"tickets": [], "backlog": []}
            self._send_json_ok(payload)
            return

        scorecard_route = re.fullmatch(
            r"/(?:(?:w/)?(?!api/|w/)([a-zA-Z0-9_-]+)/)?(api/scorecard|scorecard(?:\.html)?)",
            path,
        )
        if scorecard_route:
            slug, route_kind = scorecard_route.groups()
            workspace = None
            if slug:
                from synlynk.vizor_daemon import resolve_workspace_context

                workspace = resolve_workspace_context(slug)
                if workspace is None:
                    self.send_error(404, "Workspace unavailable")
                    return
            else:
                workspace = getattr(self, "_workspace_context", None)

            from synlynk.viz.data import scorecard_data

            repo_path = (
                workspace.repo_path
                if workspace is not None
                else self._resolve_workspace_repo_path(path)
            )
            payload = scorecard_data(repo_path=repo_path, workspace=workspace)
            if route_kind == "api/scorecard":
                self._send_json_ok(payload)
                return

            from synlynk.viz.scorecard import generate_scorecard_html

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(generate_scorecard_html(payload).encode("utf-8"))
            return

        super().do_GET()

    def do_OPTIONS(self):
        clean_path = self.path.split("?")[0]
        valid_paths = ("/note", "/dispatch", "/approve", "/kill", "/architect-map/view-pref", "/roles/create", "/roles/charter/update", "/api/roles/ops/update", "/worktrees/clean", "/tools/install", "/api/tools/install", "/api/intent/capture", "/api/board/status", "/api/board/stage", "/graph/refresh", "/api/graph/refresh", "/api/v1/graph/refresh", "/api/roadmap_studio/approve", "/api/roadmap_studio/hold", "/api/roadmap_studio/revise", "/api/roadmap_studio/drop", "/api/roadmap_studio/reorder", "/api/roadmap_studio/pin")
        if clean_path not in valid_paths and not clean_path.endswith("/api/graph/refresh") and not clean_path.endswith("/api/tools/install") and not clean_path.endswith("/api/roles/ops/update") and not clean_path.endswith("/roles/create") and not clean_path.endswith("/roles/charter/update"):
            self.send_error(404)
            return
        self.send_response(204)
        self.end_headers()

    def do_POST(self):
        if not self._authorize_write():
            return
        clean_path = self.path.split("?")[0]
        if clean_path == "/note":
            self._handle_note_request()
        elif clean_path == "/dispatch":
            self._handle_dispatch_request()
        elif clean_path == "/approve":
            self._handle_approve_request()
        elif clean_path == "/kill":
            self._handle_kill_request()
        elif clean_path == "/architect-map/view-pref":
            self._handle_view_pref_request()
        elif clean_path == "/roles/create" or clean_path.endswith("/roles/create"):
            self._handle_role_create_request()
        elif clean_path == "/roles/charter/update" or clean_path.endswith("/roles/charter/update"):
            self._handle_charter_update_request()
        elif clean_path == "/api/roles/ops/update" or clean_path.endswith("/api/roles/ops/update"):
            self._handle_role_ops_update_request()
        elif clean_path == "/worktrees/clean":
            self._handle_worktree_clean_request()
        elif clean_path in ("/tools/install", "/api/tools/install") or clean_path.endswith("/api/tools/install"):
            self._handle_tool_install_request()
        elif clean_path.startswith("/w/") and clean_path.endswith("/api/onboarding/step"):
            self._handle_onboarding_step(clean_path)
        elif clean_path.startswith("/w/") and clean_path.endswith("/api/onboarding/topology/confirm"):
            self._handle_onboarding_topology_confirm(clean_path)
        elif clean_path == "/api/board/status" or clean_path.endswith("/api/board/status"):
            self._handle_board_status_request()
        elif clean_path == "/api/intent/capture" or clean_path.endswith("/api/intent/capture"):
            self._handle_intent_capture_request(clean_path)
        elif clean_path == "/api/board/stage" or clean_path.endswith("/api/board/stage"):
            self._handle_board_stage_request()
        elif clean_path == "/api/roadmap_studio/approve" or clean_path.endswith("/api/roadmap_studio/approve"):
            self._handle_roadmap_studio_approve_request()
        elif clean_path == "/api/roadmap_studio/hold" or clean_path.endswith("/api/roadmap_studio/hold"):
            self._handle_roadmap_studio_hold_request()
        elif clean_path == "/api/roadmap_studio/revise" or clean_path.endswith("/api/roadmap_studio/revise"):
            self._handle_roadmap_studio_revise_request()
        elif clean_path == "/api/roadmap_studio/drop" or clean_path.endswith("/api/roadmap_studio/drop"):
            self._handle_roadmap_studio_drop_request()
        elif clean_path == "/api/roadmap_studio/reorder" or clean_path.endswith("/api/roadmap_studio/reorder"):
            self._handle_roadmap_studio_reorder_request()
        elif clean_path == "/api/roadmap_studio/pin" or clean_path.endswith("/api/roadmap_studio/pin"):
            self._handle_roadmap_studio_pin_request()
        elif clean_path in ("/graph/refresh", "/api/graph/refresh", "/api/v1/graph/refresh") or clean_path.endswith("/api/graph/refresh"):
            self._handle_graph_refresh_request()
        else:
            self.send_error(404)

    def _handle_onboarding_step(self, path):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(body.decode("utf-8"))
            target_stage = data.get("stage")
            payload = data.get("payload")
            slug = path.split("/")[2]
            from synlynk import open_state_db
            from synlynk.onboarding_state import (
                STAGE_S10_BUILD_EXPERIENCE,
                get_or_create_session,
                advance_stage,
            )
            conn, _ = open_state_db()
            sess = get_or_create_session(conn, slug)
            if target_stage == STAGE_S10_BUILD_EXPERIENCE:
                from synlynk import get_state_db_path
                from synlynk.first_win_loop import execute_first_win_cycle

                prompt = (payload or {}).get("prompt", "Complete the discovered first-win task.")
                new_sess = execute_first_win_cycle(
                    get_state_db_path(), slug, prompt
                )
            else:
                new_sess = advance_stage(conn, sess["session_id"], target_stage, payload)
            self._send_json_ok(new_sess)
        except Exception as e:
            self.send_error(500, str(e))

    def _resolve_onboarding_target_path(self, slug: str, body: dict) -> str:
        """Resolve the filesystem path used for topology discovery."""
        target = body.get("target_path") or body.get("path")
        if target:
            return target
        try:
            from synlynk.state_registry import get_registered_product
            entry = get_registered_product(slug)
            if entry and entry.get("repo_path"):
                return entry["repo_path"]
        except Exception:
            pass
        try:
            from synlynk.vizor_daemon import _registered_workspaces
            workspaces = _registered_workspaces()
            if slug in workspaces and workspaces[slug].get("repo_path"):
                return workspaces[slug]["repo_path"]
        except Exception:
            pass
        return os.getcwd()

    def _handle_onboarding_topology_confirm(self, path):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                payload = {}
            slug = path.split("/")[2]
            from synlynk import open_state_db
            from synlynk.onboarding_state import (
                get_or_create_session,
                propose_topology,
                confirm_topology,
                discover_and_confirm_topology,
            )
            conn, _ = open_state_db()
            sess = get_or_create_session(conn, slug)

            # Control keys for discovery; anything else is an explicit topology.
            control_keys = {"target_path", "path", "discover"}
            explicit = {k: v for k, v in payload.items() if k not in control_keys}
            target_path = self._resolve_onboarding_target_path(slug, payload)
            force_discover = bool(payload.get("discover")) or not explicit

            if force_discover:
                # Gap closed by Task 5 / gh:#2310: confirm_topology expects a
                # pre-existing topology; discovery was never called. Run the
                # evidence-scored engine first, then feed its candidate in.
                new_sess = discover_and_confirm_topology(
                    conn, sess["session_id"], target_path
                )
            else:
                # User override: still record the discovered candidate for audit,
                # then persist the explicit confirmation.
                try:
                    propose_topology(conn, sess["session_id"], target_path)
                except Exception:
                    pass
                new_sess = confirm_topology(conn, sess["session_id"], explicit)
            self._send_json_ok(new_sess)
        except Exception as e:
            self.send_error(500, str(e))

    def _handle_graph_refresh_request(self):
        try:
            from synlynk.scan import _run_graphify_extract
            clean_path = self.path.split("?")[0]
            slug = None
            if clean_path.startswith("/w/"):
                parts = clean_path.strip("/").split("/")
                if len(parts) >= 2:
                    slug = parts[1]
            elif clean_path.startswith("/"):
                parts = clean_path.strip("/").split("/")
                if len(parts) >= 3 and parts[-2] == "api" and parts[-1] == "refresh":
                    slug = parts[0]

            repo_root = None
            if slug:
                try:
                    from synlynk.vizor_daemon import _registered_workspaces
                    workspaces = _registered_workspaces()
                    if slug in workspaces:
                        repo_root = workspaces[slug].get("repo_path")
                except Exception:
                    pass

            if not repo_root:
                repo_root = os.getcwd()

            success = _run_graphify_extract(repo_root)
            if not success:
                self.send_error(500, "Graph extraction failed or tool unavailable")
                return

            port = getattr(self.server, "server_port", 8721) if hasattr(self, "server") else 8721
            if slug:
                try:
                    from synlynk.vizor_daemon import refresh_workspace, _registered_workspaces
                    workspaces = _registered_workspaces()
                    if slug in workspaces:
                        db_path = workspaces[slug].get("canonical_path")
                        if db_path and os.path.isfile(db_path):
                            try:
                                import sqlite3
                                from synlynk.viz_views import build_workspace_views_snapshot
                                conn = sqlite3.connect(db_path)
                                build_workspace_views_snapshot(conn, repo_root)
                                conn.commit()
                                conn.close()
                            except Exception:
                                pass
                        refresh_workspace(slug, workspaces[slug], port)
                except Exception:
                    pass
            else:
                try:
                    views_conn = _pkg()._get_db()
                    try:
                        from synlynk.viz_views import build_workspace_views_snapshot
                        build_workspace_views_snapshot(views_conn, repo_root)
                        if hasattr(views_conn, "commit"):
                            views_conn.commit()
                    finally:
                        views_conn.close()
                except Exception:
                    pass
                try:
                    data = _pkg().generate_viz_data()
                    _pkg()._write_cache(data, port)
                except Exception:
                    pass

            self._send_json_ok({"status": "ok", "message": "Knowledge graph successfully extracted and refreshed", "workspace": slug or "default"})
        except Exception as exc:
            self.send_error(500, str(exc))

    def _handle_board_status_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.board import update_status
            result = update_status(payload.get("story_id"), payload.get("status"))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_board_stage_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.board import update_stage
            result = update_stage(payload.get("story_id"), payload.get("stage"))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_roadmap_studio_approve_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.roadmap_studio import approve_ticket
            result = approve_ticket(payload.get("ticket_id"), repo_path=self._resolve_workspace_repo_path(self.path))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_roadmap_studio_hold_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.roadmap_studio import hold_ticket
            result = hold_ticket(payload.get("ticket_id"), repo_path=self._resolve_workspace_repo_path(self.path))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_roadmap_studio_revise_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.roadmap_studio import revise_ticket
            result = revise_ticket(payload.get("ticket_id"), payload.get("instructions", ""), repo_path=self._resolve_workspace_repo_path(self.path))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_roadmap_studio_drop_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.roadmap_studio import drop_story
            result = drop_story(payload.get("story_id"), repo_path=self._resolve_workspace_repo_path(self.path))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_roadmap_studio_reorder_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.roadmap_studio import reorder_stories
            result = reorder_stories(payload.get("ticket_id"), payload.get("ordered_story_ids") or [], repo_path=self._resolve_workspace_repo_path(self.path))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_roadmap_studio_pin_request(self):
        try:
            payload = self._read_json_body()
            from synlynk.roadmap_studio import pin_story
            result = pin_story(payload.get("ticket_id"), payload.get("story_id"), repo_path=self._resolve_workspace_repo_path(self.path))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc) or "Invalid JSON")
            return
        except KeyError as exc:
            self.send_error(404, str(exc))
            return
        except FileNotFoundError as exc:
            self.send_error(404, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_tool_install_request(self):
        from urllib.parse import parse_qs
        from synlynk.tool_installer import install_tool

        content_type = self.headers.get("Content-Type", "")
        tool_name = "graphify"
        if "application/json" in content_type:
            try:
                payload = self._read_json_body()
                tool_name = payload.get("tool", "graphify")
            except (json.JSONDecodeError, TypeError, ValueError):
                self.send_error(400, "Invalid JSON")
                return
        else:
            try:
                length = int(self.headers.get("Content-Length", 0) or 0)
                body = self.rfile.read(length).decode("utf-8") if length > 0 else ""
                params = parse_qs(body)
                tool_name = params.get("tool", ["graphify"])[0]
            except Exception:
                tool_name = "graphify"

        try:
            ok = install_tool(tool_name)
        except Exception:
            ok = False

        if "application/json" in content_type:
            self._send_json_ok({"ok": ok, "tool": tool_name})
        else:
            self.send_response(302)
            status_param = "success" if ok else "failed"
            self.send_header("Location", f"/onboarding?installed={tool_name}&status={status_param}")
            self.end_headers()

    def _handle_worktree_clean(self, payload: dict) -> dict:
        """Run the guarded worktree cleaner and return a small UI-friendly result."""
        from synlynk.worktree import cmd_worktree_clean

        apply = bool(payload.get("apply")) and not bool(payload.get("dry_run"))
        output = cmd_worktree_clean(apply=apply, json_output=True)
        if isinstance(output, dict):
            details = output
            output = json.dumps(output)
        else:
            details = None
        try:
            details = details or json.loads(output)
        except (TypeError, json.JSONDecodeError):
            details = {}
        if apply:
            cleaned_count = len(details.get("results") or [])
        else:
            cleaned_count = int(details.get("would_remove", 0) or 0)
        return {
            "ok": True,
            "dry_run": not apply,
            "cleaned_count": cleaned_count,
            "output": output,
        }

    def _handle_worktree_clean_request(self):
        try:
            payload = self._read_json_body()
        except (json.JSONDecodeError, TypeError, ValueError):
            self.send_error(400, "Invalid JSON")
            return
        try:
            result = self._handle_worktree_clean(payload)
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_role_create(self, payload: dict) -> dict:
        """Provision a role identity and its first living charter."""
        from synlynk import agent_store, agent_cli, charter_schema
        from synlynk.viz.write_routes import replace_instructions

        role = str(payload.get("role") or "").strip().lower()
        durability = str(payload.get("durability") or "durable").strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,48}", role):
            return {"ok": False, "error": "role must be a lowercase slug"}
        if durability not in charter_schema.VALID_DURABILITY:
            return {"ok": False, "error": "invalid durability"}
        for entry in agent_store.list_agents():
            for alias in entry.get("aliases", []):
                if alias.get("kind") == "role_slug" and alias.get("value") == role:
                    return {"ok": True, "agent_id": entry.get("agent_id"), "existing": True}
        agent_id = f"{role}-{uuid.uuid4().hex[:10]}"
        seed = agent_cli.SEED_CHARTERS.get(role)
        if seed:
            charter = re.sub(r"^durability: .*?$", f"durability: {durability}", seed, count=1, flags=re.MULTILINE)
        else:
            charter = (
                "---\n"
                "schema_version: 1\n"
                "role: dev\n"
                f'description: "Workspace role {role}"\n'
                f"durability: {durability}\n"
                "tools: []\ncredentials: []\n"
                "---\n\n"
                "## Instructions\n\n"
                f"Act as the {role} workspace persona according to the approved task brief.\n\n"
                "## Authority & Escalation\n\n"
                "Operate within workspace policy and escalate decisions outside the brief.\n\n"
                "## Workflow Ownership\n\n"
                f"Own work assigned to the {role} role.\n"
            )
        mandate = str(payload.get("mandate") or "").strip()
        if mandate:
            try:
                charter = replace_instructions(charter, mandate)
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
        charter_schema.validate_charter(charter)
        agent_store.register_agent(agent_id, [{"kind": "role_slug", "value": role}])
        agent_store.propose_charter_revision(
            agent_id, charter, actor="vizor", parent_revision=0, actor_type="human",
        )
        return {"ok": True, "agent_id": agent_id}

    def _handle_role_create_request(self):
        try:
            payload = self._read_json_body()
        except (json.JSONDecodeError, TypeError, ValueError):
            self.send_error(400, "Invalid JSON")
            return
        try:
            result = self._handle_role_create(payload)
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_charter_update(self, payload: dict) -> dict:
        """Preview or save an allowlisted charter edit."""
        from difflib import unified_diff
        from synlynk import agent_store
        from synlynk.viz.write_routes import CHARTER_FIELDS, apply_charter_fields, public_charter_text

        if payload.keys() - ({"agent_id", "parent_revision", "preview"} | CHARTER_FIELDS):
            return {"ok": False, "error": "Unsupported charter field"}
        if not payload.keys() & CHARTER_FIELDS:
            return {"ok": False, "error": "No charter fields supplied"}
        agent_id = str(payload.get("agent_id") or "").strip()
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", agent_id):
            return {"ok": False, "error": "Invalid agent ID"}
        parent_revision = payload.get("parent_revision")
        if type(parent_revision) is not int or parent_revision < 0:
            return {"ok": False, "error": "parent_revision must be an integer"}

        content, current_revision = agent_store.read_charter(agent_id)
        if not content and current_revision == 0:
            from synlynk import agent_cli
            role_slug = ""
            for entry in agent_store.list_agents():
                if entry.get("agent_id") == agent_id:
                    role_slug = next(
                        (a.get("value", "") for a in (entry.get("aliases") or []) if a.get("kind") == "role_slug"),
                        "",
                    )
                    break
            content = agent_cli.SEED_CHARTERS.get(role_slug, "")
        if current_revision != parent_revision:
            return {
                "ok": False,
                "error": f"conflict: charter has moved to revision {current_revision}, "
                         f"reload before editing",
            }

        try:
            new_content = apply_charter_fields(content, payload)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if payload.get("preview") is True:
            return {"ok": True, "diff": public_charter_text("\n".join(unified_diff(
                content.splitlines(), new_content.splitlines(), n=0, lineterm="",
            )))}

        try:
            new_revision = agent_store.propose_charter_revision(
                agent_id, new_content, actor="vizor", parent_revision=parent_revision,
                actor_type="human",
            )
        except agent_store.RevisionConflictError as exc:
            return {"ok": False, "error": f"conflict: {exc}"}
        return {"ok": True, "revision": new_revision}

    def _handle_charter_update_request(self):
        try:
            payload = self._read_json_body()
        except (json.JSONDecodeError, TypeError, ValueError):
            self.send_error(400, "Invalid JSON")
            return
        try:
            result = self._handle_charter_update(payload)
        except Exception:
            self.send_error(500, "Charter update failed")
            return
        self._send_json_ok(result)

    def _handle_role_ops_update_request(self):
        try:
            payload = self._read_json_body()
        except (json.JSONDecodeError, TypeError, ValueError):
            self.send_error(400, "Invalid JSON")
            return
        try:
            import synlynk.maintainer  # noqa: F401 - ensures maintainer actions are registered
            from synlynk.maintainer_registry import save_action_config

            role = str(payload.get("role") or "")
            action = str(payload.get("action") or "")
            updates = payload.get("updates")
            if not role or not action or not isinstance(updates, dict):
                raise ValueError("role, action, and updates dict are required")
            config = save_action_config(role, action, updates, repo_root=".")
        except (KeyError, ValueError) as exc:
            self.send_error(400, str(exc))
            return
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok({"ok": True, "config": config})

    def _handle_note_request(self):
        try:
            note = self._read_json_body()
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return
        try:
            result = save_viz_note(_pkg().VIZ_NOTES_PATH, note)
        except ValueError as exc:
            self.send_error(400, str(exc))
            return
        self._send_json_ok(result)

    def _handle_intent_capture_request(self, path):
        try:
            payload = self._read_json_body()
            context = dict(payload.get("context") or {})
            context.setdefault("repo_path", self._resolve_workspace_repo_path(path))
            result = capture_vizor_intent({**payload, "context": context})
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.send_error(400, str(exc))
            return
        self._send_json_ok(result)

    def _handle_dispatch(self, payload: dict) -> dict:
        from synlynk import uxcore

        agent = payload.get("agent", "codex")
        task = payload.get("task", "")
        result = uxcore.dispatch(agent=agent, task=task)
        return {"ok": result.ok, "message": result.message, "job_id": result.job_id}

    def _handle_dispatch_request(self):
        try:
            payload = self._read_json_body()
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return
        if not payload.get("task"):
            self.send_error(400, "Missing task")
            return
        try:
            result = self._handle_dispatch(payload)
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_approve(self, payload: dict) -> dict:
        from synlynk import uxcore

        approve_kwargs = {"pr_number": payload["pr_number"]}
        if payload.get("story_id"):
            approve_kwargs["story_id"] = payload["story_id"]
        result = uxcore.approve_pr(**approve_kwargs)
        return {"ok": result.ok, "message": result.message, "job_id": result.job_id}

    def _handle_approve_request(self):
        try:
            payload = self._read_json_body()
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return
        if not payload.get("pr_number"):
            self.send_error(400, "Missing pr_number")
            return
        try:
            result = self._handle_approve(payload)
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_kill(self, payload: dict) -> dict:
        from synlynk import uxcore

        result = uxcore.kill_job(job_id=payload["job_id"])
        return {"ok": result.ok, "message": result.message, "job_id": result.job_id}

    def _handle_kill_request(self):
        try:
            payload = self._read_json_body()
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return
        if not payload.get("job_id"):
            self.send_error(400, "Missing job_id")
            return
        try:
            result = self._handle_kill(payload)
        except Exception as exc:
            self.send_error(500, str(exc))
            return
        self._send_json_ok(result)

    def _handle_view_pref(self, payload: dict) -> dict:
        view = payload.get("view", "graph")
        config = {}
        config_path = ".synlynk/config.json"
        if os.path.exists(config_path):
            with open(config_path) as f:
                try:
                    config = json.load(f)
                except json.JSONDecodeError:
                    config = {}
        config.setdefault("vizor", {})["architect_map_view"] = view
        os.makedirs(".synlynk", exist_ok=True)
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)
        return {"ok": True}

    def _handle_view_pref_request(self):
        try:
            payload = self._read_json_body()
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return
        result = self._handle_view_pref(payload)
        self._send_json_ok(result)

    def log_message(self, format, *args):
        pass  # suppress request logs


def _server_is_running() -> bool:
    meta_path = _pkg().VIZ_META_PATH
    if not os.path.exists(meta_path):
        return False
    try:
        with open(meta_path) as f:
            meta = json.load(f)
    except (json.JSONDecodeError, OSError):
        return False
    return meta.get("serving", False)


def _start_server(port: int) -> http.server.HTTPServer:
    from synlynk.local_http_auth import ensure_local_token

    ensure_local_token()
    meta_dir = os.path.dirname(_pkg().VIZ_META_PATH) or ".synlynk"
    os.makedirs(meta_dir, exist_ok=True)
    os.makedirs(_pkg().VIZ_CACHE_DIR, exist_ok=True)
    server = http.server.HTTPServer(("127.0.0.1", port), VizorHandler)
    # Pin the registered workspace at startup, never from request arguments or
    # a cwd that may refer to a different repository. Unknown fails closed.
    try:
        from synlynk.vizor_daemon import _registered_workspaces

        slug = _pkg()._current_workspace_slug()
        server.workspace_repo_path = (_registered_workspaces().get(slug) or {}).get("repo_path")
    except Exception:
        server.workspace_repo_path = None
    meta = {"port": port, "serving": True}
    with open(_pkg().VIZ_META_PATH, "w") as f:
        json.dump(meta, f)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


def _serve_until_stopped(server: http.server.HTTPServer) -> None:
    try:
        while True:
            time.sleep(3600)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        server.shutdown()
        server.server_close()


def _stop_server() -> None:
    if os.path.exists(_pkg().VIZ_META_PATH):
        with open(_pkg().VIZ_META_PATH, "w") as f:
            json.dump({"serving": False}, f)
    print("Vizor: server stopped (next startup will start a fresh server).")


def _ftue_prompts(config: dict) -> dict:
    """Run first-use prompts; update and return config with vizor key."""
    vizor = config.get("vizor", {})
    if vizor.get("ftue_done"):
        return config
    print("\n✦ synlynk viz — first setup\n")
    is_interactive = False
    try:
        is_interactive = sys.stdin.isatty()
    except Exception:
        is_interactive = False

    if is_interactive:
        try:
            has_ux = input("  Does this project have user-facing UX? (y/n) ").strip().lower() == "y"
            vizor["second_view"] = "journeys" if has_ux else "tube"
            notify = input("  Enable browser notifications? (y/n) ").strip().lower() == "y"
            vizor["notify_on_refresh"] = notify
            interval_raw = input("  Auto-refresh interval? (15 / 30 / off) [off] ").strip() or "off"
            vizor["refresh_interval_minutes"] = 0 if interval_raw == "off" else int(interval_raw)
        except (EOFError, KeyboardInterrupt):
            vizor["second_view"] = "tube"
            vizor["notify_on_refresh"] = False
            vizor["refresh_interval_minutes"] = 0
    else:
        vizor["second_view"] = "tube"
        vizor["notify_on_refresh"] = False
        vizor["refresh_interval_minutes"] = 0
    vizor["port"] = DEFAULT_PORT
    vizor["theme"] = "system"
    vizor["timeline_weeks"] = 10
    vizor["ftue_done"] = True
    config["vizor"] = vizor
    config_path = ".synlynk/config.json"
    os.makedirs(".synlynk", exist_ok=True)
    with open(config_path, "w") as f:
        json.dump(config, f, indent=2)
    print("  ✓ Settings saved to .synlynk/config.json\n")
    return config


def _current_workspace_slug() -> str:
    from synlynk.product_store import identity_slug_from_config

    return identity_slug_from_config(".")


def serve_daemon_stream(handler, repo_path=None) -> None:
    """Write one heartbeat snapshot, an optional sentinel snapshot, then hold the socket.

    ``repo_path`` comes from the workspace registry. Query strings, including
    ``path``, are ignored so a client cannot choose a file.
    """
    import json
    import socket

    from synlynk.viz.constants import SENTINEL_ACKS_PATH
    from synlynk.viz.data import (
        group_workspace_sentinel_alerts,
        load_sentinel_acks,
        load_workspace_sentinel_alerts,
    )
    from synlynk.viz.heartbeats import read_beat
    from synlynk import vizor_daemon

    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("X-Accel-Buffering", "no")
    handler.send_header("Connection", "keep-alive")
    handler.end_headers()
    handler.close_connection = True

    def send_frame(text: str) -> None:
        handler.wfile.write(text.encode("utf-8"))
        handler.wfile.flush()

    def emit(event: str, payload: dict) -> None:
        body = json.dumps(payload, separators=(",", ":"))
        send_frame(f"event: {event}\ndata: {body}\n\n")

    try:
        interval = vizor_daemon.poll_interval()
        beat = read_beat(vizor_daemon.DAEMON_HOME, poll_interval_s=interval) or {
            "daemon_id": None,
            "pid": None,
            "harness": "vizor",
            "status": "stopped",
            "last_beat_at": None,
            "cycle_count": 0,
            "active_task": None,
            "version": None,
        }
        payload = dict(beat)
        payload["port"] = vizor_daemon._read_port()
        emit("heartbeat", payload)
        if repo_path is not None:
            sentinel_path = os.path.join(str(repo_path), ".synlynk", "sentinel.md")
            alerts = load_workspace_sentinel_alerts(sentinel_path, active_only=True)
            acks_path = os.path.join(str(repo_path), SENTINEL_ACKS_PATH)
            hud = group_workspace_sentinel_alerts(alerts, load_sentinel_acks(acks_path))
            emit("sentinel", hud)
        send_frame(": ping\n\n")
        while True:
            if _stream_client_closed(handler, interval):
                return
            send_frame(": ping\n\n")
    except (BrokenPipeError, ConnectionResetError, socket.timeout, OSError):
        return


def _stream_client_closed(handler, seconds: int) -> bool:
    """Return True when the client has gone away. A timeout means it is still there."""
    import socket

    sock = handler.connection
    previous = sock.gettimeout()
    sock.settimeout(max(int(seconds), 1))
    try:
        peeked = sock.recv(1, socket.MSG_PEEK)
    except socket.timeout:
        return False
    except OSError:
        return True
    finally:
        try:
            sock.settimeout(previous)
        except OSError:
            pass
    return peeked == b""


def cmd_viz(args) -> None:
    """Entry point for `synlynk viz` subcommand."""
    from synlynk import vizor_daemon

    if getattr(args, "hosted", False):
        from synlynk.product_store import identity_slug_from_config
        from synlynk.wave6 import hosted_vizor_placeholder
        print(json.dumps(hosted_vizor_placeholder(identity_slug_from_config(".")), indent=2))
        return

    if getattr(args, "serve", False):
        port = getattr(args, "port", None) or vizor_daemon._read_port() or _pkg().DEFAULT_PORT
        slug = _pkg()._current_workspace_slug()
        try:
            server = _pkg()._start_server(port)
        except OSError as exc:
            print(f"  ✗ Failed to bind Vizor server on port {port}: {exc}")
            return
        url = f"http://localhost:{port}/w/{slug}/overview.html"
        print(f"  ✓ Vizor serving at {url} (Ctrl+C to stop)")
        try:
            _pkg()._serve_until_stopped(server)
        except (KeyboardInterrupt, EOFError):
            pass
        return

    if getattr(args, "ensure", False):
        result = vizor_daemon.ensure()
        print(json.dumps(result))
        return

    if getattr(args, "install", False):
        result = vizor_daemon.install()
        if result.get("installed"):
            print(f"  ✓ Vizor daemon installed via {result['manager']} ({result['unit_path']})")
        else:
            print(f"  ✗ Install failed: {result.get('reason', 'unknown error')}")
        return

    if getattr(args, "uninstall", False):
        result = vizor_daemon.uninstall()
        if result.get("uninstalled"):
            print(f"  ✓ Vizor daemon uninstalled ({result['manager']})")
        else:
            print(f"  ✗ Uninstall failed: {result.get('reason', 'unknown error')}")
        return

    if getattr(args, "daemon_status", False):
        status = vizor_daemon.status()
        print(json.dumps(status, indent=2))
        return

    slug = _pkg()._current_workspace_slug()
    if not vizor_daemon.is_running():
        print("  ✗ Vizor daemon is not running.")
        print("  Run: synlynk viz --install")
        print("  Or check: synlynk viz --daemon-status")
        return

    port = vizor_daemon._read_port() or _pkg().DEFAULT_PORT
    url = f"http://localhost:{port}/w/{slug}/overview.html"
    _pkg().webbrowser.open(url)
    from synlynk.terminal import hyperlink
    print(f"  ✓ Opened {hyperlink(url)}")

