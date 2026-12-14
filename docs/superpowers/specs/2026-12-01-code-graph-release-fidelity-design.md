# Code Graph Release Fidelity — Design

**Issue:** gh:#5612 · **Story:** `story-c4cc3e91` · **Status:** APPROVED 2026-12-01 (Nikhil; merged in PR #5614) · **Amended 2026-12-01** per DECIDE review (`project-docs/decisions/2026-12-01-decide-review-gh-5612-goal-f9979a60-code.md`)
**Date:** 2026-12-01 · **Baseline investigated:** tag v0.40.0 (`8f8f9f62`), Graphify 0.9.67

## 1. Intent

Synlynk must never present an unverified, incomplete, or stale code graph as current. Every
graph-derived answer (impact, pack, context cache, domain graph) can state the snapshot it came
from, its coverage, and its uncertainty.

**Non-goal:** perfect static inference of dynamic Python calls. "Trustworthy" means honest
labeling and verified contracts, not omniscience.

## 2. Decisions taken (2026-12-01, Nikhil)

1. **Release graph first.** The first generation model describes an exact tag/installed artifact.
   Dirty-worktree graphs (staged/unstaged/untracked/deleted inputs) are a later phase and out
   of scope here.
2. **DocGraph is folded into gh:#4937.** The curated Markdown sidecar (calibration:
   `docs/reviews/2026-11-25-curated-markdown-sidecar-calibration.md`) owns document-graph scope,
   parsing, and the Graphify `extract_markdown()` / `resolve_markdown_mentions()` alignment.
   This spec covers only what DocGraph must *consume* from the shared generation mechanism
   (§6), plus the one-line `Path` import fix that blocks its commit anchor.

## 3. Verified defects (reproduced 2026-12-01 on main)

| ID | Defect | Evidence |
|----|--------|----------|
| D1 | `_run_graphify_extract` passes `.synlynk/graphify-out` as `--out`; Graphify 0.9.67 writes `<out>/graphify-out/graph.json`. Synlynk reads and stamps the stale outer file. | Toy repo: real extractor wrote nested path. Workspace: outer 8,109 nodes / 140 of 345 tracked `synlynk/*.py`; nested 16,438 nodes / 345 of 345. |
| D2 | `scan.py` uses `Path` without importing it; broad `except` returns `""`, so DocGraph `built_at_commit` is empty and it rebuilds every call. | `scan._read_git_head_commit_direct(".") == ""`; `scan.Path` → AttributeError. |
| D3 | Consumers read `node["file"]`/`line`; real Graphify nodes carry `source_file`/`source_location` (0 nodes with `file`). | `impact.py`, `pack.py`, `graph_cache.py`, `domaingraph.py`. File-based impact query for `dispatch.py` matches nothing. |
| D4 | Impact BFS follows every edge regardless of `relation`; `contains`/`imports` edges show up as callers. | `impact.py` ~L100: no `relation` check. Graph has 10,296 `contains` and 4,959 `imports` vs 12,585 `calls`. |
| D5 | `ensure_graph_for_head` checks file existence and manifest SHA, not graph validity or scope. Corrupt graph + matching manifest = "fresh". `SYNLYNK_SKIP_GRAPHIFY_EXTRACT=1` returns success. | Isolated-repo reproduction (issue #5612). |
| D6 | Tests mock the Graphify subprocess and use `file` fixtures, so none exercise the real producer→consumer boundary. | 33 focused tests pass on v0.40.0 despite D1–D4. |

**Refinement to the issue's hedge:** Graphify graphs report `directed: false`, but `links`
preserve `source→target` order (toy repo: `a() calls b()` serialized `source=a, target=b`). Direction is
therefore usable if consumers filter by `relation`. Still to confirm on the full graph:
`indirect_call` and `references` edge semantics (the outer and nested graphs have different relation
sets, evidence they come from different extractor runs).

## 4. Approach

Approach B from the issue (verified snapshots, atomic publication), phased, with approach A as
Phase 1. Approach C (dedicated indexing service) is deferred: it would copy D1–D6 into a new
system, and nothing here needs multi-repo querying.

## 5. Phases

### Phase 1 — Contract repair + real-extractor contract tests (the "A" step)
- Resolve the graph path from Graphify's actual output: read `<out>/graphify-out/graph.json`
  via a single `locate_graph_artifact(out_dir)` helper that fails loudly if absent or ambiguous
  (never falls back silently to a stale outer file). Remove the stale outer artifact on migration.
- Import `Path` in `scan.py`; narrow the `except` to expected filesystem errors; log unexpected ones.
- Producer contract test: run the *real* `graphify` (pinned supported version, skipped with
  explicit reason if absent) on a fixture repo; assert artifact location, node/edge schema
  (`source_file`/`source_location`, `links`, relation set) and direction of `calls` edges.
  Includes negative controls (stale outer node must not survive; corrupt graph must be
  rejected). Consumer-side behavior is deliberately **not** asserted here: consumers read
  `file`/`line` until the Phase 2 adapter lands.
- Acceptance: D1 and D2 (anchor only) closed; D6 narrowed to the producer boundary (full
  closure in Phase 2); coverage on this repo = 345/345 tracked files.

### Phase 2 — Schema adapter + validation
- One versioned `graph_schema` adapter: normalizes `source_file`→`file`, `source_location`→`line`,
  and exposes typed relation kinds (`calls`, `contains`, `imports`, `imports_from`,
  `rationale_for`, `references`, `indirect_call`). All four consumers go through it.
- Impact analysis traverses `calls` only by default; `indirect_call`/`references` are reported
  separately and labeled inferred.
- `ensure_graph_for_head` validates: parseable JSON, required keys, node/edge integrity (no
  dangling endpoints), and coverage of in-scope files. Failures return an explicit state
  (§6), never success. An inventory failure or zero in-scope files is `unavailable`, never
  `current`. `SYNLYNK_SKIP_GRAPHIFY_EXTRACT=1` only suppresses rebuild: the status API reports
  the evaluated truth (so a missing graph is `unavailable`); the legacy bool API keeps returning
  True under skip as an explicit operator opt-out.
- Consumer contract test (closes D6): feed real Graphify output through each consumer
  (impact, pack, graph_cache, domaingraph) and assert nodes are found and only `calls` edges
  produce callers.
- Acceptance: D3, D4, D5, D6 closed.

### Phase 3 — Release generation manifest + atomic publication
- Build into `<store>/generations/<id>.staging/`, validate, then atomically repoint
  `<store>/current` to the completed generation. One lock covers the whole build (fingerprint,
  extraction, manifest, publish); a failed rebuild leaves the prior generation published but
  labeled `stale`. Generations are immutable and content-addressed (id includes the graph
  hash); a published generation is never deleted or rewritten.
- Release identity requires stable, committed inputs: the in-scope worktree state is
  fingerprinted before and after extraction; a change during extraction publishes nothing, and a
  dirty in-scope tree builds but is `stale` (`worktree_clean: false` in the manifest).
- Reads are hash-verified against the manifest and fail closed: once a pointer exists, a missing,
  unreadable or tampered generation is `unavailable` — never a silent fallback to the legacy path.
- A legacy mirror at `.synlynk/graphify-out/graph.json` (with a `GENERATION` marker) is a
  non-atomic, non-fatal stopgap for readers not yet on the adapter; removal is tracked.
- Manifest binds: release identity (tag or installed wheel version + commit), in-scope file
  inventory and content hashes, include/exclude rules (generated files, archives, ignored
  paths, `.synlynk` skills, third-party code, all reported), extractor/schema/config versions,
  extraction errors and unsupported inputs, coverage counts, and hashes of the graph artifacts.
- Acceptance: every answer path (impact, both packs, traversal cache, domain graph) prints the
  generation id, snapshot, coverage and status. DocGraph is an artifact of the same generation
  (hash-listed in the manifest), claimed only once it actually publishes through the shared pointer.

### Phase 4 — Reconciliation and CI
- Periodic and CI comparison of incremental refresh against a clean full rebuild; diffs fail
  the check.
- CI matrix on the supported Graphify version(s) with fixtures for add/edit/delete/rename,
  ignored files, failed extraction, and concurrent refresh.
- Deferred to a later spec: dirty-worktree generations.

## 6. Status model (shared with DocGraph/#4937)

Every generation is exactly one of: `current` (inputs match snapshot, validation passed),
`stale` (valid but snapshot differs, worktree was dirty, or rebuild failed), `partial`
(extraction errors, dangling edges, or any in-scope file neither in the graph nor empty — missing
files are listed), `unavailable` (missing, corrupt, hash mismatch, failed inventory, zero
in-scope files). `stale` and `partial` are independent flags and are both always reported; label
precedence is `unavailable` > `stale` > `partial` > `current`. **`current` requires 100% of the
declared in-scope inventory to be accounted for** (ratified by Nikhil 2026-12-01). File coverage
does not prove symbol or edge completeness. Consumers must surface the status; only `current`
may be presented without a caveat.

DocGraph (via #4937) adopts this status model, the generation manifest, and the atomic pointer
so code and document artifacts publish as one generation; its own scope/parsing rules live in
#4937.

## 7. Testing strategy
- Contract tests against real Graphify (producer boundary in Phase 1, every consumer in Phase 2) are the gating addition; mocks remain for
  speed but cannot be the only coverage at the producer boundary.
- Property: for any fixture repo, every tracked in-scope source file appears as ≥1 node or is
  listed as excluded/failed in the manifest — no silent drops.
- Negative controls per phase: stale node, corrupt graph, matching-but-wrong stamp, missing
  extractor, concurrent writers.

## 8. Risks and open questions
- Graphify version drift: schema adapter must reject unknown major schema versions rather than
  guess. Supported-version pin and upgrade procedure TBD in Phase 1.
- `indirect_call`/`references` semantics unverified — confirm before Phase 2 exposes them.
- Existing `.synlynk/graphify-out` layouts in the field need a one-time migration/cleanup.
- Phase 3 touches scan, watch, daemon, and maintainer entry points; lock design must handle
  worktrees (cf. gh:#1228 CWD-relative path bug).
- ~~Coverage threshold~~ resolved 2026-12-01: 100% of declared in-scope inventory.
- Platform: the writer lock uses POSIX `flock` (macOS/Linux); other platforms fail closed.
- Pack and traversal cache are adjacency consumers by design (all relations); only impact has
  call semantics.

## 9. Out of scope
Dirty-worktree graphs; DocGraph scope/parser redesign (#4937); a dedicated indexing service;
LLM-based semantic extraction.

## 10. Proposed stories (generated on spec approval, per Design→Plan→Build policy)
1. Phase 1 — path/import fixes + real-extractor contract tests
2. Phase 2a — schema adapter and consumer migration
3. Phase 2b — graph validation and status states in `ensure_graph_for_head`
4. Phase 3 — generation manifest and atomic publication
5. Phase 4 — reconciliation job and CI matrix
6. DocGraph adoption of generation/status model (tracked under #4937)
