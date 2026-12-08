# MAINTAINER Charter Expansion: Repo, Cycle & Workspace Node Health

**Date:** 2026-12-07
**Status:** Draft (pending review)
**Approach:** Least-Privilege Scoped Hygiene + `L1/L2/L3` Autonomy Matrix

---

## 1. Intent & Empirical Motivation

During the Dec 6–7, 2026 workspace hygiene audit of `synlynk`, we observed four concrete failure modes that degraded disk availability to `94%` (`no space left on device`) and left hundreds of stale worktrees behind:

1. **Worktree bloat (`405+` worktrees, `30 GB`):** `synlynk worktree clean --apply` only removes `SAFE` worktrees. Over half the accumulation sat in `needs-review` worktrees blocked by:
   - Dirty bookkeeping files (`GEMINI.md`, `CLAUDE.md`, `synlynk_costs.md`, `project-docs/archive/.costs-archive.cursor`, `costs-2026-H*.md`, `INDEX.md`) on otherwise-merged branches.
   - Abandoned/retried `dispatch/*` jobs (`67` dirty-merged, `65` unmerged with no PR), where `66/67` had already been pruned from `.synlynk/jobs.json`.
   - Nested child worktrees (`19` under `release-roadmap-reconciliation`, `~28` under `receipt-evidence-design` = `4.8 GB`) pinned by unresolved parent worktrees.
2. **`$TMPDIR` `pytest` accumulation (`92.3 GB`):** `171` retained `pytest-*` directories (up to `2.5 GB` each) accumulated in `$TMPDIR/pytest-of-root` and `$TMPDIR/pytest-of-<user>` because `pytest.ini` lacked `tmp_path_retention_policy = failed` and concurrent/killed agent runs bypassed `pytest`'s 3-run rotation.
3. **Unbounded `.synlynk/` & cache growth (`780 MB` local, `7.1 GB` global):** `.synlynk/daemon.log` grew to `171 MB` without rotation, `.synlynk/logs/` accumulated `7,393` files, and Aug/Sep `state.db.pre-migration-*.bak` backups remained alongside `~13+ GB` of package caches (`~/.npm`, `uv`, `pip`).
4. **Unbounded `Goal → Spec → Plan → Implement → Review → Merge` cycle stalls:** Unlinked issues/PRs hit `no linked GOVERNS goal` preflight blocks, and `19` `skills/synlynk` + `7` docs worktrees sat un-PR'd in worktrees.

This design expands the `MAINTAINER` charter and wake cycle to enforce **nightly worktree cleanup**, **per-stage cycle SLAs**, and **least-privilege environment/disk health**, governed by `synlynk.autonomy.AutonomyLevel` (`L1_ADVISORY`, `L2_GATED`, `L3_AUTONOMOUS`).

---

## 2. Privilege & Safety Boundaries

`MAINTAINER` operates strictly in **user-space**:
- **Allowed scopes:** Current workspace repo + worktrees, `.synlynk/`, `~/.synlynk/`, and `$TMPDIR/pytest-of-*`.
- **Forbidden scopes:** Never `sudo`, never host-wide `~/Library/` or unrelated repositories, never deleting unmerged code/docs without a recoverable quarantine snapshot (`L3`) or explicit approval (`L2`).
- **Process-safety guard:** Never delete `$TMPDIR/pytest-of-*` while any `pytest` process is active (`pgrep -f pytest`).

---

## 3. Architecture & `L1/L2/L3` Autonomy Matrix

Uses `get_agent_autonomy_level("maintainer")` from `synlynk/autonomy.py` (matching `tpm_sweep.py`).

### 3.1 Nightly Worktree Cleanup (Scheduled)
Runs on a nightly schedule (default `02:00` local time, configurable in `.synlynk/workspace.json`):

| Level | Behavior |
| :--- | :--- |
| **`L1_ADVISORY`** | Run `synlynk worktree clean --apply` (`SAFE` items only). Emit/update a single daily `needs-review` digest issue summarizing dirty noise, unpushed `dispatch/*`, and nested parent blockers. |
| **`L2_GATED`** | Everything in `L1`, plus: auto-discard dirty bookkeeping-only noise (`GEMINI.md`, `CLAUDE.md`, `synlynk_costs.md`, `project-docs/archive/.costs-archive.cursor`, `project-docs/archive/INDEX.md`, `project-docs/archive/costs-*.md`) on merged (`ahead=0` / patch-equivalent) worktrees, then re-run `synlynk worktree clean --apply`. Unmerged `needs-review` WIP requires gate approval or stays in the digest. |
| **`L3_AUTONOMOUS`** | Everything in `L2`, plus: for stale `needs-review` worktrees older than `worktree.stale_ttl_days` (default `7`), archive unlanded diffs/untracked files to a local quarantine ref/bundle (`~/.synlynk/quarantine/<repo>/<job>.bundle`) before removing the worktree and branch. |

### 3.2 Per-Stage Cycle SLA (`Goal → Spec → Plan → Implement → Review → Merge`)
- **Clock:** Per-stage wall-clock budget configured in `.synlynk/workspace.json` (default `24h` per stage, tunable per workspace/industry/maturity).
- **Quota pause:** Elapsed SLA time pauses automatically while the assigned harness/fleet is in `quota_exhausted` state; clock resumes when quota recovers.
- **Configurable breach actions (via Agent Studio & `MAINTAINER`):**
  - **`L1_ADVISORY`:** Emit `CYCLE_SLA_BREACHED` sentinel fault + post/update alert on the linked issue/PR/Slack.
  - **`L2_GATED`:** Everything in `L1`, plus auto-nudge or re-dispatch the owning role (`architect` for `Spec`, `pm` for `Plan`, `dev` for `Implement`, `qa` for `Review`/`Merge`).
  - **`L3_AUTONOMOUS`:** Everything in `L2`, plus re-route to an eligible fallback harness or auto-park the blocked goal with an escalation summary to PM/human.

### 3.3 Environment & Disk Health
- **Config baking (`synlynk init` / `synlynk doctor` / `MAINTAINER`):**
  - For Python repositories (`pytest.ini` or `pyproject.toml` present), check for `tmp_path_retention_policy = failed`.
  - `L1`: Report missing retention config as a `doctor` warning / sentinel advisory.
  - `L2` / `L3`: Offer or auto-apply `tmp_path_retention_policy = failed` via PR/branch fix.
- **Disk-free thresholds (configurable in `.synlynk/workspace.json`):**
  - **Warn (`< 20%` free):** Emit `DISK_PRESSURE_WARN` sentinel alert with top workspace/cache consumers.
  - **Action (`< 15%` free, `L2`/`L3`):**
    1. Rotate `.synlynk/daemon.log` (truncate/compress, retaining latest `20 MB`).
    2. Prune `.synlynk/logs/` entries older than `14` days and `state.db.pre-migration-*.bak` backups older than `30` days (keeping at least the latest 2 backups).
    3. Remove stale `$TMPDIR/pytest-of-*` directories when no `pytest` process is running.
  - **Emergency (`< 10%` free, `L3` only):** Run safe, re-downloadable package cache cleanups (`uv cache clean`, `pip3 cache purge`, `npm cache clean --force`).

---

## 4. Configuration & Charter Changes

### 4.1 `.synlynk/charters/maintainer.json`
Expand `autonomous_authorities` and `wake_cycle_sop` to include:
- Nightly worktree hygiene (`L1`/`L2`/`L3` tiered cleanup + quarantine)
- Per-stage cycle SLA enforcement (`Goal → Spec → Plan → Implement → Review → Merge`)
- Environment & disk health checks (`pytest` retention check, log rotation, `$TMPDIR/pytest-of-*` & cache thresholds)

### 4.2 `.synlynk/workspace.json` Schema Extension
```json
{
  "maintainer": {
    "nightly_worktree_cleanup_hour": 2,
    "stale_worktree_ttl_days": 7,
    "bookkeeping_noise_files": [
      "GEMINI.md",
      "CLAUDE.md",
      "AGENTS.md",
      "synlynk_costs.md",
      "project-docs/archive/.costs-archive.cursor",
      "project-docs/archive/INDEX.md"
    ]
  },
  "cycle_sla": {
    "pause_on_quota_exhaustion": true,
    "per_stage_hours": {
      "goal": 24,
      "spec": 24,
      "plan": 24,
      "implement": 24,
      "review": 24,
      "merge": 24
    },
    "breach_action": "auto_nudge"
  },
  "node_health": {
    "warn_free_pct": 20,
    "cleanup_free_pct": 15,
    "emergency_free_pct": 10,
    "daemon_log_max_mb": 20,
    "log_retention_days": 14
  }
}
```
Exposed in **Agent Studio** under Workspace Settings / `MAINTAINER` charter controls so operators can tune per-stage hours and `breach_action` (`alert_only`, `auto_nudge`, `reroute_or_park`) without hand-editing JSON.

---

## 5. Verification Plan (For Implementation Phase)
- Unit tests for:
  - `L1`/`L2`/`L3` worktree classification & noise-only cleanup + quarantine bundle creation.
  - Per-stage SLA clock calculation with quota-exhaustion pause intervals and breach action dispatch.
  - `synlynk doctor` `pytest.ini` retention check + `daemon.log` rotation + `$TMPDIR/pytest-of-*` guard when `pytest` is active vs idle.
- Update `synlynk/config_schema.py` validation tests for new `workspace.json` keys.
