import json
from datetime import datetime, timezone
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from synlynk import release_approval_github as github
from synlynk.release_approval import Candidate, short_digest
from synlynk.release_gate_config import GateConfig

REPO = "owner/project"
CANDIDATE = Candidate("0.41.0", "a" * 40, "b" * 64)
DIGEST = short_digest(CANDIDATE)
NOW = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
STAMP = NOW.isoformat()
TICKET = {
    "title": "[RELEASE-APPROVAL] v0.41.0",
    "number": 10,
    "state": "open",
    "user": {"login": "requester"},
}
COMMENT = {
    "id": 42,
    "body": f"approve v0.41.0 {DIGEST}",
    "user": {"login": "approver", "type": "User"},
    "created_at": STAMP,
    "updated_at": STAMP,
}


def fake_runner(*, tickets=None, comment_pages=None, claim=404, done=404):
    ref = f"repos/{REPO}/git/ref/release-claims/v0.41.0-{DIGEST}"
    responses = {
        ("api", "--paginate", "--slurp",
         f"repos/{REPO}/issues?state=all&labels=release-approval"
         f"&sort=created&direction=desc&per_page=100"):
            [[TICKET]] if tickets is None else tickets,
        ("api", "--paginate", "--slurp", f"repos/{REPO}/issues/10/comments?per_page=100"):
            [[COMMENT]] if comment_pages is None else comment_pages,
        ("api", ref): claim,
        ("api", f"{ref}-done"): done,
    }

    def run(args):
        response = responses[tuple(args)]
        if isinstance(response, int):
            return CompletedProcess(args, 1, "", f"gh: API error (HTTP {response})\n")
        return CompletedProcess(args, 0, json.dumps(response), "")

    return run


def verify(runner, mode="enforce"):
    return github.verify_release_approval(
        CANDIDATE, repo=REPO, config=GateConfig(mode, ["approver"], 72),
        now=NOW, runner=runner,
    )


def test_off_does_not_call_github():
    def unexpected_call(args):
        pytest.fail(f"off mode called GitHub: {args}")

    result = verify(unexpected_call, "off")
    assert not result.approved
    assert result.reason == "mode=off"


def test_dry_run_reports_evaluation_and_refuses():
    result = verify(fake_runner(), "dry_run")
    assert not result.approved
    assert "mode=dry_run" in result.reason
    assert "approved" in result.reason


def test_enforce_approves_with_claim_refs_absent():
    result = verify(fake_runner())
    assert result.approved
    assert result.comment_id == 42
    assert result.state == "unclaimed"
    assert github.read_claim(fake_runner(), REPO, CANDIDATE.version, DIGEST) == (None, False)


def test_timeout_refuses():
    def timeout(args):
        raise TimeoutError

    result = verify(timeout)
    assert not result.approved
    assert "TimeoutError" in result.reason


def test_two_open_tickets_across_pages_are_ambiguous():
    runner = fake_runner(tickets=[[TICKET], [dict(TICKET, number=11)]])
    with pytest.raises(github.AmbiguousApproval):
        github.find_approval_ticket(runner, REPO, CANDIDATE.version)
    assert not verify(runner).approved


def test_closed_ticket_can_supply_approval():
    assert verify(fake_runner(tickets=[[dict(TICKET, state="closed")]])).approved


def test_requester_comes_from_ticket_author():
    assert not verify(fake_runner(tickets=[[dict(TICKET, user={"login": "approver"})]])).approved


@pytest.mark.parametrize("refs", [{"claim": 500}, {"done": 500}])
def test_ref_server_error_refuses(refs):
    assert not verify(fake_runner(**refs)).approved


def test_claim_and_done_refs_are_read():
    ref = {"object": {"sha": CANDIDATE.commit_sha}}
    assert verify(fake_runner(claim=ref)).state == "resume"
    assert not verify(fake_runner(claim=ref, done=ref)).approved


def test_later_page_revocation_refuses():
    stamp = NOW.replace(hour=11).isoformat()
    approval = dict(COMMENT, created_at=stamp, updated_at=stamp)
    revoke = dict(COMMENT, id=43, body=f"revoke v0.41.0 {DIGEST}")
    result = verify(fake_runner(comment_pages=[[approval], [revoke]]))
    assert not result.approved
    assert result.reason == "approval revoked"


@pytest.mark.parametrize("has_app_identity", [True, False])
def test_default_runner_uses_qa_app_or_refuses(monkeypatch, has_app_identity):
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")

    def role_runner(args, *, env, capture_output, text, timeout):
        assert args[:6] == ["synlynk", "gh", "--role", "qa", "--", "api"]
        assert env["SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH"] == "0"
        assert capture_output and text and timeout > 0
        if not has_app_identity:
            return CompletedProcess(args, 1, "", "no role-scoped App token")
        return fake_runner()(args[5:])

    monkeypatch.setattr("subprocess.run", role_runner)
    assert verify(None).approved is has_app_identity


def test_adapter_has_no_personal_auth_references():
    source = Path(github.__file__).read_text()
    assert "GH_TOKEN" not in source
    assert "host_auth" not in source
