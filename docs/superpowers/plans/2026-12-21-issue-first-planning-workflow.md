# Issue-First Planning Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plans are drafted and approved on the tracker issue, then sealed into a content-addressed record with a hashed append-only ledger, publishable by any role holding the `plan:publish` capability.

**Architecture:** A new `synlynk/planning/` package holds the ledger, the sealing logic, and a `PlanningTransport` interface with a GitHub implementation. `@role` comment ingest is added to the existing comment-verb parser in observe mode. No new role; `plan:publish` is a capability grant.

**Tech Stack:** Python 3 stdlib, SQLite (`state.db`, next migration m0053 is reserved by Goals v2, so this plan uses m0054), pytest. Spec: issue #6078. Decisions: #6069 (5A, 6A, 3A).

**Sequencing:** Held until the owner schedules it after Goals v2 stories 1-2 (m0053 lands first). Tasks 1-3 are independent of Goals v2 and may start earlier if the owner says so. Implement on non-Claude harnesses; cross-harness review.

---

## File structure

- Create `synlynk/planning/__init__.py`: package marker, exports `seal_plan`, `PlanningTransport`.
- Create `synlynk/planning/ledger.py`: append-only hashed ledger (`append_entry`, `verify_chain`).
- Create `synlynk/planning/seal.py`: render an approved revision into a content-addressed record.
- Create `synlynk/planning/transport.py`: `PlanningTransport` protocol and `GitHubTransport`.
- Create `synlynk/planning/ingest.py`: parse `@role <instruction>` in comments.
- Modify `synlynk/tpm_sweep.py` (near line 2126, where `/approve` is parsed) to call `ingest.parse_role_directive` in observe mode.
- Modify `synlynk/db_schema.py` and add `synlynk/migrations/m0054_planning_ledger.py`: tables `plan_ledger`, `plan_seals`.
- Create `synlynk/planning/cli.py` and register `synlynk plan seal|verify|show` in `bin/synlynk.py`.
- Modify `.synlynk/policy.json` schema docs: capability `plan:publish`.
- Tests: `tests/test_planning_ledger.py`, `tests/test_planning_seal.py`, `tests/test_planning_transport.py`, `tests/test_planning_ingest.py`, `tests/test_planning_cli.py`.

### Task 1: Hashed append-only ledger

**Files:** Create `synlynk/planning/ledger.py`; migration `m0054_planning_ledger.py`; test `tests/test_planning_ledger.py`.

- [ ] **Step 1: Write the failing test**

```python
import sqlite3
from synlynk.planning.ledger import append_entry, verify_chain, ensure_schema

def _db():
    c = sqlite3.connect(":memory:")
    ensure_schema(c)
    return c

def test_chain_links_each_entry_to_previous_hash():
    c = _db()
    a = append_entry(c, plan_id="p1", event="sealed", payload={"rev": 1}, actor="pm")
    b = append_entry(c, plan_id="p1", event="approved", payload={"by": "nikhilsoman"}, actor="pm")
    assert b["prev_hash"] == a["entry_hash"]
    assert verify_chain(c, "p1") is True

def test_tampering_breaks_verification():
    c = _db()
    append_entry(c, plan_id="p1", event="sealed", payload={"rev": 1}, actor="pm")
    c.execute("UPDATE plan_ledger SET payload_json='{\"rev\": 2}' WHERE plan_id='p1'")
    assert verify_chain(c, "p1") is False

def test_update_and_delete_are_rejected_by_trigger():
    c = _db()
    append_entry(c, plan_id="p1", event="sealed", payload={}, actor="pm")
    import pytest
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("DELETE FROM plan_ledger")
```

Note: the tamper test must disable the trigger first (`DROP TRIGGER`) to simulate a hostile writer; add that line before the `UPDATE`.

- [ ] **Step 2: Run to verify failure.** `pytest -q tests/test_planning_ledger.py` → ImportError.
- [ ] **Step 3: Implement.** `ensure_schema` creates `plan_ledger(seq INTEGER PRIMARY KEY AUTOINCREMENT, plan_id TEXT, event TEXT, payload_json TEXT, actor TEXT, prev_hash TEXT, entry_hash TEXT, at TEXT)` plus `BEFORE UPDATE` and `BEFORE DELETE` triggers that `RAISE(ABORT, 'plan_ledger is append-only')`. `append_entry` reads the last `entry_hash` for the plan (empty string for the first), computes `sha256(prev_hash + event + canonical_json(payload) + actor + at)`, inserts and returns the row as a dict. `verify_chain` recomputes every hash in `seq` order and returns False on the first mismatch.
- [ ] **Step 4: Run tests, expect PASS.** `pytest -q tests/test_planning_ledger.py`
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): hashed append-only plan ledger"`

### Task 2: Seal an approved revision

**Files:** Create `synlynk/planning/seal.py`; test `tests/test_planning_seal.py`.

- [ ] **Step 1: Failing test**

```python
from synlynk.planning.seal import seal_plan, plan_digest

def test_same_content_gives_same_digest_regardless_of_whitespace_at_line_ends():
    assert plan_digest("# Plan\nstep 1  \n") == plan_digest("# Plan\nstep 1\n")

def test_seal_records_digest_revision_and_approver(tmp_path):
    rec = seal_plan(conn=_db(), plan_id="p1", body="# Plan\nstep 1\n",
                    source_ref="gh:#6078@rev3", approved_by="nikhilsoman", actor="pm")
    assert rec["digest"] == plan_digest("# Plan\nstep 1\n")
    assert rec["approved_by"] == "nikhilsoman"

def test_seal_refuses_without_approver():
    import pytest
    with pytest.raises(ValueError):
        seal_plan(conn=_db(), plan_id="p1", body="x", source_ref="r", approved_by="", actor="pm")
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `plan_digest` strips trailing whitespace per line, normalises `\n`, returns `sha256` hex. `seal_plan` raises `ValueError` if `approved_by` is empty, inserts into `plan_seals(plan_id, revision, digest, source_ref, approved_by, sealed_at)` with `revision` = prior max + 1, and calls `append_entry(event="sealed", payload={digest, revision, source_ref})`. Sealing the same digest twice returns the existing record and appends no second entry.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): content-addressed plan sealing"`

### Task 3: PlanningTransport and GitHub implementation

**Files:** Create `synlynk/planning/transport.py`; test `tests/test_planning_transport.py`.

- [ ] **Step 1: Failing test** with a fake `gh` runner injected into `GitHubTransport(run=fake)`:

```python
from synlynk.planning.transport import GitHubTransport, PlanningTransport

def test_fetch_revision_returns_body_and_edit_count():
    calls = []
    def fake(args):
        calls.append(args)
        return '{"body": "plan text", "updatedAt": "2026-12-21T00:00:00Z"}'
    t = GitHubTransport(repo="o/r", run=fake)
    rev = t.fetch_revision("6078")
    assert rev.body == "plan text" and rev.ref.startswith("gh:#6078@")

def test_record_approval_requires_owner_tick():
    t = GitHubTransport(repo="o/r", run=lambda a: '{"body": "- [x] **A. Approve**"}')
    assert t.record_approval("6078", approver="nikhilsoman").approved is True

def test_protocol_has_four_methods():
    for m in ("fetch_revision", "post_comment", "record_approval", "write_back_ref"):
        assert hasattr(PlanningTransport, m)
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `PlanningTransport` is a `typing.Protocol` with the four methods. `GitHubTransport` shells out through the injected `run` (default: `synlynk gh --role <role> -- …`, never raw `gh`), parses JSON, and builds the revision ref from the issue number plus a hash of `body`. `record_approval` returns an approved result only when the Option-A box is ticked in the issue body and the approver login matches the configured owner. `write_back_ref` appends the sealed digest and revision as a comment.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): PlanningTransport protocol and GitHub transport"`

### Task 4: `@role` comment ingest (observe mode)

**Files:** Create `synlynk/planning/ingest.py`; modify `synlynk/tpm_sweep.py` near line 2126; test `tests/test_planning_ingest.py`.

- [ ] **Step 1: Failing test**

```python
from synlynk.planning.ingest import parse_role_directive

def test_parses_role_and_instruction():
    d = parse_role_directive("@qa please review the migration", author="nikhilsoman", owner="nikhilsoman")
    assert d.role == "qa" and d.instruction == "please review the migration" and d.authorized

def test_non_owner_is_recorded_but_not_authorized():
    d = parse_role_directive("@dev do it", author="someone", owner="nikhilsoman")
    assert d.role == "dev" and d.authorized is False

def test_unknown_role_and_code_fences_are_ignored():
    assert parse_role_directive("@nobody hi", author="a", owner="a") is None
    assert parse_role_directive("```\n@qa x\n```", author="a", owner="a") is None
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Reuse the role names accepted by `backlog._classify_role_and_stage` (`tpm architect dev qa pm designer marketing` and `@synlynk-synlynk-<role>`); strip fenced code blocks before matching; apply the same author check as `/approve`. In `tpm_sweep.py`, call it beside the existing `/approve` branch and, in observe mode, only log a `role_directive_observed` event; do not act.
- [ ] **Step 4: Run, expect PASS.** Also run `pytest -q tests/test_tpm_sweep*.py` to confirm no regression.
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): observe-mode @role comment directives"`

### Task 5: `plan:publish` capability and publish path

**Files:** Modify capability grant handling (find with `grep -rn "run:shell" synlynk | head`); create `synlynk/planning/publish.py`; test `tests/test_planning_publish.py`.

- [ ] **Step 1: Failing tests:** a role without `plan:publish` is refused with a clear error; a role with the grant publishes a sealed plan to the configured path (`direct`, `docs_pr`, `ledger_branch`) through an injected writer; an unknown path name is rejected.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Add `plan:publish` to the permission vocabulary next to `run:shell`; grant it by default to `pm`, `architect` and `tpm` in the charters (WINGMAN keeps all grants). `publish(plan_id, path, role)` checks the grant, then calls the writer. Default path is `docs_pr`. A main-branch exemption (`direct`) is accepted only when `policy.json` sets `planning.publish_direct_mode` to `observe` or `enforce`; in `observe` it publishes through `docs_pr` and logs what `direct` would have done.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): plan:publish capability and configurable publish path"`

### Task 6: `synlynk plan` CLI

**Files:** Create `synlynk/planning/cli.py`; modify `bin/synlynk.py` and `synlynk/_constants.py` (`COMMAND_TAXONOMY`); test `tests/test_planning_cli.py`.

- [ ] **Step 1: Failing test:** `synlynk plan seal --issue 6078 --transport fake` seals and prints the digest; `synlynk plan verify <plan_id>` exits 0 on an intact chain and 1 after tampering; `synlynk plan show <plan_id>` prints revisions and ledger entries.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** the three subcommands over Tasks 1-3 and 5; `--transport` defaults to `github`. Add `plan` to `COMMAND_TAXONOMY` so `synlynk release --check-docs` passes.
- [ ] **Step 4: Run, expect PASS,** then the README command-block check: `python3 bin/synlynk.py release --check-docs`.
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): synlynk plan seal/verify/show"`

### Task 7: Consolidation PR (docs and templates, separate PR)

This is a docs-only PR and must not be bundled with code. Update `AI_INSTRUCTIONS.md` (issue-first protocol and `@role` directives), the issue and PR templates, the skills via the #5371 lane, a #6034 requirement, and add the `synlynk pr check` observe-mode warning for PRs with no linked plan issue. Verify with `synlynk instructions` render and `pytest -q tests/test_instructions*.py`.

## Self-review against the spec

- Six stages and falsification panel: covered by the protocol text in Task 7 plus evidence-gated seal (Task 2 refuses without an approver). Stage events into `eval_stage_event` are a follow-up once continuous-eval Phase 1 lands; the ledger carries the same facts meanwhile.
- Sealed content-addressed plan, hashed ledger: Tasks 1-2.
- `plan:publish` capability, no new role: Task 5.
- `PlanningTransport` with four methods: Task 3. Linear, Jira and Google Workspace transports are out of scope here; the protocol is what lets them be added later.
- `@role` ingest, observe first: Task 4.
- Configurable publish path with structural, observe-first main exemption: Task 5.
- Consolidation PR: Task 7.

## Stories (to create when scheduled; each GOVERNS-linked)

One per task above (7 stories). Tasks 1-2 first; 3 and 4 in parallel on separate harnesses; 5-6 follow; 7 last.
