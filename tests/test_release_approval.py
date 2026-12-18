from datetime import datetime, timedelta, timezone

import pytest

from synlynk.release_approval import (
    Candidate, changelog_digest, evaluate_approval, short_digest,
)

CL = "## [v1.2.3] - 2026-12-15\n\n### Added\n- thing\n\n## [v1.2.2]\n- old\n"
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
SHA = "a" * 40


def cand(sha=SHA, cl=CL):
    return Candidate("1.2.3", sha, changelog_digest(cl, "1.2.3"))


def comment(cid, body, login="nikhil", typ="User", at=NOW - timedelta(hours=1), edited=False):
    ts = at.isoformat()
    return {"id": cid, "body": body, "user": {"login": login, "type": typ},
            "created_at": ts, "updated_at": (at + timedelta(minutes=5)).isoformat() if edited else ts}


def ok_kwargs(**over):
    base = dict(approvers=["nikhil"], requester="synlynk-pm[bot]", ttl_hours=72,
                now=NOW, claim=None, done=False)
    base.update(over)
    return base


def test_changelog_digest_only_covers_its_section():
    other = CL.replace("- old", "- changed")
    assert changelog_digest(CL, "1.2.3") == changelog_digest(other, "1.2.3")
    assert changelog_digest(CL, "1.2.3") != changelog_digest(CL.replace("- thing", "- other"), "1.2.3")


def test_changelog_digest_missing_section_raises():
    with pytest.raises(ValueError):
        changelog_digest(CL, "9.9.9")


def test_valid_approval_is_approved_unclaimed():
    c = cand()
    r = evaluate_approval(c, [comment(1, f"approve v1.2.3 {short_digest(c)}")], **ok_kwargs())
    assert r.approved and r.comment_id == 1 and r.state == "unclaimed"


@pytest.mark.parametrize("name,kw", [
    ("bot", dict(typ="Bot")),
    ("not_listed", dict(login="mallory")),
    ("requester", dict(login="synlynk-pm[bot]")),
    ("expired", dict(at=NOW - timedelta(hours=73))),
    ("edited", dict(edited=True)),
])
def test_invalid_comment_is_refused(name, kw):
    c = cand()
    extra = {"approvers": ["nikhil", "synlynk-pm[bot]"]} if name == "requester" else {}
    r = evaluate_approval(c, [comment(1, f"approve v1.2.3 {short_digest(c)}", **kw)], **ok_kwargs(**extra))
    assert not r.approved


def test_wrong_digest_or_version_refused():
    c = cand()
    assert not evaluate_approval(c, [comment(1, "approve v1.2.3 000000000000")], **ok_kwargs()).approved
    assert not evaluate_approval(c, [comment(1, f"approve v1.2.4 {short_digest(c)}")], **ok_kwargs()).approved


def test_changed_sha_changes_digest():
    assert short_digest(cand()) != short_digest(cand(sha="b" * 40))


def test_revoke_after_approve_refuses_but_reapprove_restores():
    c = cand(); d = short_digest(c)
    cs = [comment(1, f"approve v1.2.3 {d}", at=NOW - timedelta(hours=3)),
          comment(2, f"revoke v1.2.3 {d}", at=NOW - timedelta(hours=2))]
    assert not evaluate_approval(c, cs, **ok_kwargs()).approved
    cs.append(comment(3, f"approve v1.2.3 {d}", at=NOW - timedelta(hours=1)))
    assert evaluate_approval(c, cs, **ok_kwargs()).approved


def test_revoke_by_non_approver_is_ignored():
    c = cand(); d = short_digest(c)
    cs = [comment(1, f"approve v1.2.3 {d}", at=NOW - timedelta(hours=3)),
          comment(2, f"revoke v1.2.3 {d}", login="mallory", at=NOW - timedelta(hours=2))]
    assert evaluate_approval(c, cs, **ok_kwargs()).approved


def test_claim_states():
    c = cand(); cs = [comment(1, f"approve v1.2.3 {short_digest(c)}")]
    mine = {"sha": SHA, "digest": short_digest(c)}
    assert evaluate_approval(c, cs, **ok_kwargs(claim=mine)).state == "resume"
    assert not evaluate_approval(c, cs, **ok_kwargs(claim=mine, done=True)).approved
    other = {"sha": "b" * 40, "digest": short_digest(c)}
    assert not evaluate_approval(c, cs, **ok_kwargs(claim=other)).approved


def test_ttl_hard_cap_is_168():
    c = cand()
    old = comment(1, f"approve v1.2.3 {short_digest(c)}", at=NOW - timedelta(hours=200))
    assert not evaluate_approval(c, [old], **ok_kwargs(ttl_hours=10_000)).approved


def test_garbage_comments_never_approve():
    c = cand()
    assert not evaluate_approval(c, [{"id": 1}, None, "x"], **ok_kwargs()).approved


@pytest.mark.parametrize("at", [NOW + timedelta(seconds=1), NOW.replace(tzinfo=None)])
def test_invalid_approval_timestamp_is_refused(at):
    c = cand()
    cs = [comment(1, f"approve v1.2.3 {short_digest(c)}", at=at)]
    assert not evaluate_approval(c, cs, **ok_kwargs()).approved


def test_ambiguous_approval_and_revocation_are_refused():
    c = cand()
    d = short_digest(c)
    cs = [comment(1, f"revoke v1.2.3 {d}"), comment(2, f"approve v1.2.3 {d}")]
    assert not evaluate_approval(c, cs, **ok_kwargs()).approved


@pytest.mark.parametrize("kwargs", [
    {"ttl_hours": True},
    {"approvers": "nikhil"},
    {"requester": None},
    {"done": None},
])
def test_malformed_policy_inputs_are_refused(kwargs):
    c = cand()
    cs = [comment(1, f"approve v1.2.3 {short_digest(c)}")]
    assert not evaluate_approval(c, cs, **ok_kwargs(**kwargs)).approved


def test_duplicate_changelog_section_raises():
    with pytest.raises(ValueError):
        changelog_digest(CL + CL, "1.2.3")
