---
status: implemented
---

# Roadmap Arc Relabeling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop treating `goals.arc_version` (and the `roadmap_arcs`/`roadmap_phases` VIEWs built on it) as a semver string that must track the real shipped version. Relabel it to a sequential `arc-N` display label, and introduce a separate nullable `arc_release_anchor` column that holds the actual semver target a given arc is aiming for — fixing the structural drift where the only "open" roadmap arc is `v0.26.9` while the real shipped version is `v0.40.0`+.

**Architecture:** A new migration (`m0043`) adds `goals.arc_release_anchor TEXT`, backfills it from the current `arc_version` values, then relabels every distinct `arc_version` to a sequential `arc-N` label ordered by the old value's parsed semver. The `roadmap_arcs` VIEW gains a `release_anchor` column (aggregated from `arc_release_anchor`); its INSERT/UPDATE triggers accept an optional `NEW.release_anchor` and write it to `goals.arc_release_anchor` without touching the `arc_version` label. `tpm_sweep.py::_resolve_packaging_target` is updated to filter/sort candidate arcs by the new `release_anchor` column instead of parsing the (now non-semver) `version`/`arc_version` label. `gh_sync.py` needs no code change — confirmed it only does label-equality joins on `arc_version`, never semver-parses it.

**Tech Stack:** Python stdlib (sqlite3), pytest.

Spec reference: `docs/superpowers/specs/2026-12-02-release-versioning-framework-design.md` §5.

---

### Task 1: Migration `m0043` — add `arc_release_anchor`, backfill, relabel

**Files:**
- Create: `synlynk/migrations/m0043_roadmap_arc_relabel.py`
- Modify: `synlynk/migrations/runner.py` (register the migration)
- Test: `tests/test_migrations.py`

- [ ] **Step 1: Confirm migration registration convention**

Run: `grep -n "m0042_release_packaging\|MIGRATIONS" synlynk/migrations/runner.py`

Note the exact list/tuple name and import pattern used to register `m0042` so `m0043` is added the same way.

- [ ] **Step 2: Write the failing test**

Add to `tests/test_migrations.py`:

```python
def test_m0043_relabels_arc_version_sequentially_by_semver(tmp_path):
    import sqlite3

    from synlynk.migrations.m0043_roadmap_arc_relabel import _up

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, goal_id TEXT, outcome TEXT, "
        "arc_version TEXT, placement_status TEXT)"
    )
    conn.executemany(
        "INSERT INTO goals (goal_id, outcome, arc_version, placement_status) VALUES (?, ?, ?, 'placed')",
        [
            ("goal-1", "first", "0.26.9"),
            ("goal-2", "second", "0.40.0"),
            ("goal-3", "third", "0.33.0"),
        ],
    )
    conn.commit()

    _up(conn)

    rows = conn.execute("SELECT goal_id, arc_version, arc_release_anchor FROM goals ORDER BY goal_id").fetchall()
    labels = {gid: (arc_v, anchor) for gid, arc_v, anchor in rows}
    assert labels["goal-1"] == ("arc-1", "0.26.9")
    assert labels["goal-3"] == ("arc-2", "0.33.0")
    assert labels["goal-2"] == ("arc-3", "0.40.0")


def test_m0043_is_idempotent(tmp_path):
    import sqlite3

    from synlynk.migrations.m0043_roadmap_arc_relabel import _up

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, goal_id TEXT, outcome TEXT, "
        "arc_version TEXT, placement_status TEXT)"
    )
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, arc_version, placement_status) VALUES ('goal-1', 'x', '0.26.9', 'placed')"
    )
    conn.commit()

    _up(conn)
    _up(conn)  # running twice must not error or double-relabel

    row = conn.execute("SELECT arc_version, arc_release_anchor FROM goals WHERE goal_id='goal-1'").fetchone()
    assert row == ("arc-1", "0.26.9")


def test_m0043_skips_null_arc_version_rows(tmp_path):
    import sqlite3

    from synlynk.migrations.m0043_roadmap_arc_relabel import _up

    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, goal_id TEXT, outcome TEXT, "
        "arc_version TEXT, placement_status TEXT)"
    )
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, arc_version, placement_status) VALUES ('goal-1', 'x', NULL, 'unplaced')"
    )
    conn.commit()

    _up(conn)  # must not raise

    row = conn.execute("SELECT arc_version, arc_release_anchor FROM goals WHERE goal_id='goal-1'").fetchone()
    assert row == (None, None)
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_migrations.py -k m0043 -v`
Expected: all FAIL with `ModuleNotFoundError: No module named 'synlynk.migrations.m0043_roadmap_arc_relabel'`

- [ ] **Step 4: Implement the migration**

Create `synlynk/migrations/m0043_roadmap_arc_relabel.py`:

```python
"""Migration 43: relabel arc_version to sequential arc-N labels, add arc_release_anchor (gh:#5647 §5)."""

import sqlite3

from synlynk.migrations import Migration


def _parse_semver_sort_key(value):
    if not value:
        return (0,)
    clean = value.lstrip("v").strip().split("-")[0]
    parts = [int(p) for p in clean.split(".") if p.isdigit()]
    return tuple(parts) if parts else (0,)


def _up(conn: sqlite3.Connection) -> None:
    goal_cols = {row[1] for row in conn.execute("PRAGMA table_info(goals)").fetchall()}
    if not goal_cols:
        return

    if "arc_release_anchor" not in goal_cols:
        conn.execute("ALTER TABLE goals ADD COLUMN arc_release_anchor TEXT")

    conn.execute(
        "UPDATE goals SET arc_release_anchor = arc_version "
        "WHERE arc_version IS NOT NULL AND arc_release_anchor IS NULL"
    )

    distinct_versions = [
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT arc_version FROM goals WHERE arc_version IS NOT NULL"
        ).fetchall()
        if not row[0].startswith("arc-")
    ]
    distinct_versions.sort(key=_parse_semver_sort_key)

    existing_arc_n = [
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT arc_version FROM goals WHERE arc_version LIKE 'arc-%'"
        ).fetchall()
    ]
    next_index = len(existing_arc_n) + 1

    for old_version in distinct_versions:
        new_label = f"arc-{next_index}"
        next_index += 1
        conn.execute(
            "UPDATE goals SET arc_version = ? WHERE arc_version = ?",
            (new_label, old_version),
        )

    conn.commit()


MIGRATION = Migration(version=43, name="roadmap_arc_relabel", up=_up)
```

- [ ] **Step 5: Register the migration**

Edit `synlynk/migrations/runner.py` following the exact pattern Step 1 found for `m0042` — add the `m0043_roadmap_arc_relabel` import and append its `MIGRATION` to the registration list/tuple in version order.

- [ ] **Step 6: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_migrations.py -k m0043 -v`
Expected: all PASS

- [ ] **Step 7: Run the full migration test suite for regressions**

Run: `python3 -m pytest tests/test_migrations.py -v`
Expected: all PASS

- [ ] **Step 8: Commit**

```bash
git add synlynk/migrations/m0043_roadmap_arc_relabel.py synlynk/migrations/runner.py tests/test_migrations.py
git commit -m "feat: relabel roadmap arc_version to sequential arc-N, add arc_release_anchor (gh:#5647/§5)"
```

---

### Task 2: Expose `release_anchor` on `roadmap_arcs` VIEW and its triggers

**Files:**
- Modify: `synlynk/db_schema.py:672-820` (`_ROADMAP_ARCS_VIEW`, `_ROADMAP_TRIGGERS`)
- Test: `tests/test_db_schema.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_db_schema.py` (adjust the fixture/connection-setup helper to match whatever this file already uses to build a fresh schema — likely a call into `synlynk.db_schema`'s schema-init function against an in-memory `sqlite3.connect(":memory:")` connection):

```python
def test_roadmap_arcs_view_exposes_release_anchor(fresh_schema_conn):
    conn = fresh_schema_conn
    conn.execute(
        "INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, "
        "arc_release_anchor, placement_status) VALUES "
        "('goal-1', 'Outcome', 'crit', 'active', 'arc-1', '0.41.0', 'placed')"
    )
    conn.commit()
    row = conn.execute("SELECT version, release_anchor FROM roadmap_arcs WHERE version='arc-1'").fetchone()
    assert row == ("arc-1", "0.41.0")


def test_roadmap_arcs_insert_trigger_writes_release_anchor(fresh_schema_conn):
    conn = fresh_schema_conn
    conn.execute(
        "INSERT INTO roadmap_arcs (goal_id, version, title, status, release_anchor) VALUES "
        "('goal-2', 'arc-2', 'Second Arc', 'planned', '0.42.0')"
    )
    conn.commit()
    row = conn.execute(
        "SELECT arc_version, arc_release_anchor FROM goals WHERE goal_id='goal-2'"
    ).fetchone()
    assert row == ("arc-2", "0.42.0")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_db_schema.py -k release_anchor -v`
Expected: both FAIL — `release_anchor` is not a column on `roadmap_arcs` yet (`sqlite3.OperationalError: no such column`).

- [ ] **Step 3: Add the `arc_release_anchor` goals column to the base schema and the VIEW**

In `synlynk/db_schema.py`, find the `goals` table's `CREATE TABLE` column list (near the `arc_version` column definition reported by Step 1 of Task 1's own `grep`, line ~967's `("arc_version", "TEXT")` entry in whatever column-list structure builds the table for fresh databases) and add a sibling entry so fresh databases (not upgraded via migration) also get the column:

```python
    ("arc_release_anchor", "TEXT"),
```

(placed directly after the existing `("arc_version", "TEXT")` entry at that location).

Then edit `_ROADMAP_ARCS_VIEW` (`synlynk/db_schema.py:672-708`) to add a `release_anchor` column to the SELECT list, directly after the existing `target_date` column:

```python
  MIN(deadline) AS target_date,
  MAX(arc_release_anchor) AS release_anchor,
```

(`MAX` rather than `MIN`/first-wins is arbitrary but deterministic — all goals in a placed arc are expected to share the same anchor; `MAX` is safe if they don't, since any value is "a live candidate release".)

- [ ] **Step 4: Update `trg_roadmap_arcs_insert` to accept and write `NEW.release_anchor`**

Replace the trigger body in `_ROADMAP_TRIGGERS` (`synlynk/db_schema.py:748-765`):

```sql
CREATE TRIGGER IF NOT EXISTS trg_roadmap_arcs_insert
INSTEAD OF INSERT ON roadmap_arcs
BEGIN
  INSERT INTO goals (goal_id, outcome, criterion, status, arc_version, arc_release_anchor, placement_status)
  VALUES (
    COALESCE(NEW.goal_id, 'arc-goal-' || hex(randomblob(4))),
    COALESCE(NEW.title, NEW.version),
    'Outcome for ' || NEW.version,
    CASE WHEN NEW.status = 'in_progress' THEN 'active' ELSE COALESCE(NEW.status, 'active') END,
    NEW.version,
    NEW.release_anchor,
    'placed'
  )
  ON CONFLICT(goal_id) DO UPDATE SET
    arc_version = excluded.arc_version,
    arc_release_anchor = excluded.arc_release_anchor,
    placement_status = 'placed',
    status = excluded.status,
    outcome = CASE WHEN excluded.outcome != excluded.arc_version THEN excluded.outcome ELSE goals.outcome END;
END;
```

- [ ] **Step 5: Update `trg_roadmap_arcs_update` to also write `NEW.release_anchor` when provided**

Replace:

```sql
CREATE TRIGGER IF NOT EXISTS trg_roadmap_arcs_update
INSTEAD OF UPDATE ON roadmap_arcs
BEGIN
  UPDATE goals
  SET status = CASE WHEN NEW.status = 'in_progress' THEN 'active' ELSE NEW.status END,
      arc_release_anchor = COALESCE(NEW.release_anchor, arc_release_anchor)
  WHERE arc_version = OLD.version;
END;
```

(`trg_roadmap_arcs_delete` is unchanged — deleting an arc deletes its goals regardless of anchor.)

- [ ] **Step 6: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_db_schema.py -k release_anchor -v`
Expected: both PASS

- [ ] **Step 7: Run the full schema test suite for regressions**

Run: `python3 -m pytest tests/test_db_schema.py -v`
Expected: all PASS (confirms existing `roadmap_arcs`/`roadmap_phases` CRUD tests still pass with the added column)

- [ ] **Step 8: Commit**

```bash
git add synlynk/db_schema.py tests/test_db_schema.py
git commit -m "feat: expose release_anchor on roadmap_arcs VIEW and its triggers (gh:#5647/§5)"
```

---

### Task 3: Update `tpm_sweep.py::_resolve_packaging_target` to filter/sort by `release_anchor`

**Files:**
- Modify: `synlynk/tpm_sweep.py:1029-1159` (`_resolve_packaging_target`)
- Test: `tests/test_tpm_sweep.py`

- [ ] **Step 1: Confirm the existing test fixture conventions**

Run: `grep -n "_resolve_packaging_target\|def test_" tests/test_tpm_sweep.py | head -30`

Note the exact in-memory DB setup helper already used to test this function (it builds `goals`/`stories`/`roadmap_arcs` rows via a `conn` fixture) before writing new tests — reuse it rather than inventing a new one.

- [ ] **Step 2: Write the failing test**

```python
def test_resolve_packaging_target_sorts_by_release_anchor_not_label(tmp_path):
    import sqlite3

    from synlynk.tpm_sweep import _resolve_packaging_target

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, goal_id TEXT, outcome TEXT, "
        "phase_title TEXT, arc_version TEXT, arc_release_anchor TEXT, status TEXT, "
        "placement_status TEXT)"
    )
    conn.execute(
        "CREATE VIEW roadmap_arcs AS SELECT arc_version AS version, outcome AS title, "
        "goal_id, status, arc_release_anchor AS release_anchor FROM goals "
        "WHERE placement_status='placed' GROUP BY arc_version"
    )
    conn.execute(
        "CREATE TABLE stories (story_id TEXT, goal_id TEXT, status TEXT, rowid_ignore INTEGER)"
    )
    conn.executemany(
        "INSERT INTO goals (goal_id, outcome, arc_version, arc_release_anchor, status, placement_status) "
        "VALUES (?, ?, ?, ?, 'active', 'placed')",
        [
            ("goal-old", "Old Arc", "arc-1", "0.26.9"),
            ("goal-new", "New Arc", "arc-2", "0.41.0"),
        ],
    )
    conn.executemany(
        "INSERT INTO stories (story_id, goal_id, status) VALUES (?, ?, 'open')",
        [("story-old", "goal-old"), ("story-new", "goal-new")],
    )
    conn.commit()

    repo_root = tmp_path
    (repo_root / "VERSION").write_text("0.40.0\n")

    target_goal, theme, resolved_anchor = _resolve_packaging_target(None, conn, repo_root=str(repo_root))

    # goal-old's release_anchor (0.26.9) is below the current VERSION (0.40.0) and must be
    # excluded; goal-new's release_anchor (0.41.0) is the only valid candidate.
    assert target_goal == "goal-new"
    assert resolved_anchor in ("arc-2", "0.41.0")
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `python3 -m pytest tests/test_tpm_sweep.py -k sorts_by_release_anchor -v`
Expected: FAIL — current code parses `aver` (the `version`/label column, now `"arc-1"`/`"arc-2"`) as semver via `_parse_semver`, which returns `()` for a non-numeric label, so the `s_ver and s_ver >= cur_base_ver` filter in step 2 of `_resolve_packaging_target` treats both arcs as invalid and the function falls through to a different (wrong) resolution path — `target_goal` will not be `"goal-new"` via the intended arc-matching branch.

- [ ] **Step 4: Update `_resolve_packaging_target`**

In `synlynk/tpm_sweep.py`, section 2 of `_resolve_packaging_target` (lines ~1083-1111) currently reads:

```python
    # 2. Find next active arc with uncompleted stories (filtered to >= cur_base_ver so legacy arcs are excluded)
    if has_arcs:
        active_arcs = conn.execute(
            "SELECT version, title, goal_id FROM roadmap_arcs WHERE status NOT IN ('shipped', 'done') AND version IS NOT NULL" if "goal_id" in arc_cols else "SELECT version, title, NULL FROM roadmap_arcs WHERE status NOT IN ('shipped', 'done') AND version IS NOT NULL"
        ).fetchall()
        valid_arcs = []
        for aver, title, arc_gid in active_arcs:
            s_ver = _parse_semver(aver)
            if s_ver and s_ver >= cur_base_ver:
                valid_arcs.append((s_ver, aver, title, arc_gid))
        valid_arcs.sort(key=lambda x: x[0])
        for _, aver, title, arc_gid in valid_arcs:
```

Replace with:

```python
    # 2. Find next active arc with uncompleted stories (filtered by release_anchor >=
    # cur_base_ver, not by parsing the display label as semver — arc_version is a
    # sequential arc-N label since gh:#5647/§5, not a version string)
    if has_arcs:
        has_release_anchor = "release_anchor" in arc_cols
        anchor_select = "release_anchor" if has_release_anchor else "NULL"
        active_arcs = conn.execute(
            f"SELECT version, title, goal_id, {anchor_select} FROM roadmap_arcs "
            "WHERE status NOT IN ('shipped', 'done') AND version IS NOT NULL"
            if "goal_id" in arc_cols
            else f"SELECT version, title, NULL, {anchor_select} FROM roadmap_arcs "
            "WHERE status NOT IN ('shipped', 'done') AND version IS NOT NULL"
        ).fetchall()
        valid_arcs = []
        for aver, title, arc_gid, anchor in active_arcs:
            s_ver = _parse_semver(anchor) if anchor else ()
            if s_ver and s_ver >= cur_base_ver:
                valid_arcs.append((s_ver, aver, title, arc_gid))
        valid_arcs.sort(key=lambda x: x[0])
        for _, aver, title, arc_gid in valid_arcs:
```

The inner loop body (joining `stories`/`goals` via `g.arc_version = ?`) is unchanged — it still matches on the label (`aver`), which remains a stable join key; only the semver gate moved from the label to `release_anchor`.

- [ ] **Step 5: Run the test to verify it passes**

Run: `python3 -m pytest tests/test_tpm_sweep.py -k sorts_by_release_anchor -v`
Expected: PASS

- [ ] **Step 6: Run the full `test_tpm_sweep.py` suite for regressions**

Run: `python3 -m pytest tests/test_tpm_sweep.py -v`
Expected: all PASS — in particular, any pre-existing test that built `roadmap_arcs` rows with a semver-shaped `version`/`arc_version` and expected section-2 matching to work must either (a) still pass because it also sets a matching `release_anchor`/`arc_release_anchor`, or (b) be updated to set one. If any pre-existing test fails here, add `arc_release_anchor` (equal to the old semver `arc_version` value it was already using) to that test's fixture rows rather than changing the implementation further — this is the expected migration-shaped fixture update, not a new bug.

- [ ] **Step 7: Commit**

```bash
git add synlynk/tpm_sweep.py tests/test_tpm_sweep.py
git commit -m "fix: resolve packaging target by release_anchor, not arc_version label (gh:#5647/§5)"
```

---

### Task 4: Verify `gh_sync.py` needs no code change

**Files:** none modified — verification only.

- [ ] **Step 1: Re-confirm every `arc_version`/`roadmap_arcs` reference in `gh_sync.py` is label-equality, not semver parsing**

Run: `grep -n "arc_version\|roadmap_arcs\|_parse_semver\|_ver_tuple" synlynk/gh_sync.py`

Expected: every match is either (a) a direct equality join (`g.arc_version = ...`, `arc_version IS NOT NULL`), (b) a `SELECT ... FROM roadmap_arcs WHERE arc_uid=?` lookup, or (c) a `COALESCE`/ordering by `link_order`, none of which parses the value as a version number. No call to a semver-parsing helper. If this grep instead turns up a semver-parsing call on `arc_version` (it should not, per this plan's design investigation), stop and re-scope this task to fix that call site the same way Task 3 did, before proceeding.

- [ ] **Step 2: Run the existing `gh_sync.py` test suite as a regression check**

Run: `python3 -m pytest tests/test_gh_sync.py -v`
Expected: all PASS, unchanged — confirms relabeling `arc_version` values (Task 1) and adding `release_anchor` (Task 2) doesn't break any GitHub-sync behavior that depends on `arc_version`/`roadmap_arcs` equality joins.

- [ ] **Step 3: No commit** — this task makes no changes; its purpose is to close out the one open question from the design spec (§5) about whether `gh_sync.py` needed updating. It did not.

---

### Task 5: Full-suite verification and PR

**Files:** none new — verification only.

- [ ] **Step 1: Run the full test suite**

Run: `python3 -m pytest -q`
Expected: all PASS, 0 failures

- [ ] **Step 2: Smoke-test migration + resolution end to end against a throwaway copy of the real state.db**

```bash
cp ~/.synlynk/workspaces/synlynk/state.db /tmp/synlynk-m0043-smoketest.db
python3 -c "
import sqlite3
from synlynk.migrations.m0043_roadmap_arc_relabel import _up
conn = sqlite3.connect('/tmp/synlynk-m0043-smoketest.db')
_up(conn)
for row in conn.execute('SELECT DISTINCT arc_version, arc_release_anchor FROM goals WHERE arc_version IS NOT NULL ORDER BY arc_version'):
    print(row)
"
rm /tmp/synlynk-m0043-smoketest.db
```

Confirm the printed rows show sequential `arc-1`, `arc-2`, ... labels each paired with a plausible old semver-shaped `arc_release_anchor`, and that no exception was raised. Delete the throwaway copy regardless of outcome — never run this against the live `state.db` directly.

- [ ] **Step 3: Push and open PR**

```bash
git push -u origin chore/release-framework-spec
gh pr create --title "feat: relabel roadmap arc_version to arc-N, add arc_release_anchor (gh:#5647 §5)" --body "$(cat <<'EOF'
## Summary
- New migration `m0043` relabels every distinct `goals.arc_version` to a sequential `arc-N` display label (ordered by the old value's parsed semver) and backfills a new `arc_release_anchor` column with the prior semver-shaped value.
- `roadmap_arcs` VIEW gains a `release_anchor` column; its INSERT/UPDATE triggers accept and persist `NEW.release_anchor` without touching the `arc_version` label.
- `tpm_sweep.py::_resolve_packaging_target`'s active-arc filter now gates on `release_anchor` (the real semver target) instead of parsing the `arc_version` label as semver — fixes the structural drift where the only "open" roadmap arc was `v0.26.9` while the shipped version was already past `v0.40.0`.
- `gh_sync.py` confirmed to need no change — verified every `arc_version` reference there is a label-equality join, never a semver parse.

Part 3/3 of the release-versioning-framework rollout, gh:#5647 §5.

## Test plan
- [ ] `pytest tests/test_migrations.py tests/test_db_schema.py tests/test_tpm_sweep.py tests/test_gh_sync.py -q`
- [ ] `pytest -q` (full suite)
- [ ] Migration smoke-tested against a throwaway copy of the real `state.db` (see plan Task 5 Step 2)
EOF
)"
```

---

## Self-Review Notes

- **Spec coverage:** §5's requirements — decouple the roadmap arc display label from a real version string, add a durable place to record the actual release target per arc, and fix every known consumer of the old semver-shaped `arc_version` — are covered by Tasks 1-4. Task 4 confirms by direct investigation (not assumption) that `gh_sync.py` is not a consumer requiring a fix, closing the one open question carried from the design spec.
- **Placeholder scan:** none found — all steps show complete code; Task 3 Step 1 and Task 1 Step 1 ask the executor to `grep` and confirm an exact pre-existing convention/registration pattern before writing code against it, which is a verification step, not a placeholder.
- **Type consistency:** `_resolve_packaging_target`'s return signature (`tuple[Optional[str], Optional[str], Optional[str]]`) is unchanged; the third element remains the arc's `version`/label (`aver`), not its `release_anchor` — callers that previously treated this third element as a semver string (if any) are unaffected in type, only in the values they'll now see (`arc-N` instead of `X.Y.Z`); Task 3 Step 6 directs the executor to catch any such caller via the full regression run and update its fixture rather than silently changing the return contract.
- **Migration safety:** `m0043`'s relabeling step explicitly skips any `arc_version` already shaped like `arc-%` (via the `NOT LIKE 'arc-%'` filter folded into the `distinct_versions` list comprehension) and continues numbering from the existing count, so the migration is safe to run against a database that has already had some arcs manually relabeled, and Task 1 Step 2 covers idempotency directly.
