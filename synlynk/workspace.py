"""Product workspace runtime surfaces."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from synlynk import _split_legacy_config
from synlynk.product_store import configured_identity_slug, github_apps_dir, repos_path
from synlynk.types_registry import load_types


def _read_key() -> str:
    try:
        return input()
    except (EOFError, KeyboardInterrupt):
        return "q"


def workspace_add_ftue(repo_path: str, workspace_name: Optional[str] = None) -> dict:
    """Three-screen guided add flow: detect, summarize, then persist."""
    from synlynk.scan import run_workspace_scan, write_workspace_config
    repo = Path(repo_path).expanduser().resolve()
    if not repo.is_dir() or not (repo / ".git").exists():
        raise RuntimeError(f"not a git repository: {repo}")
    scan = run_workspace_scan(roots=[str(repo)], workspace_name=workspace_name or repo.name, deep=True)
    print(f"\n  Screen 1/3  Repo detected: {repo.name}")
    print(f"  path: {repo}")
    if _read_key().strip().lower() in {"q", "n", "no"}:
        return {"status": "cancelled", "scan": scan}
    tests = scan.get("tests") or {}
    git = scan.get("git") or {}
    churn = git.get("churn", []) if isinstance(git, dict) else []
    print("\n  Screen 2/3  Scan summary")
    print(f"  test gaps: {tests.get('gap_count', 0)}  |  churn hotspots: {len(churn)}")
    if _read_key().strip().lower() in {"q", "n", "no"}:
        return {"status": "cancelled", "scan": scan}
    name = workspace_name or scan.get("workspace_name") or repo.name
    print(f"\n  Screen 3/3  Add {repo.name} to workspace '{name}'? [enter to add]")
    if _read_key().strip().lower() in {"q", "n", "no"}:
        return {"status": "cancelled", "scan": scan}
    config_path = write_workspace_config(scan, name)
    print(f"  added {repo.name} to workspace '{name}'")
    return {"status": "added", "scan": scan, "config_path": config_path}


def cmd_workspace_add(args) -> int:
    try:
        result = workspace_add_ftue(args.path, getattr(args, "workspace_name", None))
    except RuntimeError as exc:
        print(f"Error: {exc}")
        return 1
    if result["status"] == "added":
        print(f"  added {args.path} to workspace")
    return 0


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def add_repo(nwo: Optional[str] = None, repo_path: str = ".") -> dict:
    """Register a clone without creating an App or calling GitHub."""
    repo = Path(repo_path).resolve()
    slug = configured_identity_slug(repo)
    if not slug:
        raise RuntimeError(
            "workspace add-repo requires a configured identity_slug "
            "(.synlynk/workspace.json or legacy .synlynk/config.json); refusing to guess the product"
        )
    workspace_path = repo / ".synlynk" / "workspace.json"
    legacy_path = repo / ".synlynk" / "config.json"
    if not workspace_path.exists() and legacy_path.exists():
        legacy_config = _read_json(legacy_path)
        existing_policy = _read_json(repo / ".synlynk" / "policy.json")
        workspace_config, billing_payload, policy_payload = _split_legacy_config(
            legacy_config, existing_policy
        )
        _write_json(repo / ".synlynk" / "billing.json", billing_payload)
        _write_json(repo / ".synlynk" / "policy.json", policy_payload)
        legacy_path.rename(legacy_path.with_name("config.json.bak"))
    else:
        workspace_config = _read_json(workspace_path)
        legacy_config = _read_json(legacy_path)
    nwo = (nwo or "").strip() or repo.name
    repo_id = workspace_config.get("repo_id") or legacy_config.get("repo_id") or nwo or repo.name
    workspace_config["repo_id"] = repo_id
    _write_json(workspace_path, workspace_config)

    types = load_types(slug)
    changed_apps = []
    apps = github_apps_dir(slug)
    if apps.is_dir():
        for app_path in sorted(apps.glob("*.json")):
            if not (types.get(app_path.stem) or {}).get("canonical"):
                continue
            app = _read_json(app_path)
            repos = app.get("repos") if isinstance(app.get("repos"), list) else []
            if nwo and nwo not in repos:
                repos.append(nwo)
                app["repos"] = repos
                _write_json(app_path, app)
                changed_apps.append(app_path.stem)

    ledger_path = repos_path(slug)
    ledger = _read_json(ledger_path)
    entries = ledger.get("repos") if isinstance(ledger.get("repos"), list) else []
    entry = {"repo_id": repo_id, "nwo": nwo}
    for index, existing in enumerate(entries):
        if isinstance(existing, dict) and (existing.get("repo_id") == repo_id or
                                           (nwo and existing.get("nwo") == nwo)):
            entries[index] = entry
            break
    else:
        entries.append(entry)
    _write_json(ledger_path, {"schema_version": 1, "repos": entries})
    return {"identity_slug": slug, "repo_id": repo_id, "nwo": entry["nwo"], "apps": changed_apps}


def cmd_workspace_add_repo(args) -> int:
    try:
        result = add_repo(getattr(args, "nwo", None))
    except RuntimeError as exc:
        print(f"Error: {exc}")
        return 1
    print(f"  added {result['repo_id']} to product {result['identity_slug']}")
    if result["apps"]:
        print(f"  updated canonical Apps: {', '.join(result['apps'])}")
    print("  GitHub install repository selection is unchanged; add this repo in the GitHub install UI.")
    return 0
