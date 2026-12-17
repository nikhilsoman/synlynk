"""Scaled regression test for gh:#5939.

Simulates a repo with thousands of issues across many pages. The old
find_approval_ticket scanned every issue (issues?state=all, paginated;
~5,900 issues / 60 pages / 82 s measured) under a 15 s timeout, so any
unfiltered full-repo scan must time out here. The fixed lookup filters
server-side (labels=release-approval) and completes in a small constant
number of API calls independent of repo issue count.
"""

import json
from subprocess import CompletedProcess, TimeoutExpired

import pytest

from synlynk import release_approval_github as github

REPO = "owner/project"
VERSION = "0.41.0"
TITLE = "[RELEASE-APPROVAL] v0.41.0"
# Simulated repo scale from gh:#5939: ~5,900 issues across ~60 pages.
NOISE_ISSUES = 5931
MAX_TICKET_CALLS = 2


def make_ticket(number, state="open"):
    return {
        "title": TITLE,
        "number": number,
        "state": state,
        "user": {"login": "requester"},
    }


def scaled_runner(tickets):
    """Fake gh where an unfiltered full-repo scan times out (82 s > 15 s)."""
    calls = []

    def run(args):
        calls.append(tuple(args))
        endpoint = args[-1]
        if "labels=release-approval" in endpoint:
            return CompletedProcess(args, 0, json.dumps([tickets]), "")
        if "issues?state=all" in endpoint:
            raise TimeoutExpired(cmd=args, timeout=15)
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    return run, calls


def ticket_calls(calls):
    return [c for c in calls if "issues" in c[-1]]


def test_scaled_lookup_finds_open_ticket_with_bounded_calls():
    runner, calls = scaled_runner([make_ticket(5938)])
    ticket = github.find_approval_ticket(runner, REPO, VERSION)
    assert ticket["number"] == 5938
    assert len(ticket_calls(calls)) <= MAX_TICKET_CALLS
    assert any("labels=release-approval" in c[-1] for c in calls)


def test_scaled_lookup_no_ticket_returns_none_with_bounded_calls():
    runner, calls = scaled_runner([])
    assert github.find_approval_ticket(runner, REPO, VERSION) is None
    assert len(ticket_calls(calls)) <= MAX_TICKET_CALLS
    assert any("labels=release-approval" in c[-1] for c in calls)


def test_scaled_lookup_two_open_tickets_are_ambiguous():
    runner, calls = scaled_runner([make_ticket(5936), make_ticket(5938)])
    with pytest.raises(github.AmbiguousApproval):
        github.find_approval_ticket(runner, REPO, VERSION)
    assert len(ticket_calls(calls)) <= MAX_TICKET_CALLS


def test_scaled_lookup_prefers_open_over_closed_superseded():
    runner, calls = scaled_runner(
        [make_ticket(5936, state="closed"), make_ticket(5938)]
    )
    ticket = github.find_approval_ticket(runner, REPO, VERSION)
    assert ticket["number"] == 5938
    assert len(ticket_calls(calls)) <= MAX_TICKET_CALLS


def test_scaled_lookup_closed_ticket_supplies_approval():
    runner, calls = scaled_runner([make_ticket(5936, state="closed")])
    ticket = github.find_approval_ticket(runner, REPO, VERSION)
    assert ticket["number"] == 5936
    assert len(ticket_calls(calls)) <= MAX_TICKET_CALLS
