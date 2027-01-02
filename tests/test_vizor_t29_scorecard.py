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
    assert row["rework_total"] == 7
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
            "rework_total",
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
    assert "<form" not in html.lower()
    _assert_boundary_clean(html)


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
