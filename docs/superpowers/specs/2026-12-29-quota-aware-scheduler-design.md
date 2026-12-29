# Quota-Aware, Capability-and-Cost-Aware Scheduler: Design Spec

Status: Approved (owner, 2026-12-29)
Issue: [gh:#6184](https://github.com/nikhilsoman/synlynk/issues/6184)

## Summary
Dispatch clusters on one or two harnesses while subscription quota on others expires unused. Proposal: a quota-aware, capability-and-cost-aware scheduler that spreads work across every available harness/gateway/model, from single-harness setups to multi-gateway, multi-model fleets.

**Status 2026-12-26 (architect):** D1-D6 decided. The design is below. Two parts could not fit in this body because of command-size limits in the dispatch worktree, so they are comments:
- [Spec section 1 - current state, re-verified against code](https://github.com/nikhilsoman/synlynk/issues/6184#issuecomment-8091454554)
- [Implementation plan T0-T8, risks, verification](https://github.com/nikhilsoman/synlynk/issues/6184#issuecomment-8091432191)

**Update 2026-12-29:** D8 (the agent loop is a plug-in) is DECIDED by the owner; see section 5 and the conversation comments 2026-12-29 (1 to 3 of 3). The Aider question is answered there.

**D7 and D8 are DECIDED** (owner, 2026-12-29). The owner approved the spec and plan as written on 2026-12-29; the D8 loop dimension is a follow-up story (T9), not a change to T2.

## Evidence (last 14 days, canonical state.db)
- Cost rows by harness: one harness carries about 52% of volume; the highest-quality harness carries about 26%.
- Almost all rows are subscription-paid, so marginal cost is about zero until a window fills. Unused quota expires at reset; at the latest snapshot two harnesses had roughly 80% and 98% of weekly allowance unused with resets within about 2 days.
- Router cannot spread work: story-linked dispatch lets `_best_agent_for_story` override the named harness unless `--force-harness`; quota burn weights are near-flat; round-robin only runs below the 5-sample floor; scoring is winner-take-all with no share penalty.
- Gaps: one harness has a stale quota snapshot, one has none; subscription cost rows do not carry a comparable price; no gateway dimension in cost/rating tables.
- Re-verification 2026-12-26 confirmed these, retired one bullet, and found a new root cause - see the section-1 comment linked above.

---

# Design Spec (architect, 2026-12-26)

## 1. Current state, re-verified against code (architect, 2026-12-26)

Re-derived from the tree at `864d4dd7` and the workspace `state.db`. One Evidence bullet changed; one new root cause found.

**1.1 Correction - `task_allocation` is not empty.** `.synlynk/policy.json` -> `overrides.dev_authority.task_allocation` has populated `implement` and `test` blocks (primary `codex`, fallback `claude, grok, agy, muse`; reviewed override 2026-12-12, gh:#5821 / PR #5852). The original Evidence bullet claiming it was empty is retired - eligibility sets are not the blocker.

**1.2 New root cause: the measured-value layer reads an empty join.** `synlynk/routing.py:_sample_count()` runs `SELECT COUNT(*) FROM capability_ratings WHERE agent=? AND discipline=?` with `discipline` bound to a **task type** (`implement`, `test`, `review`). The real vocabulary of that column is a *discipline* axis - `backend, docs, testing, frontend, security, devops, architecture` plus SFIA codes (`COMM, DBDS, PROD, PROG, REQM, TEST, VISU, MKTG, UNAN`). **No row has ever had `discipline='implement'`.** Therefore:
- `is_calibrated()` is `False` for every harness and every task type;
- `LiveQueryRouter.select()` always takes the `below_floor` branch and round-robins - the whole `_score()` / `_score_components()` measured path is dead code in production;
- asymmetry: `cost_entries.type_id` *does* carry `implement / review / design / pm / brainstorm`, so the cost sub-statistic joins correctly while every quality sub-statistic (`pr_review_cycles`, `dispatch_rework`, `micro_rework`, `duration_vs_estimate`, `correct`) returns zero rows and is imputed to the degenerate default.

This is why T1 is sequenced first. Utilization pressure on top of a value score that measures nothing gives spread with no quality protection.

**1.3 Three independent selection paths; only one sees the router.**

| Path | Code | Selector |
|---|---|---|
| `agent="auto"`, non-story | `dispatch.py:_resolve_auto_harness` ~L632 | `LiveQueryRouter`, only when `len(eligible) > 1` |
| story-linked dispatch | `dispatch.py:5195-5225` | `route_expected_value()` then `_best_agent_for_story()` |
| batch fleet schedule | `scheduler.py:_compute_schedule_plan` | `_capability_candidates_for_story` + `_quota_status_for_agent` |

The latter two consult no router, no share cap, no pressure. A fix confined to `routing.py` would change almost nothing in practice - **unifying these three paths is where the spread actually arrives** (T5).

**1.4 Quota is a gate, never a signal.** `_quota_status_for_agent()` returns `status / degraded / unit / headroom`; both call sites (`scheduler.py:107-130`, `dispatch.py:5842`) use it purely as a hard filter. Nothing turns remaining-vs-time-left into a routing *preference*, so quota about to expire unused exerts zero pull on selection. This is the core defect the issue describes.

**1.5 No gateway dimension.** `cost_entries` keys on `(agent, harness, model)`; `capability_ratings` on `(agent, model_version)`; `harness_quotas` on `(harness, model, track)`. `local` and `openrouter` are registered as **harnesses** in `HARNESS_CAPABILITY_BASELINES` (`_constants.py:255`, `:288`), conflating transport with agent loop - the direct reason one model served over two endpoints cannot be compared.

**1.6 Cost basis distorted in both directions.** 14-day totals, workspace shard: `codex` actual **$0.38** vs API-equivalent **$116.48** (subscription near-free); `muse` actual **$356.76** vs API-equivalent **$86.08** - *inverted*, a known mispricing. Ranking on `actual_usd` is unusable (D6 agrees); ranking on `api_equivalent_usd` needs the muse rates fixed first (T7), or muse is systematically mis-ranked.

**1.7 Volume share, workspace shard, 14 days:** claude 507 (48.8%), codex 295 (28.4%), agy 136, grok 77, muse 25 - consistent with the canonical ~52% / ~26% figures in the Evidence block.

## 2. Target architecture
One selector, three layers, one target key: **`(harness, gateway, model)`**. Everything is scored per target, not per harness.

**Layer 1 - eligibility (hard filter, existing semantics relocated).** Capability requirements; cross-harness **and model** review diversity; `--force-harness` binding and non-overridable; sub-floor guards retained for `gh_write`, `review`, `deploy`, `infra`, `architecture-review`; quota hard-exhaustion. Moved, not redesigned.

**Layer 2 - value (soft, lower is better).** Quality and rework per **task type** (on the repaired axis from T1), confidence-discounted toward the fleet median below the 5-sample floor instead of imputed to a degenerate zero. Cost term = API-equivalent cost per unit of delivered work, weighted by quota pressure (D6).

**Layer 3 - utilization pressure**, from the freshest quota snapshot:

```
headroom_frac = (limit_tokens - used_tokens) / limit_tokens
time_frac     = hours_left_in_window / window_hours
pressure      = headroom_frac / max(time_frac, EPS)
```

`pressure > 1` -> on pace to **expire unused** -> bonus. `pressure < 1` -> on pace to **exhaust early** -> penalty. Missing or stale (beyond the staleness TTL) snapshot -> `pressure = 1.0`, exactly neutral, per the D5 fallback.

**Share cap (D2).** No target may exceed **35% of jobs in a rolling 7-day window**. Auto-relaxes below 3 eligible targets to `max(ceil(1/n_eligible), 0.50)`, so a 1- or 2-target fleet is never deadlocked by its own cap.

**Final pick.** Weighted draw among layer-1/2 survivors; weight = `exp(-value_score) * pressure_multiplier`. A target over its share cap is excluded unless it is the sole survivor. Review diversity and `--force-harness` live in layer 1 and therefore always beat any score, per the issue's guardrails.

**Rollout (D3).** `scheduler_mode` in `.synlynk/policy.json`, following the existing gate convention and failing closed to `observe`. Observe logs `would_route_to` beside the real pick without binding; promote to `enforce` after 5 cycles once the mismatch rate has been reviewed.

## 3. Scenario coverage
- **Single harness:** layers 2-3 collapse; pacing only - defer low-priority work as the window nears its cap.
- **Multi-harness subscription:** pressure + share cap; the designed case.
- **Multi-gateway, same model:** gateway is part of the target key; subscription preferred over pay-as-you-go until exhausted.
- **Multi-model:** model tier enters the value term - cheap tiers win mechanical work, strong tiers win architecture and review.

## 4. Sovereign / local model runners (answering @nikhilsoman)

> *"How are we going to handle Sovereign/Local Model/Model-runners? Most will operate via OpenAI compatible API - should Local just be a gateway? how do we track locally installed models/runners?"*

**Short answer: yes, local is a gateway, not a harness - and most of the tracking already exists.**

**Vocabulary.** *Harness* = the agent loop driving the edit/test cycle. *Gateway* = the endpoint and wire protocol a request travels over. *Model* = the weights. Today `local` (aider against `127.0.0.1:8000`) and `openrouter` (synlynk's own HTTP dispatcher) are both registered as harnesses - exactly the conflation that blocks per-gateway price and quality comparison.

**Proposed gateway vocabulary:** `native` (the vendor CLI's own endpoint; the backfill default), `openrouter`, `ollama`, `omlx`, `vllm`, `openai_compatible:<host>`. Any other OpenAI-compatible runner is `openai_compatible` with the host as discriminator, so a new runner needs no code change. `local` survives as a *harness* name for backwards compatibility - it legitimately names aider as the agent loop; what moves out of it is the endpoint.

**Tracking installed runners - already built, just not persisted.** `synlynk/models.py:probe_local_runtimes()` already probes Ollama `/api/tags`, oMLX `/v1/models` plus the `~/.omlx/models` filesystem, and `OPENAI_BASE_URL` / `SYNLYNK_LOCAL_AI_URL` / `VLLM_BASE_URL` at `/models`. Each hit becomes a `ModelSpec` carrying `locality="on_device_local"`, `entitlement_tier=ZERO_COST_LOCAL`, and a `discovery_source` such as `ollama:/api/tags`. Remaining work: (a) persist those probes into the `models` table on a refresh cadence instead of ad hoc, and (b) **derive `gateway` from `discovery_source`** rather than standing up a parallel registry. `iter_configured_gateway_providers()` / `probe_gateway_provider()` are the declared extension points and currently return empty by design (gh:#2076).

**Quota for local targets.** There is no vendor quota to poll. Model them as **capacity-bounded, not quota-bounded**: a concurrency limit (optionally a VRAM/thermal guard) rather than a token window. Pressure is the neutral `1.0`, and `entitlement_tier=ZERO_COST_LOCAL` already gives them the lowest cost term - so they win mechanical work on the value layer without ever needing a quota snapshot, and never distort the expiry-bonus logic.

---

## 5. The agent loop: where Aider, vendor CLIs and the synlynk loop fit (owner questions, 2026-12-29)

**Owner questions.** (1) Where does Aider fit in the Local/Sovereign gateway model? (2) If one synlynk-owned loop is preferable, why did we invest in harness parity and instruction adherence, and what do we lose by removing the Claude, Codex, Grok, Muse and Agy loops entirely? (3) Compare the single-loop option with the plug-in option (pros, cons, SWOT).

**Vocabulary.** A *loop* is the program that runs the edit/test cycle: reads files, calls the model, applies edits, commits. A *gateway* is the endpoint a request travels over. A *model* is the weights. A routing *target* is therefore (loop, gateway, model).

**Today.** The `local` harness uses Aider as its loop, pointed at an OpenAI-compatible endpoint (127.0.0.1:8000), with no scoped write-permission enforcement and no gh-write. The `openrouter` harness uses synlynk's own gateway dispatch loop. A model reached through OpenRouter is not driven by Codex CLI or Aider, so the same model can be driven by different loops depending on how it is reached. Aider is not required by this design; it is simply the loop chosen for `local`.

**Options considered for the loop.** A: one synlynk-owned loop for every target (vendor loops leave the dispatch path). B: Aider as the standard loop. C: reuse a native vendor CLI as the loop. D: the loop is a plug-in behind the parity contract; the synlynk loop is the default for gateways and local, vendor loops stay where they earn their place. E: other.

**Why the parity work stands.** It produced the contract every loop must meet: headless execution, instruction adherence, scoped permissions, gh-write, cost capture and a capability baseline. Under D it becomes the conformance suite for any loop, including ours.

**What removing the vendor loops (option A taken fully) would cost.** Subscription economics (Codex: $0.38 actual against $116 API-equivalent over 14 days, and the quota and pressure design in this issue depends on flat-rate capacity); access (some harnesses may be reachable only through their own CLI); vendor-tuned loops (tool use, edit formats, context handling co-trained with the model); independent review (the rule needs a different harness and model, and one shared loop leaves model-only independence); free vendor upgrades; and ownership of loop-layer failures (no-change jobs, unpushed output, Grok's missing scoped write mode).

**What it would gain.** One behavior to test and measure, clean per-gateway comparison, and a permission model we control.

**SWOT summary.**

| | A: single synlynk loop | D: pluggable loop |
|---|---|---|
| Strengths | One behavior to test; cleanest attribution; we control sandbox; simplest registry | Keeps subscription economics and tuned loops; keeps review independence; reuses parity work; incremental |
| Weaknesses | We own loop quality everywhere and start behind vendors; large up-front build | More to measure; two or more loop code paths; harder loop-versus-model attribution |
| Opportunities | Fully portable fleet; one place for caching, retries and cost control; easier sovereign operation | Evidence decides over time; fixes the local/OpenRouter inconsistency now; shrink vendor set with data |
| Threats | Loses subscription pricing and breaks the quota design; some harnesses CLI-only; review independence drops; big-bang risk | Registry creep; a weak synlynk loop looks like model weakness; parity drift without enforcement |

Full per-question comparison (subscription pricing, review independence, build size, measurement clarity, throughput risk, reversibility) is in comment 2 of 3 below.

**Effect on the plan.** T2 stays gateway-only; the `loop` column and the (loop, gateway, model) target key land later as T9, after T2. T8 persists local probes as gateways. `local` and `openrouter` stop being harnesses. D7 option 1 stays recommended. Moving toward A on any model needs measured evidence under the existing 5-sample rule.

**Conversation record (comments on this issue).** [Aider question and approaches A to E](https://github.com/nikhilsoman/synlynk/issues/6184#issuecomment-8170810343); [1 of 3, can we drop the vendor loops](https://github.com/nikhilsoman/synlynk/issues/6184#issuecomment-8171337178); [2 of 3, SWOT A versus D](https://github.com/nikhilsoman/synlynk/issues/6184#issuecomment-8171337783); [3 of 3, D8 recorded](https://github.com/nikhilsoman/synlynk/issues/6184#issuecomment-8171338344).

---

## Decisions
D1-D6 were decided in the interactive session of 2026-12-26; full option text and rationale are preserved in this issue's edit history and in the PM comment.

- **D1 Spread rule** - utilization pressure + share cap.
- **D2 Share cap** - 35% of jobs per rolling 7 days, auto-relaxing below 3 eligible targets.
- **D3 Rollout** - observe for 5 cycles, then enforce.
- **D4 Gateway** - add a `gateway` column to cost and rating tables, defaulting to the harness's native gateway.
- **D5 Quota coverage** - complete, fresh quota polling is a prerequisite (T0); unknown stays neutral, never blocking.
- **D6 Cost basis** - rank on API-equivalent cost weighted by quota pressure. **Depends on T7**, because the muse rates are inverted today.

### D7. How are sovereign / local model runners modeled?
Status: **DECIDED** (owner, 2026-12-29: recommended gateway model approved in the interactive session)
- [x] **Gateway dimension; local runners derived from existing discovery; capacity-bounded instead of quota-bounded (Recommended).** Pro: no parallel registry, reuses `probe_local_runtimes()` as-is, any OpenAI-compatible runner works with no code change, zero-cost tier makes local win mechanical work naturally. Con: `local` keeps a dual meaning (harness name *and* a locality), and capacity bounding is a second, different limiter to build and test.
- [ ] **Each runner is a first-class harness (`ollama`, `omlx`, `vllm` as separate `HARNESS_CAPABILITY_BASELINES` entries).** Pro: no dual meaning; per-runner capability baselines. Con: multiplies the capability matrix by every runner a user installs, and still cannot express one model served over two gateways - it re-creates the exact conflation D4 removes.
- [ ] **Defer local/sovereign entirely; ship harness+gateway for hosted targets only.** Pro: smallest first slice. Con: sovereign users get nothing, and the value/pressure terms get retrofitted later for a zero-cost, no-quota target class they were not designed around.

### D8. What drives the edit/test cycle?
Status: **DECIDED** (owner)
- [ ] A. One synlynk-owned loop for every target. Pro: one behavior to test. Con: loses subscription pricing, tuned loops and review independence; large up-front build.
- [ ] B. Aider as the standard loop.
- [ ] C. Reuse a native vendor CLI as the loop.
- [x] **D. The loop is a plug-in behind the parity contract; target = (loop, gateway, model); synlynk loop is the default for gateways and local; vendor loops stay first-class where they earn it (owner-approved).** Pro: keeps economics, review independence and tuned loops; reuses parity work; reversible. Con: a `loop` dimension to measure and two or more loop code paths.
- [ ] E. Other (write in).

## Next
Spec and plan approved (owner, 2026-12-29). Then: this docs PR merges, GOVERNS-linked stories T0-T9 are created, and no code starts before that.
