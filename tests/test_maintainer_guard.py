"""S5: MAINTAINER dry-run guard rails (observe + guard, v0.41.3).

Every assertion here is about *not* writing to GitHub. A proposed
``verified-fixed`` label and evidence comment are recorded as dry-run findings
only; excluded issue classes are never proposed against; and the 2026-12-18
false-close rule has a regression test so the backlog burndown sweep cannot
close owner tickets off a bare issue-number mention in a commit message.
"""

from unittest.mock import patch

import pytest

from synlynk.maintainer_guard import (
    EXCLUDED_ISSUE_LABELS,
    VERIFIED_FIXED_LABEL,
    append_guard_audit_entry,
    classify_changed_path,
    closure_guard_verdict,
    collect_verified_fixed_findings,
    evaluate_verified_fixed_proposal,
    is_maintainer_triage_issue,
    issue_exclusion_reason,
    pr_qualifies_as_remediation,
    read_guard_audit_log,
)


def _pr(number, files, merged=True):
    return {"number": number, "merged": merged, "files": list(files)}


def _issue(number=4242, title="Dispatch preflight drops the role token", labels=None):
    return {"number": number, "title": title, "body": "", "labels": list(labels or [])}


# --- path / PR classification ------------------------------------------------


@pytest.mark.parametrize(
    "path,expected",
    [
        ("synlynk/maintainer.py", "code"),
        ("bin/synlynk.py", "code"),
        ("tests/test_maintainer.py", "test"),
        ("synlynk/migrations/m0053_sweep_runs.py", "code"),
        ("docs/superpowers/specs/example-design.md", "docs"),
        ("project-docs/decisions/dec-example.md", "docs"),
        ("README.md", "docs"),
        ("CHANGELOG.md", "docs"),
    ],
)
def test_classify_changed_path(path, expected):
    assert classify_changed_path(path) == expected


def test_pr_qualifies_only_when_merged_and_touching_code_or_tests():
    assert pr_qualifies_as_remediation(_pr(1, ["synlynk/maintainer.py"]))
    assert pr_qualifies_as_remediation(_pr(2, ["tests/test_maintainer.py"]))
    assert not pr_qualifies_as_remediation(_pr(3, ["docs/blog/01-example.md"]))
    assert not pr_qualifies_as_remediation(
        _pr(4, ["synlynk/maintainer.py"], merged=False)
    )


def test_pr_qualifies_accepts_github_json_shape():
    gh_shape = {
        "number": 7,
        "state": "MERGED",
        "files": [{"path": "synlynk/cycle_sla.py"}, {"path": "README.md"}],
    }
    assert pr_qualifies_as_remediation(gh_shape)


# --- exclusions ---------------------------------------------------------------


@pytest.mark.parametrize("label", EXCLUDED_ISSUE_LABELS)
def test_excluded_labels_are_never_proposed_against(label):
    issue = _issue(labels=[label])
    assert issue_exclusion_reason(issue) == f"excluded_label:{label}"

    finding = evaluate_verified_fixed_proposal(
        issue, [_pr(99, ["synlynk/maintainer.py"])]
    )
    assert finding["eligible"] is False
    assert finding["proposed_label"] is None
    assert finding["proposed_comment"] is None
    assert finding["reason"] == f"excluded_label:{label}"


def test_decision_and_epic_issue_titles_are_excluded_without_labels():
    assert issue_exclusion_reason(_issue(title="[Decision] adopt sweep ledger")) == (
        "excluded_kind:decision"
    )
    assert issue_exclusion_reason(_issue(title="[Epic] sweeps operational")) == (
        "excluded_kind:epic"
    )
    assert issue_exclusion_reason(_issue()) is None


def test_issue_already_labelled_verified_fixed_is_not_reproposed():
    finding = evaluate_verified_fixed_proposal(
        _issue(labels=[VERIFIED_FIXED_LABEL]), [_pr(99, ["synlynk/maintainer.py"])]
    )
    assert finding["eligible"] is False
    assert finding["reason"] == "already_labelled"


# --- proposal evaluation -------------------------------------------------------


def test_merged_code_pr_yields_a_dry_run_proposal_not_a_write():
    finding = evaluate_verified_fixed_proposal(
        _issue(number=4242), [_pr(5150, ["synlynk/maintainer.py", "README.md"])]
    )

    assert finding["eligible"] is True
    assert finding["reason"] == "verified_fixed_proposed"
    assert finding["issue"] == 4242
    assert finding["proposed_label"] == VERIFIED_FIXED_LABEL
    assert "#5150" in finding["proposed_comment"]
    assert finding["evidence_prs"] == [5150]
    assert finding["dry_run"] is True
    assert finding["applied"] is False


def test_docs_only_pr_referencing_the_ticket_is_not_evidence():
    finding = evaluate_verified_fixed_proposal(
        _issue(), [_pr(5151, ["docs/blog/02-example.md", "project-docs/decisions/d.md"])]
    )
    assert finding["eligible"] is False
    assert finding["reason"] == "docs_only_evidence"
    assert finding["proposed_label"] is None


def test_no_merged_pr_reference_is_not_evidence():
    finding = evaluate_verified_fixed_proposal(_issue(), [])
    assert finding["eligible"] is False
    assert finding["reason"] == "no_merged_pr_reference"

    unmerged = evaluate_verified_fixed_proposal(
        _issue(), [_pr(5152, ["synlynk/maintainer.py"], merged=False)]
    )
    assert unmerged["reason"] == "no_merged_pr_reference"


def test_collect_findings_covers_every_issue_and_writes_an_audit_row(tmp_path):
    issues = [
        _issue(number=1, title="Role token dropped"),
        _issue(number=2, title="Owner question", labels=["needs-user-review"]),
        _issue(number=3, title="Blog typo"),
    ]
    prs_by_issue = {
        1: [_pr(10, ["synlynk/dispatch.py"])],
        2: [_pr(11, ["synlynk/dispatch.py"])],
        3: [_pr(12, ["docs/blog/03-example.md"])],
    }

    findings = collect_verified_fixed_findings(
        issues,
        pr_lookup=lambda number: prs_by_issue.get(number, []),
        repo_root=str(tmp_path),
        cycle_id="cycle-s5",
    )

    assert [f["issue"] for f in findings] == [1, 2, 3]
    assert [f["eligible"] for f in findings] == [True, False, False]
    assert all(f["dry_run"] is True and f["applied"] is False for f in findings)

    audit = read_guard_audit_log(str(tmp_path))
    assert len(audit) == 3
    assert {entry["cycle_id"] for entry in audit} == {"cycle-s5"}
    assert all(entry["applied"] is False for entry in audit)


def test_guard_audit_log_is_append_only(tmp_path):
    append_guard_audit_entry(str(tmp_path), {"issue": 1, "applied": False})
    append_guard_audit_entry(str(tmp_path), {"issue": 2, "applied": False})
    assert [entry["issue"] for entry in read_guard_audit_log(str(tmp_path))] == [1, 2]


# --- closure guard (#6158 regression) -------------------------------------------


def test_closure_guard_blocks_every_close_while_dry_run_is_the_default():
    verdict = closure_guard_verdict(
        _issue(number=5886, title="[Maintainer Triage] SWEEP_CYCLE_FAILED"),
        [_pr(10, ["synlynk/maintainer.py"])],
    )
    assert verdict["may_close"] is False
    assert verdict["dry_run"] is True
    assert verdict["reason"] == "dry_run_default"


def test_closure_guard_blocks_owner_tickets_even_when_closing_is_allowed():
    """#6158 regression: the burndown loop closed owner tickets that were never
    its own triage issues, off a commit-message mention alone."""
    verdict = closure_guard_verdict(
        _issue(number=5886, title="Sweeps operational tracking"),
        [_pr(10, ["synlynk/maintainer.py"])],
        dry_run=False,
        allow_close=True,
    )
    assert verdict["may_close"] is False
    assert verdict["reason"] == "not_own_triage_issue"


def test_closure_guard_blocks_excluded_labels_even_on_own_triage_issue():
    verdict = closure_guard_verdict(
        _issue(
            number=7,
            title="[Maintainer Triage] GOAL_BUCKET_DRIFT",
            labels=["needs-user-review"],
        ),
        [_pr(10, ["synlynk/maintainer.py"])],
        dry_run=False,
        allow_close=True,
    )
    assert verdict["may_close"] is False
    assert verdict["reason"] == "excluded_label:needs-user-review"


def test_closure_guard_blocks_docs_only_evidence_on_own_triage_issue():
    verdict = closure_guard_verdict(
        _issue(number=7, title="[Maintainer Triage] GOAL_BUCKET_DRIFT"),
        [_pr(10, ["docs/blog/04-example.md"])],
        dry_run=False,
        allow_close=True,
    )
    assert verdict["may_close"] is False
    assert verdict["reason"] == "docs_only_evidence"


def test_closure_guard_permits_own_triage_issue_with_code_evidence_when_granted():
    verdict = closure_guard_verdict(
        _issue(number=7, title="[Maintainer Triage] GOAL_BUCKET_DRIFT"),
        [_pr(10, ["synlynk/maintainer.py"])],
        dry_run=False,
        allow_close=True,
    )
    assert verdict["may_close"] is True
    assert verdict["reason"] == "own_triage_with_merged_code_evidence"


def test_is_maintainer_triage_issue():
    assert is_maintainer_triage_issue(_issue(title="[Maintainer Triage] FOO"))
    assert not is_maintainer_triage_issue(_issue(title="Something else"))


# --- burndown sweep wiring -------------------------------------------------------


def test_burndown_sweep_records_findings_and_closes_nothing(tmp_path):
    """Even with dry_run=False, v0.41.3 performs no GitHub close."""
    from synlynk.maintainer import run_backlog_burndown_sweep

    sample_issues = [
        {
            "number": 5886,
            "title": "Sweeps operational tracking",
            "body": "parent ticket",
            "labels": [],
        },
    ]
    closes: list = []

    def fake_run(cmd, *args, **kwargs):
        if "issue" in cmd and "close" in cmd:
            closes.append(cmd)

        class _Res:
            returncode = 0
            stdout = "fix(sweeps): guard rails (gh:#5886)\x1f"

        return _Res()

    with patch("synlynk.backlog.fetch_open_github_issues", return_value=sample_issues):
        with patch("subprocess.run", side_effect=fake_run):
            result = run_backlog_burndown_sweep(
                repo_root=str(tmp_path),
                dry_run=False,
                pr_lookup=lambda number: [_pr(6179, ["synlynk/maintainer.py"])],
            )

    assert closes == []
    assert result["closed_count"] == 0
    assert result["remediated_count"] == 1
    findings = result["guard_findings"]
    assert [f["issue"] for f in findings] == [5886]
    assert findings[0]["eligible"] is True
    assert findings[0]["applied"] is False
    assert result["guard_blocked"][0]["reason"] == "close_not_granted"


def test_burndown_sweep_still_refuses_an_owner_ticket_under_an_explicit_grant(tmp_path):
    """#6158 regression at the sweep boundary: even with the close grant on, an
    owner ticket that is not the role's own triage issue is never closed."""
    from synlynk.maintainer import run_backlog_burndown_sweep

    sample_issues = [
        {
            "number": 5886,
            "title": "Sweeps operational tracking",
            "body": "parent ticket",
            "labels": [],
        },
    ]
    closes: list = []

    def fake_run(cmd, *args, **kwargs):
        if "issue" in cmd and "close" in cmd:
            closes.append(cmd)

        class _Res:
            returncode = 0
            stdout = "fix(sweeps): guard rails (gh:#5886)\x1f"

        return _Res()

    with patch("synlynk.backlog.fetch_open_github_issues", return_value=sample_issues):
        with patch("subprocess.run", side_effect=fake_run):
            result = run_backlog_burndown_sweep(
                repo_root=str(tmp_path),
                dry_run=False,
                allow_close=True,
                pr_lookup=lambda number: [_pr(6179, ["synlynk/maintainer.py"])],
            )

    assert closes == []
    assert result["closed_count"] == 0
    assert result["guard_blocked"][0]["reason"] == "not_own_triage_issue"


def test_promote_mode_action_passes_the_cycle_id_and_never_grants_closing(tmp_path):
    """The registered action may run in promote mode; it still closes nothing."""
    from synlynk import maintainer

    captured: dict = {}

    def fake_sweep(**kwargs):
        captured.update(kwargs)
        return {"proposals": [], "sprint_staged": None, "guard_findings": []}

    with patch.object(maintainer, "run_backlog_burndown_sweep", fake_sweep):
        maintainer._run_backlog_burndown_action(
            mode="promote", repo_root=str(tmp_path), cycle_id="cycle-s5-promote"
        )

    assert captured["cycle_id"] == "cycle-s5-promote"
    assert captured["dry_run"] is False
    assert "allow_close" not in captured


def test_burndown_sweep_looks_up_evidence_once_per_candidate_only(tmp_path):
    """An issue no commit message points at costs no evidence lookup at all."""
    from synlynk.maintainer import run_backlog_burndown_sweep

    sample_issues = [
        {"number": 5886, "title": "Referenced ticket", "body": "", "labels": []},
        {"number": 9999, "title": "Unreferenced ticket", "body": "", "labels": []},
    ]
    looked_up: list = []

    def fake_run(cmd, *args, **kwargs):
        class _Res:
            returncode = 0
            stdout = "fix(sweeps): guard rails (gh:#5886)\x1f"

        return _Res()

    def lookup(number):
        looked_up.append(number)
        return [_pr(6179, ["synlynk/maintainer.py"])]

    with patch("synlynk.backlog.fetch_open_github_issues", return_value=sample_issues):
        with patch("subprocess.run", side_effect=fake_run):
            result = run_backlog_burndown_sweep(
                repo_root=str(tmp_path), dry_run=True, pr_lookup=lookup
            )

    assert looked_up == [5886]
    assert [f["issue"] for f in result["guard_findings"]] == [5886]
