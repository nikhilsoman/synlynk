"""Journal protected writes and verify their external disposition."""

import json
import subprocess
from dataclasses import dataclass
from urllib.parse import quote
from uuid import uuid4

from synlynk import coordinator


class Refused(RuntimeError):
    """The protected effect could not be sent or verified."""


@dataclass(frozen=True)
class Effect:
    target: str
    kind: str
    expected_revision: str
    paths: tuple[str, ...]


def journal(conn, attempt_id, token, effect, observed_state):
    """Persist the effect and its exclusive target reservation before sending."""
    if effect.kind not in ("merge", "publish"):
        raise ValueError(f"Unknown managed effect: {effect.kind}")
    if not effect.expected_revision or observed_state.get("revision") != effect.expected_revision:
        raise Refused("Expected target revision does not match")
    expected_state = "OPEN" if effect.kind == "merge" else "ABSENT"
    if observed_state.get("state") != expected_state:
        raise Refused(f"Target must be {expected_state.lower()} before {effect.kind}")
    with coordinator._write_transaction(conn):
        if not coordinator.check_protected_write(conn, attempt_id, token):
            raise Refused("Coordination attempt is stale")
        item = coordinator._item(conn, attempt_id)
        holders = conn.execute("SELECT attempt_id FROM attempts WHERE work_item_id=?", (item,))
        if any(coordinator._pending_effects(conn, holder) for (holder,) in holders):
            raise Refused("Work item has an unresolved effect")
        seq = coordinator._reserve_target(conn, attempt_id, effect.target)
        if seq is None:
            raise Refused(f"Unresolved target reservation: {effect.target}")
        effect_id = uuid4().hex
        conn.execute(
            "INSERT INTO attempt_effects (attempt_id, effect_key) VALUES (?, ?)",
            (attempt_id, effect_id),
        )
        conn.execute(
            """INSERT INTO managed_effects
               (effect_id, attempt_id, reservation_seq, kind, expected_revision, paths, status)
               VALUES (?, ?, ?, ?, ?, ?, 'pending')""",
            (effect_id, attempt_id, seq, effect.kind, effect.expected_revision,
             json.dumps(sorted(set(effect.paths)))),
        )
        conn.execute(
            "UPDATE attempts SET reconcile_at=?, reconcile_alerted=0 WHERE attempt_id=?",
            (coordinator._timestamp(coordinator._now()), attempt_id),
        )
        return effect_id


def _settle(conn, effect_id, observed_state, actor=None, *, unsent=False):
    row = conn.execute(
        """SELECT e.attempt_id, e.reservation_seq, e.kind, e.expected_revision,
                  r.scope, a.purpose, e.status, a.status
           FROM managed_effects e JOIN attempts a USING (attempt_id)
           JOIN reservations r ON r.seq=e.reservation_seq
           WHERE e.effect_id=? AND e.status IN ('pending', 'uncertain')""",
        (effect_id,),
    ).fetchone()
    if not row:
        return False
    attempt_id, seq, kind, revision, target, purpose, effect_status, attempt_status = row
    if actor is not None and actor != ("pm" if purpose in ("plan", "planning") else "tpm"):
        return False
    observed = observed_state or {}
    observed_target = observed.get("target")
    verified = observed.get("revision") == revision and (
        (kind == "merge" and observed.get("state") == "MERGED" and observed_target == target)
        or (kind == "publish" and observed.get("state") == "OPEN" and observed_target
            and observed.get("source_target") == target)
    )
    unsent = effect_status == "pending" and unsent
    verified_absent = actor and effect_status == "uncertain" and (
        observed.get("disposition") == "verified_not_applied" and observed.get("revision") == revision
        and ((kind == "merge" and observed.get("state") == "OPEN" and observed_target == target)
             or (kind == "publish" and observed.get("state") == "ABSENT"
                 and observed.get("source_target") == target))
    )
    if not (verified or unsent or verified_absent):
        conn.execute("UPDATE managed_effects SET status='uncertain' WHERE effect_id=?", (effect_id,))
        return False
    conn.execute(
        """UPDATE managed_effects SET status=?, observed_target=?, reconciled_by=?,
                  paths=COALESCE(?, paths)
           WHERE effect_id=?""",
        ("confirmed" if verified else "not_applied", observed_target, actor,
         json.dumps(sorted(set(observed["paths"]))) if "paths" in observed else None,
         effect_id),
    )
    disposition = ("verified_merge" if kind == "merge" else "verified_publish") if verified else "not_applied"
    conn.execute("UPDATE reservations SET disposition=? WHERE seq=?", (disposition, seq))
    conn.execute(
        "UPDATE attempt_effects SET reconciled_at=? WHERE attempt_id=? AND effect_key=?",
        (coordinator._timestamp(coordinator._now()), attempt_id, effect_id),
    )
    if verified and kind == "merge":
        coordinator._release_paths(conn, attempt_id, disposition, work_item=True)
    if purpose == "publish" and attempt_status == "parked":
        coordinator._retire(conn, attempt_id, "completed")
    return True


def confirm(conn, effect_id, observed_state):
    """Confirm only a verified result for the journaled target and revision."""
    with coordinator._write_transaction(conn):
        return _settle(conn, effect_id, observed_state)


def reconcile(conn, effect_id, actor, observed_state=None):
    """Accept verified GitHub evidence from TPM or PM according to purpose."""
    if actor not in ("tpm", "pm"):
        return False
    with coordinator._write_transaction(conn):
        return _settle(conn, effect_id, observed_state, actor)


def execute(conn, attempt_id, token, effect, read, send):
    """Journal before the external send. Keep the target held on ambiguity."""
    before = read()
    if effect.kind == "merge" and "paths" in before and set(before["paths"]) != set(effect.paths):
        raise Refused("PR paths changed after the reservation check")
    effect_id = journal(conn, attempt_id, token, effect, before)
    sending = False
    try:
        latest = read()
        if latest != before:
            raise Refused("Target changed after journaling")
        # The pending row is already durable. Serialize the final token
        # check and send with lifecycle transitions on this ledger.
        with coordinator._write_transaction(conn):
            if not coordinator.check_protected_write(conn, attempt_id, token):
                raise Refused("Coordination attempt became stale before send")
            sending = True
            result = send()
        observed_state = read()
    except BaseException:
        with coordinator._write_transaction(conn):
            _settle(conn, effect_id, None, unsent=not sending)
        raise
    if not confirm(conn, effect_id, observed_state):
        raise Refused(f"Effect {effect_id} remains uncertain")
    return result


def scan(conn, target, observed_state):
    """Report drift against the last confirmed managed revision and paths."""
    row = conn.execute(
        """SELECT expected_revision, paths FROM managed_effects
           WHERE observed_target=? AND status='confirmed' ORDER BY rowid DESC LIMIT 1""",
        (target,),
    ).fetchone()
    if not row:
        return []
    findings = []
    if row[0] != observed_state.get("revision"):
        findings.append("head_changed")
    if json.loads(row[1]) != sorted(set(observed_state.get("paths", ()))):
        findings.append("paths_changed")
    return findings


def _read_json(gh, args):
    result = gh(args, capture_output=True)
    if result.returncode != 0:
        raise Refused(f"GitHub verification failed for {' '.join(args[:2])}")
    stdout = result.stdout
    if isinstance(stdout, str):
        # The dispatch watchdog can emit a standalone diagnostic in the
        # captured stream. Keep the remaining output subject to strict JSON
        # parsing so partial or multiple payloads still fail verification.
        stdout = "\n".join(
            line for line in stdout.split("\n")
            if not line.lstrip().startswith(("Stall check extended for job ", "Stall check:"))
        )
    try:
        return json.loads(stdout)
    except (TypeError, ValueError) as exc:
        raise Refused(f"GitHub verification returned malformed JSON: {exc}") from exc


def read_pr(gh, repo, selector=None):
    args = ["pr", "view"]
    if selector is not None:
        args.extend([str(selector), "--repo", repo])
    args.extend(["--json", "number,state,headRefOid,files,mergeStateStatus,headRepository,headRefName"])
    row = _read_json(gh, args)
    try:
        return {"target": pr_target(repo, row["number"]), "number": row["number"],
                "state": row["state"], "revision": row["headRefOid"],
                "merge_state": row.get("mergeStateStatus"),
                "source_repo": (row.get("headRepository") or {}).get("nameWithOwner"),
                "source_branch": row.get("headRefName"),
                "paths": tuple(file["path"] for file in row["files"])}
    except (KeyError, TypeError) as exc:
        raise Refused(f"GitHub PR view response missing expected field: {exc}") from exc


def pr_target(repo, number):
    return f"{repo.lower()}:pr:{number}"


def report_paths(conn, attempt, paths, *, accept_expansion):
    verdict = coordinator.check_write_paths(conn, attempt, paths, accept_expansion=accept_expansion)
    if verdict["overlaps"] or verdict["expansion"]:
        print(f"PR path reservations ({verdict['mode']}): "
              f"expansion={verdict['expansion']!r}, overlaps={verdict['overlaps']!r}")
    if not verdict["allowed"]:
        raise Refused("PR path reservation requires precedence or an updated base")


def report_drift(conn, observed):
    for finding in scan(conn, observed["target"], observed):
        print(f"PR #{observed['number']} coordination finding: {finding}")


def _split_args(args, value_flags):
    """Separate values from PR selectors before pinning the write arguments."""
    options = {}
    flags = []
    positions = []
    args = iter(args)
    for arg in args:
        flag, separator, value = arg.partition("=")
        if flag in value_flags:
            value = value if separator else next(args, "")
            if not value:
                raise Refused(f"Missing value for {flag}")
            canonical = value_flags[flag]
            if canonical in options:
                raise Refused(f"Duplicate option {canonical}")
            options[canonical] = value
        elif arg.startswith("-") and arg != "--":
            flags.append(arg)
        else:
            positions.append(arg)
    return options, flags, positions


_REPO_OPTIONS = {"-R": "--repo", "--repo": "--repo"}
_MERGE_OPTIONS = {
    **_REPO_OPTIONS, "-A": "--author-email", "-b": "--body", "-F": "--body-file",
    "-t": "--subject", **{f"--{key}": f"--{key}" for key in
                         ("author-email", "body", "body-file", "subject", "match-head-commit")},
}
_CREATE_OPTIONS = {
    **_REPO_OPTIONS, "-B": "--base", "-H": "--head", "-t": "--title", "-b": "--body",
    "-F": "--body-file", "-a": "--assignee", "-l": "--label", "-m": "--milestone",
    "-p": "--project", "-r": "--reviewer", "-T": "--template",
    **{f"--{key}": f"--{key}" for key in
       ("base", "head", "title", "body", "body-file", "assignee", "label", "milestone",
        "project", "reviewer", "template", "recover")},
}


def _repo(gh, options):
    args = ["repo", "view"]
    if repo := options.pop("--repo", None):
        args.append(repo)
    return _read_json(gh, args + ["--json", "nameWithOwner,defaultBranchRef"])


def _git_read(args):
    return subprocess.run(["git", *args], check=True, text=True, capture_output=True).stdout


def run_managed_pr(conn, attempt_id, token, args, gh, *, role="", git=_git_read):
    """Run an existing authorized GitHub PR command with a journaled send."""
    if not coordinator.check_protected_write(conn, attempt_id, token):
        raise Refused("Coordination attempt is stale")
    kind = args[1]
    options, flags, selectors = _split_args(args[2:], _MERGE_OPTIONS if kind == "merge" else _CREATE_OPTIONS)
    repository = _repo(gh, options)
    repo = repository["nameWithOwner"]
    if kind == "merge":
        assignment = coordinator.review_assignment(conn, attempt_id) or {}
        revision = assignment.get("head_revision")
        if not revision or not role or assignment.get("role") != role:
            raise Refused("Merge requires the assigned reviewer and expected PR head")
        if assignment.get("repository") != repo.lower():
            raise Refused("Repository does not match the review assignment")
        if options.pop("--match-head-commit", revision) != revision:
            raise Refused("Requested head does not match the assigned PR head")
        if len(selectors) > 1 or any(flag in flags for flag in ("--auto", "--disable-auto", "--admin")):
            raise Refused("Managed merge requires a single immediate, non-admin merge")
        observed = read_pr(gh, repo, selectors[0] if selectors else assignment.get("pr_number"))
        number = observed["number"]
        if assignment.get("pr_number") not in (None, number):
            raise Refused("PR does not match the review assignment")
        if observed["revision"] != revision:
            raise Refused("Expected target revision does not match")
        report_drift(conn, observed)
        report_paths(conn, attempt_id, observed["paths"], accept_expansion=True)
        from synlynk.coordination_config import get

        if get("reservations.mode") == "enforce" and observed["merge_state"] in ("BEHIND", "DIRTY"):
            raise Refused("PR needs a refreshed base and new checks before merging")
        effect = Effect(observed["target"], kind, revision, observed["paths"])
        command = ["pr", "merge", str(number), *flags, "--repo", repo,
                   "--match-head-commit", revision]

        def read():
            return read_pr(gh, repo, number)
    else:
        if kind not in ("create", "new") or selectors or {"--web", "-w", "--dry-run"} & set(flags):
            raise Refused("Managed publication requires an immediate PR create")
        branch = options.pop("--head", None) or git(["symbolic-ref", "--short", "HEAD"]).strip()
        base = options.pop("--base", None) or repository["defaultBranchRef"]["name"]
        if not branch or ":" in branch:
            raise Refused("Managed publication requires a branch in the target repository")
        revision = git(["rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}"]).strip()
        diff = ["diff", "--name-only", "--no-renames", "-z"]
        committed = git([*diff, f"refs/remotes/origin/{base}...{revision}", "--"])
        staged = git([*diff, "--cached", "--"])
        paths = tuple(sorted(set((committed + staged).split("\0")) - {""}))
        report_paths(conn, attempt_id, paths, accept_expansion=True)
        target = f"{repo.lower()}:branch:{branch}"
        effect = Effect(target, "publish", revision, paths)
        command = ["pr", "create", *flags, "--repo", repo, "--base", base, "--head", branch]

        def read():
            remote = _read_json(gh, ["api", f"repos/{repo}/branches/{quote(branch, safe='')}"])
            existing = _read_json(
                gh, ["pr", "list", "--repo", repo, "--head", branch, "--base", base,
                     "--state", "open", "--json", "number,headRefOid,state"],
            )
            if len(existing) > 1:
                raise Refused("Multiple open PRs match the publication target")
            if existing:
                observed = read_pr(gh, repo, existing[0]["number"])
                if (observed["source_repo"] != repo or observed["source_branch"] != branch
                        or not set(observed["paths"]).issubset(paths)):
                    raise Refused("Published PR contains paths outside the checked scope")
                return {**observed, "source_target": target}
            return {"revision": remote["commit"]["sha"], "state": "ABSENT", "source_target": target}

    for flag, value in options.items():
        command.extend([flag, value])

    def send():
        result = gh(command, capture_output=False)
        if result.returncode != 0:
            raise Refused(f"GitHub {kind} exited {result.returncode}")
        return result.returncode

    return execute(conn, attempt_id, token, effect, read, send)
