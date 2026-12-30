# Quota Awareness P0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** Plan (architect/dev, 2026-12-31). Approved spec: [gh:#6366](https://github.com/nikhilsoman/synlynk/issues/6366) (owner decisions 2026-12-30), umbrella [gh:#6400](https://github.com/nikhilsoman/synlynk/issues/6400). Owner approved the P0 slice.

**Goal:** When a harness rejects a job for quota or billing, synlynk classifies the rejection by kind, parks that harness until that kind's reset instead of retrying into the wall, and shows the cause and the next eligible time on the surfaces an operator already looks at.

**Architecture:** Three layers, built bottom-up. (1) A pure classifier (`synlynk/quota_classifier.py`) turns harness log text plus optional HTTP metadata into a `kind` and a `next_eligible_at`, driven by a per-harness signature table held as module data. (2) A park ledger (`harness_parks`, migration 67, accessors in `synlynk/quota_parks.py`) records an active park per harness+track and is consulted by `provider_pool_preflight` before any headroom arithmetic. (3) The existing read surfaces (`synlynk jobs`, `synlynk status`, `synlynk quota`, `synlynk logs`) render the park's kind, reason and next eligible time, and two new read/clear commands (`synlynk quota parks`, `synlynk quota unpark`) let an operator inspect and correct a park.

**Tech Stack:** Python 3 stdlib only (`re`, `sqlite3`, `datetime`, `email.utils`), pytest, the existing `synlynk/migrations` runner, `synlynk/taxonomy.py` + `synlynk/generate_command_docs.py` for the command surface.

---

## Scope boundaries (read before starting)

P0 is exactly the first phase of #6400: **classification, backoff until reset, visible cause.** Explicitly **not** in this plan:

| Deferred to | Item | Why it is not here |
|---|---|---|
| P1 | `pool` column (`subscription` / `extra_credits` / `api_payg` / `gateway_budget`) on quota state | Decision 2 is phase P1 in #6400. Migration 67 below deliberately leaves room for it: a later migration can `ALTER TABLE harness_parks ADD COLUMN pool` without rewriting rows, and no code in this plan assumes more than one pool exists (owner addition to Decision 2: the design must work for a user with exactly one pool). |
| P1 | Reconciling the poller against an observed rejection | #6400 phase P1. |
| P2 | Dispatching a canary probe at reset | #6400 phase P2. P0 only has to behave safely when the reset is unknown — it parks with a conservative interval and lets the next ordinary dispatch be the probe. |
| P2 | Chaos fixtures replaying every recorded failure through dispatch | #6400 phase P2. P0 ships unit fixtures of the real error text against the classifier only (Task 1), not an end-to-end replay harness. |
| P3 | Terminal capture for Muse and Grok, gateway budgets, local capacity | #6400 phase P3. |
| P4 | Opt-in credits with a cap and owner approval | #6400 phase P4. `provider_pool_preflight`'s existing `credit_pool_exhausted` behaviour is left exactly as it is. |
| Follow-up ticket | Show-cause in `synlynk doctor` and the daily summary | Decision 7's "show the cause everywhere" names five surfaces; #6400's P0 line names `synlynk jobs` and status. This plan covers jobs, status, `synlynk quota` and the `synlynk logs` main-repo fallback (the four that the 2026-12-30 incident actually hid the cause behind) and leaves doctor and the daily summary to the P1 show-cause completion. Task 6 files that follow-up. |
| Out of scope entirely | `sentinel.py`'s own `_force_exhaust_quota` call site (line ~1262) | #6366 scopes the dispatch path. Changing the sentinel's independent QUOTA_EXHAUSTED handling is a separate behaviour change; Task 3 leaves it untouched and Task 6 notes it. |

**Assumption stated explicitly (not owner-decided):** Decision 7's "signature registry as data" was *not* in the owner's included D7 list. Classification nonetheless needs a per-harness signature list to exist somewhere. This plan holds signatures as an ordered module-level tuple in `synlynk/quota_classifier.py` with a `source` field per entry — data, versioned with the code, tested against recorded real error text. It does **not** build the separate versioned registry file or the output-format drift warning from that D7 item. If the owner wants those, they are a P1 addition.

---

## File structure

| File | Responsibility | Task |
|---|---|---|
| `synlynk/quota_classifier.py` (create) | Pure functions: kind vocabulary, signature table, `classify_quota_failure()`, `_parse_retry_after()`. No DB, no I/O. | 1 |
| `tests/test_quota_classifier.py` (create) | Recorded real error text per harness → expected kind and reset. | 1 |
| `synlynk/migrations/m0067_harness_parks.py` (create) | Migration 67: `harness_parks` table + indexes. | 2 |
| `synlynk/migrations/runner.py` (modify) | Register M0067. | 2 |
| `synlynk/db_schema.py` (modify) | Fresh-DB `harness_parks` DDL alongside `harness_reservations`. | 2 |
| `synlynk/quota_parks.py` (create) | Park ledger accessors: `record_park`, `active_park`, `list_active_parks`, `release_park`, `park_attempt_count`. | 2 |
| `tests/test_quota_parks.py` (create) | Ledger semantics: one active park per harness+track, expiry on read, release. | 2 |
| `synlynk/dispatch.py` (modify) | `_record_provider_quota_exhaustion` classifies and parks; `_format_job_summary` names the kind. | 3 |
| `tests/test_quota_park_on_rejection.py` (create) | A rejected job writes a park of the right kind; the summary names it. | 3 |
| `synlynk/quota.py` (modify) | `provider_pool_preflight` consults the park ledger first. | 4 |
| `synlynk/cli.py` (modify) | `--override-quota-park` on dispatch; `quota parks` / `quota unpark` subparsers. | 4, 6 |
| `tests/test_quota_park_preflight.py` (create) | Parked harness blocks preflight, survives `--force-harness`, yields to the override. | 4 |
| `synlynk/jobs.py`, `synlynk/status.py`, `synlynk/logs.py` (modify) | Render the cause; `cmd_logs` main-repo log fallback. | 5 |
| `tests/test_quota_show_cause.py` (create) | Each surface prints kind + next eligible; `cmd_logs` finds a durable log by convention. | 5 |
| `synlynk/taxonomy.py`, `docs/reference/commands.md`, `README.md` (modify) | Two new commands in the taxonomy and the regenerated docs. | 6 |

Six tasks, one commit each, each sized for one dispatched job. Order is load-bearing: 1 → 2 → 3 → 4 → 5 → 6.

**Before any task:** dispatch worktrees are sparse-checked-out and omit `docs/`. Run `git sparse-checkout disable` once in the worktree before Task 6, or the regenerated `docs/reference/commands.md` will be written into a tree that does not contain the rest of `docs/` (gh:#6100).

---

### Task 1: Quota failure classifier

Pure, dependency-free classification. No schema, no CLI, no dispatch wiring — those are Tasks 2-4.

**Files:**
- Create: `synlynk/quota_classifier.py`
- Test: `tests/test_quota_classifier.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_classifier.py`:

```python
"""Classification of real provider quota rejections (gh:#6366 P0, umbrella gh:#6400).

Every `log_text` below is recorded error text from the 2026-12-30 incident,
trimmed to the matching sentence. No host, key, account or personal detail.
"""

from datetime import datetime, timezone

from synlynk.quota_classifier import (
    QUOTA_KINDS,
    classify_quota_failure,
    _parse_retry_after,
)

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


def test_grok_balance_exhausted_is_a_balance_kind_with_no_reset():
    result = classify_quota_failure(
        "grok",
        "error: 402 Payment Required: Grok Build usage balance exhausted",
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "balance"
    # A balance does not refill on a timer; a park with no reset must not
    # invent one, or the queue is released into the same wall.
    assert result["next_eligible_at"] is None


def test_agy_credit_balance_is_a_balance_kind():
    result = classify_quota_failure(
        "agy",
        "RESOURCE_EXHAUSTED: your AI credits balance is too low to run this model",
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "balance"
    assert result["next_eligible_at"] is None


def test_claude_monthly_spend_limit_is_a_monthly_kind():
    result = classify_quota_failure(
        "claude",
        '{"type":"error","error":{"type":"usage_limit_reached",'
        '"message":"You have reached your monthly spend limit."}}',
        status_code=429,
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "monthly"


def test_claude_window_limit_without_monthly_wording_is_the_5h_window():
    result = classify_quota_failure(
        "claude",
        '{"type":"error","error":{"type":"usage_limit_reached",'
        '"message":"usage limit reached, resets in 5 hours"}}',
        status_code=429,
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "window_5h"
    assert result["next_eligible_at"] == datetime(2026, 12, 30, 17, 0, 0, tzinfo=timezone.utc)


def test_retry_after_seconds_wins_over_the_kind_default():
    result = classify_quota_failure(
        "codex",
        "429 Too Many Requests: rate limit exceeded, slow down",
        status_code=429,
        retry_after="30",
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "burst"
    assert result["next_eligible_at"] == datetime(2026, 12, 30, 12, 0, 30, tzinfo=timezone.utc)


def test_auth_failure_is_classified_separately_from_quota():
    result = classify_quota_failure(
        "codex",
        "401 Unauthorized: authentication_error, invalid api key",
        status_code=401,
        now=NOW,
    )
    assert result is not None
    assert result["kind"] == "auth"
    assert result["next_eligible_at"] is None


def test_a_bare_429_with_no_body_evidence_is_unknown_not_healthy():
    # Classify by body first, status code second: a bare 429 is real evidence
    # of *something*, so it parks conservatively rather than being dropped.
    result = classify_quota_failure("grok", "HTTP 429", status_code=429, now=NOW)
    assert result is not None
    assert result["kind"] == "unknown"
    assert result["next_eligible_at"] == datetime(2026, 12, 30, 13, 0, 0, tzinfo=timezone.utc)


def test_an_ordinary_failure_is_not_a_quota_failure():
    assert classify_quota_failure("claude", "AssertionError: expected 3, got 4", now=NOW) is None
    assert classify_quota_failure("claude", "", now=NOW) is None
    assert classify_quota_failure("claude", None, now=NOW) is None


def test_a_job_log_mentioning_429_in_passing_is_not_a_quota_failure():
    # Regression on the reason _log_is_provider_quota_exhausted refused a bare
    # status match: job logs discuss retries and status codes as prose.
    text = "the client retries on 429 and 503 before giving up"
    assert classify_quota_failure("claude", text, now=NOW) is None


def test_every_signature_declares_a_known_kind_and_a_source():
    from synlynk.quota_classifier import QUOTA_SIGNATURES

    for signature in QUOTA_SIGNATURES:
        assert signature["kind"] in QUOTA_KINDS
        assert signature["source"], f"signature {signature['pattern'].pattern} has no source"


def test_parse_retry_after_accepts_seconds_and_http_date():
    assert _parse_retry_after("120", NOW) == datetime(2026, 12, 30, 12, 2, 0, tzinfo=timezone.utc)
    assert _parse_retry_after("Wed, 30 Dec 2026 13:00:00 GMT", NOW) == datetime(
        2026, 12, 30, 13, 0, 0, tzinfo=timezone.utc
    )
    assert _parse_retry_after("soon", NOW) is None
    assert _parse_retry_after(None, NOW) is None
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_classifier.py`
Expected: collection error — `ModuleNotFoundError: No module named 'synlynk.quota_classifier'`.

- [ ] **Step 3: Write the implementation**

Create `synlynk/quota_classifier.py`:

```python
"""Classify a provider quota or billing rejection by kind (gh:#6366 P0).

Pure functions only: no database, no I/O, no imports from synlynk modules
that touch state. The park ledger (synlynk/quota_parks.py) and dispatch
consume this; neither is imported here.

Classification reads the error *body* first and the HTTP status second. A
bare status code is weak evidence: job logs discuss "429" as prose, so a
status code alone only classifies when it appears as an actual rejection
line, and then only as `unknown` with a conservative interval.
"""

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

# Kinds, in the order a park escalates. `unknown` is last on purpose: a
# harness we cannot classify is never labelled healthy (owner, Decision 5).
QUOTA_KINDS = (
    "burst",
    "window_5h",
    "weekly",
    "monthly",
    "balance",
    "auth",
    "unknown",
)

# How long a park of each kind lasts when the provider states no reset.
# None means "no reset on a timer": a balance refills only when topped up and
# an auth failure clears only when the credential is fixed, so neither may be
# released automatically. `unknown` gets one conservative hour — long enough
# not to be a retry storm, short enough that a misclassification is cheap.
_DEFAULT_PARK_SECONDS: dict[str, Optional[int]] = {
    "burst": 60,
    "window_5h": 5 * 3600,
    "weekly": 7 * 86400,
    "monthly": 30 * 86400,
    "balance": None,
    "auth": None,
    "unknown": 3600,
}

# "resets in 5 hours" / "try again in 42 minutes" / "retry after 30 seconds".
_STATED_RESET_RE = re.compile(
    r"(?:resets?|try again|retry)\s+(?:in|after)\s+(\d+)\s*"
    r"(second|minute|hour|day)s?",
    re.IGNORECASE,
)

_UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}

# Ordered most specific first; the first match wins. Each entry records the
# evidence it was written from so a future reader can retire it.
QUOTA_SIGNATURES: tuple[dict[str, Any], ...] = (
    {
        "harness": "agy",
        "kind": "balance",
        "pattern": re.compile(
            r"resource_exhausted|credits balance is too low|your ai credits balance",
            re.IGNORECASE,
        ),
        "source": "gh:#6366 recorded Agy rejections, 2026-12-29",
    },
    {
        "harness": "*",
        "kind": "balance",
        "pattern": re.compile(
            r"402\s+payment\s+required|usage balance exhausted|insufficient_quota"
            r"|balance is insufficient",
            re.IGNORECASE,
        ),
        "source": "gh:#6366 recorded Grok 402 rejections, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "monthly",
        "pattern": re.compile(r"monthly (?:spend )?limit|monthly quota", re.IGNORECASE),
        "source": "gh:#6366 recorded Claude 429 usage_limit_reached, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "weekly",
        "pattern": re.compile(r"weekly (?:spend )?limit|weekly quota", re.IGNORECASE),
        "source": "gh:#6366 audit of provider window vocabulary, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "window_5h",
        "pattern": re.compile(
            r"usage_limit_reached|usage limit reached|quota_exceeded", re.IGNORECASE
        ),
        "source": "gh:#6366 recorded Claude 429 usage_limit_reached, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "auth",
        "pattern": re.compile(
            r"authentication_error|invalid api key|401\s+unauthorized"
            r"|403\s+forbidden",
            re.IGNORECASE,
        ),
        "source": "gh:#6366 Gap 6 — auth must not be parked as quota, 2026-12-30",
    },
    {
        "harness": "*",
        "kind": "burst",
        "pattern": re.compile(
            r"rate limit exceeded|too many requests|rate_limit_error", re.IGNORECASE
        ),
        "source": "Microsoft retry-storm guidance cited in gh:#6366, 2026-12-30",
    },
)

# A status code counts only when it reads as a rejection line, not as prose.
_REJECTION_STATUS_RE = {
    429: re.compile(r"(?:^|[^0-9a-z])(?:http[/ ]?[\d.]*\s*)?429\b", re.IGNORECASE),
    402: re.compile(r"(?:^|[^0-9a-z])(?:http[/ ]?[\d.]*\s*)?402\b", re.IGNORECASE),
}


def _parse_retry_after(value, now: datetime) -> Optional[datetime]:
    """Resolve a Retry-After header to an absolute UTC instant.

    Accepts delta-seconds and an HTTP-date, per RFC 9110. Anything else is
    None: a header we cannot read must not become a fabricated reset time.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return now + timedelta(seconds=int(text))
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _stated_reset(text: str, now: datetime) -> Optional[datetime]:
    """Read a reset interval the provider stated in its own message."""
    match = _STATED_RESET_RE.search(text)
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2).lower()
    seconds = amount * _UNIT_SECONDS[unit]
    return now + timedelta(seconds=seconds)


def _default_next_eligible(kind: str, now: datetime) -> Optional[datetime]:
    seconds = _DEFAULT_PARK_SECONDS.get(kind)
    if seconds is None:
        return None
    return now + timedelta(seconds=seconds)


def classify_quota_failure(
    harness: str,
    log_text: Optional[str],
    *,
    status_code: Optional[int] = None,
    retry_after=None,
    now: Optional[datetime] = None,
) -> Optional[dict]:
    """Classify a harness rejection, or return None when it is not one.

    Returns a dict with:
      kind:              one of QUOTA_KINDS
      matched_signature: the pattern that matched, or a status-code marker
      next_eligible_at:  aware UTC datetime, or None for "no reset on a timer"
      reason:            a short, stable, operator-readable cause string

    `None` means "this is not a quota or billing rejection" — the caller must
    not park on it.
    """
    now = now or datetime.now(timezone.utc)
    text = log_text or ""
    if not text.strip():
        return None

    lowered_harness = (harness or "").strip().lower()
    for signature in QUOTA_SIGNATURES:
        if signature["harness"] not in ("*", lowered_harness):
            continue
        match = signature["pattern"].search(text)
        if not match:
            continue
        kind = signature["kind"]
        next_eligible = (
            _parse_retry_after(retry_after, now)
            or _stated_reset(text, now)
            or _default_next_eligible(kind, now)
        )
        return {
            "kind": kind,
            "matched_signature": signature["pattern"].pattern,
            "next_eligible_at": next_eligible,
            "reason": f"{kind}:{match.group(0).strip().lower()[:48]}",
        }

    # Body said nothing we recognise. A rejection status code on its own is
    # still evidence that the provider refused us, so park conservatively as
    # `unknown` rather than report the harness healthy.
    pattern = _REJECTION_STATUS_RE.get(status_code)
    if pattern and pattern.search(text):
        next_eligible = (
            _parse_retry_after(retry_after, now)
            or _stated_reset(text, now)
            or _default_next_eligible("unknown", now)
        )
        return {
            "kind": "unknown",
            "matched_signature": f"status:{status_code}",
            "next_eligible_at": next_eligible,
            "reason": f"unknown:http_{status_code}",
        }
    return None
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_classifier.py`
Expected: `12 passed`.

- [ ] **Step 5: Run the neighbouring suites for regressions**

Run: `pytest -q tests/test_provider_pool_preflight.py tests/test_agent_quota_tracking.py`
Expected: all pass; nothing imports the new module yet, so this is a baseline check.

- [ ] **Step 6: Commit**

```bash
git add synlynk/quota_classifier.py tests/test_quota_classifier.py
git commit -m "feat(quota): classify provider quota rejections by kind

P0 Task 1 of gh:#6400 (spec gh:#6366). Pure classifier over recorded real
error text: burst, window_5h, weekly, monthly, balance, auth, unknown.
Body first, status code second; an unreadable rejection is unknown, never
healthy.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 2: Park ledger — migration 67 and accessors

**Files:**
- Create: `synlynk/migrations/m0067_harness_parks.py`
- Modify: `synlynk/migrations/runner.py:16-66` (import block and `MIGRATIONS` list)
- Modify: `synlynk/db_schema.py:626-639` (after the `harness_reservations` DDL)
- Create: `synlynk/quota_parks.py`
- Test: `tests/test_quota_parks.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_parks.py`:

```python
"""Park ledger: one active park per harness+track, released at its reset.

P0 Task 2 of gh:#6400 (spec gh:#6366).
"""

from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota_parks import (
    active_park,
    list_active_parks,
    park_attempt_count,
    record_park,
    release_park,
)

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def test_migration_creates_the_parks_table(db_conn):
    row = db_conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harness_parks'"
    ).fetchone()
    assert row is not None


def test_record_park_then_read_it_back(db_conn):
    record_park(
        db_conn,
        harness="grok",
        kind="balance",
        reason="balance:402 payment required",
        matched_signature="402\\s+payment\\s+required",
        next_eligible_at=None,
        evidence_job_id="job-aaaaaaaa",
        now=NOW,
    )
    park = active_park(db_conn, "grok", now=NOW)
    assert park is not None
    assert park["kind"] == "balance"
    assert park["next_eligible_at"] is None
    assert park["evidence_job_id"] == "job-aaaaaaaa"
    assert park["attempts"] == 1


def test_a_park_is_scoped_to_one_track_not_the_whole_provider(db_conn):
    # oh-my-pi's warning, cited in gh:#6366: a provider-wide cooldown blocks
    # healthy sibling accounts. A park binds the account/model track only.
    record_park(
        db_conn, harness="agy", kind="balance", reason="balance:credits",
        matched_signature="credits balance is too low", next_eligible_at=None,
        track="gemini", now=NOW,
    )
    assert active_park(db_conn, "agy", track="gemini", now=NOW) is not None
    assert active_park(db_conn, "agy", track="claude_proxy", now=NOW) is None


def test_a_park_expires_on_read_once_its_reset_has_passed(db_conn):
    record_park(
        db_conn, harness="claude", kind="window_5h", reason="window_5h:usage limit",
        matched_signature="usage_limit_reached",
        next_eligible_at=NOW + timedelta(hours=5), now=NOW,
    )
    assert active_park(db_conn, "claude", now=NOW + timedelta(hours=4)) is not None
    assert active_park(db_conn, "claude", now=NOW + timedelta(hours=5, seconds=1)) is None


def test_a_balance_park_never_expires_on_a_timer(db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    assert active_park(db_conn, "grok", now=NOW + timedelta(days=400)) is not None


def test_a_second_rejection_increments_the_shared_attempt_budget(db_conn):
    for _ in range(3):
        record_park(
            db_conn, harness="grok", kind="balance", reason="balance:402",
            matched_signature="402", next_eligible_at=None, now=NOW,
        )
    assert park_attempt_count(db_conn, "grok", now=NOW) == 3
    rows = db_conn.execute(
        "SELECT COUNT(*) FROM harness_parks WHERE harness='grok' AND status='active'"
    ).fetchone()
    assert rows[0] == 1, "repeat rejections must update one park, not stack rows"


def test_a_longer_kind_replaces_a_shorter_one(db_conn):
    # A monthly cap discovered while a burst park is active must not be
    # released in 60 seconds.
    record_park(
        db_conn, harness="claude", kind="burst", reason="burst:rate limit",
        matched_signature="rate limit exceeded",
        next_eligible_at=NOW + timedelta(seconds=60), now=NOW,
    )
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )
    park = active_park(db_conn, "claude", now=NOW + timedelta(minutes=5))
    assert park["kind"] == "monthly"


def test_release_park_clears_it_and_records_who(db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    released = release_park(db_conn, "grok", released_by="operator", now=NOW)
    assert released == 1
    assert active_park(db_conn, "grok", now=NOW) is None
    row = db_conn.execute(
        "SELECT status, released_by FROM harness_parks WHERE harness='grok'"
    ).fetchone()
    assert row[0] == "released"
    assert row[1] == "operator"


def test_list_active_parks_returns_every_parked_harness(db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )
    parks = list_active_parks(db_conn, now=NOW)
    assert {p["harness"] for p in parks} == {"grok", "claude"}


def test_reads_do_not_fail_when_the_table_is_missing(db_conn):
    db_conn.execute("DROP TABLE harness_parks")
    db_conn.commit()
    assert active_park(db_conn, "grok") is None
    assert list_active_parks(db_conn) == []
    assert park_attempt_count(db_conn, "grok") == 0
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_parks.py`
Expected: collection error — `ModuleNotFoundError: No module named 'synlynk.quota_parks'`.

- [ ] **Step 3: Write the migration**

Create `synlynk/migrations/m0067_harness_parks.py`:

```python
"""Migration 67: harness_parks — backoff-until-reset ledger (gh:#6366 P0).

One active row per (harness, track) records why a harness is parked, which
signature classified it, and when it next becomes eligible. A NULL
`next_eligible_at` means "no reset on a timer" (a balance or an auth
failure) and is never released automatically.

Deliberately has no `pool` column: Decision 2's pool separation is phase P1
of gh:#6400 and will be added by a later migration as a nullable column, so
nothing here assumes a user has more than one pool.
"""

import sqlite3

from synlynk.migrations import Migration

_DDL = """
CREATE TABLE IF NOT EXISTS harness_parks (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    harness           TEXT NOT NULL,
    track             TEXT NOT NULL DEFAULT 'default',
    kind              TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active',
    reason            TEXT,
    matched_signature TEXT,
    evidence_job_id   TEXT,
    attempts          INTEGER NOT NULL DEFAULT 1,
    parked_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    next_eligible_at  TIMESTAMP,
    released_at       TIMESTAMP,
    released_by       TEXT
)
"""


def _up(conn: sqlite3.Connection) -> None:
    conn.execute(_DDL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_harness_parks_active "
        "ON harness_parks(harness, track, status)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_harness_parks_next_eligible "
        "ON harness_parks(next_eligible_at)"
    )
    # Partial unique index: at most one active park per harness+track, so a
    # repeat rejection updates the existing park instead of stacking rows.
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_harness_parks_one_active "
        "ON harness_parks(harness, track) WHERE status = 'active'"
    )


MIGRATION = Migration(
    version=67,
    name="harness_parks",
    up=_up,
)
```

- [ ] **Step 4: Register the migration**

In `synlynk/migrations/runner.py`, add the import directly after the `m0066` import line:

```python
from synlynk.migrations.m0067_harness_parks import MIGRATION as M0067
```

and append `M0067` to the `MIGRATIONS` list, on its own line after `M0066,`:

```python
    M0066,
    M0067,
]
```

- [ ] **Step 5: Add the fresh-DB DDL**

In `synlynk/db_schema.py`, immediately after the `idx_harness_reservations_harness` index line (currently line 638), insert:

```sql
-- Backoff ledger (gh:#6366 P0): one active row per (harness, track) records
-- why a harness is parked and when it is next eligible. NULL
-- next_eligible_at means "no reset on a timer" (balance, auth).
CREATE TABLE IF NOT EXISTS harness_parks (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    harness           TEXT NOT NULL,
    track             TEXT NOT NULL DEFAULT 'default',
    kind              TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active',
    reason            TEXT,
    matched_signature TEXT,
    evidence_job_id   TEXT,
    attempts          INTEGER NOT NULL DEFAULT 1,
    parked_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    next_eligible_at  TIMESTAMP,
    released_at       TIMESTAMP,
    released_by       TEXT
);
CREATE INDEX IF NOT EXISTS idx_harness_parks_active ON harness_parks(harness, track, status);
CREATE INDEX IF NOT EXISTS idx_harness_parks_next_eligible ON harness_parks(next_eligible_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_harness_parks_one_active
    ON harness_parks(harness, track) WHERE status = 'active';
```

- [ ] **Step 6: Write the accessors**

Create `synlynk/quota_parks.py`:

```python
"""Park ledger accessors: record, read, and release a harness park.

P0 of gh:#6366 / umbrella gh:#6400. Kept out of synlynk/quota.py, which is
already long and owns headroom arithmetic; this module owns only the
backoff-until-reset ledger (`harness_parks`, migration 67).

Every read is defensive: an older state.db without the table must degrade to
"not parked" rather than hard-block dispatch, exactly as the quota gate's own
degraded mode does.
"""

import sqlite3
from datetime import datetime, timezone
from typing import Optional

# Longest-lasting kind wins when a new rejection arrives while a park is
# already active: discovering a monthly cap during a burst park must not be
# released in 60 seconds.
_KIND_SEVERITY = {
    "burst": 1,
    "unknown": 2,
    "window_5h": 3,
    "weekly": 4,
    "monthly": 5,
    "auth": 6,
    "balance": 7,
}


def _now(now: Optional[datetime]) -> datetime:
    return now or datetime.now(timezone.utc)


def _to_text(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _from_text(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _table_exists(conn) -> bool:
    try:
        return (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harness_parks'"
            ).fetchone()
            is not None
        )
    except sqlite3.Error:
        return False


def _row_to_park(row) -> dict:
    return {
        "id": row[0],
        "harness": row[1],
        "track": row[2],
        "kind": row[3],
        "reason": row[4],
        "matched_signature": row[5],
        "evidence_job_id": row[6],
        "attempts": int(row[7] or 0),
        "parked_at": row[8],
        "next_eligible_at": _from_text(row[9]),
    }


_SELECT = (
    "SELECT id, harness, track, kind, reason, matched_signature, evidence_job_id, "
    "attempts, parked_at, next_eligible_at FROM harness_parks"
)


def record_park(
    conn,
    harness: str,
    kind: str,
    reason: Optional[str],
    matched_signature: Optional[str],
    next_eligible_at: Optional[datetime],
    *,
    track: str = "default",
    evidence_job_id: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[int]:
    """Park `harness` on `track` until `next_eligible_at` (None = no timer).

    An existing active park for the same harness+track is updated, not
    duplicated: `attempts` increments (the shared retry budget), and the kind
    is upgraded only when the new one is at least as severe.

    Returns the park row id, or None when the ledger is unavailable.
    """
    if not harness or not _table_exists(conn):
        return None
    moment = _now(now)
    existing = conn.execute(
        _SELECT + " WHERE harness=? AND track=? AND status='active'",
        (harness, track),
    ).fetchone()
    if existing:
        park = _row_to_park(existing)
        keep_existing = _KIND_SEVERITY.get(kind, 0) < _KIND_SEVERITY.get(park["kind"], 0)
        new_kind = park["kind"] if keep_existing else kind
        new_eligible = park["next_eligible_at"] if keep_existing else next_eligible_at
        conn.execute(
            "UPDATE harness_parks SET kind=?, reason=?, matched_signature=?, "
            "evidence_job_id=COALESCE(?, evidence_job_id), attempts=attempts+1, "
            "next_eligible_at=? WHERE id=?",
            (
                new_kind,
                park["reason"] if keep_existing else reason,
                park["matched_signature"] if keep_existing else matched_signature,
                evidence_job_id,
                _to_text(new_eligible),
                park["id"],
            ),
        )
        conn.commit()
        return park["id"]
    cursor = conn.execute(
        "INSERT INTO harness_parks (harness, track, kind, status, reason, "
        "matched_signature, evidence_job_id, attempts, parked_at, next_eligible_at) "
        "VALUES (?, ?, ?, 'active', ?, ?, ?, 1, ?, ?)",
        (
            harness, track, kind, reason, matched_signature, evidence_job_id,
            _to_text(moment), _to_text(next_eligible_at),
        ),
    )
    conn.commit()
    return cursor.lastrowid


def active_park(
    conn, harness: str, *, track: str = "default", now: Optional[datetime] = None
) -> Optional[dict]:
    """The active park for `harness` on `track`, or None.

    Expiry is lazy, matching `_open_reservations_sum`: a park whose
    `next_eligible_at` has passed reads as absent without a write, so an
    ordinary dispatch never pays for a sweep.
    """
    if not harness or not _table_exists(conn):
        return None
    try:
        row = conn.execute(
            _SELECT + " WHERE harness=? AND track=? AND status='active'",
            (harness, track),
        ).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    park = _row_to_park(row)
    eligible = park["next_eligible_at"]
    if eligible is not None and eligible <= _now(now):
        return None
    return park


def list_active_parks(conn, *, now: Optional[datetime] = None) -> list:
    """Every unexpired active park, for the read surfaces."""
    if not _table_exists(conn):
        return []
    try:
        rows = conn.execute(
            _SELECT + " WHERE status='active' ORDER BY harness, track"
        ).fetchall()
    except sqlite3.Error:
        return []
    moment = _now(now)
    parks = []
    for row in rows:
        park = _row_to_park(row)
        eligible = park["next_eligible_at"]
        if eligible is not None and eligible <= moment:
            continue
        parks.append(park)
    return parks


def park_attempt_count(
    conn, harness: str, *, track: str = "default", now: Optional[datetime] = None
) -> int:
    """The shared retry budget: rejections observed against the active park."""
    park = active_park(conn, harness, track=track, now=now)
    return park["attempts"] if park else 0


def release_park(
    conn,
    harness: str,
    *,
    track: Optional[str] = None,
    kind: Optional[str] = None,
    released_by: str = "auto",
    now: Optional[datetime] = None,
) -> int:
    """Release active parks for `harness`; returns how many were released.

    `track=None` releases every track for the harness — the operator's
    "this park is wrong, clear it" path.
    """
    if not harness or not _table_exists(conn):
        return 0
    clauses = ["harness=?", "status='active'"]
    params: list = [harness]
    if track is not None:
        clauses.append("track=?")
        params.append(track)
    if kind is not None:
        clauses.append("kind=?")
        params.append(kind)
    cursor = conn.execute(
        "UPDATE harness_parks SET status='released', released_at=?, released_by=? "
        "WHERE " + " AND ".join(clauses),
        [_to_text(_now(now)), released_by] + params,
    )
    conn.commit()
    return cursor.rowcount or 0
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_parks.py`
Expected: `11 passed`.

- [ ] **Step 8: Verify the migration applies to an existing database**

Run: `pytest -q -k migration`
Expected: every collected test passes, and no new `Migration NN name mismatch` warning appears for version 67. (Versions 44 and 52 already warn on this workspace — see Risks.)

- [ ] **Step 9: Commit**

```bash
git add synlynk/migrations/m0067_harness_parks.py synlynk/migrations/runner.py \
        synlynk/db_schema.py synlynk/quota_parks.py tests/test_quota_parks.py
git commit -m "feat(quota): add the harness park ledger (migration 67)

P0 Task 2 of gh:#6400 (spec gh:#6366). One active park per harness+track,
lazy expiry on read, NULL next_eligible_at for kinds with no timer, and a
shared per-harness attempt budget. No pool column: Decision 2 is P1.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 3: Park on an observed rejection, and name the kind in the job summary

**Files:**
- Modify: `synlynk/dispatch.py:3003-3038` (`_log_is_provider_quota_exhausted`, `_record_provider_quota_exhaustion`)
- Modify: `synlynk/dispatch.py:3090-3125` (`_format_job_summary`'s `provider_rejected` block)
- Test: `tests/test_quota_park_on_rejection.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_park_on_rejection.py`:

```python
"""An observed provider rejection parks the harness by kind (gh:#6366 P0 T3)."""

from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.dispatch import _format_job_summary, _record_provider_quota_exhaustion
from synlynk.quota_parks import active_park

GROK_402 = "error: 402 Payment Required: Grok Build usage balance exhausted"
CLAUDE_MONTHLY = (
    '{"type":"error","error":{"type":"usage_limit_reached",'
    '"message":"You have reached your monthly spend limit."}}'
)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def test_a_402_rejection_parks_the_harness_as_balance(project_dir, db_conn, monkeypatch):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    _record_provider_quota_exhaustion("grok", log_text=GROK_402, job_id="job-aaaaaaaa")

    park = active_park(db_conn, "grok")
    assert park is not None
    assert park["kind"] == "balance"
    assert park["next_eligible_at"] is None
    assert park["evidence_job_id"] == "job-aaaaaaaa"


def test_a_monthly_cap_does_not_zero_only_the_5h_window(project_dir, db_conn, monkeypatch):
    # The 2026-12-30 bug: a monthly cap was recorded by zeroing the 5h window,
    # so the queue was released five hours later into the same wall.
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    _record_provider_quota_exhaustion("claude", log_text=CLAUDE_MONTHLY, job_id="job-bbbbbbbb")

    park = active_park(db_conn, "claude")
    assert park["kind"] == "monthly"
    assert park["next_eligible_at"] > datetime.now(timezone.utc) + timedelta(days=20)


def test_an_ordinary_failure_parks_nothing(project_dir, db_conn, monkeypatch):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)

    _record_provider_quota_exhaustion("claude", log_text="AssertionError: nope", job_id="job-cc")

    assert active_park(db_conn, "claude") is None


def test_the_job_summary_names_the_kind_and_the_next_eligible_time():
    summary = _format_job_summary(
        "job-aaaaaaaa", "grok", None, exit_code=1, duration_s=4.0,
        in_tokens=10, out_tokens=5, cost_usd=0.01, log_text=GROK_402,
    )
    assert "QUOTA_EXHAUSTED" in summary
    assert "balance" in summary
    # A balance has no reset; the summary must say so rather than imply a wait.
    assert "no reset until topped up" in summary


def test_the_job_summary_still_reports_partial_work():
    summary = _format_job_summary(
        "job-aaaaaaaa", "grok", None, exit_code=1, duration_s=4.0,
        in_tokens=10, out_tokens=5, cost_usd=0.01,
        files_touched=["synlynk/quota.py"], log_text=GROK_402,
    )
    assert "partial work, 1 files" in summary


def test_log_is_provider_quota_exhausted_still_matches_the_agy_phrases():
    # Back-compat: sentinel.py and the summary path both still call it.
    from synlynk.dispatch import _log_is_provider_quota_exhausted

    assert _log_is_provider_quota_exhausted("RESOURCE_EXHAUSTED") is True
    assert _log_is_provider_quota_exhausted(GROK_402) is True
    assert _log_is_provider_quota_exhausted("AssertionError") is False
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_park_on_rejection.py`
Expected: FAIL — `_record_provider_quota_exhaustion() got an unexpected keyword argument 'log_text'`, and the summary assertions fail because the label carries no kind.

- [ ] **Step 3: Widen the detector and park on classification**

In `synlynk/dispatch.py`, replace `_log_is_provider_quota_exhausted` and `_record_provider_quota_exhaustion` (lines 3003-3038) with:

```python
def _log_is_provider_quota_exhausted(log_text: Optional[str]) -> bool:
    """True when a harness log shows a provider credit or quota rejection.

    A bare HTTP 429 is not enough: job logs mention that status for unrelated
    retries. Delegates to the classifier (gh:#6366) so one signature table
    serves both this boolean and the park ledger; the three original Agy
    phrases are retained there as signatures.
    """
    from synlynk.quota_classifier import classify_quota_failure

    return classify_quota_failure("", log_text) is not None


def _quota_rejection_kind(agent: str, log_text: Optional[str]) -> Optional[dict]:
    """Classify a rejection for this agent, or None when it is not one."""
    from synlynk.quota_classifier import classify_quota_failure

    return classify_quota_failure(agent or "", log_text)


def _record_provider_quota_exhaustion(
    agent: str, log_text: Optional[str] = None, job_id: Optional[str] = None
) -> None:
    """Park the harness by the kind the rejection actually was.

    Replaces the previous blunt "zero the 5h window" response, which told the
    scheduler a monthly cap would clear in five hours (gh:#6366). The 5h
    window is still zeroed for a `window_5h` kind, where that was the correct
    reading. A ledger failure must never hide the job summary.
    """
    if not agent:
        return
    try:
        classification = _quota_rejection_kind(agent, log_text)
        if classification is None:
            return
        get_db = _pkg("_get_db")
        if not get_db:
            return
        from synlynk.quota import resolve_harness_track
        from synlynk.quota_parks import record_park

        conn = get_db()
        try:
            record_park(
                conn,
                harness=agent,
                kind=classification["kind"],
                reason=classification["reason"],
                matched_signature=classification["matched_signature"],
                next_eligible_at=classification["next_eligible_at"],
                track=resolve_harness_track(agent, None),
                evidence_job_id=job_id,
            )
            if classification["kind"] == "window_5h":
                from synlynk.quota import _force_exhaust_quota

                _force_exhaust_quota(conn, agent, "5h")
        finally:
            conn.close()
    except Exception:
        return
```

- [ ] **Step 4: Pass the job id at the call sites**

`_record_provider_quota_exhaustion` is called from `synlynk/dispatch.py` in the completion path (near the `_log_is_provider_quota_exhausted` checks around lines 3106 and 3245). At each call site, replace the bare call with the classified form, keeping the surrounding condition unchanged:

```python
_record_provider_quota_exhaustion(agent, log_text=log_text, job_id=job_id)
```

If a call site has no `job_id` in scope, pass `job_id=None` rather than inventing one. Confirm you found them all with `grep -n "_record_provider_quota_exhaustion" synlynk/*.py`.

- [ ] **Step 5: Name the kind in the summary label**

In `_format_job_summary` (`synlynk/dispatch.py`, the `provider_rejected` block around lines 3090-3125), replace the `if status_label is None and provider_rejected:` block with:

```python
    classification = (
        _quota_rejection_kind(agent, log_text) if provider_rejected else None
    )
    if status_label is None and provider_rejected:
        kind = (classification or {}).get("kind", "unknown")
        next_eligible = (classification or {}).get("next_eligible_at")
        when = (
            f"next eligible {next_eligible.isoformat()}"
            if next_eligible is not None
            else "no reset until topped up"
        )
        if files_touched:
            status_label = (
                f"QUOTA_EXHAUSTED [{kind}] (partial work, {len(files_touched)} files)"
            )
            note = note or (
                f"provider rejected the job: {kind}; {when}; "
                "touched files in the worktree are partial and unusable"
            )
        else:
            status_label = f"QUOTA_EXHAUSTED [{kind}] (no files written)"
            note = note or (
                f"provider rejected the job before any file was written: {kind}; {when}"
            )
```

Leave the `provider_rejected` computation itself (which calls `_log_is_provider_quota_exhausted`) exactly as it is.

- [ ] **Step 6: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_park_on_rejection.py`
Expected: `6 passed`.

- [ ] **Step 7: Run the dispatch and quota suites for regressions**

Run: `pytest -q tests/test_provider_pool_preflight.py tests/test_agent_quota_tracking.py tests/test_quota_classifier.py tests/test_quota_parks.py`
Expected: all pass. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 8: Commit**

```bash
git add synlynk/dispatch.py tests/test_quota_park_on_rejection.py
git commit -m "feat(quota): park a harness by rejection kind instead of zeroing 5h

P0 Task 3 of gh:#6400 (spec gh:#6366). An observed rejection is classified
and recorded as a park; only a window_5h kind still zeroes the 5h window.
The job summary names the kind and the next eligible time.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 4: Enforce the park at preflight, including under `--force-harness`

**Files:**
- Modify: `synlynk/quota.py:1121-1168` (`provider_pool_preflight`)
- Modify: `synlynk/dispatch.py:5903-5978` (the preflight call and the exhausted branch)
- Modify: `synlynk/cli.py:1474-1487` (new `--override-quota-park` flag on `dispatch`)
- Test: `tests/test_quota_park_preflight.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_park_preflight.py`:

```python
"""A park blocks preflight, survives --force-harness, yields to the override.

P0 Task 4 of gh:#6400 (spec gh:#6366), Decision 3A.
"""

from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota import provider_pool_preflight
from synlynk.quota_parks import record_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def _healthy_window(conn, harness):
    sl._upsert_agent_quota(
        harness, "5h", limit_tokens=500_000, used_tokens=0,
        track="default", model="unknown", unit="tokens", conn=conn,
    )


def test_a_parked_harness_is_exhausted_even_with_full_headroom(db_conn):
    _healthy_window(db_conn, "grok")
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402 payment required",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )

    status = provider_pool_preflight(db_conn, "grok", None, estimated_tokens=1_000)

    assert status["status"] == "exhausted"
    assert status["reason"] == "quota_parked:balance"
    assert status["degraded"] is False
    assert status["park"]["kind"] == "balance"
    assert status["park"]["next_eligible_at"] is None


def test_the_park_reason_carries_the_next_eligible_time(db_conn):
    _healthy_window(db_conn, "claude")
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )

    status = provider_pool_preflight(db_conn, "claude", None, estimated_tokens=1_000)

    assert status["reason"] == "quota_parked:monthly"
    assert status["park"]["next_eligible_at"] == NOW + timedelta(days=30)


def test_an_expired_park_stops_blocking_without_a_sweep(db_conn):
    _healthy_window(db_conn, "claude")
    record_park(
        db_conn, harness="claude", kind="burst", reason="burst:rate limit",
        matched_signature="rate limit exceeded",
        next_eligible_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    status = provider_pool_preflight(db_conn, "claude", None, estimated_tokens=1_000)

    assert status["status"] == "ok"


def test_an_unparked_harness_is_unaffected(db_conn):
    _healthy_window(db_conn, "codex")
    status = provider_pool_preflight(db_conn, "codex", None, estimated_tokens=1_000)
    assert status["status"] == "ok"
    assert "park" not in status


def test_the_override_flag_lets_an_owner_past_a_park(db_conn):
    _healthy_window(db_conn, "grok")
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )

    status = provider_pool_preflight(
        db_conn, "grok", None, estimated_tokens=1_000, override_park=True
    )

    assert status["status"] == "ok"
    assert status["park_overridden"] is True


def test_dispatch_exposes_the_override_as_an_explicit_flag():
    # --force-harness must NOT bypass a park (Decision 3A); only an explicit,
    # owner-approved override may.
    from synlynk.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(
        ["dispatch", "grok", "--task", "t", "--force-harness", "--override-quota-park"]
    )
    assert args.force_agent is True
    assert args.override_quota_park is True

    args = parser.parse_args(["dispatch", "grok", "--task", "t", "--force-harness"])
    assert args.override_quota_park is False
```

If `synlynk.cli` exposes its parser under a different name than `build_parser`, import whatever the module already uses (find it with `grep -n "def .*parser" synlynk/cli.py | head`) and keep the assertions unchanged.

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_park_preflight.py`
Expected: FAIL — `provider_pool_preflight() got an unexpected keyword argument 'override_park'`, and the parked-harness tests report `status == "ok"`.

- [ ] **Step 3: Consult the park ledger in preflight**

In `synlynk/quota.py`, change `provider_pool_preflight`'s signature and insert the park check as its first action:

```python
def provider_pool_preflight(
    conn,
    harness: str,
    model: Optional[str],
    estimated_tokens: Optional[int],
    estimated_requests: int = 1,
    override_park: bool = False,
) -> dict:
    """Check the park ledger, the resolved model track, reservations, credits.

    A park (gh:#6366 P0) is checked first and is decisive: a harness the
    provider has refused must not be admitted on stale headroom, however much
    the window claims to have. `override_park=True` is the owner's explicit,
    per-invocation escape hatch (`--override-quota-park`); `--force-harness`
    deliberately does *not* set it.

    Subscription headroom is read for the harness track of ``model``
    (gh:#5012). An empty or expired credit pool blocks even when the token
    window still has headroom. Unknown quota with no credit rows stays
    degraded.
    """
    track = resolve_harness_track(harness, model)
    from synlynk.quota_parks import active_park

    park = active_park(conn, harness, track=track)
    if park is not None and not override_park:
        return {
            "status": "exhausted",
            "state": QUOTA_STATE_FRESH,
            "headroom": 0,
            "unit": "tokens",
            "degraded": False,
            "reason": f"quota_parked:{park['kind']}",
            "track": track,
            "park": park,
        }
    status_fn = _pkg("_quota_status_for_agent") or _quota_status_for_agent
```

Then, immediately before the existing final `return status`, add:

```python
    if park is not None and override_park:
        status["park_overridden"] = True
        status["park"] = park
```

and leave the rest of the body unchanged. The override path simply falls through to the ordinary headroom read, so `test_the_override_flag_lets_an_owner_past_a_park` gets `status == "ok"` from the healthy 5h window the test seeds.

- [ ] **Step 4: Thread the flag through dispatch**

In `synlynk/dispatch.py`, add `override_quota_park: bool = False` to `dispatch_agent`'s signature next to `force_agent`, pass it through the intermediate wrappers that already forward `force_agent` (around lines 2546/2576, 5199, 5365, 5575, 6150, 7030 — confirm with `grep -n "force_agent=" synlynk/dispatch.py`), and change the preflight call (line ~5907) to:

```python
            qstatus = provider_pool_preflight(
                dconn, agent, model, _weighted_est_tokens,
                override_park=override_quota_park,
            )
```

In the exhausted branch, prefer the park's own next-eligible time over a quota row's `reset_at`, and name the park in `blocked_reason`:

```python
        if qstatus.get("status") == "exhausted":
            park = qstatus.get("park")
            reset_at = None
            if park and park.get("next_eligible_at") is not None:
                reset_at = park["next_eligible_at"].isoformat()
            if reset_at is None:
                rows_fn = _pkg("_read_agent_quota_rows")
                if rows_fn:
                    for _r in rows_fn(dconn, agent) or []:
                        if _r.get("reset_at"):
                            reset_at = _r["reset_at"]
                            break
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
            reason = qstatus.get("reason") or ""
            if reason.startswith("quota_parked:"):
                blocked_reason = reason
            elif reason == "credit_pool_exhausted":
                blocked_reason = "credit_pool_exhausted"
            else:
                blocked_reason = "quota_exhausted"
```

Leave everything after `blocked_reason` in that branch unchanged — the review-fallback path, the queued-job insert, and the `{"deferred": True, ...}` return all already read `blocked_reason` and `reset_at`.

- [ ] **Step 5: Add the CLI flag**

In `synlynk/cli.py`, directly after the `--force-harness` argument (line ~1474), add:

```python
    dispatch_parser.add_argument(
        "--override-quota-park", action="store_true", dest="override_quota_park",
        help="Owner-approved override: dispatch to a harness that is parked for "
             "quota or billing exhaustion anyway (gh:#6366). --force-harness "
             "deliberately does NOT bypass a park.",
    )
```

and pass `override_quota_park=getattr(args, "override_quota_park", False)` wherever the `dispatch` command branch already passes `force_agent=args.force_agent` into `dispatch_agent`.

- [ ] **Step 6: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_park_preflight.py`
Expected: `6 passed`.

- [ ] **Step 7: Run the dispatch, quota and CLI suites**

Run: `pytest -q tests/test_provider_pool_preflight.py tests/test_agent_quota_tracking.py tests/test_agent_cli.py tests/test_quota_parks.py tests/test_quota_park_on_rejection.py`
Expected: all pass. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 8: Commit**

```bash
git add synlynk/quota.py synlynk/dispatch.py synlynk/cli.py tests/test_quota_park_preflight.py
git commit -m "feat(quota): block dispatch to a parked harness until its reset

P0 Task 4 of gh:#6400 (spec gh:#6366), Decision 3A. The park ledger is
consulted before any headroom arithmetic; --force-harness no longer gets a
job past it, and a new --override-quota-park is the explicit owner escape
hatch. blocked_reason now carries quota_parked:<kind>.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 5: Show the cause on jobs, status, quota and logs

**Files:**
- Modify: `synlynk/jobs.py:7169-7176` (the `blocked_by_job` query) and `:7287-7289` (the cause line)
- Modify: `synlynk/status.py:576-584` (after the quota-calibration warning)
- Modify: `synlynk/quota.py:314-406` (`cmd_quota`)
- Modify: `synlynk/logs.py:87-99` (`cmd_logs`'s log-file resolution)
- Test: `tests/test_quota_show_cause.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_quota_show_cause.py`:

```python
"""The cause of a park is visible on jobs, status, quota and logs.

P0 Task 5 of gh:#6400 (spec gh:#6366), Decision 7 "show the cause".
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota_parks import record_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def db_conn(tmp_path):
    conn = sl._get_db(str(tmp_path / "state.db"))
    try:
        yield conn
    finally:
        conn.close()


def test_cmd_quota_prints_the_park_kind_and_next_eligible(project_dir, db_conn, monkeypatch, capsys):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    monkeypatch.setattr(
        "synlynk.quota.refresh_agent_quotas_from_telemetry", lambda *a, **k: None
    )
    sl._upsert_agent_quota(
        "grok", "5h", limit_tokens=500_000, used_tokens=0,
        track="default", model="unknown", unit="tokens", conn=db_conn,
    )
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402 payment required",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )

    from synlynk.quota import cmd_quota

    cmd_quota()
    out = capsys.readouterr().out

    assert "PARKED" in out
    assert "balance" in out
    assert "no reset until topped up" in out


def test_cmd_quota_json_includes_the_park(project_dir, db_conn, monkeypatch, capsys):
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    monkeypatch.setattr(
        "synlynk.quota.refresh_agent_quotas_from_telemetry", lambda *a, **k: None
    )
    sl._upsert_agent_quota(
        "claude", "5h", limit_tokens=500_000, used_tokens=0,
        track="default", model="unknown", unit="tokens", conn=db_conn,
    )
    record_park(
        db_conn, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )

    from synlynk.quota import cmd_quota

    cmd_quota(json_output=True)
    payload = json.loads(capsys.readouterr().out)
    claude = next(a for a in payload["agents"] if a["agent"] == "claude")
    assert claude["park"]["kind"] == "monthly"
    assert claude["park"]["next_eligible_at"].startswith("2027-01-29")


def test_status_lists_every_parked_harness(project_dir, db_conn):
    record_park(
        db_conn, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.status import _format_park_lines

    lines = _format_park_lines(db_conn)
    assert any("grok" in line and "balance" in line for line in lines)


def test_status_says_nothing_when_no_harness_is_parked(project_dir, db_conn):
    from synlynk.status import _format_park_lines

    assert _format_park_lines(db_conn) == []


def test_jobs_renders_a_quota_parked_blocked_reason(project_dir, db_conn, monkeypatch, capsys):
    db_conn.execute(
        "INSERT INTO daemon_jobs (job_id, agent, task, status, priority, depends_on, "
        "enqueued_at, blocked_reason) VALUES (?,?,?,?,?,?,?,?)",
        ("job-aaaaaaaa", "grok", "review PR", "queued", 5, "[]",
         "2026-12-30T12:00:00", "quota_parked:balance"),
    )
    db_conn.commit()
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: db_conn)
    monkeypatch.setattr(db_conn, "close", lambda: None)
    monkeypatch.setattr("synlynk.jobs._reconcile_typed_purpose", lambda *a, **k: None)
    monkeypatch.setattr(sl, "_reconcile_daemon_jobs", lambda *a, **k: None)

    from synlynk.jobs import cmd_jobs

    cmd_jobs(all_jobs=True)
    out = capsys.readouterr().out
    assert "quota_parked:balance" in out


def test_cmd_logs_falls_back_to_the_workspace_log_directory(project_dir, monkeypatch, capsys):
    # gh:#6366: after the worktree was removed, the only surviving copy of the
    # cause lived in the main repo's .synlynk/logs and `synlynk logs` could
    # not find it.
    logs_dir = project_dir / ".synlynk" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "job-aaaaaaaa.log").write_text("402 Payment Required: usage balance exhausted\n")

    monkeypatch.setattr(
        sl, "_load_jobs",
        lambda *a, **k: [{
            "id": "job-aaaaaaaa", "agent": "grok",
            "log_file": "/nonexistent/worktree/.synlynk/logs/job-aaaaaaaa.log",
            "log_file_durable": "",
        }],
    )

    from synlynk.logs import cmd_logs

    cmd_logs("job-aaaaaaaa")
    out = capsys.readouterr().out
    assert "usage balance exhausted" in out
    assert "Log file not found" not in out


def test_cmd_logs_rejects_an_unsafe_job_id_in_the_fallback(project_dir, monkeypatch, capsys):
    monkeypatch.setattr(
        sl, "_load_jobs",
        lambda *a, **k: [{
            "id": "../../etc/passwd", "agent": "grok",
            "log_file": "", "log_file_durable": "",
        }],
    )

    from synlynk.logs import cmd_logs

    cmd_logs("../../etc/passwd")
    assert "Log file not found" in capsys.readouterr().out
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_show_cause.py`
Expected: FAIL — `ImportError: cannot import name '_format_park_lines' from 'synlynk.status'`, plus a missing `PARKED` line and the log fallback not finding the file.

- [ ] **Step 3: Show the park in `synlynk quota`**

In `synlynk/quota.py`'s `cmd_quota`, inside the `for name in agents:` loop, after `status = _quota_status_for_agent(conn, name)`, add:

```python
            from synlynk.quota_parks import active_park

            park = active_park(conn, name, track=resolve_harness_track(name, None))
```

and add a `"park"` key to the appended report dict:

```python
                "park": None if park is None else {
                    "kind": park["kind"],
                    "reason": park["reason"],
                    "attempts": park["attempts"],
                    "next_eligible_at": (
                        None if park["next_eligible_at"] is None
                        else park["next_eligible_at"].isoformat()
                    ),
                },
```

In the text renderer, replace the `if not windows:` early-continue:

```python
        if not windows:
            print(f"  {name:10s}  (no rows — degraded/unknown for stage-2 gate)")
            continue
```

with a version that still shows a park when there are no quota rows:

```python
        park = entry.get("park")
        park_line = None
        if park:
            when = park["next_eligible_at"] or "no reset until topped up"
            park_line = (
                f"    PARKED [{park['kind']}]  {park['reason']}  "
                f"next eligible: {when}  (rejections: {park['attempts']})"
            )
        if not windows:
            print(f"  {name:10s}  (no rows — degraded/unknown for stage-2 gate)")
            if park_line:
                print(park_line)
            continue
```

and immediately after the existing `print(f"  {name:10s}  status={st}{deg}  min_headroom={mh_s}")` line, add:

```python
        if park_line:
            print(park_line)
```

Finally, relax the early return so a park is never silently swallowed — change

```python
    if not report or all(not a["windows"] for a in report):
```

to

```python
    if not report or all(not a["windows"] and not a.get("park") for a in report):
```

- [ ] **Step 4: Show parked harnesses in `synlynk status`**

In `synlynk/status.py`, add this module-level helper above `cmd_status`:

```python
def _format_park_lines(db_conn) -> list:
    """Operator-readable lines for every harness parked for quota (gh:#6366)."""
    if db_conn is None:
        return []
    from synlynk.quota_parks import list_active_parks

    lines = []
    for park in list_active_parks(db_conn):
        when = (
            park["next_eligible_at"].isoformat()
            if park["next_eligible_at"] is not None
            else "no reset until topped up"
        )
        lines.append(
            f"  ⛔ {park['harness']} ({park['track']}) parked [{park['kind']}] — "
            f"{park['reason']} — next eligible: {when} "
            f"(rejections: {park['attempts']})"
        )
    if lines:
        lines.insert(0, "Quota parks:")
    return lines
```

and in the text branch of `cmd_status`, directly after the quota-calibration warning block, add:

```python
        extra_lines.extend(_format_park_lines(db_conn))
```

- [ ] **Step 5: Show the park cause on `synlynk jobs`**

In `synlynk/jobs.py`, widen the `blocked_by_job` query (line ~7170) so queued park-blocked jobs are included, not only `failed` `PREFLIGHT_BLOCKED` ones:

```python
            if "blocked_reason" in job_cols:
                blocked_by_job = dict(conn.execute(
                    "SELECT job_id, blocked_reason FROM daemon_jobs "
                    "WHERE (status='failed' AND blocked_reason LIKE ?) "
                    "   OR (blocked_reason LIKE 'quota_parked:%') "
                    "   OR (blocked_reason IN ('quota_exhausted', 'credit_pool_exhausted'))",
                    (f"{PREFLIGHT_BLOCKED}:%",),
                ))
```

and extend the render line (currently `print(f"    {blocked_by_job[job_id]}")`, line ~7288) to point at the new command:

```python
            if job_id in blocked_by_job:
                detail = blocked_by_job[job_id]
                if detail.startswith("quota_parked:"):
                    detail = f"⛔ {detail} — see `synlynk quota parks`"
                print(f"    {detail}")
```

- [ ] **Step 6: Make `cmd_logs` fall back to the workspace log directory**

In `synlynk/logs.py`, replace the log-file resolution block inside `cmd_logs` with:

```python
    log_file = job.get("log_file", "")
    if not log_file or not os.path.exists(log_file):
        log_file = _resolve_durable_log(job, job_id)
        if not log_file:
            print(f"Log file not found for job {job_id}.")
            return
```

and add this helper above `cmd_logs`:

```python
_SAFE_JOB_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _resolve_durable_log(job: dict, job_id: str) -> str:
    """Find a job's log outside its (possibly removed) worktree.

    gh:#6366: after a worktree was pruned, the only surviving copy of the
    rejection text was in the main workspace's `.synlynk/logs/`, and
    `synlynk logs --job` reported "log file not found" — which is why the
    2026-12-30 cause was invisible. Checks the recorded durable pointer
    first, then the two conventional workspace log directories.

    `job_id` is caller-supplied and only trusted as one safe path component
    (same rule as jobs._preserve_job_log, gh:#6170).
    """
    durable = job.get("log_file_durable", "")
    if durable and os.path.exists(durable):
        return durable
    if not job_id or not _SAFE_JOB_ID_RE.match(job_id):
        return ""
    candidates = [os.path.join(os.getcwd(), ".synlynk", "logs", f"{job_id}.log")]
    try:
        from synlynk.daemon import _daemon_state_path

        candidates.append(os.path.join(_daemon_state_path("logs"), f"{job_id}.log"))
    except Exception:
        pass
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return ""
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_show_cause.py`
Expected: `7 passed`.

- [ ] **Step 8: Run the affected suites**

First find the existing suites for these modules:

Run: `ls tests/ | grep -E "jobs|status|logs"`

Then run the new file plus whatever that lists, for example:

Run: `pytest -q tests/test_quota_show_cause.py tests/test_quota_park_preflight.py tests/test_agent_quota_tracking.py`
Expected: all pass, plus every jobs/status/logs suite the `ls` turned up. If the output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep the exit code and last 30 lines.

- [ ] **Step 9: Commit**

```bash
git add synlynk/quota.py synlynk/status.py synlynk/jobs.py synlynk/logs.py \
        tests/test_quota_show_cause.py
git commit -m "feat(quota): show the park cause on jobs, status, quota and logs

P0 Task 5 of gh:#6400 (spec gh:#6366), Decision 7 'show the cause'. Each
surface now names the kind, the reason and the next eligible time, and
synlynk logs --job finds a log left behind by a removed worktree.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 6: `synlynk quota parks` / `synlynk quota unpark`, taxonomy and regenerated docs

Once dispatch hard-blocks on a park, an operator needs a way to see every park and to clear a wrong one. This task adds the two read/clear commands, their taxonomy entries, and the regenerated command docs.

**Files:**
- Modify: `synlynk/quota.py` (add `cmd_quota_parks`, `cmd_quota_unpark`)
- Modify: `synlynk/cli.py:2296` (two subparsers, after `federated_parser`) and `:4405-4450` (the `quota` command branch)
- Modify: `synlynk/taxonomy.py:742-753` (two entries after `quota federated`)
- Modify: `docs/reference/commands.md`, `README.md` (regenerated, not hand-edited)
- Test: `tests/test_quota_parks_cli.py`

- [ ] **Step 1: Disable sparse checkout**

Run: `git sparse-checkout disable`
Expected: `docs/` is fully present — `ls docs/reference/commands.md` succeeds. Dispatch worktrees omit `docs/`, and regenerating the command docs inside a sparse tree produces an incomplete file (gh:#6100).

- [ ] **Step 2: Write the failing test**

Create `tests/test_quota_parks_cli.py`:

```python
"""`synlynk quota parks` and `synlynk quota unpark` (gh:#6366 P0 T6)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

import synlynk as sl
from synlynk.quota_parks import active_park, record_park

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def patched_db(tmp_path, monkeypatch):
    conn = sl._get_db(str(tmp_path / "state.db"))
    monkeypatch.setattr(sl, "_get_db", lambda *a, **k: conn)
    monkeypatch.setattr(conn, "close", lambda: None)
    try:
        yield conn
    finally:
        sqlite_close = type(conn).close
        sqlite_close(conn)


def test_parks_lists_an_active_park(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.quota import cmd_quota_parks

    cmd_quota_parks()
    out = capsys.readouterr().out
    assert "grok" in out and "balance" in out


def test_parks_says_so_when_nothing_is_parked(project_dir, patched_db, capsys):
    from synlynk.quota import cmd_quota_parks

    cmd_quota_parks()
    assert "No harness is parked" in capsys.readouterr().out


def test_parks_json_is_machine_readable(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="claude", kind="monthly", reason="monthly:spend limit",
        matched_signature="monthly spend limit",
        next_eligible_at=NOW + timedelta(days=30), now=NOW,
    )
    from synlynk.quota import cmd_quota_parks

    cmd_quota_parks(json_output=True)
    payload = json.loads(capsys.readouterr().out)
    assert payload["parks"][0]["harness"] == "claude"
    assert payload["parks"][0]["kind"] == "monthly"


def test_unpark_releases_the_park(project_dir, patched_db, capsys):
    record_park(
        patched_db, harness="grok", kind="balance", reason="balance:402",
        matched_signature="402", next_eligible_at=None, now=NOW,
    )
    from synlynk.quota import cmd_quota_unpark

    rc = cmd_quota_unpark("grok")
    assert rc == 0
    assert active_park(patched_db, "grok") is None
    assert "released 1" in capsys.readouterr().out


def test_unpark_is_a_no_op_when_nothing_is_parked(project_dir, patched_db, capsys):
    from synlynk.quota import cmd_quota_unpark

    rc = cmd_quota_unpark("grok")
    assert rc == 1
    assert "not parked" in capsys.readouterr().out


def test_both_commands_are_in_the_taxonomy():
    from synlynk.taxonomy import COMMAND_TAXONOMY

    commands = {entry["command"] for entry in COMMAND_TAXONOMY}
    assert "quota parks" in commands
    assert "quota unpark" in commands
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `pytest -q tests/test_quota_parks_cli.py`
Expected: FAIL — `ImportError: cannot import name 'cmd_quota_parks' from 'synlynk.quota'`.

- [ ] **Step 4: Add the two commands**

Append to `synlynk/quota.py`:

```python
def cmd_quota_parks(json_output: bool = False) -> int:
    """List every harness parked for quota or billing exhaustion (gh:#6366)."""
    from synlynk.quota_parks import list_active_parks

    conn = _pkg("_get_db")()
    try:
        parks = list_active_parks(conn)
    finally:
        conn.close()

    payload = [
        {
            "harness": park["harness"],
            "track": park["track"],
            "kind": park["kind"],
            "reason": park["reason"],
            "attempts": park["attempts"],
            "evidence_job_id": park["evidence_job_id"],
            "parked_at": park["parked_at"],
            "next_eligible_at": (
                None if park["next_eligible_at"] is None
                else park["next_eligible_at"].isoformat()
            ),
        }
        for park in parks
    ]
    if json_output:
        print(json.dumps({"parks": payload}, indent=2))
        return 0
    if not payload:
        print("  No harness is parked.")
        return 0
    print("  Parked harnesses  (backoff until reset — gh:#6366)")
    print("  " + "─" * 72)
    for park in payload:
        when = park["next_eligible_at"] or "no reset until topped up"
        print(
            f"  {park['harness']:10s} {park['track']:14s} [{park['kind']}]  "
            f"next eligible: {when}  (rejections: {park['attempts']})"
        )
        print(f"    reason: {park['reason']}")
    print()
    print("  Clear a park you believe is wrong: synlynk quota unpark <harness>")
    return 0


def cmd_quota_unpark(
    harness: str, track: Optional[str] = None, kind: Optional[str] = None
) -> int:
    """Release a harness park. Returns 0 when something was released."""
    from synlynk.quota_parks import release_park

    conn = _pkg("_get_db")()
    try:
        released = release_park(
            conn, harness, track=track, kind=kind, released_by="operator"
        )
    finally:
        conn.close()
    if released:
        print(f"  ✓ {harness}: released {released} park(s)")
        return 0
    print(f"  {harness} is not parked (nothing to release)")
    return 1
```

- [ ] **Step 5: Add the subparsers**

In `synlynk/cli.py`, after the `federated_parser` block (line ~2296), add:

```python
    parks_parser = quota_sub.add_parser(
        "parks",
        help="List harnesses parked for quota or billing exhaustion, with cause and next eligible time",
    )
    parks_parser.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Emit machine-readable JSON",
    )
    unpark_parser = quota_sub.add_parser(
        "unpark",
        help="Release a quota park you believe is wrong (records the operator as releaser)",
    )
    unpark_parser.add_argument(
        "harness", help="Harness name (claude, agy, codex, grok, muse, local)"
    )
    unpark_parser.add_argument(
        "--track", default=None, dest="track",
        help="Limit to one quota track (default: every track for the harness)",
    )
    unpark_parser.add_argument(
        "--kind", default=None, dest="kind",
        help="Limit to one park kind (burst, window_5h, weekly, monthly, balance, auth, unknown)",
    )
```

and in the `elif args.command == "quota":` branch, before the `elif getattr(args, "tpm_view", False):` arm:

```python
        elif action == "parks":
            from synlynk.quota import cmd_quota_parks
            return cmd_quota_parks(json_output=getattr(args, "json_output", False))
        elif action == "unpark":
            from synlynk.quota import cmd_quota_unpark
            return cmd_quota_unpark(
                args.harness,
                track=getattr(args, "track", None),
                kind=getattr(args, "kind", None),
            )
```

If the surrounding dispatcher does not return exit codes from its arms, assign to whatever variable it already uses for a command's exit code instead of returning directly — match the file's existing convention rather than introducing a new one.

- [ ] **Step 6: Add the taxonomy entries**

In `synlynk/taxonomy.py`, immediately after the `quota federated` entry (line ~753), add:

```python
    {"command": "quota parks", "governs_stage": "sustain", "maturity_tier": 2, "prominence": "secondary",
     "orientation_gateway": False, "audience": "human",
     "trigger_phrases": ["which harness is parked", "show quota parks", "why is this harness blocked"], "hook_event": None},
    {"command": "quota unpark", "governs_stage": "sustain", "maturity_tier": 2, "prominence": "secondary",
     "orientation_gateway": False, "audience": "human",
     "trigger_phrases": ["unpark a harness", "release a quota park", "clear a wrong quota park"], "hook_event": None},
```

- [ ] **Step 7: Regenerate the command docs**

Run: `python3 scripts/generate_command_docs.py`
Expected: `docs/reference/commands.md` and the `<!-- commands:start -->` block in `README.md` now list `quota parks` and `quota unpark`. Verify with `git diff --stat docs/reference/commands.md README.md` — both files changed, and `git diff docs/reference/commands.md README.md` contains only the two new commands.

- [ ] **Step 8: Run the test to verify it passes**

Run: `pytest -q tests/test_quota_parks_cli.py tests/test_taxonomy.py tests/test_selftest.py`
Expected: all pass. `test_taxonomy.py` and `test_selftest.py` both read `COMMAND_TAXONOMY` and fail if an entry is malformed.

- [ ] **Step 9: Check the README release validator**

Run: `synlynk release --check-docs`
Expected: no unwaived errors. If the `test_count` check now fails because the suite grew, update the README's `tests-N collected` badge to the number `pytest -q --collect-only tests/ | tail -1` reports, then re-run.

- [ ] **Step 10: Run the full suite**

Run: `pytest -q`
Expected: no new failures relative to `origin/main`. Capture the baseline count before the first task of this plan and compare; a pre-existing failure on `main` is not this slice's to fix, but must be named in the PR body. If the captured output exceeds 4000 characters, write it to `.synlynk/logs/<job-id>-verify-1.log` and keep only the exit code and the last 30 lines in the transcript.

- [ ] **Step 11: File the deferred show-cause follow-up**

Run:

```bash
synlynk gh --role dev -- issue create \
  --title "Quota awareness: show the park cause in synlynk doctor and the daily summary" \
  --body "Follow-up from the P0 slice of #6400 (spec #6366, Decision 7 'show the cause everywhere').

P0 shipped the cause on \`synlynk jobs\`, \`synlynk status\`, \`synlynk quota\` (plus a new \`synlynk quota parks\`) and the \`synlynk logs --job\` workspace fallback. Decision 7 also names \`synlynk doctor\` and the daily summary; those two were deferred so P0 stayed inside #6400's stated P0 line (jobs and status).

Also deferred, deliberately: \`sentinel.py\`'s own \`_force_exhaust_quota\` call site still zeroes the 5h window on its independent QUOTA_EXHAUSTED detection rather than classifying and parking. Worth routing through \`quota_classifier\` for consistency." \
  --label pm-intake
```

Expected: exit status 0 and an issue URL. Report the number in the PR body.

- [ ] **Step 12: Commit**

```bash
git add synlynk/quota.py synlynk/cli.py synlynk/taxonomy.py \
        docs/reference/commands.md README.md tests/test_quota_parks_cli.py
git commit -m "feat(quota): add synlynk quota parks and quota unpark

P0 Task 6 of gh:#6400 (spec gh:#6366). Read and clear surfaces for the park
ledger, with taxonomy entries and regenerated command docs.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

## Acceptance criterion for the whole slice

#6366's own measure: **the 2026-12-30 failure replays without retries.**

Concretely, after Task 6, this sequence must hold on a scratch workspace:

1. A Grok job ends with `402 Payment Required: ... usage balance exhausted`.
2. `synlynk quota parks` shows `grok ... [balance] next eligible: no reset until topped up`.
3. `synlynk dispatch grok --task ... --force-harness` does **not** start a job; it queues with `blocked_reason=quota_parked:balance`, and `synlynk jobs --all` prints that reason under the job.
4. `synlynk dispatch grok --task ... --force-harness --override-quota-park` does start.
5. `synlynk quota unpark grok` clears it and the next ordinary dispatch runs.
6. A Claude job ending with a monthly spend limit parks for ~30 days, **not** 5 hours.

This is a manual acceptance walk-through, not an automated test — the automated equivalent (replaying every recorded failure end-to-end through dispatch) is the P2 chaos-fixtures item and is explicitly out of this plan.

## Risks

- **A signature table is a maintenance surface.** Decision 3A names this cost openly. P0 contains it by making an unmatched rejection classify as `unknown` with a one-hour park rather than falling through as healthy: a drifted provider message degrades to a conservative park, not to a retry storm.
- **A wrong park blocks real work.** Mitigated three ways: `synlynk quota parks` makes every park visible with its evidence job, `synlynk quota unpark` clears one, and `--override-quota-park` gets a single job past one. None of these is silent.
- **Park scope could be too wide.** oh-my-pi's warning (cited in #6366) is that a provider-wide cooldown blocks healthy sibling accounts. The ledger is keyed on `(harness, track)` and `record_park` resolves the track from the dispatched model, so a park binds one account/model track. It is still *coarser* than a per-key scope: a user running two accounts on one harness and one track will have both parked together. That is a known P0 limitation and belongs to the P1 pool work.
- **`_log_is_provider_quota_exhausted` now matches more text than before.** It delegates to the classifier, which includes `auth` and `burst` signatures the old three-phrase check did not. Task 3's back-compat test pins the original Agy phrases; before merging, run `grep -rn "_log_is_provider_quota_exhausted" synlynk/ tests/` and check nothing else keys off that boolean expecting the narrow behaviour.
- **Migration 67 lands while the drift warning already fires** for versions 44 and 52 (`name mismatch` on this workspace's `state.db`). That is pre-existing (see gh:#6365's repair path) and unrelated; do not try to fix it inside this slice, but do confirm migration 67 records as `harness_parks` with no new mismatch.
