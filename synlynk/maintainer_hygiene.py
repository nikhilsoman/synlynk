"""MAINTAINER hygiene, observe mode (v0.41.3, S6).

Report-only checks over the local checkout: how current its last fetch is,
which local branches have gone stale, and whether local ``main`` still lines up
with its upstream. Every result is a *finding* written to this cycle's row in
the shared ``sweep_runs`` ledger (see :mod:`synlynk.cycle_sla`); nothing here
fetches, prunes, deletes, pushes or touches GitHub.

The read-only contract is enforced structurally, not by convention:
:func:`run_read_only_git` accepts only the git verbs these checks need and
raises :class:`MutatingGitCommand` for anything else, so a later edit cannot
quietly turn an observation into an action. Acting on these findings is
deferred to v0.41.4 behind the narrow ``maintainer_hygiene`` grant, which is
why every finding carries ``action: "none"``.
"""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from typing import Callable, Optional

HYGIENE_CHECK_FETCH = "fetch"
HYGIENE_CHECK_STALE_BRANCH = "stale_branch"
HYGIENE_CHECK_MAIN_ALIGNMENT = "main_alignment"

HYGIENE_FETCH_STALE = "fetch_stale"
HYGIENE_FETCH_NEVER = "fetch_never"
HYGIENE_STALE_BRANCH_MERGED = "stale_branch_merged"
HYGIENE_STALE_BRANCH_UNMERGED = "stale_branch_unmerged"
HYGIENE_MAIN_BEHIND = "main_behind"
HYGIENE_MAIN_DIVERGED = "main_diverged"

#: Observe mode proposes no remediation at all; v0.41.4 introduces real actions.
HYGIENE_ACTION_NONE = "none"

#: The only git verbs hygiene observe is allowed to invoke. Read-only by
#: construction: none of them writes refs, the object store or a remote.
READ_ONLY_GIT_VERBS: frozenset = frozenset(
    {"rev-parse", "rev-list", "for-each-ref", "merge-base"}
)

PROTECTED_BRANCHES: frozenset = frozenset({"main", "master"})

DEFAULT_FETCH_MAX_AGE_HOURS = 24
DEFAULT_STALE_BRANCH_TTL_DAYS = 30
DEFAULT_STALE_BRANCH_LIMIT = 50
DEFAULT_LOCAL_MAIN_REF = "main"
DEFAULT_UPSTREAM_REF = "origin/main"

#: MAINTAINER's charter archetype (spec 2026-12-25, domain-neutral contract).
MAINTAINER_ARCHETYPE = "custodian"

_HOUR = 3600.0
_DAY = 86_400.0

GitRunner = Callable[[list, str], tuple]


class HygieneGitError(RuntimeError):
    """Raised when a read-only git command exits unexpectedly, so the cycle fails loudly."""


class MutatingGitCommand(RuntimeError):
    """Raised when hygiene observe is asked to run a non-read-only git verb."""


def _subprocess_git(args: list, repo_root: str) -> tuple:
    """Run one read-only git command and return (returncode, stdout)."""
    result = subprocess.run(
        ["git", "-C", repo_root, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    return result.returncode, (result.stdout or "").strip()


def run_read_only_git(
    args: list,
    *,
    repo_root: str = ".",
    runner: Optional[GitRunner] = None,
) -> tuple:
    """Run *args* as git, refusing any verb outside :data:`READ_ONLY_GIT_VERBS`.

    The allowlist is the guard rail for observe mode: a hygiene check cannot
    fetch, prune, delete or push even by accident.
    """
    if not args:
        raise MutatingGitCommand("no git verb given")
    verb = str(args[0])
    if verb not in READ_ONLY_GIT_VERBS:
        raise MutatingGitCommand(
            f"git {verb} is not permitted in hygiene observe mode; "
            f"allowed verbs: {sorted(READ_ONLY_GIT_VERBS)}"
        )
    return (runner or _subprocess_git)(list(args), repo_root)


def _clock(now) -> Callable[[], float]:
    return now if callable(now) else (lambda: time.time())


def _finding(check: str, kind: str, detail: str, **extra) -> dict:
    finding = {
        "check": check,
        "kind": kind,
        "detail": detail,
        "action": HYGIENE_ACTION_NONE,
    }
    finding.update(extra)
    return finding


def check_fetch_currency(
    repo_root: str = ".",
    *,
    max_age_hours: int = DEFAULT_FETCH_MAX_AGE_HOURS,
    now=None,
    runner: Optional[GitRunner] = None,
) -> list:
    """Report how stale the checkout's last fetch is, without fetching.

    Staleness is read from the mtime of ``FETCH_HEAD`` in the common git dir, so
    it reflects the shared checkout rather than one worktree.
    """
    code, git_dir = run_read_only_git(
        ["rev-parse", "--git-common-dir"], repo_root=repo_root, runner=runner
    )
    if code != 0:
        raise HygieneGitError(f"git rev-parse --git-common-dir exited {code}")
    if not git_dir:
        return []

    if not os.path.isabs(git_dir):
        git_dir = os.path.join(repo_root, git_dir)
    fetch_head = os.path.join(git_dir, "FETCH_HEAD")

    try:
        last_fetch = os.path.getmtime(fetch_head)
    except OSError:
        return [
            _finding(
                HYGIENE_CHECK_FETCH,
                HYGIENE_FETCH_NEVER,
                "checkout has no FETCH_HEAD; it has never fetched from a remote",
                age_hours=None,
                max_age_hours=int(max_age_hours),
            )
        ]

    age_hours = (_clock(now)() - last_fetch) / _HOUR
    if age_hours <= float(max_age_hours):
        return []
    return [
        _finding(
            HYGIENE_CHECK_FETCH,
            HYGIENE_FETCH_STALE,
            f"last fetch was {age_hours:.1f}h ago, over the {max_age_hours}h threshold",
            age_hours=age_hours,
            max_age_hours=int(max_age_hours),
        )
    ]


def check_main_alignment(
    repo_root: str = ".",
    *,
    local_ref: str = DEFAULT_LOCAL_MAIN_REF,
    upstream_ref: str = DEFAULT_UPSTREAM_REF,
    runner: Optional[GitRunner] = None,
) -> list:
    """Report whether local main trails or has diverged from its upstream.

    Counts come from the recorded refs as they are; nothing is fetched first, so
    an out-of-date count is itself covered by :func:`check_fetch_currency`.
    """
    code, out = run_read_only_git(
        ["rev-list", "--left-right", "--count", f"{local_ref}...{upstream_ref}"],
        repo_root=repo_root,
        runner=runner,
    )
    if code != 0:
        raise HygieneGitError(f"git rev-list --left-right --count exited {code}")
    if not out:
        return []

    parts = out.split()
    if len(parts) != 2:
        return []
    try:
        ahead, behind = int(parts[0]), int(parts[1])
    except ValueError:
        return []

    if behind == 0:
        return []

    kind = HYGIENE_MAIN_DIVERGED if ahead > 0 else HYGIENE_MAIN_BEHIND
    detail = (
        f"{local_ref} is {behind} behind and {ahead} ahead of {upstream_ref}"
        if ahead
        else f"{local_ref} is {behind} behind {upstream_ref}"
    )
    return [
        _finding(
            HYGIENE_CHECK_MAIN_ALIGNMENT,
            kind,
            detail,
            ahead=ahead,
            behind=behind,
            local_ref=local_ref,
            upstream_ref=upstream_ref,
        )
    ]


def check_stale_branches(
    repo_root: str = ".",
    *,
    ttl_days: int = DEFAULT_STALE_BRANCH_TTL_DAYS,
    limit: int = DEFAULT_STALE_BRANCH_LIMIT,
    upstream_ref: str = DEFAULT_UPSTREAM_REF,
    now=None,
    runner: Optional[GitRunner] = None,
) -> list:
    """Report local branches whose tip is older than *ttl_days*.

    Merged branches are separated from unmerged ones because they get different
    treatment once acting is enabled: merged ones are prune candidates, unmerged
    ones must be archived first. Observe mode proposes neither.
    """
    code, out = run_read_only_git(
        [
            "for-each-ref",
            "--format=%(refname:short)\t%(committerdate:unix)",
            "refs/heads",
        ],
        repo_root=repo_root,
        runner=runner,
    )
    if code != 0:
        raise HygieneGitError(f"git for-each-ref exited {code}")
    if not out:
        return []

    cutoff = _clock(now)() - float(ttl_days) * _DAY
    findings: list = []
    for line in out.splitlines():
        if not line.strip() or "\t" not in line:
            continue
        branch, _, raw_ts = line.partition("\t")
        branch = branch.strip()
        if not branch or branch in PROTECTED_BRANCHES:
            continue
        try:
            committed_at = float(raw_ts.strip())
        except ValueError:
            continue
        if committed_at > cutoff:
            continue

        merged_code, _ = run_read_only_git(
            ["merge-base", "--is-ancestor", branch, upstream_ref],
            repo_root=repo_root,
            runner=runner,
        )
        if merged_code not in (0, 1):
            raise HygieneGitError(
                f"git merge-base --is-ancestor exited {merged_code} for {branch}"
            )
        merged = merged_code == 0
        age_days = (_clock(now)() - committed_at) / _DAY
        findings.append(
            _finding(
                HYGIENE_CHECK_STALE_BRANCH,
                HYGIENE_STALE_BRANCH_MERGED if merged else HYGIENE_STALE_BRANCH_UNMERGED,
                f"branch tip is {age_days:.0f}d old and "
                + ("merged into " if merged else "not merged into ")
                + upstream_ref,
                branch=branch,
                age_days=age_days,
                merged=merged,
                ttl_days=int(ttl_days),
            )
        )
        if len(findings) >= int(limit):
            break
    return findings


def _hygiene_config(config: Optional[dict]) -> dict:
    cfg = config if isinstance(config, dict) else {}
    hygiene = cfg.get("hygiene") if isinstance(cfg.get("hygiene"), dict) else cfg
    return {
        "fetch_max_age_hours": int(
            hygiene.get("fetch_max_age_hours") or DEFAULT_FETCH_MAX_AGE_HOURS
        ),
        "stale_branch_ttl_days": int(
            hygiene.get("stale_branch_ttl_days") or DEFAULT_STALE_BRANCH_TTL_DAYS
        ),
        "stale_branch_limit": int(
            hygiene.get("stale_branch_limit") or DEFAULT_STALE_BRANCH_LIMIT
        ),
        "upstream_ref": str(hygiene.get("upstream_ref") or DEFAULT_UPSTREAM_REF),
        "local_main_ref": str(hygiene.get("local_main_ref") or DEFAULT_LOCAL_MAIN_REF),
    }


def collect_hygiene_findings(
    repo_root: str = ".",
    *,
    config: Optional[dict] = None,
    now=None,
    runner: Optional[GitRunner] = None,
) -> list:
    """Run every observe-mode hygiene check and return the combined findings."""
    settings = _hygiene_config(config)
    findings: list = []
    findings.extend(
        check_fetch_currency(
            repo_root,
            max_age_hours=settings["fetch_max_age_hours"],
            now=now,
            runner=runner,
        )
    )
    findings.extend(
        check_main_alignment(
            repo_root,
            local_ref=settings["local_main_ref"],
            upstream_ref=settings["upstream_ref"],
            runner=runner,
        )
    )
    findings.extend(
        check_stale_branches(
            repo_root,
            ttl_days=settings["stale_branch_ttl_days"],
            limit=settings["stale_branch_limit"],
            upstream_ref=settings["upstream_ref"],
            now=now,
            runner=runner,
        )
    )
    return findings


def run_hygiene_observe(
    repo_root: str = ".",
    *,
    conn=None,
    cycle_id: Optional[str] = None,
    config: Optional[dict] = None,
    sfia_code: Optional[str] = None,
    sentinel_path: Optional[str] = None,
    now=None,
    runner: Optional[GitRunner] = None,
    recorder=None,
) -> dict:
    """Collect hygiene findings and record them on this cycle's sweep run row.

    Observe-only: the run records zero effects, so the cycle lands as
    ``completed_without_changes`` no matter how many findings it saw. When no
    connection is supplied the findings are still returned, just not persisted.
    """
    from synlynk.cycle_sla import sweep_cycle

    resolved_cycle_id = cycle_id or f"cycle-{int(_clock(now)())}-{uuid.uuid4().hex[:8]}"
    recorded = False
    if recorder is not None:
        # The caller's own sweep cycle owns the lifecycle: findings attach to its
        # run, and a collection failure propagates so that cycle records it failed.
        findings = collect_hygiene_findings(
            repo_root, config=config, now=now, runner=runner
        )
        recorder.add_findings(findings)
        recorded = True
    elif conn is not None:
        # Collection runs inside the lifecycle so a failure lands as a failed
        # run row and a SWEEP_CYCLE_FAILED alert; the exception still propagates.
        with sweep_cycle(
            conn,
            role="maintainer",
            cycle_id=resolved_cycle_id,
            archetype=MAINTAINER_ARCHETYPE,
            sfia_code=sfia_code,
            sentinel_path=sentinel_path,
            now=now,
        ) as recorder:
            findings = collect_hygiene_findings(
                repo_root, config=config, now=now, runner=runner
            )
            recorder.add_findings(findings)
        recorded = True
    else:
        findings = collect_hygiene_findings(
            repo_root, config=config, now=now, runner=runner
        )

    return {
        "mode": "observe",
        "cycle_id": resolved_cycle_id,
        "findings": findings,
        "finding_count": len(findings),
        "effect_count": 0,
        "recorded": recorded,
    }
