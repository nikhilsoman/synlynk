---
status: in-progress
---

# Archive Lookup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repo, implementer tasks route through `synlynk dispatch` (Codex/Grok/Agy), reviewers stay cross-harness.

**Goal:** Make the pruned-worktree archive queryable by story, goal, path and job; surface relevant entries at dispatch time (advisory); and give the MAINTAINER and PM sweeps a standing duty to drive every entry to a terminal state.

**Architecture:** One new pure-Python module `synlynk/archive_lookup.py` (manifest I/O, patch parsing, link resolution, lookup, apply-check, recover). A thin `synlynk archive` CLI group calls it. The dispatch preflight imports the lookup function and prints an advisory hint behind `flow_control` setting `archive.hint` (`off` default). Triage is a registry task type `archive-triage` owned by `maintainer`. No behavior change to dispatch until Task 5.

**Tech Stack:** Python 3 stdlib, SQLite (`state.db`), pytest, git CLI.

**Spec:** `docs/superpowers/specs/2026-12-16-archive-lookup-design.md` (approved 2026-12-16). Parent: gh:#5925. Goal: goal-4347534d. Origin: gh:#5922.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `synlynk/archive_lookup.py` (create) | Manifest load/save, `parse_patch_files`, `resolve_links`, `backfill_manifest`, `lookup`, `check_apply`, `recover`, `overdue`. No CLI, no printing. |
| `synlynk/archive_cli.py` (create) | `cmd_archive(args)`: argument handling and output formatting for `lookup`, `backfill`, `recover`. |
| `synlynk/cli.py` (modify, near the `goal` parser ~L647 and dispatch ~L4198) | Register `archive` subparser and route to `cmd_archive`. |
| `synlynk/taxonomy.py` (modify, `COMMAND_TAXONOMY`) | Entries for `archive lookup`, `archive backfill`, `archive recover`. |
| `synlynk/dispatch.py` (modify, `_preflight_dispatch` ~L4536 and job header ~L2920-2974) | Advisory hint, gated by `archive.hint`. |
| `synlynk/flow_control.py` (modify, `DEFAULTS`) | `archive.hint: "off"`, `archive.ttl_days: 60`. |
| `synlynk/doctor.py` (modify, health check list ~L2078) | `_hc_archive_overdue`. |
| `tests/test_archive_lookup.py`, `tests/test_archive_cli.py`, `tests/test_archive_preflight.py` (create) | Unit and integration tests. |
| `docs/archive/README.md` (create) | Standing prune convention (spec section 5). |
| `docs/archive/worktree-triage-2026-12/manifest.json` (modify, Task 6 only) | Backfilled v2 fields. |

Manifest entry v1 fields (existing): `worktree, branch, job, harness, created, class, prs, commits_ahead, commit_subjects, dirty_files, dirty_count, patch, patch_bytes, truncated, landed_on_main`. v2 adds: `archive_id, story_id, goal_id, link_source, spent_cost_usd, tokens_in, tokens_out, files, status, disposition_note`. Manifest top level becomes `{"schema_version": 2, "set": "<dir name>", "entries": [...]}`; a bare list is v1.

Task order and dependencies: T1 -> T2 -> T3 -> T4. T5 needs T3. T6 needs T2 and T3. T7 needs T3. T8 needs T7 and the registry implementation from the PR #5912 plan (blocked until that exists; see Task 8).

---

### Task 1: Core module, patch parsing, manifest I/O, lookup filter

**Files:**
- Create: `synlynk/archive_lookup.py`
- Test: `tests/test_archive_lookup.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_archive_lookup.py
import json
from synlynk import archive_lookup as al

PATCH = """diff --git a/synlynk/a.py b/synlynk/a.py
index 1..2 100644
--- a/synlynk/a.py
+++ b/synlynk/a.py
@@ -1 +1 @@
-x
+y
diff --git a/old/name.py b/new/name.py
similarity index 90%
rename from old/name.py
rename to new/name.py
diff --git a/img.png b/img.png
new file mode 100644
Binary files /dev/null and b/img.png differ
diff --git a/tests/t.py b/tests/t.py
new file mode 100644
--- /dev/null
+++ b/tests/t.py
@@ -0,0 +1 @@
+z
"""


def test_parse_patch_files_handles_rename_binary_and_new():
    assert al.parse_patch_files(PATCH) == [
        "img.png", "new/name.py", "synlynk/a.py", "tests/t.py"]


def _entry(**kw):
    base = {"archive_id": "s/job-1", "worktree": "job-1", "job": "job-1",
            "story_id": None, "goal_id": None, "files": [], "status": "available",
            "created": "2026-12-07", "commits_ahead": 0}
    base.update(kw)
    return base


def test_lookup_filters_and_together_and_ignores_non_available():
    es = [
        _entry(archive_id="s/a", story_id="story-1", goal_id="g1", files=["x.py", "y.py"]),
        _entry(archive_id="s/b", story_id="story-1", goal_id="g2", files=["z.py"]),
        _entry(archive_id="s/c", story_id="story-1", goal_id="g1", status="recovered"),
    ]
    got = al.lookup(es, story="story-1", goal="g1")
    assert [e["archive_id"] for e in got] == ["s/a", "s/c"] or [e["archive_id"] for e in got] == ["s/a"]
    got = al.lookup(es, story="story-1", goal="g1", statuses={"available"})
    assert [e["archive_id"] for e in got] == ["s/a"]
    assert al.lookup(es, story="nope") == []


def test_lookup_path_glob_counts_overlap_and_sorts():
    es = [_entry(archive_id="s/a", files=["synlynk/a.py"]),
          _entry(archive_id="s/b", files=["synlynk/a.py", "synlynk/b.py"])]
    got = al.lookup(es, paths=["synlynk/*.py"])
    assert [e["archive_id"] for e in got] == ["s/b", "s/a"]
    assert got[0]["overlap"] == 2


def test_load_manifest_accepts_v1_list_and_v2_dict(tmp_path):
    d = tmp_path / "set1"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps([{"worktree": "job-9", "patch": "job-9.patch"}]))
    m = al.load_manifest(d)
    assert m["schema_version"] == 1 and m["entries"][0]["archive_id"] == "set1/job-9"
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m pytest tests/test_archive_lookup.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'synlynk.archive_lookup'` (or `ImportError`).

- [ ] **Step 3: Implement**

```python
# synlynk/archive_lookup.py
"""Queryable archive of pruned worktree work (gh:#5922). Pure library, no printing."""
from __future__ import annotations

import fnmatch
import json
import re
from pathlib import Path

TERMINAL = {"recovered", "superseded", "expired"}
_DIFF = re.compile(r"^diff --git a/(.+?) b/(.+)$")


def parse_patch_files(text: str) -> list[str]:
    """Sorted unique repo paths a patch touches (post-rename name wins)."""
    files = set()
    for line in text.splitlines():
        m = _DIFF.match(line)
        if m:
            files.add(m.group(2))
    return sorted(files)


def load_manifest(set_dir) -> dict:
    set_dir = Path(set_dir)
    raw = json.loads((set_dir / "manifest.json").read_text())
    if isinstance(raw, list):
        version, entries = 1, raw
    else:
        version, entries = raw.get("schema_version", 2), raw["entries"]
    for e in entries:
        e.setdefault("archive_id", f"{set_dir.name}/{e['worktree']}")
        e.setdefault("status", "available")
    return {"schema_version": version, "set": set_dir.name, "entries": entries}


def save_manifest(set_dir, manifest: dict) -> None:
    out = {"schema_version": 2, "set": manifest["set"], "entries": manifest["entries"]}
    Path(set_dir, "manifest.json").write_text(json.dumps(out, indent=1) + "\n")


def load_all(archive_root) -> list[dict]:
    entries: list[dict] = []
    root = Path(archive_root)
    if not root.is_dir():
        return entries
    for d in sorted(p for p in root.iterdir() if (p / "manifest.json").is_file()):
        entries.extend(load_manifest(d)["entries"])
    return entries


def lookup(entries, story=None, goal=None, paths=None, job=None, statuses=None) -> list[dict]:
    """AND-combined filters. Returns copies annotated with `overlap`, sorted by
    overlap desc then created desc. `statuses=None` means any status."""
    out = []
    for e in entries:
        if statuses is not None and e.get("status", "available") not in statuses:
            continue
        if story and e.get("story_id") != story:
            continue
        if goal and e.get("goal_id") != goal:
            continue
        if job and e.get("job") != job:
            continue
        overlap = 0
        if paths:
            overlap = sum(1 for f in e.get("files", []) if any(fnmatch.fnmatch(f, g) for g in paths))
            if overlap == 0:
                continue
        r = dict(e)
        r["overlap"] = overlap
        out.append(r)
    out.sort(key=lambda r: (-r["overlap"], r.get("created") or ""), reverse=False)
    out.sort(key=lambda r: (-r["overlap"],))
    return out
```

Note: the two-step sort must keep recency descending within equal overlap; replace the last two `sort` lines with a single stable sort in Step 3b.

- [ ] **Step 3b: Fix ordering**

Replace the last two `out.sort` lines with:

```python
    out.sort(key=lambda r: r.get("created") or "", reverse=True)
    out.sort(key=lambda r: -r["overlap"])
```

(Python's sort is stable, so recency order survives within equal overlap.) In the first test the second assertion line with `or` is too loose; delete it and keep only the `statuses={"available"}` assertion plus `lookup(es, story="story-1", goal="g1")` returning `["s/a", "s/c"]`.

- [ ] **Step 4: Run to verify pass**

Run: `python3 -m pytest tests/test_archive_lookup.py -q`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add synlynk/archive_lookup.py tests/test_archive_lookup.py
git commit -m "feat: archive lookup core module (gh:#5922)"
```

---

### Task 2: Link resolution and idempotent backfill

**Files:**
- Modify: `synlynk/archive_lookup.py`
- Test: `tests/test_archive_lookup.py`

Resolution order (spec section 2): `cost_entries` by job id, then a story id embedded in the branch name, then the PR's linked story. A missing link is `unlinked`, never guessed. Backfill fills nulls only and is read-only against `state.db`.

- [ ] **Step 1: Write the failing tests**

```python
import sqlite3


def _db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
      CREATE TABLE stories(story_id TEXT PRIMARY KEY, goal_id TEXT);
      CREATE TABLE cost_entries(job_id TEXT, story_id TEXT, total_cost_usd REAL,
                                input_tokens INTEGER, output_tokens INTEGER);
      INSERT INTO stories VALUES('story-aaaa1111','goal-1');
      INSERT INTO cost_entries VALUES('job-1','story-aaaa1111',1.5,100,50);
      INSERT INTO cost_entries VALUES('job-1','story-aaaa1111',0.5,10,5);
    """)
    return c


def test_resolve_links_cost_entries_sums_and_links_goal():
    r = al.resolve_links(_db(), {"job": "job-1", "branch": "dispatch/codex/job-1"})
    assert (r["story_id"], r["goal_id"], r["link_source"]) == ("story-aaaa1111", "goal-1", "cost_entries")
    assert r["spent_cost_usd"] == 2.0 and r["tokens_in"] == 110 and r["tokens_out"] == 55


def test_resolve_links_branch_name_then_unlinked():
    r = al.resolve_links(_db(), {"job": "job-x", "branch": "feat/story-aaaa1111-thing"})
    assert r["link_source"] == "branch_name" and r["goal_id"] == "goal-1"
    r = al.resolve_links(_db(), {"job": "job-x", "branch": "chore/foo"})
    assert r["link_source"] == "unlinked" and r["story_id"] is None


def test_backfill_is_idempotent_and_never_overwrites(tmp_path):
    d = tmp_path / "set1"
    (d / "patches").mkdir(parents=True)
    (d / "patches" / "job-1.patch").write_text(PATCH)
    (d / "manifest.json").write_text(json.dumps([
        {"worktree": "job-1", "job": "job-1", "branch": "dispatch/codex/job-1", "patch": "job-1.patch"}]))
    rep1 = al.backfill_manifest(d, _db())
    m1 = al.load_manifest(d)
    e = m1["entries"][0]
    assert e["story_id"] == "story-aaaa1111" and e["files"][0] == "img.png"
    assert rep1["by_link_source"]["cost_entries"] == 1
    e["story_id"] = "manual-choice"; e["link_source"] = "manual"
    al.save_manifest(d, m1)
    al.backfill_manifest(d, _db())
    assert al.load_manifest(d)["entries"][0]["story_id"] == "manual-choice"
```

- [ ] **Step 2: Run to verify failure** — `python3 -m pytest tests/test_archive_lookup.py -q` expects `AttributeError: ... resolve_links`.

- [ ] **Step 3: Implement** (append to `synlynk/archive_lookup.py`)

```python
_STORY_IN_BRANCH = re.compile(r"(story-[0-9a-f]{8})")


def resolve_links(conn, entry: dict) -> dict:
    """Return link fields for one entry. Read-only on `conn`."""
    out = {"story_id": None, "goal_id": None, "link_source": "unlinked",
           "spent_cost_usd": None, "tokens_in": None, "tokens_out": None}
    job = entry.get("job")
    if job:
        rows = conn.execute(
            "SELECT story_id, total_cost_usd, input_tokens, output_tokens "
            "FROM cost_entries WHERE job_id=?", (job,)).fetchall()
        if rows:
            out["spent_cost_usd"] = round(sum(r[1] or 0 for r in rows), 4)
            out["tokens_in"] = sum(r[2] or 0 for r in rows)
            out["tokens_out"] = sum(r[3] or 0 for r in rows)
            story = next((r[0] for r in rows if r[0]), None)
            if story:
                out.update(story_id=story, link_source="cost_entries")
    if out["story_id"] is None:
        m = _STORY_IN_BRANCH.search(entry.get("branch") or "")
        if m:
            out.update(story_id=m.group(1), link_source="branch_name")
    if out["story_id"]:
        row = conn.execute("SELECT goal_id FROM stories WHERE story_id=?", (out["story_id"],)).fetchone()
        out["goal_id"] = row[0] if row else None
    return out


_FILL = ("story_id", "goal_id", "spent_cost_usd", "tokens_in", "tokens_out", "files")


def backfill_manifest(set_dir, conn) -> dict:
    """Upgrade to schema v2, filling only null mutable fields. Returns a report."""
    set_dir = Path(set_dir)
    m = load_manifest(set_dir)
    counts: dict[str, int] = {}
    for e in m["entries"]:
        links = resolve_links(conn, e)
        for k in ("story_id", "goal_id", "spent_cost_usd", "tokens_in", "tokens_out"):
            if e.get(k) is None:
                e[k] = links[k]
        if not e.get("link_source") or e.get("link_source") == "unlinked":
            e["link_source"] = links["link_source"]
        if not e.get("files"):
            patch = set_dir / "patches" / e["patch"] if e.get("patch") else None
            e["files"] = parse_patch_files(patch.read_text(errors="replace")) if patch and patch.is_file() else []
        e.setdefault("status", "available")
        e.setdefault("disposition_note", None)
        counts[e["link_source"]] = counts.get(e["link_source"], 0) + 1
    save_manifest(set_dir, m)
    return {"set": m["set"], "entries": len(m["entries"]), "by_link_source": counts}
```

- [ ] **Step 4: Run to verify pass** — `python3 -m pytest tests/test_archive_lookup.py -q`; expected all pass.
- [ ] **Step 5: Commit** — `git commit -am "feat: archive link resolution and idempotent backfill (gh:#5922)"` (after `git add` of both files).

---

### Task 3: `synlynk archive lookup|backfill` CLI, taxonomy, command docs

**Files:**
- Create: `synlynk/archive_cli.py`
- Modify: `synlynk/cli.py` (parser near L647; handler near L4198), `synlynk/taxonomy.py`
- Test: `tests/test_archive_cli.py`

- [ ] **Step 1: Write failing test** — build a tmp archive root with one v2 manifest; call `archive_cli.run_lookup(archive_root, story="story-1", as_json=True)` and assert the returned JSON string parses to a list with the entry's `archive_id`; assert no match returns `[]` and exit code 0. Also assert `run_backfill(set_dir, conn)` prints counts. (Keep functions pure: they take `archive_root`/`conn` arguments and return `(exit_code, text)`; `cmd_archive` supplies defaults `Path("docs/archive")` and `_get_db()`.)
- [ ] **Step 2: Run** — expect ImportError for `archive_cli`.
- [ ] **Step 3: Implement** `archive_cli.py` with `run_lookup(archive_root, story, goal, paths, job, as_json, check=False, overdue=False)` returning `(0, text)` always (no match is not an error), default text one line per entry: `archive_id  harness  created  story  $cost  ahead  overlap`; `run_backfill(set_dir, conn)` returning the report line. Register in `cli.py` alongside `goal`:

```python
archive_parser = subparsers.add_parser("archive", help="Query and recover archived worktree work")
archive_sub = archive_parser.add_subparsers(dest="archive_action")
al_p = archive_sub.add_parser("lookup", help="Find archived work by story, goal, path or job")
al_p.add_argument("--story"); al_p.add_argument("--goal"); al_p.add_argument("--job")
al_p.add_argument("--path", action="append", dest="paths")
al_p.add_argument("--check", action="store_true"); al_p.add_argument("--overdue", action="store_true")
al_p.add_argument("--json", action="store_true", dest="as_json")
ab_p = archive_sub.add_parser("backfill", help="Upgrade an archive set to schema v2")
ab_p.add_argument("set_dir")
```

and route `elif args.command == "archive":` to `archive_cli.cmd_archive(args)`.
- [ ] **Step 4: Taxonomy and docs.** Add three `COMMAND_TAXONOMY` entries (`archive lookup`, `archive backfill`, `archive recover`) copying the shape of the `goal list` entry (`governs_stage: "execute"` or the nearest existing stage used by `worktree` commands; `maturity_tier: 1`). Regenerate: `python3 scripts/generate_command_docs.py`, then `python3 bin/synlynk.py release --check-docs --dry-run` must report the `commands` check passing.
- [ ] **Step 5: Run** `python3 -m pytest tests/test_archive_cli.py tests/test_taxonomy.py -q` — expect pass. Commit.

---

### Task 4: `--check`, `recover`, failure handling

**Files:** Modify `synlynk/archive_lookup.py`, `synlynk/archive_cli.py`, `synlynk/cli.py`; Test `tests/test_archive_lookup.py`.

Rules from spec sections 1 and 3: `check_apply` uses a throwaway detached worktree and never touches the caller's tree; `recover` refuses a dirty tree and an entry already `recovered`; a conflicting apply deletes the new branch and leaves the manifest untouched; a failed status write keeps the branch, prints the fix-up command, exits non-zero, and a retry is idempotent; a pending `recover/*` branch is reported.

- [ ] **Step 1: Failing tests** using a fixture git repo (`git init`, commit `a.py`, make a patch with `git diff`): (a) `check_apply` returns `clean` for an applying patch, `conflicts` after the base file changes incompatibly, `stale` when the patch file is missing; assert `git status --porcelain` of the fixture repo is empty afterwards. (b) `recover(entry, repo, branch)` creates the branch, applies the patch, sets `status="recovered"` in the manifest; second call raises `AlreadyRecovered`. (c) with a dirty repo it raises `DirtyTree`. (d) conflicting patch: branch does not exist afterwards and manifest bytes are unchanged. (e) monkeypatch `save_manifest` to raise: branch still exists, exception message contains the fix-up command, rerun succeeds.
- [ ] **Step 2: Run** — expect AttributeError.
- [ ] **Step 3: Implement** with `subprocess.run(["git", ...], check=...)`:
  - `check_apply(entry, set_dir, repo, base="origin/main")`: `git worktree add --detach <tmp> <base>`; `git -C <tmp> apply --3way --check <patch>`; map exit 0 to `clean`, nonzero to `conflicts`; missing patch to `stale`; always `git worktree remove --force <tmp>` in `finally`.
  - `recover(entry, set_dir, repo, branch, base="origin/main")`: raise `AlreadyRecovered` if status is `recovered`; raise `DirtyTree` if `git status --porcelain` is non-empty; `git switch -c <branch> <base>`; `git apply --3way <patch>`; on failure `git switch -` and `git branch -D <branch>` then re-raise; commit the applied patch as `chore: recover <archive_id>`; then set `status="recovered"` and `save_manifest`, commit `chore: mark <archive_id> recovered`; if the save raises, wrap in `RecoverStatusWriteFailed` carrying the exact fix-up command.
  - `pending_recover_branches(repo, archive_id)`: list `git branch --list "recover/*"` whose name contains the worktree id.
  - CLI: `archive recover <archive_id> --branch NAME` (default `recover/<worktree>`), and `--check` on `lookup` calling `check_apply` for the top 10 results.
- [ ] **Step 4: Run** `python3 -m pytest tests/test_archive_lookup.py -q` — all pass. Commit.

---

### Task 5: Dispatch preflight hint (behind `archive.hint`, default off)

**Files:** Modify `synlynk/flow_control.py` (`DEFAULTS`), `synlynk/dispatch.py` (`_preflight_dispatch` ~L4536; header ~L2920-2974), `synlynk/archive_lookup.py` (add `extract_paths`, `hint_for`); Test `tests/test_archive_preflight.py`.

Rules from spec section 4: advisory only; silent when nothing matches, archive dir absent, setting `off`, or lookup over 2 seconds; match needs story/goal equality OR at least 2 overlapping non-denylisted files; path-only matches print the weaker line; applicability column is `unchecked` unless the check ran; check at most the top 3 matches inside the budget; the hint is recorded in the job record.

- [ ] **Step 1: Failing tests**
```python
from synlynk import archive_lookup as al

def test_extract_paths_prefers_plan_files_and_drops_denylist(tmp_path):
    task = "Edit synlynk/dispatch.py and README.md; see tests/test_x.py"
    got = al.extract_paths(task, existing={"synlynk/dispatch.py", "README.md", "tests/test_x.py"})
    assert got == ["synlynk/dispatch.py", "tests/test_x.py"]

def test_hint_requires_story_or_two_files(tmp_path):
    es = [dict(archive_id="s/a", status="available", story_id="st1", files=["a.py"], harness="codex",
               spent_cost_usd=2.0)]
    assert al.hint_for(es, story="st1", paths=[], time_budget=2.0)["lines"]
    assert al.hint_for(es, story="other", paths=["a.py"], time_budget=2.0) is None   # 1 file only

def test_hint_silent_when_setting_off_and_never_raises():
    assert al.hint_for([], story="x", paths=[], time_budget=2.0) is None
```
Add a dispatch-level test (follow the pattern in an existing `tests/test_dispatch_*preflight*.py`) asserting that with `archive.hint=off` the preflight result has no `archive_hint` key and with `observe` and a matching fixture it has one while the dispatch is still allowed (`ok` unchanged).
- [ ] **Step 2: Run** — expect AttributeError.
- [ ] **Step 3: Implement.** Add `DENYLIST = {"README.md", "CHANGELOG.md", "synlynk/taxonomy.py", "docs/commands.md"}` plus suffix rules (`.lock`, `package-lock.json`, `poetry.lock`). `extract_paths(task_text, existing)` regex-finds repo-relative tokens and keeps those in `existing`. `hint_for(entries, story, paths, time_budget, check=None)` returns `None` or `{"lines": [...], "matched": [...]}`; wrap the body in `try/except Exception: return None` and a `time.monotonic()` deadline. In `_preflight_dispatch`, after existing checks and only if `flow_control.setting("archive.hint", "off") != "off"`, compute the hint from `al.load_all(Path(root) / "docs/archive")` and store it as `result["archive_hint"]`; the header printer prints its `lines`; the job record stores it under `archive_hint`. Never change `ok`/refusal logic. Add `"archive.hint": "off", "archive.ttl_days": 60` to `flow_control.DEFAULTS`.
- [ ] **Step 4: Run** `python3 -m pytest tests/test_archive_preflight.py tests/test_dispatch_*preflight*.py -q` and the full affected dispatch suite (`python3 -m pytest tests -q -k "dispatch and preflight"`). Pass. Commit.
- [ ] **Step 5:** Leave the setting `off`. Moving it to `observe` happens only after Task 6's gate passes and the owner approves.

---

### Task 6: Backfill the 2026-12 set and report the link-coverage gate (data PR)

**Files:** Modify `docs/archive/worktree-triage-2026-12/manifest.json`; Create `docs/archive/worktree-triage-2026-12/coverage.md`; Create `docs/archive/README.md` (spec section 5 convention).

- [ ] **Step 1:** `python3 bin/synlynk.py archive backfill docs/archive/worktree-triage-2026-12` and capture the report.
- [ ] **Step 2:** Compute coverage = entries with `story_id` or `goal_id` divided by 139. Write `coverage.md` with the count by `link_source`.
- [ ] **Step 3:** Gate (spec Rollout 4): pass if coverage >= 50%, or a manual spot-check of 20 path-only `lookup --path` matches shows >= 70% relevant. Record the spot-check list and verdict in `coverage.md`. If neither passes, state that `archive.hint` stays `off` and open a follow-up ticket; do not edit the spec.
- [ ] **Step 4:** `docs/archive/README.md` states the removal rule verbatim from the 2026-12 README (archive PR merged AND story done or superseded, owner approves the list) plus: new prunes write schema v2 and run backfill first.
- [ ] **Step 5:** Verify `git diff --stat` shows only manifest/coverage/README changes and that `lookup --job job-043f72ab --json` returns the entry. Commit as a data/docs-only PR.

---

### Task 7: `expired`, `--overdue`, doctor check

**Files:** Modify `synlynk/archive_lookup.py`, `synlynk/archive_cli.py`, `synlynk/cli.py`, `synlynk/doctor.py`; Test `tests/test_archive_lookup.py`, `tests/test_doctor_archive.py`.

- [ ] **Step 1: Failing tests**
```python
import datetime

def test_overdue_uses_ttl_and_only_available(monkeypatch):
    today = datetime.date(2026, 12, 16)
    es = [_entry(archive_id="s/old", created="2026-10-01"),
          _entry(archive_id="s/new", created="2026-12-10"),
          _entry(archive_id="s/done", created="2026-10-01", status="expired")]
    assert [e["archive_id"] for e in al.overdue(es, ttl_days=60, today=today)] == ["s/old"]

def test_set_status_requires_note_for_expired(tmp_path):
    ...  # create manifest; assert set_status(..., "expired", note=None) raises ValueError; with note it persists
```
Doctor test: monkeypatch `al.load_all` to return one overdue entry; `_hc_archive_overdue()` returns a warning-level `HealthCheck` whose message contains the count; with none overdue it returns OK; with no archive dir it returns OK.
- [ ] **Step 2: Run** — expect AttributeError.
- [ ] **Step 3: Implement** `overdue(entries, ttl_days, today)`, `set_status(set_dir, archive_id, status, note)` accepting only `superseded|expired` (and `recovered` only via `recover`), requiring a non-empty note for `expired`; CLI `archive disposition <archive_id> --status superseded|expired --note TEXT` (taxonomy entry, regen docs) and `lookup --overdue`; `_hc_archive_overdue` added to the doctor list near `_hc_pricing_coverage` (~L2078), reading `flow_control.setting("archive.ttl_days", 60)`. `expired` approval is a process gate (owner approval recorded in the PR), not code.
- [ ] **Step 4: Run** `python3 -m pytest tests/test_archive_lookup.py tests/test_doctor_archive.py -q`; then `python3 bin/synlynk.py doctor` shows the new check. Commit.

---

### Task 8: `archive-triage` registry entry and charter amendments (blocked)

**Blocked until** the task-type ownership registry (spec PR #5912) has an implemented registry and charter-governance path. Do not start before then, and not before the registry's activation prerequisites (removing `release_cut` from the MAINTAINER charter) are done. Re-check `docs/superpowers/plans/` for the registry plan and its merged status before dispatching.

**Files:** the registry settings module and `.synlynk/charters/maintainer.json` plus `synlynk/charters.py` built-in copy (paths per the registry plan); `synlynk/maintainer.py` sweep entry point (~L251-275); PM charter; Test: new `tests/test_archive_triage.py`.

- [ ] **Step 1: Failing tests** for the MAINTAINER group builder: given overdue entries with story/goal and module paths, it returns one group per durable key (`archive:<story-or-goal>:<top-level module>`), recommends `recover` only when `--check` is `clean` and the story is open, `supersede` when a merged PR touches the same files, otherwise `expire`; it files tickets only (assert no manifest write and no dispatch call, using mocks); a second run with an existing ticket for the key files nothing; if the overdue count rose for two consecutive sweeps, it files no new groups and reports why.
- [ ] **Step 2:** Add registry key `archive-triage` (`owner_role: maintainer`, `mode: off`, `cap_slice: maintainer`) and list it in the MAINTAINER charter's task IDs, in both the checked-in charter and the built-in copy, through charter governance.
- [ ] **Step 3:** Implement the group builder and ticket filing in the MAINTAINER sweep, and add the PM charter duty: for each archive-triage ticket, confirm the disposition; `recover` creates a normal story under the owning goal, `supersede`/`expire` go through `archive disposition` in a manifest PR; `expire` needs owner approval.
- [ ] **Step 4:** Run the new tests and the charter/registry suites; confirm `synlynk doctor` and `synlynk roadmap check` show no new drift. Commit.

---

## Self-review

- **Spec coverage:** schema v2 and mutable-field rules (T1-T2); lookup/backfill/recover and failure handling (T2-T4); `--check` and `unchecked` honesty (T4-T5); preflight hint, path extraction, denylist, 2s budget, top-3 check, job record (T5); coverage gate and prune convention (T6); `expired`, TTL, doctor, overdue (T7); MAINTAINER/PM triage and drain rule (T8); scale note is deferred by spec, no task needed.
- **Placeholders:** Tasks 3, 4, 5, 7 and 8 describe test shapes and implementation rules rather than giving every line of code. The implementing agent writes those tests from the stated cases. Tasks 1 and 2 give full code because later tasks depend on their exact names (`parse_patch_files`, `load_manifest`, `save_manifest`, `load_all`, `lookup`, `resolve_links`, `backfill_manifest`).
- **Names used across tasks:** `check_apply`, `recover`, `AlreadyRecovered`, `DirtyTree`, `RecoverStatusWriteFailed`, `pending_recover_branches` (T4); `extract_paths`, `hint_for`, `DENYLIST` (T5); `overdue`, `set_status` (T7).
- **Known risk:** the exact insertion points in `cli.py`, `dispatch.py` and `doctor.py` are line-number hints from 2026-12-16 and must be re-located by symbol, not by line.
