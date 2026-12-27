"""Command-line entry points for issue-first planning."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from synlynk.planning.ledger import append_entry, verify_chain
from synlynk.planning.publish import publish
from synlynk.planning.registry import consolidate, link, links_for, reconcile, versions
from synlynk.planning.seal import plan_digest, seal_plan
from synlynk.planning.stages import STAGES, record_stage
from synlynk.planning.transport import GitHubTransport


def configure_parser(parser):
    parser.add_argument("--transport", choices=("github", "fake"),
                        default=os.environ.get("SYNLYNK_PLAN_TRANSPORT", "github"))
    commands = parser.add_subparsers(dest="plan_action", required=True)
    stage = commands.add_parser("stage")
    stage.add_argument("plan_id")
    stage.add_argument("stage", choices=STAGES[:-1])
    stage.add_argument("--evidence", type=Path, required=True)
    seal = commands.add_parser("seal")
    seal.add_argument("plan_id")
    seal.add_argument("--ticket", required=True)
    for action in ("verify", "show"):
        commands.add_parser(action).add_argument("plan_id")
    links = commands.add_parser("link")
    links.add_argument("plan_id")
    links.add_argument("other_plan_id")
    links.add_argument("--kind", required=True)
    commands.add_parser("reconcile")
    merge = commands.add_parser("consolidate")
    merge.add_argument("--into", required=True)
    merge.add_argument("--from", dest="sources", action="append", required=True)
    merge.add_argument("--body", type=Path, required=True)
    merge.add_argument("--ticket", required=True, help="Ticket approving the exact consolidated body")
    publication = commands.add_parser("publish")
    publication.add_argument("plan_id")
    publication.add_argument("--role", required=True)


def _fake_github(command):
    if command[5:7] == ["issue", "view"]:
        directory = Path(os.environ.get("SYNLYNK_PLAN_FAKE_TICKETS", ".synlynk/plan-fake-tickets"))
        return (directory / f"{command[7]}.json").read_text(encoding="utf-8")
    return "{}"


def _run_github(command):
    output = subprocess.check_output(command, text=True)
    if command[5:7] == ["issue", "comment"]:
        return json.dumps({"url": output.strip()})
    return output


def _connection(fake):
    if not fake:
        from synlynk.db import _get_db

        return _get_db()
    from synlynk.migrations.m0057_planning import MIGRATION

    path = Path(".synlynk/plan-fake.db")
    path.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(path)
    MIGRATION.up(conn)
    return conn


def _seal_or_consolidate(conn, args, fake):
    if not args.ticket.isascii() or not args.ticket.isdecimal():
        raise ValueError("ticket must be a GitHub issue number")
    if fake:
        owner, repo = "owner", "fake"
        runner = _fake_github
    else:
        from synlynk import detect_remote_owner_repo

        owner, repo = detect_remote_owner_repo()
        if not owner or not repo:
            raise ValueError("cannot resolve GitHub repository")
        runner = _run_github
    transport = GitHubTransport(f"{owner}/{repo}", runner)
    revision = transport.fetch_revision(args.ticket)
    approval = transport.record_approval(args.ticket, owner)
    if approval.digest != revision.digest:
        raise ValueError("ticket revision changed while checking approval")
    kwargs = dict(source_ref=revision.ref, approval=approval, actor="pm")
    if args.plan_action == "consolidate":
        body = args.body.read_text(encoding="utf-8")
        sealed = consolidate(conn, into=args.into, sources=args.sources, body=body, **kwargs)
    else:
        body = revision.body
        sealed = seal_plan(conn, args.plan_id, body=body, **kwargs)
    append_entry(conn, plan_id=sealed["plan_id"], event="sealed_body",
                 payload={"revision": sealed["revision"], "body": body}, actor="pm")
    transport.write_back_ref(args.ticket, sealed["plan_id"], sealed["digest"], sealed["revision"])
    return sealed


def _publish(conn, args, fake):
    from synlynk.policy import load_policy

    history = versions(conn, args.plan_id)
    if not history or not verify_chain(conn, args.plan_id):
        raise ValueError("publication requires a valid sealed plan")
    plan = history[-1]
    rows = conn.execute(
        "SELECT payload_json FROM plan_ledger WHERE plan_id=? AND event='sealed_body' ORDER BY seq DESC",
        (args.plan_id,),
    )
    for (payload,) in rows:
        record = json.loads(payload)
        if record["revision"] == plan["revision"]:
            plan["body"] = record["body"]
            break
    if "body" not in plan or plan_digest(plan["body"]) != plan["digest"]:
        raise ValueError("sealed body is missing or has changed")
    policy = load_policy(repo_path=os.getcwd())
    path = policy.get("planning", {}).get("publish_path", "docs_pr")
    writers = None
    if fake:
        def fake_writer(mode):
            return lambda sealed, role: {"path": mode, "plan_id": sealed["plan_id"], "role": role}

        writers = {mode: fake_writer(mode) for mode in ("docs_pr", "ledger_branch", "direct")}
    return publish(conn, plan, role=args.role, path=path, policy=policy, writers=writers)


def run(args):
    fake = args.transport == "fake"
    try:
        with closing(_connection(fake)) as conn:
            action = args.plan_action
            if action == "stage":
                evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
                if not isinstance(evidence, dict):
                    raise ValueError("stage evidence must be a JSON object")
                record_stage(conn, args.plan_id, args.stage, evidence, by="pm")
                return 0
            if action == "verify":
                if not verify_chain(conn, args.plan_id):
                    raise ValueError(f"plan ledger verification failed for {args.plan_id}")
                return 0
            if action == "link":
                link(conn, args.plan_id, args.other_plan_id, args.kind)
                return 0
            if action == "show":
                result = {"versions": versions(conn, args.plan_id), "links": links_for(conn, args.plan_id)}
            elif action == "reconcile":
                from dataclasses import asdict

                result = [asdict(overlap) for overlap in reconcile(conn, "docs/superpowers/plans")]
            elif action == "publish":
                result = _publish(conn, args, fake)
            else:
                result = _seal_or_consolidate(conn, args, fake)
            print(json.dumps(result, indent=2))
            return 0
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(f"plan: {exc}", file=sys.stderr)
        return 1
