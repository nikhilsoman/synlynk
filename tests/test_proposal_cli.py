"""Tests for `synlynk proposal` — Task 26 of the native-skill plan.

Plan: docs/superpowers/plans/2026-12-17-native-skill-plan-reconciliation.md (T26)
Spec: docs/superpowers/specs/2026-12-09-synlynk-native-skill-surface-design.md

The verbs are thin wrappers around synlynk/roadmap_studio.py. Mutating verbs
run the studio's role gate and merge-authority gate. The CLI path carries no
invocation-origin concept at all — Companion read-only access is a wholly
separate, in-process entrypoint (companion_proposal_view), not a mode of
cmd_proposal or a flag on the CLI. Approve is the proposal gesture, not
`synlynk release`.
"""
import json
import sqlite3

import pytest

import synlynk as sl
import synlynk.cli as cli
from synlynk.taxonomy import COMMAND_TAXONOMY, iter_leaf_commands


PROPOSAL_COMMANDS = (
    "proposal list",
    "proposal approve",
    "proposal hold",
    "proposal revise",
    "proposal drop",
    "proposal reorder",
    "proposal pin",
)


def _seed(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS stories (
            story_id TEXT PRIMARY KEY,
            title TEXT,
            role TEXT,
            readiness TEXT,
            status TEXT,
            priority INTEGER DEFAULT 5,
            estimated_tokens INTEGER,
            gh_issue TEXT,
            proposal_order INTEGER
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS approval_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            story_id TEXT,
            action TEXT,
            issue_url TEXT,
            status TEXT,
            opened_at TIMESTAMP,
            resolved_at TIMESTAMP,
            constituent_story_ids TEXT,
            theme TEXT
        )"""
    )
    conn.execute(
        "INSERT INTO stories (story_id, title, role, readiness, status, priority) VALUES "
        "('s1','Task 1','dev','ready','open',5), "
        "('s2','Task 2','qa','ready','open',5), "
        "('s3','Task 3','dev','advisory','open',5)"
    )
    conn.execute(
        "INSERT INTO approval_tickets (id, story_id, action, issue_url, status, constituent_story_ids, theme) "
        "VALUES (1, 'v0.33.0', 'release_proposal', 'https://github.com/test/1', 'open', ?, 'Test Theme')",
        (json.dumps(["s1", "s2"]),),
    )
    conn.commit()


@pytest.fixture()
def studio_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    conn.row_factory = sqlite3.Row
    _seed(conn)
    try:
        yield conn
    finally:
        conn.close()


# --- Surface: taxonomy and parser parity -----------------------------------


def test_taxonomy_declares_every_proposal_verb():
    commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    assert set(PROPOSAL_COMMANDS) <= commands


def test_parser_exposes_every_proposal_verb():
    leaves = set(iter_leaf_commands(cli.build_parser()))
    assert set(PROPOSAL_COMMANDS) <= leaves


def test_proposal_verb_sets_are_declared():
    assert cli.PROPOSAL_VERBS == ("list", "approve", "hold", "revise", "drop", "reorder", "pin")
    # list is the only read verb; everything else is gated.
    assert "list" not in cli.PROPOSAL_MUTATING_VERBS
    assert set(cli.PROPOSAL_MUTATING_VERBS) == set(cli.PROPOSAL_VERBS) - {"list"}


# --- list (read-only) -------------------------------------------------------


def test_proposal_list_prints_open_tickets(studio_conn, capsys):
    rc = cli.cmd_proposal("list", conn=studio_conn)
    assert rc == 0
    out = capsys.readouterr().out
    assert "v0.33.0" in out
    assert "s1" in out


def test_proposal_list_json_emits_studio_payload(studio_conn, capsys):
    rc = cli.cmd_proposal("list", conn=studio_conn, as_json=True)
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert [t["release_version"] for t in payload["tickets"]] == ["v0.33.0"]
    assert {s["story_id"] for s in payload["backlog"]} == {"s3"}


def test_companion_view_reads_the_queue(studio_conn):
    """Companion may read the queue via its own in-process entrypoint."""
    result = cli.companion_proposal_view("list", conn=studio_conn)
    assert [t["release_version"] for t in result["tickets"]] == ["v0.33.0"]


# --- Role gate --------------------------------------------------------------


@pytest.mark.parametrize("verb", ["approve", "hold", "revise", "drop", "reorder", "pin"])
def test_mutating_verbs_refuse_a_wrong_role(verb, studio_conn, capsys):
    rc = cli.cmd_proposal(
        verb,
        role="dev",
        conn=studio_conn,
        ticket_id=1,
        story_id="s1",
        instructions="redo",
        ordered_story_ids=["s2", "s1"],
    )
    assert rc == cli.PROPOSAL_REFUSED_EXIT
    err = capsys.readouterr().err
    assert "refused" in err.lower()
    assert "dev" in err


def test_hold_accepts_the_roadmap_edit_role(studio_conn):
    assert cli.cmd_proposal("hold", role="pm", conn=studio_conn, ticket_id=1) == 0
    status = studio_conn.execute("SELECT status FROM approval_tickets WHERE id=1").fetchone()[0]
    assert status == "held"


def test_approve_accepts_the_merge_authority_role(studio_conn):
    """Default policy puts can_merge on qa; approve is the release gesture."""
    assert cli.cmd_proposal("approve", role="qa", conn=studio_conn, ticket_id=1) == 0


def test_approve_also_accepts_the_roadmap_edit_role(studio_conn):
    assert cli.cmd_proposal("approve", role="pm", conn=studio_conn, ticket_id=1) == 0


def test_qa_is_refused_for_roadmap_edit_only_verbs(studio_conn):
    """qa holds merge authority but not roadmap_edit, so it cannot reorder a proposal."""
    rc = cli.cmd_proposal("reorder", role="qa", conn=studio_conn, ticket_id=1, ordered_story_ids=["s2", "s1"])
    assert rc == cli.PROPOSAL_REFUSED_EXIT


# --- Companion entrypoint is a separate, read-only surface ------------------


def test_companion_view_has_no_mutating_verb():
    """COMPANION_READ_VERBS is the entire set Companion can call — no mutating
    verb is in it, by construction."""
    assert set(cli.COMPANION_READ_VERBS) == {"list"}
    assert not set(cli.COMPANION_READ_VERBS) & set(cli.PROPOSAL_MUTATING_VERBS)


@pytest.mark.parametrize("verb", ["approve", "hold", "revise", "drop", "reorder", "pin"])
def test_companion_view_raises_on_any_mutating_verb(verb, studio_conn):
    with pytest.raises(PermissionError, match="not a Companion-readable verb"):
        cli.companion_proposal_view(verb, conn=studio_conn)


def test_companion_view_never_calls_a_mutating_studio_function(studio_conn, monkeypatch):
    """Even if the verb check above were ever removed, companion_proposal_view's
    body has no branch that reaches a mutating studio call — it only ever calls
    studio_data. Patch every mutating studio function to explode, then drive the
    entrypoint through every verb (including ones it refuses) and confirm none
    of them fire."""
    for fn_name in ("approve_ticket", "hold_ticket", "revise_ticket", "drop_story",
                     "reorder_stories", "pin_story"):
        def _boom(*a, **k):  # pragma: no cover - only runs on regression
            raise AssertionError(f"companion_proposal_view must never reach {fn_name}")
        monkeypatch.setattr(f"synlynk.roadmap_studio.{fn_name}", _boom, raising=False)

    for verb in cli.PROPOSAL_VERBS:
        try:
            cli.companion_proposal_view(verb, conn=studio_conn)
        except PermissionError:
            pass


def test_cli_has_no_public_origin_override_flag():
    """The CLI carries no invocation-origin concept, so there is no --origin
    flag anywhere on the proposal parser to self-report or spoof."""
    parser = cli.build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["proposal", "hold", "--ticket-id", "1", "--origin", "cli"])


def test_cli_path_has_no_origin_resolution_left():
    """resolve_invocation_origin and the SYNLYNK_INVOCATION_ORIGIN channel are
    gone from the CLI path entirely — nothing on cli.py resolves an origin."""
    assert not hasattr(cli, "resolve_invocation_origin")
    assert not hasattr(cli, "COMPANION_ORIGIN")


def test_invocation_origin_env_var_has_no_effect_on_the_cli_path(studio_conn, monkeypatch):
    """Setting the old env var does nothing now — cmd_proposal takes no origin
    argument and check_proposal_authority never looks at the environment."""
    monkeypatch.setenv("SYNLYNK_INVOCATION_ORIGIN", "companion")
    assert cli.cmd_proposal("hold", role="pm", conn=studio_conn, ticket_id=1) == 0


# --- Thin-wrapper behaviour -------------------------------------------------


def test_approve_delegates_to_the_studio_gesture_not_release(studio_conn, monkeypatch):
    """Approve is its own gesture; it must not reach release-cut machinery."""
    seen = {}

    def _fake_approve(ticket_id, repo_path=".", *, conn=None):
        seen["ticket_id"] = ticket_id
        return {"ok": True, "ticket_id": ticket_id, "promoted_count": 2}

    monkeypatch.setattr("synlynk.roadmap_studio.approve_ticket", _fake_approve)

    def _boom(*a, **k):  # pragma: no cover - only runs on regression
        raise AssertionError("proposal approve must not cut a release")

    monkeypatch.setattr("synlynk.release_publish.cmd_release", _boom, raising=False)

    assert cli.cmd_proposal("approve", role="qa", conn=studio_conn, ticket_id=1) == 0
    assert seen["ticket_id"] == 1


def test_revise_reports_that_nothing_is_persisted(studio_conn, capsys):
    rc = cli.cmd_proposal(
        "revise", role="pm", conn=studio_conn, ticket_id=1, instructions="split the arc", as_json=True
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["instructions"] == "split the arc"
    assert payload["persisted"] is False


def test_drop_marks_the_story_dropped(studio_conn):
    assert cli.cmd_proposal("drop", role="pm", conn=studio_conn, story_id="s1") == 0


def test_reorder_writes_proposal_order(studio_conn):
    assert cli.cmd_proposal(
        "reorder", role="pm", conn=studio_conn, ticket_id=1, ordered_story_ids=["s2", "s1"]
    ) == 0
    order = dict(
        studio_conn.execute(
            "SELECT story_id, proposal_order FROM stories WHERE story_id IN ('s1','s2')"
        ).fetchall()
    )
    assert order == {"s2": 0, "s1": 1}


def test_pin_appends_a_story_to_the_ticket(studio_conn):
    assert cli.cmd_proposal("pin", role="pm", conn=studio_conn, ticket_id=1, story_id="s3") == 0
    raw = studio_conn.execute("SELECT constituent_story_ids FROM approval_tickets WHERE id=1").fetchone()[0]
    assert json.loads(raw) == ["s1", "s2", "s3"]


# --- Argument and error handling --------------------------------------------


def test_unknown_verb_is_rejected(studio_conn, capsys):
    rc = cli.cmd_proposal("publish", role="pm", conn=studio_conn)
    assert rc == cli.PROPOSAL_ERROR_EXIT
    assert "publish" in capsys.readouterr().err


def test_missing_ticket_id_is_a_usage_error(studio_conn, capsys):
    rc = cli.cmd_proposal("hold", role="pm", conn=studio_conn)
    assert rc == cli.PROPOSAL_ERROR_EXIT
    assert "ticket" in capsys.readouterr().err.lower()


def test_unknown_ticket_reports_not_found(studio_conn, capsys):
    rc = cli.cmd_proposal("hold", role="pm", conn=studio_conn, ticket_id=99)
    assert rc == cli.PROPOSAL_ERROR_EXIT
    assert "99" in capsys.readouterr().err


def test_reorder_rejects_a_non_constituent_story(studio_conn, capsys):
    rc = cli.cmd_proposal(
        "reorder", role="pm", conn=studio_conn, ticket_id=1, ordered_story_ids=["s3"]
    )
    assert rc == cli.PROPOSAL_ERROR_EXIT
    assert "s3" in capsys.readouterr().err
