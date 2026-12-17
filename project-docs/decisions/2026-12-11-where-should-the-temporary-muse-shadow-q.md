<!-- generated - source of truth is state.db -->
---
decision_id: dec-d834a69e
topic: "Where should the temporary Muse shadow-qualification guard live: resolver code, policy data, the native synlynk skill, or GitHub-side controls? Re-decide the approach taken in PR #5826 in light of two owner constraints.

OWNER CONSTRAINTS (settled, do not reopen):
1. The Muse qualification gate is TEMPORARY. Muse (Meta harness) is at par with other harnesses for implement, test and GitHub-write work, but its review and merge outputs are shadow/advisory only until it qualifies: at least 10 shadow reviews over at least 5 distinct PRs, at least 90% verdict agreement with binding reviewers, zero false approvals, median cost at most $3 per review. The guard must not burden the rest of the architecture, and its removal when Muse qualifies should be a one-line or one-key change, not a refactor.
2. synlynk is moving to a native-skill model for harness-to-synlynk interaction (approved 2026-11-18, updated 2026-12-09): ceremonies forked into skills/synlynk/, a `dispatching-work` skill owning the GOVERNS preflight and routing rules, thin generated pointers in CLAUDE.md/AGENTS.md/GEMINI.md, Stage 0 shells out to the installed CLI, no new runtime. Routing and procedure rules can therefore live in a skill that every harness session loads.

FACTS ABOUT THE CURRENT SYSTEM:
- Muse has CAP_GH_WRITE true and CAP_REVIEW false. An explicit task_type of review, pr_review or pr_merge already requires CAP_REVIEW, so Muse cannot be selected for those. Muse is also excluded from local-pilot reviewer selection, and policy.json's review task_allocation fallback list omits it. Muse shadow reviews run through a dedicated advisory path (stacked PR #5831) and never post as binding.
- The open problem: a free-text task with no explicit task_type (for example "merge PR 5826", "sign off on PR 5826") used to resolve to Muse because Muse has CAP_GH_WRITE. PR #5826 closes this with a text classifier in capability_probe.py: roughly 60 lines of regex (AUTHORITY_ACTION_RE) plus a moved REVIEW_TASK_RE, a shared detector with dispatch, and about 200 tests including a generated oracle corpus. It is lexical, English-only, and fails closed on ambiguous words.
- Evidence it is the wrong shape: FIVE independent reviews (four Grok, one Codex) each returned REQUEST_CHANGES with new bypass phrasings (the latest: "green-light", "rubber-stamp", "sign off on", "promote this branch to main", "has my approval", "record an approval on"). It also wrongly excludes ordinary tasks ("implement the feature as approved", "the customer approved this copy", "parse the --approve flag"). The fifth reviewer advised moving to structural enforcement and said widening the regex repeats the same defect. Its pitch was a harness-keyed block in the gh shim, which would be permanent machinery for a temporary measure.
- Authority today: merge_authority in policy.json is keyed on ROLE (can_merge: ["qa"]) and is checked procedurally by `synlynk policy check-merge --role` before `gh pr merge`. It is not enforced by GitHub. The role GitHub Apps request contents:write and pull_requests:write; I found no per-role permission difference, so a role token is not itself a structural barrier (correct me if you know otherwise). GitHub branch protection requires a non-author approving review and green CI. The same exposure (a non-qa harness approving or merging if told to) already exists for every harness today, not only Muse.
- Who dispatches: tasks come from the trusted PM/home session, or from auto-routing (agent=auto), which round-robins across the eligible set below a 5-sample floor per harness and task type. So the realistic risk is auto-routing or an untyped task landing a merge or approve on Muse by accident, not an adversary.
- Cost of change: the #5826 text gate is already built, tested and CI-green (9 of 9). Ripping it out costs rework and one more review cycle; keeping it costs permanent regex machinery in capability_probe and dispatch plus continuing false positives, for a measure that is meant to disappear.

OPTIONS:
A. Keep the text gate as is, merge #5826, ticket the structural fix later (the gap is already filed as gh:#5837).
B. Delete the text gate. Keep only the explicit-task_type guard (already present). Put the rule in the native `dispatching-work` skill: merge, approve and review dispatches must always pass an explicit --task-type (pr_merge, review, pr_review); never leave them as free text. Optionally have the dispatcher reject or warn on untyped tasks whose text mentions merge/approve. GitHub branch protection and `policy check-merge` remain the real controls.
C. Data-driven shadow list: add one policy.json key (for example shadow_only_harnesses: ["muse"]) consulted in ONE place in the resolver, excluding listed harnesses from every candidate set for review/merge task types, plus the skill rule from B. Qualification means deleting the key. No regex.
D. Effect-layer enforcement: make the gh shim refuse review/approve/merge commands for Muse jobs, and add harness identity to merge authority (the fifth reviewer's recommendation).
E. Procedure only: no code guard at all beyond CAP_REVIEW false; the skill and the PM session carry the rule, and the shadow-review path is the only supported way Muse reviews anything.

QUESTION: Which option (or combination) do you recommend, and why? Say exactly what to DELETE from the #5826 gate, what to KEEP, what goes into the native `dispatching-work` skill versus code versus policy data, what residual risk you accept (be explicit about auto-routing of untyped tasks), and what the removal mechanic is when Muse qualifies. If you think the existing text gate should stay as defense in depth, say why that is worth its permanent cost. Do not invent votes for harnesses that did not sit.

Answer in 250-450 words. End with a paragraph that starts with "Decision:" naming the option letter(s), the deletions, the keeps, and the skill rule."
date: 2026-12-11
panel: [claude, codex, grok]
status: approved
---

## Topic
Where should the temporary Muse shadow-qualification guard live: resolver code, policy data, the native synlynk skill, or GitHub-side controls? Re-decide the approach taken in PR #5826 in light of two owner constraints.

OWNER CONSTRAINTS (settled, do not reopen):
1. The Muse qualification gate is TEMPORARY. Muse (Meta harness) is at par with other harnesses for implement, test and GitHub-write work, but its review and merge outputs are shadow/advisory only until it qualifies: at least 10 shadow reviews over at least 5 distinct PRs, at least 90% verdict agreement with binding reviewers, zero false approvals, median cost at most $3 per review. The guard must not burden the rest of the architecture, and its removal when Muse qualifies should be a one-line or one-key change, not a refactor.
2. synlynk is moving to a native-skill model for harness-to-synlynk interaction (approved 2026-11-18, updated 2026-12-09): ceremonies forked into skills/synlynk/, a `dispatching-work` skill owning the GOVERNS preflight and routing rules, thin generated pointers in CLAUDE.md/AGENTS.md/GEMINI.md, Stage 0 shells out to the installed CLI, no new runtime. Routing and procedure rules can therefore live in a skill that every harness session loads.

FACTS ABOUT THE CURRENT SYSTEM:
- Muse has CAP_GH_WRITE true and CAP_REVIEW false. An explicit task_type of review, pr_review or pr_merge already requires CAP_REVIEW, so Muse cannot be selected for those. Muse is also excluded from local-pilot reviewer selection, and policy.json's review task_allocation fallback list omits it. Muse shadow reviews run through a dedicated advisory path (stacked PR #5831) and never post as binding.
- The open problem: a free-text task with no explicit task_type (for example "merge PR 5826", "sign off on PR 5826") used to resolve to Muse because Muse has CAP_GH_WRITE. PR #5826 closes this with a text classifier in capability_probe.py: roughly 60 lines of regex (AUTHORITY_ACTION_RE) plus a moved REVIEW_TASK_RE, a shared detector with dispatch, and about 200 tests including a generated oracle corpus. It is lexical, English-only, and fails closed on ambiguous words.
- Evidence it is the wrong shape: FIVE independent reviews (four Grok, one Codex) each returned REQUEST_CHANGES with new bypass phrasings (the latest: "green-light", "rubber-stamp", "sign off on", "promote this branch to main", "has my approval", "record an approval on"). It also wrongly excludes ordinary tasks ("implement the feature as approved", "the customer approved this copy", "parse the --approve flag"). The fifth reviewer advised moving to structural enforcement and said widening the regex repeats the same defect. Its pitch was a harness-keyed block in the gh shim, which would be permanent machinery for a temporary measure.
- Authority today: merge_authority in policy.json is keyed on ROLE (can_merge: ["qa"]) and is checked procedurally by `synlynk policy check-merge --role` before `gh pr merge`. It is not enforced by GitHub. The role GitHub Apps request contents:write and pull_requests:write; I found no per-role permission difference, so a role token is not itself a structural barrier (correct me if you know otherwise). GitHub branch protection requires a non-author approving review and green CI. The same exposure (a non-qa harness approving or merging if told to) already exists for every harness today, not only Muse.
- Who dispatches: tasks come from the trusted PM/home session, or from auto-routing (agent=auto), which round-robins across the eligible set below a 5-sample floor per harness and task type. So the realistic risk is auto-routing or an untyped task landing a merge or approve on Muse by accident, not an adversary.
- Cost of change: the #5826 text gate is already built, tested and CI-green (9 of 9). Ripping it out costs rework and one more review cycle; keeping it costs permanent regex machinery in capability_probe and dispatch plus continuing false positives, for a measure that is meant to disappear.

OPTIONS:
A. Keep the text gate as is, merge #5826, ticket the structural fix later (the gap is already filed as gh:#5837).
B. Delete the text gate. Keep only the explicit-task_type guard (already present). Put the rule in the native `dispatching-work` skill: merge, approve and review dispatches must always pass an explicit --task-type (pr_merge, review, pr_review); never leave them as free text. Optionally have the dispatcher reject or warn on untyped tasks whose text mentions merge/approve. GitHub branch protection and `policy check-merge` remain the real controls.
C. Data-driven shadow list: add one policy.json key (for example shadow_only_harnesses: ["muse"]) consulted in ONE place in the resolver, excluding listed harnesses from every candidate set for review/merge task types, plus the skill rule from B. Qualification means deleting the key. No regex.
D. Effect-layer enforcement: make the gh shim refuse review/approve/merge commands for Muse jobs, and add harness identity to merge authority (the fifth reviewer's recommendation).
E. Procedure only: no code guard at all beyond CAP_REVIEW false; the skill and the PM session carry the rule, and the shadow-review path is the only supported way Muse reviews anything.

QUESTION: Which option (or combination) do you recommend, and why? Say exactly what to DELETE from the #5826 gate, what to KEEP, what goes into the native `dispatching-work` skill versus code versus policy data, what residual risk you accept (be explicit about auto-routing of untyped tasks), and what the removal mechanic is when Muse qualifies. If you think the existing text gate should stay as defense in depth, say why that is worth its permanent cost. Do not invent votes for harnesses that did not sit.

Answer in 250-450 words. End with a paragraph that starts with "Decision:" naming the option letter(s), the deletions, the keeps, and the skill rule.

## Panel Inputs

### claude
[model=sonnet; version=2.1.337 (Claude Code)]

**Recommendation: C plus the skill rule from B, with a small dispatcher warning. Delete the regex gate.**

**Why the text gate should go.** Five independent reviews each found a new bypass. Each fix widens a lexical English classifier, and that classifier already excludes ordinary tasks such as "parse the --approve flag". The permanent cost is paid by every dispatch, for a measure that is meant to disappear. I would not keep it as defense in depth. A guard that false-positives on normal work and still gets bypassed teaches people to word tasks around it. It also gets copied into places it doesn't belong. The sunk cost of #5826 is real, but one more review cycle is cheaper than a permanent regex.

**Why C over B alone.** The rule is "Muse must not be the reviewer or merger while it is shadow-only". That is a property of the harness, so it belongs in data. One key, `shadow_only_harnesses: ["muse"]`, is read in one resolver function. That function removes listed harnesses from every candidate set when the task type is review, pr_review or pr_merge. It is structural, not lexical. It also supersedes the scattered special cases: the local-pilot exclusion and the fallback-list omission.

**Why not D.** Harness-keyed shim machinery is permanent infrastructure for a temporary rule. I also haven't confirmed that role tokens differ in permission. If they don't, the shim only guards one path.

**Why not E alone.** It leaves round-robin below the 5-sample floor with no backstop. That is the actual accident path.

**Delete:**
- `AUTHORITY_ACTION_RE`
- the moved `REVIEW_TASK_RE`
- the dispatch detector
- the oracle corpus and about 200 tests

**Keep:**
- the CAP_REVIEW false flag
- the explicit-task_type requirement
- `policy check-merge`
- branch protection
- the #5831 shadow-review path

**Add:**
- the policy key and its single resolver check, with 3–4 tests
- a dispatcher check that does not parse text: when agent=auto and task_type is absent, resolve candidates excluding shadow-only harnesses. That is cheap and makes untyped tasks safe by default. If that is too invasive, warn only.

**Skill (`dispatching-work`):** merge, approve and review dispatches must pass an explicit `--task-type` (pr_merge, review, pr_review). Never leave them as free text. Shadow reviews go only through the advisory path.

**Residual risk accepted:**
- An untyped free-text task that is pinned directly with `--agent muse` can still reach Muse. That is a deliberate pin by the trusted PM session.
- An untyped task under agent=auto can reach Muse only if the dispatcher check isn't built. If it is built, Muse is excluded from auto-routing for untyped tasks.
- Any harness can approve or merge if told to. That exposure exists today and is not specific to Muse.

**Removal mechanic:** delete `"muse"` from `shadow_only_harnesses` and set CAP_REVIEW true once the qualification bar is met. That is one key and one flag. The skill rule can stay, because it is good practice anyway.

Decision: Option C, with B's skill rule and the untyped-task exclusion under auto-routing. Delete the regex gate from #5826, which means `AUTHORITY_ACTION_RE`, the moved `REVIEW_TASK_RE`, the shared dispatch detector, and the oracle corpus and tests. Keep CAP_REVIEW false, the explicit task_type guard, `check-merge`, branch protection and the #5831 shadow path. Add `shadow_only_harnesses` to policy.json, consulted in one resolver function. The skill rule is that merge, approve and review dispatches must always carry an explicit `--task-type`.

### codex
[model=default; version=codex-cli 0.174.0]

I recommend **B**, relying on the existing explicit task-type capability check and putting the dispatch discipline in the native skill. The supplied facts describe a trusted-dispatch problem, not a Muse-specific adversarial threat. A lexical classifier cannot reliably infer authority from arbitrary English, and its false positives burden ordinary implementation work. Nine green CI checks do not resolve that design problem.

Delete #5826’s `AUTHORITY_ACTION_RE`, the new shared text-based authority detector and its wiring in the resolver and dispatch, and the generated oracle corpus and tests specific to that classifier. Undo the move of `REVIEW_TASK_RE` if it serves only that detector; preserve any pre-existing uses and tests. Keep the existing explicit `review`, `pr_review`, and `pr_merge` capability checks, `CAP_REVIEW=false` for Muse, the local-pilot exclusion, the review allocation fallback, and the dedicated advisory shadow-review path.

The native `dispatching-work` skill should require the dispatcher to assign an explicit task type to every review, approval, sign-off, or merge dispatch, including auto-routed work; it should direct Muse review requests to the advisory path. No Muse-specific policy key is needed: option C duplicates the existing capability guard and still cannot classify an untyped task. I would also omit an optional keyword warning, which reintroduces the classifier’s ambiguity.

The accepted residual risk is explicit: **an untyped authority task can still auto-route to Muse**, and the skill is procedural, not a technical barrier. Branch protection may block a merge until its conditions are met, but it does not prevent an improperly authorized approval or merge once they are met; `policy check-merge` likewise depends on being run. This is a shared authority-control gap across harnesses. Track it in #5837 as a general control problem, rather than adding a temporary Muse-specific shim.

When Muse qualifies against all stated thresholds, set `CAP_REVIEW` to true in one change, then remove any temporary selection exclusions that are not already derived from that capability. Those separate exclusions mean qualification is **not currently guaranteed to be a one-line change**; consolidate them around the capability before claiming it is.

Decision: **B**. Delete #5826’s text gate and its dedicated tests; keep the explicit capability guards and advisory path. Require explicit task types for authority dispatches in `dispatching-work`, and consolidate Muse’s temporary exclusions so qualification requires one capability change.

### grok
[model=default; version=grok 1.0.92 (b06756fd6256) [stable]]

The decision turns on whether the untyped-task hole can be closed with one policy key. I'll check how candidates are chosen today so the recommendation matches the resolver, not the regex.

The #5826 prose gate should not merge. Five review rounds each found new bypasses, and the same classifier blocks ordinary work ("implement the feature as approved", "parse the --approve flag"). Widening the regex repeats that defect. Deleting a shared detector, about 60 lines of patterns, and an oracle corpus is a refactor. Qualification is supposed to be one key.

Explicit task types already do the structural half. `review`, `pr_review`, and `pr_merge` require `CAP_REVIEW`. Muse has `CAP_REVIEW` false, is out of local-pilot reviewer selection, is absent from the review `task_allocation` fallback, and its shadow reviews stay on the advisory path. I have no evidence that role App tokens differ by permission, so a Muse token is not a GitHub-side barrier. Branch protection (non-author approval and green CI) and `synlynk policy check-merge --role` remain the real controls, and they apply to every harness.

The open hole is untyped text. Auto-routing (`agent=auto`) round-robins below the 5-sample floor and can pick a `CAP_GH_WRITE` harness. A skill rule does not bind that router. A gh-shim refusal would be permanent command parsing for a temporary qualification, and it special-cases an accident any GH-write harness can already commit.

Put one key in `policy.json`: `shadow_only_harnesses: ["muse"]`. In the one place that builds the candidate set, drop listed harnesses when `task_type` is absent, before GH-write selection and before auto round-robin. Typed implement, test, and GH-write work can still select Muse. No English classifier, and no prose warning in the dispatcher.

The `dispatching-work` skill carries a permanent ceremony rule for every harness: a merge, approve, or review dispatch always passes `--task-type` of `pr_merge`, `review`, or `pr_review`. That rule stays after Muse qualifies. It does not name Muse.

Residual risk I accept: a typed non-authority task whose prose says "merge" or "approve" can still land on Muse, including by auto-routing inside that task type. The same instruction can land on any GH-write harness today. Untyped "merge PR 5826" cannot select Muse while the key is set. A session that omits `--task-type` is covered by that exclusion. Naming Muse with an explicit eligible task type still runs it.

Removal is clearing `shadow_only_harnesses`. The empty-list check stays and does nothing. Binding review later is the existing `CAP_REVIEW` flag, separate from this temporary exclusion.

Delete from #5826: `AUTHORITY_ACTION_RE`, the shared free-text detector, the moved prose `REVIEW_TASK_RE` used only by that detector, and the oracle corpus and phrasing tests. Keep `CAP_REVIEW` false, the explicit task-type capability check, the local-pilot and review-fallback exclusions, the advisory shadow path, `policy check-merge`, and branch protection.

Decision: B+C. Delete the #5826 prose classifier, shared detector, and oracle tests. Keep the explicit `CAP_REVIEW` task-type guard and the existing review exclusions. Add `shadow_only_harnesses` and one resolver skip for untyped tasks. The skill rule requires an explicit authority `--task-type` on every merge, approve, and review dispatch, and it outlives the key.

## Synthesis
Three harnesses sat: claude, codex and grok. I'm not inventing votes for any others.

**What they agree on**

All three say to delete the #5826 text gate. They give the same reasons:
- Five reviews each found a new bypass.
- The classifier wrongly blocks ordinary tasks such as "parse the --approve flag".
- A permanent regex is the wrong cost for a temporary measure.

All three also keep the same controls:
- `CAP_REVIEW` false for Muse
- the explicit `task_type` guard
- the #5831 advisory shadow path
- `policy check-merge`
- branch protection

All three put one rule in the `dispatching-work` skill: merge, approve and review dispatches must always pass an explicit `--task-type`.

**Where they split**

- **Codex** wants B alone. Its view is that a `shadow_only_harnesses` key duplicates the capability guard and still can't classify an untyped task. It accepts that an untyped task under auto-routing can still reach Muse.
- **Claude and Grok** want C added. Their view is that one structural key closes the accident path without any text parsing.

I side with Claude and Grok on C. Codex's own caveat shows why. Below the 5-sample floor, auto-routing round-robins and can pick Muse for an untyped task. A skill rule doesn't bind that router, so only code does.

Two Codex points are worth adopting:
- Muse's temporary exclusions are scattered: the local-pilot reviewer exclusion and the fallback-list omission. Qualification is not yet a one-line change until they are consolidated.
- A keyword warning in the dispatcher brings the classifier back, so leave it out.

Grok's design also avoids a problem in Claude's. Claude suggested excluding shadow-only harnesses from every review/merge candidate set, which is redundant with `CAP_REVIEW`. Grok keys the exclusion on the task type being absent, and that is the real hole. Typed implement, test and GitHub-write work can still select Muse.

**Residual risk accepted**

- An untyped task can no longer auto-route to Muse while the key is set.
- A typed non-authority task whose prose says "merge" or "approve" can still land on Muse. The same is true of any GitHub-write harness today.
- A deliberate `--agent muse` pin by the trusted PM session still runs Muse.
- Any harness can approve or merge if told to. That gap is not Muse-specific, and #5837 should track it.
- I haven't verified that role App tokens carry no per-role permission difference, so I'm not counting on them as a barrier.

**Removal mechanic**

When Muse qualifies, clear `shadow_only_harnesses` and set `CAP_REVIEW` true. The skill rule stays, because it applies to every harness. Before the work starts, fold the scattered Muse exclusions into the capability flag so those two edits are enough.

Decision: Option B+C. Delete the #5826 prose classifier: `AUTHORITY_ACTION_RE`, the shared free-text detector in `capability_probe.py` and dispatch, the moved `REVIEW_TASK_RE` (restore it only if something else needs it), and the oracle corpus and phrasing tests. Keep `CAP_REVIEW` false for Muse, the explicit `task_type` capability check, the local-pilot and review-fallback exclusions, the #5831 advisory shadow path, `policy check-merge` and branch protection. Add `shadow_only_harnesses: ["muse"]` to `policy.json`, with one resolver check that drops listed harnesses from the candidate set whenever `task_type` is absent, plus 3–4 tests. Don't add a keyword warning or a gh-shim block. The `dispatching-work` skill rule is that every merge, approve, review or sign-off dispatch must pass an explicit `--task-type` (`pr_merge`, `review` or `pr_review`). The rule names no harness and outlives the key. Removal is clearing the key and setting `CAP_REVIEW` true.

## Decision
The signed panel decision below records the original proposal, not the final implementation. The addendum supersedes its broader untyped-task exclusion and describes the proposed skill rule's status.
Decision: Option B+C. Delete the #5826 prose classifier: `AUTHORITY_ACTION_RE`, the shared free-text detector in `capability_probe.py` and dispatch, the moved `REVIEW_TASK_RE` (restore it only if something else needs it), and the oracle corpus and phrasing tests. Keep `CAP_REVIEW` false for Muse, the explicit `task_type` capability check, the local-pilot and review-fallback exclusions, the #5831 advisory shadow path, `policy check-merge` and branch protection. Add `shadow_only_harnesses: ["muse"]` to `policy.json`, with one resolver check that drops listed harnesses from the candidate set whenever `task_type` is absent, plus 3–4 tests. Don't add a keyword warning or a gh-shim block. The `dispatching-work` skill rule is that every merge, approve, review or sign-off dispatch must pass an explicit `--task-type` (`pr_merge`, `review` or `pr_review`). The rule names no harness and outlives the key. Removal is clearing the key and setting `CAP_REVIEW` true.

> Signatures: see 2026-12-11-where-should-the-temporary-muse-shadow-q.json

## Addendum (2026-12-11, after implementation and review of PR #5826)

Recorded by the PM session. The panel's decision above is unchanged; this section records what happened when it was implemented.

**Owner-accepted refinement.** The resolver excludes shadow-only harnesses only when GitHub-write capability is required AND no `task_type` was given AND the dispatch is not a forced pin. Ordinary untyped implement and test work still routes to Muse, so Muse stays at par for implementation. This narrows the rule the panel proposed (exclusion for every candidate set).

**What was deleted and what was kept.**
- Deleted: `AUTHORITY_ACTION_RE`, the shared free-text detectors and the gate tests built around them.
- `REVIEW_TASK_RE`: the panel said to restore it only if something else needs it. `dispatch.py` has its own local `_REVIEW_TASK_RE`, so `dispatch.py` was restored to match `origin/main` exactly and nothing in `capability_probe.py` depends on the deleted names.
- Kept: the explicit task-type guard (`review`, `pr_review` and `pr_merge` require CAP_REVIEW, which Muse lacks), the local-pilot and review-fallback exclusions, the advisory shadow-review path (#5831), `synlynk policy check-merge` and branch protection.
- Added: `capability_policy.shadow_only_harnesses` in `.synlynk/policy.json`. Missing, unreadable or malformed policy files, a non-object JSON root, or an absent key fall back to `{"muse"}` (fail closed); a present empty list means none.

**Proposed skill rule.** A future native `dispatching-work` skill should require merge, approve and review dispatches to pass `--task-type pr_merge`, `review` or `pr_review`. `skills/synlynk/dispatching-work` is absent from main and this PR does not implement it, so it is not a current mitigation. The existing capability check excludes Muse from these typed verdict tasks absent a capability override.

**Accepted residual risks (tracked in gh:#5837).**
1. Untyped, non-forced work requiring GitHub-write capability excludes shadow-only harnesses, including Muse. `resolve_dispatch_harness()` invokes the capability resolver for task text; the resolver applies this exclusion when GitHub-write capability is inferred or explicitly required. Text that does not trigger that inference and does not explicitly require GitHub-write can still route to Muse, even if its intended outcome is a verdict. The proposed skill rule is not yet a mitigation.
2. A typed non-authority task whose prose says merge or approve can land on any GitHub-write harness, as before.
3. A forced `--agent muse` pin by the trusted PM session is allowed by design.
4. The Muse capacity budgets are provisional until gh:#5839 lands.

**Outcome.** PR #5826 merged as `e1482051` after seven Codex reviews; the last returned APPROVE with no findings. Reviews 1 to 5 rejected the prose-regex gate; review 6 found the non-object policy-root crash (fixed in `45c2e820`). The qualification on untyped verdict work is described above.

**Removal mechanic when Muse qualifies.** Clear `capability_policy.shadow_only_harnesses` and set CAP_REVIEW true for Muse. The proposed skill rule would apply to every harness and could remain after qualification.
