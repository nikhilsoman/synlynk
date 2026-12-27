import json
from types import SimpleNamespace

import pytest

from synlynk import tpm_sweep
from tests.planning_helpers import make_sweep_db


@pytest.mark.parametrize(
    "mode,author,issue,event,proposed",
    [
        ("enforce", "owner", 6078, "role_directive_observed", True),
        ("enforce", "guest", 6078, "role_directive_observed", False),
        ("enforce", "owner", 9999, "role_directive_unlinked", False),
        (None, "owner", 6078, "role_directive_observed", False),
        ("off", "owner", 6078, None, False),
    ],
)
def test_poll_processes_directive_under_policy(tmp_path, monkeypatch, mode, author, issue, event, proposed):
    conn = make_sweep_db()
    conn.execute(
        "INSERT INTO approval_tickets(story_id, action, issue_url) VALUES "
        "(?, 'release_proposal', ?)", ("release", f"https://github.com/owner/repo/issues/{issue}"),
    )
    comments = [{"body": "@qa review migration", "author": {"login": author}, "id": "comment-7"}]
    monkeypatch.setattr("synlynk.gh_role.run_gh_as_role", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=json.dumps({"comments": comments}),
    ))
    planning = {} if mode is None else {"act_on_role_directives_mode": mode}
    (tmp_path / ".synlynk").mkdir()
    (tmp_path / ".synlynk/policy.json").write_text(json.dumps({"planning": planning}))
    monkeypatch.chdir(tmp_path)
    tpm_sweep.poll_and_process_proposal_comments(conn)
    assert conn.execute("SELECT event_type FROM events").fetchall() == ([(event,)] if event else [])
    tpm_sweep.poll_and_process_proposal_comments(conn)
    stories = conn.execute("SELECT role, goal_id, title FROM stories WHERE status='proposed'").fetchall()
    assert stories == ([("qa", "goal-test", "review migration")] if proposed else [])
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone() == (0,)
