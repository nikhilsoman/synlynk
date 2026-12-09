import json
import sqlite3

from synlynk import native_capture as nc


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE cost_entries (id INTEGER PRIMARY KEY, cost_source TEXT, session_id TEXT, pr_number INT, story_id TEXT, "
              "job_id TEXT, turn_usage_json TEXT)")
    c.execute("CREATE TABLE session_pr_links (session_id TEXT, pr_number INT, role TEXT, first_seen_ts TEXT, source TEXT, "
              "UNIQUE(session_id, pr_number, role))")
    return c


def _derived(c, sid="s1"):
    c.execute("INSERT INTO cost_entries (cost_source, session_id, turn_usage_json) VALUES ('transcript_derived', ?, '{}')", (sid,))


def _link(c, pr, source, sid="s1", role="implementer"):
    c.execute("INSERT INTO session_pr_links VALUES (?, ?, ?, 't', ?)", (sid, pr, role, source))


def test_manual_beats_pr_link_beats_tool_use():
    c = _conn(); _derived(c)
    _link(c, 10, "tool-use"); _link(c, 11, "pr-link"); _link(c, 12, "manual")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] == 12


def test_tool_use_only_is_heuristic():
    c = _conn(); _derived(c); _link(c, 10, "tool-use")
    nc.attribute_session(c, "s1")
    blob = json.loads(c.execute("SELECT turn_usage_json FROM cost_entries").fetchone()[0])
    assert blob["link_confidence"] == "heuristic"


def test_no_links_leaves_row_unattributed():
    c = _conn(); _derived(c)
    assert nc.attribute_session(c, "s1") is None
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] is None


def test_existing_pr_number_is_never_overwritten():
    c = _conn(); _derived(c)
    c.execute("UPDATE cost_entries SET pr_number=99")
    _link(c, 10, "manual")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] == 99


def test_story_inherited_from_dispatched_row_on_same_pr():
    c = _conn(); _derived(c); _link(c, 10, "manual")
    c.execute("INSERT INTO cost_entries (cost_source, session_id, pr_number, story_id, job_id) VALUES ('dispatch', 'x', 10, 'story-abc', 'job-1')")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT story_id FROM cost_entries WHERE cost_source='transcript_derived'").fetchone()[0] == "story-abc"


def test_manual_link_upgrades_existing_tool_use_link_for_same_pr_and_role():
    c = _conn(); _derived(c)
    nc._upsert_link(c, "s1", 10, "implementer", "t", "tool-use")
    nc._upsert_link(c, "s1", 10, "implementer", "t", "manual")
    assert c.execute("SELECT source FROM session_pr_links").fetchone()[0] == "manual"
    nc._upsert_link(c, "s1", 10, "implementer", "t", "tool-use")  # never downgrades
    assert c.execute("SELECT source FROM session_pr_links").fetchone()[0] == "manual"


def test_attribute_pending_covers_already_final_sessions():
    c = _conn(); _derived(c, "s1"); _derived(c, "s2")
    _link(c, 10, "manual", sid="s1")           # s2 has no link
    assert nc.attribute_pending(c) == 1
    prs = dict(c.execute("SELECT session_id, pr_number FROM cost_entries").fetchall())
    assert prs == {"s1": 10, "s2": None}
    assert nc.attribute_pending(c) == 0         # idempotent


def test_most_links_wins_within_a_source_then_lowest_pr():
    c = _conn(); _derived(c)
    _link(c, 30, "tool-use", role="implementer"); _link(c, 30, "tool-use", role="reviewer"); _link(c, 20, "tool-use")
    nc.attribute_session(c, "s1")
    assert c.execute("SELECT pr_number FROM cost_entries").fetchone()[0] == 30
