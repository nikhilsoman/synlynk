# Structured task receipt evidence — design amendment

**Date:** 2026-12-04

**Status:** Draft for review and Nikhil's signoff; no implementation or merge authorization is implied.

**Tracking:** #4327 (instruction/receipt closed loop); related #720, #5236 and #5723. This is a bounded amendment to the earlier receipt protocol: it replaces that draft's exclusion of structured output, without changing the requirement that evidence of a final response is not evidence of first-output timing.

## Intent

Make Synlynk's provenance truthful when a harness emits a structured final response. Users should be able to distinguish a verified first-output receipt, a digest self-reported in a final response, and no usable evidence, while the workspace retains separate evidence for instructions, GitHub review, job completion, and merge authority. This supports Synlynk's positioning around accountable workspace roles, harness independence and verifiable provenance; no harness, model or exit code alone establishes that an agent followed instructions or performed correct work.

## Evidence and scope

- QA job `job-fc38d6de` reviewed PR #5723. Its captured Claude JSON result contains the exact task digest and `SYNLYNK_INSTRUCTION_VERSION: 0.23.0-dev` in its final `result` text. The task digest appears in Markdown at the end, after substantive review text.
- Current `_check_instruction_receipt` finds the expected instruction marker within raw JSON. Current `_check_task_receipt` uses physical `splitlines()` and finds no standalone line in the JSON-encoded result, returning `absent`. Independent GitHub evidence shows a QA approval on the reviewed head. These observations do not prove whether a first-output receipt was emitted but not captured.
- The earlier `2026-08-07-receipt-protocol-design.md` says a literal first output can be classified `ok`, treats later text differently, and excludes structured JSON. Its file is labelled Draft; deployed behavior must be inspected directly. This amendment does not retroactively assert signoff on that historical file.
- #5236 records that a warning about an untrusted instruction receipt did not prevent a direct `gh pr merge`. This amendment does not claim to repair or enforce that merge path; the separate enforcement work must be designed and verified independently.

## Evidence contract

Treat captured artifacts as untrusted data and keep their original bytes available for audit. The classification is about an observed marker, not agent comprehension, first-action order, identity, or correctness.

| Evidence | Classification | What it establishes |
| --- | --- | --- |
| An exact task marker is the first nonempty line in a captured, ordered plain-text output stream whose capture covers the start of the job | `first_observed` | The first captured output line matched the expected digest; it does not prove model understanding or precede unseen side effects. |
| An exact task marker appears later in a captured, ordered output stream that covers the start | `late_observed` | The marker was observed after other captured output; it is not a first-output receipt. |
| An exact task digest appears in the authenticated-by-harness *shape* of a terminal JSON result's designated assistant-result text, where earlier output is unavailable | `final_only` | The final captured result self-reported that digest. First-output timing is unknown. JSON shape is not cryptographic authentication or independent proof of receipt. |
| No usable matching marker in a complete, successfully parsed supported artifact | `absent` | The captured supported artifact contains no usable matching marker; earlier uncaptured output remains unknown. |
| A receipt-position marker carries a different digest | `mismatch` | The observed marker does not match this task; never treat it as a match. |
| Malformed, truncated, oversized, unsupported, conflicting or incomplete evidence; unknown capture semantics | `unverifiable` | Evidence cannot establish an outcome. Preserve the raw artifact and reason; do not infer `absent` or `first_observed`. |

An explicit `none` instruction receipt and a wrong instruction version remain distinct from a missing marker. Instruction receipts are a separate dimension: an expected-version marker in the final result is a harness self-report, not independent proof that the file was read. The current raw-log regex `ok` is a legacy status: separately report whether the marker is corroborated in the designated assistant-result field, since the raw regex can also match metadata or echoed content. Do not silently replace that status or treat corroboration as stronger trust. Do not let task evidence confer instruction trust, or vice versa. Preserve existing stricter instruction-receipt gates and explicit-waiver semantics until independently redesigned.

### Structured output parsing

Initially support the observed Claude terminal JSON envelope only, with a documented, versioned adapter and bounded input. Accept a single complete JSON object with `type: result`, a successful terminal shape (`subtype: success`, `is_error: false`), and a string `result` field; use only that field as assistant final-result text. Ignore metadata, tool inputs/outputs, prompt echoes, error objects and arbitrary nested fields as receipt sources. Unknown formats or schema changes are `unverifiable`, not matches. Do not interpret a final result's first line as the job's first output; it is still `final_only`.

Within the designated result text, match only a complete line consisting of the marker and exact expected 64-hex task digest, with optional surrounding whitespace or a single matched pair of Markdown bold delimiters. Do not accept substrings, partial hashes, code blocks, quoted examples, links, multiple conflicting values or an attacker-controlled field. Bound the total log and field sizes; a limit violation is `unverifiable` and must not expose log contents in summaries. Specify exact limits and streaming handling in the implementation plan. Repeated identical values may be reported as duplicates but must not upgrade timing confidence.

For ordered text or stream events, classify first/late only when an adapter has independently documented and tested that it captures ordered output from process start and identifies actual assistant output rather than prompts, tool data or echoed user input. A final-only or unproven stream must never yield `first_observed`. Preserve the existing local Aider adapter behavior unless separately proven equivalent; do not apply Claude parsing to other harnesses by guessing their formats.

## Compatibility and reconciliation

- Keep the existing job status and receipt trust behavior unchanged in the first implementation. Add an explicit evidence classification and source/timing metadata; do not map `final_only` to existing `ok`, silently clear a warning, auto-finalize a job, or authorize a merge. Existing consumers must continue to distinguish `late`, `mismatch` and `absent` until their mapping is intentionally migrated.
- A read-only preview may parse a historical artifact, but a persisted reconciliation must be idempotent and append a new provenance record with parser version, job ID, original artifact digest, expected task digest, source shape, classification, timestamp and reason. Never alter the raw log or fabricate an instruction receipt. Identify and update the canonical job-truth integration point; avoid adding a competing terminal writer.
- Before reconciling `job-fc38d6de`, verify the exact job ID, original log digest, task digest and expected instruction version against its canonical record. The expected observation is `final_only` task evidence and an `ok` instruction marker under the current parser; first-output timing stays unknown. Independently verify the QA approval and exact PR head through GitHub. If any evidence is missing or contradictory, report unknown and stop.
- The existing GitHub review, green CI, and an `ok` instruction marker are separate facts; none makes `final_only` first-output evidence. The authorized QA reviewer must evaluate current merge policy and the user's agreed evidence condition after reconciliation. This amendment grants no waiver and no direct merge permission.
- Roll out behind an explicit observe-only capability; compare old and new classifications without mutating trust decisions. Define safe migration and rollback in the plan; unexpected observations remain visible and fail closed where existing policy requires.

## Tests and acceptance

1. Golden real-shape fixtures for a Claude success result with exact final marker, Markdown bold marker, missing marker, wrong digest and multi-line result; classify matching final evidence as `final_only`, never `first_observed`.
2. Malformed, truncated, oversized, error and unsupported envelopes; conflicting markers; duplicate matches; prompt/tool/metadata echoes; marker embedded in prose, quotation, code fences or arbitrary fields; parser must not upgrade trust or crash.
3. Ordered text first/late tests, including actual capture-start provenance; unknown or final-only order cannot become first. Existing Aider and non-Claude adapter fixtures remain unchanged.
4. Verify instruction receipt parsing, expected-version mismatch and `none` remain separate, and cannot be upgraded by a task marker or GitHub approval.
5. Replay `job-fc38d6de` through a redacted fixture and verify the exact `final_only` result with unknown first-output timing, independently verified PR association, idempotent append-only reconciliation and unchanged merge authority.
6. Exercise the normal task/dispatch reconciliation, summaries and existing release holds; failures in parsing, storage or GitHub verification must not create a successful outcome or cause a release. Test against bounded input, concurrency and repeated replay.

## Decisions and boundaries

The user selected a fresh QA review plus a receipt-capture fix, and asked to keep enforcement as a separate workstream. This document proposes the precise evidence contract and implementation boundary for signoff; it does not authorize publishing a release, directly modifying historic job logs, weakening any gate, or silently merging #5723.

**Decision needed for #5723:** Does Nikhil accept a `final_only` task self-report alongside the independently verified QA review, matching instruction self-report, current policy and green CI for this particular PR, or require first-output evidence? A first-output receipt cannot be reconstructed from the terminal-only log. This is separate from how `final_only` participates in future unattended merge policy, which remains a #5236 design decision; any applicable waiver must be explicit and reviewable.
