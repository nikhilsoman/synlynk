# Subscription quota capture and pace-based throttling

Status: Proposed, pending owner review (assigned to nikhilsoman)
Related: `synlynk/quota_capture.py`, `synlynk quota {advisory,calibrate,federated}`, dispatch preflight (`synlynk/dispatch.py`), `quota_snapshots`, `quota_burn_rate_weights`.

## 1. Problem

Observed 2026-12-18, while running autonomous ticks:

- Grok's weekly reading was stuck at 34% for about 11 hours while the owner saw 58%. `quota federated` showed Grok as "unknown". Cause: Grok's usage is only written to `~/.grok/logs/unified.jsonl` when `/usage` runs in an interactive Grok session. The registry has `interactive_pane_id: None`, and the refresh path calls the legacy `herdr` CLI, while this environment uses `hc`. The poller therefore re-saved the old value. After the owner ran `/usage`, the log gained a 58% line within seconds and the poller picked it up, which confirms the cause.
- Muse has no capture at all: no registry entry, no `quota_snapshots` rows, so it cannot appear in `quota federated` or be gated. It has $129.17 of spend over 45 `cost_entries` and burn-rate weights only (0.5, 0.5, 1.24).
- The Grok panel failure the owner saw was a 402 balance error from Grok, not the weekly percentage. Grok has a second limit (credit balance) that nothing checks before a seat is used.
- Dispatch blocks only at "exhausted". Nothing slows work when a harness burns faster than its weekly pace. At 2026-12-18 13:50Z the pace was: Claude 1.25x (74% used, 59% of week elapsed), Agy 1.12x, Codex 1.10x, Grok 3.9x (58% at 15% elapsed).

## 2. What each harness exposes

| Harness | Source | Windows | Freshness today |
| --- | --- | --- | --- |
| Claude | `claude -p "/usage"` | 5h, weekly | polled, fresh |
| Agy | `agy -p "/usage"` | 5h, weekly | polled, fresh |
| Codex | `~/.codex/sessions/**/*.jsonl` `rate_limits` | 5h, weekly | scraped, fresh |
| Grok | `~/.grok/logs/unified.jsonl` billing line, written only after interactive `/usage` | weekly | stale unless `/usage` is run |
| Muse | interactive `/usage` only (no known file or CLI source) | "Current" (resets 12:44 AM, so about a day or a 5h block) and weekly | none |

Muse `/usage` samples supplied by the owner on 2026-12-18:

| Sample | Current | Weekly | Session tokens |
| --- | --- | --- | --- |
| Earlier | 0% used, resets 12:44 AM | 7% used, resets "Dec 7 5:30 AM" | 4.5M total, 53 turns |
| Latest | 0% used, resets 12:30 AM | 0% used, resets Dec 21 5:30 AM | 8.4M total, 77 turns |

Reading these together:
- The latest weekly reset (Dec 21, 5:30 AM) implies a window that started Dec 14, so about 62% of it has elapsed. The earlier "Dec 7" reset and 7% reading were stale or from an old window; the parser must reject any reading whose reset time is in the past.
- Weekly fell from 7% to 0% while session tokens nearly doubled. Either Muse subscription usage does not track session tokens one-to-one (cached and observer tokens may be discounted), or the display lags. Muse percentages cannot be derived from token counts; only the displayed percentage can be trusted, and only when its reset time is in the future.
- "Current" resets at a different clock time in each sample (12:44 AM, then 12:30 AM), which suggests a rolling window rather than a fixed daily boundary. Treat it as a short rolling window until confirmed.
- On the latest sample Muse pace is 0.0x (0% used at 62% elapsed), the most headroom of the five harnesses, but with one reading that contradicts the earlier one it was first marked `unverified`. Owner decision 2026-12-18: trust the latest reading, so Muse is `known` whenever its reset time is in the future (section 4).

## 3. Proposals

### Q1. Make capture honest and cover Grok and Muse

1. Add a freshness state to every snapshot: `fresh`, `stale`, `unknown`. A reading older than twice the poll interval is `stale` and is never re-saved as a new `poller` row with a new timestamp. Stale readings are shown as stale in `quota federated`.
2. Replace the legacy `herdr pane send-text` refresh with an `hc`-based refresh, and read the pane id from configuration discovery instead of a hard-coded `None`. If no pane is available, record `unknown` and surface "run /usage in the Grok session" in `quota advisory`.
   Grok source options (checked against grok 1.0.112 on 2026-12-18):
   - `grok usage --json` prints the plan's usage limit without the TUI, but it needs Grok's background service (a leader process). With none running it exits with "can't show your plan's usage here yet. Run /usage inside grok instead." Tested 2026-12-18 with a live interactive session (pid registered in `~/.grok/active_sessions.json`): `grok leader list` still reported no background service and the command still failed, so the interactive TUI does not start it. Not usable today; re-test on later Grok versions or if `shared_daemon_enabled` is turned on for the account. If it works, it removes the need for a pane refresh and for scraping `unified.jsonl`.
   - OpenTelemetry (`GROK_EXTERNAL_OTEL=1`, `OTEL_METRICS_EXPORTER=otlp`, `grok_code.token.usage` split by input, output, cached and model) exports raw token counts only, not the weekly percentage or the credit balance. Use it for per-job token attribution in `cost_entries` and to estimate burn between readings, not as the quota gate. It needs a local collector, and the metric interval defaults to 60 s.
   - Working path today: `/usage` in an interactive pane via `hc`, as above.
3. Add a `muse` registry entry with the same pane-refresh model as Grok and a parser for the Muse `/usage` text (Current and Weekly percent plus reset). Reject any reading whose reset time is in the past, and record it as `unknown`.
4. Reconcile at every task boundary. The `task_boundary` snapshot already exists for each job. It must trigger a refresh for harnesses whose reading is stale, and write the result against the `job_id`.

Acceptance: `quota federated` shows all five harnesses with a freshness state; a stale or past-reset reading never appears as `known`.

### Q2. Pace-based throttling in dispatch preflight

Define `pace = used_percent / elapsed_percent_of_window` per harness and window, using the harness's reset time.

| Pace | Action |
| --- | --- |
| < 1.2 | normal |
| 1.2 to 1.5 | warn in `quota advisory` and in the dispatch estimate; prefer a cheaper-pace eligible harness when routing `auto` |
| > 1.5 | block non-critical dispatch to that harness; critical tasks need an explicit owner override recorded with `synlynk decide` or a flag |
| `unknown` or `stale` | treat as the last known pace plus a penalty, never as zero |

Guards: pace is not applied in the first 10% of a window (too noisy); a harness already blocked at "exhausted" keeps the existing behavior; thresholds live in `.synlynk/policy.json`, with `observe` mode first (record the verdict, do not block), then `enforce` after at least one week of observed data.

Routing: `LiveQueryRouter` should receive pace as a tiebreaker among eligible harnesses; it never adds or removes a harness from a task type's eligibility.

### Q3. Credit-balance (402) preflight

Add a balance check to dispatch and `synlynk decide` panel seating for harnesses that bill against a credit balance (Grok today). A seat that fails with 402 is recorded as `balance_exhausted` and the panel is reseated, instead of failing the panel. Separate from the weekly percentage in all displays.

### Q4. Autonomous-tick pacing policy

Until Q2 ships, the tick follows a manual rule so the mandate does not burn the week:

- Read `quota federated` at tick start and after each job finishes.
- Flag any harness above 1.2x; skip non-critical work for any harness above 1.5x.
- Route reviews to the harness with the most headroom that is not the implementer's harness.
- Use the per-day allowance (remaining percent divided by days left in the window) as the daily cap, in addition to the existing $60/day cap.

## 4. Owner decisions (2026-12-18, ticked on PR #6009)

1. **Thresholds:** keep warn 1.2x and block 1.5x for all harnesses, introduced in `observe` mode first.
2. **Override:** owner only, with a decision recorded via `synlynk decide`.
3. **Muse:** trust the latest reading. A reading is `known` when its reset time is in the future; past-reset readings stay `unknown`. This replaces the "two consecutive agreeing readings" rule. Open risk: Muse percentages may not track session tokens, so Q2 pace for Muse is advisory until a week of data shows agreement with `cost_entries`.
4. **Placement:** Q1 in the next patch; Q2 and Q3 after the permission registry decision.
5. **Q3 scope:** all harnesses with a credit balance, not only Grok. The balance check is a per-harness capability flag, off by default, enabled for Grok first.

## 5. Proposed stories

| Story | Footprint | Depends on |
| --- | --- | --- |
| Q1a. Freshness state and past-reset rejection | `synlynk/quota_capture.py`, tests | none |
| Q1b. `hc`-based pane refresh, Grok and Muse registry entries and parsers | `synlynk/quota_capture.py`, tests | Q1a |
| Q1c. Task-boundary reconcile for stale harnesses | `synlynk/quota_capture.py`, `synlynk/dispatch.py`, tests | Q1a |
| Q2. Pace calculation, policy config (`observe` first), router tiebreaker | `synlynk/quota.py`, `synlynk/dispatch.py`, `.synlynk/policy.json`, tests | Q1a |
| Q3. Balance preflight (all balance-billed harnesses) and panel reseat on 402 | `synlynk/dispatch.py`, `synlynk/team.py`, tests | none |

No stories are created or dispatched until this proposal is approved.
