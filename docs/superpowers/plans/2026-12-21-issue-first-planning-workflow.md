---
status: implemented
---

# Issue-First Planning Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plans are drafted and approved on the tracker issue, then sealed into a content-addressed, versioned record with a hashed append-only ledger, linked to related plans, and publishable by any role holding the `plan:publish` capability.

**Architecture:** A new `synlynk/planning/` package holds the stage contract, ledger, sealing, plan registry (versions and links), and a `PlanningTransport` protocol with a GitHub implementation. `@role` comment ingest is added to the existing comment-verb parser in observe mode. No new role; `plan:publish` is a capability grant.

**Tech Stack:** Python 3 stdlib, SQLite (`state.db`; migration `m0054` because Goals v2 reserves `m0053`), pytest. Spec: issue #6078. Decisions: #6069 (5A, 6A, 3A). Owner follow-up 2026-12-21 on #6078: versioning, reconciliation and consolidation of past plans, and cross-links between overlapping or dependent plans, are part of this design (Tasks 5-6).

**Sequencing:** Held until the owner schedules it after Goals v2 stories 1-2 (m0053 lands first). Tasks 1-4 do not depend on Goals v2 and may start earlier if the owner says so. Implement on non-Claude harnesses; cross-harness review.

---

## File structure

New files:
- `synlynk/planning/__init__.py` (Task 1): exports `seal_plan`, `PlanningTransport`, `STAGES`.
- `synlynk/planning/stages.py` (Task 2): the six-stage evidence contract.
- `synlynk/planning/ledger.py` (Task 1): hashed append-only ledger.
- `synlynk/planning/seal.py` (Task 3): approval-bound sealing.
- `synlynk/planning/transport.py` (Task 4): protocol, `Revision`, `Approval`, `GitHubTransport`.
- `synlynk/planning/registry.py` (Task 5): versions, links, reconcile, consolidate.
- `synlynk/planning/ingest.py` (Task 7): `@role` parsing.
- `synlynk/planning/publish.py` (Task 8): capability check and the three publish writers.
- `synlynk/planning/cli.py` (Task 9): `synlynk plan` subcommands.
- `synlynk/migrations/m0054_planning.py` (Task 1): tables `plan_ledger`, `plan_seals`, `plan_stage_evidence`, `plan_links`.
- `tests/planning_helpers.py` (Task 1): shared `make_db()` helper; each test module otherwise defines its own fixtures.
- New file `.github/ISSUE_TEMPLATE/plan.md` (Task 11); `.github/pull_request_template.md` already exists and is edited.

Modified files:
- `synlynk/migrations/runner.py`: import `m0054_planning.MIGRATION as M0054` after line 46 and append to `MIGRATIONS` (Task 1).
- `synlynk/_constants.py`: add `"plan:publish"` to the permission vocabulary beside `"run:shell"` (line ~57), and the `capability_grants` default (Task 8).
- `.synlynk/policy.json`: new block `capability_grants` and `planning` (Tasks 8, 10).
- `synlynk/tpm_sweep.py` near line 2126 (the `/approve` parser): observe-mode hook (Task 7).
- `synlynk/pr_check.py` (beside `check_pr_roadmap_gate`, line 206): `check_pr_plan_link` (Task 10).
- `bin/synlynk.py` and `synlynk/_constants.py` `COMMAND_TAXONOMY`: register `plan` (Task 9).

Shared test helper `tests/planning_helpers.py`:

```python
import sqlite3
from synlynk.migrations.m0054_planning import MIGRATION

def make_db():
    c = sqlite3.connect(":memory:")
    MIGRATION.apply(c)   # same entry point the runner uses
    return c
```

Every test below imports `from tests.planning_helpers import make_db`.

---

### Task 1: Package, migration m0054, hashed ledger

**Files:** create `synlynk/planning/__init__.py`, `synlynk/planning/ledger.py`, `synlynk/migrations/m0054_planning.py`, `tests/planning_helpers.py`; modify `synlynk/migrations/runner.py`; test `tests/test_planning_ledger.py`.

Schema (all in `m0054_planning.py`):
- `plan_ledger(seq INTEGER PRIMARY KEY AUTOINCREMENT, plan_id TEXT NOT NULL, event TEXT NOT NULL, payload_json TEXT NOT NULL, actor TEXT NOT NULL, prev_hash TEXT NOT NULL, entry_hash TEXT NOT NULL, at TEXT NOT NULL)` with `BEFORE UPDATE` and `BEFORE DELETE` triggers `RAISE(ABORT, 'plan_ledger is append-only')`.
- `plan_seals(plan_id TEXT, revision INTEGER, digest TEXT, source_ref TEXT, approved_by TEXT, approval_digest TEXT, sealed_at TEXT, supersedes_plan_id TEXT, PRIMARY KEY(plan_id, revision))`.
- `plan_stage_evidence(plan_id TEXT, stage TEXT, evidence_json TEXT, recorded_by TEXT, at TEXT, PRIMARY KEY(plan_id, stage))`.
- `plan_links(plan_id TEXT, other_plan_id TEXT, kind TEXT CHECK(kind IN ('depends_on','overlaps','supersedes','consolidates')), note TEXT, at TEXT, PRIMARY KEY(plan_id, other_plan_id, kind))`.

- [ ] **Step 1: Failing test**

```python
import sqlite3, pytest
from synlynk.planning.ledger import append_entry, verify_chain
from tests.planning_helpers import make_db

def test_chain_links_each_entry_to_previous_hash():
    c = make_db()
    a = append_entry(c, plan_id="p1", event="sealed", payload={"rev": 1}, actor="pm")
    b = append_entry(c, plan_id="p1", event="approved", payload={"by": "o"}, actor="pm")
    assert b["prev_hash"] == a["entry_hash"] and verify_chain(c, "p1") is True

def test_update_and_delete_are_rejected_by_trigger():
    c = make_db()
    append_entry(c, plan_id="p1", event="sealed", payload={}, actor="pm")
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("UPDATE plan_ledger SET actor='x'")
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("DELETE FROM plan_ledger")

def test_tampering_by_a_writer_who_drops_the_trigger_is_detected():
    c = make_db()
    append_entry(c, plan_id="p1", event="sealed", payload={"rev": 1}, actor="pm")
    for t in ("plan_ledger_no_update", "plan_ledger_no_delete"):
        c.execute(f"DROP TRIGGER {t}")
    c.execute("UPDATE plan_ledger SET payload_json='{\"rev\": 2}'")
    assert verify_chain(c, "p1") is False

def test_migration_is_idempotent_and_registered():
    from synlynk.migrations.runner import MIGRATIONS
    assert any(m.version == 54 for m in MIGRATIONS)
    from synlynk.migrations.m0054_planning import MIGRATION
    c = make_db()
    MIGRATION.apply(c)  # applying a second time must not raise
```

- [ ] **Step 2: Run, expect FAIL.** `pytest -q tests/test_planning_ledger.py` (ImportError).
- [ ] **Step 3: Implement.** Triggers are named `plan_ledger_no_update` and `plan_ledger_no_delete`. `append_entry` reads the last `entry_hash` for the plan (empty string for the first), computes `sha256(prev_hash + event + canonical_json(payload) + actor + at)` and returns the row as a dict. `verify_chain` recomputes every hash in `seq` order and returns False on the first mismatch. Register the migration in `runner.py` (import after line 46, append to `MIGRATIONS` after `M0052`; if Goals v2's `m0053` has not landed, keep the version number 54 and rebase when it does).
- [ ] **Step 4: Run tests, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): m0054 schema and hashed append-only ledger"`

### Task 2: Six-stage evidence contract

**Files:** create `synlynk/planning/stages.py`; test `tests/test_planning_stages.py`.

Stages and the evidence each requires (a stage cannot be completed without every key present and non-empty):

| Stage | Required evidence keys |
| --- | --- |
| `frame` | `intent`, `goal_id` (GOVERNS goal), `success_metric` |
| `ground` | `docs_graph_refs` (list), `prior_plans` (list, may be empty only with `none_found_reason`) |
| `options` | `options` (at least 2), `recommendation`, `rejected_reasons` |
| `sequence` | `ordered_steps`, `dependencies`, `cost_estimate_usd` |
| `challenge` | `decision_record` (path or id of a `synlynk decide --record` falsification panel), `falsifiers` (list) |
| `approve_seal` | `revision_digest` (digest of the exact revision approved), `approver` |

- [ ] **Step 1: Failing test**

```python
import pytest
from synlynk.planning.stages import STAGES, record_stage, completed_stages, StageError
from tests.planning_helpers import make_db

def test_stage_order_is_fixed():
    assert STAGES == ("frame", "ground", "options", "sequence", "challenge", "approve_seal")

def test_stage_requires_all_evidence_keys():
    c = make_db()
    with pytest.raises(StageError, match="success_metric"):
        record_stage(c, "p1", "frame", {"intent": "x", "goal_id": "goal-1"}, by="pm")

def test_stage_cannot_be_recorded_out_of_order():
    c = make_db()
    with pytest.raises(StageError, match="frame"):
        record_stage(c, "p1", "ground", {"docs_graph_refs": ["a"], "prior_plans": []}, by="pm")

def test_challenge_requires_a_decision_record():
    c = make_db()
    _walk_to(c, "p1", "sequence")
    with pytest.raises(StageError, match="decision_record"):
        record_stage(c, "p1", "challenge", {"falsifiers": ["f"]}, by="pm")
```

`_walk_to(c, plan_id, stage)` is a helper in the same test module that records each earlier stage with valid evidence.

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `STAGES`, `REQUIRED_EVIDENCE` (the table above), `StageError`, `record_stage(conn, plan_id, stage, evidence, by)` (checks order against `completed_stages`, checks keys, writes `plan_stage_evidence`, appends ledger event `stage_completed`) and `completed_stages(conn, plan_id)`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): six-stage evidence contract"`

### Task 3: Approval-bound sealing

**Files:** create `synlynk/planning/seal.py`; test `tests/test_planning_seal.py`.

- [ ] **Step 1: Failing test**

```python
import pytest
from synlynk.planning.seal import seal_plan, plan_digest, SealError
from synlynk.planning.stages import record_stage
from tests.planning_helpers import make_db
from tests.test_planning_stages import _walk_to

def test_digest_ignores_trailing_whitespace_and_line_endings():
    assert plan_digest("# Plan\r\nstep 1  \r\n") == plan_digest("# Plan\nstep 1\n")

def test_seal_requires_every_stage_before_approve_seal():
    c = make_db()
    _walk_to(c, "p1", "options")
    with pytest.raises(SealError, match="sequence"):
        seal_plan(c, "p1", body="x", source_ref="gh:#1@abc", approval=_approval("x"), actor="pm")

def test_edited_revision_cannot_be_sealed():
    c = make_db(); _walk_to(c, "p1", "challenge")
    approval = _approval("# Plan\nstep 1\n")
    with pytest.raises(SealError, match="changed after approval"):
        seal_plan(c, "p1", body="# Plan\nstep 1 EDITED\n", source_ref="gh:#1@abc", approval=approval, actor="pm")

def test_seal_binds_approval_digest_and_versions_revisions():
    c = make_db(); _walk_to(c, "p1", "challenge")
    r1 = seal_plan(c, "p1", body="# Plan\nstep 1\n", source_ref="gh:#1@abc", approval=_approval("# Plan\nstep 1\n"), actor="pm")
    assert r1["revision"] == 1 and r1["approval_digest"] == r1["digest"]

def test_resealing_identical_content_is_a_no_op():
    ...  # second call returns the same record and appends no ledger entry

def _approval(body):
    from synlynk.planning.transport import Approval
    return Approval(approved=True, approver="nikhilsoman", revision_ref="gh:#1@abc",
                    digest=plan_digest(body), provenance="issue-body-checkbox")
```

(The `...` test is written out in full by the implementer: seal twice, assert one `sealed` ledger row.)

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `seal_plan` raises `SealError` when: any stage before `approve_seal` is incomplete (message names the first missing stage); `approval.approved` is false or `approver` is empty; `approval.digest != plan_digest(body)` ("revision changed after approval"). On success it records the `approve_seal` stage with `revision_digest` and `approver`, inserts `plan_seals` with `revision` = prior max + 1, and appends a `sealed` ledger event.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): approval-bound content-addressed sealing"`

### Task 4: PlanningTransport and GitHub transport

**Files:** create `synlynk/planning/transport.py`; test `tests/test_planning_transport.py`.

Types (all frozen dataclasses):

```python
@dataclass(frozen=True)
class Revision:   ref: str; body: str; digest: str; edit_count: int; fetched_at: str
@dataclass(frozen=True)
class Approval:   approved: bool; approver: str; revision_ref: str; digest: str; provenance: str
@dataclass(frozen=True)
class PostResult: url: str; comment_id: str

class PlanningTransport(Protocol):
    def fetch_revision(self, ticket: str) -> Revision: ...
    def post_comment(self, ticket: str, body: str) -> PostResult: ...
    def record_approval(self, ticket: str, approver: str) -> Approval: ...
    def write_back_ref(self, ticket: str, plan_id: str, digest: str, revision: int) -> PostResult: ...
```

- [ ] **Step 1: Failing test** using a fake runner `fake(args) -> str` injected as `GitHubTransport(repo="o/r", run=fake)`:
  - `fetch_revision("6078")` returns `Revision` with `ref == f"gh:#6078@{digest[:12]}"`, `digest == plan_digest(body)`, and `edit_count` equal to the length of the issue's `userContentEdits` list in the fake JSON.
  - `record_approval` returns `Approval(approved=True, digest=<digest of the body fetched in the same call>, provenance="issue-body-checkbox")` only when the Option-A box is ticked and the box was ticked by `approver` per the fake edit history; otherwise `approved=False`.
  - `post_comment` posts through `run(["gh", "--role", "pm", "--", "issue", "comment", ...])` and returns the parsed URL.
  - Every call goes through `synlynk gh --role`, never raw `gh` (assert on `args[0:3]`).
  - `isinstance`-style check: `GitHubTransport` satisfies `PlanningTransport` (`typing.runtime_checkable`).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** as above. Approval digest is computed from the same fetch that observed the tick, so Task 3's binding is meaningful.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): PlanningTransport protocol and GitHub transport"`

### Task 5: Plan registry: versions, links, reconciliation

**Files:** create `synlynk/planning/registry.py`; test `tests/test_planning_registry.py`.

Requirement (owner, #6078): versioning, reconciliation and cross-links between overlapping or dependent plans.

- [ ] **Step 1: Failing test**
  - `link(conn, "p2", "p1", "depends_on")` is stored; `links_for(conn, "p2")` returns it; linking a plan to itself raises `ValueError`; a `depends_on` cycle (p1 on p2 after p2 on p1) raises `ValueError`.
  - `versions(conn, "p1")` returns revisions in order with digests.
  - `reconcile(conn, plans_dir)` reads every `docs/superpowers/plans/*.md`, extracts the paths listed under `**Files:**` and the File structure section, and returns pairs of plans sharing at least one file path as `Overlap(plan_a, plan_b, shared_paths)`. Test with two tmp plan files sharing `synlynk/db.py` and one that does not.
  - `reconcile` also flags a plan whose `**Goal:**` line matches another plan's goal text exactly as a probable duplicate.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** `reconcile` is read-only and never edits plans; it returns findings for a human or the PM to turn into `link(..., "overlaps")` calls. Wire `reconcile` into the `ground` stage: `record_stage("ground")` accepts `prior_plans` only if every listed id exists in `plan_seals`, and the CLI prints the overlap report so the author sees it.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): plan versions, cross-links and overlap reconciliation"`

### Task 6: Consolidation of past plans

**Files:** extend `synlynk/planning/registry.py`; test `tests/test_planning_consolidate.py`.

- [ ] **Step 1: Failing test:** `consolidate(conn, into="p9", sources=["p1", "p2"], body=..., approval=..., actor="pm")` seals a new plan `p9` through Task 3's `seal_plan`, writes `consolidates` links from `p9` to each source and `supersedes` links, and sets `supersedes_plan_id` on `p9`; sources remain readable and their ledgers unchanged. Consolidating a source that is already superseded raises `ValueError`. `versions` of a source shows it as superseded by `p9`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Consolidation is never automatic: the CLI requires an explicit approved body, because merging plans is a content decision.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): consolidate past plans with supersession links"`

### Task 7: `@role` comment ingest (observe mode)

**Files:** create `synlynk/planning/ingest.py`; modify `synlynk/tpm_sweep.py` beside the `/approve` branch (line ~2126); test `tests/test_planning_ingest.py`.

- [ ] **Step 1: Failing test**

```python
from synlynk.planning.ingest import parse_role_directive

def test_parses_role_and_instruction():
    d = parse_role_directive("@qa please review the migration", author="nikhilsoman", owner="nikhilsoman")
    assert (d.role, d.instruction, d.authorized) == ("qa", "please review the migration", True)

def test_non_owner_is_recorded_but_not_authorized():
    d = parse_role_directive("@dev do it", author="someone", owner="nikhilsoman")
    assert d.role == "dev" and d.authorized is False

def test_unknown_role_and_code_fences_are_ignored():
    assert parse_role_directive("@nobody hi", author="a", owner="a") is None
    assert parse_role_directive("```\n@qa x\n```", author="a", owner="a") is None

def test_long_form_app_handle():
    assert parse_role_directive("@synlynk-synlynk-qa go", author="o", owner="o").role == "qa"
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** with the role list `tpm architect dev qa pm designer marketing` (the set `backlog._classify_role_and_stage` at `synlynk/backlog.py:281` accepts); strip fenced code before matching. In `tpm_sweep.py`, add `_observe_role_directives(comment)` beside the `/approve` handling that only appends a `role_directive_observed` event (reuse the sweep's existing event writer) and never acts. Test: a comment with `@qa` produces one observed event and no job.
- [ ] **Step 4: Run, expect PASS,** then `pytest -q tests/test_tpm_sweep*.py`.
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): observe-mode @role comment directives"`

### Task 7b: Act on owner-authored `@role` directives (owner decision 5B, #6078)

**Files:** modify `synlynk/planning/ingest.py`, `synlynk/tpm_sweep.py` (`_observe_role_directives`), `.synlynk/policy.json` (this task owns the `planning.act_on_role_directives_mode` key; Task 10 adds only `planning.require_plan_link_mode`; Task 8 owns `capability_grants`); extend `tests/planning_helpers.py`; test `tests/test_planning_ingest_act.py`. Depends on Task 7 and on the goal-link prerequisite (stories can only be linked to a goal at creation).

Rule (owner-ticked B): act only when `authorized` is true (author equals owner, the same check `/approve` uses). Acting means creating one **proposed** story that keeps the ticket's goal link and the directive's role and instruction. It never dispatches, merges, approves or deploys; the normal dispatch gate and cost caps still apply.

Modes of `planning.act_on_role_directives_mode` (default `observe`):
- `off`: the comment is ignored entirely (no event, no story).
- `observe`: Task 7 behaviour, appends `role_directive_observed`, creates no story.
- `enforce`: authorized directive on a goal-linked ticket creates one proposed story; unauthorized is recorded only; no goal link appends `role_directive_unlinked` and creates no story.

- [ ] **Step 1: Add the fixture** to `tests/planning_helpers.py`. It builds a temp `state.db` (via `make_db()`), a goal `goal-test` with a story linked to issue 6078, issue 9999 with no goal, owner `nikhilsoman`, and exposes `comment(body, author, issue, comment_id)`, `run(mode)` (calls the sweep's comment pass with the mode written to a temp policy file), `stories(issue)`, `jobs()` and `events(kind)`:

```python
class SweepEnv:
    OWNER = "nikhilsoman"
    def __init__(self, tmp_path):
        self.db = make_db(tmp_path)
        seed_goal_with_story(self.db, goal="goal-test", issue=6078)   # issue 9999 intentionally unlinked
        self._comments, self._n = [], 0
    def comment(self, body, author, issue, comment_id=None):
        self._n += 1
        self._comments.append(dict(body=body, author=author, issue=issue, id=comment_id or self._n))
    def run(self, mode):
        from synlynk import tpm_sweep
        tpm_sweep.process_comments(self.db, self._comments, owner=self.OWNER, role_directive_mode=mode)
    def stories(self, issue): return query_proposed_stories(self.db, issue)
    def jobs(self): return query_jobs(self.db)
    def events(self, kind): return query_events(self.db, kind)

@pytest.fixture
def sweep_env(tmp_path): return SweepEnv(tmp_path)
```

- [ ] **Step 2: Failing tests** in `tests/test_planning_ingest_act.py`

```python
def test_owner_directive_creates_one_proposed_story_with_goal_and_instruction(sweep_env):
    sweep_env.comment("@qa review the migration", author="nikhilsoman", issue=6078)
    sweep_env.run(mode="enforce")
    (story,) = sweep_env.stories(issue=6078)
    assert (story.status, story.role, story.goal_id) == ("proposed", "qa", "goal-test")
    assert "review the migration" in story.title
    assert sweep_env.jobs() == []            # never dispatches

def test_non_owner_directive_is_recorded_without_story(sweep_env):
    sweep_env.comment("@dev do it", author="someone", issue=6078)
    sweep_env.run(mode="enforce")
    assert sweep_env.stories(issue=6078) == []
    assert sweep_env.events("role_directive_observed")

def test_replayed_comment_is_idempotent(sweep_env):
    sweep_env.comment("@qa x", author="nikhilsoman", issue=6078, comment_id=7)
    sweep_env.run(mode="enforce"); sweep_env.run(mode="enforce")
    assert len(sweep_env.stories(issue=6078)) == 1

def test_unlinked_ticket_creates_zero_stories(sweep_env):
    sweep_env.comment("@qa x", author="nikhilsoman", issue=9999)
    sweep_env.run(mode="enforce")
    assert sweep_env.stories(issue=9999) == []
    assert sweep_env.events("role_directive_unlinked")

def test_observe_is_default_and_creates_no_story(sweep_env):
    sweep_env.comment("@qa x", author="nikhilsoman", issue=6078)
    sweep_env.run(mode="observe")
    assert sweep_env.events("role_directive_observed") and sweep_env.stories(issue=6078) == []

def test_off_ignores_comment(sweep_env):
    sweep_env.comment("@qa x", author="nikhilsoman", issue=6078)
    sweep_env.run(mode="off")
    assert not sweep_env.events("role_directive_observed") and sweep_env.stories(issue=6078) == []
```

- [ ] **Step 3: Run, expect FAIL:** `pytest -q tests/test_planning_ingest_act.py` (red: `process_comments` has no `role_directive_mode` parameter).
- [ ] **Step 4: Implement.** Key the story on `sha256(repo, issue, comment_id)` for idempotency; resolve the goal from the ticket's existing story link; read the mode from `policy.json` `planning.act_on_role_directives_mode` (default `observe`) and thread it into `process_comments`.
- [ ] **Step 5: Run, expect PASS:** `pytest -q tests/test_planning_ingest_act.py tests/test_tpm_sweep*.py tests/test_planning_ingest.py`.
- [ ] **Step 6: Commit.** `git commit -m "feat(planning): act on owner-authored @role directives (proposed story only)"`

---

### Task 8: `plan:publish` capability and publish writers

**Files:** create `synlynk/planning/publish.py`; modify `synlynk/_constants.py` (permission vocabulary next to `"run:shell": ["Bash"]`, line ~57) and `.synlynk/policy.json` (new `capability_grants` and `planning` blocks); test `tests/test_planning_publish.py`.

`.synlynk/policy.json` additions:

```json
"capability_grants": {"plan:publish": ["pm", "architect", "tpm", "wingman"]},
"planning": {"publish_path": "docs_pr", "publish_direct_mode": "off"}
```

- [ ] **Step 1: Failing test:** a role not in `capability_grants["plan:publish"]` raises `PermissionError`; each path (`docs_pr`, `ledger_branch`, `direct`) calls its writer exactly once with the sealed plan; `direct` with `publish_direct_mode == "off"` raises, with `"observe"` runs `docs_pr` and records `direct_would_have_run` in the ledger, with `"enforce"` runs `direct`; unknown path raises `ValueError`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Production writers: `docs_pr` writes the plan to `docs/superpowers/plans/<date>-<slug>.md` on a branch `docs/pm/plan-<slug>` and opens a PR through `synlynk gh --role <role> -- pr create`; `ledger_branch` commits to a dedicated `planning-ledger` branch; `direct` commits to `main` only under the policy gate. Writers are injected in tests and wired to these implementations in `cli.py`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): plan:publish capability and publish writers"`

### Task 9: `synlynk plan` CLI

**Files:** create `synlynk/planning/cli.py`; modify `bin/synlynk.py` and `COMMAND_TAXONOMY` in `synlynk/_constants.py`; test `tests/test_planning_cli.py`.

Subcommands: `plan stage <plan_id> <stage> --evidence file.json`, `plan seal <plan_id> --ticket N`, `plan verify <plan_id>`, `plan show <plan_id>`, `plan link <a> <b> --kind K`, `plan reconcile`, `plan consolidate --into ID --from ID ... --body FILE`, `plan publish <plan_id> --role R`.

- [ ] **Step 1: Failing test:** each subcommand with a fake transport (`--transport fake`, selectable by env `SYNLYNK_PLAN_TRANSPORT=fake` for tests); `verify` exits 0 on an intact chain and 1 after tampering; `seal` exits non-zero and prints the missing stage when evidence is incomplete.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** over Tasks 1-8; `--transport` defaults to `github`.
- [ ] **Step 4: Run, expect PASS,** then `python3 bin/synlynk.py release --check-docs` (README command block).
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): synlynk plan CLI"`

### Task 10: `synlynk pr check` plan-link warning (observe)

**Files:** modify `synlynk/pr_check.py` (add `check_pr_plan_link` beside `check_pr_roadmap_gate`, line 206) and `.synlynk/policy.json` (`planning.require_plan_link_mode`: `observe`); test `tests/test_pr_check_plan_link.py`.

- [ ] **Step 1: Failing test:** a PR whose body has no `Plan:` reference to a sealed plan or issue returns a warning finding in `observe` mode and a blocking finding in `enforce`; docs-only and `chore:` PRs are exempt; a PR body with `Plan: gh:#6078` passes.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** and call it from the main `pr check` path in the same place `check_pr_roadmap_gate` is called.
- [ ] **Step 4: Run, expect PASS,** then `pytest -q tests/test_pr_check*.py`.
- [ ] **Step 5: Commit.** `git commit -m "feat(planning): pr check plan-link warning in observe mode"`

### Task 11: Protocol docs and templates (separate docs-only PR)

Docs-only; no runtime code (the runtime warning is Task 10). Create `.github/ISSUE_TEMPLATE/plan.md` (new file: stages, evidence checklist, decision block) and edit existing `.github/pull_request_template.md` (add `Plan:` line). Update `AI_INSTRUCTIONS.md` (issue-first protocol, `@role` directives, `plan:publish`), the skills via the #5371 lane, and the #6034 requirement. Verify with `pytest -q tests/test_instructions*.py`.

---

## Owner decisions on deferrals (2026-12-21, #6078)

Deferred out of v1 by the owner: (1) `eval_stage_event` integration (depends on continuous-eval Phase 1, #5929); (2) domain-pack evidence slots (depends on Domain Pack v4 and #6077); (4) Linear, Jira and Google Workspace transports (depend on Task 4's protocol). Each becomes a follow-up story, not a v1 task.

Reopened and decided: (3) acting on `@role` directives, owner chose **B**: owner-authored comments only, creating a proposed story, never dispatching or approving. Implemented as Task 7b.

## Self-review against the spec

- Six evidence-gated stages and falsification panel: Task 2 (`challenge` requires a decision record). Approval bound to the exact revision: Tasks 3-4.
- Sealed, content-addressed, hashed ledger: Tasks 1, 3.
- Versioning, reconciliation, consolidation, cross-links (owner follow-up): Tasks 5-6.
- `plan:publish` capability and configurable publish path: Task 8.
- `PlanningTransport`: Task 4. `@role` ingest: Task 7. `pr check` warning: Task 10. Docs and templates: Task 11.
- Evals, domain-pack slots and other transports: deferred by the owner (above). Acting on directives: Task 7b.

## Stories (created when the plan merges and a goal link is available; each GOVERNS-linked)

One per task (12 stories, Tasks 1-11 plus 7b). Order: 1, 2 first; 3 and 4 in parallel on separate harnesses; 5-6 and 7 in parallel; 7b after 7 and after the goal-link prerequisite; 8, 9, 10 follow; 11 last in its own PR.
