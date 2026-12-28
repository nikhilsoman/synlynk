---
status: implemented
---

# Structured Receipt Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record truthful, bounded observations of receipt markers in Claude terminal results without changing job trust or release authority.

**Architecture:** A Claude adapter delegates to a bounded structured-result parser; an observe-only reconciler stores separate, immutable observations in the canonical job evidence ledger and exposes them in projections. Existing task and instruction receipt gates remain authoritative and unchanged. Historic reconciliation requires independently verified provenance.

**Tech Stack:** Python, SQLite `job_evidence`, pytest, Synlynk harness adapters and GitHub review API.

**Spec:** `docs/superpowers/specs/2026-12-04-structured-receipt-evidence-design.md` (Nikhil approved 2026-12-04).

## Global Constraints

- Observe-only, disabled by default; no changes to existing trust decisions, terminal status, merge authority or release holds.
- Never equate `final_only` with first output, `ok`, authentication, or proof of comprehension. Captured logs and prompts are writable and forgeable.
- Keep original logs untouched. Do not place log contents in errors, summaries or the ledger.
- Implement Claude parsing behind its adapter seam, not as a harness-specific branch in `jobs.py`; preserve local Aider and other adapters.
- Keep the existing first-output instruction deliberately, even though terminal-only Claude capture cannot verify it; additionally request the markers in final output.
- Do not ship new enforcement, migrate legacy consumers, or alter #5236 in this work.

## Review Focus

- Mixed stderr noise and forged or multiple result-shaped objects must never establish trusted origin or first output (Task 1).
- Truncated, multiline, oversized, erroneous or ambiguous artifacts must be `unverifiable`, not `absent` (Task 1).
- Quoted, fenced, metadata and partial markers must not become receipts; conflicting correct and incorrect digests remain restrictive (Task 1).
- Repeated and concurrent reconciliation cannot duplicate evidence or change existing job decisions (Task 2).
- Head changes, revoked or multiple reviews, and missing evidence must not produce misleading GitHub corroboration (Task 3).

### Task 1: Bounded Claude observations

**Files:** Create `synlynk/receipt_evidence.py` and `tests/test_receipt_evidence.py`; modify `synlynk/harness_adapters/claude.py`, `synlynk/dispatch.py`; test `tests/test_claude_adapter.py`, `tests/test_adapter_conformance.py`, `tests/test_jobs.py`.

**Interfaces:** `classify_claude_receipts(raw: bytes, expected_task: str, expected_instruction: str | None) -> dict` returns task classification, reason, source shape, instruction observation and parser version. The Claude adapter exposes this as a separate observation; its existing `parse_output` compatibility contract remains unchanged.

- [ ] Write parameterized tests for exact, bold, repeated, missing, wrong and conflicting 64-hex markers; expect respectively `final_only`, `final_only`, `final_only`, `absent`, `mismatch`, and `unverifiable/conflicting_markers`. Verify fences, quotations, partial hashes, prose, metadata and tool output cannot match.
- [ ] Add tests for mixed noise, forged result-shaped lines, multiple candidate objects, truncated/multiline JSON, bad schema, error terminal, invalid UTF-8, and exceeding limits. Valid one-line success envelopes only may yield `final_only`; ambiguity and unsupported input yield `unverifiable`.
- [ ] Bound total input to 8 MiB, each physical line to 8 MiB, and decoded result text to 4 MiB; inspect at most these bounds without dumping content. Streamed capture is future work: reject over-limit input rather than truncate and claim an outcome.
- [ ] Run `pytest tests/test_receipt_evidence.py -q`; confirm new cases fail, then implement the parser and Claude adapter seam with version `claude-terminal-v1`. Scan complete physical JSON lines, reject malformed candidates or interleaving, and distinguish instruction `none`, mismatch, missing and matching self-report without changing legacy status.
- [ ] Add prompt tests requiring complete task and instruction markers in Claude final result while preserving the original first-output instruction. Assert no Claude final result produces `first_observed`, including when its first line is a marker.
- [ ] Run `pytest tests/test_receipt_evidence.py tests/test_claude_adapter.py tests/test_adapter_conformance.py -q`; confirm passing. Run relevant prompt and receipt tests in `tests/test_jobs.py`.
- [ ] Commit the implementation on its task-scoped branch with the required attribution trailer.

### Task 2: Observe-only canonical evidence

**Files:** Modify `synlynk/jobs.py`, `synlynk/job_status_projection.py`, configuration at the existing capability mechanism; test `tests/test_jobs.py`, `tests/test_job_status_projection.py` and `tests/test_job_truth.py`.

**Interfaces:** `record_receipt_observation(conn, job_id: str, observation: dict, provenance: dict) -> bool` appends to `job_evidence` and returns whether inserted. Use source `receipt-observation`, attempt from the canonical job, and an event ID derived from parser version, job ID, artifact SHA-256, expected digest and canonical observation payload. Payload records those values, source shape, classification, reason and timestamp; never raw text.

- [ ] Add failing tests for disabled-by-default behavior, enabled observation, parser/storage failure, repeated and concurrent replay, unknown classifications, and projection visibility. Verify one ledger event per identical observation and no changes to legacy job state, warnings, instruction receipt, fleet matrix, adapter compatibility evidence, release holds or merge decisions.
- [ ] Implement the adapter-driven observation only when the explicit observe-only capability is enabled; use the ledger uniqueness constraint and transaction semantics. If the ledger cannot provide durable idempotence, stop for a schema proposal rather than adding another store.
- [ ] Inventory all readers of `compatibility_evidence` and test that its string `"true"` remains presence-only and cannot override observations; Claude currently does not persist a local `adapter_receipt`. Preserve legacy `ok`/`late`/`mismatch`/`absent` inputs, and never pass the new enum to `_classify_task_delivery`, whose unknown default currently passes.
- [ ] Test every new classification and an unknown value at this boundary, including `unverifiable` and conflicting markers: no value changes a gate. Future consumers must enumerate all values and fail closed, with `unverifiable` at least as restrictive as `absent` and conflicts at least as restrictive as `mismatch`.
- [ ] Run `pytest tests/test_jobs.py tests/test_job_status_projection.py tests/test_job_truth.py tests/test_adapter_conformance.py -q`; confirm passing, then commit.
- [ ] Document rollout: enable observe-only per workspace, compare old and new observations without changing decisions, disable the capability to stop new writes, and preserve already appended evidence on rollback.

### Task 3: Historical reconciliation and independent verification

**Files:** Add a read-only preview and explicit reconciliation entry point using existing Synlynk CLI patterns; extend `tests/test_receipt_evidence.py` and relevant CLI tests. Keep GitHub corroboration as separate evidence, not a task receipt.

**Interfaces:** Preview reports canonical job ID, artifact digest, expected digest, expected instruction version, classification and reason. Explicit persist rechecks all inputs and records a provenance event; a GitHub corroboration event contains repository, PR, exact head OID, review ID, actor, review state and verification time.

- [ ] Add tests with a redacted real-shape `job-fc38d6de` fixture for `final_only`, unknown first-output timing, legacy instruction `ok`, separately observed instruction self-report, and unchanged merge authority. Missing or contradictory canonical inputs prevent persistence.
- [ ] Verify GitHub approval against the exact PR head and reviewer role. Record all qualifying same-head approvals in deterministic review-ID order; record earlier-head reviews as historical regardless of state, and identify superseded changes-requested reviews. Idempotence must not depend on GitHub response order. Missing, revoked, contradictory or unverified evidence reports unknown and cannot create approval.
- [ ] Add tests for head changes between preview and persist, missing artifact or expected version, storage failure, repeated replay and concurrent persistence. Never alter the historical log or fabricate instruction evidence.
- [ ] Run focused tests plus release integration checks: `pytest tests/test_receipt_evidence.py tests/test_release.py tests/test_release_candidate.py tests/test_release_sop.py tests/test_rollback.py tests/test_tpm_sweep.py -q`. Confirm no release is created and holds remain in force; commit.
- [ ] After independent review and deployment of the observe-only capability, preview `job-fc38d6de`; verify job, log digest, task digest, instruction version, QA review and exact #5723 head before any explicit reconciliation. Report results to QA; only the authorized reviewer may evaluate current policy and merge. Stop on contradictory evidence.
