"""T29.2 Scorecard page (read-only, GA pilot) — fixture-backed contract tests.

Synthetic data only: no hostnames, customer names, keys or personal data.
Covers the approved plan (story-32cae6c6): sample size, quality median,
review-cycle median, rework sums, test-pass average over non-null,
last-sample max, ``unmeasured`` suppression below 5 samples, reconciled
agent-key join across canonical harness names and dispatch-string agent
keys, actionable empty state, no cross-workspace comparison output, and a
clean data-boundary scan on the Scorecard route payload and HTML.
"""

import json
import sqlite3

import pytest

from synlynk.viz import data as viz_data


def _row(agent, quality, cycles, dispatch_rework, micro_rework, test_pass, ts):
    return {
        "agent": agent,
        "quality": quality,
        "pr_review_cycles": cycles,
        "dispatch_rework": dispatch_rework,
        "micro_rework": micro_rework,
        "test_pass_rate": test_pass,
        "ts": ts,
    }


def _codex_rows():
    return [
        _row("codex", 8.0, 1, 1, 0, 0.9, "2027-01-01T00:00:01Z"),
        _row("codex", 9.0, 2, 0, 1, 1.0, "2027-01-01T00:00:02Z"),
        _row("dispatch/codex/job-0001", 7.0, 1, 2, 0, None, "2027-01-01T00:00:03Z"),
        _row("codex:review", 8.5, 3, 0, 0, 0.8, "2027-01-01T00:00:04Z"),
        _row("dispatch/codex/job-0002", 9.5, 2, 1, 2, 0.9, "2027-01-01T00:00:05Z"),
        _row("codex", 8.0, 1, 0, 0, 1.0, "2027-01-01T00:00:06Z"),
    ]


def _claude_rows():
    return [
        _row("claude", 9.0, 1, 0, 0, 1.0, "2027-01-01T00:00:01Z"),
        _row("claude-sonnet", 8.0, 2, 1, 0, 0.9, "2027-01-01T00:00:02Z"),
    ]


def _grok_rows():
    return [
        _row("dispatch/grok/job-0003", 7.5, 2, 0, 1, 0.8, "2027-01-01T00:00:01Z"),
        _row("grok:review", 8.0, 1, 1, 0, 0.9, "2027-01-01T00:00:02Z"),
        _row("dispatch/grok/job-0004", 7.0, 3, 0, 0, None, "2027-01-01T00:00:03Z"),
        _row("grok-review", 8.5, 2, 0, 1, 1.0, "2027-01-01T00:00:04Z"),
        _row("dispatch/grok/job-0005", 9.0, 1, 1, 1, 0.9, "2027-01-01T00:00:05Z"),
    ]


FORBIDDEN_TOKENS = (
    "worktree_path",
    "log_path",
    "dispatch_context",
    '"task"',
    "gh_host_auth_audit",
    "hostname",
    "secret",
    ".pem",
    "/home/",
    "/Users/",
)


def _assert_boundary_clean(text):
    lowered = text.lower()
    for token in FORBIDDEN_TOKENS:
        assert token.lower() not in lowered, f"boundary leak: {token}"


# --- agent-key reconciliation -------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("claude", "claude"),
        ("codex", "codex"),
        ("agy", "agy"),
        ("grok", "grok"),
        ("dispatch/codex/job-0001", "codex"),
        ("dispatch/grok/job-0005", "grok"),
        ("codex:review", "codex"),
        ("claude-sonnet", "claude"),
        ("grok-review", "grok"),
        ("agy:implement", "agy"),
    ],
)
def test_reconcile_harness_key_canonical_and_dispatch_shapes(raw, expected):
    assert viz_data.reconcile_harness_key(raw) == expected


def test_reconcile_harness_key_unknown_returns_none():
    assert viz_data.reconcile_harness_key("mystery-harness-9") is None


# --- measured stats ------------------------------------------------------------


def test_scorecard_measured_stats_for_codex():
    view = viz_data.scorecard_view(_codex_rows(), status_agents=["codex"])
    assert view["empty"] is False
    (row,) = [r for r in view["rows"] if r["harness"] == "codex"]
    assert row["samples"] == 6
    assert row["status"] == "measured"
    assert row["quality_median"] == pytest.approx(8.25)
    assert row["review_cycle_median"] == pytest.approx(1.5)
    assert row["dispatch_rework"] == 4
    assert row["micro_rework"] == 3
    assert "rework_total" not in row
    assert row["test_pass_avg"] == pytest.approx(0.92)
    assert row["last_sample"] == "2027-01-01T00:00:06Z"


def test_scorecard_join_covers_dispatch_string_keys():
    rows = _codex_rows() + _grok_rows()
    view = viz_data.scorecard_view(rows, status_agents=["codex", "grok"])
    by_harness = {r["harness"]: r for r in view["rows"]}
    assert by_harness["codex"]["samples"] == 6
    assert by_harness["grok"]["samples"] == 5
    assert by_harness["grok"]["status"] == "measured"


# --- unmeasured suppression -----------------------------------------------------


def test_scorecard_unmeasured_below_five_samples():
    view = viz_data.scorecard_view(_claude_rows(), status_agents=["claude"])
    (row,) = [r for r in view["rows"] if r["harness"] == "claude"]
    assert row["samples"] == 2
    assert row["status"] == "unmeasured"
    assert row["quality_median"] is None
    assert row["review_cycle_median"] is None


def test_scorecard_zero_sample_harness_row_is_unmeasured():
    view = viz_data.scorecard_view(_codex_rows(), status_agents=["codex", "agy"])
    (row,) = [r for r in view["rows"] if r["harness"] == "agy"]
    assert row["samples"] == 0
    assert row["status"] == "unmeasured"
    assert row["quality_median"] is None
    assert row["review_cycle_median"] is None


# --- empty state -----------------------------------------------------------------


def test_scorecard_empty_state_is_actionable():
    view = viz_data.scorecard_view([], status_agents=[])
    assert view["empty"] is True
    assert view["rows"] == []
    assert "dispatch" in view["empty_message"].lower()


# --- no cross-workspace comparison -----------------------------------------------


def test_scorecard_has_no_cross_workspace_output():
    rows = _codex_rows() + _claude_rows() + _grok_rows()
    view = viz_data.scorecard_view(rows, status_agents=["claude", "codex", "agy", "grok"])
    assert "workspace" not in json.dumps(view).lower()
    for row in view["rows"]:
        assert set(row) <= {
            "harness",
            "samples",
            "status",
            "quality_median",
            "review_cycle_median",
            "dispatch_rework",
            "micro_rework",
            "test_pass_avg",
            "last_sample",
        }


def test_scorecard_never_echoes_raw_agent_keys():
    rows = _codex_rows() + _grok_rows()
    view = viz_data.scorecard_view(rows, status_agents=["codex", "grok"])
    text = json.dumps(view)
    assert "dispatch/codex/job-0001" not in text
    assert "codex:review" not in text
    assert "dispatch/grok/job-0003" not in text


def test_scorecard_discards_invalid_timestamps_and_normalizes_latest():
    rows = [
        _row("codex", 8.0, 1, 0, 0, 0.9, "synthetic-private-marker"),
        _row("codex", 8.5, 1, 0, 0, 0.9, "2027-01-01 00:00:04"),
        _row("codex", 9.0, 1, 0, 0, 0.9, "2027-01-01T05:30:06+05:30"),
        _row("codex", 8.0, 1, 0, 0, 0.9, "2027-01-01T00:00:05Z"),
        _row("claude", 9.0, 1, 0, 0, 1.0, "synthetic-private-marker"),
        _row("claude", 8.5, 1, 0, 0, 1.0, ""),
        _row("claude", 8.0, 1, 0, 0, 1.0, None),
    ]
    view = viz_data.scorecard_view(rows, status_agents=["codex", "claude"])
    by_harness = {r["harness"]: r for r in view["rows"]}
    assert by_harness["codex"]["last_sample"] == "2027-01-01T00:00:06Z"
    assert by_harness["claude"]["last_sample"] is None
    assert "synthetic-private-marker" not in json.dumps(view)


# --- data-boundary scan -------------------------------------------------------------


def test_scorecard_boundary_scan_on_route_payload():
    rows = _codex_rows() + _claude_rows()
    view = viz_data.scorecard_view(rows, status_agents=["claude", "codex", "agy", "grok"])
    _assert_boundary_clean(json.dumps(view))
    empty = viz_data.scorecard_view([], status_agents=[])
    _assert_boundary_clean(json.dumps(empty))


def test_scorecard_html_is_read_only_and_boundary_clean():
    from synlynk.viz.scorecard import generate_scorecard_html

    rows = _codex_rows() + _claude_rows()
    view = viz_data.scorecard_view(rows, status_agents=["claude", "codex", "agy", "grok"])
    html = generate_scorecard_html(view)
    assert "codex" in html
    assert "unmeasured" in html
    assert "Dispatch rework" in html
    assert "Micro rework" in html
    assert "Rework total" not in html
    assert "<td>4</td><td>3</td>" in html
    assert "<td>1</td><td>0</td>" in html
    assert "<form" not in html.lower()
    _assert_boundary_clean(html)


def _create_workspace_db(db_path, rating_rows):
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE capability_ratings (agent TEXT, quality REAL, pr_review_cycles INTEGER, "
        "dispatch_rework INTEGER, micro_rework INTEGER, test_pass_rate REAL, ts TEXT)"
    )
    for row in rating_rows:
        conn.execute(
            "INSERT INTO capability_ratings VALUES (?,?,?,?,?,?,?)",
            (
                row["agent"],
                row["quality"],
                row["pr_review_cycles"],
                row["dispatch_rework"],
                row["micro_rework"],
                row["test_pass_rate"],
                row["ts"],
            ),
        )
    conn.commit()
    conn.close()


def _dispatch_get(handler_cls, path):
    import io

    handler = handler_cls.__new__(handler_cls)
    handler.command = "GET"
    handler.path = path
    handler.headers = {}
    handler.wfile = io.BytesIO()
    responses = []
    errors = []
    headers_sent = []
    handler.send_response = lambda code: responses.append(code)
    handler.send_header = lambda k, v: headers_sent.append((k, v))
    handler.end_headers = lambda: None
    handler.send_error = lambda code, msg=None: errors.append((code, msg))
    handler.do_GET()
    return (
        errors[0][0] if errors else (responses[0] if responses else None),
        dict(headers_sent),
        handler.wfile.getvalue().decode("utf-8"),
    )


@pytest.fixture
def workspace_scorecard_env(tmp_path, monkeypatch):
    alpha_repo = tmp_path / "alpha_repo"
    alpha_repo.mkdir()
    alpha_db = tmp_path / "alpha.db"
    alpha_rows = [
        _row("codex", 8.0, 1, 2, 0, 0.80, "synthetic-private-marker"),
        _row("dispatch/codex/job-alpha-0001", 8.5, 2, 1, 1, 0.90, "2027-01-02T01:00:02Z"),
        _row("codex:review", 9.0, 2, 0, 1, 1.00, "2027-01-02T01:00:03Z"),
        _row("dispatch/codex/job-alpha-0002", 8.5, 3, 2, 0, None, "2027-01-02T01:00:04Z"),
        _row("codex", 8.0, 1, 0, 0, 0.90, "2027-01-02T01:00:05Z"),
    ]
    _create_workspace_db(alpha_db, alpha_rows)

    beta_repo = tmp_path / "beta_repo"
    beta_repo.mkdir()
    beta_db = tmp_path / "beta.db"
    beta_rows = [
        _row("dispatch/grok/job-beta-0001", 7.0, 1, 0, 2, 0.80, "2027-01-02T02:00:01Z"),
        _row("grok:review", 7.5, 1, 1, 1, 0.90, "2027-01-02T02:00:02Z"),
        _row("grok-review", 8.0, 2, 0, 1, None, "2027-01-02T02:00:03Z"),
        _row("dispatch/grok/job-beta-0002", 7.5, 1, 0, 1, 0.80, "2027-01-02T02:00:04Z"),
        _row("grok", 8.0, 2, 0, 1, 0.90, "2027-01-02T02:00:05Z"),
        _row("claude-sonnet", 9.0, 1, 0, 1, 1.00, "synthetic-private-marker"),
        _row("claude", 8.0, 2, 0, 0, 0.90, "2027-01-02T02:00:07Z"),
    ]
    _create_workspace_db(beta_db, beta_rows)

    reg_file = tmp_path / "product-registry.json"
    reg_file.write_text(
        json.dumps(
            {
                "version": 1,
                "products": {
                    "ws-alpha": {
                        "slug": "ws-alpha",
                        "repo_path": str(alpha_repo),
                        "canonical_path": str(alpha_db),
                    },
                    "ws-beta": {
                        "slug": "ws-beta",
                        "repo_path": str(beta_repo),
                        "canonical_path": str(beta_db),
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("SYNLYNK_REGISTRY_PATH", str(reg_file))

    status_by_slug = {
        "ws-alpha": {
            "agents": {"codex": {}, "agy": {}},
            "gh_host_auth_audit": ["example.invalid", "synthetic-secret"],
        },
        "ws-beta": {
            "agents": {"grok": {}, "claude": {}},
            "gh_host_auth_audit": ["example.invalid", "synthetic-secret"],
        },
    }
    monkeypatch.setattr(
        viz_data,
        "_load_ecosystem",
        lambda workspace=None: status_by_slug.get(
            getattr(workspace, "slug", ""), {"agents": {}}
        ),
    )


def test_scorecard_routes_render_selected_workspace_and_strip_raw_identifiers(
    workspace_scorecard_env,
):
    from synlynk.viz.server import VizorHandler
    from synlynk.vizor_daemon import build_workspace_routing_handler

    raw_tokens = (
        "dispatch/codex/job-alpha-0001",
        "dispatch/codex/job-alpha-0002",
        "codex:review",
        "dispatch/grok/job-beta-0001",
        "dispatch/grok/job-beta-0002",
        "grok:review",
        "grok-review",
        "claude-sonnet",
        "ws-alpha",
        "ws-beta",
        "example.invalid",
        "synthetic-secret",
        "synthetic-private-marker",
    )

    for handler_cls in (VizorHandler, build_workspace_routing_handler()):
        # --- ws-alpha JSON & HTML ---
        status, _, json_body = _dispatch_get(handler_cls, "/w/ws-alpha/api/scorecard")
        assert status == 200
        alpha_payload = json.loads(json_body)
        assert alpha_payload["empty"] is False
        assert [r["harness"] for r in alpha_payload["rows"]] == ["codex", "agy"]
        codex_row, agy_row = alpha_payload["rows"]
        assert codex_row["samples"] == 5
        assert codex_row["status"] == "measured"
        assert codex_row["quality_median"] == pytest.approx(8.5)
        assert codex_row["review_cycle_median"] == pytest.approx(2.0)
        assert codex_row["dispatch_rework"] == 5
        assert codex_row["micro_rework"] == 2
        assert codex_row["test_pass_avg"] == pytest.approx(0.90)
        assert codex_row["last_sample"] == "2027-01-02T01:00:05Z"
        assert agy_row["samples"] == 0
        assert agy_row["status"] == "unmeasured"
        assert agy_row["quality_median"] is None
        _assert_boundary_clean(json_body)
        for token in raw_tokens:
            assert token not in json_body

        status, _, html_body = _dispatch_get(handler_cls, "/w/ws-alpha/scorecard")
        assert status == 200
        assert "codex" in html_body
        assert "agy" in html_body
        assert "grok" not in html_body
        assert "<td>5</td><td>2</td>" in html_body
        assert "2027-01-02T01:00:05Z" in html_body
        assert "2027-01-02T02:00:05Z" not in html_body
        _assert_boundary_clean(html_body)
        for token in raw_tokens:
            assert token not in html_body

        # --- ws-beta JSON & HTML ---
        status, _, beta_json = _dispatch_get(handler_cls, "/w/ws-beta/api/scorecard")
        assert status == 200
        beta_payload = json.loads(beta_json)
        assert [r["harness"] for r in beta_payload["rows"]] == ["grok", "claude"]
        grok_row, claude_row = beta_payload["rows"]
        assert grok_row["samples"] == 5
        assert grok_row["status"] == "measured"
        assert grok_row["quality_median"] == pytest.approx(7.5)
        assert grok_row["review_cycle_median"] == pytest.approx(1.0)
        assert grok_row["dispatch_rework"] == 1
        assert grok_row["micro_rework"] == 6
        assert grok_row["test_pass_avg"] == pytest.approx(0.85)
        assert grok_row["last_sample"] == "2027-01-02T02:00:05Z"
        assert claude_row["samples"] == 2
        assert claude_row["status"] == "unmeasured"
        assert claude_row["quality_median"] is None
        assert claude_row["dispatch_rework"] == 0
        assert claude_row["micro_rework"] == 1
        assert claude_row["last_sample"] == "2027-01-02T02:00:07Z"
        _assert_boundary_clean(beta_json)
        for token in raw_tokens:
            assert token not in beta_json

        status, _, beta_html = _dispatch_get(handler_cls, "/w/ws-beta/scorecard.html")
        assert status == 200
        assert "grok" in beta_html
        assert "claude" in beta_html
        assert "codex" not in beta_html
        assert "<td>1</td><td>6</td>" in beta_html
        assert "2027-01-02T02:00:05Z" in beta_html
        assert "2027-01-02T01:00:05Z" not in beta_html
        _assert_boundary_clean(beta_html)
        for token in raw_tokens:
            assert token not in beta_html

        # --- unknown workspace rejected ---
        unknown_json_status, _, _ = _dispatch_get(
            handler_cls, "/w/unknown-ws/api/scorecard"
        )
        assert unknown_json_status == 404
        unknown_html_status, _, _ = _dispatch_get(
            handler_cls, "/w/unknown-ws/scorecard"
        )
        assert unknown_html_status == 404


def test_scorecard_unscoped_routes_drive_alignment_from_status(monkeypatch):
    from contextlib import nullcontext
    from synlynk.viz.server import VizorHandler

    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE capability_ratings (agent TEXT, quality REAL, pr_review_cycles INTEGER, "
        "dispatch_rework INTEGER, micro_rework INTEGER, test_pass_rate REAL, ts TEXT)"
    )
    for row in _codex_rows():
        db.execute(
            "INSERT INTO capability_ratings VALUES (?,?,?,?,?,?,?)",
            (
                row["agent"],
                row["quality"],
                row["pr_review_cycles"],
                row["dispatch_rework"],
                row["micro_rework"],
                row["test_pass_rate"],
                row["ts"],
            ),
        )
    monkeypatch.setattr(viz_data, "_pilot_db", lambda workspace=None: nullcontext(db))
    monkeypatch.setattr(
        viz_data,
        "_load_ecosystem",
        lambda workspace=None: {
            "agents": {"codex": {}, "claude": {}},
            "gh_host_auth_audit": ["example.invalid", "synthetic-secret"],
        },
    )
    try:
        status, _, json_body = _dispatch_get(VizorHandler, "/api/scorecard")
        assert status == 200
        payload = json.loads(json_body)
        assert [r["harness"] for r in payload["rows"]] == ["codex", "claude"]
        codex_row, claude_row = payload["rows"]
        assert codex_row["dispatch_rework"] == 4
        assert codex_row["micro_rework"] == 3
        assert claude_row["samples"] == 0
        assert claude_row["status"] == "unmeasured"
        _assert_boundary_clean(json_body)
        assert "dispatch/codex/job-0001" not in json_body
        assert "example.invalid" not in json_body

        status, _, html_body = _dispatch_get(VizorHandler, "/scorecard")
        assert status == 200
        assert "codex" in html_body
        assert "claude" in html_body
        assert "<td>4</td><td>3</td>" in html_body
        _assert_boundary_clean(html_body)
        assert "dispatch/codex/job-0001" not in html_body
        assert "example.invalid" not in html_body
    finally:
        db.close()


def test_scorecard_gateway_profile_name_never_rendered(monkeypatch):
    from contextlib import nullcontext

    from synlynk.viz.scorecard import generate_scorecard_html
    from synlynk.viz.server import VizorHandler

    profile = "synthetic-customer.example.invalid"
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE capability_ratings (agent TEXT, quality REAL, pr_review_cycles INTEGER, "
        "dispatch_rework INTEGER, micro_rework INTEGER, test_pass_rate REAL, ts TEXT)"
    )
    for row in _codex_rows():
        db.execute(
            "INSERT INTO capability_ratings VALUES (?,?,?,?,?,?,?)",
            (
                row["agent"],
                row["quality"],
                row["pr_review_cycles"],
                row["dispatch_rework"],
                row["micro_rework"],
                row["test_pass_rate"],
                row["ts"],
            ),
        )
    monkeypatch.setattr(viz_data, "_pilot_db", lambda workspace=None: nullcontext(db))
    monkeypatch.setattr(
        viz_data,
        "_load_ecosystem",
        lambda workspace=None: {"agents": {"codex": {}, profile: {}}},
    )
    try:
        view = viz_data.scorecard_view(_codex_rows(), status_agents=["codex", profile])
        assert profile not in json.dumps(view)
        assert {r["harness"] for r in view["rows"]} <= set(
            viz_data._scorecard_canonical_harnesses()
        )
        assert [r["harness"] for r in view["rows"]] == ["codex"]
        assert profile not in generate_scorecard_html(view)

        status, _, json_body = _dispatch_get(VizorHandler, "/api/scorecard")
        assert status == 200
        assert profile not in json_body
        assert [r["harness"] for r in json.loads(json_body)["rows"]] == ["codex"]

        status, _, html_body = _dispatch_get(VizorHandler, "/scorecard")
        assert status == 200
        assert "codex" in html_body
        assert profile not in html_body
    finally:
        db.close()


def test_scorecard_html_empty_state_names_filling_command():
    from synlynk.viz.scorecard import generate_scorecard_html

    view = viz_data.scorecard_view([], status_agents=[])
    html = generate_scorecard_html(view)
    assert "dispatch" in html.lower()
    _assert_boundary_clean(html)


# --- conn-level read ------------------------------------------------------------------


def test_scorecard_rows_from_conn_reads_capability_ratings():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE capability_ratings (agent TEXT, quality REAL, pr_review_cycles INTEGER, "
        "dispatch_rework INTEGER, micro_rework INTEGER, test_pass_rate REAL, ts TEXT)"
    )
    for row in _codex_rows():
        conn.execute(
            "INSERT INTO capability_ratings VALUES (?,?,?,?,?,?,?)",
            (
                row["agent"],
                row["quality"],
                row["pr_review_cycles"],
                row["dispatch_rework"],
                row["micro_rework"],
                row["test_pass_rate"],
                row["ts"],
            ),
        )
    view = viz_data.scorecard_view(viz_data.scorecard_rows_from_conn(conn))
    (codex,) = [r for r in view["rows"] if r["harness"] == "codex"]
    assert codex["samples"] == 6
    assert codex["status"] == "measured"


def test_scorecard_rows_from_conn_missing_table_is_empty():
    conn = sqlite3.connect(":memory:")
    assert viz_data.scorecard_rows_from_conn(conn) == []


# --- nav registration -------------------------------------------------------------------


def test_scorecard_registered_in_nav_catalog():
    from synlynk.viz.nav import VIEW_CATALOG

    assert "scorecard" in VIEW_CATALOG
