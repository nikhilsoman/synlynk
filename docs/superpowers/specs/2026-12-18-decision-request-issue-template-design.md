# Decision-request issues: template, controls and workflow

Status: Proposed, pending owner review (assigned to nikhilsoman)
Related: #6011 (first ticket written in this format), `synlynk/tpm_sweep.py` (`process_proposal_comments`), `.github/ISSUE_TEMPLATE/`, `.github/workflows/intake.yml`, `synlynk decide --record`.

## 1. Problem

Owner feedback on 2026-12-18: decisions that need the owner are hard to answer on GitHub.

1. The ticket does not carry the question; the owner must read linked PRs and comments for context.
2. The options are not listed, so the owner reconstructs them.
3. There is no quick way to act (no `/commands`).
4. There are no interactive controls or pros/cons summary like the CLI's option picker.

Today a decision request is free text written by the agent. Nothing validates that it contains a question, options or a recommendation, and nothing reads the answer except an agent on its next tick.

## 2. What GitHub can and cannot do

| Capability | Native | Used here |
| --- | --- | --- |
| Task-list checkboxes in an issue body (clickable by anyone with write access, edit the body) | Yes | Option selection |
| Radio buttons | No | Emulated: workflow enforces one tick |
| Issue forms (dropdown, checkboxes, required fields) | Yes, at creation only; submitted values are static text afterwards | Structured creation by humans |
| Slash commands in comments | No; needs a workflow on `issue_comment` | `/decide`, `/hold`, `/revise` |
| Labels, assignees, Projects single-select field | Yes | State: `decision-needed`, `decided`, `held` |
| Reactions | Yes | Not used for decisions (ambiguous) |

## 3. Design

### 3.1 Body format (the contract)

Every decision request has these sections in this order. The agent-side renderer (3.3) produces them; the issue form (3.2) produces the same layout for humans.

```
## Decision needed: <question, one line>

**Blocked:** <what cannot proceed, with links>
**My recommendation:** Option <n>. <one sentence why>
**Deadline / default:** <date, or "none">; if no answer by then the recommended option is auto-selected (no deadline means the request stays blocked)

### Choose one (tick exactly one box)
- [ ] **1. <option title>** (recommended)
  - Pros: ...
  - Cons: ...
- [ ] **2. <option title>**
  - Pros: ...
  - Cons: ...
- [ ] **Other / hold** (add a comment)

### What happens after you decide
<one line per option: the action taken, who takes it, which PR or command>

<!-- decision-request:v1 id=<uuid> options=3 -->
```

The trailing HTML comment is the machine marker. The workflow acts only on issues that carry it and the `decision-needed` label.

### 3.2 Issue form for human-created requests

`.github/ISSUE_TEMPLATE/decision_request.yml`: required `question`, `blocked_by`, `recommendation`; `options` as a textarea with one option per block (title line, `Pros:`, `Cons:`); optional `deadline`. On creation, a workflow step rewrites the body into the 3.1 layout (forms render as headings plus text, not checkboxes) and applies the label `decision-needed`.

### 3.3 Agent-side creation

A new helper `synlynk decision-request create --question ... --blocked-by ... --option "title|pros|cons" [--recommend N] [--deadline D]` renders 3.1, files the issue with `decision-needed` and assignee, and records `(issue, id, options)` in `state.db` (`decision_requests` table). Agents must use it instead of free-text tickets for any owner decision.

### 3.4 Answering: three equivalent ways

1. Tick one checkbox in the issue body.
2. Comment `/decide <n>` (also `/decide hold`).
3. Comment `/revise <text>` to change the options or ask a question; the request stays open.

Authorization (owner decision 2026-12-18): any collaborator with write access on the repository may decide. The workflow records who decided in the confirmation comment, and an owner `/reopen` can supersede any decision. Comments by users without write access get a one-line reply and no effect. This is stricter than `process_proposal_comments`, which today accepts any commenter and treats "lgtm" anywhere in a line as approval; the new parser matches only a command at line start and does not reuse the "lgtm" rule.

### 3.5 Workflow: `.github/workflows/decision-request.yml`

Triggers: `issues: edited`, `issue_comment: created`. Job conditions: issue has `decision-needed` and the marker.

1. **Parse.** From the body, collect ticked options. From a new comment, parse `/decide`, `/hold`, `/revise`.
2. **Authorize.** Reject actors without write access (3.4).
3. **Single-select.** If two or more boxes are ticked, untick all but the most recently ticked (compare body edit history via the `changes` payload), comment once ("one option only, kept <n>"), and wait.
4. **Confirm.** Comment: `Recorded: Option <n> (<title>) by @user at <time>. Next: <action line from the body>.` Swap the label to `decided` and add `decided:<n>`. If the comment is `/decide` without a ticked box, tick the matching box so the body shows the choice.
5. **Hand off.** Dispatch the decision to synlynk through a repository_dispatch or a state-db poll (see 3.6); the workflow itself never edits code or merges.
6. **Idempotence.** A second decision on a `decided` issue is ignored unless the owner comments `/reopen`, which clears the label and allows a new choice (recorded as a supersession in the audit trail).

### 3.6 Recording the decision in synlynk

The workflow cannot write the local `state.db` (it lives on the owner's host). So the workflow only (a) updates the issue and (b) leaves the durable record in the issue itself: labels, confirmation comment and the machine marker. The agent tick runs `synlynk decision-request sync`, which reads decided issues via the GitHub API, writes `decision_requests.answer`, `answered_by`, `answered_at`, and calls `synlynk decide --record` when the option names a decision to record. Result: GitHub is the owner-facing surface, `state.db` stays authority, and nothing depends on a long-running listener.

## 4. Safety and invariants

1. A decision request never executes the chosen action; it records the choice and unblocks the agent, which still passes every normal gate (review, `pr check`, `check-merge`). No convenience exceptions.
2. Only authorized actors can decide; the workflow validates the actor and does not trust the checkbox author field alone (it reads `sender`).
3. Marker and label are both required; editing the body to remove the marker disables the workflow and is visible in history.
4. Untrusted text (option titles, comments) is never interpolated into shell; the workflow passes it via environment variables and uses the REST API only.
5. Workflow permissions: `issues: write`, `contents: read`. No secrets.

## 5. Out of scope

- Real radio buttons or a custom UI (a Vizor view over `decision_requests` is a later option).
- Multi-owner voting and quorum.
- Replacing PR review approvals; those stay on GitHub reviews.
- Changing `process_proposal_comments` for release proposals (a follow-up should apply the same author check and drop the substring "lgtm" rule; filed as a separate story).

## 6. Proposed stories

| Story | Footprint | Depends on |
| --- | --- | --- |
| D1. Body renderer and parser (`synlynk/decision_request.py`), marker v1, tests | `synlynk/decision_request.py`, `tests/` | none |
| D2. `synlynk decision-request create/sync`, `decision_requests` table and migration | `synlynk/decision_request.py`, `synlynk/cli*.py`, `synlynk/migrations/`, tests | D1 |
| D3. Issue form `decision_request.yml` and labels | `.github/ISSUE_TEMPLATE/`, label setup script | D1 |
| D4. Workflow `decision-request.yml` (parse, authorize, single-select, confirm) | `.github/workflows/`, `scripts/decision_request_action.py`, tests | D1 |
| D5. Author check and "lgtm" tightening for release-proposal comments | `synlynk/tpm_sweep.py`, tests | none |
| D6. Agent rule: use `decision-request create` for owner decisions; update harness instructions | `CLAUDE.md` source templates | D2 |

No stories are created or dispatched until this proposal is approved.

## 7. Owner decisions (2026-12-18, ticked on PR #6012)

1. **Who may decide:** any collaborator with write access (changed from the proposed assignee/owner-only). Mitigation: the confirmation comment names the decider, and `/reopen` by the owner supersedes.
2. **Deadline default:** auto-take the recommended option when the deadline passes with no answer (changed from "stay blocked"). Requires a visible deadline on the ticket, one reminder 24 h before it, and a confirmation comment stating "auto-selected, no owner answer". Requests with no deadline stay blocked.
3. **Single-select:** auto-untick extras and warn.
4. **Existing requests:** convert in one pass (done 2026-12-18 for nine tickets).
5. **Release placement:** next patch; D5 (author check and "lgtm" tightening) as a standalone fix.
