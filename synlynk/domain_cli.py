"""Human-readable CLI queries for Domain Pack v2 workspaces."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Optional

from synlynk.domain_pack_activation import BUILTINS, Resolution, resolve
from synlynk.domain_pack_loader import (
    _load_legacy_pack,
    load_builtin_pack,
    load_cached_pack,
    load_domain_pack,
    load_workspace_pack,
)


def _graph_path(workspace_root: str) -> Path:
    return Path(workspace_root) / ".synlynk" / "domaingraph.json"


def _read_graph(workspace_root: str, active: Resolution | None = None) -> tuple[str, Optional[dict]]:
    if active is None:
        active = resolve(workspace_root)
    if active.managed:
        if active.generation:
            return "compiled", active.generation["graph"]
        return ("missing" if active.revision else "invalid"), None
    path = _graph_path(workspace_root)
    if not path.exists():
        return "missing", None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "invalid", None
    if not isinstance(value, dict):
        return "invalid", None
    pack = value.get("pack")
    if not isinstance(pack, dict):
        return "invalid", None
    if not isinstance(pack.get("domain"), str) or not isinstance(pack.get("version"), str):
        return "invalid", None
    for key in ("code_to_domain_index", "doc_to_domain_index", "task_index"):
        if not isinstance(value.get(key), dict):
            return "invalid", None
    return "compiled", value


def _candidate_ids(workspace_root: str) -> set[str]:
    directories = (
        Path(__file__).parent / "packs",
        Path(os.path.expanduser("~")) / ".synlynk" / "cache" / "packs",
        Path(workspace_root) / ".synlynk" / "packs",
    )
    return {
        path.stem
        for directory in directories
        if directory.is_dir()
        for path in directory.glob("*.json")
    }


def _pack_source(workspace_root: str, domain_id: str) -> str:
    if load_workspace_pack(workspace_root, domain_id) is not None:
        return "workspace"
    if load_cached_pack(domain_id) is not None:
        return "cache"
    return "built-in"


def cmd_domain_list(workspace_root: str = ".") -> int:
    """List valid domain packs using the loader's resolution precedence."""
    resolution = resolve(workspace_root)
    graph_state, graph = _read_graph(workspace_root, resolution)
    active_pack = graph["pack"] if graph_state == "compiled" and graph else {}
    active = (active_pack.get("domain"), active_pack.get("version"))

    available = []
    if resolution.generation:
        available.append((*active, "approved"))
    elif resolution.revision == BUILTINS:
        for path in sorted((Path(__file__).parent / "packs").glob("*.json")):
            pack = load_builtin_pack(path.stem)
            if pack is not None:
                available.append((path.stem, pack.version, "built-in"))
    elif not resolution.managed:
        for domain_id in sorted(_candidate_ids(workspace_root)):
            pack = _load_legacy_pack(domain_id, workspace_root)
            if pack is not None:
                available.append((domain_id, pack.version, _pack_source(workspace_root, domain_id)))

    print("DOMAIN PACKS")
    print("ID                       VERSION    SOURCE         STATUS")
    if all((domain_id, version) != active for domain_id, version, _ in available):
        if all(isinstance(value, str) and value for value in active):
            print(f"{active[0]:<24} {active[1]:<10} {'compiled-graph':<14} active")
    for domain_id, version, source in available:
        status = "active" if (domain_id, version) == active else "available"
        print(f"{domain_id:<24} {version:<10} {source:<14} {status}")
    return 0


def add_lifecycle_commands(domain_sub) -> None:
    from synlynk.domain_pack_creator import Budget

    domain_sub.add_parser("enroll", help="Enroll this workspace under the local OS owner")
    defaults = Budget()
    for verb, help_text in (
        ("draft", "Stage a local JSON build request"),
        ("upgrade", "Stage a replacement against the active domain pack"),
    ):
        draft = domain_sub.add_parser(verb, help=help_text)
        draft.add_argument("request", type=Path)
        draft.add_argument("--job", help="Drafting job ID (defaults to SYNLYNK_JOB_ID)")
        draft.add_argument("--print-binding", action="store_true",
                           help="Print the binding line for an implementation dispatch task")
        draft.add_argument("--max-spend", default=defaults.max_spend)
        draft.add_argument("--max-tokens", type=int, default=defaults.max_tokens)
        draft.add_argument("--max-input-bytes", type=int, default=defaults.max_input_bytes)
        draft.add_argument("--max-retries", type=int, default=defaults.max_retries)
    validate = domain_sub.add_parser(
        "validate", help="Validate a staged revision and print its review task",
        description="Use the emitted review_task JSON as the task for a QA review dispatch, "
                    "or add it on a line beginning with SYNLYNK_DOMAIN_PACK_BINDING: ",
    )
    validate.add_argument("revision")
    review = domain_sub.add_parser("review", help="Record the verdict from a bound review job")
    review.add_argument("revision")
    review.add_argument("--decision", choices=("pass", "fail"), required=True)
    approve = domain_sub.add_parser("approve", help="Approve the independently reviewed revision")
    approve.add_argument("revision")
    approve.add_argument("--review-job", required=True)
    approve.add_argument("--architect-job")
    approve.add_argument("--accept-breaking", action="store_true",
                         help="Accept the reviewed migration guidance for a breaking change")
    activate = domain_sub.add_parser("activate", help="Activate the approved revision")
    activate.add_argument("revision")
    drift = domain_sub.add_parser("drift", help="Check the active lock and evidence for drift")
    drift.add_argument("--snapshots", type=Path,
                       help="Local JSON object with optional evidence and manifests arrays")
    rollback = domain_sub.add_parser("rollback", help="Restore a previously approved generation")
    rollback.add_argument("generation")
    rollback.add_argument("--reason", required=True)


def cmd_domain_lifecycle(args, workspace_root: str = ".") -> int:
    from synlynk import domain_pack_activation as gate, domain_pack_updater as updater
    from synlynk.domain_pack_creator import (
        Budget, BuildError, BuildRequest, read_staged, read_validation, stage, validate,
    )

    try:
        action = args.domain_action
        if action in {"enroll", "approve"}:
            metadata = Path(gate._workspace(workspace_root)) / ".synlynk" / "workspace.json"
            try:
                value = json.loads(metadata.read_bytes())
            except (OSError, ValueError):
                value = None
            if isinstance(value, dict) and "owners" in value and value["owners"] != [os.geteuid()]:
                print("Workspace metadata lists owners that differ from the local OS owner.",
                      file=sys.stderr)
        if action == "enroll":
            gate.enroll(workspace_root)
            print("Workspace enrolled")
        elif action in {"draft", "upgrade"}:
            budget = Budget(args.max_spend, args.max_tokens, args.max_input_bytes, args.max_retries)
            with args.request.open("rb") as handle:
                content = handle.read(budget.max_input_bytes + 1)
            if len(content) > budget.max_input_bytes:
                raise BuildError("Build input size exceeded")
            build = BuildRequest.from_bytes(content)
            # The CLI envelope and the portable request must both permit the run.
            build = replace(build, budget=Budget(
                str(min(Decimal(build.budget.max_spend), Decimal(budget.max_spend))),
                min(build.budget.max_tokens, budget.max_tokens),
                min(build.budget.max_input_bytes, budget.max_input_bytes),
                min(build.budget.max_retries, budget.max_retries),
            ))
            if len(content) > build.budget.max_input_bytes:
                raise BuildError("Build input size exceeded")
            job = args.job or os.environ.get("SYNLYNK_JOB_ID", "")
            if action == "upgrade":
                print(updater.draft_replacement(workspace_root, build, job,
                                                print_binding=args.print_binding))
            elif args.print_binding:
                print(gate.TASK_BINDING_PREFIX + json.dumps(gate.draft_binding(workspace_root, build),
                                                            sort_keys=True))
            else:
                print(stage(workspace_root, build, job))
        elif action == "validate":
            result = validate(workspace_root, args.revision)
            binding = gate.review_binding(workspace_root, args.revision)
            active = gate.resolve(workspace_root)
            output = {"validation": result, "review_task": binding}
            if active.revision == binding["baseline"]:
                build, _ = read_staged(workspace_root, args.revision)
                artifact = read_validation(workspace_root, args.revision, build)["artifact"]
                previous, _ = updater._replacement(active, build, artifact)
                if previous is not None:
                    comparison = updater.compare(
                        previous, artifact, gate._workspace(workspace_root),
                        check_pins=active.generation is not None,
                    )
                    if comparison["new_graph_sha256"] != result["graph_sha256"]:
                        raise BuildError("Workspace compilation changed during comparison")
                    if comparison["classification"] == "major":
                        output["migration_guidance"] = updater._require_guidance(build)
                    output["comparison"] = comparison
            print(json.dumps(output, sort_keys=True))
        elif action == "review":
            gate.record_review(workspace_root, args.revision, args.decision)
            print(f"Review recorded for {args.revision}")
        elif action == "approve":
            gate._interactive_owner()
            typed = input(f"Type the staged revision to approve {args.revision}: ").strip()
            if typed != args.revision:
                raise gate.GateError("Approval confirmation did not match the staged revision")
            print(gate.approve(workspace_root, args.revision, args.review_job, args.architect_job,
                               accept_breaking=args.accept_breaking))
        elif action == "activate":
            print(gate.activate(workspace_root, args.revision))
        elif action == "drift":
            snapshots = {}
            if args.snapshots is not None:
                limit = Budget().max_input_bytes
                with args.snapshots.open("rb") as handle:
                    content = handle.read(limit + 1)
                if len(content) > limit:
                    raise BuildError("Snapshot input size exceeded")
                snapshots = json.loads(content)
                if not isinstance(snapshots, dict) or any(
                    key not in {"evidence", "manifests"} or not isinstance(value, list)
                    or not all(isinstance(item, dict) for item in value)
                    for key, value in snapshots.items()
                ):
                    raise BuildError("Expected evidence or manifests arrays of snapshot objects")
            print(json.dumps(updater.drift_check(workspace_root, **snapshots), sort_keys=True))
        elif action == "rollback":
            print(updater.rollback(workspace_root, args.generation, args.reason, os.geteuid()))
    except (OSError, ValueError, TypeError, KeyError, EOFError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_domain_inspect(domain_id: str, workspace_root: str = ".") -> int:
    """Render a domain pack's function/workflow and stack hierarchy."""
    pack = load_domain_pack(domain_id, workspace_root)
    if pack is None:
        print(f"Error: domain pack '{domain_id}' was not found")
        return 1

    print(pack.display_name or pack.domain)
    print(f"Domain: {pack.domain}")
    print(f"Industry: {pack.industry}")
    print(f"Version: {pack.version}")
    print("Stacks:")
    for stack_id, stack in sorted(pack.stacks.items()):
        print(f"  {stack_id}: {stack.name}")
    print("Functions:")
    for function_id, function in sorted(pack.functions.items()):
        print(f"  {function_id}: {function.name}")
        for workflow_id, workflow in sorted(function.workflows.items()):
            print(f"    {workflow_id}: {workflow.name}")
    return 0


def cmd_domain_status(workspace_root: str = ".") -> int:
    """Report the current workspace's compiled Domain-Graph state."""
    path = _graph_path(workspace_root)
    graph_state, graph = _read_graph(workspace_root)
    print("DOMAIN GRAPH STATUS")
    if graph_state == "missing":
        print("State: not compiled")
        print(f"Path: {path}")
        return 0
    if graph_state == "invalid" or graph is None:
        print("State: invalid")
        print(f"Path: {path}")
        return 0

    pack = graph["pack"]
    domain_id = pack.get("domain", "unknown")
    version = pack.get("version", "unknown")
    print("State: compiled")
    print(f"Active pack: {domain_id}@{version}")
    print(f"Built at: {graph.get('built_at', 'unknown')}")
    print(f"Code mappings: {len(graph.get('code_to_domain_index', {}))}")
    print(f"Doc mappings: {len(graph.get('doc_to_domain_index', {}))}")
    print(f"Tasks: {len(graph.get('task_index', {}))}")
    print(f"Path: {path}")
    return 0
