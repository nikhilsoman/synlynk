---
status: implemented
---

# Governed Release Approval Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repo, implementation tasks are dispatched with `synlynk dispatch` to Codex/Grok/Agy and reviewed cross-harness.

**Goal:** Replace the hardcoded release-publication hold (Python stub plus CI `publication-hold` jobs) with a human-approved, exact-candidate gate verified by one shared verifier.

**Architecture:** A pure evaluator (`synlynk/release_approval.py`) decides approval from candidate + ticket comments + claim/done refs + policy. Thin adapters read GitHub (fail closed) and create claim refs atomically. `assert_release_publication_enabled()` and a CI `approval-check` job both call it. Mode defaults to `off`; nothing changes behavior until a human sets `enforce`.

**Tech Stack:** Python 3 stdlib, `gh` via `run_gh_as_role` / `gh api`, sqlite migrations (`synlynk/migrations/`), GitHub Actions YAML, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-governed-release-approval-gate-design.md` (approved; DECIDE record `project-docs/decisions/2026-12-15-approve-design-docs-superpowers-specs-20.md`). Parent issue gh:#5895.

**Hard rules for every task:** never use the personal GitHub token; never edit `assert_release_publication_enabled()` or `.github/workflows/release-*.yml` outside the task that owns it; any code path that errors, times out or sees ambiguous data returns not-approved; run `pytest -q` (never `-v`) for full-suite checks; branch from `origin/main` in its own worktree.

## File structure

| File | Responsibility | Task |
|---|---|---|
| `synlynk/release_approval.py` | Pure candidate/digest/evaluation logic, `ApprovalResult` | 1 |
| `synlynk/release_gate_config.py` | Read + validate `release_authority` gate fields | 2 |
| `synlynk/release_approval_github.py` | Read ticket comments + claim/done refs; create claim/done refs | 3, 4 |
| `synlynk/migrations/m00NN_release_approvals.py` | Local audit mirror table | 5 |
| `synlynk/release_approval_request.py` | `request-approval` ticket creation | 6 |
| `synlynk/release_sop.py`, `synlynk/release_publish.py`, `synlynk/tpm_sweep.py` | Call sites of the stub | 7 |
| `scripts/release_guard.py`, `.github/workflows/release-pypi.yml`, `release-vscode.yml` | CI `approval-check` + done marker | 8 |
| `docs/runbooks/release-approval-gate.md` | Human rehearsal and enforce runbook | 9 |
| `tests/test_release_approval*.py` etc. | Per task | all |

---

### Task 1: Pure candidate, digest and approval evaluator

**Files:**
- Create: `synlynk/release_approval.py`
- Test: `tests/test_release_approval.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_release_approval.py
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
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_release_approval.py -q`
Expected: FAIL (`ModuleNotFoundError: synlynk.release_approval`).

- [ ] **Step 3: Implement**

```python
# synlynk/release_approval.py
"""Pure release-approval evaluation (gh:#5895). No I/O; every error path is not-approved."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

TTL_HARD_CAP_HOURS = 168
_PHRASE = re.compile(r"^\s*(approve|revoke) v(\d+\.\d+\.\d+) ([0-9a-f]{12})\s*$")


@dataclass(frozen=True)
class Candidate:
    version: str
    commit_sha: str
    changelog_digest: str


@dataclass(frozen=True)
class ApprovalResult:
    approved: bool
    reason: str
    comment_id: Optional[int] = None
    state: str = ""  # "unclaimed" | "resume" when approved


def _refuse(reason: str) -> ApprovalResult:
    return ApprovalResult(False, reason)


def changelog_digest(changelog: str, version: str) -> str:
    start = re.search(rf"^## \[v{re.escape(version)}\][^\n]*$", changelog, re.M)
    if not start:
        raise ValueError(f"CHANGELOG has no section for v{version}")
    rest = changelog[start.end():]
    nxt = re.search(r"^## \[", rest, re.M)
    section = changelog[start.start(): start.end() + (nxt.start() if nxt else len(rest))]
    return hashlib.sha256(section.strip().encode()).hexdigest()


def manifest_digest(c: Candidate) -> str:
    return hashlib.sha256(f"{c.version}\n{c.commit_sha}\n{c.changelog_digest}".encode()).hexdigest()


def short_digest(c: Candidate) -> str:
    return manifest_digest(c)[:12]


def _parse_ts(value: Any) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def evaluate_approval(
    candidate: Candidate,
    comments: list,
    *,
    approvers: list,
    requester: str,
    ttl_hours: int,
    now: datetime,
    claim: Optional[dict],
    done: bool,
) -> ApprovalResult:
    try:
        return _evaluate(candidate, comments, approvers, requester, ttl_hours, now, claim, done)
    except Exception as exc:  # fail closed on any malformed input
        return _refuse(f"verifier error: {type(exc).__name__}")


def _evaluate(candidate, comments, approvers, requester, ttl_hours, now, claim, done) -> ApprovalResult:
    ttl = min(int(ttl_hours), TTL_HARD_CAP_HOURS)
    digest = short_digest(candidate)
    events = []
    for c in comments:
        if not isinstance(c, dict):
            continue
        m = _PHRASE.match(str(c.get("body", "")))
        user = c.get("user") or {}
        if not m or m.group(2) != candidate.version or m.group(3) != digest:
            continue
        if user.get("type") != "User" or user.get("login") not in approvers:
            continue
        events.append((_parse_ts(c["created_at"]), m.group(1), c))
    events.sort(key=lambda e: e[0])
    live = None
    for _ts, kind, c in events:
        if kind == "approve":
            if c["updated_at"] != c["created_at"]:
                continue  # edited approvals never count
            if (c["user"]["login"] == requester):
                continue
            live = c
        else:
            live = None
    if live is None:
        return _refuse("no valid approval for this exact candidate")
    if now - _parse_ts(live["created_at"]) > timedelta(hours=ttl):
        return _refuse("approval expired")
    if done:
        return _refuse("candidate already published (done ref present)")
    if claim is not None:
        if claim.get("sha") != candidate.commit_sha or claim.get("digest") != digest:
            return _refuse("conflicting claim for a different candidate")
        return ApprovalResult(True, "resume interrupted publication", live["id"], "resume")
    return ApprovalResult(True, "approved", live["id"], "unclaimed")
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_release_approval.py -q`
Expected: all pass.

- [ ] **Step 5: Mutation check.** Temporarily delete each refusal branch (type check, allowlist, edited check, TTL, done, claim mismatch) one at a time and confirm at least one test fails each time; restore.

- [ ] **Step 6: Commit** `git add synlynk/release_approval.py tests/test_release_approval.py && git commit -m "feat: pure release approval evaluator (gh:#5895)"`

---

### Task 2: Gate configuration and policy validation

**Files:**
- Create: `synlynk/release_gate_config.py`
- Modify: `synlynk/policy.py:67` (add defaults to `release_authority`)
- Test: `tests/test_release_gate_config.py`

- [ ] **Step 1: Failing tests**

```python
# tests/test_release_gate_config.py
import pytest
from synlynk.release_gate_config import GateConfig, load_gate_config

def test_defaults_are_off_and_closed():
    cfg = load_gate_config({"release_authority": {"can_cut_release": ["pm"]}})
    assert cfg == GateConfig(mode="off", approvers=[], ttl_hours=72)

def test_enforce_requires_approvers():
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "enforce", "approvers": []}})

def test_unknown_mode_rejected():
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "yes"}})

def test_ttl_capped_at_168():
    cfg = load_gate_config({"release_authority": {"approval_ttl_hours": 9999}})
    assert cfg.ttl_hours == 168

def test_approver_must_not_be_bot_login():
    with pytest.raises(ValueError):
        load_gate_config({"release_authority": {"approval_gate_mode": "dry_run", "approvers": ["x[bot]"]}})
```

- [ ] **Step 2:** `pytest tests/test_release_gate_config.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement**

```python
# synlynk/release_gate_config.py
"""Release approval gate configuration (gh:#5895). Invalid config raises; callers treat that as closed."""
from __future__ import annotations
from dataclasses import dataclass

MODES = ("off", "dry_run", "enforce")


@dataclass(frozen=True)
class GateConfig:
    mode: str
    approvers: list
    ttl_hours: int


def load_gate_config(policy: dict) -> GateConfig:
    ra = (policy or {}).get("release_authority", {}) or {}
    mode = ra.get("approval_gate_mode", "off")
    if mode not in MODES:
        raise ValueError(f"approval_gate_mode must be one of {MODES}, got {mode!r}")
    approvers = list(ra.get("approvers", []))
    if any(a.endswith("[bot]") for a in approvers):
        raise ValueError("approvers must be human logins, not bot identities")
    if mode == "enforce" and not approvers:
        raise ValueError("enforce mode requires a non-empty approvers list")
    ttl = min(int(ra.get("approval_ttl_hours", 72)), 168)
    return GateConfig(mode=mode, approvers=approvers, ttl_hours=ttl)
```

In `synlynk/policy.py` change the `release_authority` default to `{"can_cut_release": ["pm"], "requires_human_approval": True, "approval_gate_mode": "off", "approvers": [], "approval_ttl_hours": 72}`. Do NOT edit `.synlynk/policy.json` (human-only switch).

- [ ] **Step 4:** `pytest tests/test_release_gate_config.py tests/test_policy*.py -q` → pass.
- [ ] **Step 5: Commit** `feat: release gate config, mode off by default (gh:#5895)`

---

### Task 3: Read-only GitHub adapter and `verify_release_approval`

**Files:**
- Create: `synlynk/release_approval_github.py`
- Test: `tests/test_release_approval_github.py`

Interface (all functions take an injectable `runner` for tests; default runs `gh api` through `run_gh_as_role("qa", ...)` with read-only calls, never the personal token):

- `find_approval_ticket(runner, repo, version) -> dict | None` (search issues titled `[RELEASE-APPROVAL] v{version}`; more than one open match is ambiguous → raise `AmbiguousApproval`).
- `list_comments(runner, repo, issue_number) -> list[dict]`.
- `read_claim(runner, repo, version, digest) -> (claim|None, done: bool)` reading `refs/release-claims/v{version}-{digest}` and `...-done` via `gh api repos/{repo}/git/ref/...` (404 → absent; any other error → raise).
- `verify_release_approval(candidate, *, repo, config, now, runner=None) -> ApprovalResult`: mode `off`/`dry_run` returns not-approved with reason `mode=<mode>` (dry_run also includes the evaluated result in `reason`); `enforce` reads ticket, comments, refs, calls `evaluate_approval`; every exception becomes not-approved.

- [ ] **Step 1: Failing tests** with a fake runner: mode off → refused; dry_run → refused but reason mentions evaluation; enforce + valid fixtures → approved; runner raising `TimeoutError` → refused; two open tickets → refused; claim 404 → absent; claim 500 → refused; requester taken from the ticket author login.
- [ ] **Step 2:** run, expect FAIL.
- [ ] **Step 3: Implement** (JSON parse of `gh api` stdout; `claim` dict `{sha, digest}` from ref object sha plus the digest in the ref name).
- [ ] **Step 4:** run, expect pass; include a test that grep-asserts the module never references `GH_TOKEN` or `host_auth`.
- [ ] **Step 5: Commit** `feat: read-only approval verifier adapter (gh:#5895)`

---

### Task 4: Atomic claim and done refs

**Files:**
- Modify: `synlynk/release_approval_github.py`
- Test: `tests/test_release_approval_claims.py`

Functions: `create_claim(runner, repo, candidate, approval_comment_id, attempt_id)` posts `git/refs` with `ref=refs/release-claims/v{version}-{digest}` and `sha=candidate.commit_sha` (HTTP 422 "Reference already exists" → return `ClaimExists`, which the caller treats as a resume only if `read_claim` shows the same sha+digest); `create_done(runner, repo, candidate)` creates the `-done` ref (idempotent); neither ever force-updates or deletes.

- [ ] **Step 1: Failing tests** with a fake runner simulating GitHub ref semantics: two concurrent `create_claim` calls → exactly one succeeds, the other gets `ClaimExists`; resume path for same candidate; `create_done` twice is a no-op; no function issues `PATCH`/`DELETE`.
- [ ] **Step 2-4:** run fail, implement, run pass.
- [ ] **Step 5: Commit** `feat: atomic release claim and done refs (gh:#5895)`

---

### Task 5: Local audit mirror migration

**Files:**
- Create: `synlynk/migrations/m00NN_release_approvals.py` (NN = next free number after the latest on `origin/main`; #5891 may add 46 first, so check `ls synlynk/migrations` at branch time)
- Modify: `synlynk/migrations/runner.py` (import and register)
- Modify: `synlynk/release_approval_github.py` (best-effort `record_audit(conn, event)`; failure to write never changes the gate decision)
- Test: `tests/test_release_approvals_migration.py`

Schema: `release_approvals(approval_comment_id INTEGER PRIMARY KEY, version TEXT NOT NULL, commit_sha TEXT NOT NULL, manifest_digest TEXT NOT NULL, event TEXT NOT NULL, at TEXT NOT NULL)`; events `approved|claimed|resumed|completed|refused`.

- [ ] **Step 1: Failing test** modelled on the existing migration tests: fresh DB reaches the new `user_version`, table exists, re-running is idempotent.
- [ ] **Step 2-4:** implement following `m0045_review_attempts.py` (`Migration(version=NN, name="release_approvals", up=_up)`), register in `runner.py`, run migration test suite `pytest tests -k migration -q`.
- [ ] **Step 5: Commit** `feat: release_approvals audit mirror migration (gh:#5895)`

---

### Task 6: `synlynk release request-approval`

**Files:**
- Create: `synlynk/release_approval_request.py`
- Modify: CLI registration in `synlynk/release_publish.py` / the release subparser (follow how `--check-docs` is wired) and `synlynk/policy.py` (allow roles `pm`, `tpm` only)
- Test: `tests/test_release_request_approval.py`

Behaviour: build the candidate from `VERSION`, `git rev-parse HEAD` (must be reachable from `origin/main`), and `CHANGELOG.md`; open or reuse (same digest) a ticket titled `[RELEASE-APPROVAL] vX.Y.Z` through `run_gh_as_role(role, ...)` with a body containing version, SHA, changelog digest, short digest, docs-check result, CI status, PR count and the exact `approve`/`revoke` phrases. A different digest for the same version closes nothing automatically: it opens a new ticket and comments the supersession on the old one.

- [ ] **Step 1: Failing tests:** idempotent for same digest; role `qa`/`dev` refused; commit not on `origin/main` refused; body contains the exact phrase `approve v1.2.3 <digest>`; never calls anything with the personal token (assert env passed to the runner has no `GH_TOKEN` from host auth).
- [ ] **Step 2-4:** run fail, implement, run pass.
- [ ] **Step 5: Commit** `feat: release request-approval command (gh:#5895)`

---

### Task 7: Wire the Python call sites

**Files:**
- Modify: `synlynk/release_sop.py:22-29, 120, 192, 368`, `synlynk/release_publish.py:259-261`, `synlynk/tpm_sweep.py:600-621`
- Test: `tests/test_release_publication_gate_wiring.py`, update existing tests asserting the unconditional raise

Change `assert_release_publication_enabled()` to `assert_release_publication_enabled(candidate: Candidate | None = None)`: with no candidate, mode `off` or any error raises `ReleasePublicationBlocked` exactly as today; with a candidate it calls `verify_release_approval` and raises `ReleasePublicationBlocked(result.reason)` unless approved. Callers build the candidate once (`build_candidate(root)` helper in `release_approval.py` reading `VERSION`, HEAD and CHANGELOG) and pass it. The publisher must call `create_claim` (or confirm a resume) before pushing the tag and `create_done` after `gh release create` succeeds; failure of either aborts and rolls back via the existing #5701 pending-marker path. `tpm_sweep` keeps catching `ReleasePublicationBlocked`.

- [ ] **Step 1: Failing tests:** with default policy (mode `off`) all four call sites still raise and no tag is pushed (regression guard, parametrized over every call site); `dry_run` still raises; `enforce` with a fake verifier returning approved lets `_run_auto_publish` reach the claim call exactly once; claim failure aborts before `git push` of the tag; done ref created only after release creation.
- [ ] **Step 2-4:** run fail, implement, run `pytest tests -k "release" -q` plus the full suite `pytest -q` once.
- [ ] **Step 5: Commit** `feat: route release publication through approval gate (gh:#5895)`

---

### Task 8: CI `approval-check` and done marker

**Files:**
- Modify: `scripts/release_guard.py` (add `--require-approval`), `.github/workflows/release-pypi.yml`, `.github/workflows/release-vscode.yml`, `tests/test_release_pypi_workflow.py` and the vscode workflow test
- Test: `tests/test_release_guard_approval.py`

Replace the `publication-hold` job with `approval-check` (permissions `contents: read`, `issues: read`; runs `python3 scripts/release_guard.py --require-approval "${GITHUB_REF_NAME}"`); keep every other job `needs` it, with no `always()`/`failure()` bypass. The guard fetches live, requires mode `enforce`, tag commit equal to the approved SHA, claim ref present and done ref absent, and fails closed on any API error. Add a final `mark-complete` job (`needs` all publish jobs, `permissions: contents: write`) that creates the done ref. Policy file is read from the tagged commit's `.synlynk/policy.json`, so a tag cannot self-enable.

- [ ] **Step 1: Failing tests:** workflow test now asserts the new contract (every job still depends on `approval-check`, no bypass functions, `mark-complete` depends on every publish job); guard unit tests with a fake API for: mode off → exit 1, dry_run → exit 1, enforce + valid → exit 0, done present → exit 1, SHA mismatch → exit 1, API error → exit 1, edited comment → exit 1.
- [ ] **Step 2-4:** run fail, implement, run the workflow tests and `pytest -q`.
- [ ] **Step 5: Commit** `ci: replace publication-hold with approval-check (gh:#5895)`

Note: this task edits `.github/workflows/**`, a policy security-sensitive path; it requires the human approval rule for the PR merge.

---

### Task 9: Rehearsal runbook and doctor check

**Files:**
- Create: `docs/runbooks/release-approval-gate.md`
- Modify: `synlynk/doctor.py` (near line 2167, where `validate_release_authority` is checked) to report gate mode, approver count and ticket state
- Test: `tests/test_doctor_release_gate.py`

Runbook steps (human): add approvers to `.synlynk/policy.json` via a human-authored PR; set `approval_gate_mode: "dry_run"`; run `synlynk release request-approval --version 0.41.0`; post `approve v0.41.0 <digest>` from the approver account; confirm `synlynk release --auto-publish --dry-run` reports approved-but-blocked; record the clean dry-run in the parent issue.

- [ ] **Step 1-4:** failing doctor test (reports `mode=off` as closed, `enforce` with no approvers as error), implement, pass.
- [ ] **Step 5: Commit** `docs: release approval gate runbook + doctor check (gh:#5895)`

---

### Task 10: Human step, enforce and publish v0.41.0 (not dispatchable)

Owner-only actions, no agent edits `approval_gate_mode`:

- [ ] Owner merges the dry-run rehearsal evidence (Task 9 runbook).
- [ ] Owner opens and merges a human-authored PR setting `approval_gate_mode: "enforce"` and `approvers`.
- [ ] PM runs `synlynk release request-approval --version 0.41.0`; owner posts the approval comment.
- [ ] PM tags and publishes through the gate (`synlynk release --auto-publish`), CI `approval-check` passes, `mark-complete` writes the done ref.
- [ ] Close out: roadmap row Shipped, arc-22 and arc-24 re-slotted, cost log, worktree cleanup, rollup comment on #5895.

---

## Self-review

- **Spec coverage:** digest/manifest (T1), verifier rules 1-6 and TTL cap/edit/requester (T1, T3), config + modes + enforce prerequisites (T2), request-approval (T6), claim/done refs and resume (T4, T7), audit events (T5), Python wiring (T7), CI check and completion marker (T8), rehearsal and enforce rollout (T9, T10). Gap noted: the "clean `dry_run` streak" before `enforce` is a human checklist item in T9/T10, not enforced in code.
- **Placeholders:** Tasks 3-8 describe interfaces and exact test cases but leave implementation bodies to the dispatched implementer; each lists concrete failing tests first. `m00NN` is resolved at branch time against `origin/main`.
- **Type consistency:** `Candidate`, `ApprovalResult(approved, reason, comment_id, state)`, `GateConfig(mode, approvers, ttl_hours)`, `evaluate_approval(...)` and `verify_release_approval(candidate, *, repo, config, now, runner)` are used identically across tasks.
- **Order:** T1 and T2 are independent and can run in parallel; T3 needs T1+T2; T4 needs T3; T5 independent; T6 needs T1; T7 needs T3+T4; T8 needs T3+T4; T9 needs T7+T8.
