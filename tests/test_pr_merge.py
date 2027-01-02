from subprocess import CompletedProcess
from unittest.mock import Mock

import pytest

from synlynk import pr_merge


SHA = "a" * 40
REFUSAL = "part of a stack and must be merged using the asynchronous merge REST API"


def result(out="", error="", code=0):
    return CompletedProcess([], code, out, error)


@pytest.fixture
def gh(monkeypatch):
    monkeypatch.setattr(pr_merge, "_run_pr_check", Mock(return_value=(True, "")))
    monkeypatch.setattr(pr_merge, "cmd_policy_check_merge", Mock(return_value=0))
    monkeypatch.setattr(pr_merge, "detect_remote_owner_repo", lambda: ("owner", "repo"))
    monkeypatch.setattr(pr_merge.time, "sleep", Mock())
    monkeypatch.setattr(pr_merge, "POLL_ATTEMPTS", 2)
    mock = Mock()
    monkeypatch.setattr(pr_merge, "_qa_gh", mock)
    return mock


def head(sha=SHA):
    return result('{"headRefOid": "%s", "state": "OPEN"}' % sha)


def test_plain_merge(gh):
    gh.side_effect = [head(), result()]
    assert pr_merge.cmd_pr_merge(12, SHA) == 0
    pr_merge._run_pr_check.assert_called_once_with(12)
    pr_merge.cmd_policy_check_merge.assert_called_once_with("qa")
    gh.assert_called_with(
        ["pr", "merge", "12", "--squash", "--match-head-commit", SHA, "--repo", "owner/repo"],
    )


@pytest.mark.parametrize("merged", [True, False])
def test_stack_merge(gh, merged):
    pending = result('HTTP/2.0 202 Accepted\n\n{"status":"pending"}')
    last = result('{"state":"MERGED"}') if merged else head()
    gh.side_effect = [head(), result(error=REFUSAL, code=1), pending, head(), last]
    assert pr_merge.cmd_pr_merge(12, SHA) == (0 if merged else 1)
    assert gh.call_args_list[2].args[0] == [
        "api", "--include", "--method", "PUT", "repos/owner/repo/pulls/12/merge-async",
        "-f", f"sha={SHA}", "-f", "merge_method=squash",
    ]
    assert gh.call_count == 5


def test_head_mismatch(gh):
    gh.return_value = head("b" * 40)
    assert pr_merge.cmd_pr_merge(12, SHA) == 1
    assert gh.call_count == 1


@pytest.mark.parametrize("gate", ["pr check", "policy"])
def test_gate_failure(gh, gate):
    if gate == "pr check":
        pr_merge._run_pr_check.return_value = (False, "blocked")
    else:
        pr_merge.cmd_policy_check_merge.return_value = 2
    assert pr_merge.cmd_pr_merge(12, SHA) == (1 if gate == "pr check" else 2)
    gh.assert_not_called()


def test_other_merge_refusal(gh):
    gh.side_effect = [head(), result(error="PR is part of a stack but is blocked", code=1)]
    assert pr_merge.cmd_pr_merge(12, SHA) == 1
    assert gh.call_count == 2


def test_pr_merge_registered_in_taxonomy():
    from synlynk.cli import build_parser
    from synlynk.taxonomy import get_entry, iter_leaf_commands

    assert "pr merge" in set(iter_leaf_commands(build_parser()))
    entry = get_entry("pr merge")
    assert entry["governs_stage"] == "release"
    assert entry["maturity_tier"] == 2
